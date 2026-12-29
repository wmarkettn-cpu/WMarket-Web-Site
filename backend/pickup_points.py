"""Orders the client collects: at the shop, free of charge, or at a relay point (collection relay_points).

- The shop (settings `pickup`) and the relay points are set in Admin > Paramètres du site. A relay point belongs to a
  gouvernorat and has its own fee; it is only offered to the clients of that gouvernorat.
- The order keeps a copy of the place (`orders.pickup_point`): changing or deleting a relay point leaves past orders as they are.
- The place also becomes the address of the order, so every screen, slip and message shows where to go.
"""
import uuid
from typing import List, Optional

from fastapi import HTTPException

SETTINGS_ID = "pickup"
SHOP = {"enabled": True, "address": "Kelibia", "gouvernorat": "Nabeul", "phone": "", "hours": ""}
KINDS = {"boutique": "Retrait en boutique", "relais": "Point relais"}
ADDRESS_FIELDS = ("address", "city", "delegation", "locality", "postal_code", "locality_id")


async def shop(db) -> dict:
    doc = await db.settings.find_one({"_id": SETTINGS_ID}) or {}
    return {k: doc.get(k, v) for k, v in SHOP.items()}


async def save_shop(db, values: dict) -> dict:
    await db.settings.update_one({"_id": SETTINGS_ID}, {"$set": {k: values[k] for k in SHOP}}, upsert=True)
    return await shop(db)


async def relays(db) -> List[dict]:
    return await db.relay_points.find({}, {"_id": 0}).sort([("gouvernorat", 1), ("name", 1)]).to_list(500)


async def overview(db) -> dict:
    return {"shop": await shop(db), "relays": await relays(db)}


async def offered(db) -> dict:
    """What clients can choose from."""
    s = await shop(db)
    return {"shop": {k: v for k, v in s.items() if k != "enabled"} if s["enabled"] else None, "relays": [r for r in await relays(db) if r["active"]]}


async def save_relay(db, values: dict, relay_id: Optional[str] = None) -> None:
    if relay_id is None:
        await db.relay_points.insert_one({"id": str(uuid.uuid4()), **values})
    elif not (await db.relay_points.update_one({"id": relay_id}, {"$set": values})).matched_count:
        raise HTTPException(status_code=404, detail="Point relais introuvable")


async def delete_relay(db, relay_id: str) -> dict:
    doc = await db.relay_points.find_one_and_delete({"id": relay_id}, projection={"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="Point relais introuvable")
    return doc


async def choose(db, kind: str, relay_id: Optional[str], city: str) -> Optional[dict]:
    """The place of a new order as it is kept with it; None = delivered at home."""
    if kind == "boutique":
        s = await shop(db)
        if not s["enabled"]:
            raise HTTPException(status_code=409, detail="Le retrait en boutique est désactivé")
        return {"type": kind, "id": None, "name": "Boutique WMARKET", "fee": 0.0, "address": s["address"], "city": s["gouvernorat"],
                "phone": s["phone"], "hours": s["hours"], "delegation": "", "locality": "", "locality_id": None}
    if kind == "relais":
        r = await db.relay_points.find_one({"id": relay_id, "active": True}, {"_id": 0}) if relay_id else None
        if not r:
            raise HTTPException(status_code=409, detail="Ce point relais n'est plus proposé : choisis-en un autre")
        if r["gouvernorat"] != city:
            raise HTTPException(status_code=400, detail=f"Le point relais {r['name']} n'est pas dans le gouvernorat {city}")
        return {"type": kind, "city": r["gouvernorat"], **{k: r[k] for k in ("id", "name", "fee", "address", "phone", "hours", "delegation", "locality", "locality_id")}}
    return None


def on_customer(customer: dict, point: Optional[dict]) -> dict:
    """The customer block of the order, with the place as its address."""
    if not point:
        return customer
    label = KINDS[point["type"]] + (f" {point['name']}" if point["type"] == "relais" else "")
    return {**customer, "postal_code": "", **{k: point[k] for k in ("city", "delegation", "locality", "locality_id")},
            "address": f"{label} : {point['address']}"}


def is_shop(order: dict) -> bool:
    return (order.get("pickup_point") or {}).get("type") == "boutique"
