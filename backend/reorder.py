"""What to buy again: suggested quantity = sales per day × days to cover − stock.

Sales per day are read on the last 30 days, or since the product was added when it is newer (at least 7 days, so that one sale on
the first day does not order a hundred). A product under its alert threshold that does not sell is listed without a quantity.
Stock and sales are per product: the site does not follow the stock of each size or colour.
"""
import io
import math
from datetime import datetime, timedelta, timezone
from typing import List

try:
    from backend import purchases
except ModuleNotFoundError:
    import purchases

SETTINGS_ID = "reorder"
WINDOW, MIN_DAYS = 30, 7
DEFAULT_COVER = 30
ON_SALE = {"status": {"$in": ["active", None]}, "is_deleted": {"$ne": True}}


async def cover_days(db) -> int:
    return (await db.settings.find_one({"_id": SETTINGS_ID}) or {}).get("cover_days", DEFAULT_COVER)


async def save_cover_days(db, days: int) -> None:
    await db.settings.update_one({"_id": SETTINGS_ID}, {"$set": {"cover_days": days}}, upsert=True)


def days_on_sale(created_at, now: datetime) -> int:
    try:
        at = datetime.fromisoformat(created_at)
        at = at if at.tzinfo else at.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return WINDOW
    return max(MIN_DAYS, min(WINDOW, (now - at).days))


def advice(stock: int, threshold: int, sold: int, days: int, cover: int) -> dict:
    per_day = sold / days
    return {"sold_30d": sold, "suggested": max(0, math.ceil(round(per_day * cover - stock, 6))),
            "days_left": math.floor(stock / per_day) if per_day else None, "low": stock <= threshold}


async def suggestions(db, cover: int, low_threshold: int) -> List[dict]:
    now = datetime.now(timezone.utc)
    since = (now - timedelta(days=WINDOW)).isoformat()
    sold: dict = {}
    async for o in db.orders.find({"status": {"$in": list(purchases.SOLD_STATUSES)}, "created_at": {"$gte": since}}, purchases.ORDER_FIELDS):
        for pid, lines in purchases.order_sales(o).items():
            sold[pid] = sold.get(pid, 0) + sum(x["sold"] for x in lines)
    products = await db.products.find(ON_SALE, {**purchases.PRODUCT_FIELDS, "low_stock_threshold": 1, "category": 1}).to_list(None)
    refs = {r["id"]: r for r in await purchases.references(db, (p.get("purchase_order_id") for p in products))}
    rows = []
    for p in products:
        stock = max(0, p.get("stock") or 0)
        threshold = p.get("low_stock_threshold")
        a = advice(stock, low_threshold if threshold is None else threshold, sold.get(p["id"], 0), days_on_sale(p.get("created_at"), now), cover)
        if not a["suggested"] and not a["low"]:
            continue
        cost = p.get("purchase_price")
        rows.append({"id": p["id"], "sku": p.get("sku", ""), "name": p.get("name", ""), "brand": p.get("brand", ""), "category": p.get("category", ""),
                     "image": (p.get("images") or [""])[0], "stock": stock, **a,
                     "purchase_price": cost, "purchase_total": None if cost is None else purchases.money(cost * a["suggested"]),
                     "supplier": refs.get(p.get("purchase_order_id"), {}).get("supplier", "")})
    return sorted(rows, key=lambda r: (r["supplier"].lower(), r["days_left"] if r["days_left"] is not None else 10 ** 6, r["name"].lower()))


def to_xlsx(rows: List[dict], cover: int, supplier_known: bool) -> bytes:
    """The list to send or to take along: no selling price, no client, no cost."""
    import xlsxwriter
    buf = io.BytesIO()
    book = xlsxwriter.Workbook(buf, {"in_memory": True})
    line = {"border": 1, "border_color": "#CDCDCD", "valign": "top"}
    title, head = book.add_format({"bold": True, "font_size": 16}), book.add_format({**line, "bold": True, "font_color": "#FFFFFF", "bg_color": "#0A0A0A"})
    text, number, grey = book.add_format({**line, "text_wrap": True}), book.add_format(line), book.add_format({"font_color": "#6E6E6E"})
    ws = book.add_worksheet("À commander")
    columns = [("Fournisseur", 24, "supplier")] if supplier_known else []
    columns += [("Référence", 20, "sku"), ("Désignation", 46, "name"), ("Marque", 18, "brand"), ("Stock", 9, "stock"),
                ("Vendus 30 j", 12, "sold_30d"), ("À commander", 14, "suggested")]
    ws.write_string(0, 0, "WMARKET · À commander", title)
    ws.write_string(1, 0, f"Quantités pour couvrir {cover} jours de ventes", grey)
    for c, (label, width, _key) in enumerate(columns):
        ws.set_column(c, c, width)
        ws.write_string(3, c, label, head)
    for r, row in enumerate(rows, 4):
        for c, (_label, _width, key) in enumerate(columns):
            # write_string: a name starting with « = » stays text
            if isinstance(row[key], int):
                ws.write_number(r, c, row[key], number)
            else:
                ws.write_string(r, c, str(row[key] or ""), text)
    ws.set_paper(9)
    ws.set_landscape()
    ws.fit_to_pages(1, 0)
    ws.repeat_rows(3)
    book.close()
    return buf.getvalue()


# ---------- Daily e-mail ----------
async def newly_low(db, low_expr: dict) -> List[dict]:
    """Products on sale that went under their threshold (or out of stock) since the last e-mail."""
    under = {"$or": [{"stock": {"$lte": 0}}, {"$expr": low_expr}]}
    await db.products.update_many({"low_alerted_at": {"$exists": True}, "$nor": [under]}, {"$unset": {"low_alerted_at": ""}})
    return await db.products.find({"$and": [ON_SALE, under, {"low_alerted_at": None}]},
                                  {"_id": 0, "id": 1, "sku": 1, "name": 1, "stock": 1}).sort("stock", 1).to_list(500)


async def mark_alerted(db, products: List[dict], at: str) -> None:
    await db.products.update_many({"id": {"$in": [p["id"] for p in products]}}, {"$set": {"low_alerted_at": at}})
