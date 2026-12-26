"""Sales, costs, expenses and profit of a period.

A sale counts on the day its order was marked delivered (Tunisian day): what is only confirmed is shown apart.
  profit = articles delivered (returns and discounts taken off) + delivery charged to clients
           − purchase cost of these articles (and of the ones returned damaged) − carrier fees − expenses
- The unit cost is the one frozen when the order was confirmed (orders.costs), else today's purchase price.
- Articles whose cost is unknown are counted in the sales and listed as `missing`: the profit is then too high, and says so.
- Carrier fees come from settlements.py: a delivered order pays its parcel, a returned parcel counts on the day it came back.
"""
import uuid
from datetime import date, timedelta
from typing import Dict, List, Optional

try:
    from backend import purchases, settlements
    from backend.settlements import day, delivered_at, money, now_iso
except ModuleNotFoundError:
    import purchases
    import settlements
    from settlements import day, delivered_at, money, now_iso

EXPENSE_CATEGORIES = ("publicite", "emballage", "loyer", "salaires", "transport", "autre")
IN_PROGRESS = ("confirmee", "en_preparation", "expediee")
DORMANT_DAYS = 60
MAX_DAYS = 800


def previous(start: str, end: str) -> tuple:
    """The period of the same length just before."""
    a, b = date.fromisoformat(start), date.fromisoformat(end)
    return (a - (b - a) - timedelta(days=1)).isoformat(), (a - timedelta(days=1)).isoformat()


def bounds(start: str, end: str) -> dict:
    """Stored dates are in UTC: a wide filter, refined with day() afterwards."""
    return {"$gte": (date.fromisoformat(start) - timedelta(days=1)).isoformat(),
            "$lt": (date.fromisoformat(end) + timedelta(days=2)).isoformat()}


def order_figures(order: dict, prices: Dict[str, Optional[float]]) -> dict:
    """One delivered order: {lines: [{product_id, qty, revenue, cost, missing}], revenue, cost, delivery}."""
    damaged: Dict[str, int] = {}
    for i in order["items"]:
        damaged[i["product_id"]] = damaged.get(i["product_id"], 0) + (i.get("damaged_qty") or 0)
    costs, lines = order.get("costs") or {}, []
    for pid, sales in purchases.order_sales(order).items():
        qty, revenue = sum(s["sold"] for s in sales), sum(s["amount"] for s in sales)
        used, unit = qty + damaged.get(pid, 0), costs.get(pid, prices.get(pid))
        lines.append({"product_id": pid, "qty": qty, "revenue": revenue, "cost": 0 if unit is None else used * unit,
                      "missing": used if unit is None else 0})
    return {"lines": lines, "revenue": sum(x["revenue"] for x in lines), "cost": sum(x["cost"] for x in lines),
            "delivery": order.get("delivery_fee") or 0}


async def delivered_orders(db, start: str, end: str) -> List[dict]:
    between = bounds(start, end)
    fields = {**purchases.ORDER_FIELDS, "history": 1, "costs": 1, "delivery_fee": 1, "items.name": 1, "items.damaged_qty": 1}
    found = await db.orders.find({"status": "livree", "$or": [
        {"history": {"$elemMatch": {"status": "livree", "at": between}}},
        {"history.status": {"$ne": "livree"}, "created_at": between}]}, fields).to_list(None)
    return [{**o, "day": d} for o in found if start <= (d := day(delivered_at(o))) <= end]


async def carrier_fees(db, orders: List[dict], start: str, end: str) -> Dict[str, float]:
    """{day: fees}"""
    cfg, days = await settlements.load_settings(db), {o["id"]: o["day"] for o in orders}
    fields = {"_id": 0, "id": 1, "order_id": 1, "state_code": 1, "state_at": 1, "settlement_id": 1}
    back = {"$in": list(settlements.RETURNED)}
    sent = await db.shipments.find({"order_id": {"$in": list(days)}, "status": "sent", "state_code": {"$nin": list(settlements.RETURNED)}},
                                   fields).to_list(None)
    returned = await db.shipments.find({"status": "sent", "state_code": back, "state_at": bounds(start, end)}, fields).to_list(None)
    returned = [s for s in returned if start <= day(s["state_at"]) <= end]
    fees = await settlements.fees_by_shipment(db, sent + returned, cfg)
    out: Dict[str, float] = {}
    for s in sent + returned:
        d = day(s["state_at"]) if s["state_code"] in settlements.RETURNED else days[s["order_id"]]
        out[d] = out.get(d, 0) + fees[s["id"]]
    return out


async def period(db, start: str, end: str, products: Dict[str, dict]) -> dict:
    orders = await delivered_orders(db, start, end)
    prices = {pid: p.get("purchase_price") for pid, p in products.items()}
    fees = await carrier_fees(db, orders, start, end)
    expenses = await db.expenses.find({"date": {"$gte": start, "$lte": end}}, {"_id": 0}).sort([("date", -1), ("created_at", -1)]).to_list(None)
    days: Dict[str, dict] = {}

    def at(d: str) -> dict:
        return days.setdefault(d, {"date": d, "orders": 0, "revenue": 0.0, "profit": 0.0})
    by_product: Dict[str, dict] = {}
    t = {"orders": len(orders), "units": 0, "articles": 0.0, "delivery": 0.0, "cost": 0.0, "missing_units": 0}
    for o in orders:
        f = order_figures(o, prices)
        t["articles"] += f["revenue"]
        t["delivery"] += f["delivery"]
        t["cost"] += f["cost"]
        x = at(o["day"])
        x["orders"] += 1
        x["revenue"] += f["revenue"] + f["delivery"]
        x["profit"] += f["revenue"] + f["delivery"] - f["cost"]
        names = {i["product_id"]: i.get("name", "") for i in o["items"]}
        for li in f["lines"]:
            p = products.get(li["product_id"]) or {}
            row = by_product.setdefault(li["product_id"], {
                "id": li["product_id"], "name": p.get("name") or names.get(li["product_id"], ""), "sku": p.get("sku", ""),
                "category": p.get("category", ""), "image": (p.get("images") or [""])[0], "qty": 0, "revenue": 0.0, "cost": 0.0, "missing": 0})
            for k in ("qty", "revenue", "cost", "missing"):
                row[k] += li[k]
            t["units"] += li["qty"]
            t["missing_units"] += li["missing"]
    for d, fee in fees.items():
        at(d)["profit"] -= fee
    for e in expenses:
        at(e["date"])["profit"] -= e["amount"]
    t["fees"], t["expenses"] = sum(fees.values()), sum(e["amount"] for e in expenses)
    t["revenue"] = t["articles"] + t["delivery"]
    t["gross"] = t["articles"] - t["cost"]
    t["profit"] = t["revenue"] - t["cost"] - t["fees"] - t["expenses"]
    rows = [{**r, "revenue": money(r["revenue"]), "cost": money(r["cost"]), "margin": None if r["missing"] else money(r["revenue"] - r["cost"])}
            for r in by_product.values() if r["qty"] or r["cost"]]
    return {"totals": {k: money(v) if isinstance(v, float) else v for k, v in t.items()}, "days": days,
            "products": sorted(rows, key=lambda r: -r["revenue"]), "expenses": expenses}


async def in_progress(db, start: str, end: str) -> dict:
    """Orders of the period that are confirmed but not delivered: not in the profit yet."""
    found = await db.orders.find({"status": {"$in": list(IN_PROGRESS)}, "created_at": bounds(start, end)}, purchases.ORDER_FIELDS).to_list(None)
    found = [o for o in found if start <= day(o["created_at"]) <= end]
    return {"orders": len(found), "amount": money(sum(s["amount"] for o in found for ss in purchases.order_sales(o).values() for s in ss))}


async def dormant(db, products: Dict[str, dict], today: str) -> List[dict]:
    """In stock, on the site for a while, and not ordered for DORMANT_DAYS."""
    since = (date.fromisoformat(today) - timedelta(days=DORMANT_DAYS)).isoformat()
    ordered = set(await db.orders.distinct("items.product_id", {"status": {"$ne": "annulee"}, "created_at": {"$gte": since}}))
    rows = [{"id": p["id"], "name": p.get("name", ""), "sku": p.get("sku", ""), "image": (p.get("images") or [""])[0], "stock": p["stock"],
             "value": None if p.get("purchase_price") is None else money(p["purchase_price"] * p["stock"])}
            for p in products.values() if (p.get("stock") or 0) > 0 and p["id"] not in ordered and (p.get("created_at") or "") < since
            and not p.get("is_deleted") and p.get("status") != "archived"]
    return sorted(rows, key=lambda r: -(r["value"] or 0))


async def report(db, start: str, end: str, today: str) -> dict:
    products = {p["id"]: p async for p in db.products.find({}, {"_id": 0, "id": 1, "name": 1, "sku": 1, "category": 1, "images": 1, "stock": 1,
                                                                "purchase_price": 1, "created_at": 1, "status": 1, "is_deleted": 1})}
    now, prev = await period(db, start, end, products), previous(start, end)
    before = await period(db, *prev, products)
    a, b = date.fromisoformat(start), date.fromisoformat(end)
    empty = {"orders": 0, "revenue": 0.0, "profit": 0.0}
    series = [{**empty, **now["days"].get(d, {}), "date": d} for d in ((a + timedelta(days=i)).isoformat() for i in range((b - a).days + 1))]
    if len(series) > 92:  # a long period is drawn by month
        months: Dict[str, dict] = {}
        for x in series:
            m = months.setdefault(x["date"][:7], {**empty, "date": x["date"][:7]})
            for k in empty:
                m[k] += x[k]
        series = list(months.values())
    categories: Dict[str, dict] = {}
    for r in now["products"]:
        c = categories.setdefault(r["category"], {"category": r["category"], "qty": 0, "revenue": 0.0})
        c["qty"] += r["qty"]
        c["revenue"] = money(c["revenue"] + r["revenue"])
    spent: Dict[str, float] = {}
    for e in now["expenses"]:
        spent[e["category"]] = money(spent.get(e["category"], 0) + e["amount"])
    sleeping = await dormant(db, products, today)
    return {"start": start, "end": end, "previous": {"start": prev[0], "end": prev[1], "totals": before["totals"]},
            "totals": now["totals"], "in_progress": await in_progress(db, start, end),
            "series": [{**x, "revenue": money(x["revenue"]), "profit": money(x["profit"])} for x in series],
            "products": now["products"], "categories": sorted(categories.values(), key=lambda c: -c["revenue"]),
            "expenses": now["expenses"], "expenses_by_category": spent,
            "dormant": sleeping[:100], "dormant_count": len(sleeping), "dormant_value": money(sum(r["value"] or 0 for r in sleeping))}


# ---------- Expenses ----------
async def add_expense(db, fields: dict, by: str) -> dict:
    doc = {"id": str(uuid.uuid4()), **fields, "amount": money(fields["amount"]), "created_by": by, "created_at": now_iso()}
    await db.expenses.insert_one(dict(doc))
    return doc


async def delete_expense(db, expense_id: str) -> Optional[dict]:
    return await db.expenses.find_one_and_delete({"id": expense_id}, projection={"_id": 0})
