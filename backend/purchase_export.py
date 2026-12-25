"""A supplier purchase order as a file to send to the supplier: PDF or Excel (.xlsx).

Only what a supplier may see: articles, quantities, purchase prices. Sales, clients, selling prices, profit,
the status and the internal note stay in the back-office.
"""
import io
import re
from pathlib import Path
from typing import List

FONTS = Path(__file__).parent / "fonts"
MEDIA_TYPES = {"pdf": "application/pdf",
               "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}
SHOP = "Kelibia · Tunisie  |  +216 26 500 936  |  wmarket.tn@gmail.com  |  wmarket.tn"
HEAD = ["N°", "Référence", "Désignation", "Qté", "Prix unitaire (DT)", "Total (DT)"]
YELLOW, BLACK, GREY = (255, 211, 0), (10, 10, 10), (110, 110, 110)


def one_line(text) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def amount(n) -> str:
    """1234.5 -> '1 234,500' (dinars have three decimals)."""
    return f"{n or 0:,.3f}".replace(",", "\u00a0").replace(".", ",")


def designation(p: dict) -> str:
    brand, name = one_line(p.get("brand")), one_line(p.get("name"))
    return name if not brand or brand.lower() in name.lower() else f"{brand} {name}"


def details(po: dict) -> List[tuple]:
    return [("Date", "/".join(reversed((po.get("date") or "")[:10].split("-")))),
            ("Fournisseur", one_line(po.get("supplier")) or "Non précisé"),
            ("Téléphone", one_line(po.get("supplier_phone")) or "—")]


def missing_price(po: dict) -> str:
    n = po["totals"]["missing_cost"]
    return f"{n} article(s) sans prix d'achat, non compté(s) dans le total." if n else ""


def to_pdf(po: dict) -> bytes:
    from fpdf import FPDF  # imported on use: keeps the API's cold start short
    from fpdf.fonts import FontFace

    class Doc(FPDF):
        def footer(self):
            self.set_y(-14)
            self.set_font("DejaVu", size=8)
            self.set_text_color(*GREY)
            self.cell(0, 6, f"{po['reference']} — page {self.page_no()} / {{nb}}", align="C")

    pdf = Doc(format="A4")
    pdf.set_title(f"Bon de commande {po['reference']}")
    pdf.set_author("WMARKET")
    pdf.set_margins(14, 14)
    pdf.set_auto_page_break(True, 20)
    pdf.add_font("DejaVu", "", FONTS / "DejaVuSans.ttf")
    pdf.add_font("DejaVu", "B", FONTS / "DejaVuSans-Bold.ttf")
    pdf.set_text_shaping(True)  # joins and orders the letters of Arabic names
    pdf.add_page()

    pdf.set_font("DejaVu", "B", 20)
    pdf.cell(0, 9, "WMARKET", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("DejaVu", size=8)
    pdf.set_text_color(*GREY)
    pdf.cell(0, 5, SHOP, new_x="LMARGIN", new_y="NEXT")
    pdf.set_fill_color(*YELLOW)
    pdf.rect(pdf.l_margin, pdf.get_y() + 2, pdf.epw, 1.2, style="F")
    pdf.ln(9)

    pdf.set_text_color(*BLACK)
    pdf.set_font("DejaVu", "B", 14)
    pdf.cell(0, 9, f"Bon de commande {po['reference']}", new_x="LMARGIN", new_y="NEXT")
    for label, value in details(po):
        pdf.set_font("DejaVu", "B", 9.5)
        pdf.cell(32, 6, label)
        pdf.set_font("DejaVu", size=9.5)
        pdf.multi_cell(0, 6, value, align="L", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(5)

    pdf.set_font("DejaVu", size=8.5)
    pdf.set_draw_color(205, 205, 205)
    pdf.set_fill_color(255, 255, 255)  # otherwise the rows keep the yellow of the line above
    with pdf.table(col_widths=(9, 31, 70, 14, 29, 29), text_align=("CENTER", "LEFT", "LEFT", "RIGHT", "RIGHT", "RIGHT"),
                   headings_style=FontFace(emphasis="BOLD", color=(255, 255, 255), fill_color=BLACK),
                   line_height=5, padding=1.2, borders_layout="HORIZONTAL_LINES") as table:
        table.row(HEAD)
        for i, p in enumerate(po["products"], 1):
            priced = p["purchase_price"] is not None
            table.row([str(i), one_line(p["sku"]), designation(p), str(p["purchase_qty"]),
                       amount(p["purchase_price"]) if priced else "—", amount(p["purchase_total"]) if priced else "—"])
        total = table.row(style=FontFace(emphasis="BOLD", fill_color=YELLOW))
        total.cell("Total", colspan=3, align="LEFT")
        total.cell(str(po["totals"]["units"]))
        total.cell("")
        total.cell(amount(po["totals"]["purchase_total"]))
    if missing_price(po):
        pdf.ln(3)
        pdf.set_text_color(*GREY)
        pdf.multi_cell(0, 5, missing_price(po), align="L")
    return bytes(pdf.output())


def to_xlsx(po: dict) -> bytes:
    import xlsxwriter

    buf = io.BytesIO()
    book = xlsxwriter.Workbook(buf, {"in_memory": True})
    book.set_properties({"title": f"Bon de commande {po['reference']}", "author": "WMARKET"})
    line = {"border": 1, "border_color": "#CDCDCD", "valign": "top"}
    money = {"num_format": "#,##0.000"}
    strong = {"bold": True, "bg_color": "#FFD300"}

    def fmt(*parts):
        return book.add_format({k: v for part in parts for k, v in part.items()})
    title, bold, grey, plain = fmt({"bold": True, "font_size": 16}), fmt({"bold": True}), fmt({"font_color": "#6E6E6E"}), fmt({"align": "left"})
    header = fmt(line, {"bold": True, "font_color": "#FFFFFF", "bg_color": "#0A0A0A"})
    text, number, price = fmt(line, {"text_wrap": True}), fmt(line), fmt(line, money)
    total, total_price = fmt(line, strong), fmt(line, strong, money)

    ws = book.add_worksheet("Bon de commande")
    for i, width in enumerate((6, 20, 46, 9, 19, 17)):
        ws.set_column(i, i, width)
    ws.write_string(0, 0, "WMARKET", title)
    ws.write_string(1, 0, SHOP, grey)
    ws.write_string(3, 0, f"Bon de commande {po['reference']}", title)
    row = 4
    for label, value in details(po):
        ws.write_string(row, 0, label, bold)
        ws.write_string(row, 2, value, plain)
        row += 1
    row += 1
    head = row
    for c, label in enumerate(HEAD):
        ws.write_string(row, c, label, header)
    # write_string: a name starting with « = » stays text. Formulas carry their result for viewers that do not compute.
    for i, p in enumerate(po["products"], 1):
        row += 1
        priced = p["purchase_price"] is not None
        ws.write_number(row, 0, i, number)
        ws.write_string(row, 1, one_line(p["sku"]), text)
        ws.write_string(row, 2, designation(p), text)
        ws.write_number(row, 3, p["purchase_qty"], number)
        if priced:
            ws.write_number(row, 4, p["purchase_price"], price)
        else:
            ws.write_blank(row, 4, None, price)
        ws.write_formula(row, 5, f'=IF(E{row + 1}="","",D{row + 1}*E{row + 1})', price, p["purchase_total"] if priced else "")
    first, last = head + 2, row + 1
    row += 1
    ws.write_string(row, 0, "Total", total)
    for c in (1, 2, 4):
        ws.write_blank(row, c, None, total)
    if po["products"]:
        ws.write_formula(row, 3, f"=SUM(D{first}:D{last})", total, po["totals"]["units"])
        ws.write_formula(row, 5, f"=SUM(F{first}:F{last})", total_price, po["totals"]["purchase_total"])
    else:
        ws.write_number(row, 3, 0, total)
        ws.write_number(row, 5, 0, total_price)
    if missing_price(po):
        ws.write_string(row + 2, 0, missing_price(po), grey)
    ws.set_paper(9)  # A4, one page wide, titles repeated
    ws.fit_to_pages(1, 0)
    ws.repeat_rows(head)
    ws.set_footer("&C&P / &N")
    book.close()
    return buf.getvalue()


def build(po: dict, kind: str) -> bytes:
    return to_pdf(po) if kind == "pdf" else to_xlsx(po)
