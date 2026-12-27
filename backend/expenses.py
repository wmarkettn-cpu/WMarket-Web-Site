"""Expenses of the shop (collection expenses): who spent what, receipts, history of changes, optional approval.

- `created_by` is who recorded the expense; `history` keeps every change with the old and the new value.
- Approval is off by default. Once on (settings, super admin), an expense above the limit recorded or changed by someone
  who may not approve waits (« en_attente »). Only a « validee » expense counts in the profit (finance.py).
- Receipts live in their own GridFS bucket and are only served by the finance routes: never by the public /api/files.
"""
import io
import re
import uuid
from datetime import date
from typing import Dict, List, Optional

import gridfs
from motor.motor_asyncio import AsyncIOMotorGridFSBucket
from pymongo import ReturnDocument

try:
    from backend.settlements import money, now_iso
except ModuleNotFoundError:
    from settlements import money, now_iso

CATEGORIES = {"publicite": "Publicité", "emballage": "Emballage", "loyer": "Loyer", "salaires": "Salaires", "transport": "Transport",
              "autre": "Autre"}
PAYMENTS = {"especes": "Espèces", "carte": "Carte bancaire", "virement": "Virement", "cheque": "Chèque", "mobile": "Paiement mobile",
            "autre": "Autre"}
STATUSES = {"validee": "Validée", "en_attente": "En attente", "refusee": "Refusée"}
FIELDS = ("date", "category", "amount", "payment_method", "payee", "note")
COUNTED = {"status": {"$nin": ["en_attente", "refusee"]}}  # expenses older than the approval have no status: they count
MAX_FILES, MAX_FILE_BYTES = 10, 4 * 1024 * 1024  # Vercel refuses request bodies over 4.5 MB
SETTINGS_ID, DEFAULTS = "expenses", {"approval": False, "approval_from": 0}
LIST_MAX = 500


async def load_settings(db) -> dict:
    s = await db.settings.find_one({"_id": SETTINGS_ID}) or {}
    return {k: s.get(k, v) for k, v in DEFAULTS.items()}


async def save_settings(db, values: dict) -> dict:
    await db.settings.update_one({"_id": SETTINGS_ID}, {"$set": {k: values[k] for k in DEFAULTS}}, upsert=True)
    return await load_settings(db)


def view(e: dict) -> dict:
    """Every field present, also on the expenses recorded before they existed."""
    return {"payment_method": "", "payee": "", "note": "", "status": "validee", "attachments": [], "history": [], "created_by": "",
            **{k: v for k, v in e.items() if k != "_id"}}


def first_status(cfg: dict, amount: float, approver: bool) -> str:
    return "en_attente" if cfg["approval"] and not approver and amount >= cfg["approval_from"] else "validee"


def event(by: str, action: str, **extra) -> dict:
    return {"at": now_iso(), "by": by, "action": action, **extra}


async def get(db, expense_id: str) -> Optional[dict]:
    e = await db.expenses.find_one({"id": expense_id}, {"_id": 0})
    return view(e) if e else None


async def add(db, fields: dict, by: str, approver: bool) -> dict:
    fields = {**fields, "amount": money(fields["amount"])}
    doc = {"id": str(uuid.uuid4()), **fields, "status": first_status(await load_settings(db), fields["amount"], approver),
           "attachments": [], "created_by": by, "created_at": now_iso(), "history": [event(by, "creation")]}
    await db.expenses.insert_one(dict(doc))
    return doc


async def update(db, before: dict, fields: dict, by: str, approver: bool) -> Optional[dict]:
    """None when somebody else changed the expense since `before` was read."""
    fields = {**fields, "amount": money(fields["amount"])}
    changes = [{"field": k, "from": before.get(k), "to": fields[k]} for k in FIELDS if before.get(k) != fields[k]]
    if not changes:
        return before
    # A refused expense, or a figure somebody approved, goes through the approval again; a comment does not matter
    status = before["status"]
    if status == "refusee" or any(c["field"] != "note" for c in changes):
        status = first_status(await load_settings(db), fields["amount"], approver)
    e = await db.expenses.find_one_and_update(
        {"id": before["id"], "updated_at": before.get("updated_at")},
        {"$set": {**fields, "status": status, "updated_at": now_iso()}, "$push": {"history": event(by, "modification", changes=changes, status=status)}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    return view(e) if e else None


async def decide(db, before: dict, status: str, by: str, note: str) -> Optional[dict]:
    """Approves or refuses what was read in `before`: not figures changed since."""
    e = await db.expenses.find_one_and_update(
        {"id": before["id"], "updated_at": before.get("updated_at")},
        {"$set": {"status": status, "updated_at": now_iso()}, "$push": {"history": event(by, status, note=note)}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    return view(e) if e else None


async def delete(db, expense_id: str) -> Optional[dict]:
    e = await db.expenses.find_one_and_delete({"id": expense_id}, projection={"_id": 0})
    for a in (e or {}).get("attachments") or []:
        await _drop(db, a["id"])
    return view(e) if e else None


# ---------- Receipts ----------
def _fs(db) -> AsyncIOMotorGridFSBucket:
    return AsyncIOMotorGridFSBucket(db, bucket_name="expense_files")


async def _drop(db, file_id: str) -> None:
    try:
        await _fs(db).delete(file_id)
    except gridfs.NoFile:
        pass


async def attach(db, expense_id: str, name: str, ctype: str, data: bytes, by: str) -> Optional[dict]:
    """None when the expense is gone or already has MAX_FILES receipts."""
    a = {"id": str(uuid.uuid4()), "name": re.sub(r"[\x00-\x1f\"\\/]+", " ", name or "").strip()[:120] or "justificatif", "type": ctype,
         "size": len(data), "by": by, "at": now_iso()}
    await _fs(db).upload_from_stream_with_id(a["id"], a["name"], data)
    e = await db.expenses.find_one_and_update(
        {"id": expense_id, f"attachments.{MAX_FILES - 1}": {"$exists": False}},
        {"$push": {"attachments": a, "history": event(by, "fichier_ajoute", note=a["name"])}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not e:
        await _drop(db, a["id"])
        return None
    return view(e)


async def read_attachment(db, expense_id: str, file_id: str) -> Optional[tuple]:
    e = await get(db, expense_id)
    a = next((x for x in (e or {}).get("attachments", []) if x["id"] == file_id), None)
    if not a:
        return None
    try:
        return a, await (await _fs(db).open_download_stream(file_id)).read()
    except gridfs.NoFile:
        return None


async def detach(db, expense_id: str, file_id: str, by: str) -> Optional[dict]:
    e = await get(db, expense_id)
    a = next((x for x in (e or {}).get("attachments", []) if x["id"] == file_id), None)
    if not a:
        return None
    e = await db.expenses.find_one_and_update(
        {"id": expense_id}, {"$pull": {"attachments": {"id": file_id}}, "$push": {"history": event(by, "fichier_retire", note=a["name"])}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    await _drop(db, file_id)
    return view(e) if e else None


# ---------- Search, figures, export ----------
def query(start="", end="", category="", user="", payment="", status="", q="") -> dict:
    conds: List[dict] = []
    if start or end:
        conds.append({"date": {**({"$gte": start} if start else {}), **({"$lte": end} if end else {})}})
    conds += [{k: v} for k, v in (("category", category), ("created_by", user), ("payment_method", payment)) if v]
    if status:
        conds.append(COUNTED if status == "validee" else {"status": status})
    if q.strip():
        rx = {"$regex": re.escape(q.strip()), "$options": "i"}
        conds.append({"$or": [{"note": rx}, {"payee": rx}, {"created_by": rx}, {"attachments.name": rx}]})
    return {"$and": conds} if conds else {}


async def find(db, **filters) -> List[dict]:
    rows = await db.expenses.find(query(**filters), {"_id": 0}).sort([("date", -1), ("created_at", -1)]).to_list(None)
    return [view(e) for e in rows]


def _months(first: str, last: str) -> List[str]:
    a, b, out = date.fromisoformat(first), date.fromisoformat(last), []
    y, m = a.year, a.month
    while (y, m) <= (b.year, b.month):
        out.append(f"{y}-{m:02d}")
        y, m = (y, m + 1) if m < 12 else (y + 1, 1)
    return out


def statistics(rows: List[dict]) -> dict:
    """Figures of the approved expenses; the ones that wait or were refused are only counted apart."""
    ok = [e for e in rows if e["status"] == "validee"]

    def group(key) -> List[dict]:
        out: Dict[str, dict] = {}
        for e in ok:
            g = out.setdefault(e[key] or "", {"key": e[key] or "", "count": 0, "amount": 0.0})
            g["count"] += 1
            g["amount"] = money(g["amount"] + e["amount"])
        return sorted(out.values(), key=lambda g: -g["amount"])
    by_month = {m: 0.0 for m in _months(min(e["date"] for e in ok), max(e["date"] for e in ok))} if ok else {}
    for e in ok:
        by_month[e["date"][:7]] = money(by_month[e["date"][:7]] + e["amount"])
    total, waiting = money(sum(e["amount"] for e in ok)), [e for e in rows if e["status"] == "en_attente"]
    return {"total": total, "count": len(ok), "average": money(total / len(ok)) if ok else 0, "largest": max((e["amount"] for e in ok), default=0),
            "without_receipt": sum(1 for e in ok if not e["attachments"]),
            "waiting": {"count": len(waiting), "amount": money(sum(e["amount"] for e in waiting))},
            "by_category": group("category"), "by_user": group("created_by"), "by_payment": group("payment_method"),
            "by_month": [{"month": m, "amount": v} for m, v in by_month.items()]}


async def overview(db, **filters) -> dict:
    rows = await find(db, **filters)
    return {"items": rows[:LIST_MAX], "total": len(rows), "stats": statistics(rows),
            "users": sorted(u for u in await db.expenses.distinct("created_by") if u),
            "payees": sorted((p for p in await db.expenses.distinct("payee") if p), key=str.lower),
            "waiting": await db.expenses.count_documents({"status": "en_attente"}), "settings": await load_settings(db)}


def to_xlsx(rows: List[dict]) -> bytes:
    import xlsxwriter

    buf = io.BytesIO()
    book = xlsxwriter.Workbook(buf, {"in_memory": True})
    line = {"border": 1, "border_color": "#CDCDCD", "valign": "top"}
    title, head = book.add_format({"bold": True, "font_size": 16}), book.add_format({**line, "bold": True, "font_color": "#FFFFFF", "bg_color": "#0A0A0A"})
    text, amount = book.add_format({**line, "text_wrap": True}), book.add_format({**line, "num_format": "#,##0.000"})
    day = book.add_format({**line, "num_format": "dd/mm/yyyy", "align": "left"})
    strong = book.add_format({**line, "bold": True, "bg_color": "#FFD300", "num_format": "#,##0.000"})
    stats = statistics(rows)

    ws = book.add_worksheet("Dépenses")
    ws.write_string(0, 0, "WMARKET · Dépenses", title)
    columns = (("Date", 12), ("Catégorie", 14), ("Montant (DT)", 14), ("Moyen de paiement", 18), ("Bénéficiaire / fournisseur", 28),
               ("Commentaire", 42), ("Saisie par", 28), ("État", 12), ("Justificatifs", 12))
    for c, (label, width) in enumerate(columns):
        ws.set_column(c, c, width)
        ws.write_string(2, c, label, head)
    # write_string: a comment starting with « = » stays text
    for r, e in enumerate(rows, 3):
        ws.write_datetime(r, 0, date.fromisoformat(e["date"]), day)
        ws.write_string(r, 1, CATEGORIES.get(e["category"], e["category"]), text)
        ws.write_number(r, 2, e["amount"], amount)
        for c, v in ((3, PAYMENTS.get(e["payment_method"], "")), (4, e["payee"]), (5, e["note"]), (6, e["created_by"]), (7, STATUSES[e["status"]])):
            ws.write_string(r, c, v, text)
        ws.write_number(r, 8, len(e["attachments"]), text)
    end = len(rows) + 3
    ws.write_string(end, 0, "Total validé", strong)
    ws.write_blank(end, 1, None, strong)
    ws.write_number(end, 2, stats["total"], strong)
    if rows:
        ws.autofilter(2, 0, end - 1, len(columns) - 1)
    ws.freeze_panes(3, 0)
    ws.set_paper(9)
    ws.set_landscape()
    ws.fit_to_pages(1, 0)
    ws.repeat_rows(2)

    ws = book.add_worksheet("Statistiques")
    ws.set_column(0, 0, 32)
    ws.set_column(1, 2, 16)
    r = 0
    for label, groups in (("Par catégorie", [(CATEGORIES.get(g["key"], g["key"]), g["count"], g["amount"]) for g in stats["by_category"]]),
                          ("Par utilisateur", [(g["key"] or "Inconnu", g["count"], g["amount"]) for g in stats["by_user"]]),
                          ("Par moyen de paiement", [(PAYMENTS.get(g["key"], "Non précisé"), g["count"], g["amount"]) for g in stats["by_payment"]]),
                          ("Par mois", [(m["month"], None, m["amount"]) for m in stats["by_month"]])):
        for c, v in enumerate((label, "Nombre", "Montant (DT)")):
            ws.write_string(r, c, v, head)
        for name, count, value in groups:
            r += 1
            ws.write_string(r, 0, name, text)
            ws.write(r, 1, count, text)
            ws.write_number(r, 2, value, amount)
        r += 2
    book.close()
    return buf.getvalue()
