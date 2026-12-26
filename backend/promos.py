"""Promo codes (collection promo_codes).

- A code takes an amount (DT) or a percentage off the articles, never off the delivery. One code or one loyalty discount per order.
- Uses are counted on the code itself: `uses`, `clients.<user id>` and `orders.<order id>`. take() checks the limits and counts in one
  atomic update, so the last use cannot go to two clients; counting the same order twice is impossible, and give_back() undoes it once.
- The order keeps a copy of the rule it was given (`promo`): changing or deleting the code later does not change past orders.
"""
import re
import uuid
from datetime import datetime, timezone
from typing import List, Optional

from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

HIDDEN = {"_id": 0, "orders": 0, "clients": 0}
CODE_RX = re.compile(r"^[A-Z0-9_-]{3,24}$")


class PromoError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status, self.detail = status, detail


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def clean_code(code: Optional[str]) -> str:
    return re.sub(r"\s+", "", code or "").upper()


def fmt(n: float) -> str:
    return f"{n:g} DT"


def discount_of(rule: dict, subtotal: float) -> float:
    """What the rule takes off these articles (raises when they are under its minimum)."""
    if subtotal < (rule.get("min_subtotal") or 0):
        raise PromoError(400, f"Le code {rule['code']} est valable à partir de {fmt(rule['min_subtotal'])} d'articles")
    off = subtotal * rule["value"] / 100 if rule["type"] == "percent" else rule["value"]
    if rule.get("max_discount"):
        off = min(off, rule["max_discount"])
    return round(min(off, subtotal), 3)


def snapshot(rule: dict, subtotal: float) -> dict:
    """What an order keeps of its code."""
    return {**{k: rule.get(k) for k in ("id", "code", "type", "value", "min_subtotal", "max_discount")}, "discount": discount_of(rule, subtotal)}


async def find_valid(db, code: str, user_id: str, today: str) -> dict:
    """The code, if this client may use it today. The limits are checked again, atomically, by take()."""
    c = await db.promo_codes.find_one({"code": clean_code(code)}, {"_id": 0, "orders": 0})
    if not c or not c.get("active") or (c.get("start") and today < c["start"]):
        raise PromoError(404, "Code promo inconnu ou désactivé")
    if c.get("end") and today > c["end"]:
        raise PromoError(400, f"Le code {c['code']} a expiré")
    if c.get("max_uses") is not None and c.get("uses", 0) >= c["max_uses"]:
        raise PromoError(409, f"Le code {c['code']} a été entièrement utilisé")
    if c.get("per_client") is not None and (c.get("clients") or {}).get(user_id, 0) >= c["per_client"]:
        raise PromoError(409, f"Tu as déjà utilisé le code {c['code']}")
    return {k: v for k, v in c.items() if k != "clients"}


async def take(db, promo: Optional[dict], order_id: str, user_id: str) -> None:
    """Counts one use for this order (nothing if it is already counted). Raises when no use is left or the code was deleted."""
    if not promo:
        return
    mine = {"$ifNull": [f"$clients.{user_id}", 0]}
    limits = {"$and": [{"$or": [{"$eq": [{"$ifNull": ["$max_uses", None]}, None]}, {"$lt": ["$uses", "$max_uses"]}]},
                       {"$or": [{"$eq": [{"$ifNull": ["$per_client", None]}, None]}, {"$lt": [mine, "$per_client"]}]}]}
    res = await db.promo_codes.update_one({"id": promo["id"], f"orders.{order_id}": {"$exists": False}, "$expr": limits},
                                          {"$inc": {"uses": 1, f"clients.{user_id}": 1}, "$set": {f"orders.{order_id}": user_id}})
    if res.matched_count:
        return
    c = await db.promo_codes.find_one({"id": promo["id"]}, {"_id": 0, f"orders.{order_id}": 1})
    if c and order_id in (c.get("orders") or {}):
        return
    raise PromoError(409, f"Le code {promo['code']} " + ("n'a plus d'utilisation disponible" if c else "n'existe plus"))


async def give_back(db, promo: Optional[dict], order_id: str, user_id: Optional[str]) -> None:
    """The order is cancelled, deleted or was not saved: its use is free again."""
    if promo and user_id:
        await db.promo_codes.update_one({"id": promo["id"], f"orders.{order_id}": {"$exists": True}},
                                        {"$inc": {"uses": -1, f"clients.{user_id}": -1}, "$unset": {f"orders.{order_id}": ""}})


# ---------- Back-office ----------
def check(fields: dict) -> dict:
    d = {**fields, "code": clean_code(fields["code"])}
    if not CODE_RX.match(d["code"]):
        raise PromoError(400, "Le code doit avoir 3 à 24 lettres ou chiffres, sans accent (tirets acceptés)")
    if d["type"] == "percent" and d["value"] > 100:
        raise PromoError(400, "Un pourcentage ne peut pas dépasser 100")
    if d["type"] == "amount":
        d["max_discount"] = None
    if d["start"] and d["end"] and d["end"] < d["start"]:
        raise PromoError(400, "La fin doit être après le début")
    return d


async def listing(db) -> List[dict]:
    """Every code, with what the orders that kept it brought in."""
    used = {d["_id"]: d async for d in db.orders.aggregate([
        {"$match": {"promo.id": {"$type": "string"}, "status": {"$ne": "annulee"}}},
        {"$group": {"_id": "$promo.id", "discount": {"$sum": "$promo_discount"}, "sales": {"$sum": "$total"}}}])}
    codes = await db.promo_codes.find({}, HIDDEN).sort("created_at", -1).to_list(500)
    return [{**c, "discount_total": round(used.get(c["id"], {}).get("discount", 0), 3), "sales_total": round(used.get(c["id"], {}).get("sales", 0), 3)}
            for c in codes]


async def save(db, fields: dict, by: str, code_id: Optional[str] = None) -> Optional[dict]:
    d = check(fields)
    try:
        if code_id:
            return await db.promo_codes.find_one_and_update({"id": code_id}, {"$set": {**d, "updated_at": now_iso()}}, projection=HIDDEN,
                                                            return_document=ReturnDocument.AFTER)
        doc = {"id": str(uuid.uuid4()), **d, "uses": 0, "clients": {}, "orders": {}, "created_by": by, "created_at": now_iso()}
        await db.promo_codes.insert_one(dict(doc))
        return {k: v for k, v in doc.items() if k not in HIDDEN}
    except DuplicateKeyError:
        raise PromoError(409, f"Le code {d['code']} existe déjà")


async def delete(db, code_id: str) -> Optional[dict]:
    return await db.promo_codes.find_one_and_delete({"id": code_id}, projection=HIDDEN)
