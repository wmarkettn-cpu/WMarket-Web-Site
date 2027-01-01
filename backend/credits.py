"""Client credit: an existing order paid later, by instalments or freely (collections credit_clients, credits).

- A client file (`credit_clients`) belongs to an account (`user_id`) or to nobody (phone, shop counter). It holds the
  credit limit; None = the default one of the settings; no default = no limit. `allowed`: the shop lets this client ask
  for a credit themselves (at checkout or from their orders). So can any client whose order is delivered in one of the
  `open_areas` of the settings, or collected at the shop, unless they are blocked. The team can always enter a request.
- A credit comes from an order, one at a time per order (`active_order_id`), except those taken from the shop's old Excel file
  (credit_import.py) and those entered for an article that is not on the site (open_direct): they have no order (`order_id`
  None), and `article` says what was sold. They can be attached to an order of the site made before or after (attach_order), and
  taken off it again (detach_order): `article` stays. An order's credit starts as a request (« demande »);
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
    from backend.settlements import RETURNED, cash_due, day, money, now_iso, money_of
except ModuleNotFoundError:
    from risk import phone_key
    from settlements import RETURNED, cash_due, day, money, now_iso, money_of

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


def waiting(v: dict) -> List[dict]:
    """[{due, rest}]: what is left to pay on each date of a running credit (credits.view); nothing when it has no date."""
    if v["status"] != "active":
        return []
    if v["mode"] == "libre":
        return [{"due": v["due_date"], "rest": v["balance"]}] if v.get("due_date") and v["balance"] > 0 else []
    return [{"due": r["due"], "rest": r["rest"]} for r in v["rows"] if r["rest"] > 0]


def in_days(today: str, n: int) -> str:
    return (date.fromisoformat(today) + timedelta(days=n)).isoformat()


def view(c: dict, today: str) -> dict:
    out = {k: v for k, v in c.items() if k not in ("_id", "active_order_id", "reminded")}
    out["rows"] = schedule(c, today) if c["status"] in ("active", "soldee") else []
    dates = waiting(out)
    late, coming = [r for r in dates if r["due"] < today], [r for r in dates if r["due"] >= today]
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
    found = await db.credit_clients.find(flt, {"_id": 0, "messages": {"$slice": -10}}).sort("created_at", -1).to_list(None)
    cfg, by_client = await load_settings(db), {}
    async for c in db.credits.find({"client_id": {"$in": [x["id"] for x in found]}, "status": {"$in": list(LIVE)}}, {"_id": 0, "history": 0}):
        by_client.setdefault(c["client_id"], []).append(view(c, today))
    out = []
    for x in found:
        mine = by_client.get(x["id"], [])
        messages = x.pop("messages", [])
        out.append({**x, "effective_limit": limit_of(x, cfg), "credits": len(mine), **client_figures(mine, today), "last_notice": last_notice(messages, mine)})
    return sorted(out, key=lambda x: (-x["late_amount"], -x["balance"]))


def client_figures(mine: List[dict], today: str) -> dict:
    """All the credits of a client together. `due_now`: late or to pay today. `next_due`: the first date from today on."""
    active = [c for c in mine if c["status"] == "active"]
    granted = [c for c in mine if c["status"] in ("active", "soldee")]
    coming = [c["next_due"] for c in active if c["next_due"]]
    first = min((n["due"] for n in coming), default=None)
    late = [c for c in active if c["late_amount"]]
    return {"active": len(active), "granted": money(sum(c["amount"] for c in granted)), "paid": money(sum(c["paid"] for c in granted)),
            "waived": money(sum(c["waived"] for c in granted)), "balance": money(sum(c["balance"] for c in active)),
            "late_amount": money(sum(c["late_amount"] for c in active)), "late_since": min((c["late_since"] for c in late), default=None),
            "late_days": max((c["late_days"] for c in late), default=0),
            "due_now": money(sum(r["rest"] for c in active for r in waiting(c) if r["due"] <= today)),
            "next_due": {"due": first, "amount": money(sum(n["amount"] for n in coming if n["due"] == first))} if first else None}


def last_notice(messages: List[dict], mine: List[dict]) -> Optional[str]:
    """When the client was last written to about what they owe, by a message that left on one channel at least."""
    told = [*messages, *(m for c in mine for m in c["messages"] if m["kind"] in ("rappel", "retard"))]
    return max((m["at"] for m in told if m.get("site") or m.get("manual") or any(s.get("ok") for s in m["sent"])), default=None)


def over_limit(x: dict) -> bool:
    return x["effective_limit"] is not None and x["balance"] > x["effective_limit"]


# What each choice of the lists and of a campaign means, for a client of clients()
CLIENT_SITUATIONS = {
    "doit": lambda x, today: x["balance"] > 0,
    "venue": lambda x, today: x["due_now"] > 0,
    "aujourdhui": lambda x, today: bool(x["next_due"]) and x["next_due"]["due"] == today,
    "retard": lambda x, today: x["late_amount"] > 0,
    "semaine": lambda x, today: x["due_now"] > 0 or bool(x["next_due"]) and x["next_due"]["due"] <= in_days(today, 7),
    "sans_date": lambda x, today: x["balance"] > 0 and not x["late_amount"] and not x["next_due"],
    "plafond": lambda x, today: over_limit(x),
    "bloque": lambda x, today: x["blocked"],
    "zero": lambda x, today: x["balance"] <= 0,
}
CLIENT_SORTS = {"name": lambda x: _words(x["name"]), "granted": lambda x: x["granted"], "paid": lambda x: x["paid"], "balance": lambda x: x["balance"],
                "late": lambda x: x["late_amount"], "due": lambda x: x["late_since"] or (x["next_due"] or {}).get("due"), "notice": lambda x: x["last_notice"]}


def ordered(rows: List[dict], sorts: dict, sort: str) -> List[dict]:
    """`sort`: a key of `sorts`, « - » first for the descending order. What has no value comes last either way."""
    key = sorts.get(sort.lstrip("-"))
    if not key:
        return rows
    have = sorted((r for r in rows if key(r) is not None), key=key, reverse=sort.startswith("-"))
    return have + [r for r in rows if key(r) is None]


async def client_table(db, today: str, q: str = "", situation: str = "doit", account: str = "", sort: str = "") -> dict:
    """The list of client files with its filters. `hidden`: files found by the search that the situation leaves out."""
    rows = [x for x in await clients(db, q, today) if not account or bool(x["user_id"]) == (account == "avec")]
    shown = [x for x in rows if not situation or CLIENT_SITUATIONS[situation](x, today)]
    return {"items": ordered(shown, CLIENT_SORTS, sort or "due"), "hidden": len(rows) - len(shown), "all": len(rows),
            "counts": {k: sum(1 for x in rows if test(x, today)) for k, test in CLIENT_SITUATIONS.items()},
            "totals": {k: money(sum(x[k] for x in shown)) for k in ("granted", "paid", "waived", "balance", "late_amount")}}


# ---------- Orders ----------
ORDER_FIELDS = {"_id": 0, "id": 1, "number": 1, "status": 1, "total": 1, "created_at": 1, "customer": 1, "email": 1, "user_id": 1, "credit": 1,
                "cash_collected": 1, "whatsapp_consent": 1, "pickup_point": 1}


def same_client(order: dict, client: dict) -> bool:
    """Is it an order of this client? By the account, or the phone number."""
    key = phone_key((order.get("customer") or {}).get("phone"))
    return bool(order.get("user_id") and order["user_id"] == client.get("user_id") or key and key == client.get("phone_key"))


async def eligible_orders(db, q: str, client: Optional[dict] = None) -> List[dict]:
    """`client`: without a search, the orders of this client only."""
    flt: dict = {"status": {"$ne": "annulee"}, "credit": None, "cash_collected": None, "total": {"$gt": 0}}
    if q.strip():
        rx = {"$regex": re.escape(q.strip()), "$options": "i"}
        flt["$or"] = [{"number": rx}, {"customer.full_name": rx}, {"customer.phone": rx}]
    elif client:
        mine = [{k: client[k]} for k in ("user_id", "phone_key") if client.get(k)]
        if not mine:
            return []
        flt["$or"] = mine
    found = await db.orders.find(flt, ORDER_FIELDS).sort("created_at", -1).to_list(40)
    taken = set(await db.credits.distinct("active_order_id", {"active_order_id": {"$in": [o["id"] for o in found]}}))
    return [{"id": o["id"], "number": o["number"], "status": o["status"], "total": o["total"], "created_at": o["created_at"],
             "client": o["customer"]["full_name"], "phone": o["customer"]["phone"], "account": bool(o.get("user_id")),
             **({"same_client": same_client(o, client)} if client else {})} for o in found if o["id"] not in taken][:20]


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


async def attachable(db, order_id: str, q: str, today: str) -> List[dict]:
    """The credits without order that could be attached to this one: those of its client, or those found by the search."""
    order = await db.orders.find_one({"id": order_id}, ORDER_FIELDS)
    if not order:
        raise CreditError(404, "Commande introuvable")
    found = [view(c, today) async for c in db.credits.find({"order_id": None, "status": {"$in": ["active", "soldee"]}}, {"_id": 0}).sort("created_at", -1)]
    files = {x["id"]: x async for x in db.credit_clients.find({"id": {"$in": list({c["client_id"] for c in found})}}, {"_id": 0, "messages": 0})}
    rows = [{**{k: c[k] for k in ("id", "rev", "number", "status", "article", "client_name", "client_phone", "amount", "paid", "balance", "created_at")},
             "same_client": same_client(order, files.get(c["client_id"]) or {})} for c in found if not q.strip() or matches(c, q, today)]
    return sorted((r for r in rows if q.strip() or r["same_client"]), key=lambda r: not r["same_client"])[:20]


async def attach_order(db, credit_id: str, rev: int, order_id: str, other_client: bool, by: str) -> dict:
    """A credit without order joins an order that exists: its amount is no longer collected at delivery. What was paid and the
    dates do not move. `other_client`: the team confirmed that the order is under another name."""
    c = await current(db, credit_id, rev, "active", "soldee")
    if c["order_id"]:
        raise CreditError(409, f"Ce crédit est déjà rattaché à la commande {c['order_number']}")
    order = await db.orders.find_one({"id": order_id}, ORDER_FIELDS)
    if not order:
        raise CreditError(404, "Commande introuvable")
    if order["status"] == "annulee":
        raise CreditError(409, "Cette commande est annulée")
    if order.get("cash_collected") is not None:
        raise CreditError(409, "Cette commande est déjà encaissée : annule d'abord son encaissement")
    if other := await db.credits.find_one({"active_order_id": order_id}, {"_id": 0, "number": 1}):
        raise CreditError(409, f"Cette commande a déjà un crédit ou une demande ({other['number']})")
    if c["amount"] > order["total"]:
        raise CreditError(400, f"Le crédit ({dt(c['amount'])}) dépasse le total de la commande ({dt(order['total'])})")
    client = await get_client(db, c["client_id"])
    same = same_client(order, client)
    if not same and not other_client:
        raise CreditError(409, f"La commande est au nom de {order['customer'].get('full_name')}, le crédit au nom de {client['name']} : confirme le rattachement")
    # The order as it was read, as in accept()
    linked = await db.orders.find_one_and_update(
        {"id": order_id, "total": order["total"], "status": order["status"], "credit": None, "cash_collected": None},
        {"$set": {"credit": {"id": c["id"], "number": c["number"], "amount": c["amount"]}}}, projection=ORDER_FIELDS, return_document=ReturnDocument.AFTER)
    if not linked:
        raise CreditError(409, "La commande a changé ou vient d'être encaissée : recharge la page")
    try:
        await check_parcels(db, linked)
        out = await save(db, c, {"order_id": order_id, "active_order_id": order_id, "order_number": order["number"], "order_total": order["total"]},
                         event(by, "rattachement", note=f"Commande {order['number']}"))
    except Exception as exc:
        await db.orders.update_one({"id": order_id, "credit.id": c["id"]}, {"$unset": {"credit": ""}})
        if isinstance(exc, DuplicateKeyError):
            raise CreditError(409, "Cette commande a déjà un crédit ou une demande")
        raise
    # As in client_for(): the team joins the account of the order to a file made without one, so the client sees this credit
    uid = order.get("user_id")
    if same and uid and not client.get("user_id"):
        try:
            client = await save_client(db, {**{k: client[k] for k in ("name", "phone", "email")}, "user_id": uid}, by, client["id"])
        except CreditError:  # this account has another file: the two stay apart
            pass
    if uid and uid == client.get("user_id") and out["user_id"] != uid:
        await db.credits.update_one({"id": c["id"]}, {"$set": {"user_id": uid}})
    return out


async def detach_order(db, credit_id: str, rev: int, by: str) -> dict:
    """Attached to the wrong order: the credit goes on without order, and the order is paid at delivery again."""
    c = await current(db, credit_id, rev, "active", "soldee")
    if not c["order_id"] or not c.get("article"):
        raise CreditError(409, "Ce crédit vient de sa commande : il ne peut pas en être détaché")
    order = await db.orders.find_one({"id": c["order_id"]}, ORDER_FIELDS)
    if order and order.get("cash_collected") is not None:
        raise CreditError(409, "Cette commande est déjà encaissée : annule d'abord son encaissement")
    if order and order["status"] != "livree":  # once delivered, the carrier has nothing left to collect
        await check_parcels(db, {**order, "credit": None})
    out = await save(db, c, {"order_id": None, "order_number": "", "order_total": c["amount"]},
                     event(by, "detachement", note=f"Commande {c['order_number']}"), unset=("active_order_id",))
    await db.orders.update_one({"id": c["order_id"], "credit.id": c["id"]}, {"$unset": {"credit": ""}})
    return out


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
AGES = {"1-30": (1, 30), "31-60": (31, 60), "61-90": (61, 90), "90+": (91, 10 ** 6)}
DUE = {  # when something is to be paid, for a running credit
    "venue": lambda v, today: any(r["due"] <= today for r in waiting(v)),
    "aujourdhui": lambda v, today: any(r["due"] == today for r in waiting(v)),
    "7": lambda v, today: any(today <= r["due"] <= in_days(today, 7) for r in waiting(v)),
    "30": lambda v, today: any(today <= r["due"] <= in_days(today, 30) for r in waiting(v)),
    "sans_date": lambda v, today: v["status"] == "active" and not waiting(v),
}
SORTS = {"number": lambda v: v["number"], "client": lambda v: _words(v["client_name"]), "created": lambda v: v["created_at"], "amount": lambda v: v["amount"],
         "paid": lambda v: v["paid"], "balance": lambda v: v["balance"], "late": lambda v: v["late_amount"],
         "due": lambda v: "" if v["status"] == "demande" else v["late_since"] or (v["next_due"] or {}).get("due")}  # a request to answer comes first


def has_status(v: dict, status: str) -> bool:
    """« ouvert »: something is left to do, a request to answer or money to receive."""
    if status == "ouvert":
        return v["status"] == "demande" or v["status"] == "active" and v["balance"] > 0
    return v["late_amount"] > 0 if status == "retard" else not status or v["status"] == status


def matches(v: dict, q: str, today: str, due: str = "", age: str = "", kind: str = "", start: str = "", end: str = "", least: float = 0) -> bool:
    """Every filter of the list but the status. `least`: the smallest amount left to pay. start, end: when the credit was made."""
    if due and not DUE[due](v, today) or age and not AGES[age][0] <= v["late_days"] <= AGES[age][1]:
        return False
    if kind and bool(v["order_number"]) != (kind == "commande") or least and v["balance"] < least:
        return False
    if (start or end) and not (start or "0") <= day(v["created_at"]) <= (end or "9"):
        return False
    text = " ".join(str(v.get(k) or "") for k in ("number", "order_number", "article", "client_name", "client_phone")).lower()
    return q.strip().lower() in text or bool((k := phone_key(q)) and k == phone_key(v["client_phone"]))


async def find(db, today: str, status: str = "", q: str = "", client_id: str = "", sort: str = "", **filters) -> List[dict]:
    rows = [view(c, today) async for c in db.credits.find({"client_id": client_id} if client_id else {}, {"_id": 0}).sort("created_at", -1)]
    return ordered([v for v in rows if has_status(v, status) and matches(v, q, today, **filters)], SORTS, sort)


def light(v: dict) -> dict:
    return {k: x for k, x in v.items() if k not in ("history", "documents", "messages", "payments", "installments")}


async def with_orders(db, rows: List[dict]) -> List[dict]:
    """Each credit with its order in short: {id, status, total, units, names}; None without an order, or when it was deleted."""
    found = {o["id"]: {"id": o["id"], "status": o["status"], "total": o["total"], "units": sum(i["qty"] for i in o["items"]), "names": [i["name"] for i in o["items"]][:3]}
             async for o in db.orders.find({"id": {"$in": [v["order_id"] for v in rows if v.get("order_id")]}},
                                           {"_id": 0, "id": 1, "status": 1, "total": 1, "items.qty": 1, "items.name": 1})}
    return [{**v, "order": found.get(v.get("order_id"))} for v in rows]


def statistics(rows: List[dict], today: str, start: str = "", end: str = "") -> dict:
    """by_month: the months of the period, three years at most; without a start, the last twelve."""
    granted = [c for c in rows if c["status"] in ("active", "soldee")]
    active = [c for c in granted if c["status"] == "active"]
    months, first = {}, date.fromisoformat(end or today).replace(day=1)
    for _ in range(36 if start else 12):
        if first.isoformat()[:7] < start[:7]:
            break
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
    dates = [r for c in active for r in waiting(c)]
    coming = [r for r in dates if today <= r["due"] <= in_days(today, 7)]
    now = [r for r in dates if r["due"] == today]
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
            "soon": money(sum(r["rest"] for r in coming)), "soon_count": len(coming), "today": money(sum(r["rest"] for r in now)), "today_count": len(now), "ages": ages,
            "debtors": sorted(debtors.values(), key=lambda x: -x["balance"])[:10],
            "by_month": [{"month": m, **v} for m, v in sorted(months.items())]}


def settled_on(c: dict) -> str:
    """The day a settled credit was closed: its last payment, or the discount that ended it."""
    paid = max((p["date"] for p in c["payments"] if not p.get("cancelled")), default="")
    closed = max((day(h["at"]) for h in c["history"] if h["action"] == "solde"), default="")
    return closed or paid or day(c.get("updated_at") or c["created_at"])


def analysis(rows: List[dict], today: str, start: str = "", end: str = "") -> dict:
    """The statistics page. `period`: what happened between the two dates, by_month: its months; everything else is the situation of today."""
    def within(d: str) -> bool:
        return (start or "0") <= d <= (end or "9")
    granted = [c for c in rows if c["status"] in ("active", "soldee")]
    active = [c for c in granted if c["status"] == "active"]
    new = [c for c in granted if within(day(c["accepted_at"]))]
    payments = [p for c in granted for p in c["payments"] if not p.get("cancelled") and within(p["date"])]
    closed = [c for c in granted if c["status"] == "soldee" and within(settled_on(c))]
    delays = [max(0, (date.fromisoformat(settled_on(c)) - date.fromisoformat(day(c["accepted_at"]))).days) for c in closed]
    methods: Dict[str, dict] = {}
    for p in payments:
        m = methods.setdefault(p["method"], {"method": p["method"], "count": 0, "amount": 0.0})
        m["count"], m["amount"] = m["count"] + 1, money(m["amount"] + p["amount"])
    total = money(sum(c["amount"] for c in new))
    # When what is owed should come in
    steps = [("retard", None, -1), ("7", 0, 7), ("30", 8, 30), ("60", 31, 60), ("90", 61, 90), ("plus", 91, None)]
    dates, forecast = [r for c in active for r in waiting(c)], []
    for key, low, high in steps:
        found = [r for r in dates if (low is None or r["due"] >= in_days(today, low)) and (high is None or r["due"] <= in_days(today, high))]
        forecast.append({"key": key, "amount": money(sum(r["rest"] for r in found)), "count": len(found)})
    free = [c for c in active if not waiting(c)]
    forecast.append({"key": "sans_date", "amount": money(sum(c["balance"] for c in free)), "count": len(free)})
    return {**statistics(rows, today, start, end), "forecast": forecast, "period": {
        "granted": total, "count": len(new), "average": money(total / len(new)) if new else 0, "paid": money(sum(p["amount"] for p in payments)),
        "payments": len(payments), "waived": money(sum(h["amount"] for c in granted for h in c["history"] if h["action"] == "remise" and within(day(h["at"])))),
        "closed": len(closed), "days_to_pay": round(sum(delays) / len(delays)) if delays else None,
        "methods": sorted(methods.values(), key=lambda m: -m["amount"])}}


async def overview(db, today: str, status: str = "", q: str = "", sort: str = "", **filters) -> dict:
    """`stats`, `totals`: the credits shown. `counts`: each status, with the other filters. `hidden`: what the status leaves
    out. `shop`: the figures of the whole shop, whatever the filters. `todo`: the badge of the tab, also for the whole shop."""
    rows = await find(db, today, sort=sort)
    fitting = [c for c in rows if matches(c, q, today, **filters)]
    counts = {k: sum(1 for c in fitting if has_status(c, k)) for k in (*STATUSES, "ouvert", "retard")}
    shown = [c for c in fitting if has_status(c, status)]
    asked = sum(1 for c in rows if c["status"] == "demande")
    return {"items": await with_orders(db, [light(c) for c in shown[:500]]), "total": len(shown), "hidden": len(fitting) - len(shown), "counts": counts,
            "totals": {k: money(sum(c[k] for c in shown)) for k in ("amount", "paid", "balance", "late_amount")},
            "due_clients": len({c["client_id"] for c in rows if DUE["venue"](c, today)}),
            "stats": {**statistics(shown, today), "asked": sum(1 for c in shown if c["status"] == "demande")},
            "shop": {**statistics(rows, today), "asked": asked}, "todo": asked + sum(1 for c in rows if c["late_amount"]), "settings": await load_settings(db)}


async def todo(db, today: str) -> int:
    """Requests to answer and credits that are late: the badge of the tab."""
    found = await db.credits.find({"status": {"$in": ["demande", "active"]}}, {"_id": 0, "history": 0}).to_list(None)
    return sum(1 for c in found if c["status"] == "demande" or view(c, today)["late_amount"])


async def detail(db, c: dict, today: str) -> dict:
    client = await get_client(db, c["client_id"])
    client.pop("messages", None)
    order = await db.orders.find_one({"id": c["order_id"]}, {**ORDER_FIELDS, "items": 1})
    return {**view(c, today), "client": {**client, **await standing(db, client)},
            "order": order and {**order, "cash_due": cash_due(order), "money": await money_of(db, order)}}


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


# ---------- Campaigns: one message to every client in the same situation (credit_campaigns) ----------
# The clients are written in the campaign with their state: en_attente > envoi > envoye, echec or ignore. A client is claimed
# before the message leaves, so two tabs, or a campaign taken up again, never write twice to the same person.
TARGETS = {"venue": "Échéance venue (aujourd'hui ou en retard)", "aujourdhui": "Échéance aujourd'hui", "retard": "En retard", "semaine": "Échéance venue ou sous 7 jours",
           "sans_date": "Doivent sans date fixée", "doit": "Tous ceux qui doivent"}


async def campaign_clients(db, target: str, today: str) -> List[dict]:
    """The clients of a target, the message of each (`summary`), the most urgent first."""
    found = [x for x in await clients(db, "", today) if CLIENT_SITUATIONS[target](x, today)]
    by_client: Dict[str, list] = {}
    for v in await find(db, today, status="active"):
        by_client.setdefault(v["client_id"], []).append(v)
    return ordered([{**x, "summary": summary(x, by_client[x["id"]])} for x in found], CLIENT_SORTS, "due")


async def create_campaign(db, target: str, kind: str, text: str, channels: List[str], client_ids: List[str], by: str, today: str) -> dict:
    picked = [x for x in await campaign_clients(db, target, today) if x["id"] in set(client_ids)]
    if not picked:
        raise CreditError(409, "Aucun de ces clients n'est encore concerné : recharge la page")
    doc = {"id": str(uuid.uuid4()), "at": now_iso(), "by": by, "target": target, "kind": kind, "text": text, "channels": channels,
           "clients": [{"id": x["id"], "name": x["name"], "phone": x["phone"], "state": "en_attente", "via": [], "error": ""} for x in picked]}
    await db.credit_campaigns.insert_one(dict(doc))
    return doc


def campaign_view(c: dict) -> dict:
    states = [x["state"] for x in c["clients"]]
    return {**c, "total": len(states), "counts": {k: states.count(k) for k in ("en_attente", "envoi", "envoye", "echec", "ignore")}}


async def get_campaign(db, campaign_id: str) -> dict:
    c = await db.credit_campaigns.find_one({"id": campaign_id}, {"_id": 0})
    if not c:
        raise CreditError(404, "Campagne introuvable")
    return c


async def campaigns(db) -> List[dict]:
    return [campaign_view(c) for c in await db.credit_campaigns.find({}, {"_id": 0}).sort("at", -1).to_list(30)]


async def claim_campaign_client(db, campaign_id: str) -> Optional[str]:
    """The next client to write to, now ours alone."""
    c = await db.credit_campaigns.find_one_and_update({"id": campaign_id, "clients.state": "en_attente"}, {"$set": {"clients.$.state": "envoi"}},
                                                      projection={"_id": 0, "clients": 1}, return_document=ReturnDocument.BEFORE)
    return next(x["id"] for x in c["clients"] if x["state"] == "en_attente") if c else None


async def close_campaign_client(db, campaign_id: str, client_id: str, state: str, via: List[str], error: str) -> None:
    await db.credit_campaigns.update_one({"id": campaign_id, "clients.id": client_id},
                                         {"$set": {"clients.$.state": state, "clients.$.via": via, "clients.$.error": error, "clients.$.at": now_iso()}})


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
