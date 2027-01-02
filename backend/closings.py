"""Cashing in the products sold (« clôtures »): the sales already counted and whose profit was shared leave the next calculations.

- A closing (collection closings) keeps its figures as they were: products, sales, cost, profit, what was taken off, the shares.
- Each sale it takes is written in closing_items, one per product and order: a unit is never cashed in twice (unique index).
- What is left is always « today's sales − what was cashed in ». An article returned after a closing, or an order cancelled,
  therefore comes back as a negative line in the next one (`corrections`, with the reason), at the cost it was cashed in with.
- Such a correction can be deleted (`dismiss`): it is settled by an item marked `dismissed`, under the closing it follows. The closing and
  its shares do not change, nothing is taken off the next one. Undoing that closing deletes the mark too.
- A sale outside the site put in an order afterwards is the same sale (`moved`): cashed in once, it is neither cancelled nor sold again.
- Only delivered orders and sales outside the site are taken, up to the date of the closing; confirmed orders only on request.
- The sales of an order its client has not paid in full (`owed`: rest of a credit, cash not received yet) wait, whatever the options.
- A product without a purchase price, or sold outside the site at an unknown price, cannot be cashed in: its profit is unknown.
- A closing is marked as paid when the profit was handed over: the day, and the account that did it. Paid, it can no longer be undone.
- The profit of a period (finance.py) does not depend on the closings: it stays the history of the shop.
"""
import re
import uuid
from datetime import datetime, timezone
from typing import Dict, List, Optional

from pymongo import ReturnDocument
from pymongo.errors import BulkWriteError, DuplicateKeyError

try:
    from backend.settlements import money, share
except ModuleNotFoundError:
    from settlements import money, share

OUTSIDE = "hors_site"  # as in purchases.py
DONE = ("livree", OUTSIDE)
SETTINGS_ID = "closings"


class ClosingError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status, self.detail = status, detail


# ---------- What is left of a product ----------
async def items_of(db, product_ids: List[str]) -> Dict[str, List[dict]]:
    out: Dict[str, List[dict]] = {}
    async for i in db.closing_items.find({"product_id": {"$in": product_ids}}, {"_id": 0}).sort("at", 1):
        out.setdefault(i["product_id"], []).append(i)
    return out


def moved(line: dict, items: List[dict]) -> List[dict]:
    """The sales cashed in, with the units sold outside the site that are now in an order counted under this order (the oldest first)."""
    out = [i for i in items if i["order_id"] == OUTSIDE]
    qty, amount, cost = (sum(i[k] for i in out) for k in ("qty", "amount", "cost"))
    gone = qty - sum(s["sold"] for s in line["sales"] if s["order_id"] == OUTSIDE)
    if qty <= 0 or gone <= 0:
        return items
    new: Dict[str, dict] = {}
    for s in sorted(line["sales"], key=lambda s: s["day"] or ""):
        if s["status"] not in ("en_attente", OUTSIDE):
            x = new.setdefault(s["order_id"], {**s, "n": -sum(i["qty"] for i in items if i["order_id"] == s["order_id"])})
            x["n"] += s["sold"]
    extra = []
    for s in new.values():
        n = min(gone, s["n"])
        if n > 0:
            gone -= n
            for target, way in ((s, 1), (out[0], -1)):
                extra.append({"order_id": target["order_id"], "number": target["number"], "client": target["client"], "seq": 0, "qty": way * n,
                              "amount": way * amount * n / qty, "cost": way * cost * n / qty, "number_closing": out[-1].get("number_closing", "")})
    return [*items, *extra]


def why(sale: dict) -> str:
    """Why a sale cashed in is now taken off."""
    if sale["order_id"] == OUTSIDE:
        return "vente hors site retirée ou modifiée"
    if sale["status"] == "annulee":
        return "commande annulée ou supprimée"
    return "article retourné ou retiré de la commande" if sale["qty"] < 0 else "prix ou remise modifié"


def left(line: dict, items: List[dict], until: str = "", undelivered: bool = False, only: Optional[set] = None) -> dict:
    """{sales, unpaid, waiting, later, credits, open, rows}: the sales to cash in; those the client has not paid in full; the units not delivered yet;
    the units sold after `until`; the credits of all these orders; what they all come to, without what is taken off. `items`: from moved().
    `rows`: one per order, {order_id, number, client, status, qty, amount, cost, state}; state: ready, unpaid, waiting, later, or fix (taken off).
    `only`: the orders to look at, all of them without it.
    `seq`: how many times this sale was cashed in, this one included. Two closings worked out from the same figures give the same
    one, and the unique index only lets the first through."""
    now: Dict[str, dict] = {}
    for s in line["sales"]:
        if s["status"] == "en_attente":
            continue
        x = now.setdefault(s["order_id"], {**{k: s[k] for k in ("order_id", "number", "client", "status")}, "day": s["day"], "owed": s.get("owed"), "credit": s.get("credit"), "qty": 0, "amount": 0.0})
        x["qty"] += s["sold"]
        x["amount"] += s["amount"]
    done: Dict[str, dict] = {}
    for i in items:
        x = done.setdefault(i["order_id"], {"number": i["number"], "client": i["client"], "qty": 0, "amount": 0.0, "cost": 0.0, "seq": 0, "closing": ""})
        x["closing"] = i.get("number_closing") or x["closing"]
        x["cost"] += i["cost"]
        x["seq"] = max(x["seq"], i["seq"])
        x["qty"] += i["qty"]
        x["amount"] += i["amount"]
    sales, unpaid, credits, rows, waiting, later = [], [], [], [], 0, 0
    open_ = {"qty": 0, "amount": 0.0}
    for oid in [*now, *(k for k in done if k not in now)]:
        if only is not None and oid not in only:
            continue
        n, d = now.get(oid), done.get(oid)
        n = n or {"order_id": oid, "number": d["number"], "client": d["client"], "status": "annulee", "day": "", "qty": 0, "amount": 0.0}
        qty, amount = n["qty"] - (d["qty"] if d else 0), money(n["amount"] - (d["amount"] if d else 0))
        if not qty and not amount:
            continue
        debt, credit = n.pop("owed", None), n.pop("credit", None)
        more = qty > 0 or (not qty and amount > 0)  # what is taken off never waits
        if more:
            open_ = {"qty": open_["qty"] + qty, "amount": open_["amount"] + amount}
        if more and credit:
            credits.append({"order_id": oid, "order_number": n["number"], "client": n["client"], **credit})
        row = {**{k: n[k] for k in ("order_id", "number", "client", "status")}, "qty": qty, "amount": amount, "cost": money((line["unit_cost"] or 0) * qty)}
        rows.append(row)
        if more and debt:
            row.update(state="unpaid", **debt)
            unpaid.append({**{k: n[k] for k in ("order_id", "number", "client")}, "qty": qty, "amount": amount, **debt})
        elif more and n["status"] not in DONE and not undelivered:
            row["state"] = "waiting"
            waiting += qty
        elif more and until and n["day"] > until:
            row["state"] = "later"
            later += qty
        else:
            cost = d["cost"] * qty / d["qty"] if d and qty < 0 < d["qty"] else (line["unit_cost"] or 0) * qty
            sales.append({**n, "qty": qty, "amount": amount, "cost": money(cost), "seq": (d["seq"] if d else 0) + 1, **({} if more else {"why": why({**n, "qty": qty}), "closing": d["closing"] if d else ""})})
            row.update({k: sales[-1][k] for k in ("cost", "why", "closing") if k in sales[-1]}, state="ready" if more else "fix")
    return {"sales": sales, "credits": credits, "unpaid": unpaid, "waiting": waiting, "later": later, "open": open_, "rows": rows}


def missing(debts: List[dict]) -> dict:
    """What the clients still have to pay on these sales; an order is counted once, however many products it has."""
    orders = {d["order_id"]: d for d in debts}.values()
    credit, cash = money(sum((d["credit"] or {}).get("rest", 0) for d in orders)), money(sum(d["cash"] for d in orders))
    return {"qty": sum(d["qty"] for d in debts), "orders": len(orders), "credit": credit, "cash": cash, "total": money(credit + cash)}


def split(line: dict, items: List[dict]) -> dict:
    """What a purchase order adds to a product: `open` (its figures without what was cashed in), `cashed`, and what can be cashed in."""
    unit, qty = line["unit_cost"] or 0, sum(i["qty"] for i in items)
    amount, cost = sum(i["amount"] for i in items), sum(i["cost"] for i in items)
    real, items = items, moved(line, items)
    due = left(line, items)
    road = {s["order_id"] for s in line["sales"] if s["status"] not in DONE}  # sold, not delivered
    units, sold, revenue = max(0, line["purchase_qty"] - qty), line["sold_qty"] - qty, line["revenue"] - amount
    finished = bool(items) and not units and not due["sales"] and not due["waiting"] and not due["unpaid"]
    closed: Dict[str, int] = {}
    for i in items:
        closed[i["order_id"]] = closed.get(i["order_id"], 0) + i["qty"]
    sales = []
    for s in line["sales"]:
        n = max(0, min(s["sold"], closed.get(s["order_id"], 0)))
        closed[s["order_id"]] = closed.get(s["order_id"], 0) - n
        sales.append({**s, "cashed": n})
    ready = {"count": len(due["sales"]), "qty": sum(s["qty"] for s in due["sales"]), "amount": money(sum(s["amount"] for s in due["sales"])), "waiting": due["waiting"],
             "unpaid": sum(s["qty"] for s in due["unpaid"]), "debts": due["unpaid"], "rows": due["rows"],
             "credits": due["credits"], "corrections": [s for s in due["sales"] if "why" in s], "cost": money(sum(s["cost"] for s in due["sales"]))}
    ready["profit"] = money(ready["amount"] - ready["cost"])
    # Every unit sold and not cashed in yet, paid and delivered or not, at the product's purchase price
    ready["all"] = {"qty": due["open"]["qty"], "amount": money(due["open"]["amount"]), "cost": money(unit * due["open"]["qty"]), "profit": money(due["open"]["amount"] - unit * due["open"]["qty"])}
    last = next((i for i in reversed(real) if not i.get("dismissed")), None)
    return {
        **line, "sales": sales, "finished": finished, "ready": ready,
        "blocked": "prix d'achat manquant" if line["unit_cost"] is None else "prix vendu manquant" if line["missing_sale_price"] else "",
        "open": {"purchase_qty": units, "purchase_total": money(max(0, line["purchase_total"] - unit * qty)), "sold_qty": sold, "sold_cost": money(unit * sold), "revenue": money(revenue),
                 "delivered_revenue": money(line["delivered_revenue"] - sum(i["amount"] for i in items if i["order_id"] not in road)),
                 "profit": None if line["profit"] is None else money(revenue - unit * sold),
                 "sale_state": "non_vendu" if sold <= 0 else "vendu" if sold >= units else "partiel"},
        "cashed": {"purchase_qty": qty, "purchase_total": money(cost), "sold_qty": qty, "sold_cost": money(cost), "pending_qty": 0, "stock": 0, "revenue": money(amount),
                   "delivered_revenue": money(amount), "profit": money(amount - cost), "sale_state": "vendu", "missing_sale_price": False} if items else None,
        "closing": {k: last[k] for k in ("closing_id", "number_closing", "date", "person")} if last else None,
    }


def book(lines: List[dict], which: str) -> List[dict]:
    """The same products, with the figures of what is left (`open`), of what was cashed in (`cashed`) or of both (`all`)."""
    if which == "all":
        return lines
    if which == "open":
        return [{**x, **x["open"]} for x in lines if not x["finished"]]
    return [{**x, **x["cashed"]} for x in lines if x["cashed"]]


# ---------- A closing ----------
def prepare(lines: List[dict], items: Dict[str, List[dict]], until: str, undelivered: bool, deduction: float, shares: List[dict],
            only: Optional[Dict[str, set]] = None) -> dict:
    """The closing of these products, not saved: {lines, totals, shares, skipped, unpaid, waiting, later}. `only`: {product id: orders} to keep to."""
    rows, skipped, debts, waiting, later = [], [], [], 0, 0
    for x in lines:
        due = left(x, moved(x, items.get(x["id"], [])), until, undelivered, None if only is None else only.get(x["id"], set()))
        waiting, later = waiting + due["waiting"], later + due["later"]
        debts += due["unpaid"]
        if not due["sales"]:
            continue
        if x["blocked"]:
            skipped.append({"id": x["id"], "name": x["name"], "reason": x["blocked"]})
            continue
        qty, amount = sum(s["qty"] for s in due["sales"]), money(sum(s["amount"] for s in due["sales"]))
        cost = money(sum(s["cost"] for s in due["sales"]))
        rows.append({"product_id": x["id"], "name": x["name"], "sku": x["sku"], "purchase_order_id": x.get("purchase_order_id"), "unit_cost": x["unit_cost"],
                     "qty": qty, "amount": amount, "cost": cost, "profit": money(amount - cost), "sales": due["sales"]})
    t = {k: money(sum(r[k] for r in rows)) for k in ("amount", "cost", "profit")}
    net = money(t["profit"] - deduction)
    parts = share(net, [s["percent"] for s in shares]) if shares else []
    return {"lines": rows, "skipped": skipped, "unpaid": missing(debts), "waiting": waiting, "later": later,
            "totals": {"products": len(rows), "qty": sum(r["qty"] for r in rows), **t, "deduction": money(deduction), "net": net},
            "shares": [{"name": s["name"], "percent": s["percent"], "amount": a} for s, a in zip(shares, parts)]}


def clean_shares(shares: List[dict]) -> List[dict]:
    out = [{"name": re.sub(r"\s+", " ", s["name"]).strip(), "percent": s["percent"]} for s in shares]
    if any(not s["name"] for s in out):
        raise ClosingError(400, "Indique le nom de chaque personne du partage")
    if len({s["name"].lower() for s in out}) < len(out):
        raise ClosingError(400, "La même personne est deux fois dans le partage")
    if out and abs(sum(s["percent"] for s in out) - 100) > 0.011:  # 3 × 33,33
        raise ClosingError(400, "Le total du partage doit faire 100 %")
    return out


async def next_number(db, year: str) -> str:
    for attempt in range(3):
        try:
            c = await db.counters.find_one_and_update({"_id": f"closing:{year}"}, {"$inc": {"n": 1}}, upsert=True, return_document=ReturnDocument.AFTER)
            return f"CL-{year}-{c['n']:02d}"
        except DuplicateKeyError:  # two first closings of the year at the same moment
            if attempt == 2:
                raise


async def create(db, plan: dict, info: dict, by: str) -> dict:
    """`plan`: from prepare(); `info`: {date, person, label, note, undelivered}."""
    if plan["skipped"]:
        names = ", ".join(f"{s['name']} ({s['reason']})" for s in plan["skipped"][:5])
        raise ClosingError(409, f"À compléter avant d'encaisser : {names}")
    if not plan["lines"]:
        raise ClosingError(409, "Aucune vente à encaisser pour ces produits à cette date" + (" : leurs clients n'ont pas tout payé" if plan["unpaid"]["qty"] else ""))
    at = datetime.now(timezone.utc).isoformat()
    doc = {"id": str(uuid.uuid4()), "number": await next_number(db, info["date"][:4]), **info, "lines": plan["lines"], "totals": plan["totals"],
           "shares": plan["shares"], "by": by, "created_at": at}
    taken = [{"closing_id": doc["id"], "number_closing": doc["number"], "date": doc["date"], "person": doc["person"], "at": at, "product_id": r["product_id"],
              "order_id": s["order_id"], "seq": s["seq"], "number": s["number"], "client": s["client"],
              "qty": s["qty"], "amount": s["amount"], "cost": s["cost"]} for r in plan["lines"] for s in r["sales"]]
    await db.closings.insert_one(dict(doc))
    try:
        await db.closing_items.insert_many(taken)
    except Exception as e:
        await undo(db, doc["id"])
        if isinstance(e, (BulkWriteError, DuplicateKeyError)):  # somebody else is cashing in the same sales
            raise ClosingError(409, "Ces ventes viennent d'être encaissées par quelqu'un d'autre : actualise la page")
        raise
    if doc["shares"]:
        await db.settings.update_one({"_id": SETTINGS_ID}, {"$set": {"shares": [{k: s[k] for k in ("name", "percent")} for s in doc["shares"]]}}, upsert=True)
    return doc


async def undo(db, closing_id: str) -> Optional[dict]:
    """Its sales are to be cashed in again."""
    doc = await db.closings.find_one({"id": closing_id}, {"_id": 0})
    if doc and doc.get("paid"):
        raise ClosingError(409, f"La clôture {doc['number']} est payée : annule d'abord son paiement")
    if doc:
        first: Dict[tuple, int] = {}
        async for i in db.closing_items.find({"closing_id": closing_id, "dismissed": {"$ne": True}}, {"_id": 0, "product_id": 1, "order_id": 1, "seq": 1}):
            k = (i["product_id"], i["order_id"])
            first[k] = min(i["seq"], first.get(k, i["seq"]))
        await db.closing_items.delete_many({"closing_id": closing_id})
        # The corrections deleted after it were about these sales: kept alone, they would count as new sales
        marks = await db.closing_items.find({"dismissed": True, "product_id": {"$in": list({p for p, _ in first})}}).to_list(None)
        gone = [i["_id"] for i in marks if i["seq"] > first.get((i["product_id"], i["order_id"]), i["seq"])]
        if gone:
            await db.closing_items.delete_many({"_id": {"$in": gone}})
        await db.closings.delete_one({"id": closing_id})
    return doc


async def dismiss(db, lines: List[dict], only: Dict[str, set], expected: float, by: str) -> List[dict]:
    """Deletes the corrections of these sales ({product id: orders}): they are no longer taken off the next closing."""
    items, at, marks = await items_of(db, list(only)), datetime.now(timezone.utc).isoformat(), []
    for x in lines:
        mine = items.get(x["id"], [])
        for s in left(x, moved(x, mine), only=only.get(x["id"], set()))["sales"]:
            if "why" not in s:
                continue
            real = [i for i in mine if not i.get("dismissed")]
            last = ([i for i in real if i["order_id"] == s["order_id"]] or real)[-1]  # a sale outside the site, now in this order
            marks.append({**{k: last[k] for k in ("closing_id", "number_closing", "date", "person")}, "at": at, "product_id": x["id"],
                          **{k: s[k] for k in ("order_id", "seq", "number", "client", "qty", "amount", "cost")}, "dismissed": True, "by": by, "why": s["why"]})
    if not marks or len(marks) != sum(len(v) for v in only.values()) or abs(sum(m["amount"] for m in marks) - expected) > 0.0005:
        raise ClosingError(409, "Cette correction a changé entre-temps : actualise la page")
    try:
        await db.closing_items.insert_many([dict(m) for m in marks])
    except BulkWriteError:  # the same one, deleted or cashed in by somebody else
        raise ClosingError(409, "Cette correction vient d'être traitée par quelqu'un d'autre : actualise la page")
    return marks


async def set_paid(db, ids: List[str], day: Optional[str], member: dict) -> List[dict]:
    """Marks closings as paid on `day`, or as still to be paid (None). The ones already so are left as they are; returns the ones changed."""
    paid = {"date": day, "at": datetime.now(timezone.utc).isoformat(), "user_id": member.get("user_id"), "email": member.get("email") or "",
            "name": (member.get("name") or "").strip()} if day else None
    changed = []
    for closing_id in dict.fromkeys(ids):
        doc = await db.closings.find_one_and_update({"id": closing_id, "paid": None if day else {"$ne": None}}, {"$set": {"paid": paid}}, {"_id": 0, "lines": 0})
        if doc:
            changed.append(doc)
    return changed


async def defaults(db, member: dict) -> dict:
    """What the form starts with: the last shares, and the names to choose from."""
    me = (member.get("name") or "").strip() or (member.get("email") or "").split("@")[0]
    saved = await db.settings.find_one({"_id": SETTINGS_ID}) or {}
    return {"me": me, "people": sorted({me, *await db.closings.distinct("person")} - {""}, key=str.lower), "shares": saved.get("shares") or []}
