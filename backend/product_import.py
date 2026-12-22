"""Read a product list from an Excel (.xlsx) or CSV file.

Standard library only: an .xlsx file is a zip of XML documents, so no extra
runtime dependency is needed. Columns are recognized by their header text
(French or English, accents and case ignored).
"""
import csv
import io
import re
import unicodedata
import zipfile
import xml.etree.ElementTree as ET
from typing import Dict, List, Optional, Tuple

MAX_ROWS = 1000
_MAX_XML_BYTES = 40 * 1024 * 1024  # guard against zip bombs

_NS = {
    "m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "pr": "http://schemas.openxmlformats.org/package/2006/relationships",
}


def norm(s) -> str:
    """'Prix (TND)' -> 'prixtnd', 'Catégorie' -> 'categorie'."""
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", s.lower())


def parse_gender(s) -> str:
    """'Homme' / 'H' / 'men' -> 'homme', 'Femme' / 'F' -> 'femme', 'Enfant' / 'kids' -> 'enfant',
    'Unisexe' / 'mixte' / 'U' -> 'unisexe', else ''."""
    g = norm(s)
    if g == "u" or g.startswith(("unisex", "mixte")):
        return "unisexe"
    if g in ("h", "m") or g.startswith(("homme", "men", "masc")):
        return "homme"
    if g in ("f", "w") or g.startswith(("femme", "women", "fem", "dame")):
        return "femme"
    if g in ("e", "k") or g.startswith(("enfant", "kid", "junior", "bebe", "fille", "garcon")):
        return "enfant"
    return ""


# field -> accepted header names (normalized)
HEADERS: Dict[str, List[str]] = {
    "sku": ["reference", "ref", "refproduit", "referenceproduit", "sku", "codearticle", "codeproduit", "code"],
    "name": ["nom", "nomproduit", "nomduproduit", "produit", "designation", "libelle", "article", "name",
             "productname", "title", "titre", "modele"],
    "name_ar": ["nomarabe", "nomar", "namear", "arabicname", "designationarabe"],
    "brand": ["marque", "brand", "fabricant"],
    "category": ["categorie", "category", "cat", "rayon", "famille", "type"],
    "subcategory": ["souscategorie", "subcategory", "souscat", "sousfamille", "sousrayon"],
    "price": ["prix", "prixvente", "prixdevente", "prixttc", "prixtnd", "prixdt", "price", "pv", "tarif"],
    "old_price": ["ancienprix", "prixbarre", "prixavant", "prixinitial", "prixavantremise", "oldprice",
                  "compareatprice", "prixnormal"],
    "stock": ["stock", "quantite", "qte", "qty", "quantity", "qtestock", "enstock"],
    "low_stock_threshold": ["seuil", "seuilalerte", "seuildalerte", "alertestock", "stockmin", "stockminimum"],
    "description": ["description", "desc", "details", "descriptif"],
    "description_ar": ["descriptionarabe", "descriptionar", "descar", "arabicdescription"],
    "images": ["image", "images", "photo", "photos", "imageurl", "imageurls", "urlimage", "lienimage",
               "lienphoto", "img", "picture"],
    "options": ["options", "option", "taille", "tailles", "pointure", "pointures", "sizes", "size",
                "couleur", "couleurs", "variantes", "variants"],
    "featured": ["enavant", "miseenavant", "featured", "vedette", "top"],
    "condition": ["etat", "condition"],
    "gender": ["genre", "gender", "sexe", "pour", "public"],
}
_HEADER_LOOKUP = {alias: field for field, aliases in HEADERS.items() for alias in aliases}


# ---------- File reading ----------
def _col_index(ref: str) -> int:
    n = 0
    for ch in re.match(r"[A-Z]+", ref).group(0):
        n = n * 26 + ord(ch) - 64
    return n - 1


def _xml(z: zipfile.ZipFile, name: str):
    info = z.getinfo(name)
    if info.file_size > _MAX_XML_BYTES:
        raise ValueError("Fichier trop volumineux")
    return ET.fromstring(z.read(name))


def _text(el) -> str:
    return "".join(t.text or "" for t in el.iter(f"{{{_NS['m']}}}t"))


def read_xlsx(data: bytes) -> List[Tuple[str, List[List[str]]]]:
    """Returns [(sheet name, rows)] for every sheet, rows as lists of strings."""
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise ValueError("Fichier Excel illisible (format .xlsx attendu)")
    names = set(z.namelist())
    if "xl/workbook.xml" not in names:
        raise ValueError("Fichier Excel illisible (format .xlsx attendu)")

    shared: List[str] = []
    if "xl/sharedStrings.xml" in names:
        shared = [_text(si) for si in _xml(z, "xl/sharedStrings.xml").findall("m:si", _NS)]

    rels = {}
    if "xl/_rels/workbook.xml.rels" in names:
        for rel in _xml(z, "xl/_rels/workbook.xml.rels").findall("pr:Relationship", _NS):
            target = rel.get("Target", "").lstrip("/")
            rels[rel.get("Id")] = target if target.startswith("xl/") else f"xl/{target}"

    sheets = []
    for sh in _xml(z, "xl/workbook.xml").findall("m:sheets/m:sheet", _NS):
        path = rels.get(sh.get(f"{{{_NS['r']}}}id"))
        if not path or path not in names:
            continue
        rows: List[List[str]] = []
        for row in _xml(z, path).iter(f"{{{_NS['m']}}}row"):
            cells: Dict[int, str] = {}
            for i, c in enumerate(row.findall("m:c", _NS)):
                idx = _col_index(c.get("r")) if c.get("r") else i
                t, v = c.get("t"), c.find("m:v", _NS)
                if t == "s" and v is not None:
                    val = shared[int(v.text)] if v.text and int(v.text) < len(shared) else ""
                elif t == "inlineStr":
                    val = _text(c)
                elif t == "b" and v is not None:
                    val = "oui" if v.text == "1" else "non"
                else:
                    val = v.text if v is not None and v.text else ""
                cells[idx] = val.strip()
            if cells:
                line = [""] * (max(cells) + 1)
                for k, val in cells.items():
                    line[k] = val
                rows.append(line)
            else:
                rows.append([])
            if len(rows) > MAX_ROWS + 20:
                break
        sheets.append((sh.get("name") or f"Feuille {len(sheets) + 1}", rows))
    return sheets


def read_csv(data: bytes) -> List[Tuple[str, List[List[str]]]]:
    for enc in ("utf-8-sig", "cp1252"):
        try:
            text = data.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=";,\t")
    except csv.Error:
        dialect = csv.excel
    rows = [[c.strip() for c in r] for r in csv.reader(io.StringIO(text), dialect)]
    return [("CSV", rows[: MAX_ROWS + 20])]


def read_file(filename: str, data: bytes):
    if (filename or "").lower().endswith((".csv", ".txt")):
        return read_csv(data)
    if (filename or "").lower().endswith(".xls"):
        raise ValueError("Ancien format .xls non pris en charge : enregistre le fichier en .xlsx ou .csv")
    return read_xlsx(data)


# ---------- Mapping rows to products ----------
def find_header(rows: List[List[str]]) -> Tuple[int, Dict[int, str]]:
    """Index of the header row (one of the first 10) and {column index: field}."""
    best = (-1, {})
    for r, row in enumerate(rows[:10]):
        mapping: Dict[int, str] = {}
        for i, cell in enumerate(row):
            field = _HEADER_LOOKUP.get(norm(cell))
            if field and field not in mapping.values():
                mapping[i] = field
        if len(mapping) > len(best[1]):
            best = (r, mapping)
    return best


def parse_number(s: str) -> Optional[float]:
    s = re.sub(r"[^0-9,.\-]", "", str(s or ""))
    if not s or not re.search(r"\d", s):
        return None
    if "," in s and "." in s:  # the last separator is the decimal one
        s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".") if s.count(",") == 1 else s.replace(",", "")
    elif s.count(".") > 1:
        s = s.replace(".", "")
    try:
        return float(s)
    except ValueError:
        return None


def _drive_image(url: str) -> str:
    """Google Drive share links -> a direct image link (the file must be shared publicly)."""
    m = re.search(r"drive\.google\.com/(?:file/d/|open\?id=|uc\?(?:export=\w+&)?id=)([\w-]+)", url)
    return f"https://lh3.googleusercontent.com/d/{m.group(1)}" if m else url


def parse_images(s: str) -> List[str]:
    return [_drive_image(u) for u in re.findall(r"https?://[^\s,;|]+", s or "")]


def match_category(s: str, categories: List[dict]) -> Optional[str]:
    n = norm(s)
    if not n:
        return None
    for c in categories:
        if n in (norm(c["slug"]), norm(c["name"])) or (c.get("ar") and s.strip() == c["ar"]):
            return c["slug"]
    for c in categories:  # "Électronique & High-Tech" -> electronique, "Beauté" -> beaute
        if norm(c["slug"]) in n or n in norm(c["name"]):
            return c["slug"]
    return None


_TRUE = {"oui", "yes", "true", "1", "x", "vrai", "o", "y"}


def rows_to_products(rows: List[List[str]], categories: List[dict], default_category: Optional[str]):
    """Returns (columns found, [{line, product, errors, warnings}])."""
    h, mapping = find_header(rows)
    if "name" not in mapping.values() or "price" not in mapping.values():
        raise ValueError("Colonnes « Nom » et « Prix » introuvables dans la première ligne du fichier")
    out = []
    for r in range(h + 1, len(rows)):
        raw = {field: (rows[r][i] if i < len(rows[r]) else "") for i, field in mapping.items()}
        if not any(raw.values()):
            continue
        errors, warnings = [], []
        name = raw.get("name", "").strip()
        if not name:
            errors.append("Nom manquant")
        price = parse_number(raw.get("price", ""))
        if not price or price <= 0:
            errors.append("Prix invalide")
        old_price = parse_number(raw.get("old_price", ""))
        if old_price is not None and price and old_price <= price:
            old_price = None
        stock_n = parse_number(raw.get("stock", ""))
        stock = max(0, int(stock_n)) if stock_n is not None else 10
        seuil_n = parse_number(raw.get("low_stock_threshold", ""))
        cat_text = raw.get("category", "")
        category = match_category(cat_text, categories) or (default_category if not norm(cat_text) else None)
        if not category:
            if norm(cat_text) and default_category:
                warnings.append(f"Catégorie « {cat_text} » inconnue : remplacée par la catégorie par défaut")
                category = default_category
            else:
                errors.append(f"Catégorie inconnue « {cat_text} »" if cat_text else "Catégorie manquante")
        images = parse_images(raw.get("images", ""))
        if not images:
            warnings.append("Aucune image : à ajouter ensuite")
        cond = norm(raw.get("condition", ""))
        product = {
            "sku": raw.get("sku", "").strip()[:64],
            "name": name[:200],
            "name_ar": raw.get("name_ar", "").strip()[:200],
            "brand": raw.get("brand", "").strip()[:100],
            "category": category,
            "subcategory": raw.get("subcategory", "").strip()[:80],
            "price": round(price, 3) if price else None,
            "old_price": round(old_price, 3) if old_price else None,
            "stock": stock,
            "low_stock_threshold": max(0, int(seuil_n)) if seuil_n is not None else 3,
            "description": raw.get("description", "").strip(),
            "description_ar": raw.get("description_ar", "").strip(),
            "images": images,
            "options": [o.strip() for o in re.split(r"[,;/|]", raw.get("options", "")) if o.strip()],
            "featured": norm(raw.get("featured", "")) in _TRUE,
            "condition": "occasion" if cond.startswith("occasion") or cond == "used" else "neuf",
            "gender": parse_gender(raw.get("gender", "")) if category in ("chaussures", "mode") else "",
        }
        out.append({"line": r + 1, "product": product, "errors": errors, "warnings": warnings})
        if len(out) >= MAX_ROWS:
            break
    return sorted(set(mapping.values()), key=list(HEADERS).index), out
