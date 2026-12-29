"""Client credits as files: agreement with its instalments, payment receipt, client statement (PDF), list (Excel).

These are follow-up documents, not tax invoices: an invoice is added to the credit as a file.
"""
import io
from typing import List

try:
    from backend.credits import METHODS, STATUSES, fr, subject
    from backend.purchase_export import BLACK, FONTS, GREY, SHOP, YELLOW, amount, one_line
except ModuleNotFoundError:
    from credits import METHODS, STATUSES, fr, subject
    from purchase_export import BLACK, FONTS, GREY, SHOP, YELLOW, amount, one_line

ROW_STATUS = {"payee": "Payée", "partielle": "Payée en partie", "retard": "En retard", "a_venir": "À venir"}


def dt(n) -> str:
    return f"{amount(n)} DT"


def new_pdf(title: str):
    from fpdf import FPDF  # imported on use: keeps the API's cold start short

    class Doc(FPDF):
        def footer(self):
            self.set_y(-14)
            self.set_font("DejaVu", size=8)
            self.set_text_color(*GREY)
            self.cell(0, 6, f"{title} — page {self.page_no()} / {{nb}}", align="C")

    pdf = Doc(format="A4")
    pdf.set_title(title)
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
    heading(pdf, title, 14)
    return pdf


def heading(pdf, text: str, size: float = 11) -> None:
    pdf.set_font("DejaVu", "B", size)
    pdf.cell(0, 9, text, new_x="LMARGIN", new_y="NEXT")


def facts(pdf, *pairs) -> None:
    for label, value in pairs:
        pdf.set_font("DejaVu", "B", 9.5)
        pdf.cell(48, 6, label)
        pdf.set_font("DejaVu", size=9.5)
        pdf.multi_cell(0, 6, one_line(value) or "—", align="L", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)


def table(pdf, head: List[str], widths: tuple, rows: List[list], right: tuple = ()) -> None:
    from fpdf.fonts import FontFace

    pdf.set_font("DejaVu", size=8.5)
    pdf.set_draw_color(205, 205, 205)
    pdf.set_fill_color(255, 255, 255)  # otherwise the rows keep the yellow of the line above
    with pdf.table(col_widths=widths, text_align=tuple("RIGHT" if i in right else "LEFT" for i in range(len(head))),
                   headings_style=FontFace(emphasis="BOLD", color=(255, 255, 255), fill_color=BLACK),
                   line_height=5, padding=1.2, borders_layout="HORIZONTAL_LINES") as t:
        t.row(head)
        for r in rows:
            t.row([one_line(x) for x in r])
    pdf.ln(5)


def sold(c: dict) -> tuple:
    return ("Commande" if c["order_number"] else "Article", subject(c))


def payments_of(c: dict) -> List[dict]:
    return sorted((p for p in c["payments"] if not p.get("cancelled")), key=lambda p: (p["date"], p["at"]))


def agreement(d: dict) -> bytes:
    """What the client owes and when, to print and sign. `d`: credits.detail."""
    pdf, who = new_pdf(f"Crédit client {d['number']}"), d["client"]
    facts(pdf, ("Client", who["name"]), ("Téléphone", who["phone"]), ("Adresse", who["address"]), sold(d),
          ("Total de la commande" if d["order_number"] else "Prix", dt(d["order_total"])), ("Accordé le", fr(d["accepted_at"])), ("Montant du crédit", dt(d["amount"])),
          *([("Remises", dt(d["waived"]))] if d["waived"] else []), ("Déjà payé", dt(d["paid"])), ("Reste à payer", dt(d["balance"])))
    if d["order"]:
        heading(pdf, "Articles")
        table(pdf, ["Article", "Qté", "Total (DT)"], (120, 20, 42),
              [[f"{i['name']}{' · ' + i['option'] if i.get('option') else ''}", i["qty"], amount(i["price"] * i["qty"])] for i in d["order"]["items"]], (1, 2))
    if d["rows"]:
        heading(pdf, "Échéances")
        table(pdf, ["Date", "Montant (DT)", "Payé (DT)", "Reste (DT)", "État"], (32, 36, 36, 36, 42),
              [[fr(r["due"]), amount(r["amount"]), amount(r["paid"]), amount(r["rest"]), ROW_STATUS[r["status"]]] for r in d["rows"]], (1, 2, 3))
    else:
        facts(pdf, ("Paiement", f"Libre, au plus tard le {fr(d['due_date'])}" if d["due_date"] else "Libre, sans date limite"))
    if payments_of(d):
        heading(pdf, "Paiements reçus")
        payment_rows(pdf, d)
    pdf.ln(4)
    pdf.set_font("DejaVu", size=9.5)
    pdf.cell(pdf.epw / 2, 6, "Signature du client")
    pdf.cell(0, 6, "WMARKET")
    return bytes(pdf.output())


def payment_rows(pdf, c: dict) -> None:
    table(pdf, ["Date", "Montant (DT)", "Moyen", "Référence"], (32, 36, 44, 70),
          [[fr(p["date"]), amount(p["amount"]), METHODS[p["method"]], p["reference"]] for p in payments_of(c)], (1,))


def receipt(c: dict, p: dict) -> bytes:
    pdf = new_pdf(f"Reçu de paiement — {c['number']}")
    facts(pdf, ("Client", c["client_name"]), sold(c), ("Date du paiement", fr(p["date"])), ("Montant reçu", dt(p["amount"])),
          ("Moyen de paiement", METHODS[p["method"]]), *([("Référence", p["reference"])] if p["reference"] else []),
          ("Montant du crédit", dt(c["amount"])), ("Reste après ce paiement", dt(p["balance_after"])), ("N° du reçu", p["id"][:8].upper()))
    return bytes(pdf.output())


def statement(client: dict, rows: List[dict], today: str) -> bytes:
    """Every credit granted to a client. `rows`: credits.view, oldest first."""
    pdf = new_pdf("Relevé de compte client")
    facts(pdf, ("Client", client["name"]), ("Téléphone", client["phone"]), ("Au", fr(today)), ("Total des crédits", dt(sum(c["amount"] for c in rows))),
          ("Total payé", dt(sum(c["paid"] for c in rows))), ("Reste à payer", dt(sum(c["balance"] for c in rows))), ("Dont en retard", dt(sum(c["late_amount"] for c in rows))))
    for c in rows:
        heading(pdf, one_line(f"{c['number']} · {'commande ' if c['order_number'] else ''}{subject(c)} · {STATUSES[c['status']]}"))
        facts(pdf, ("Accordé le", fr(c["accepted_at"])), ("Montant", dt(c["amount"])), *([("Remises", dt(c["waived"]))] if c["waived"] else []),
              ("Payé", dt(c["paid"])), ("Reste", dt(c["balance"])))
        if payments_of(c):
            payment_rows(pdf, c)
    return bytes(pdf.output())


def to_xlsx(rows: List[dict]) -> bytes:
    import xlsxwriter

    buf = io.BytesIO()
    book = xlsxwriter.Workbook(buf, {"in_memory": True})
    line = {"border": 1, "border_color": "#CDCDCD", "valign": "top"}
    head = book.add_format({**line, "bold": True, "font_color": "#FFFFFF", "bg_color": "#0A0A0A"})
    text, number = book.add_format({**line, "text_wrap": True}), book.add_format({**line, "num_format": "#,##0.000"})

    def sheet(name: str, columns: tuple, lines: List[list]) -> None:
        ws = book.add_worksheet(name)
        for c, (label, width) in enumerate(columns):
            ws.set_column(c, c, width)
            ws.write_string(0, c, label, head)
        for r, values in enumerate(lines, 1):
            for c, v in enumerate(values):
                if isinstance(v, (int, float)):
                    ws.write_number(r, c, v, number)
                else:
                    ws.write_string(r, c, str(v or ""), text)  # a name starting with « = » stays text
        if lines:
            ws.autofilter(0, 0, len(lines), len(columns) - 1)
        ws.freeze_panes(1, 0)
        ws.set_landscape()
        ws.fit_to_pages(1, 0)
    sheet("Crédits", (("Numéro", 12), ("Client", 26), ("Téléphone", 16), ("Commande ou article", 30), ("État", 12), ("Créé le", 12), ("Montant (DT)", 14), ("Remises (DT)", 14),
                      ("Payé (DT)", 14), ("Reste (DT)", 14), ("En retard (DT)", 14), ("Retard depuis", 14), ("Prochaine échéance", 18)),
          [[c["number"], c["client_name"], c["client_phone"], subject(c), STATUSES[c["status"]], fr(c["created_at"]), c["amount"], c["waived"], c["paid"],
            c["balance"], c["late_amount"], fr(c["late_since"]), fr((c["next_due"] or {}).get("due"))] for c in rows])
    sheet("Paiements", (("Date", 12), ("Crédit", 12), ("Client", 26), ("Montant (DT)", 14), ("Moyen", 18), ("Référence", 24), ("Saisi par", 28), ("Annulé", 30)),
          [[fr(p["date"]), c["number"], c["client_name"], p["amount"], METHODS[p["method"]], p["reference"], p["by"], (p.get("cancelled") or {}).get("reason", "")]
           for c in rows for p in c["payments"]])
    book.close()
    return buf.getvalue()
