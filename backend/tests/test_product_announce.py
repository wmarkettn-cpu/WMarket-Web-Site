# Product announcement (product form → notification to every client): once per client and product,
# removed when the product leaves the shop
from pymongo.errors import BulkWriteError, DuplicateKeyError

try:
    from backend import notifications
except ModuleNotFoundError:
    import notifications

from test_loyalty import Collection, _match, run


class Notifications(Collection):
    """Unique (user_id, type, order_id), as the real index."""

    async def insert_many(self, docs, ordered=True):
        inserted = 0
        for d in docs:
            key = (d["user_id"], d["type"], d["order_id"])
            if any((n["user_id"], n["type"], n["order_id"]) == key for n in self.docs):
                if ordered:
                    break
                continue
            self.docs.append(dict(d))
            inserted += 1
        if inserted < len(docs):
            raise BulkWriteError({"nInserted": inserted, "writeErrors": [{"code": 11000}]})

    async def delete_many(self, flt):
        self.docs = [d for d in self.docs if not _match(d, flt)]


class FakeDB:
    def __init__(self, *products):
        self.notifications = Notifications()
        self.products = Collection()
        self.products.docs = [dict(p) for p in products]


PRODUCT = {"id": "p1", "name": "Montre Sport", "images": ["/img/a.jpg", "/img/b.jpg"], "status": "active"}


def test_every_client_told_once_per_product():
    db = FakeDB(PRODUCT)
    assert run(notifications.announce_product(db, PRODUCT, ["u1", "u2"])) == 2
    n = db.notifications.docs[0]
    assert n["type"] == notifications.NEW_PRODUCT and n["link"] == "/produit/p1" and n["image"] == "/img/a.jpg"
    assert "Montre Sport" in n["message"] and n["read_at"] is None
    # Sent again: only the client who signed up since is told
    assert run(notifications.announce_product(db, PRODUCT, ["u1", "u2", "u3"])) == 1
    assert sorted(d["user_id"] for d in db.notifications.docs) == ["u1", "u2", "u3"]


def test_batches_cover_every_client(monkeypatch):
    monkeypatch.setattr(notifications, "ANNOUNCE_BATCH", 2)
    db = FakeDB(PRODUCT)
    assert run(notifications.announce_product(db, PRODUCT, [f"u{i}" for i in range(5)])) == 5


def test_key_never_collides_with_a_review_request():
    db = FakeDB(PRODUCT)
    run(notifications.announce_product(db, PRODUCT, ["u1"]))
    assert db.notifications.docs[0]["order_id"] == "produit:p1"


def test_announcement_removed_when_product_no_longer_on_sale():
    db = FakeDB(PRODUCT, {**PRODUCT, "id": "p2", "status": "archived"})
    run(notifications.announce_product(db, PRODUCT, ["u1"]))
    run(notifications.announce_product(db, {**PRODUCT, "id": "p2"}, ["u1"]))
    run(notifications.prune_product_announcements(db, "u1"))
    assert [d["product_id"] for d in db.notifications.docs] == ["p1"]


def test_unread_announcement_counted_until_read():
    n = notifications.new_product_doc("u1", PRODUCT, "2026-12-22T10:00:00+00:00")
    assert notifications.is_open(n)
    assert not notifications.is_open({**n, "read_at": "2026-12-22T11:00:00+00:00"})
