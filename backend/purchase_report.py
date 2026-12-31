"""The products of the purchase orders with what was sold, as a file for the shop: PDF or Excel, as filtered on the page.

Internal: it shows sales and profit. The file for the supplier is purchase_export.py."""
import io
from typing import List

try:
    from backend.credit_export import dt, facts, new_pdf, table
    from backend.purchase_export import amount, designation, one_line
    from backend.purchases import totals
except ModuleNotFoundError:
    from credit_export import dt, facts, new_pdf, table
    from purchase_export import amount, designation, one_line
    from purchases import totals

STATES = {"vendu": "Vendu", "partiel": "Vendu en partie", "non_vendu": "Non vendu"}
BOOKS = {"open": "pas encore encaissé", "cashed": "déjà encaissé", "all": "tout"}
# label, width, key of the line, number (counted at the bottom)
COLUMNS = [("Bon", 24, "po", False), ("Référence", 24, "sku", False), ("Désignation", 56, "label", False), ("Qté", 12, "purchase_qty", True),
           ("Prix d'achat", 24, "purchase_price", False), ("Total achat", 26, "purchase_total", True), ("Vendu", 14, "sold_qty", True),
           ("Achat des vendus", 26, "sold_cost", True), ("Vente des vendus", 26, "revenue", True), ("Bénéfice", 25, "profit", True), ("État", 30, "state", False)]
MONEY = ("purchase_price", "purchase_total", "sold_cost", "revenue", "profit")


def rows_of(lines: List[dict], book: str) -> List[dict]:
    out = []
    for p in lines:
        cashed = f" · encaissé : {p['cashed']['sold_qty']}" if p["cashed"] and book != "cashed" else ""
        no_cost = {"purchase_total": None, "sold_cost": None} if p["purchase_price"] is None else {}
        out.append({**p, **no_cost, "po": p["purchase_order"] or "—", "sku": one_line(p["sku"]), "label": designation(p), "state": STATES[p["sale_state"]] + cashed})
    return out


def summary(lines: List[dict], book: str, filters: str, today: str) -> tuple:
    t = totals(lines)
    missing = [f"{t['missing_cost']} sans prix d'achat"] * bool(t["missing_cost"]) + [f"{t['missing_sale_price']} sans prix vendu"] * bool(t["missing_sale_price"])
    return t, [("Au", "/".join(reversed(today.split("-")))), ("Chiffres", BOOKS[book]), *([("Filtres", filters)] if filters else []),
               ("Produits", f"{t['articles']} · {t['vendu']} vendu(s), {t['partiel']} en partie, {t['non_vendu']} non vendu(s)"),
               ("Achat des vendus", dt(t["sold_cost"])), ("Vente des vendus", dt(t["revenue"])), ("Bénéfice", dt(t["profit"])),
               *([("Non comptés", ", ".join(missing))] if missing else [])]


def build(lines: List[dict], book: str, kind: str, title: str, filters: str, today: str) -> bytes:
    """`lines`: closings.book of purchases.lines_of, each with its `purchase_order` (the reference)."""
    t, info = summary(lines, book, filters, today)
    columns = COLUMNS if len({p["purchase_order"] for p in lines}) > 1 else COLUMNS[1:]
    rows = rows_of(lines, book)
    bottom = {**t, "purchase_qty": t["units"], "sold_qty": t["sold_units"]}
    return (to_pdf if kind == "pdf" else to_xlsx)(title, info, columns, rows, bottom)


def to_pdf(title, info, columns, rows, bottom) -> bytes:
    def cell(key, value):
        return "—" if value is None else amount(value) if key in MONEY else str(value)
    pdf = new_pdf(title, "landscape")
    facts(pdf, *info)
    last = ["Total", *(cell(k, bottom[k]) if counted else "" for _, _, k, counted in columns[1:])]
    table(pdf, [c[0] for c in columns], tuple(c[1] for c in columns), [*([cell(k, r[k]) for _, _, k, _ in columns] for r in rows), last],
          tuple(i for i, c in enumerate(columns) if c[3] or c[2] in MONEY))
    return bytes(pdf.output())


def to_xlsx(title, info, columns, rows, bottom) -> bytes:
    import xlsxwriter
    from xlsxwriter.utility import xl_col_to_name

    buf = io.BytesIO()
    book = xlsxwriter.Workbook(buf, {"in_memory": True})
    line, money = {"border": 1, "border_color": "#CDCDCD", "valign": "top"}, {"num_format": "#,##0.000"}
    strong = {"bold": True, "bg_color": "#FFD300"}
    text, price = book.add_format({**line, "text_wrap": True}), book.add_format({**line, **money})
    total, total_price = book.add_format({**line, **strong}), book.add_format({**line, **strong, **money})
    ws = book.add_worksheet("Produits")
    ws.write_string(0, 0, title, book.add_format({"bold": True, "font_size": 16}))
    row = 1
    for label, value in info:
        ws.write_string(row, 0, f"{label} : {value}")
        row += 1
    head = row + 1
    for c, (label, width, _, _) in enumerate(columns):
        ws.set_column(c, c, max(10, width * 0.75))
        ws.write_string(head, c, label, book.add_format({**line, "bold": True, "font_color": "#FFFFFF", "bg_color": "#0A0A0A", "text_wrap": True}))
    for r, x in enumerate(rows, head + 1):
        for c, (_, _, key, _) in enumerate(columns):
            style = price if key in MONEY else text
            if x[key] is None:
                ws.write_blank(r, c, None, style)
            elif isinstance(x[key], str):  # a name starting with « = » stays text
                ws.write_string(r, c, x[key], style)
            else:
                ws.write_number(r, c, x[key], style)
    end = head + len(rows)
    ws.write_string(end + 1, 0, "Total", total)
    for c, (_, _, key, counted) in enumerate(columns[1:], 1):
        if counted:  # SUBTOTAL: follows the filters of Excel
            name = xl_col_to_name(c)
            ws.write_formula(end + 1, c, f"=SUBTOTAL(109,{name}{head + 2}:{name}{end + 1})", total_price if key in MONEY else total, bottom[key])
        else:
            ws.write_blank(end + 1, c, None, total)
    ws.autofilter(head, 0, end, len(columns) - 1)
    ws.freeze_panes(head + 1, 0)
    ws.set_landscape()
    ws.set_paper(9)
    ws.fit_to_pages(1, 0)
    ws.repeat_rows(head)
    book.close()
    return buf.getvalue()
