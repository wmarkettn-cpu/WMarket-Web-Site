"""Money the carrier owes: parcels delivered (cash collected by the carrier) and what it has paid back (versements).

- A parcel is due once the carrier says « Livré ». Its amount is the one sent to the carrier with the parcel; for a parcel
  linked by hand, the total of the order. A returned parcel owes nothing but its return fee.
- A settlement (collection settlements) groups the parcels of one payment: expected = amounts − fees, gap = received − expected.
  `shipments.settlement_id` is taken parcel by parcel, atomically: a parcel is never in two settlements.
- An order delivered without the carrier is collected by hand: `orders.cash_collected` (date, method, amount, note, by).
- Nothing before `start_date` is followed: what was delivered before this screen existed has already been settled.
"""
import re
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Dict, List, Optional

DELIVERED = 2
RETURNED = (5, 30, 31)
SETTINGS_ID = "settlements"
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


async def by_hand(db, cfg: dict) -> List[dict]:
    """Delivered orders the carrier did not transport, whose cash was not marked as received."""
    orders = await db.orders.find({"status": "livree", "cash_collected": None},
                                  {"_id": 0, "id": 1, "number": 1, "total": 1, "credit": 1, "customer.full_name": 1, "history": 1, "created_at": 1}).to_list(None)
    orders = [o for o in orders if cash_due(o) > 0]  # the others are followed as credits
    orders = [o for o in orders if not cfg["start_date"] or day(delivered_at(o)) >= cfg["start_date"]]
    shipped = set(await db.shipments.distinct("order_id", {"order_id": {"$in": [o["id"] for o in orders]}, "status": "sent"}))
    return sorted(({"order_id": o["id"], "order_number": o["number"], "client": (o.get("customer") or {}).get("full_name", ""),
                    "date": day(delivered_at(o)), "amount": cash_due(o)} for o in orders if o["id"] not in shipped),
                  key=lambda x: x["date"])


async def collected_by_hand(db) -> List[dict]:
    """The last collections by hand. The first ones, one click only, kept neither amount nor date nor method."""
    orders = await db.orders.find({"cash_collected": {"$ne": None}}, {"_id": 0, "id": 1, "number": 1, "total": 1, "credit": 1, "customer.full_name": 1,
                                                                      "cash_collected": 1}).sort("cash_collected.at", -1).to_list(100)
    out = []
    for o in orders:
        c = o["cash_collected"]
        out.append({"order_id": o["id"], "order_number": o["number"], "client": (o.get("customer") or {}).get("full_name", ""),
                    "date": c.get("date") or day(c.get("at")), "amount": c.get("amount", cash_due(o)), "method": c.get("method", ""),
                    "note": c.get("note", ""), "by": c.get("by", "")})
    return out


async def overview(db, today: str) -> dict:
    cfg = await load_settings(db)
    parcels, hand = await open_parcels(db, cfg), await by_hand(db, cfg)
    limit = (date.fromisoformat(today) - timedelta(days=cfg["alert_days"])).isoformat()
    for p in parcels:
        p["late"] = p["kind"] == "livre" and p["date"] < limit
    due = [p for p in parcels if p["kind"] == "livre"]
    history = await db.settlements.find({}, {"_id": 0, "parcels": 0}).sort([("date", -1), ("created_at", -1)]).to_list(200)
    return {"settings": cfg, "parcels": parcels, "by_hand": hand, "collected": await collected_by_hand(db), "settlements": history, "totals": {
        "due": money(sum(p["amount"] - p["fee"] for p in parcels)), "parcels": len(due), "returns": len(parcels) - len(due),
        "late": money(sum(p["amount"] for p in due if p["late"])), "late_count": sum(1 for p in due if p["late"]),
        "by_hand": money(sum(o["amount"] for o in hand)),
        # Delivered at the carrier but not in the shop's orders: their sale is missing from the profits until they are marked
        "to_mark": sum(1 for p in due if p["order_status"] not in ("livree", None))}}


def split_barcodes(text: str) -> List[str]:
    return list(dict.fromkeys(re.findall(r"\d{12}", text or "")))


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


async def create(db, day_: str, reference: str, amount: float, note: str, shipment_ids: List[str], by: str) -> dict:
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
