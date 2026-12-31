"""Stock moves (collection stock_moves): every change of a product's stock leaves a line saying why and by whom.

- `products.stock` stays the only figure the shop reads; the moves explain it. move() changes the stock atomically,
  then writes the line with the stock left. A line that cannot be written is logged and never undoes a sale.
- Units of an order: what it holds is its quantity, minus what came back. A returned unit is either put back on sale
  (`restocked_qty`) or damaged (`damaged_qty`); units returned before this module have neither and still count as held.
- Inventory: a counted quantity is applied only if the stock is still the one shown when it was counted.
"""
import logging
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Dict, Iterable, List, Optional

from pymongo import ReturnDocument

logger = logging.getLogger(__name__)

REASONS = ("vente", "annulation", "retour", "reception", "inventaire", "perte", "correction", "creation")
MANUAL_REASONS = ("perte", "correction")
FIELDS = {"_id": 0, "id": 1, "sku": 1, "name": 1, "stock": 1, "purchase_price": 1, "purchase_qty": 1,
          "purchase_order_id": 1, "purchase_paid": 1}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def line(product: dict, delta: int, reason: str, by: str, order: Optional[dict] = None, note: str = "") -> dict:
    """The move that led to `product` (as it is after the change)."""
    return {"id": str(uuid.uuid4()), "at": now_iso(), "product_id": product["id"], "sku": product.get("sku", ""),
            "name": product.get("name", ""), "delta": delta, "stock_after": product.get("stock") or 0, "reason": reason, "by": by,
            "order_id": (order or {}).get("id"), "order_number": (order or {}).get("number", ""), "note": note}


async def record(db, lines: List[dict]) -> None:
    lines = [x for x in lines if x["delta"]]
    if not lines:
        return
    try:
        await db.stock_moves.insert_many([dict(x) for x in lines])
    except Exception as exc:
        logger.error("stock moves not written (%s): %s", ", ".join(f"{x['sku']} {x['delta']:+d}" for x in lines), exc)


async def move(db, product_id: str, delta: int, reason: str, by: str, *, order: Optional[dict] = None, note: str = "",
               expected: Optional[int] = None) -> Optional[dict]:
    """Adds `delta` to the stock. None, and nothing changed, when the stock is too short, is not the `expected` one,
    or the product no longer exists."""
    flt: dict = {"id": product_id}
    if expected is not None:
        flt["stock"] = expected
    elif delta < 0:
        flt["stock"] = {"$gte": -delta}
    p = await db.products.find_one_and_update(flt, {"$inc": {"stock": delta}}, projection=FIELDS,
                                              return_document=ReturnDocument.AFTER)
    if p:
        await record(db, [line(p, delta, reason, by, order, note)])
    return p


async def move_all(db, deltas: Dict[str, int], reason: str, by: str, *, order: Optional[dict] = None, note: str = "") -> Optional[str]:
    """Several products at once, all or nothing. Returns the id of the product whose stock is too short, else None."""
    done = []
    for pid, delta in sorted(deltas.items(), key=lambda x: x[1]):  # the ones that can fail first
        if not delta:
            continue
        if await move(db, pid, delta, reason, by, order=order, note=note) is None and delta < 0:
            for other, back in done:
                await move(db, other, -back, reason, by, order=order, note="Annulé : stock insuffisant pour un autre article")
            return pid
        done.append((pid, delta))
    return None


# ---------- Orders ----------
def held_units(order: dict) -> Dict[str, int]:
    """{product_id: units} the order still keeps out of the stock."""
    out: Dict[str, int] = {}
    for i in order["items"]:
        back = (i.get("restocked_qty") or 0) + (i.get("damaged_qty") or 0)
        out[i["product_id"]] = out.get(i["product_id"], 0) + max(0, i["qty"] - back)
    return out


def return_changes(item: dict, returned: int, damaged: int) -> dict:
    """The line's fields for a total of `returned` units, `damaged` of them not sellable. The units returned before stock
    was followed are kept apart: they were never put back, and an inventory is what corrects them."""
    old = max(0, (item.get("returned_qty") or 0) - (item.get("restocked_qty") or 0) - (item.get("damaged_qty") or 0))
    damaged = min(damaged, returned)
    return {"returned_qty": returned, "damaged_qty": damaged, "restocked_qty": max(0, returned - damaged - old)}


# ---------- Reception ----------
def average_cost(p: dict, qty: int, unit_cost: Optional[float]) -> Optional[float]:
    """Unit cost of the stock once `qty` units bought at `unit_cost` have joined it (weighted average)."""
    old, stock = p.get("purchase_price"), max(0, p.get("stock") or 0)
    if unit_cost is None or old is None or not stock:
        return old if unit_cost is None else unit_cost
    return round((stock * old + qty * unit_cost) / (stock + qty), 3)


def paid(p: dict) -> Optional[float]:
    """What was really paid for the units bought, when they were bought at several prices. It only holds for the price
    and the quantity it was computed with: typing another one in a form makes it void."""
    total = p.get("purchase_paid") or {}
    same = total.get("price") == p.get("purchase_price") and total.get("qty") == p.get("purchase_qty")
    return total.get("total") if total and same else None


async def receive(db, product_id: str, qty: int, unit_cost: Optional[float], by: str, note: str = "") -> Optional[dict]:
    """New units bought: stock, average cost and, for a product of a purchase order, the quantity bought."""
    for _ in range(5):
        p = await db.products.find_one({"id": product_id}, FIELDS)
        if not p:
            return None
        price = average_cost(p, qty, unit_cost)
        fields: dict = {"purchase_price": price, "updated_at": now_iso()}
        if p.get("purchase_order_id") and p.get("purchase_qty") is not None:
            fields["purchase_qty"] = p["purchase_qty"] + qty
            before = paid(p)
            before = (p.get("purchase_price") or 0) * p["purchase_qty"] if before is None else before
            cost = unit_cost if unit_cost is not None else p.get("purchase_price")
            if price is not None:
                fields["purchase_paid"] = {"total": round(before + qty * (cost or 0), 3), "price": price, "qty": fields["purchase_qty"]}
        out = await db.products.find_one_and_update(
            {"id": product_id, "stock": p.get("stock"), "purchase_price": p.get("purchase_price"), "purchase_qty": p.get("purchase_qty")},
            {"$set": fields, "$inc": {"stock": qty}}, projection=FIELDS, return_document=ReturnDocument.AFTER)
        if out:
            await record(db, [line(out, qty, "reception", by, note=note)])
            return out
    raise RuntimeError("stock changing too fast")


# ---------- Inventory ----------
async def inventory(db, lines: List[dict], by: str, note: str = "") -> dict:
    """lines: [{product_id, expected, counted}]. A product sold since it was counted is left alone and reported."""
    applied, conflicts = [], []
    for x in lines:
        delta = x["counted"] - x["expected"]
        if not delta:
            continue
        p = await move(db, x["product_id"], delta, "inventaire", by, expected=x["expected"], note=note)
        if p:
            applied.append({"product_id": p["id"], "name": p.get("name", ""), "delta": delta, "stock": p["stock"]})
        else:
            now = await db.products.find_one({"id": x["product_id"]}, FIELDS) or {}
            conflicts.append({"product_id": x["product_id"], "name": now.get("name", "Produit supprimé"), "stock": now.get("stock")})
    return {"applied": applied, "conflicts": conflicts, "unchanged": len(lines) - len(applied) - len(conflicts)}


def midnight(day: str, more: int = 0) -> str:
    """The start of a day in Tunisia (UTC+1 all year), as dates are stored."""
    return (datetime.fromisoformat(day).replace(tzinfo=timezone(timedelta(hours=1))) + timedelta(days=more)).astimezone(timezone.utc).isoformat()


MOVE_SORTS = ("at", "name", "reason", "delta", "stock_after", "by")


async def moves(db, product_id: str = "", reason: Iterable[str] = (), q: str = "", page: int = 1, limit: int = 50, *, by: Iterable[str] = (),
                way: Iterable[str] = (), start: str = "", end: str = "", sort: str = "-at") -> dict:
    """`reason`, `by`: any of these; `way`: "in", "out"; `start`, `end`: days of the shop; `sort`: a column, « - » first when it goes down."""
    flt: dict = {}
    if product_id:
        flt["product_id"] = product_id
    for field, values in (("reason", reason), ("by", by)):
        if any(values):
            flt[field] = {"$in": [v for v in values if v]}
    if len(set(way) & {"in", "out"}) == 1:
        flt["delta"] = {"$gt": 0} if "in" in way else {"$lt": 0}
    if start or end:
        flt["at"] = {**({"$gte": midnight(start)} if start else {}), **({"$lt": midnight(end, 1)} if end else {})}
    if q.strip():
        rx = {"$regex": re.escape(q.strip()), "$options": "i"}
        flt["$or"] = [{"name": rx}, {"sku": rx}, {"order_number": rx}]
    total = await db.stock_moves.count_documents(flt)
    key = sort.lstrip("-") if sort.lstrip("-") in MOVE_SORTS else "at"
    order = [(key, -1 if sort.startswith("-") or key != sort else 1), *([("at", -1)] if key != "at" else []), ("id", 1)]
    cursor = db.stock_moves.find(flt, {"_id": 0}).sort(order).skip((page - 1) * limit)
    items = await (cursor.collation({"locale": "fr", "numericOrdering": True}) if key in ("name", "by") else cursor).to_list(limit)
    return {"items": items, "total": total, "page": page, "pages": max(1, -(-total // limit)), "reasons": list(REASONS),
            "people": sorted((x for x in await db.stock_moves.distinct("by") if x), key=str.lower)}
