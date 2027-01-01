"""Pre-orders (collection preorders): requests that are not orders, kept apart from them until the shop creates one.

Two kinds:
- `stock`: a product of the shop that is out of stock. One open request per client, product and size (`open_key`).
- `web`: one or more articles found on other sites, given by their links. The shop answers with an offer (price of each
  article, delivery, estimated date), which the client accepts or refuses.

A `web` request says where it comes from (`site`), with the link of the shared cart (`cart_url`) and the prices read there (`site_price`,
`site_currency`): with the rates of the shop they give an estimate in dinars, which also fills the offer. Only the offer counts.

The shop can also enter one for a client (`user_id`: their account, None without one). A client without an account
cannot answer an offer online: the shop records the answer they gave.

A pre-order never touches the stock, the revenue or the loyalty points: only the order created from it does (`convertie`).
Every status change is conditional on the status that was read, so two people cannot answer the same request differently.
"""
import math
import random
import re
import uuid
from datetime import datetime, timezone
from typing import List, Optional
from urllib.parse import urlsplit

from fastapi import HTTPException
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

KINDS = ("stock", "web")
SITES = ("shein", "amazon", "autre")
SITE_HOSTS = {"shein": r"(.+\.)?shein\.(com|co\.uk|tw|se|in|com\.[a-z]{2})",
              "amazon": r"(.+\.)?amazon\.(com|[a-z]{2}|co\.[a-z]{2}|com\.[a-z]{2})|amzn\.(to|eu|asia)|a\.co"}
PHOTO_RX = r"^$|^https://([a-z0-9-]+\.)*(ltwebstatic|shein)\.com/[^\s\"'<>\\]+$"  # photos copied from a cart (same in webCarts.js)
CURRENCIES = ("EUR", "USD", "SAR", "AED", "GBP", "TND")
PRICING_ID, PRICING = "preorder_pricing", {
    "rates": {"EUR": 5.0}, "exchange": {"EUR": 3.33}, "service_percent": 0.0, "delivery_fee": 8.0}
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
                 by: str = "client", admin_note: str = "", extra: Optional[dict] = None) -> dict:
    """`by`: the member of the team who enters it for the client; a sold-out product is then already being dealt with."""
    at = now_iso()
    status = "en_cours" if by != "client" and kind == "stock" else "en_attente"
    doc = {"id": str(uuid.uuid4()), "number": await new_number(db), "kind": kind, "status": status,
           "user_id": member["user_id"], "email": member.get("email", ""), "items": items, "customer": customer,
           "note": note.strip(), "admin_note": admin_note.strip(), "offer": None, "order": None, "created_at": at, "updated_at": at,
           "history": [{"status": status, "at": at, "by": by}], **(extra or {})}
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
    flt = {"id": doc["id"], "status": doc["status"], **({"offer.id": offer_id} if offer_id else {}),
           **({"items": doc["items"]} if status == "offre" else {})}  # the prices of an offer follow these very articles
    try:
        out = await db.preorders.find_one_and_update(flt, update, projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    except DuplicateKeyError:
        raise HTTPException(status_code=409, detail="Le client a déjà une autre précommande en cours pour cet article")
    if not out:
        raise HTTPException(status_code=409, detail="La précommande a changé entre-temps, recharge la page")
    return out


async def delete(db, preorder_id: str, status: str) -> dict:
    """Removes the request for good. Refused (409) when it is no longer in the `status` that was on screen: the client may just have accepted
    its offer. The order created from it, if any, stays as it is."""
    doc = await db.preorders.find_one_and_delete({"id": preorder_id, "status": status}, projection={"_id": 0})
    if not doc:
        await get(db, preorder_id)  # 404 when it is already gone
        raise HTTPException(status_code=409, detail="La précommande a changé entre-temps, recharge la page")
    return doc


# ---------- Carts of other sites ----------
def site_of(url: str) -> str:
    try:
        host = (urlsplit(url).hostname or "").lower()
    except ValueError:
        return "autre"
    return next((site for site, rx in SITE_HOSTS.items() if re.fullmatch(rx, host)), "autre")


async def pricing(db) -> dict:
    """`rates`: dinars the shop asks for one unit of each currency; `exchange`: what that unit is worth, for the team only.
    Then its service and its delivery."""
    doc = await db.settings.find_one({"_id": PRICING_ID}) or {}
    return {**PRICING, **{k: doc[k] for k in PRICING if k in doc}, "currencies": list(CURRENCIES)}


def to_tenth(n: float) -> float:
    """Half goes up, as in the browser (webCarts.js): with round(), the offer could differ from the estimate the client saw."""
    return math.floor((n + 2 ** -52) * 10 + 0.5) / 10


def estimate(items: List[dict], rules: dict) -> Optional[dict]:
    """{totals: {currency: amount}, prices: [dinars of one piece, service included, or None], missing, subtotal, delivery_fee, total}.
    `total` is None while a price or a rate is missing: a part of the cart would look like the whole."""
    if not any(i.get("site_price") for i in items):
        return None
    rates, totals, prices = {**rules["rates"], "TND": 1}, {}, []
    for i in items:
        price, currency = i.get("site_price"), i.get("site_currency")
        if price:
            totals[currency] = round(totals.get(currency, 0) + price * i["qty"], 2)
        rate = rates.get(currency)
        prices.append(max(0.1, to_tenth(price * rate * (1 + rules["service_percent"] / 100))) if price and rate else None)
    missing = prices.count(None)
    subtotal = None if missing else round(sum(p * i["qty"] for p, i in zip(prices, items)), 3)
    return {"totals": totals, "prices": prices, "missing": missing, "subtotal": subtotal, "delivery_fee": rules["delivery_fee"],
            "total": None if missing else round(subtotal + rules["delivery_fee"], 3),
            "rates": {c: rates[c] for c in totals if c in rates}, "service_percent": rules["service_percent"]}


async def replace_items(db, doc: dict, items: List[dict], extra: dict) -> dict:
    """The shop corrects or completes the articles before its offer. An older offer, taken back, no longer matches them."""
    if doc["kind"] != "web":
        raise HTTPException(status_code=400, detail="Seuls les articles d'une demande de devis se modifient")
    out = await db.preorders.find_one_and_update({"id": doc["id"], "status": {"$in": list(OPEN)}, "updated_at": doc["updated_at"]},
                                                 {"$set": {"items": items, "offer": None, "updated_at": now_iso(), **extra}},
                                                 projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not out:
        raise HTTPException(status_code=409, detail="Une offre est déjà partie ou la demande a changé : recharge la page")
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


async def listing(db, status: str, kind: str, q: str, site: str = "") -> dict:
    flt: dict = {"kind": kind} if kind else {}
    if site:
        flt.update({"kind": "web", "site": {"$in": [None, site]} if site == "autre" else site})
    if q.strip():
        rx = {"$regex": re.escape(q.strip()), "$options": "i"}
        flt["$or"] = [{k: rx} for k in ("number", "email", "customer.full_name", "customer.phone", "items.name", "items.ref", "items.url", "cart_url")]
    items = await db.preorders.find({**flt, **({"status": status} if status else {})}, {"_id": 0}).sort("created_at", -1).to_list(MAX_LISTED)
    return {"items": await with_stock(db, items), "counts": await counts(db, flt)}


async def counts(db, flt: dict) -> dict:
    found = {d["_id"]: d["n"] async for d in db.preorders.aggregate([
        {"$match": flt}, {"$group": {"_id": "$status", "n": {"$sum": 1}}}])}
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
