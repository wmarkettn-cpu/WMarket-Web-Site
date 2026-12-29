"""Pre-orders (collection preorders): requests that are not orders, kept apart from them until the shop creates one.

Two kinds:
- `stock`: a product of the shop that is out of stock. One open request per client, product and size (`open_key`).
- `web`: one or more articles found on other sites, given by their links. The shop answers with an offer (price of each
  article, delivery, estimated date), which the client accepts or refuses.

The shop can also enter one for a client (`user_id`: their account, None without one). A client without an account
cannot answer an offer online: the shop records the answer they gave.

A pre-order never touches the stock, the revenue or the loyalty points: only the order created from it does (`convertie`).
Every status change is conditional on the status that was read, so two people cannot answer the same request differently.
"""
import random
import re
import uuid
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import HTTPException
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

KINDS = ("stock", "web")
STATUSES = ("en_attente", "en_cours", "offre", "acceptee", "refusee", "convertie", "terminee", "annulee")
OPEN = ("en_attente", "en_cours")  # the shop still has to answer
TODO = ("en_attente", "acceptee")  # the shop has something to do now
OFFERABLE = ("en_attente", "en_cours", "offre", "refusee")
CANCELLABLE = ("en_attente", "en_cours", "offre")  # by the client
CONVERTIBLE = {"stock": OPEN, "web": ("acceptee",)}
PER_MINUTE = 10  # requests sent, per client
MAX_LISTED = 300
CLIENT_HIDDEN = ("_id", "user_id", "admin_note", "open_key")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def open_key(doc: dict) -> str:
    item = doc["items"][0]
    who = doc["user_id"] or "tel:" + re.sub(r"\D", "", doc["customer"]["phone"])[-8:]
    return f"{who}:{item['product_id']}:{item['option'].lower()}"


def client_view(doc: dict) -> dict:
    out = {k: v for k, v in doc.items() if k not in CLIENT_HIDDEN}
    out["history"] = [{**h, "by": "client" if h["by"] == "client" else "wmarket"} for h in doc["history"]]
    if doc.get("offer"):
        out["offer"] = {k: v for k, v in doc["offer"].items() if k != "by"}
    return out


async def new_number(db) -> str:
    for _ in range(10):
        number = f"PC-{random.randint(100000, 999999)}"
        if not await db.preorders.find_one({"number": number}, {"_id": 1}):
            break
    return number


async def create(db, kind: str, member: dict, items: List[dict], customer: dict, note: str,
                 by: str = "client", admin_note: str = "") -> dict:
    """`by`: the member of the team who enters it for the client; a sold-out product is then already being dealt with."""
    at = now_iso()
    status = "en_cours" if by != "client" and kind == "stock" else "en_attente"
    doc = {"id": str(uuid.uuid4()), "number": await new_number(db), "kind": kind, "status": status,
           "user_id": member["user_id"], "email": member.get("email", ""), "items": items, "customer": customer,
           "note": note.strip(), "admin_note": admin_note.strip(), "offer": None, "order": None, "created_at": at, "updated_at": at,
           "history": [{"status": status, "at": at, "by": by}]}
    if kind == "stock":
        doc["open_key"] = open_key(doc)
    try:
        await db.preorders.insert_one(dict(doc))
    except DuplicateKeyError:
        raise HTTPException(status_code=409, detail="Tu as déjà une précommande en cours pour cet article" if by == "client"
                            else "Ce client a déjà une précommande en cours pour cet article")
    return doc


async def get(db, preorder_id: str, user_id: Optional[str] = None) -> dict:
    doc = await db.preorders.find_one({"id": preorder_id, **({"user_id": user_id} if user_id else {})}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="Précommande introuvable")
    return doc


async def change(db, doc: dict, status: str, by: str, fields: Optional[dict] = None, offer_id: Optional[str] = None) -> dict:
    """Moves the request to `status`. Refused (409) when it is no longer as `doc`, or not with the offer `offer_id`."""
    at = now_iso()
    update: dict = {"$set": {**(fields or {}), "status": status, "updated_at": at},
                    "$push": {"history": {"status": status, "at": at, "by": by}}}
    if doc["kind"] == "stock":
        if status in OPEN:
            update["$set"]["open_key"] = open_key(doc)
        else:
            update["$unset"] = {"open_key": ""}
    flt = {"id": doc["id"], "status": doc["status"], **({"offer.id": offer_id} if offer_id else {})}
    try:
        out = await db.preorders.find_one_and_update(flt, update, projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    except DuplicateKeyError:
        raise HTTPException(status_code=409, detail="Le client a déjà une autre précommande en cours pour cet article")
    if not out:
        raise HTTPException(status_code=409, detail="La précommande a changé entre-temps, recharge la page")
    return out


# ---------- Shop ----------
async def set_status(db, doc: dict, status: str, by: str) -> dict:
    """The statuses the shop chooses by hand; an offer, its answer and an order set the others."""
    if status not in ("en_cours", "terminee", "annulee"):
        raise HTTPException(status_code=400, detail="Statut invalide")
    if doc["status"] == "convertie":
        raise HTTPException(status_code=409, detail="Une commande a déjà été créée : c'est elle qu'il faut suivre")
    if status == "terminee" and doc["status"] not in CONVERTIBLE[doc["kind"]]:
        raise HTTPException(status_code=409, detail="Le client n'a pas encore accepté d'offre" if doc["kind"] == "web"
                            else "Cette précommande n'est plus en cours")
    return doc if doc["status"] == status else await change(db, doc, status, by)


def build_offer(doc: dict, prices: List[Optional[float]], delivery_fee: float, eta: str, message: str, by: str, today: str) -> dict:
    """`prices`: unit price of each article, in the order of the request; None = cannot be found."""
    if doc["kind"] != "web":
        raise HTTPException(status_code=400, detail="Une offre répond à une demande de devis")
    if doc["status"] not in OFFERABLE:
        raise HTTPException(status_code=409, detail="Cette demande n'attend plus d'offre")
    if len(prices) != len(doc["items"]):
        raise HTTPException(status_code=400, detail="Indique un prix pour chaque article")
    if all(p is None for p in prices):
        raise HTTPException(status_code=400, detail="Aucun article disponible : annule plutôt la demande")
    try:
        datetime.strptime(eta, "%Y-%m-%d")
    except ValueError:
        raise HTTPException(status_code=400, detail="Date de réception invalide")
    if eta < today:
        raise HTTPException(status_code=400, detail="La date de réception estimée est déjà passée")
    subtotal = sum(p * i["qty"] for p, i in zip(prices, doc["items"]) if p is not None)
    return {"id": str(uuid.uuid4()), "prices": prices, "subtotal": round(subtotal, 3), "delivery_fee": delivery_fee,
            "total": round(subtotal + delivery_fee, 3), "eta": eta, "message": message.strip(), "at": now_iso(), "by": by}


async def listing(db, status: str, kind: str, q: str) -> dict:
    flt: dict = {**({"status": status} if status else {}), **({"kind": kind} if kind else {})}
    if q.strip():
        rx = {"$regex": re.escape(q.strip()), "$options": "i"}
        flt["$or"] = [{k: rx} for k in ("number", "email", "customer.full_name", "customer.phone", "items.name", "items.ref", "items.url")]
    items = await db.preorders.find(flt, {"_id": 0}).sort("created_at", -1).to_list(MAX_LISTED)
    return {"items": await with_stock(db, items), "counts": await counts(db, kind)}


async def counts(db, kind: str = "") -> dict:
    found = {d["_id"]: d["n"] async for d in db.preorders.aggregate([
        {"$match": {"kind": kind} if kind else {}}, {"$group": {"_id": "$status", "n": {"$sum": 1}}}])}
    return {s: found.get(s, 0) for s in STATUSES}


async def with_stock(db, docs: List[dict]) -> List[dict]:
    """Adds `stock_now` to the requests about a product of the shop (None: it is no longer on sale)."""
    ids = list({d["items"][0]["product_id"] for d in docs if d["kind"] == "stock"})
    stock = {p["id"]: p.get("stock") or 0 async for p in db.products.find(
        {"id": {"$in": ids}, "status": {"$in": ["active", None]}, "is_deleted": {"$ne": True}}, {"_id": 0, "id": 1, "stock": 1})} if ids else {}
    return [{**d, "stock_now": stock.get(d["items"][0]["product_id"])} if d["kind"] == "stock" else d for d in docs]


# ---------- Order created from a pre-order ----------
def check_convertible(doc: dict, product_ids: set) -> None:
    if doc["status"] not in CONVERTIBLE[doc["kind"]]:
        raise HTTPException(status_code=409, detail="Cette précommande ne peut pas (ou plus) devenir une commande")
    if doc["kind"] == "stock" and doc["items"][0]["product_id"] not in product_ids:
        raise HTTPException(status_code=400, detail="La commande ne contient pas l'article précommandé")


async def release(db, doc: dict) -> None:
    """The order was not saved: the request goes back to what it was before change(…, 'convertie')."""
    await db.preorders.update_one({"id": doc["id"], "status": "convertie"}, {"$set": doc})
