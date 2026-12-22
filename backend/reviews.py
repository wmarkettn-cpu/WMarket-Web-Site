"""Avis et notation des commandes (EPIC 06).

Rules
- A client reviews one of THEIR orders, only once it is delivered (« livree »), and only once per order
  (unique index on order_id). Rating 1 to 5 is required, the comment is optional.
- When an order becomes « livree », the client gets one review request for it (e-mail + prompt in /compte),
  sent once per order (compare-and-set on `order.review_request`).
- Every new review is « pending ». Only an administrator approves or rejects it, and every decision is
  kept in the review's `moderation` history (from, to, by, at, reason).
- Public views (list, average, statistics) only ever read approved reviews, through PUBLIC_FIELDS:
  no e-mail, user id, order id or moderation data ever leaves the server.
"""
import re
import uuid
from datetime import datetime, timezone
from typing import Optional

from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

STATUSES = ["pending", "approved", "rejected"]
DECISIONS = ["approved", "rejected"]
RATINGS = [1, 2, 3, 4, 5]
MAX_COMMENT = 1000
APPROVED = {"status": "approved"}
# What anyone may see of an approved review
PUBLIC_FIELDS = {"_id": 0, "id": 1, "rating": 1, "comment": 1, "author": 1, "created_at": 1, "approved_at": 1}
# What the author sees of their own reviews (status, but not the moderators or their reasons)
OWNER_FIELDS = {"_id": 0, "id": 1, "order_id": 1, "order_number": 1, "rating": 1, "comment": 1, "status": 1,
                "created_at": 1}
ADMIN_FIELDS = {"_id": 0}


class ReviewError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status, self.detail = status, detail


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------- Pure rules ----------
def author_name(full_name: str) -> str:
    """Public signature: first name and initial of the last name (« Sami B. »), never the full name."""
    parts = [p for p in re.split(r"\s+", (full_name or "").strip()) if p]
    if not parts:
        return "Client WMARKET"
    first = parts[0][:30]
    return f"{first} {parts[-1][0].upper()}." if len(parts) > 1 else first


def clean_comment(text: Optional[str]) -> str:
    """Trimmed comment, blank lines squeezed; empty when the client wrote nothing."""
    text = re.sub(r"[ \t]+", " ", (text or "").replace("\r\n", "\n")).strip()
    return re.sub(r"\n{3,}", "\n\n", text)[:MAX_COMMENT]


def can_review(order: dict) -> bool:
    return order.get("status") == "livree"


def summarize(counts: dict) -> dict:
    """Statistics of approved reviews from {rating: count}: total, average (1 decimal), distribution and %."""
    dist = {r: int(counts.get(r, 0) or 0) for r in RATINGS}
    total = sum(dist.values())
    average = round(sum(r * n for r, n in dist.items()) / total, 1) if total else 0.0
    return {"count": total, "average": average,
            "distribution": [{"rating": r, "count": dist[r], "percent": round(100 * dist[r] / total) if total else 0}
                             for r in sorted(RATINGS, reverse=True)]}


def public_filter(rating: Optional[int] = None) -> dict:
    """Query of the public views: approved reviews only, whatever filter is asked for."""
    return {**APPROVED, **({"rating": rating} if rating else {})}


def new_review(order: dict, rating: int, comment: Optional[str]) -> dict:
    created = now_iso()
    return {"id": str(uuid.uuid4()), "order_id": order["id"], "order_number": order.get("number", ""),
            "user_id": order["user_id"], "email": order.get("email", ""),
            "author": author_name((order.get("customer") or {}).get("full_name", "")),
            "rating": rating, "comment": clean_comment(comment), "status": "pending",
            "created_at": created, "updated_at": created, "approved_at": None,
            "moderation": [{"from": None, "to": "pending", "at": created, "by": "client", "reason": ""}]}


# ---------- Flows ----------
async def request_review(db, order: dict) -> Optional[dict]:
    """Marks the delivered order as « review requested », once. Returns the order if this call did it."""
    if not can_review(order):
        return None
    return await db.orders.find_one_and_update(
        {"id": order["id"], "status": "livree", "review_request": None},
        {"$set": {"review_request": {"at": now_iso()}}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)


async def create_review(db, user_id: str, order_id: str, rating: int, comment: Optional[str]) -> dict:
    if rating not in RATINGS:
        raise ReviewError(400, "La note doit être comprise entre 1 et 5")
    # A client only reviews their own orders: someone else's id answers 404
    order = await db.orders.find_one({"id": order_id, "user_id": user_id}, {"_id": 0})
    if not order:
        raise ReviewError(404, "Commande introuvable")
    if not can_review(order):
        raise ReviewError(409, "Tu pourras donner ton avis dès que la commande sera livrée")
    review = new_review(order, rating, comment)
    try:  # the unique index on order_id makes « one review per order » hold even for concurrent calls
        await db.order_reviews.insert_one(dict(review))
    except DuplicateKeyError:
        raise ReviewError(409, "Tu as déjà donné ton avis sur cette commande")
    return {k: review[k] for k in OWNER_FIELDS if k in review}


async def moderate(db, review_id: str, decision: str, by: str, reason: str = "") -> dict:
    if decision not in DECISIONS:
        raise ReviewError(400, "Décision invalide (approved ou rejected)")
    reason = (reason or "").strip()
    if decision == "rejected" and len(reason) < 3:
        raise ReviewError(400, "Indique le motif du rejet")
    current = await db.order_reviews.find_one({"id": review_id}, {"_id": 0})
    if not current:
        raise ReviewError(404, "Avis introuvable")
    if current["status"] == decision:
        raise ReviewError(409, "L'avis a déjà ce statut")
    at = now_iso()
    entry = {"from": current["status"], "to": decision, "at": at, "by": by, "reason": reason}
    changes = {"status": decision, "updated_at": at, "approved_at": at if decision == "approved" else None}
    # Compare-and-set on the status read above: two moderators at once cannot both write a decision
    doc = await db.order_reviews.find_one_and_update(
        {"id": review_id, "status": current["status"]}, {"$set": changes, "$push": {"moderation": entry}},
        projection=ADMIN_FIELDS, return_document=ReturnDocument.AFTER)
    if not doc:
        raise ReviewError(409, "L'avis a été modéré entre-temps, recharge la page")
    return doc


async def stats(db, status_filter: Optional[dict] = None) -> dict:
    counts = {d["_id"]: d["n"] async for d in db.order_reviews.aggregate(
        [{"$match": status_filter or APPROVED}, {"$group": {"_id": "$rating", "n": {"$sum": 1}}}])}
    return summarize(counts)
