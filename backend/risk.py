"""Clients who refuse their parcels: a warning for the shop before it ships again, never a block and never shown to the client.

Clients are matched by phone number (`orders.phone_key`, the 8 Tunisian digits), because many order without an account.
Only what the carrier says counts: parcels delivered, and parcels returned to the shop.
"""
from typing import Dict, Iterable, List, Optional

from pymongo import UpdateOne

try:
    from backend.first_delivery import phone_digits
    from backend.settlements import DELIVERED, RETURNED
except ModuleNotFoundError:
    from first_delivery import phone_digits
    from settlements import DELIVERED, RETURNED


def phone_key(phone) -> Optional[str]:
    digits = phone_digits(phone)
    return digits if len(digits) == 8 else None


def level(delivered: int, returned: int) -> str:
    """'' (nothing), 'warn' from one refusal, 'high' from two when they are at least half of the parcels."""
    if not returned:
        return ""
    return "high" if returned >= 2 and returned * 2 >= delivered + returned else "warn"


async def by_phone(db, keys: Iterable[Optional[str]]) -> Dict[str, dict]:
    keys = list({k for k in keys if k})
    if not keys:
        return {}
    owner = {o["id"]: o["phone_key"] async for o in db.orders.find({"phone_key": {"$in": keys}}, {"_id": 0, "id": 1, "phone_key": 1})}
    counts: Dict[str, dict] = {}
    async for s in db.shipments.find({"order_id": {"$in": list(owner)}, "status": "sent", "state_code": {"$in": [DELIVERED, *RETURNED]}},
                                     {"_id": 0, "order_id": 1, "state_code": 1}):
        c = counts.setdefault(owner[s["order_id"]], {"delivered": 0, "returned": 0})
        c["returned" if s["state_code"] in RETURNED else "delivered"] += 1
    return {k: {**c, "level": level(**c)} for k, c in counts.items() if c["returned"]}


async def attach(db, orders: List[dict]) -> List[dict]:
    """Adds `risk` to the orders of the back-office (None when the client has never refused a parcel)."""
    keys = [phone_key((o.get("customer") or {}).get("phone")) for o in orders]
    found = await by_phone(db, keys)
    for o, k in zip(orders, keys):
        o["risk"] = found.get(k)
    return orders


async def backfill(db) -> int:
    """Gives `phone_key` to the orders placed before it existed."""
    ops = [UpdateOne({"id": o["id"], "phone_key": {"$exists": False}}, {"$set": {"phone_key": phone_key((o.get("customer") or {}).get("phone"))}})
           async for o in db.orders.find({"phone_key": {"$exists": False}}, {"_id": 0, "id": 1, "customer.phone": 1})]
    if ops:
        await db.orders.bulk_write(ops, ordered=False)
    return len(ops)
