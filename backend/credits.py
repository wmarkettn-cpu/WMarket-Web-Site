"""Client credit: an existing order paid later, by instalments or freely (collections credit_clients, credits).

- A client file (`credit_clients`) belongs to an account (`user_id`) or to nobody (phone, shop counter). It holds the
  credit limit; None = the default one of the settings; no default = no limit. `allowed`: the shop lets this client ask
  for a credit themselves (at checkout or from their orders). So can any client whose order is delivered in one of the
  `open_areas` of the settings, or collected at the shop, unless they are blocked. The team can always enter a request.
- A credit comes from an order, one at a time per order (`active_order_id`), except those taken from the shop's old Excel file
  (credit_import.py) and those entered for an article that is not on the site (open_direct): they have no order (`order_id`
  None), and `article` says what was sold. An order's credit starts as a request (« demande »);
  `split`: the client asked for 2, 3 or 4 payments, among what the settings offer; the team sets the real dates.
  Once accepted, `orders.credit` holds the part of the order that is not collected at delivery (settlements.cash_due).
- balance = amount − waived − paid, kept on the document. A payment is never deleted alone: a mistake is cancelled, with its
  reason. Only deleting a credit, or its order, for good erases them (delete, delete_for_order).
- `installments` cover what was left when the plan was made: `plan_base` is what had been paid before it. Payments settle
  the oldest instalment first, so what is late is always computed, never stored.
- Every change goes through save(): it is refused if the credit moved since it was read (`rev`). A double click cannot
  record a payment twice.
- The sale counts in the profits on the day of the delivery, as any other: a payment of a credit is not a sale.
"""
import re
import unicodedata
import uuid
from datetime import date, timedelta
from typing import Dict, List, Optional

import gridfs
from motor.motor_asyncio import AsyncIOMotorGridFSBucket
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

try:
    from backend.risk import phone_key
    from backend.settlements import RETURNED, cash_due, day, money, now_iso
except ModuleNotFoundError:
    from risk import phone_key
    from settlements import RETURNED, cash_due, day, money, now_iso

STATUSES = {"demande": "En attente", "active": "En cours", "soldee": "Soldé", "refusee": "Refusé", "annulee": "Annulé"}
METHODS = {"especes": "Espèces", "carte": "Carte bancaire", "virement": "Virement", "cheque": "Chèque", "mobile": "Paiement mobile", "autre": "Autre"}
DOC_TYPES = {"facture": "Facture", "contrat": "Contrat signé", "identite": "Pièce d'identité", "paiement": "Preuve de paiement", "autre": "Autre"}
LIVE = ("demande", "active", "soldee")  # the order cannot get another credit
REQUESTABLE = ("en_attente", "confirmee", "en_preparation")  # a client asks before the parcel leaves
LIVE_PARCEL = ("sending", "sent", "unknown")
NOT_COLLECTING = [*RETURNED, 6]  # returned, or deleted at the carrier
MAX_INSTALLMENTS, MAX_FILES, MAX_FILE_BYTES = 36, 20, 4 * 1024 * 1024  # Vercel refuses request bodies over 4.5 MB
SETTINGS_ID = "credits"
DEFAULTS = {"open_areas": ["Kelibia"], "default_limit": None, "auto_reminders": True, "remind_before": 3, "remind_every": 7,
            "split_counts": [2, 3, 4], "split_min": 0}
NOT_ALLOWED = "Le paiement à crédit n'est pas ouvert sur ton compte : contacte la boutique"
CHANGED = "Ce crédit a été modifié entre-temps : recharge la page"


class CreditError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status, self.detail = status, detail


def dt(n) -> str:
    return f"{n or 0:,.3f}".rstrip("0").rstrip(".").replace(",", " ") + " DT"


def fr(d: Optional[str]) -> str:
    return "/".join(reversed((d or "")[:10].split("-")))


def subject(c: dict) -> str:
    """What the credit is about: its order, or the article of a credit without order."""
    return c["order_number"] or c.get("article") or ""


def event(by: str, action: str, **extra) -> dict:
    return {"at": now_iso(), "by": by, "action": action, **extra}


async def load_settings(db) -> dict:
    s = await db.settings.find_one({"_id": SETTINGS_ID}) or {}
    return {k: s.get(k, v) for k, v in DEFAULTS.items()}


async def save_settings(db, values: dict) -> dict:
    await db.settings.update_one({"_id": SETTINGS_ID}, {"$set": {k: values[k] for k in DEFAULTS}}, upsert=True)
    return await load_settings(db)


# ---------- Figures of one credit ----------
def schedule(c: dict, today: str) -> List[dict]:
    """The instalments with what is paid of each: the oldest are settled first."""
    left, rows = money(c["paid"] - c["plan_base"]), []
    for i in c["installments"]:
        paid = max(0.0, min(left, i["amount"]))
        left = money(left - paid)
        rest = money(i["amount"] - paid)
        status = "payee" if rest <= 0 else "retard" if i["due"] < today else "partielle" if paid else "a_venir"
        rows.append({"due": i["due"], "amount": i["amount"], "paid": money(paid), "rest": rest, "status": status})
    return rows


def view(c: dict, today: str) -> dict:
    out = {k: v for k, v in c.items() if k not in ("_id", "active_order_id", "reminded")}
    out["rows"] = rows = schedule(c, today) if c["status"] in ("active", "soldee") else []
    waiting = [r for r in rows if r["rest"] > 0]
    if c["status"] == "active" and c["mode"] == "libre" and c.get("due_date"):
        waiting = [{"due": c["due_date"], "rest": c["balance"]}]
    late = [r for r in waiting if r["due"] < today] if c["status"] == "active" else []
    coming = [r for r in waiting if r["due"] >= today]
    out["late_amount"] = money(sum(r["rest"] for r in late))
    out["late_since"] = late[0]["due"] if late else None
    out["late_days"] = (date.fromisoformat(today) - date.fromisoformat(late[0]["due"])).days if late else 0
    out["next_due"] = {"due": coming[0]["due"], "amount": coming[0]["rest"]} if coming else None
    return out


def client_view(c: dict, today: str) -> dict:
    """What the client sees of their own credit: no internal note, no team member, no cancelled payment."""
    v = view(c, today)
    keep = ("id", "number", "order_id", "order_number", "status", "amount", "waived", "paid", "balance", "mode", "due_date", "rows",
            "next_due", "late_amount", "late_since", "created_at", "refusal", "split", "order_total", "article")
    return {**{k: v.get(k) for k in keep},
            "payments": [{k: p[k] for k in ("id", "date", "amount", "method")} for p in c["payments"] if not p.get("cancelled")]}


def check_plan(mode: str, installments: List[dict], due_date: Optional[str], total: float, today: str) -> dict:
    if mode == "libre":
        if due_date and due_date < today:
            raise CreditError(400, "La date limite est déjà passée")
        return {"mode": mode, "installments": [], "due_date": due_date}
    if not installments:
        raise CreditError(400, "Ajoute au moins une échéance")
    rows = sorted(({"due": i["due"], "amount": money(i["amount"])} for i in installments), key=lambda i: i["due"])
    if rows[0]["due"] < today:
        raise CreditError(400, "Une échéance est déjà passée")
    if len({r["due"] for r in rows}) < len(rows):
        raise CreditError(400, "Deux échéances tombent le même jour")
    if any(r["amount"] <= 0 for r in rows):
        raise CreditError(400, "Une échéance est à 0 DT")
    planned = money(sum(r["amount"] for r in rows))
    if planned != money(total):
        raise CreditError(400, f"Le total des échéances ({dt(planned)}) doit être égal au montant à payer ({dt(total)})")
    return {"mode": mode, "installments": rows, "due_date": None}


# ---------- Client files ----------
def clean_client(values: dict) -> dict:
    out = {k: (" ".join(v.split()) if k != "note" else v.strip()) if isinstance(v, str) else v for k, v in values.items()}
    out["email"], out["phone_key"] = (out.get("email") or "").lower(), phone_key(out.get("phone"))
    return out


async def get_client(db, client_id: str) -> dict:
    c = await db.credit_clients.find_one({"id": client_id}, {"_id": 0})
    if not c:
        raise CreditError(404, "Fiche client introuvable")
    return c


async def save_client(db, values: dict, by: str, client_id: Optional[str] = None) -> dict:
    values = clean_client(values)
    try:
        if client_id:
            values.update(updated_at=now_iso(), updated_by=by)
            c = await db.credit_clients.find_one_and_update({"id": client_id}, {"$set": values}, projection={"_id": 0},
                                                            return_document=ReturnDocument.AFTER)
            if not c:
                raise CreditError(404, "Fiche client introuvable")
            await db.credits.update_many({"client_id": client_id}, {"$set": {"client_name": c["name"], "client_phone": c["phone"]}})
            return c
        doc = {"id": str(uuid.uuid4()), "user_id": None, "name": "", "phone": "", "email": "", "address": "", "note": "", "limit": None,
               "blocked": False, "allowed": False, **values, "created_at": now_iso(), "created_by": by}
        await db.credit_clients.insert_one(dict(doc))
        return doc
    except DuplicateKeyError:
        raise CreditError(409, "Ce compte a déjà une fiche client")


def _words(text) -> str:
    plain = "".join(ch for ch in unicodedata.normalize("NFKD", str(text or "")) if not unicodedata.combining(ch))
    return f" {' '.join(re.findall(r'[^\W_]+', plain.lower()))} "


def in_areas(customer: Optional[dict], areas: List[str]) -> bool:
    """Is this address in one of the areas? Same rule as inAreas (frontend/src/lib/api.js): the street does not count,
    « Route de Kélibia » is not in Kélibia."""
    where = [_words((customer or {}).get(k)) for k in ("locality", "delegation", "city")]
    return any(_words(a).strip() and _words(a) in w for a in areas for w in where)


async def access(db, user_id: str) -> dict:
    """`open`: the shop put this account on the list. `areas`: where their orders may be paid on credit without that."""
    f = await db.credit_clients.find_one({"user_id": user_id}, {"_id": 0, "allowed": 1, "blocked": 1}) or {}
    if f.get("blocked"):
        return {"open": False, "areas": [], "splits": [], "split_min": 0}
    cfg = await load_settings(db)
    return {"open": bool(f.get("allowed")), "areas": cfg["open_areas"], "splits": sorted(set(cfg["split_counts"])), "split_min": cfg["split_min"]}


async def check_split(db, split: int, total: float) -> None:
    """A payment in several times follows the conditions of the settings."""
    cfg = await load_settings(db)
    if split not in cfg["split_counts"]:
        raise CreditError(400, f"Le paiement en {split} fois n'est pas proposé")
    if total < cfg["split_min"]:
        raise CreditError(400, f"Le paiement en plusieurs fois est possible à partir de {dt(cfg['split_min'])}")


async def may_ask(db, user_id: str, order: dict) -> bool:
    """`order`: its customer and its pickup_point. Collected at the shop, it counts as delivered in an open town.
    Same rule as mayAskCredit (frontend/src/lib/api.js)."""
    a = await access(db, user_id)
    at_shop = (order.get("pickup_point") or {}).get("type") == "boutique"
    return a["open"] or (at_shop and bool(a["areas"])) or in_areas(order.get("customer"), a["areas"])


async def allow(db, client_id: str, allowed: bool, by: str) -> dict:
    c = await get_client(db, client_id)
    if allowed and not c.get("user_id"):
        raise CreditError(400, "Cette fiche n'a pas de compte sur le site : rattache d'abord un compte")
    if allowed and c.get("blocked"):
        raise CreditError(409, "Le crédit est bloqué pour ce client (voir sa fiche)")
    return await save_client(db, {**{k: c[k] for k in ("name", "phone", "email")}, "allowed": allowed}, by, client_id)


async def delete_client(db, client_id: str) -> dict:
    c = await get_client(db, client_id)
    if await db.credits.find_one({"client_id": client_id}, {"_id": 1}):
        raise CreditError(409, "Cette fiche a des crédits : elle reste dans l'historique")
    await db.credit_clients.delete_one({"id": client_id})
    return c


async def client_for(db, order: dict, by: str, staff: bool) -> dict:
    """The file of an order's client, created if needed. A client who asks alone is never attached to an existing file
    from the phone they typed: only the team may join an account to a file made without one."""
    uid, who = order.get("user_id"), order.get("customer") or {}
    key = phone_key(who.get("phone"))
    if uid and (found := await db.credit_clients.find_one({"user_id": uid}, {"_id": 0})):
        return found
    if key and staff:
        found = await db.credit_clients.find_one({"phone_key": key, **({"user_id": None} if uid else {})}, {"_id": 0}, sort=[("created_at", 1)])
        if found and uid:
            return await save_client(db, {**{k: found[k] for k in ("name", "phone", "email")}, "user_id": uid}, by, found["id"])
        if found:
            return found
    address = ", ".join(filter(None, (who.get(k) for k in ("address", "locality", "delegation", "city"))))
    try:
        return await save_client(db, {"user_id": uid, "name": who.get("full_name", ""), "phone": who.get("phone", ""),
                                      "email": order.get("email", ""), "address": address}, by)
    except CreditError:  # created by a concurrent request
        if uid and (found := await db.credit_clients.find_one({"user_id": uid}, {"_id": 0})):
            return found
        raise


def limit_of(client: dict, cfg: dict) -> Optional[float]:
    return client["limit"] if client.get("limit") is not None else cfg["default_limit"]


async def balances(db, match: dict) -> Dict[str, float]:
    """{client id: what they still owe}"""
    return {d["_id"]: money(d["n"]) async for d in db.credits.aggregate([
        {"$match": {"status": "active", **match}}, {"$group": {"_id": "$client_id", "n": {"$sum": "$balance"}}}])}


async def same_phone(db, client: dict) -> List[dict]:
    """Other files with this phone number: maybe the same person, whose debt would otherwise go unseen."""
    if not client.get("phone_key"):
        return []
    others = await db.credit_clients.find({"phone_key": client["phone_key"], "id": {"$ne": client["id"]}}, {"_id": 0, "id": 1, "name": 1}).to_list(10)
    owed = await balances(db, {"client_id": {"$in": [o["id"] for o in others]}}) if others else {}
    return [{**o, "balance": owed.get(o["id"], 0)} for o in others]


async def standing(db, client: dict) -> dict:
    """What decides an acceptance: limit, what is owed, what is left."""
    limit = limit_of(client, await load_settings(db))
    owed = (await balances(db, {"client_id": client["id"]})).get(client["id"], 0)
    return {"limit": limit, "balance": owed, "available": None if limit is None else money(max(0, limit - owed)),
            "same_phone": await same_phone(db, client)}


async def clients(db, q: str, today: str, allowed: bool = False) -> List[dict]:
    flt = {}
    if q.strip():
        rx = {"$regex": re.escape(q.strip()), "$options": "i"}
        flt = {"$or": [{"name": rx}, {"phone": rx}, {"email": rx}, *([{"phone_key": k}] if (k := phone_key(q)) else [])]}
    if allowed:
        flt["allowed"] = True
    found = await db.credit_clients.find(flt, {"_id": 0, "messages": 0}).sort("created_at", -1).to_list(500)
    cfg, by_client = await load_settings(db), {}
    async for c in db.credits.find({"client_id": {"$in": [x["id"] for x in found]}, "status": {"$in": list(LIVE)}}, {"_id": 0, "history": 0}):
        by_client.setdefault(c["client_id"], []).append(view(c, today))
    out = []
    for x in found:
        mine = by_client.get(x["id"], [])
        out.append({**x, "effective_limit": limit_of(x, cfg), "credits": len(mine), "balance": money(sum(c["balance"] for c in mine if c["status"] == "active")),
                    "late_amount": money(sum(c["late_amount"] for c in mine))})
    return sorted(out, key=lambda x: (-x["late_amount"], -x["balance"]))


# ---------- Orders ----------
ORDER_FIELDS = {"_id": 0, "id": 1, "number": 1, "status": 1, "total": 1, "created_at": 1, "customer": 1, "email": 1, "user_id": 1, "credit": 1,
                "cash_collected": 1, "whatsapp_consent": 1, "pickup_point": 1}


async def eligible_orders(db, q: str) -> List[dict]:
    flt: dict = {"status": {"$ne": "annulee"}, "credit": None, "cash_collected": None, "total": {"$gt": 0}}
    if q.strip():
        rx = {"$regex": re.escape(q.strip()), "$options": "i"}
        flt["$or"] = [{"number": rx}, {"customer.full_name": rx}, {"customer.phone": rx}]
    found = await db.orders.find(flt, ORDER_FIELDS).sort("created_at", -1).to_list(40)
    taken = set(await db.credits.distinct("active_order_id", {"active_order_id": {"$in": [o["id"] for o in found]}}))
    return [{"id": o["id"], "number": o["number"], "status": o["status"], "total": o["total"], "created_at": o["created_at"],
             "client": o["customer"]["full_name"], "phone": o["customer"]["phone"], "account": bool(o.get("user_id"))} for o in found if o["id"] not in taken][:20]


async def requests_of(db, order_ids: List[str]) -> Dict[str, dict]:
    """{order id: its request not answered yet}"""
    return {c["active_order_id"]: {"id": c["id"], "number": c["number"], "split": c.get("split")} async for c in db.credits.find(
        {"active_order_id": {"$in": order_ids}, "status": "demande"}, {"_id": 0, "id": 1, "number": 1, "split": 1, "active_order_id": 1})}


async def check_parcels(db, order: dict) -> None:
    """The carrier collects the amount given with the parcel: it must be what the client has to pay at the door."""
    due = cash_due(order)
    async for s in db.shipments.find({"order_id": order["id"], "status": {"$in": list(LIVE_PARCEL)}, "state_code": {"$nin": NOT_COLLECTING}},
                                     {"_id": 0, "payload.Produit.prix": 1, "barcode": 1}):
        asked = ((s.get("payload") or {}).get("Produit") or {}).get("prix")
        asked = order["total"] if asked is None else asked
        if abs(asked - due) > 0.001:
            raise CreditError(409, f"Le colis {s.get('barcode') or ''} est chez le transporteur avec {dt(asked)} à encaisser, au lieu de {dt(due)} : "
                                   "annule d'abord l'expédition")


async def hold(db, order_id: str) -> str:
    """Why an order cannot be cancelled: the client has already paid part of its credit."""
    c = await db.credits.find_one({"active_order_id": order_id, "paid": {"$gt": 0}}, {"_id": 0, "number": 1, "paid": 1})
    return (f"Le client a déjà payé {dt(c['paid'])} sur le crédit {c['number']} : rembourse-le et annule ces paiements dans « Crédits » d'abord") if c else ""


async def close_for_order(db, order_id: str, by: str, reason: str) -> None:
    """The order was cancelled: its credit, never paid, goes with it."""
    c = await db.credits.find_one_and_update(
        {"active_order_id": order_id, "paid": 0},
        {"$set": {"status": "annulee", "balance": 0, "updated_at": now_iso()}, "$unset": {"active_order_id": ""}, "$inc": {"rev": 1},
         "$push": {"history": event(by, "annulation", note=reason)}})
    if c:
        await db.orders.update_one({"id": order_id, "credit.id": c["id"]}, {"$unset": {"credit": ""}})


async def of_order(db, order_id: str) -> List[dict]:
    """Every credit of an order, the refused and cancelled ones included."""
    return await db.credits.find({"order_id": order_id}, {"_id": 0, "id": 1, "number": 1, "status": 1, "amount": 1, "paid": 1, "documents": 1}).to_list(100)


async def delete_for_order(db, order_id: str) -> List[dict]:
    """The order is deleted for good: its credits go with it, with their payments, documents and notifications."""
    gone = await of_order(db, order_id)
    if gone:
        await db.credits.delete_many({"order_id": order_id})
        await _forget(db, gone)
    return gone


async def _forget(db, gone: List[dict]) -> None:
    """What deleted credits leave behind: their documents, and the news on the client's account."""
    await db.notifications.delete_many({"order_id": {"$in": [f"credit:{c['id']}" for c in gone]}})
    for c in gone:
        for a in c.get("documents") or []:
            await _drop(db, a["id"])


# ---------- Life of a credit ----------
async def get(db, credit_id: str) -> dict:
    c = await db.credits.find_one({"id": credit_id}, {"_id": 0})
    if not c:
        raise CreditError(404, "Crédit introuvable")
    return c


async def current(db, credit_id: str, rev: int, *statuses: str) -> dict:
    """The credit as the person saw it when they pressed the button."""
    c = await get(db, credit_id)
    if c["rev"] != rev:
        raise CreditError(409, CHANGED)
    if c["status"] not in statuses:
        raise CreditError(409, f"Action impossible : ce crédit est « {STATUSES[c['status']]} »")
    return c


async def save(db, c: dict, changes: dict, *events: dict, unset: tuple = ()) -> dict:
    out = await db.credits.find_one_and_update(
        {"id": c["id"], "rev": c["rev"]},
        {"$set": {**changes, "updated_at": now_iso()}, "$inc": {"rev": 1}, "$push": {"history": {"$each": list(events)}},
         **({"$unset": {k: "" for k in unset}} if unset else {})},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not out:
        raise CreditError(409, CHANGED)
    return out


async def next_number(db) -> str:
    n = await db.counters.find_one_and_update({"_id": "credits"}, {"$inc": {"n": 1}}, upsert=True, return_document=ReturnDocument.AFTER)
    return f"CR-{n['n']:05d}"


async def request(db, order_id: str, by: str, message: str = "", user_id: Optional[str] = None, split: Optional[int] = None) -> dict:
    """A credit request on an existing order: by its client (`user_id`), or entered by the shop."""
    order = await db.orders.find_one({"id": order_id, **({"user_id": user_id} if user_id else {})}, ORDER_FIELDS)
    if not order:
        raise CreditError(404, "Commande introuvable")
    if order["status"] == "annulee" or order["total"] <= 0:
        raise CreditError(409, "Pas de crédit sur une commande annulée ou sans montant")
    if order.get("cash_collected"):
        raise CreditError(409, "Cette commande est déjà encaissée")
    if user_id:
        if not await may_ask(db, user_id, order):
            raise CreditError(403, NOT_ALLOWED)
        if order["status"] not in REQUESTABLE:
            raise CreditError(409, "Cette commande est déjà expédiée : contacte la boutique")
        if split:
            await check_split(db, split, order["total"])
    client = await client_for(db, order, by, staff=not user_id)
    if client.get("blocked"):
        raise CreditError(403, "Crédit indisponible : contacte la boutique" if user_id else "Ce client n'a plus droit au crédit (voir sa fiche)")
    doc = {"id": str(uuid.uuid4()), "number": await next_number(db), "client_id": client["id"], "user_id": order.get("user_id"),
           "client_name": client["name"], "client_phone": client["phone"], "order_id": order["id"], "active_order_id": order["id"], "order_number": order["number"],
           "order_total": order["total"], "source": "client" if user_id else "admin", "message": message, "split": split, "status": "demande", "amount": 0, "waived": 0, "paid": 0,
           "balance": 0, "mode": "libre", "installments": [], "plan_base": 0, "due_date": None, "payments": [], "documents": [], "messages": [], "reminded": [],
           "refusal": "", "rev": 1, "created_at": now_iso(), "created_by": by, "history": [event(by, "demande", amount=order["total"], note=" · ".join(filter(None, (f"En {split} fois" if split else "", message))))]}
    try:
        await db.credits.insert_one(dict(doc))
    except DuplicateKeyError:
        raise CreditError(409, "Cette commande a déjà un crédit ou une demande")
    doc.pop("active_order_id")
    return doc


async def accept(db, credit_id: str, rev: int, plan: dict, by: str, today: str) -> dict:
    """plan: amount, mode, installments, due_date, override (over the limit), note."""
    c = await current(db, credit_id, rev, "demande")
    client = await get_client(db, c["client_id"])
    if client.get("blocked"):
        raise CreditError(403, "Ce client n'a plus droit au crédit (voir sa fiche)")
    order = await db.orders.find_one({"id": c["order_id"]}, ORDER_FIELDS)
    if not order or order["status"] == "annulee":
        raise CreditError(409, "La commande de cette demande est annulée")
    amount = money(plan["amount"])
    if amount > order["total"]:
        raise CreditError(400, f"Le crédit ne peut pas dépasser le total de la commande ({dt(order['total'])})")
    fields = check_plan(plan["mode"], plan["installments"], plan["due_date"], amount, today)
    s = await standing(db, client)
    over = s["limit"] is not None and money(s["balance"] + amount) > s["limit"]
    if over and not plan["override"]:
        raise CreditError(409, f"Plafond dépassé : {dt(s['balance'])} déjà dus + {dt(amount)}, pour un plafond de {dt(s['limit'])}")
    # The order as it was read: its client may be changing it at the same moment
    link = {"id": c["id"], "number": c["number"], "amount": amount}
    linked = await db.orders.find_one_and_update(
        {"id": order["id"], "total": order["total"], "status": order["status"], "credit": None, "cash_collected": None},
        {"$set": {"credit": link}}, projection=ORDER_FIELDS, return_document=ReturnDocument.AFTER)
    if not linked:
        raise CreditError(409, "La commande a changé ou vient d'être encaissée : recharge la page")
    try:
        await check_parcels(db, linked)
        return await save(db, c, {**fields, "status": "active", "amount": amount, "balance": amount, "order_total": order["total"], "accepted_at": now_iso()},
                          event(by, "acceptation", amount=amount, note=plan["note"], over_limit=over, **fields))
    except Exception:
        await db.orders.update_one({"id": order["id"], "credit.id": c["id"]}, {"$unset": {"credit": ""}})
        raise


async def open_direct(db, sale: dict, plan: dict, by: str, today: str) -> dict:
    """A credit without order, granted at once: the client has a file, the article is not on the site. No order is created, so
    neither the stock nor the profits move. sale: client_id, article, amount (the price), advance and method (received today).
    plan: as in accept(), for what is left after the advance."""
    client = await get_client(db, sale["client_id"])
    if client.get("blocked"):
        raise CreditError(403, "Ce client n'a plus droit au crédit (voir sa fiche)")
    amount, advance = money(sale["amount"]), money(sale["advance"])
    left = money(amount - advance)
    if left <= 0:
        raise CreditError(400, "L'avance doit être inférieure au prix : il ne reste rien à payer à crédit")
    fields = check_plan(plan["mode"], plan["installments"], plan["due_date"], left, today)
    s = await standing(db, client)
    over = s["limit"] is not None and money(s["balance"] + left) > s["limit"]
    if over and not plan["override"]:
        raise CreditError(409, f"Plafond dépassé : {dt(s['balance'])} déjà dus + {dt(left)}, pour un plafond de {dt(s['limit'])}")
    at, payments = now_iso(), []
    history = [event(by, "acceptation", amount=amount, note=plan["note"], over_limit=over, **fields)]
    if advance:
        p = {"id": str(uuid.uuid4()), "date": today, "amount": advance, "method": sale["method"], "reference": "", "note": "Avance",
             "by": by, "at": at, "balance_after": left}
        payments.append(p)
        history.append(event(by, "paiement", amount=advance, payment_id=p["id"], method=p["method"], note=p["note"]))
    doc = {"id": str(uuid.uuid4()), "number": await next_number(db), "client_id": client["id"], "user_id": client.get("user_id"),
           "client_name": client["name"], "client_phone": client["phone"], "order_id": None, "order_number": "", "article": sale["article"],
           "order_total": amount, "source": "admin", "message": "", "split": None, "status": "active", "amount": amount, "waived": 0, "paid": advance,
           "balance": left, **fields, "plan_base": advance, "payments": payments, "documents": [], "messages": [], "reminded": [], "refusal": "",
           "rev": 1, "created_at": at, "accepted_at": at, "created_by": by, "history": history}
    await db.credits.insert_one(dict(doc))
    return doc


async def refuse(db, credit_id: str, rev: int, reason: str, by: str) -> dict:
    c = await current(db, credit_id, rev, "demande")
    return await save(db, c, {"status": "refusee", "refusal": reason}, event(by, "refus", note=reason), unset=("active_order_id",))


async def withdraw(db, credit_id: str, user_id: str) -> dict:
    """The client takes their request back."""
    c = await get(db, credit_id)
    if c["user_id"] != user_id:
        raise CreditError(404, "Crédit introuvable")
    if c["status"] != "demande":
        raise CreditError(409, "La boutique a déjà répondu à cette demande")
    return await save(db, c, {"status": "annulee"}, event("client", "annulation"), unset=("active_order_id",))


async def replan(db, credit_id: str, rev: int, plan: dict, by: str, today: str) -> dict:
    """New dates for what is left to pay."""
    c = await current(db, credit_id, rev, "active")
    fields = check_plan(plan["mode"], plan["installments"], plan["due_date"], c["balance"], today)
    before = {k: c[k] for k in ("mode", "installments", "due_date")}
    return await save(db, c, {**fields, "plan_base": c["paid"], "reminded": []}, event(by, "echeancier", note=plan["note"], before=before, **fields))


async def pay(db, credit_id: str, rev: int, payment: dict, by: str, today: str) -> dict:
    c = await current(db, credit_id, rev, "active")
    amount = money(payment["amount"])
    if amount <= 0:
        raise CreditError(400, "Indique le montant reçu")
    if amount > c["balance"]:
        raise CreditError(400, f"Le paiement dépasse le solde restant ({dt(c['balance'])})")
    if payment["date"] > today:
        raise CreditError(400, "La date du paiement est dans le futur")
    p = {"id": str(uuid.uuid4()), **payment, "amount": amount, "by": by, "at": now_iso()}
    balance = money(c["balance"] - amount)
    p["balance_after"] = balance
    return await save(db, c, {"payments": [*c["payments"], p], "paid": money(c["paid"] + amount), "balance": balance,
                              **({"status": "soldee"} if balance == 0 else {})},
                      event(by, "paiement", amount=amount, payment_id=p["id"], method=p["method"], note=p["note"]),
                      *([event(by, "solde")] if balance == 0 else []))


async def cancel_payment(db, credit_id: str, rev: int, payment_id: str, reason: str, by: str, today: str) -> dict:
    """A payment entered by mistake, bounced or refunded: it stays in the list, crossed out."""
    c = await current(db, credit_id, rev, "active", "soldee")
    p = next((x for x in c["payments"] if x["id"] == payment_id), None)
    if not p or p.get("cancelled"):
        raise CreditError(404, "Paiement introuvable ou déjà annulé")
    paid = money(c["paid"] - p["amount"])
    changes = {"payments": [{**x, "cancelled": {"at": now_iso(), "by": by, "reason": reason}} if x["id"] == payment_id else x for x in c["payments"]],
               "paid": paid, "balance": money(c["balance"] + p["amount"]), "status": "active"}
    if paid < c["plan_base"]:  # paid before the present dates: they do not include it, so it is due again today
        changes["plan_base"] = paid
        if c["mode"] == "echeancier":
            owed = money(c["plan_base"] - paid)
            rows = {i["due"]: i["amount"] for i in c["installments"]}
            rows[today] = money(rows.get(today, 0) + owed)
            changes["installments"] = [{"due": d, "amount": a} for d, a in sorted(rows.items())]
    return await save(db, c, changes, event(by, "paiement_annule", amount=p["amount"], payment_id=payment_id, note=reason))


async def waive(db, credit_id: str, rev: int, amount: float, reason: str, by: str) -> dict:
    """Part of the debt is given up (returned article, commercial gesture): taken off the last instalments."""
    c = await current(db, credit_id, rev, "active")
    amount = money(amount)
    if amount <= 0 or amount > c["balance"]:
        raise CreditError(400, f"La remise doit être comprise entre 0 et le solde restant ({dt(c['balance'])})")
    left, rows = amount, []
    for i in reversed(c["installments"]):
        off = min(left, i["amount"])
        left = money(left - off)
        if i["amount"] - off > 0:
            rows.append({"due": i["due"], "amount": money(i["amount"] - off)})
    balance = money(c["balance"] - amount)
    return await save(db, c, {"waived": money(c["waived"] + amount), "balance": balance, "installments": rows[::-1], **({"status": "soldee"} if balance == 0 else {})},
                      event(by, "remise", amount=amount, note=reason), *([event(by, "solde")] if balance == 0 else []))


async def cancel(db, credit_id: str, rev: int, reason: str, by: str) -> dict:
    """A credit granted by mistake: the order is paid at delivery again."""
    c = await current(db, credit_id, rev, "active")
    if c["paid"] > 0:
        raise CreditError(409, "Des paiements sont enregistrés : annule-les d'abord")
    order = await db.orders.find_one({"id": c["order_id"]}, ORDER_FIELDS)
    if order:
        await check_parcels(db, {**order, "credit": None})
    out = await save(db, c, {"status": "annulee", "balance": 0}, event(by, "annulation", note=reason), unset=("active_order_id",))
    await db.orders.update_one({"id": c["order_id"], "credit.id": c["id"]}, {"$unset": {"credit": ""}})
    return out


async def delete(db, credit_id: str, rev: int) -> dict:
    """Erased for good, payments included. What it covered is due with the order again."""
    c = await current(db, credit_id, rev, *STATUSES)
    order = await db.orders.find_one({"id": c["order_id"], "credit.id": credit_id}, ORDER_FIELDS)
    if order and order["status"] != "livree":  # once delivered, the carrier has nothing left to collect
        await check_parcels(db, {**order, "credit": None})
    if not await db.credits.find_one_and_delete({"id": credit_id, "rev": rev}):
        raise CreditError(409, CHANGED)
    await db.orders.update_one({"id": c["order_id"], "credit.id": credit_id}, {"$unset": {"credit": ""}})
    await _forget(db, [c])
    return c


# ---------- Documents (private: never served by the public /api/files) ----------
def _fs(db) -> AsyncIOMotorGridFSBucket:
    return AsyncIOMotorGridFSBucket(db, bucket_name="credit_files")


async def _drop(db, file_id: str) -> None:
    try:
        await _fs(db).delete(file_id)
    except gridfs.NoFile:
        pass


async def attach(db, credit_id: str, kind: str, name: str, ctype: str, data: bytes, by: str) -> dict:
    await get(db, credit_id)
    a = {"id": str(uuid.uuid4()), "kind": kind, "name": re.sub(r"[\x00-\x1f\"\\/]+", " ", name or "").strip()[:120] or "document", "type": ctype,
         "size": len(data), "by": by, "at": now_iso()}
    await _fs(db).upload_from_stream_with_id(a["id"], a["name"], data)
    c = await db.credits.find_one_and_update(
        {"id": credit_id, f"documents.{MAX_FILES - 1}": {"$exists": False}},
        {"$push": {"documents": a, "history": event(by, "document_ajoute", note=a["name"])}, "$inc": {"rev": 1}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not c:
        await _drop(db, a["id"])
        raise CreditError(409, f"{MAX_FILES} documents au maximum par crédit")
    return c


async def _document(db, credit_id: str, file_id: str) -> dict:
    a = next((x for x in (await get(db, credit_id))["documents"] if x["id"] == file_id), None)
    if not a:
        raise CreditError(404, "Document introuvable")
    return a


async def read_document(db, credit_id: str, file_id: str) -> tuple:
    a = await _document(db, credit_id, file_id)
    try:
        return a, await (await _fs(db).open_download_stream(file_id)).read()
    except gridfs.NoFile:
        raise CreditError(404, "Document introuvable")


async def detach(db, credit_id: str, file_id: str, by: str) -> dict:
    a = await _document(db, credit_id, file_id)
    c = await db.credits.find_one_and_update(
        {"id": credit_id}, {"$pull": {"documents": {"id": file_id}}, "$push": {"history": event(by, "document_retire", note=a["name"])}, "$inc": {"rev": 1}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    await _drop(db, file_id)
    return c


# ---------- Lists and figures ----------
def matches(v: dict, status: str, q: str) -> bool:
    if status == "retard" and not v["late_amount"] or status and status != "retard" and v["status"] != status:
        return False
    text = " ".join(str(v.get(k) or "") for k in ("number", "order_number", "article", "client_name", "client_phone")).lower()
    return q.strip().lower() in text or bool((k := phone_key(q)) and k == phone_key(v["client_phone"]))


async def find(db, today: str, status: str = "", q: str = "", client_id: str = "") -> List[dict]:
    rows = [view(c, today) async for c in db.credits.find({"client_id": client_id} if client_id else {}, {"_id": 0}).sort("created_at", -1)]
    return [v for v in rows if matches(v, status, q)]


def light(v: dict) -> dict:
    return {k: x for k, x in v.items() if k not in ("history", "documents", "messages", "payments", "installments")}


def statistics(rows: List[dict], today: str) -> dict:
    granted = [c for c in rows if c["status"] in ("active", "soldee")]
    active = [c for c in granted if c["status"] == "active"]
    months, first = {}, date.fromisoformat(today).replace(day=1)
    for _ in range(12):
        months[first.isoformat()[:7]] = {"granted": 0.0, "paid": 0.0}
        first = (first - timedelta(days=1)).replace(day=1)

    def add(d: str, key: str, n: float) -> None:
        if d[:7] in months:
            months[d[:7]][key] = money(months[d[:7]][key] + n)
    ages = {"1-30": 0.0, "31-60": 0.0, "61-90": 0.0, "90+": 0.0}
    for c in granted:
        add(day(c["accepted_at"]), "granted", c["amount"])
        for p in c["payments"]:
            if not p.get("cancelled"):
                add(p["date"], "paid", p["amount"])
        if c["late_amount"]:
            d = c["late_days"]
            k = "1-30" if d <= 30 else "31-60" if d <= 60 else "61-90" if d <= 90 else "90+"
            ages[k] = money(ages[k] + c["late_amount"])
    soon = (date.fromisoformat(today) + timedelta(days=7)).isoformat()
    coming = [r for c in active for r in (c["rows"] or ([c["next_due"]] if c["next_due"] else [])) if today <= r["due"] <= soon and r.get("rest", 1) > 0]
    total = money(sum(c["amount"] for c in granted))
    paid = money(sum(c["paid"] for c in granted))
    due = money(sum(c["amount"] - c["waived"] for c in granted))
    late = [c for c in active if c["late_amount"]]
    debtors: Dict[str, dict] = {}
    for c in active:
        x = debtors.setdefault(c["client_id"], {"id": c["client_id"], "name": c["client_name"], "balance": 0.0, "late": 0.0})
        x["balance"], x["late"] = money(x["balance"] + c["balance"]), money(x["late"] + c["late_amount"])
    return {"granted": total, "count": len(granted), "paid": paid, "waived": money(sum(c["waived"] for c in granted)), "balance": money(sum(c["balance"] for c in active)),
            "active": len(active), "late": money(sum(c["late_amount"] for c in late)), "late_count": len(late), "rate": round(100 * paid / due) if due else 0,
            "soon": money(sum(r.get("rest", r["amount"]) for r in coming)), "soon_count": len(coming), "ages": ages,
            "debtors": sorted(debtors.values(), key=lambda x: -x["balance"])[:10],
            "by_month": [{"month": m, **v} for m, v in sorted(months.items())]}


async def overview(db, today: str, status: str, q: str) -> dict:
    rows = await find(db, today)
    counts = {k: sum(1 for c in rows if c["status"] == k) for k in STATUSES}
    shown = [light(c) for c in rows if matches(c, status, q)]
    return {"items": shown[:500], "total": len(shown), "counts": {**counts, "retard": sum(1 for c in rows if c["late_amount"])},
            "stats": statistics(rows, today), "settings": await load_settings(db)}


async def todo(db, today: str) -> int:
    """Requests to answer and credits that are late: the badge of the tab."""
    found = await db.credits.find({"status": {"$in": ["demande", "active"]}}, {"_id": 0, "history": 0}).to_list(None)
    return sum(1 for c in found if c["status"] == "demande" or view(c, today)["late_amount"])


async def detail(db, c: dict, today: str) -> dict:
    client = await get_client(db, c["client_id"])
    client.pop("messages", None)
    order = await db.orders.find_one({"id": c["order_id"]}, {**ORDER_FIELDS, "items": 1})
    return {**view(c, today), "client": {**client, **await standing(db, client)}, "order": order and {**order, "cash_due": cash_due(order)}}


# ---------- Message about all the credits of a client ----------
def summary(client: dict, rows: List[dict]) -> Optional[dict]:
    """Same shape as message(): where the client stands, all credits together. None when they owe nothing."""
    mine = sorted((v for v in rows if v["status"] == "active" and v["balance"] > 0), key=lambda v: v["created_at"])
    if not mine:
        return None
    total, late = dt(money(sum(v["balance"] for v in mine))), money(sum(v["late_amount"] for v in mine))
    count = f"{len(mine)} crédit{'s' if len(mine) > 1 else ''}"
    if late:
        point = f"{dt(late)} en retard depuis le {fr(min(v['late_since'] for v in mine if v['late_amount']))}"
    elif coming := [v["next_due"] for v in mine if v["next_due"]]:
        day = min(n["due"] for n in coming)
        point = f"prochain paiement de {dt(money(sum(n['amount'] for n in coming if n['due'] == day)))} au plus tard le {fr(day)}"
    else:
        point = "tu paies librement, à ton rythme"

    def line(v: dict) -> str:
        n = v["next_due"]
        when = (f", dont {dt(v['late_amount'])} en retard depuis le {fr(v['late_since'])}" if v["late_amount"]
                else f", prochain paiement de {dt(n['amount'])} au plus tard le {fr(n['due'])}" if n else "")
        return f"- {v['number']}{f' ({subject(v)})' if subject(v) else ''} : reste {dt(v['balance'])}{when}"
    text = "\n".join([f"Reste à payer au total : {total} ({count}).", f"{point[0].upper()}{point[1:]}.", "", *map(line, mine), "",
                      "Contacte-nous si tu as une question ou une difficulté."])
    return {"title": "Le point sur tes crédits WMARKET", "text": text, "template": "wmarket_credit_bilan",
            "params": [client["name"], count, total, point]}


async def last_contact(db, client: dict) -> dict:
    """The latest order of this client: its e-mail, and whether they accept WhatsApp messages."""
    ids = [i for i in await db.credits.distinct("order_id", {"client_id": client["id"]}) if i]
    who = [{"id": {"$in": ids}}, *([{"user_id": client["user_id"]}] if client.get("user_id") else [])]
    return await db.orders.find_one({"$or": who}, {"_id": 0, "email": 1, "whatsapp_consent": 1}, sort=[("created_at", -1)]) or {}


async def add_client_message(db, client_id: str, entry: dict) -> None:
    await db.credit_clients.update_one({"id": client_id}, {"$push": {"messages": {"$each": [entry], "$slice": -100}}})


# ---------- Reminders ----------
def reminder(v: dict, cfg: dict, today: str) -> Optional[tuple]:
    """(key, kind): one reminder before each date, then one every `remind_every` days while it is late."""
    if v["late_amount"]:
        return f"retard:{v['late_since']}:{(v['late_days'] - 1) // cfg['remind_every']}", "retard"
    n = v["next_due"]
    if n and n["due"] <= (date.fromisoformat(today) + timedelta(days=cfg["remind_before"])).isoformat():
        return f"rappel:{n['due']}", "rappel"
    return None


async def claim_reminders(db, today: str):
    """Each (credit, kind) to remind now. Marked one by one before sending: two runs never write twice to the same
    client, and a run that stops early leaves the others for the next one."""
    cfg = await load_settings(db)
    async for c in db.credits.find({"status": "active"}, {"_id": 0}):
        r = reminder(view(c, today), cfg, today)
        if not r or r[0] in c["reminded"]:
            continue
        got = await db.credits.find_one_and_update({"id": c["id"], "status": "active", "rev": c["rev"], "reminded": {"$ne": r[0]}},
                                                   {"$push": {"reminded": r[0]}}, projection={"_id": 0})
        if got:
            yield got, r[1]


MESSAGES = {  # kind: (title, text); the shop's own words are sent as they are (« libre »)
    "acceptation": ("Crédit {number} accepté", "Ton crédit de {amount} pour {about} est accepté. {advance}{next}"),
    "refus": ("Demande de crédit {number} refusée", "Ta demande de crédit pour la commande {order} n'a pas pu être acceptée. {reason}"),
    "paiement": ("Paiement reçu pour le crédit {number}", "Nous avons bien reçu ton paiement de {payment}. Reste à payer : {balance}."),
    "echeancier": ("Nouvel échéancier du crédit {number}", "Les dates de paiement de ton crédit ont changé. Reste à payer : {balance}. {next}"),
    "rappel": ("Rappel d'échéance du crédit {number}", "Un paiement de {due_amount} est à régler au plus tard le {due_date}. Reste à payer au total : {balance}."),
    "retard": ("Échéance en retard, crédit {number}", "Un paiement de {due_amount} est en retard depuis le {due_date}. Reste à payer au total : {balance}. "
                                                       "Contacte-nous si tu as une difficulté."),
}


def message(kind: str, v: dict, text: str = "", payment: Optional[dict] = None) -> dict:
    """{title, text, template, params}: the same news for the site, the e-mail and WhatsApp (templates of whatsapp.py)."""
    n = v["next_due"]
    late = v["late_amount"] > 0
    x = {"number": v["number"], "order": subject(v), "about": f"la commande {v['order_number']}" if v["order_number"] else f"« {subject(v)} »",
         "advance": f"Avance reçue : {dt(v['paid'])}, reste à payer : {dt(v['balance'])}. " if v["paid"] else "", "amount": dt(v["amount"]), "balance": dt(v["balance"]), "reason": v.get("refusal") or "",
         "payment": dt((payment or {}).get("amount")), "due_amount": dt(v["late_amount"] if late else (n or {}).get("amount", v["balance"])),
         "due_date": fr(v["late_since"] if late else (n or {}).get("due")),
         "next": f"Prochain paiement : {dt(n['amount'])} au plus tard le {fr(n['due'])}." if n else "Tu paies librement, à ton rythme."}
    if kind == "libre":
        return {"title": f"Message au sujet de ton crédit {v['number']}", "text": text, "template": "", "params": []}
    title, body = (t.format(**x).strip() for t in MESSAGES[kind])
    first = f"{dt(n['amount'])} le {fr(n['due'])}" if n else "montant libre"
    params = {"acceptation": [x["amount"], x["number"], first], "refus": [x["number"], x["order"]], "paiement": [x["payment"], x["number"], x["balance"]],
              "echeancier": [x["number"], x["balance"], first], "rappel": [x["number"], x["due_amount"], x["due_date"]],
              "retard": [x["number"], x["due_amount"], x["due_date"]]}[kind]
    return {"title": title, "text": body, "template": f"wmarket_credit_{kind}", "params": [v["client_name"], *params]}
