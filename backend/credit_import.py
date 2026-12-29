"""Credits kept until now in an Excel file (sheets « Crédits », « Avances », « Clients »), taken into the credits of the site.

- These sales were never orders of the site: the credit has no order, `article` says what was sold. No order is created, so
  neither the stock nor the profits move.
- A line is taken only if its figures agree: price − advance = rest, and the payments of « Avances » add up to the advance.
- `import_key` (client, article, date, price) makes a second import of the same file skip what is already there.
- A client joins the file that has the same phone number, else the only one with the same name, else gets a new one.
- Nobody is written to. There is no date to pay (« libre »), so no reminder will be sent either.
"""
import re
import uuid
from typing import Dict, List, Optional, Tuple

from pymongo.errors import DuplicateKeyError

try:
    from backend import credits
    from backend.product_import import norm, parse_date, parse_number
    from backend.risk import phone_key
    from backend.settlements import money, now_iso
except ModuleNotFoundError:
    import credits
    from product_import import norm, parse_date, parse_number
    from risk import phone_key
    from settlements import money, now_iso

CREDIT_COLUMNS = ("client", "article", "date", "prix", "avance", "reste")
PAYMENT_COLUMNS = ("client", "article", "date", "montant")


def same(text) -> str:
    """Names are compared without accents, case or punctuation."""
    return credits._words(text).strip()


def table(sheets: List[tuple], name: str, needed: tuple) -> List[dict]:
    """The lines of a sheet as {column: text, "line": number}, without its « TOTAL »."""
    rows = next((r for n, r in sheets if norm(n) == name), None)
    if rows is None:
        raise ValueError(f"Feuille « {name.capitalize()} » introuvable dans le fichier")
    head = next((i for i, r in enumerate(rows[:10]) if set(needed) <= {norm(c) for c in r}), None)
    if head is None:
        raise ValueError(f"Feuille « {name.capitalize()} » : il faut les colonnes {', '.join(needed)}")
    titles, out = [norm(c) for c in rows[head]], []
    for i, r in enumerate(rows[head + 1:], head + 2):
        x = {t: " ".join(c.split()) for t, c in zip(titles, r) if t}
        if any(x.values()) and not (norm(x.get("client")) == "total" and not x.get("article")):
            out.append({**x, "line": i})
    return out


def when(text: Optional[str], today: str) -> str:
    try:
        d = parse_date(text)
    except ValueError:
        d = None
    if not d:
        raise ValueError(f"date invalide « {text or ''} »")
    if d > today:
        raise ValueError(f"la date {credits.fr(d)} est dans le futur")
    return d


def number(x: dict, column: str) -> float:
    n = parse_number(x.get(column, ""))
    if n is None or n < 0:
        raise ValueError(f"{column} invalide « {x.get(column, '')} »")
    return money(n)


def payment(x: dict, today: str) -> dict:
    """The file does not say how it was paid, except sometimes in the note."""
    amount, note = number(x, "montant"), x.get("note", "")[:300]
    if not amount:
        raise ValueError("montant à 0")
    return {"date": when(x.get("date"), today), "amount": amount, "note": note, "method": "especes" if "espece" in norm(note) else "autre"}


def parse(sheets: List[tuple], today: str) -> dict:
    """{rows: [{line, client, phone, article, date, amount, paid, balance, payments, key, error}], clients: {name: phone}}"""
    lines, advances = table(sheets, "credits", CREDIT_COLUMNS), {}
    for x in table(sheets, "avances", PAYMENT_COLUMNS):
        advances.setdefault((same(x["client"]), same(x["article"])), []).append(x)
    people: Dict[str, Tuple[str, str]] = {}  # {name compared: (name, phone)}
    files = table(sheets, "clients", ("client",)) if any(norm(n) == "clients" for n, _ in sheets) else []
    for x in [*files, *lines]:
        name, phone = x.get("client", ""), x.get("telephone", "")
        if len(name) >= 2 and not people.get(same(name), ("", ""))[1]:
            people[same(name)] = (name[:120], phone[:20])
    pairs = [(same(x.get("client")), same(x.get("article"))) for x in lines]
    rows, seen = [], {}
    for x, pair in zip(lines, pairs):
        row = {"line": x["line"], "client": x.get("client", ""), "phone": people.get(pair[0], ("", ""))[1], "article": x.get("article", "")[:300],
               "date": None, "amount": 0, "paid": 0, "balance": 0, "payments": [], "key": "", "error": ""}
        rows.append(row)
        try:
            if len(row["client"]) < 2 or not row["article"]:
                raise ValueError("client ou article manquant")
            row.update(date=when(x.get("date"), today), amount=number(x, "prix"), paid=number(x, "avance"), balance=number(x, "reste"))
            if not row["amount"]:
                raise ValueError("prix à 0")
            if money(row["amount"] - row["paid"]) != row["balance"]:
                raise ValueError("prix − avance ne donne pas le reste")
            if pairs.count(pair) > 1 and advances.get(pair):
                raise ValueError("ce client a deux lignes avec le même article : impossible de savoir laquelle a été payée")
            row["payments"] = sorted((payment(p, today) for p in advances.get(pair, [])), key=lambda p: p["date"])
            if (total := money(sum(p["amount"] for p in row["payments"]))) != row["paid"]:
                raise ValueError(f"la feuille « Avances » donne {credits.dt(total)} payés, au lieu de {credits.dt(row['paid'])}")
        except ValueError as exc:
            row["error"] = str(exc)
            continue
        key = f"{pair[0]}|{pair[1]}|{row['date']}|{row['amount']:.3f}"
        seen[key] = seen.get(key, 0) + 1
        row["key"] = f"{key}|{seen[key]}"
    orphans = [f"Feuille « Avances », ligne {x['line']} : aucun crédit pour {x['client']} · {x['article']}"
               for pair, found in advances.items() if pair not in pairs for x in found]
    return {"rows": rows, "people": people, "warnings": orphans}


def find_client(files: List[dict], name: str, phone: str) -> Optional[dict]:
    if (key := phone_key(phone)) and (found := [c for c in files if c.get("phone_key") == key]):
        return next((c for c in found if same(c["name"]) == same(name)), found[0])
    named = [c for c in files if same(c["name"]) == same(name) and not (key and c.get("phone_key"))]  # another number: another person
    return named[0] if len(named) == 1 else None


async def preview(db, parsed: dict) -> dict:
    """What the import would do; nothing is written."""
    files = await db.credit_clients.find({}, {"_id": 0}).sort("created_at", 1).to_list(None)
    known = set(await db.credits.distinct("import_key", {"import_key": {"$type": "string"}}))
    joined = {k: find_client(files, name, phone) for k, (name, phone) in parsed["people"].items()}
    owed = await credits.balances(db, {"client_id": {"$in": [c["id"] for c in joined.values() if c]}})
    rows = [{**{k: v for k, v in r.items() if k not in ("key", "payments")}, "payments": len(r["payments"]),
             "state": "erreur" if r["error"] else "existe" if r["key"] in known else "nouveau",
             "joins": f.get("name", ""), "owes": owed.get(f.get("id"), 0)} for r in parsed["rows"] for f in [joined.get(same(r["client"])) or {}]]
    new = [r for r in rows if r["state"] == "nouveau"]
    return {"rows": rows, "warnings": parsed["warnings"], "new_clients": sum(1 for c in joined.values() if not c), "new": len(new),
            "existing": sum(1 for r in rows if r["state"] == "existe"), "errors": sum(1 for r in rows if r["state"] == "erreur"),
            "payments": sum(r["payments"] for r in new), **{k: money(sum(r[k] for r in new)) for k in ("amount", "paid", "balance")}}


def document(row: dict, client: dict, credit_number: str, by: str) -> dict:
    left, payments, at = row["amount"], [], f"{row['date']}T11:00:00+00:00"  # midday in Tunis: the same day everywhere
    for p in row["payments"]:
        left = money(left - p["amount"])
        payments.append({"id": str(uuid.uuid4()), **p, "reference": "", "by": by, "at": now_iso(), "balance_after": left})
    return {"id": str(uuid.uuid4()), "number": credit_number, "client_id": client["id"], "user_id": client.get("user_id"), "client_name": client["name"],
            "client_phone": client["phone"], "order_id": None, "order_number": "", "article": row["article"], "order_total": row["amount"], "source": "import",
            "import_key": row["key"], "message": "", "split": None, "status": "active" if row["balance"] else "soldee", "amount": row["amount"], "waived": 0,
            "paid": row["paid"], "balance": row["balance"], "mode": "libre", "installments": [], "plan_base": 0, "due_date": None, "payments": payments,
            "documents": [], "messages": [], "reminded": [], "refusal": "", "rev": 1, "created_at": at, "accepted_at": at, "created_by": by,
            "history": [credits.event(by, "import", amount=row["amount"], note=f"Vente du {credits.fr(row['date'])}, {len(payments)} paiement(s) repris du fichier")]}


async def run(db, parsed: dict, by: str) -> dict:
    """Each credit is written in one go, with its payments: an import that stops half-way is finished by a second one."""
    before = await preview(db, parsed)
    files = await db.credit_clients.find({}, {"_id": 0}).sort("created_at", 1).to_list(None)
    clients = {}
    for k, (name, phone) in parsed["people"].items():
        clients[k] = find_client(files, name, phone)
        if not clients[k]:
            clients[k] = await credits.save_client(db, {"name": name, "phone": re.sub(r"[^\d+ ]", "", phone)}, by)
            files.append(clients[k])
    todo = {r["line"] for r in before["rows"] if r["state"] == "nouveau"}
    done = 0
    for row in sorted((r for r in parsed["rows"] if r["line"] in todo), key=lambda r: (r["date"], r["line"])):
        try:
            await db.credits.insert_one(document(row, clients[same(row["client"])], await credits.next_number(db), by))
            done += 1
        except DuplicateKeyError:  # the same file, imported at the same moment
            pass
    return {**before, "imported": done}
