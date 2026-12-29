"""Client notifications shown on the site (bell in the header), independent of e-mail.

Types:
- `review_request`, created when an order is delivered and closed when the client reviews it. It stays
  shown and counted until then: reading it does not dismiss it, only the review does.
- `new_product`, sent by the shop from the product form to every client to announce a product. It is
  counted until read, and removed once the product is no longer on sale.
- `offer`, the shop's answer to a quote request (preorders.py). One per request: a new offer makes it unread again.
- `credit`, the news of a client credit (credits.py). One per credit, and one per client for all their
  credits together: the latest news replaces the one before.

A notification is keyed by (user_id, type, order_id), unique: a review request is created once per order,
a product announcement once per product and client (its key `order_id` is « produit:<product id> »),
whatever the number of calls.
"""
import uuid
from datetime import datetime, timezone

from pymongo.errors import BulkWriteError, DuplicateKeyError

REVIEW_REQUEST = "review_request"
NEW_PRODUCT = "new_product"
CREDIT = "credit"
OFFER = "offer"
ANNOUNCE_BATCH = 500
HIDDEN = {"_id": 0, "user_id": 0}
MAX_LISTED = 30


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def review_request_doc(order: dict) -> dict:
    number = order.get("number", "")
    return {"id": str(uuid.uuid4()), "type": REVIEW_REQUEST, "order_id": order["id"], "order_number": number,
            "title": f"Ta commande {number} est livrée",
            "message": "Comment s'est-elle passée ? Note-la de 1 à 5 étoiles et laisse un commentaire si tu veux.",
            "link": f"/compte?avis={order['id']}", "created_at": now_iso(), "read_at": None, "done_at": None}


async def add_review_request(db, order: dict) -> bool:
    """Creates the « rate your order » notification of a delivered order, once. True if created now."""
    doc = review_request_doc(order)
    key = {"user_id": order["user_id"], "type": REVIEW_REQUEST, "order_id": order["id"]}
    try:
        res = await db.notifications.update_one(key, {"$setOnInsert": {**key, **doc}}, upsert=True)
    except DuplicateKeyError:  # created by a concurrent call
        return False
    return bool(res.upserted_id)


async def close_review_request(db, user_id: str, order_id: str) -> None:
    """The client reviewed the order: the request is read and done (it leaves the unread count)."""
    at = now_iso()
    await db.notifications.update_one(
        {"user_id": user_id, "type": REVIEW_REQUEST, "order_id": order_id, "done_at": None},
        {"$set": {"done_at": at, "read_at": at}})


async def backfill_review_requests(db, user_id: str) -> None:
    """Orders already marked « review requested » before notifications existed, still without a review."""
    asked = await db.orders.find({"user_id": user_id, "status": "livree", "review_request.at": {"$exists": True}},
                                 {"_id": 0, "id": 1, "number": 1, "user_id": 1}).to_list(200)
    if not asked:
        return
    reviewed = {r["order_id"] for r in await db.order_reviews.find(
        {"user_id": user_id, "order_id": {"$in": [o["id"] for o in asked]}}, {"_id": 0, "order_id": 1}).to_list(200)}
    for o in asked:
        if o["id"] not in reviewed:
            await add_review_request(db, o)


async def prune_review_requests(db, user_id: str) -> None:
    """Removes open review requests whose order no longer exists or is no longer delivered (deleted,
    cancelled, set back). If the order is delivered again, backfill_review_requests recreates it."""
    open_requests = await db.notifications.find({"user_id": user_id, "type": REVIEW_REQUEST, "done_at": None},
                                                {"_id": 0, "id": 1, "order_id": 1}).to_list(500)
    if not open_requests:
        return
    delivered = {o["id"] for o in await db.orders.find(
        {"user_id": user_id, "status": "livree", "id": {"$in": [n["order_id"] for n in open_requests]}},
        {"_id": 0, "id": 1}).to_list(500)}
    stale = [n["id"] for n in open_requests if n["order_id"] not in delivered]
    if stale:
        await db.notifications.delete_many({"user_id": user_id, "id": {"$in": stale}})


async def add_credit(db, credit: dict, news: dict) -> None:
    await _credit_news(db, credit["user_id"], f"credit:{credit['id']}", credit["number"], news)


async def add_credit_client(db, client: dict, news: dict) -> None:
    """News about all the credits of a client: one per client, apart from those of each credit."""
    await _credit_news(db, client["user_id"], f"credit-client:{client['id']}", "", news)


async def _credit_news(db, user_id: str, about: str, number: str, news: dict) -> None:
    key = {"user_id": user_id, "type": CREDIT, "order_id": about}
    await db.notifications.update_one(key, {
        "$set": {"title": news["title"], "message": news["text"][:300], "order_number": number, "link": "/compte?tab=credits",
                 "created_at": now_iso(), "read_at": None, "done_at": None},
        "$setOnInsert": {"id": str(uuid.uuid4())}}, upsert=True)


def offer_key(preorder: dict) -> dict:
    return {"user_id": preorder["user_id"], "type": OFFER, "order_id": f"devis:{preorder['id']}"}


async def add_offer(db, preorder: dict) -> None:
    key, eta = offer_key(preorder), "/".join(reversed(preorder["offer"]["eta"].split("-")))
    await db.notifications.update_one(key, {
        "$set": {"title": f"Offre reçue pour ta demande {preorder['number']}", "order_number": preorder["number"],
                 "message": f"Total {preorder['offer']['total']:g} DT, réception estimée le {eta}. Accepte-la ou refuse-la.",
                 "link": "/compte?tab=precommandes", "created_at": now_iso(), "read_at": None, "done_at": None},
        "$setOnInsert": {"id": str(uuid.uuid4())}}, upsert=True)


async def close_offer(db, preorder: dict) -> None:
    """Answered, cancelled or taken back by the shop: nothing left to answer."""
    await db.notifications.delete_one(offer_key(preorder))


def product_key(product_id: str) -> str:
    return f"produit:{product_id}"


def new_product_doc(user_id: str, product: dict, at: str) -> dict:
    name = product.get("name", "")
    return {"id": str(uuid.uuid4()), "user_id": user_id, "type": NEW_PRODUCT, "order_id": product_key(product["id"]),
            "product_id": product["id"], "image": (product.get("images") or [""])[0],
            "title": "Nouveau sur WMARKET", "message": f"Découvre {name}, il vient d'arriver dans la boutique."[:300],
            "link": f"/produit/{product['id']}", "created_at": at, "read_at": None, "done_at": None}


async def announce_product(db, product: dict, user_ids: list) -> int:
    """Announces a product to these clients, once per client: those already told are skipped. Returns how
    many were told now. Written in batches, unordered, so a duplicate never stops the others."""
    at, sent = now_iso(), 0
    for i in range(0, len(user_ids), ANNOUNCE_BATCH):
        docs = [new_product_doc(uid, product, at) for uid in user_ids[i:i + ANNOUNCE_BATCH]]
        try:
            await db.notifications.insert_many(docs, ordered=False)
            sent += len(docs)
        except BulkWriteError as exc:  # clients already told about this product
            sent += exc.details.get("nInserted", 0)
    return sent


async def prune_product_announcements(db, user_id: str) -> None:
    """Removes announcements of products no longer on sale (deleted, archived or deactivated)."""
    announced = await db.notifications.find({"user_id": user_id, "type": NEW_PRODUCT},
                                            {"_id": 0, "id": 1, "product_id": 1}).to_list(500)
    if not announced:
        return
    on_sale = {p["id"] for p in await db.products.find(
        {"id": {"$in": [n["product_id"] for n in announced]}, "status": {"$in": ["active", None]}, "is_deleted": {"$ne": True}},
        {"_id": 0, "id": 1}).to_list(500)}
    stale = [n["id"] for n in announced if n["product_id"] not in on_sale]
    if stale:
        await db.notifications.delete_many({"user_id": user_id, "id": {"$in": stale}})


async def inbox(db, user_id: str) -> dict:
    items = await db.notifications.find({"user_id": user_id}, HIDDEN).sort("created_at", -1).to_list(MAX_LISTED)
    for n in items:
        n["open"] = is_open(n)
    # Counted: every review request not yet answered (read or not), and other notifications not yet read
    unread = (await db.notifications.count_documents({"user_id": user_id, "type": REVIEW_REQUEST, "done_at": None})
              + await db.notifications.count_documents({"user_id": user_id, "type": {"$ne": REVIEW_REQUEST}, "read_at": None}))
    return {"items": items, "unread": unread}


def is_open(n: dict) -> bool:
    """Still needs the client: a review request until the review is posted, any other until it is read."""
    return not n.get("done_at") if n.get("type") == REVIEW_REQUEST else not n.get("read_at")


async def mark_read(db, user_id: str, notification_id: str = None) -> None:
    flt = {"user_id": user_id, "read_at": None, **({"id": notification_id} if notification_id else {})}
    await db.notifications.update_many(flt, {"$set": {"read_at": now_iso()}})
