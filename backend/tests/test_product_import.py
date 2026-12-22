# Unit tests for the Excel/CSV product import parser (no server needed)
import io
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import product_import as pi  # noqa: E402

CATS = [
    {"slug": "chaussures", "name": "Chaussures", "ar": "أحذية"},
    {"slug": "electronique", "name": "Électronique", "ar": "إلكترونيك"},
    {"slug": "beaute", "name": "Beauté & Parfums", "ar": "جمال"},
]


def make_xlsx(rows, sheet_name="Produits"):
    strings, xml_rows = [], []
    for r, row in enumerate(rows, start=1):
        cells = []
        for c, val in enumerate(row):
            ref = f"{chr(65 + c)}{r}"
            if isinstance(val, (int, float)):
                cells.append(f'<c r="{ref}"><v>{val}</v></c>')
            elif val:
                strings.append(val)
                cells.append(f'<c r="{ref}" t="s"><v>{len(strings) - 1}</v></c>')
        xml_rows.append(f'<row r="{r}">{"".join(cells)}</row>')
    main = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("xl/workbook.xml", f'<workbook xmlns="{main}" xmlns:r="{rel}"><sheets>'
                                      f'<sheet name="{sheet_name}" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels",
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="x" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr("xl/sharedStrings.xml", f'<sst xmlns="{main}">' + "".join(f"<si><t>{s}</t></si>" for s in strings) + "</sst>")
        z.writestr("xl/worksheets/sheet1.xml", f'<worksheet xmlns="{main}"><sheetData>{"".join(xml_rows)}</sheetData></worksheet>')
    return buf.getvalue()


def test_xlsx_rows_are_mapped_to_products():
    data = make_xlsx([
        ["Désignation", "Marque", "Catégorie", "Prix (DT)", "Qté", "Photos", "Pointures"],
        ["Air Max", "Nike", "chaussures", 189.5, 3, "https://drive.google.com/file/d/AbC_1-x/view?usp=sharing", "40, 41;42"],
        ["Casque", "Sony", "Électronique", "1 299,000 DT", "", "", ""],
        ["", "", "", "", "", "", ""],
        ["Sans prix", "", "beaute", "", 1, "", ""],
    ])
    [(name, rows)] = pi.read_file("produits.xlsx", data)
    assert name == "Produits"
    cols, out = pi.rows_to_products(rows, CATS, None)
    assert {"name", "brand", "category", "price", "stock", "images", "options"} <= set(cols)
    assert len(out) == 3
    a, b, c = out
    assert a["product"]["price"] == 189.5 and a["product"]["stock"] == 3 and a["product"]["category"] == "chaussures"
    assert a["product"]["images"] == ["https://lh3.googleusercontent.com/d/AbC_1-x"]
    assert a["product"]["options"] == ["40", "41", "42"] and not a["errors"]
    assert b["product"]["price"] == 1299 and b["product"]["category"] == "electronique" and b["product"]["stock"] == 10
    assert b["warnings"] and not b["errors"]
    assert c["errors"] == ["Prix invalide"] and c["line"] == 5


def test_unknown_category_uses_default_or_fails():
    rows = [["Nom", "Prix", "Catégorie"], ["X", "10", "Bricolage"], ["Y", "5", ""]]
    _, out = pi.rows_to_products(rows, CATS, None)
    assert out[0]["errors"] and out[1]["errors"] == ["Catégorie manquante"]
    _, out = pi.rows_to_products(rows, CATS, "beaute")
    assert [r["product"]["category"] for r in out] == ["beaute", "beaute"] and not out[0]["errors"]


def test_csv_with_semicolons():
    data = "Nom;Prix;Categorie\nGel;12,500;Beauté\n".encode("utf-8-sig")
    [(_, rows)] = pi.read_file("p.csv", data)
    _, out = pi.rows_to_products(rows, CATS, None)
    assert out[0]["product"]["price"] == 12.5 and out[0]["product"]["category"] == "beaute"


def test_missing_required_columns():
    with pytest.raises(ValueError):
        pi.rows_to_products([["Marque", "Stock"], ["a", "1"]], CATS, None)


@pytest.mark.parametrize("s,expected", [("12", 12), ("12.5", 12.5), ("1.299,000", 1299), ("1,299.50", 1299.5),
                                        ("45 DT", 45), ("abc", None), ("", None)])
def test_parse_number(s, expected):
    assert pi.parse_number(s) == expected


def test_promo_status_and_loyalty_columns():
    rows = [["Nom", "Prix", "Catégorie", "Prix promo", "Début promo", "Fin promo", "Statut", "Fidélité"],
            ["A", "100", "beaute", "80", "01/02/2027", "46000", "inactif", "non"],
            ["B", "100", "beaute", "120", "", "", "", ""],
            ["C", "100", "beaute", "", "2027-01-01", "", "en ligne", "oui"],
            ["D", "100", "beaute", "90", "31/03/2027", "01/03/2027", "bof", ""],
            ["E", "100", "beaute", "90", "32/13/2027", "", "", ""]]
    _, out = pi.rows_to_products(rows, CATS, None)
    a, b, c, d, e = (r["product"] for r in out)
    assert (a["promo_price"], a["promo_start"], a["promo_end"]) == (80, "2027-02-01", "2025-12-09")
    assert a["status"] == "inactive" and a["loyalty_eligible"] is False and a["old_price"] is None
    assert out[0]["errors"] == ["La fin de la promo est avant son début"]  # 46000 = 2025-12-09
    assert out[1]["errors"] == ["Le prix promo doit être inférieur au prix"] and b["loyalty_eligible"] is True
    assert not out[2]["errors"] and c["promo_start"] is None and c["status"] == "active"
    assert "Dates de promo ignorées : pas de prix promo" in out[2]["warnings"]
    assert "La fin de la promo est avant son début" in out[3]["errors"] and any("Statut inconnu" in x for x in out[3]["errors"])
    assert any("Début promo : date invalide" in x for x in out[4]["errors"])


def test_legacy_old_price_column_still_works():
    _, out = pi.rows_to_products([["Nom", "Prix", "Catégorie", "Ancien prix"], ["A", "80", "beaute", "100"]], CATS, None)
    p = out[0]["product"]
    assert p["old_price"] == 100 and p["promo_price"] is None and p["status"] == "active"


@pytest.mark.parametrize("s,expected", [("2027-01-31", "2027-01-31"), ("31/01/2027", "2027-01-31"), ("31.01.27", "2027-01-31"),
                                        ("45658", "2025-01-01"), ("", None)])
def test_parse_date(s, expected):
    assert pi.parse_date(s) == expected


def test_template_matches_the_import():
    import make_import_template as t
    from server import CATEGORIES
    [(_, rows), (help_name, _help)] = pi.read_file("modele.xlsx", t.build())
    cols, out = pi.rows_to_products(rows, CATEGORIES, None)
    assert set(cols) == {f for _t, f, *_ in t.COLUMNS} and help_name == "Aide"
    assert out and all(not r["errors"] for r in out)
    assert (Path(t.OUT).read_bytes() == t.build()), "modele-import-produits.xlsx is stale: run make_import_template.py"
