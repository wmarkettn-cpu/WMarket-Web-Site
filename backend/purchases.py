"""Supplier purchase orders (« bons de commande »), collection purchase_orders.

- A product belongs to one purchase order at most. The link and the purchase figures live on the product:
  `purchase_order_id`, `purchase_price` (unit cost, DT) and `purchase_qty` (units bought).
- Reference (field `number`): BC-<date>-<n° of the day>, e.g. BC-20261225-01, unless the shop types its own. It can
  be renamed, stays unique (index; letter case ignored) and an automatic number is never given twice, even after a
  deletion. Products point to the id of the purchase order: renaming it breaks no link.
- Sales are read from the orders, never stored: a unit counts as sold once its order is confirmed, shipped or
  delivered, minus the units returned. A pending order is shown but not counted; a cancelled one is ignored.
- Units sold outside the site (in the shop, before the site) have no order: `purchase_sold` on the product, at
  `purchase_sold_price` each. When that price is unknown the units count as sold, but not in the turnover nor the profit.
- What was already cashed in (closings.py) is kept apart: see `open` and `cashed` on each line.
- Turnover is what clients really pay for the articles: the loyalty or promo discount is prorated, delivery excluded.

Purchase prices are internal: server.public_view() only lets a fixed list of fields out to the shop.
"""
import re
from typing import Dict, Iterable, List, Optional

from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

try:
    from backend import closings, stock as stock_rules
    from backend.settlements import day, delivered_at, credits_of, owed
except ModuleNotFoundError:
    import closings
    import stock as stock_rules
    from settlements import day, delivered_at, credits_of, owed

STATUSES = ["brouillon", "commande", "recu", "cloture"]
SOLD_STATUSES = ("confirmee", "en_preparation", "expediee", "livree")
OUTSIDE = "hors_site"  # status of the sale line that stands for the units sold outside the site
NO_ORDER = "none"  # pseudo id: the products that are in no purchase order
ORDER_FIELDS = {"_id": 0, "id": 1, "number": 1, "created_at": 1, "status": 1, "customer.full_name": 1, "customer.phone": 1,
                "loyalty_discount": 1, "promo_discount": 1, "admin_discount": 1, "items.product_id": 1, "items.option": 1, "items.price": 1, "items.qty": 1,
                "items.returned_qty": 1, "history": 1}
PRODUCT_FIELDS = {"_id": 0, "id": 1, "sku": 1, "name": 1, "brand": 1, "images": 1, "price": 1, "stock": 1, "status": 1, "category": 1,
                  "is_deleted": 1, "created_at": 1, "purchase_order_id": 1, "purchase_price": 1, "purchase_qty": 1,
                  "purchase_paid": 1, "purchase_sold": 1, "purchase_sold_price": 1}


def money(n) -> float:
    return round(n or 0, 3)


async def next_number(db, day: str) -> str:
    """'2026-12-25' -> 'BC-20261225-01', then -02... The counter is atomic and never goes back."""
    key = {"_id": f"purchase_order:{day}"}
    for attempt in range(3):
        try:
            c = await db.counters.find_one_and_update(key, {"$inc": {"n": 1}}, upsert=True,
                                                      return_document=ReturnDocument.AFTER)
            return f"BC-{day.replace('-', '')}-{c['n']:02d}"
        except DuplicateKeyError:  # two first purchase orders of the day at the same moment
            if attempt == 2:
                raise


async def number_taken(db, number: str, except_id: Optional[str] = None) -> bool:
    return bool(await db.purchase_orders.find_one(
        {"number": {"$regex": f"^{re.escape(number)}$", "$options": "i"}, "id": {"$ne": except_id}}, {"_id": 1}))


# ---------- Sales ----------
def order_sales(order: dict) -> Dict[str, List[dict]]:
    """{product_id: [sale lines]} of one order."""
    items = order.get("items", [])
    gross = sum(i["price"] * i["qty"] for i in items)
    off = (order.get("loyalty_discount") or 0) + (order.get("promo_discount") or 0) + (order.get("admin_discount") or 0)
    paid = 1 - min(1, off / gross) if gross else 1
    customer = order.get("customer") or {}
    out: Dict[str, List[dict]] = {}
    for i in items:
        returned = i.get("returned_qty") or 0
        out.setdefault(i.get("product_id"), []).append({
            "order_id": order["id"], "number": order.get("number", ""), "date": order.get("created_at"),
            "day": day(delivered_at(order) if order["status"] == "livree" else order.get("created_at")),
            "status": order["status"], "client": customer.get("full_name", ""), "phone": customer.get("phone", ""),
            "option": i.get("option", ""), "price": i["price"], "qty": i["qty"], "returned": returned,
            "sold": i["qty"] - returned if order["status"] in SOLD_STATUSES else 0,
            "amount": money(i["price"] * (i["qty"] - returned) * paid),
        })
    return out


async def sales_by_product(db, product_ids: Iterable[str]) -> Dict[str, List[dict]]:
    ids = set(product_ids)
    out: Dict[str, List[dict]] = {}
    if not ids:
        return out
    cursor = db.orders.find(
        {"items.product_id": {"$in": list(ids)}, "status": {"$ne": "annulee"}},
        ORDER_FIELDS).sort("created_at", -1)
    async for order in cursor:
        for pid, lines in order_sales(order).items():
            if pid in ids:
                out.setdefault(pid, []).extend(lines)
    return out


def outside_sales(p: dict) -> List[dict]:
    """The units sold outside the site, as a sale line."""
    qty, price = p.get("purchase_sold") or 0, p.get("purchase_sold_price")
    if qty <= 0:
        return []
    return [{"order_id": OUTSIDE, "number": "", "date": None, "day": "", "status": OUTSIDE, "client": "", "phone": "", "option": "",
             "price": price, "qty": qty, "returned": 0, "sold": qty, "amount": money((price or 0) * qty)}]


def product_line(p: dict, sales: List[dict]) -> dict:
    """A product as a purchase order shows it: what was bought, what was sold, to whom and for how much."""
    sales = sales + outside_sales(p)
    unpriced = any(s["price"] is None for s in sales)  # sold, but nobody knows for how much
    stock, cost = max(0, p.get("stock") or 0), p.get("purchase_price")
    sold = sum(s["sold"] for s in sales)
    qty = p.get("purchase_qty")
    qty = stock + sold if qty is None else qty
    total = stock_rules.paid(p)  # units bought at several prices: what was really paid, and their average cost
    total = (cost or 0) * qty if total is None else total
    average = cost if cost is None or not qty else total / qty
    revenue = sum(s["amount"] for s in sales if s["sold"])
    state = "non_vendu" if sold <= 0 else "vendu" if sold >= qty else "partiel"
    return {
        "id": p["id"], "sku": p.get("sku", ""), "name": p.get("name", ""), "brand": p.get("brand", ""), "category": p.get("category", ""),
        "image": (p.get("images") or [""])[0], "price": p.get("price"), "stock": stock,
        "status": "archived" if p.get("is_deleted") else p.get("status") or "active",
        "purchase_price": cost, "purchase_qty": qty, "purchase_total": money(total), "unit_cost": average,
        "sale_state": state, "sold_qty": sold, "sold_cost": money((average or 0) * sold), "pending_qty": sum(s["qty"] for s in sales if s["status"] == "en_attente"),
        "revenue": money(revenue), "delivered_revenue": money(sum(s["amount"] for s in sales if s["status"] in ("livree", OUTSIDE))),
        "profit": None if cost is None or unpriced else money(revenue - average * sold), "missing_sale_price": unpriced, "sales": sales,
    }


def totals(lines: List[dict]) -> dict:
    """Figures of a purchase order. Profit leaves out the products without a purchase price (`missing_cost`)
    and those sold at an unknown price (`missing_sale_price`)."""
    def add(key):
        return sum(x[key] or 0 for x in lines)
    return {
        "articles": len(lines), "units": add("purchase_qty"), "purchase_total": money(add("purchase_total")),
        "sold_units": add("sold_qty"), "pending_units": add("pending_qty"), "stock_units": add("stock"), "sold_cost": money(add("sold_cost")),
        "revenue": money(add("revenue")), "delivered_revenue": money(add("delivered_revenue")),
        "profit": money(add("profit")), "missing_cost": sum(1 for x in lines if x["purchase_price"] is None),
        "missing_sale_price": sum(1 for x in lines if x["missing_sale_price"]),
        **{state: sum(1 for x in lines if x["sale_state"] == state) for state in ("vendu", "partiel", "non_vendu")},
    }


# ---------- Reading ----------
def in_order(order_id: str) -> dict:
    """Filter of the products of a purchase order; « none » = catalogue products that are in no purchase order."""
    if order_id == NO_ORDER:  # None also matches the products that predate the field
        return {"purchase_order_id": None, "status": {"$ne": "archived"}, "is_deleted": {"$ne": True}}
    return {"purchase_order_id": order_id}


async def lines_of(db, flt: dict) -> List[dict]:
    products = await db.products.find(flt, PRODUCT_FIELDS).sort([("created_at", -1), ("id", 1)]).to_list(None)
    sales = await sales_by_product(db, [p["id"] for p in products])
    order_ids = list({s["order_id"] for lines in sales.values() for s in lines})
    debts, credits = await owed(db, order_ids), await credits_of(db, order_ids)
    for s in (s for lines in sales.values() for s in lines):
        s["owed"] = debts.get(s["order_id"])  # closings.py: not cashed in before the client has paid everything
        s["credit"] = credits.get(s["order_id"])
    cashed = await closings.items_of(db, [p["id"] for p in products])
    return [{**closings.split(product_line(p, sales.get(p["id"], [])), cashed.get(p["id"], [])), "purchase_order_id": p.get("purchase_order_id")} for p in products]


async def references(db, ids: Optional[Iterable[str]] = None) -> List[dict]:
    """[{id, reference, supplier, status}], newest first: the choices of a list, or the labels of some ids."""
    flt = {} if ids is None else {"id": {"$in": [i for i in set(ids) if i]}}
    orders = await db.purchase_orders.find(flt, {"_id": 0}).sort("created_at", -1).to_list(None)
    return [{"id": o["id"], "reference": o["number"],
             "supplier": o.get("supplier", ""), "status": o["status"]} for o in orders]


def view(order: dict, lines: List[dict]) -> dict:
    return {**{k: v for k, v in order.items() if k != "_id"}, "reference": order["number"], "totals": totals(lines)}


SHORT = ("id", "name", "sku", "brand", "category", "purchase_price", "missing_sale_price", "finished", "sale_state", "purchase_qty", "purchase_total", "sold_qty",
         "sold_cost", "pending_qty", "stock", "revenue", "delivered_revenue", "profit", "open", "cashed", "ready", "blocked")


async def overview(db) -> dict:
    """Every purchase order with its figures and its products (short lines: the page adds up the ones its filters keep),
    the grand total and the products still to be classified."""
    orders = await db.purchase_orders.find({}, {"_id": 0}).sort("created_at", -1).to_list(None)
    lines = await lines_of(db, {"purchase_order_id": {"$in": [o["id"] for o in orders]}})
    groups: Dict[str, List[dict]] = {}
    for line in lines:
        groups.setdefault(line["purchase_order_id"], []).append(line)
    return {"items": [{**view(o, groups.get(o["id"], [])), "lines": [{k: x[k] for k in SHORT} for x in groups.get(o["id"], [])]} for o in orders], "totals": totals(lines),
            "unassigned": await db.products.count_documents(in_order(NO_ORDER)),
            "suppliers": sorted({o["supplier"] for o in orders if o.get("supplier")}, key=str.lower)}


async def detail(db, order_id: str) -> Optional[dict]:
    if order_id == NO_ORDER:
        lines = await lines_of(db, in_order(NO_ORDER))
        return {"id": NO_ORDER, "reference": "Sans bon de commande", "totals": totals(lines), "products": lines}
    order = await db.purchase_orders.find_one({"id": order_id}, {"_id": 0})
    if not order:
        return None
    lines = await lines_of(db, in_order(order_id))
    return {**view(order, lines), "products": lines}


# ---------- Writing ----------
async def assign(db, order_id: str, product_ids: List[str], now: str) -> int:
    """Puts products in a purchase order (moving them from another one). A product with no quantity bought yet
    gets the units it has in stock plus those already sold."""
    products = await db.products.find({"id": {"$in": product_ids}, "purchase_order_id": {"$ne": order_id}},
                                      {"_id": 0, "id": 1, "stock": 1, "purchase_qty": 1, "purchase_sold": 1}).to_list(None)
    sales = await sales_by_product(db, [p["id"] for p in products if p.get("purchase_qty") is None])
    for p in products:
        fields = {"purchase_order_id": order_id, "updated_at": now}
        if p.get("purchase_qty") is None:
            fields["purchase_qty"] = max(0, p.get("stock") or 0) + (p.get("purchase_sold") or 0) + sum(s["sold"] for s in sales.get(p["id"], []))
        await db.products.update_one({"id": p["id"]}, {"$set": fields})
    return len(products)


async def detach(db, order_id: str, now: str, product_ids: Optional[List[str]] = None) -> int:
    """Takes products out of a purchase order (all of them by default); their purchase price is kept."""
    flt: dict = {"purchase_order_id": order_id}
    if product_ids is not None:
        flt["id"] = {"$in": product_ids}
    res = await db.products.update_many(flt, {"$set": {"purchase_order_id": None, "purchase_qty": None, "updated_at": now}})
    return res.modified_count


def clean_line(name: Optional[str]) -> str:
    """A supplier or a reference: one line, no double spaces."""
    return re.sub(r"\s+", " ", name or "").strip()
