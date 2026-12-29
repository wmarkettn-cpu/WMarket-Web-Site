"""Programme de fidélité (EPIC 05).

Rules
- 1 DT spent on eligible products = 1 point (delivery excluded, loyalty discount prorated, returns deducted),
  credited when the order is delivered.
- 50 welcome points, given once, when the loyalty account is created: at sign-up (server.load_member).
- Points are converted into an order discount using the tiers configured in the back-office, only once the
  balance has reached the minimum set there (500 points by default).
- Cancelling an order gives back the points used on it and takes back the points it earned;
  returning items takes back their points; an admin can correct a balance with a reason.

Consistency: the account document is the source of truth. Every balance change is ONE atomic
update of that document, guarded by a compare-and-set on the state it changes
(`orders.<order_id>.earned|redeemed`, `ops.<op_id>`, the account's own creation), so a retried or
concurrent call can never apply the same change twice and no transaction is needed. Each applied
change then writes one line to the history (`loyalty_transactions`).
"""
import math
import random
import uuid
from datetime import datetime, timezone
from typing import Optional

from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

POINTS_PER_DT = 1
WELCOME_BONUS = 50
MAX_TIERS = 10
MIN_REDEEM_BALANCE = 500  # points to accumulate before any can be used (configurable)
# Configurable in the back-office. Defaults: progressive tiers (see PRD).
DEFAULT_TIERS = [
    {"id": "t100", "points": 100, "value": 5.0, "active": True},
    {"id": "t200", "points": 200, "value": 10.0, "active": True},
    {"id": "t500", "points": 500, "value": 25.0, "active": True},
]
ACCOUNT_HIDDEN = {"_id": 0, "orders": 0, "ops": 0}
TX_HIDDEN = {"_id": 0, "user_id": 0, "key": 0}
# History types that correct an earlier operation
REGULARISATIONS = {"refund", "reversal", "return", "adjust"}
TX_LABELS = {
    "welcome": "Bonus de bienvenue", "earn": "Points gagnés", "redeem": "Points convertis en réduction",
    "refund": "Points rendus (commande annulée)", "reversal": "Points retirés (commande annulée ou non livrée)",
    "return": "Points retirés (retour d'articles)", "adjust": "Correction WMARKET",
}


class LoyaltyError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status, self.detail = status, detail


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------- Pure rules ----------
def new_card_number() -> str:
    d = "".join(random.choices("0123456789", k=12))
    return f"WMF-{d[:4]}-{d[4:8]}-{d[8:]}"


def order_points(order: dict) -> int:
    """Points an order is worth once delivered: eligible products actually paid and kept, delivery excluded."""
    items = order.get("items") or []
    subtotal = sum(i["price"] * i["qty"] for i in items)
    if subtotal <= 0:
        return 0
    kept = sum(i["price"] * max(0, i["qty"] - i.get("returned_qty", 0))
               for i in items if i.get("loyalty_eligible", True))
    discount = min(((order.get("loyalty") or {}).get("discount", 0) or 0) + (order.get("promo_discount") or 0) + (order.get("admin_discount") or 0), subtotal)
    paid = kept * (1 - discount / subtotal)  # every discount is spread over every product
    return max(0, math.floor(paid * POINTS_PER_DT + 1e-6))


def target_points(order: dict) -> dict:
    """What the account must hold for this order: points earned (delivered only) and points used (not cancelled)."""
    used = (order.get("loyalty") or {}).get("points_used", 0) or 0
    return {"earned": order_points(order) if order.get("status") == "livree" else 0,
            "redeemed": used if order.get("status") != "annulee" else 0}


def clean_tiers(tiers: list) -> list:
    """Validated tiers, sorted by points (raises LoyaltyError 400)."""
    if len(tiers) > MAX_TIERS:
        raise LoyaltyError(400, f"{MAX_TIERS} paliers au maximum")
    out, seen = [], set()
    for t in tiers:
        points, value = int(t["points"]), round(float(t["value"]), 3)
        if points <= 0 or value <= 0:
            raise LoyaltyError(400, "Points et valeur doivent être positifs")
        if (points, value) in seen:
            raise LoyaltyError(400, f"Palier en double : {points} points = {value:g} DT")
        seen.add((points, value))
        out.append({"id": t.get("id") or f"t{uuid.uuid4().hex[:8]}", "points": points, "value": value,
                    "active": bool(t.get("active", True))})
    ids = [t["id"] for t in out]
    if len(set(ids)) != len(ids):
        raise LoyaltyError(400, "Identifiant de palier en double")
    return sorted(out, key=lambda t: (t["points"], t["value"]))


def redemption(tiers: list, tier_id: str, subtotal: float) -> dict:
    """The discount a tier gives on an order (raises LoyaltyError 400)."""
    tier = next((t for t in tiers if t["id"] == tier_id and t["active"]), None)
    if not tier:
        raise LoyaltyError(400, "Palier de fidélité inconnu ou désactivé")
    if tier["value"] > subtotal:
        raise LoyaltyError(400, "La réduction fidélité ne peut pas dépasser le montant des articles")
    return {"tier_id": tier["id"], "points_used": tier["points"], "discount": tier["value"]}


def tx_view(tx: dict) -> dict:
    """History line for the client: no admin e-mail."""
    return {**tx, "label": TX_LABELS.get(tx["type"], tx["type"]),
            "by": "client" if tx.get("by") == "client" else "wmarket"}


# ---------- Settings ----------
async def load_settings(db) -> dict:
    doc = await db.settings.find_one({"_id": "loyalty"}, {"_id": 0}) or {}
    return {"tiers": doc.get("tiers") or DEFAULT_TIERS, "points_per_dt": POINTS_PER_DT,
            "welcome_bonus": WELCOME_BONUS, "min_balance": doc.get("min_balance", MIN_REDEEM_BALANCE),
            "updated_at": doc.get("updated_at")}


async def save_settings(db, tiers: list, min_balance: int) -> dict:
    if min_balance < 0:
        raise LoyaltyError(400, "Le seuil minimum ne peut pas être négatif")
    await db.settings.update_one({"_id": "loyalty"}, {"$set": {"tiers": clean_tiers(tiers), "min_balance": int(min_balance),
                                                               "updated_at": now_iso()}}, upsert=True)
    return await load_settings(db)


def can_redeem(balance: int, min_balance: int) -> bool:
    """Points can be used only once the balance has reached the minimum."""
    return balance >= min_balance


# ---------- Account ----------
async def record(db, user_id: str, type_: str, points: int, balance_after: int, *, order: Optional[dict] = None,
                 reason: str = "", by: str = "system", key: Optional[str] = None) -> Optional[dict]:
    tx = {"id": str(uuid.uuid4()), "user_id": user_id, "type": type_, "points": points, "balance_after": balance_after,
          "order_id": (order or {}).get("id"), "order_number": (order or {}).get("number"), "reason": reason,
          "by": by, "at": now_iso(), "regularisation": type_ in REGULARISATIONS}
    if key:
        tx["key"] = key
    try:
        await db.loyalty_transactions.insert_one(dict(tx))
    except DuplicateKeyError:  # this keyed operation is already in the history
        return None
    return tx


async def get_account(db, user_id: str) -> Optional[dict]:
    return await db.loyalty_accounts.find_one({"user_id": user_id}, ACCOUNT_HIDDEN)


async def ensure_account(db, user_id: str, email: str = "", name: str = "") -> dict:
    """The client's loyalty account, created on first use with a card number and the welcome bonus (once)."""
    acc = await get_account(db, user_id)
    if acc:
        return acc
    for _ in range(5):
        now = now_iso()
        doc = {"user_id": user_id, "card_number": new_card_number(), "email": email, "name": name,
               "balance": WELCOME_BONUS, "earned_total": WELCOME_BONUS, "used_total": 0,
               "welcome_given": True, "orders": {}, "ops": {}, "created_at": now, "updated_at": now}
        try:
            res = await db.loyalty_accounts.update_one({"user_id": user_id}, {"$setOnInsert": doc}, upsert=True)
        except DuplicateKeyError:  # card number already taken, or created at the same moment
            if acc := await get_account(db, user_id):
                return acc
            continue
        if res.upserted_id is not None:  # only the call that created the account gives the bonus
            await record(db, user_id, "welcome", WELCOME_BONUS, WELCOME_BONUS, reason="Bienvenue dans le programme",
                         key=f"welcome:{user_id}")
        return await get_account(db, user_id)
    raise LoyaltyError(503, "Création du compte fidélité impossible, réessaie")


def _expect(value: int):
    return value if value else {"$in": [0, None]}  # a missing field counts as 0


async def _order_state(db, user_id: str, order_id: str) -> dict:
    acc = await db.loyalty_accounts.find_one({"user_id": user_id}, {"_id": 0, f"orders.{order_id}": 1})
    return ((acc or {}).get("orders") or {}).get(order_id) or {}


async def move_order_points(db, order: dict, field: str, target: int, *, by: str = "system",
                            cause: str = "", min_balance: int = 0) -> Optional[dict]:
    """Brings `orders.<id>.<field>` (earned | redeemed) to `target`, moving the balance by the difference.

    Compare-and-set on the current value: idempotent and safe under concurrency. Using points
    (redeemed going up) needs enough balance, and at least `min_balance` before the debit, else
    LoyaltyError 409. Returns the history line, or None."""
    uid, oid = order["user_id"], order["id"]
    for _ in range(5):
        current = (await _order_state(db, uid, oid)).get(field, 0) or 0
        delta = target - current
        if delta == 0:
            return None
        flt = {"user_id": uid, f"orders.{oid}.{field}": _expect(current)}
        if field == "redeemed":
            if delta > 0:
                flt["balance"] = {"$gte": max(delta, min_balance)}
            inc = {"balance": -delta, "used_total": delta}
        else:
            inc = {"balance": delta, "earned_total": delta}
        acc = await db.loyalty_accounts.find_one_and_update(
            flt, {"$inc": inc, "$set": {f"orders.{oid}.{field}": target, "updated_at": now_iso()}},
            projection=ACCOUNT_HIDDEN, return_document=ReturnDocument.AFTER)
        if acc:
            if field == "redeemed":
                type_ = "redeem" if delta > 0 else "refund"
            else:
                type_ = "earn" if delta > 0 else ("return" if cause == "return" else "reversal")
            return await record(db, uid, type_, inc["balance"], acc["balance"], order=order, by=by, reason=cause)
        if field == "redeemed" and delta > 0:
            fresh = await db.loyalty_accounts.find_one({"user_id": uid}, {"_id": 0, "balance": 1})
            if fresh is None:
                raise LoyaltyError(404, "Compte fidélité introuvable")
            if (await _order_state(db, uid, oid)).get(field, 0) == current:
                if fresh["balance"] < min_balance:
                    raise LoyaltyError(409, f"Tes points sont utilisables à partir de {min_balance} points cumulés "
                                            f"(solde actuel : {fresh['balance']})")
                if fresh["balance"] < delta:
                    raise LoyaltyError(409, f"Solde de points insuffisant ({fresh['balance']} / {delta} points)")
        # else: changed concurrently, read again
    raise LoyaltyError(409, "Points modifiés entre-temps, réessaie")


async def sync_order(db, order: dict, *, by: str = "system", cause: str = "") -> list:
    """Applies what the order is worth now (status, returns) to the account. Safe to call any number of times."""
    if not order.get("user_id"):
        return []
    want = target_points(order)
    if not want["earned"] and not want["redeemed"] and not await get_account(db, order["user_id"]):
        return []  # nothing to hold and no account: do not create one
    await ensure_account(db, order["user_id"], order.get("email", ""), (order.get("customer") or {}).get("full_name", ""))
    done = []
    # Points given back before points taken back, so a cancellation never fails for lack of balance
    for field in ("redeemed", "earned") if want["redeemed"] == 0 else ("earned", "redeemed"):
        tx = await move_order_points(db, order, field, want[field], by=by, cause=cause)
        if tx:
            done.append(tx)
    return done


async def adjust(db, user_id: str, points: int, reason: str, op_id: str, by: str) -> dict:
    """Administrative correction (+/-), once per op_id; never takes the balance below zero."""
    if points == 0:
        raise LoyaltyError(400, "Indique un nombre de points différent de 0")
    flt = {"user_id": user_id, f"ops.{op_id}": {"$exists": False}}
    if points < 0:
        flt["balance"] = {"$gte": -points}
    acc = await db.loyalty_accounts.find_one_and_update(
        flt, {"$inc": {"balance": points, "earned_total": points}, "$set": {f"ops.{op_id}": now_iso(), "updated_at": now_iso()}},
        projection=ACCOUNT_HIDDEN, return_document=ReturnDocument.AFTER)
    if not acc:
        current = await db.loyalty_accounts.find_one({"user_id": user_id}, {"_id": 0, "balance": 1, f"ops.{op_id}": 1})
        if current is None:
            raise LoyaltyError(404, "Compte fidélité introuvable")
        if (current.get("ops") or {}).get(op_id):
            return await get_account(db, user_id)  # same request sent twice: already applied
        raise LoyaltyError(409, f"Le solde ne peut pas devenir négatif (solde actuel : {current['balance']} points)")
    await record(db, user_id, "adjust", points, acc["balance"], reason=reason, by=by, key=f"adjust:{op_id}")
    return acc


async def history(db, user_id: str, limit: int = 200) -> list:
    return await db.loyalty_transactions.find({"user_id": user_id}, TX_HIDDEN).sort("at", -1).to_list(limit)
