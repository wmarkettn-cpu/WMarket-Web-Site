"""Money the carrier owes: parcels delivered (cash collected by the carrier) and what it has paid back (versements).

- A parcel is due once the carrier says « Livré ». Its amount is the one sent to the carrier with the parcel; for a parcel
  linked by hand, the total of the order. A returned parcel owes nothing but its return fee.
- A settlement (collection settlements) groups the parcels of one payment: expected = amounts − fees, gap = received − expected.
  `shipments.settlement_id` is taken parcel by parcel, atomically: a parcel is never in two settlements.
- The fees are the ones of the settings, parcel by parcel, or the total typed for the whole settlement, shared between its parcels.
- An order delivered without the carrier is collected by hand: `orders.cash_collected` (date, method, amount, note, by). Several at
  once make a lot: each order keeps `lot` (its id) and `fee`, its share of the fees typed for the lot (counted by finance.py).
- Nothing before `start_date` is followed: what was delivered before this screen existed has already been settled.
"""
import re
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Dict, List, Optional

DELIVERED = 2
RETURNED = (5, 30, 31)
SETTINGS_ID = "settlements"
LISTED = 1000  # the latest collections and settlements: the page filters them and adds them up
DEFAULTS = {"fee_delivered": 0.0, "fee_returned": 0.0, "alert_days": 7, "start_date": None}
TN_TZ = timezone(timedelta(hours=1))
SHIPMENT_FIELDS = {"_id": 0, "id": 1, "order_id": 1, "order_number": 1, "barcode": 1, "state_code": 1, "state_at": 1,
                   "payload.Produit.prix": 1, "settlement_id": 1}


class SettlementError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status, self.detail = status, detail


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def day(iso: Optional[str]) -> str:
    """The day in Tunisia of a stored date."""
    if not iso:
        return ""
    try:
        at = datetime.fromisoformat(iso)
    except ValueError:
        return iso[:10]
    return at.astimezone(TN_TZ).date().isoformat() if at.tzinfo else iso[:10]


def money(n) -> float:
    return round(n or 0, 3)


def share(total: float, weights: List[float]) -> List[float]:
    """`total` split along the weights (equally when they are all 0), to the millime: the shares always add up to it."""
    weights = weights if sum(weights) > 0 else [1] * len(weights)
    out, done, seen, whole = [], 0, 0, sum(weights)
    for w in weights:
        seen += w
        upto = round(total * 1000 * seen / whole)
        out.append(money((upto - done) / 1000))
        done = upto
    return out


def cash_due(order: dict) -> float:
    """What the client pays at delivery: the total, less the part paid later (credits.py)."""
    return money((order.get("total") or 0) - ((order.get("credit") or {}).get("amount") or 0))


async def load_settings(db) -> dict:
    s = await db.settings.find_one({"_id": SETTINGS_ID}) or {}
    return {k: s.get(k, v) for k, v in DEFAULTS.items()}


async def save_settings(db, values: dict) -> dict:
    await db.settings.update_one({"_id": SETTINGS_ID}, {"$set": {k: values[k] for k in DEFAULTS}}, upsert=True)
    return await load_settings(db)


def delivered_at(order: dict) -> str:
    """When the order was (last) marked delivered; the order's own date for the oldest ones, which have no history."""
    dates = [h["at"] for h in order.get("history") or [] if h.get("status") == "livree" and h.get("at")]
    return dates[-1] if dates else order.get("created_at", "")


def parcel(s: dict, order: Optional[dict], cfg: dict) -> dict:
    returned = s.get("state_code") in RETURNED
    sent = ((s.get("payload") or {}).get("Produit") or {}).get("prix")
    amount = 0 if returned else sent if sent is not None else cash_due(order or {})
    return {"id": s["id"], "barcode": s.get("barcode"), "order_id": s["order_id"], "order_number": s.get("order_number", ""),
            "client": ((order or {}).get("customer") or {}).get("full_name", ""), "kind": "retour" if returned else "livre",
            "date": day(s.get("state_at")), "amount": money(amount),
            "fee": money(cfg["fee_returned"] if returned else cfg["fee_delivered"]),
            "order_status": (order or {}).get("status")}


async def _with_orders(db, shipments: List[dict], cfg: dict) -> List[dict]:
    orders = {o["id"]: o async for o in db.orders.find({"id": {"$in": [s["order_id"] for s in shipments]}},
                                                       {"_id": 0, "id": 1, "total": 1, "credit": 1, "status": 1, "customer.full_name": 1})}
    return [parcel(s, orders.get(s["order_id"]), cfg) for s in shipments]


async def open_parcels(db, cfg: dict) -> List[dict]:
    found = await db.shipments.find({"status": "sent", "state_code": {"$in": [DELIVERED, *RETURNED]}, "settlement_id": None},
                                    SHIPMENT_FIELDS).sort("state_at", 1).to_list(None)
    return [p for p in await _with_orders(db, found, cfg) if not cfg["start_date"] or p["date"] >= cfg["start_date"]]


async def by_hand(db, cfg: dict, order_ids: Optional[List[str]] = None) -> List[dict]:
    """Delivered orders the carrier did not transport, whose cash was not marked as received. `order_ids`: among these only."""
    orders = await db.orders.find({"status": "livree", "cash_collected": None, **({} if order_ids is None else {"id": {"$in": order_ids}})},
                                  {"_id": 0, "id": 1, "number": 1, "total": 1, "credit": 1, "customer.full_name": 1, "history": 1, "created_at": 1}).to_list(None)
    orders = [o for o in orders if cash_due(o) > 0]  # the others are followed as credits
    orders = [o for o in orders if not cfg["start_date"] or day(delivered_at(o)) >= cfg["start_date"]]
    shipped = set(await db.shipments.distinct("order_id", {"order_id": {"$in": [o["id"] for o in orders]}, "status": "sent"}))
    return sorted(({"order_id": o["id"], "order_number": o["number"], "client": (o.get("customer") or {}).get("full_name", ""),
                    "date": day(delivered_at(o)), "amount": cash_due(o)} for o in orders if o["id"] not in shipped),
                  key=lambda x: x["date"])


async def credits_of(db, order_ids: List[str]) -> Dict[str, dict]:
    """{order id: {id, number, amount, paid, waived, rest}}: the credits of these orders, paid in full or not."""
    return {c["active_order_id"]: {"id": c["id"], "number": c["number"], **{k: money(c.get(k)) for k in ("amount", "paid", "waived")}, "rest": money(c["balance"])}
            async for c in db.credits.find({"active_order_id": {"$in": order_ids}, "status": {"$in": ["active", "soldee"]}},
                                           {"_id": 0, "id": 1, "number": 1, "amount": 1, "paid": 1, "waived": 1, "balance": 1, "active_order_id": 1})}


async def credits_left(db, order_ids: List[str]) -> Dict[str, dict]:
    """The credits of these orders that the client has not finished paying."""
    return {i: c for i, c in (await credits_of(db, order_ids)).items() if c["rest"] > 0}


async def owed(db, order_ids: List[str]) -> Dict[str, dict]:
    """{order id: {credit, cash}}: what the client of these orders has not paid yet: the rest of the credit, and the cash of an order
    delivered without carrier. What the carrier delivered was paid to the carrier."""
    left, cash = await credits_left(db, order_ids), {o["order_id"]: o["amount"] for o in await by_hand(db, await load_settings(db), order_ids)}
    return {i: {"credit": left.get(i), "cash": cash.get(i, 0)} for i in {*left, *cash}}


async def collected_by_hand(db) -> List[dict]:
    """The last collections by hand. The first ones, one click only, kept neither amount nor date nor method."""
    fields = {"_id": 0, "id": 1, "number": 1, "total": 1, "credit": 1, "customer.full_name": 1, "cash_collected": 1}
    orders = await db.orders.find({"cash_collected": {"$ne": None}}, fields).sort("cash_collected.at", -1).to_list(LISTED)
    lots = list({o["cash_collected"]["lot"] for o in orders if o["cash_collected"].get("lot")})
    if lots:  # a lot is shown whole
        orders += await db.orders.find({"cash_collected.lot": {"$in": lots}, "id": {"$nin": [o["id"] for o in orders]}}, fields).to_list(None)
    out = []
    for o in orders:
        c = o["cash_collected"]
        out.append({"order_id": o["id"], "order_number": o["number"], "client": (o.get("customer") or {}).get("full_name", ""),
                    "date": c.get("date") or day(c.get("at")), "amount": c.get("amount", cash_due(o)), "method": c.get("method", ""),
                    "note": c.get("note", ""), "by": c.get("by", ""), "lot": c.get("lot"), "fee": c.get("fee", 0)})
    return out


async def collect_lot(db, order_ids: List[str], day_: str, method: str, note: str, fees: float, by: str, live_parcel: dict) -> dict:
    """Several orders of `by_hand` paid at once: all of them, or none. `live_parcel`: the shipments the carrier still collects."""
    ids, lot, at = list(dict.fromkeys(order_ids)), str(uuid.uuid4()), now_iso()
    orders = {o["id"]: o async for o in db.orders.find({"id": {"$in": ids}}, {"_id": 0, "id": 1, "status": 1, "total": 1, "credit": 1, "cash_collected": 1})}
    if len(orders) != len(ids) or any(o["status"] != "livree" or o.get("cash_collected") or cash_due(o) <= 0 for o in orders.values()):
        raise SettlementError(409, "Une des commandes est déjà encaissée ou n'est plus « Livrée » : recharge la page")
    if await db.shipments.find_one({**live_parcel, "order_id": {"$in": ids}}, {"_id": 1}):
        raise SettlementError(409, "Le colis d'une des commandes est chez le transporteur, qui l'encaisse : recharge la page")
    total = 0.0
    try:
        for i, fee in zip(ids, share(fees, [0] * len(ids))):
            o = orders[i]
            value = {"at": at, "by": by, "date": day_, "method": method, "amount": cash_due(o), "note": note, "fee_removed": 0, "lot": lot, "fee": fee}
            done = await db.orders.update_one({"id": i, "status": "livree", "cash_collected": None, "total": o["total"],
                                               "credit.amount": (o.get("credit") or {}).get("amount")}, {"$set": {"cash_collected": value}})
            if not done.modified_count:
                raise SettlementError(409, "Une des commandes a été modifiée entre-temps : recharge la page")
            total += value["amount"]
    except Exception:
        await undo_lot(db, lot)
        raise
    return {"id": lot, "count": len(ids), "amount": money(total), "fees": money(fees), "net": money(total - fees)}


async def undo_lot(db, lot: str) -> int:
    return (await db.orders.update_many({"cash_collected.lot": lot}, {"$set": {"cash_collected": None}})).modified_count


async def overview(db, today: str) -> dict:
    cfg = await load_settings(db)
    parcels, hand = await open_parcels(db, cfg), await by_hand(db, cfg)
    limit = (date.fromisoformat(today) - timedelta(days=cfg["alert_days"])).isoformat()
    for p in parcels:
        p["late"] = p["kind"] == "livre" and p["date"] < limit
    due = [p for p in parcels if p["kind"] == "livre"]
    history = await db.settlements.find({}, {"_id": 0, "parcels": 0}).sort([("date", -1), ("created_at", -1)]).to_list(LISTED)
    collected = await collected_by_hand(db)
    rests = await credits_left(db, [x["order_id"] for x in (*parcels, *hand, *collected)])
    for x in (*parcels, *hand, *collected):
        x["credit"] = rests.get(x["order_id"])
    return {"settings": cfg, "parcels": parcels, "by_hand": hand, "collected": collected, "settlements": history, "totals": {
        "due": money(sum(p["amount"] - p["fee"] for p in parcels)), "parcels": len(due), "returns": len(parcels) - len(due),
        "late": money(sum(p["amount"] for p in due if p["late"])), "late_count": sum(1 for p in due if p["late"]),
        "by_hand": money(sum(o["amount"] for o in hand)),
        # Delivered at the carrier but not in the shop's orders: their sale is missing from the profits until they are marked
        "to_mark": sum(1 for p in due if p["order_status"] not in ("livree", None))}}


def split_barcodes(text: str) -> List[str]:
    return list(dict.fromkeys(re.findall(r"\d{12}", text or "")))


async def moneys_of(db, orders: List[dict]) -> Dict[str, dict]:
    """{order id: where its money is in the finances}. `state`: encaissee (by hand), verse (settlement of the carrier), a_recevoir (delivered by
    the carrier, which has not paid yet), transport (the carrier will collect it), credit (nothing but the credit), annulee, or aucun: nothing is
    recorded, a collection can be entered. `credit`: what was paid and what is left, whatever the state."""
    ids, cfg = [o["id"] for o in orders], await load_settings(db)
    owing, sent = await credits_of(db, ids), {}
    async for s in db.shipments.find({"order_id": {"$in": ids}, "status": {"$in": ["sending", "sent", "unknown"]}, "state_code": {"$nin": [*RETURNED, 6]}},
                                     {**SHIPMENT_FIELDS, "status": 1}).sort("created_at", -1):
        sent.setdefault(s["order_id"], []).append(s)
    settled = list({s["settlement_id"] for found in sent.values() for s in found if s.get("settlement_id")})
    docs = {d["id"]: d async for d in db.settlements.find({"id": {"$in": settled}}, {"_id": 0, "id": 1, "date": 1, "reference": 1})} if settled else {}

    def one(o: dict) -> dict:
        out = {"state": "aucun", "due": cash_due(o), "credit": owing.get(o["id"])}
        if o["status"] == "annulee":
            return {**out, "state": "annulee"}
        if c := o.get("cash_collected"):
            return {**out, "state": "encaissee", "date": c.get("date") or day(c.get("at")), "amount": c.get("amount", cash_due(o)), "method": c.get("method", "")}
        if out["due"] <= 0:
            return {**out, "state": "credit"}
        found = sent.get(o["id"], [])
        done = next((s for s in found if s["status"] == "sent" and s.get("state_code") == DELIVERED), None)
        if not done:
            return {**out, "state": "transport"} if found else out
        p = parcel(done, o, cfg)
        if done.get("settlement_id"):
            doc = docs.get(done["settlement_id"], {})
            return {**out, "state": "verse", "date": doc.get("date"), "reference": doc.get("reference", ""), "amount": p["amount"], "shipment_id": p["id"]}
        return {**out, "state": "a_recevoir", "date": p["date"], "amount": p["amount"], "fee": p["fee"], "shipment_id": p["id"]}
    return {o["id"]: one(o) for o in orders}


async def money_of(db, o: dict) -> dict:
    return (await moneys_of(db, [o]))[o["id"]]


async def find_barcodes(db, barcodes: List[str]) -> dict:
    """The parcels of a list pasted from the carrier's statement, and why the others cannot be settled."""
    cfg = await load_settings(db)
    found = {s["barcode"]: s async for s in db.shipments.find({"barcode": {"$in": barcodes}}, {**SHIPMENT_FIELDS, "status": 1, "state_label": 1})}
    ids, problems = [], []
    for b in barcodes:
        s = found.get(b)
        if not s:
            problems.append({"barcode": b, "problem": "inconnu du site"})
        elif s.get("settlement_id"):
            problems.append({"barcode": b, "problem": "déjà dans un versement"})
        elif s.get("status") != "sent" or s.get("state_code") not in (DELIVERED, *RETURNED):
            problems.append({"barcode": b, "problem": f"pas encore livré ({s.get('state_label') or 'sans état'}) : synchronise les livraisons"})
        else:
            ids.append(s)
    return {"parcels": await _with_orders(db, ids, cfg), "problems": problems}


async def create(db, day_: str, reference: str, amount: float, note: str, shipment_ids: List[str], by: str,
                 fees: Optional[float] = None) -> dict:
    """`fees`: what the carrier kept for the whole payment, instead of the rates of the settings."""
    cfg, sid = await load_settings(db), str(uuid.uuid4())
    ids, taken = list(dict.fromkeys(shipment_ids)), []
    try:
        for i in ids:
            s = await db.shipments.find_one_and_update(
                {"id": i, "settlement_id": None, "status": "sent", "state_code": {"$in": [DELIVERED, *RETURNED]}},
                {"$set": {"settlement_id": sid}}, projection=SHIPMENT_FIELDS)
            if not s:
                raise SettlementError(409, "Un des colis est déjà dans un versement ou n'est plus livré : recharge la page")
            taken.append(s)
        parcels = await _with_orders(db, taken, cfg)
        if fees is not None:
            for p, fee in zip(parcels, share(fees, [p["fee"] for p in parcels])):
                p["fee"] = fee
        expected = money(sum(p["amount"] - p["fee"] for p in parcels))
        doc = {"id": sid, "date": day_, "reference": reference, "amount": money(amount), "note": note, "parcels": parcels,
               "count": len(parcels), "collected": money(sum(p["amount"] for p in parcels)), "fees": money(sum(p["fee"] for p in parcels)),
               "expected": expected, "gap": money(amount - expected), "created_by": by, "created_at": now_iso()}
        await db.settlements.insert_one(dict(doc))
        return doc
    except Exception:
        await db.shipments.update_many({"settlement_id": sid}, {"$unset": {"settlement_id": ""}})
        raise


async def delete(db, settlement_id: str) -> Optional[dict]:
    """A settlement entered by mistake: its parcels are due again."""
    doc = await db.settlements.find_one_and_delete({"id": settlement_id}, projection={"_id": 0})
    if doc:
        await db.shipments.update_many({"settlement_id": settlement_id}, {"$unset": {"settlement_id": ""}})
    return doc


async def take_out(db, shipment_id: str) -> bool:
    """One parcel put in a settlement by mistake: it is due again, and the gap of the others does not move."""
    s = await db.shipments.find_one({"id": shipment_id, "settlement_id": {"$nin": [None, ""]}}, {"_id": 0, "id": 1, "settlement_id": 1})
    if not s:
        return False
    await remove_parcels(db, [s])
    await db.shipments.update_one(s, {"$unset": {"settlement_id": ""}})
    return True


async def remove_parcels(db, shipments: List[dict]) -> float:
    """Orders deleted for good: their parcels leave their settlement, and what was received for them with it, so that the gap
    of the others does not move. A settlement left without parcels is deleted. Returns the money taken off."""
    removed = 0.0
    for s in shipments:
        while s.get("settlement_id"):
            doc = await db.settlements.find_one({"id": s["settlement_id"], "parcels.id": s["id"]}, {"_id": 0})
            if not doc:
                break
            gone = next(p for p in doc["parcels"] if p["id"] == s["id"])
            left = [p for p in doc["parcels"] if p["id"] != s["id"]]
            net, same = money(gone["amount"] - gone["fee"]), {"id": doc["id"], "count": doc["count"], "amount": doc["amount"], "parcels.id": s["id"]}
            if left:
                collected, fees = money(sum(p["amount"] for p in left)), money(sum(p["fee"] for p in left))
                done = (await db.settlements.update_one(same, {"$set": {
                    "parcels": left, "count": len(left), "collected": collected, "fees": fees, "expected": money(collected - fees),
                    "amount": money(doc["amount"] - net)}})).modified_count
            else:
                net, done = doc["amount"], (await db.settlements.delete_one(same)).deleted_count
            if done:  # else another parcel left it in the meantime: read it again
                removed += net
                break
    return money(removed)


async def fees_by_shipment(db, shipments: List[dict], cfg: Dict) -> Dict[str, float]:
    """{shipment id: fee}: the one kept with its settlement, or today's rate while it is not settled."""
    ids = list({s["settlement_id"] for s in shipments if s.get("settlement_id")})
    kept = {p["id"]: p["fee"] async for d in db.settlements.find({"id": {"$in": ids}}, {"_id": 0, "parcels.id": 1, "parcels.fee": 1})
            for p in d.get("parcels", [])}
    return {s["id"]: kept.get(s["id"], cfg["fee_returned"] if s.get("state_code") in RETURNED else cfg["fee_delivered"]) for s in shipments}
