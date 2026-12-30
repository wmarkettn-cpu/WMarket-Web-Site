"""Builds frontend/public/modele-import-produits.xlsx, the Excel template of Admin > Produits > Importer.

Run from backend/:  .venv/Scripts/python.exe make_import_template.py
Standard library only. Each title of COLUMNS must stay one of the headers product_import.HEADERS recognizes
(checked below), so the template always matches the import.
"""
import io
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

import product_import
from server import CATEGORIES

OUT = Path(__file__).resolve().parents[1] / "frontend" / "public" / "modele-import-produits.xlsx"
CATEGORY_NAMES = [c["name"] for c in CATEGORIES]

# (title, field, width, required, help, drop-down choices)
COLUMNS = [
    ("Référence", "sku", 14, "non", "Code unique du produit (ex. NK-AM90-42). Vide = créée automatiquement (P-XXXXXXXX).", None),
    ("Nom", "name", 32, "OUI", "Nom du produit.", None),
    ("Nom (arabe)", "name_ar", 24, "non", "Nom affiché en arabe.", None),
    ("Marque", "brand", 14, "non", "Marque du produit.", None),
    ("Catégorie", "category", 20, "oui*", "Une de : " + ", ".join(CATEGORY_NAMES)
     + ". *Sinon choisir une catégorie par défaut au moment de l'import.", CATEGORY_NAMES),
    ("Sous-catégorie", "subcategory", 16, "non", "Texte libre (ex. Baskets, Casques, Parfums).", None),
    ("Genre", "gender", 11, "non", "homme, femme, enfant ou unisexe — chaussures et mode seulement (vide = non précisé). H / F / Kids acceptés.",
     ["homme", "femme", "enfant", "unisexe"]),
    ("Prix", "price", 10, "OUI", "Prix normal de vente en DT (ex. 189 ou 149,500).", None),
    ("Prix d'achat", "purchase_price", 12, "non", "Prix payé au fournisseur pour une pièce, en DT. Jamais affiché aux clients ; sert au total "
     "du bon de commande et au bénéfice.", None),
    ("Prix promo", "promo_price", 11, "non", "Prix réduit en DT, inférieur au Prix. Vide = pas de promotion.", None),
    ("Début promo", "promo_start", 12, "non", "Premier jour de la promo (JJ/MM/AAAA). Vide = dès l'import.", None),
    ("Fin promo", "promo_end", 12, "non", "Dernier jour de la promo (JJ/MM/AAAA). Vide = sans fin.", None),
    ("Stock", "stock", 8, "non", "Quantité disponible (10 si vide).", None),
    ("Vendu", "purchase_sold", 8, "non", "Quantité déjà vendue hors du site (0 si vide). Elle s'ajoute au Stock pour donner la quantité achetée.", None),
    ("Prix vendu", "purchase_sold_price", 11, "non", "Prix réellement encaissé pour une pièce vendue hors du site, en DT. Vide = inconnu : la vente n'entre "
     "pas dans le bénéfice. Jamais affiché aux clients.", None),
    ("Seuil d'alerte", "low_stock_threshold", 13, "non", "Stock à partir duquel le produit est signalé « stock faible » (3 si vide).", None),
    ("Options", "options", 18, "non", "Tailles, pointures ou couleurs séparées par des virgules (ex. 40, 41, 42).", None),
    ("Description", "description", 40, "non", "Texte libre.", None),
    ("Description (arabe)", "description_ar", 30, "non", "Texte libre en arabe.", None),
    ("Images", "images", 40, "non", "Liens web des photos séparés par des virgules ; la première est la photo principale. "
     "Liens Google Drive acceptés si la photo est partagée « Tous les utilisateurs disposant du lien ». "
     "Les images collées dans les cellules ne sont PAS importées.", None),
    ("État", "condition", 10, "non", "neuf ou occasion (neuf si vide).", ["neuf", "occasion"]),
    ("Statut", "status", 10, "non", "actif = visible en boutique, inactif = masqué (actif si vide).", ["actif", "inactif"]),
    ("En avant", "featured", 10, "non", "oui pour mettre le produit en avant sur l'accueil (non si vide).", ["oui", "non"]),
    ("Fidélité", "loyalty_eligible", 10, "non", "non si le produit ne rapporte pas de points fidélité (oui si vide).", ["oui", "non"]),
]

EXAMPLES = [
    {"sku": "NK-AM90", "name": "Air Max 90", "brand": "Nike", "category": "Chaussures", "subcategory": "Baskets",
     "gender": "homme", "price": 239, "purchase_price": 120, "promo_price": 189, "promo_start": "01/01/2027", "promo_end": "31/01/2027",
     "stock": 3, "low_stock_threshold": 1, "options": "40, 41, 42, 43",
     "description": "Baskets Nike Air Max 90, très bon confort.", "condition": "neuf", "status": "actif",
     "featured": "oui", "loyalty_eligible": "oui"},
    {"name": "Casque Bluetooth WH-CH520", "name_ar": "سماعة بلوتوث", "brand": "Sony", "category": "Électronique",
     "subcategory": "Casques", "price": "149,500", "purchase_price": "95,000", "stock": 10, "options": "Noir, Blanc",
     "description": "Casque sans fil, autonomie 50 h.", "condition": "neuf", "status": "actif", "featured": "non"},
    {"name": "Parfum Sauvage 100 ml", "brand": "Dior", "category": "Beauté & Parfums", "subcategory": "Parfums",
     "price": 465, "purchase_price": 310, "promo_price": 420, "stock": 2, "condition": "neuf", "status": "inactif", "featured": "non",
     "loyalty_eligible": "non"},
]

NOTES = [
    "Supprimer les lignes d'exemple de la feuille Produits avant l'import.",
    "Garder la ligne des titres en ligne 1. L'ordre des colonnes est libre, les colonnes facultatives peuvent être supprimées.",
    "Chaque import crée automatiquement un bon de commande (référence unique BC-date-numéro) ; le Stock (plus les pièces vendues) y devient la quantité achetée.",
    "Maximum 1000 produits par fichier. Une ligne en erreur est ignorée, les autres sont importées.",
    "Ancien fichier : la colonne « Ancien prix » (prix barré, plus élevé que le Prix) est toujours acceptée.",
    "Depuis Google Sheets : Fichier → Télécharger → Microsoft Excel (.xlsx).",
]

MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def col(i: int) -> str:
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def cell(ref: str, value, style: int = 0) -> str:
    st = f' s="{style}"' if style else ""
    if isinstance(value, (int, float)):
        return f'<c r="{ref}"{st}><v>{value}</v></c>'
    return f'<c r="{ref}" t="inlineStr"{st}><is><t xml:space="preserve">{escape(str(value))}</t></is></c>'


def sheet(rows, widths, freeze=True, validations=()) -> str:
    cols = "".join(f'<col min="{i + 1}" max="{i + 1}" width="{w}" customWidth="1"/>' for i, w in enumerate(widths))
    data = "".join(
        f'<row r="{r + 1}">' + "".join(cell(f"{col(c)}{r + 1}", v, s) for c, (v, s) in enumerate(row) if v != "") + "</row>"
        for r, row in enumerate(rows))
    pane = ('<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
            '</sheetView></sheetViews>') if freeze else ""
    dv = ""
    if validations:
        dv = f'<dataValidations count="{len(validations)}">' + "".join(
            f'<dataValidation type="list" allowBlank="1" showErrorMessage="1" errorStyle="warning" sqref="{rng}">'
            f'<formula1>"{escape(",".join(choices))}"</formula1></dataValidation>' for rng, choices in validations) + "</dataValidations>"
    return (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet xmlns="{MAIN}" xmlns:r="{REL}">'
            f'{pane}<cols>{cols}</cols><sheetData>{data}</sheetData>{dv}</worksheet>')


# styles: 0 normal, 1 header (bold, yellow), 2 required header (bold, dark), 3 wrapped text, 4 bold
STYLES = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?><styleSheet xmlns="{MAIN}">
<fonts count="3"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font>
<font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font></fonts>
<fills count="4"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FFFFE14D"/></patternFill></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FF111111"/></patternFill></fill></fills>
<borders count="1"><border/></borders><cellStyleXfs count="1"><xf/></cellStyleXfs>
<cellXfs count="5"><xf/><xf fontId="1" fillId="2" applyFont="1" applyFill="1"/><xf fontId="2" fillId="3" applyFont="1" applyFill="1"/>
<xf applyAlignment="1"><alignment wrapText="1" vertical="top"/></xf><xf fontId="1" applyFont="1"/></cellXfs></styleSheet>'''


def build() -> bytes:
    lookup = {alias: f for f, aliases in product_import.HEADERS.items() for alias in aliases}
    for title, field, *_ in COLUMNS:
        assert lookup.get(product_import.norm(title)) == field, f"« {title} » is not recognized as {field} by the import"

    head = [(t, 2 if req == "OUI" else 1) for t, _f, _w, req, *_ in COLUMNS]
    rows = [head] + [[(ex.get(f, ""), 0) for _t, f, *_ in COLUMNS] for ex in EXAMPLES]
    validations = [(f"{col(i)}2:{col(i)}1001", ch) for i, (*_, ch) in enumerate(COLUMNS) if ch]
    products = sheet(rows, [w for _t, _f, w, *_ in COLUMNS], validations=validations)

    help_rows = [[("Colonne", 4), ("Obligatoire", 4), ("Ce qu'il faut mettre", 4)]]
    help_rows += [[(t, 0), (req, 0), (h, 3)] for t, _f, _w, req, h, _c in COLUMNS]
    help_rows += [[]] + [[("Remarques" if i == 0 else "", 4), ("", 0), (n, 3)] for i, n in enumerate(NOTES)]
    aide = sheet(help_rows, [20, 12, 90], freeze=False)

    files = {
        "[Content_Types].xml": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        '<Override PartName="/xl/worksheets/sheet2.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/></Types>',
        "_rels/.rels": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f'<Relationship Id="rId1" Type="{REL}/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        "xl/workbook.xml": f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="{MAIN}" xmlns:r="{REL}"><sheets>'
        '<sheet name="Produits" sheetId="1" r:id="rId1"/><sheet name="Aide" sheetId="2" r:id="rId2"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f'<Relationship Id="rId1" Type="{REL}/worksheet" Target="worksheets/sheet1.xml"/>'
        f'<Relationship Id="rId2" Type="{REL}/worksheet" Target="worksheets/sheet2.xml"/>'
        f'<Relationship Id="rId3" Type="{REL}/styles" Target="styles.xml"/></Relationships>',
        "xl/styles.xml": STYLES,
        "xl/worksheets/sheet1.xml": products,
        "xl/worksheets/sheet2.xml": aide,
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in files.items():
            z.writestr(zipfile.ZipInfo(name, (2026, 12, 22, 0, 0, 0)), text, zipfile.ZIP_DEFLATED)  # fixed date: same file each run
    return buf.getvalue()


if __name__ == "__main__":
    OUT.write_bytes(build())
    print(f"Written {OUT}")
