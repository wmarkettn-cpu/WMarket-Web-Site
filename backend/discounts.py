"""Discount the shop gives on one order, from the back-office only (permission orders.discount).

- `orders.admin_discount_rule` {type: fixe | pourcent, value} and `orders.admin_discount`, its amount in DT. A percentage applies
  to the articles, after the loyalty and promo discounts; the delivery is never discounted.
- `orders.discount_log`: every change (type, value, amount, totals, reason, who, when), never deleted.
  `orders.discount_documents`: files kept with it, private. The client only sees the amount.
- Refused once the order is collected, on credit (credits.waive does it there) or with the carrier, who would collect the old amount.
"""
import re
import uuid
from typing import Optional

import gridfs
from motor.motor_asyncio import AsyncIOMotorGridFSBucket
from pymongo import ReturnDocument

try:
    from backend.credits import CreditError, check_parcels, dt
    from backend.settlements import money, now_iso
except ModuleNotFoundError:
    from credits import CreditError, check_parcels, dt
    from settlements import money, now_iso

MAX_FILES = 10


class DiscountError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status, self.detail = status, detail


def base_of(order: dict) -> float:
    """What a discount can apply to: the articles, less the client's own discounts."""
    return money(order["subtotal"] - (order.get("loyalty_discount") or 0) - (order.get("promo_discount") or 0))


def amount_of(rule: Optional[dict], base: float) -> float:
    if not rule:
        return 0
    return max(0, min(base, money(base * rule["value"] / 100 if rule["type"] == "pourcent" else rule["value"])))


def entry(action: str, rule: Optional[dict], amount: float, before: float, after: float, by: str, reason: str = "") -> dict:
    return {"id": str(uuid.uuid4()), "at": now_iso(), "by": by, "action": action, **(rule or {"type": None, "value": 0}),
            "amount": amount, "total_before": before, "total_after": after, "reason": reason}


async def _order(db, order_id: str) -> dict:
    o = await db.orders.find_one({"id": order_id}, {"_id": 0})
    if not o:
        raise DiscountError(404, "Commande introuvable")
    return o


async def change(db, order_id: str, rule: Optional[dict], reason: str, by: str) -> dict:
    """Sets the discount (it replaces the previous one), or removes it with rule=None."""
    o = await _order(db, order_id)
    old = o.get("admin_discount") or 0
    if o["status"] == "annulee":
        raise DiscountError(409, "Cette commande est annulée")
    if o.get("cash_collected"):
        raise DiscountError(409, "Cette commande est encaissée : annule d'abord l'encaissement")
    if o.get("credit"):
        raise DiscountError(409, f"Cette commande est payée à crédit : fais la remise dans le crédit {o['credit']['number']}")
    if rule is None and not o.get("admin_discount_rule"):
        raise DiscountError(409, "Cette commande n'a pas de remise")
    base = base_of(o)
    if rule and rule["type"] == "pourcent" and rule["value"] > 100:
        raise DiscountError(400, "Le pourcentage ne peut pas dépasser 100 %")
    if rule and rule["type"] == "fixe" and money(rule["value"]) > base:
        raise DiscountError(400, f"La remise ne peut pas dépasser le montant des articles ({dt(base)})")
    amount = amount_of(rule, base)
    if rule and amount <= 0:
        raise DiscountError(400, "Cette remise est de 0 DT")
    total = money(o["total"] + old - amount)
    try:
        await check_parcels(db, {**o, "total": total})
    except CreditError as exc:
        raise DiscountError(exc.status, exc.detail)
    e = entry("modifiee" if rule and old else "accordee" if rule else "retiree", rule, amount, o["total"], total, by, reason)
    # The order as it was read: its client may be changing it at the same moment
    out = await db.orders.find_one_and_update(
        {"id": order_id, "status": o["status"], "total": o["total"], "credit": None, "cash_collected": None},
        {"$set": {"admin_discount": amount, "admin_discount_rule": rule, "total": total}, "$push": {"discount_log": e}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not out:
        raise DiscountError(409, "La commande a été modifiée entre-temps, recharge la page")
    return out


# ---------- Documents (private: never served by the public /api/files) ----------
def _fs(db) -> AsyncIOMotorGridFSBucket:
    return AsyncIOMotorGridFSBucket(db, bucket_name="discount_files")


async def _drop(db, file_id: str) -> None:
    try:
        await _fs(db).delete(file_id)
    except gridfs.NoFile:
        pass


async def attach(db, order_id: str, name: str, ctype: str, data: bytes, by: str) -> dict:
    if not (await _order(db, order_id)).get("discount_log"):
        raise DiscountError(409, "Enregistre d'abord la remise")
    a = {"id": str(uuid.uuid4()), "name": re.sub(r"[\x00-\x1f\"\\/]+", " ", name or "").strip()[:120] or "document", "type": ctype,
         "size": len(data), "by": by, "at": now_iso()}
    await _fs(db).upload_from_stream_with_id(a["id"], a["name"], data)
    o = await db.orders.find_one_and_update(
        {"id": order_id, f"discount_documents.{MAX_FILES - 1}": {"$exists": False}}, {"$push": {"discount_documents": a}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not o:
        await _drop(db, a["id"])
        raise DiscountError(409, f"{MAX_FILES} documents au maximum par remise")
    return o


async def read_document(db, order_id: str, file_id: str) -> tuple:
    a = next((x for x in (await _order(db, order_id)).get("discount_documents") or [] if x["id"] == file_id), None)
    try:
        if a:
            return a, await (await _fs(db).open_download_stream(file_id)).read()
    except gridfs.NoFile:
        pass
    raise DiscountError(404, "Document introuvable")


async def drop_documents(db, order: dict) -> None:
    """The order is deleted for good."""
    for a in order.get("discount_documents") or []:
        await _drop(db, a["id"])
