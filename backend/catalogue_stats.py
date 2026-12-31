"""Admin > Produits > Statistiques: the stock as it is now, and what was bought and sold over a period.

- Stock: archived products left out. Its value at cost leaves out the ones without a purchase price (`missing_cost`).
- Purchases: the purchase orders dated in the period, drafts left out, with their figures of today (purchases.py).
- Sales: orders of the period once confirmed, returns and discounts taken off, delivery excluded (same rule as the
  purchase orders). The profit report (finance.py) counts them on the delivery day instead.
- With a filter (categories, suppliers, brands, product), every figure only counts the products it keeps: an order or a purchase order
  counts when it has one of them, for their part only. A product deleted for good belongs to no filter.
"""
from datetime import date, timedelta
from typing import Dict, Iterable, List

try:
    from backend import finance, purchases
    from backend.settlements import day, money
except ModuleNotFoundError:
    import finance
    import purchases
    from settlements import day, money



def stock_figures(products: List[dict], default_low: int) -> dict:
    t = {"products": len(products), "units": 0, "cost_value": 0.0, "sale_value": 0.0, "missing_cost": 0, "out": 0, "low": 0}
    categories: Dict[str, dict] = {}
    for p in products:
        n, cost = max(0, p.get("stock") or 0), p.get("purchase_price")
        threshold = p.get("low_stock_threshold")
        c = categories.setdefault(p.get("category", ""), {"category": p.get("category", ""), "products": 0, "units": 0, "cost_value": 0.0, "sale_value": 0.0})
        t["out"] += n == 0
        t["low"] += 0 < n <= (default_low if threshold is None else threshold)
        t["missing_cost"] += n > 0 and cost is None
        c["products"] += 1
        for x in (t, c):
            x["units"] += n
            x["cost_value"] += n * (cost or 0)
            x["sale_value"] += n * (p.get("price") or 0)
    for x in (t, *categories.values()):
        x["cost_value"], x["sale_value"] = money(x["cost_value"]), money(x["sale_value"])
    return {**t, "categories": sorted(categories.values(), key=lambda c: -c["units"])}


async def report(db, start: str, end: str, default_low: int, category: Iterable[str] = (), supplier: Iterable[str] = (), q: str = "",
                 brand: Iterable[str] = ()) -> dict:
    """`category`, `supplier`, `brand`: a product counts with any of the values given; nothing given, every product."""
    fields = {**purchases.PRODUCT_FIELDS, "name_ar": 1, "category": 1, "low_stock_threshold": 1}
    suppliers_of = {o["id"]: o.get("supplier") or "" async for o in db.purchase_orders.find({}, {"_id": 0, "id": 1, "supplier": 1})}
    category, supplier, brand = ({v for v in values if v} for values in (category, supplier, brand))
    filtered, text = bool(category or supplier or brand or q.strip()), q.strip().lower()
    brands = sorted({b for b in await db.products.distinct("brand") if b}, key=str.lower)

    def kept(p: dict) -> bool:
        return ((not category or p.get("category") in category) and (not supplier or suppliers_of.get(p.get("purchase_order_id")) in supplier)
                and (not brand or p.get("brand") in brand)
                and (not text or any(text in (p.get(k) or "").lower() for k in ("name", "name_ar", "sku", "brand"))))
    products = {p["id"]: p async for p in db.products.find({}, fields) if kept(p)}
    current = [p for p in products.values() if not p.get("is_deleted") and p.get("status") != "archived"]

    a, b = date.fromisoformat(start), date.fromisoformat(end)
    days = [(a + timedelta(days=i)).isoformat() for i in range((b - a).days + 1)]
    cut = 7 if len(days) > 92 else 10  # a long period is drawn by month
    series = {d[:cut]: {"date": d[:cut], "purchases": 0.0, "sales": 0.0, "units": 0} for d in days}

    bought = {"orders": 0, "units": 0, "amount": 0.0, "missing_cost": 0}
    suppliers: Dict[str, dict] = {}
    pos = await db.purchase_orders.find({"date": {"$gte": start, "$lte": end}, "status": {"$ne": "brouillon"}}, {"_id": 0}).to_list(None)
    lines: Dict[str, List[dict]] = {}  # purchase order -> its products
    for p in products.values():
        if p.get("purchase_order_id"):
            lines.setdefault(p["purchase_order_id"], []).append(p)
    if filtered:
        pos = [o for o in pos if o["id"] in lines]
    ids = [p["id"] for o in pos for p in lines.get(o["id"], [])]
    sold_ever = await purchases.sales_by_product(db, ids)  # a quantity never typed is the stock plus the units sold
    for o in pos:
        f = purchases.totals([purchases.product_line(p, sold_ever.get(p["id"], [])) for p in lines.get(o["id"], [])])
        s = suppliers.setdefault(o.get("supplier") or "", {"supplier": o.get("supplier") or "", "orders": 0, "units": 0, "amount": 0.0})
        for x in (bought, s):
            x["orders"] += 1
            x["units"] += f["units"]
            x["amount"] = money(x["amount"] + f["purchase_total"])
        bought["missing_cost"] += f["missing_cost"]
        series[o["date"][:cut]]["purchases"] += f["purchase_total"]

    sold = {"orders": 0, "units": 0, "amount": 0.0}
    top: Dict[str, dict] = {}
    categories: Dict[str, dict] = {}
    cursor = db.orders.find({"status": {"$in": list(purchases.SOLD_STATUSES)}, "created_at": finance.bounds(start, end)},
                            {**purchases.ORDER_FIELDS, "items.name": 1})
    async for o in cursor:
        d = day(o["created_at"])
        if not start <= d <= end:
            continue
        names = {i.get("product_id"): i.get("name", "") for i in o["items"]}
        mine = {pid: sales for pid, sales in purchases.order_sales(o).items() if not filtered or pid in products}
        sold["orders"] += bool(mine) or not filtered
        for pid, sales in mine.items():
            units, amount, p = sum(s["sold"] for s in sales), sum(s["amount"] for s in sales), products.get(pid) or {}
            row = top.setdefault(pid, {"id": pid, "name": p.get("name") or names.get(pid, ""), "sku": p.get("sku", ""),
                                       "image": (p.get("images") or [""])[0], "stock": max(0, p.get("stock") or 0), "units": 0, "amount": 0.0})
            cat = categories.setdefault(p.get("category", ""), {"category": p.get("category", ""), "units": 0, "amount": 0.0})
            for x in (sold, row, cat):
                x["units"] += units
                x["amount"] += amount
            series[d[:cut]]["sales"] += amount
            series[d[:cut]]["units"] += units
    for x in (sold, *top.values(), *categories.values()):
        x["amount"] = money(x["amount"])

    moves: Dict[str, dict] = {}
    async for m in db.stock_moves.find({"at": finance.bounds(start, end)}, {"_id": 0, "at": 1, "reason": 1, "delta": 1, "product_id": 1}):
        if start <= day(m["at"]) <= end and (not filtered or m.get("product_id") in products):
            x = moves.setdefault(m["reason"], {"reason": m["reason"], "in": 0, "out": 0})
            x["in" if m["delta"] > 0 else "out"] += abs(m["delta"])
    return {"start": start, "end": end, "choices": {"brands": brands, "suppliers": sorted({s for s in suppliers_of.values() if s}, key=str.lower)}, "stock": stock_figures(current, default_low),
            "purchases": {**bought, "suppliers": sorted(suppliers.values(), key=lambda s: -s["amount"])},
            "sales": {**sold, "categories": sorted(categories.values(), key=lambda c: -c["amount"]),
                      "products": sorted((r for r in top.values() if r["units"]), key=lambda r: (-r["units"], -r["amount"]))},
            "moves": sorted(moves.values(), key=lambda m: -(m["in"] + m["out"])),
            "series": [{**x, "purchases": money(x["purchases"]), "sales": money(x["sales"])} for x in series.values()]}
