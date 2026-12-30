"""Product import, on top of product_import.py (which reads the file): saved column mappings, duplicates and reports.

- A mapping says which WMARKET field each column of a supplier's file feeds. It is saved by column title, so it fits the
  supplier's next file even if the columns moved.
- A duplicate is a row whose reference is already in the catalogue: skipped, or it updates the product (filled cells only,
  never the stock), or it adds its quantity to the stock (a reception, at the purchase price of the file).
- Every import leaves a report (collection import_reports): what happened to each line, and why.
"""
import json
import uuid
from typing import Dict, List, Optional

from pymongo import ReturnDocument

try:
    from backend import product_import, stock
    from backend.settlements import now_iso
except ModuleNotFoundError:
    import product_import
    import stock
    from settlements import now_iso

DUPLICATES = ("skip", "update", "stock")
MAX_REPORTS = 100
UPDATABLE = ("name", "name_ar", "brand", "category", "subcategory", "price", "promo_price", "promo_start", "promo_end", "purchase_price",
             "low_stock_threshold", "description", "description_ar", "images", "options", "featured", "condition", "gender", "status",
             "loyalty_eligible")


# ---------- Mappings ----------
def parse_mapping(text: str) -> Optional[Dict[int, str]]:
    """'{"0": "name", "3": ""}' -> {0: "name"}; '' -> None (columns recognized by their title)."""
    if not text:
        return None
    try:
        pairs = [(int(i), f) for i, f in json.loads(text).items() if f]
    except (ValueError, AttributeError, TypeError):
        raise ValueError("Correspondance des colonnes illisible")
    fields = [f for _i, f in pairs]
    if any(not isinstance(f, str) or f not in product_import.HEADERS for f in fields):
        raise ValueError("Champ inconnu dans la correspondance des colonnes")
    if len(set(fields)) < len(fields):
        raise ValueError("Un même champ est affecté à deux colonnes")
    return dict(pairs)


async def mappings(db) -> List[dict]:
    return await db.import_mappings.find({}, {"_id": 0}).sort("name", 1).to_list(200)


async def save_mapping(db, name: str, columns: List[dict], by: str) -> dict:
    """Saving under a name already used replaces that mapping."""
    return await db.import_mappings.find_one_and_update(
        {"name": name}, {"$set": {"columns": columns, "by": by, "at": now_iso()}, "$setOnInsert": {"id": str(uuid.uuid4())}},
        upsert=True, projection={"_id": 0}, return_document=ReturnDocument.AFTER)


# ---------- Duplicates ----------
async def classify(db, rows: List[dict], duplicates: str) -> None:
    """Sets `action` on each row (create, update, stock, skip or error) and `product_id` on the duplicates."""
    by_sku, by_name = {}, {}
    async for p in db.products.find({}, {"_id": 0, "id": 1, "sku": 1, "name": 1, "status": 1, "is_deleted": 1}):
        if p.get("sku"):
            by_sku[p["sku"].strip().lower()] = p
        by_name.setdefault((p.get("name") or "").strip().lower(), p)
    seen: Dict[str, int] = {}
    for r in rows:
        sku, name = (r["product"].get("sku") or "").strip(), (r["product"].get("name") or "").strip()
        found = by_sku.get(sku.lower()) if sku else None
        r["action"] = "create"
        if sku and sku.lower() in seen:
            r["errors"].append(f"Référence « {sku} » en double (ligne {seen[sku.lower()]})")
        elif found:
            r["product_id"], archived = found["id"], found.get("is_deleted") or found.get("status") == "archived"
            if duplicates == "skip":
                r["action"] = "skip"
                r["errors"].append(f"Référence « {sku} » déjà utilisée")
            elif archived:
                r["errors"].append(f"Référence « {sku} » : produit archivé, restaure-le d'abord")
            else:
                r["action"] = duplicates
                # An empty cell is no mistake here: it leaves the product as it is
                r["errors"] = [e for e in r["errors"] if e not in r["blank"]]
                r["warnings"] = [w for w in r["warnings"] if w != product_import.NO_IMAGE]
                if duplicates == "stock":
                    r["errors"] = [] if "purchase_price" not in r["filled"] or r["product"]["purchase_price"] is not None else r["errors"]
                    if "stock" not in r["filled"] or r["product"]["stock"] <= 0:
                        r["errors"].append("Quantité (stock) manquante ou nulle")
                elif "stock" in r["filled"]:
                    r["warnings"].append("Stock du fichier ignoré : la mise à jour ne change pas le stock")
                if "purchase_sold" in r["filled"] and r["product"]["purchase_sold"]:
                    r["warnings"].append("Colonne Vendu ignorée : elle ne sert qu'à créer un produit")
        elif not sku and name and name.lower() in by_name:
            r["warnings"].append("Un produit du même nom existe déjà au catalogue")
        if sku:
            seen.setdefault(sku.lower(), r["line"])
        if r["errors"] and r["action"] != "skip":
            r["action"] = "error"


def changes(row: dict) -> dict:
    """The fields of an existing product that this row changes."""
    # A cell that gave nothing usable (no link in « Images », a gender on a category without one) erases nothing
    out = {k: row["product"][k] for k in UPDATABLE if k in row["filled"] and row["product"][k] not in ("", None, [])}
    if "old_price" in row["filled"] and row["product"]["old_price"]:
        out["old_price"] = row["product"]["old_price"]
    return out


async def add_stock(db, row: dict, by: str, filename: str) -> Optional[dict]:
    return await stock.receive(db, row["product_id"], row["product"]["stock"], row["product"]["purchase_price"], by, f"Import {filename}"[:200])


# ---------- Reports ----------
RESULTS = {"create": "created", "update": "updated", "stock": "restocked", "skip": "skipped", "error": "failed"}


def counts(rows: List[dict]) -> dict:
    return {label: sum(1 for r in rows if r["action"] == action) for action, label in RESULTS.items()}


async def save_report(db, rows: List[dict], filename: str, sheet: str, duplicates: str, by: str, po: Optional[dict]) -> dict:
    doc = {"id": str(uuid.uuid4()), "at": now_iso(), "by": by, "filename": filename, "sheet": sheet, "duplicates": duplicates,
           "purchase_order": po and {"id": po["id"], "reference": po["reference"]}, "counts": counts(rows),
           "rows": [{"line": r["line"], "sku": r["product"].get("sku") or "", "name": r["product"].get("name") or "", "result": r["action"],
                     "product_id": r["doc"]["id"] if r["action"] == "create" else r.get("product_id") if r["action"] != "error" else None,
                     "messages": r["errors"] + r["warnings"]} for r in rows]}
    await db.import_reports.insert_one(dict(doc))
    old = await db.import_reports.find({}, {"_id": 1}).sort("at", -1).skip(MAX_REPORTS).to_list(None)
    if old:
        await db.import_reports.delete_many({"_id": {"$in": [x["_id"] for x in old]}})
    return doc


async def reports(db) -> List[dict]:
    return await db.import_reports.find({}, {"_id": 0, "rows": 0}).sort("at", -1).to_list(MAX_REPORTS)
