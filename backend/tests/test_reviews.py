# Avis et notation des commandes (EPIC 06): rules, then the flows on the in-memory MongoDB stand-in
import pytest
from pydantic import ValidationError

try:
    from backend import reviews, server
except ModuleNotFoundError:
    import reviews
    import server

from test_loyalty import Collection, _match, run


class FakeDB:
    def __init__(self, *orders):
        self.orders = Collection()
        self.orders.docs = [dict(o) for o in orders]
        self.order_reviews = Collection(unique=("id", "order_id"))


def order(status="livree", oid="o1", user="u1", name="Sami Ben Salah"):
    return {"id": oid, "number": f"WM-{oid}", "user_id": user, "email": "c@x.tn", "status": status,
            "customer": {"full_name": name}, "items": []}


# ---------- US-06.1: depositing a review ----------
def test_rating_required_whole_1_to_5_comment_optional():
    assert server.ReviewIn(order_id="o1", rating=5).comment is None
    for bad in (0, 6, 4.5, "5", None):
        with pytest.raises(ValidationError):
            server.ReviewIn(order_id="o1", rating=bad)
    with pytest.raises(ValidationError):
        server.ReviewIn(order_id="o1")
    with pytest.raises(ValidationError):
        server.ReviewIn(order_id="o1", rating=3, comment="x" * (reviews.MAX_COMMENT + 1))


def test_new_review_is_pending_with_public_signature():
    db = FakeDB(order())
    r = run(reviews.create_review(db, "u1", "o1", 4, "  Très bien,\r\n\n\n\nmerci  "))
    assert r["status"] == "pending" and r["rating"] == 4 and r["comment"] == "Très bien,\n\nmerci"
    stored = db.order_reviews.docs[0]
    assert stored["author"] == "Sami S." and stored["moderation"][0]["to"] == "pending"
    assert "email" not in r and "user_id" not in r  # the author's view hides internal fields


def test_only_delivered_orders():
    for status in ("en_attente", "confirmee", "expediee", "annulee"):
        db = FakeDB(order(status))
        with pytest.raises(reviews.ReviewError) as e:
            run(reviews.create_review(db, "u1", "o1", 5, None))
        assert e.value.status == 409


def test_only_own_orders():
    db = FakeDB(order(user="someone-else"))
    with pytest.raises(reviews.ReviewError) as e:
        run(reviews.create_review(db, "u1", "o1", 5, None))
    assert e.value.status == 404


def test_one_review_per_order():
    db = FakeDB(order())
    run(reviews.create_review(db, "u1", "o1", 5, None))
    with pytest.raises(reviews.ReviewError) as e:
        run(reviews.create_review(db, "u1", "o1", 1, "encore"))
    assert e.value.status == 409 and len(db.order_reviews.docs) == 1


def test_review_requested_once_per_delivered_order():
    db = FakeDB(order(), order("expediee", oid="o2"))
    assert run(reviews.request_review(db, order()))["review_request"]["at"]
    assert run(reviews.request_review(db, order())) is None  # already asked: no second e-mail
    assert run(reviews.request_review(db, order("expediee", oid="o2"))) is None


def test_author_name():
    assert reviews.author_name("  sami   ben salah ") == "sami S."
    assert reviews.author_name("Amira") == "Amira"
    assert reviews.author_name("") == "Client WMARKET"


# ---------- US-06.2: moderation ----------
def _pending(db):
    return run(reviews.create_review(db, "u1", "o1", 2, "Livraison lente"))["id"]


def test_approve_then_reject_history_kept():
    db = FakeDB(order())
    rid = _pending(db)
    a = run(reviews.moderate(db, rid, "approved", "admin@wmarket.tn"))
    assert a["status"] == "approved" and a["approved_at"]
    r = run(reviews.moderate(db, rid, "rejected", "admin@wmarket.tn", "Propos injurieux"))
    assert r["status"] == "rejected" and r["approved_at"] is None
    assert [(m["from"], m["to"]) for m in r["moderation"]] == [(None, "pending"), ("pending", "approved"), ("approved", "rejected")]
    assert r["moderation"][-1]["reason"] == "Propos injurieux" and r["moderation"][-1]["by"] == "admin@wmarket.tn"


def test_reject_needs_a_reason_and_decisions_are_validated():
    db = FakeDB(order())
    rid = _pending(db)
    for decision, reason, status in [("rejected", "", 400), ("pending", "", 400), ("nope", "", 400)]:
        with pytest.raises(reviews.ReviewError) as e:
            run(reviews.moderate(db, rid, decision, "admin", reason))
        assert e.value.status == status
    run(reviews.moderate(db, rid, "approved", "admin"))
    with pytest.raises(reviews.ReviewError) as e:  # same decision twice
        run(reviews.moderate(db, rid, "approved", "admin"))
    assert e.value.status == 409
    with pytest.raises(reviews.ReviewError) as e:
        run(reviews.moderate(db, "unknown", "approved", "admin"))
    assert e.value.status == 404
    with pytest.raises(ValidationError):  # an admin cannot put a review back to pending
        server.ModerationIn(decision="pending")


# ---------- US-06.3: public views ----------
def test_public_views_only_read_approved_reviews():
    assert reviews.public_filter() == {"status": "approved"}
    assert reviews.public_filter(4) == {"status": "approved", "rating": 4}
    hidden = {"email", "user_id", "order_id", "order_number", "moderation", "status"}
    assert not hidden & {k for k, v in reviews.PUBLIC_FIELDS.items() if v}


def test_stats_average_and_distribution():
    s = reviews.summarize({5: 3, 4: 1, 1: 1})
    assert s["count"] == 5 and s["average"] == 4.0
    assert [d["rating"] for d in s["distribution"]] == [5, 4, 3, 2, 1]
    assert s["distribution"][0] == {"rating": 5, "count": 3, "percent": 60}
    assert reviews.summarize({}) == {"count": 0, "average": 0.0, "distribution": [
        {"rating": r, "count": 0, "percent": 0} for r in (5, 4, 3, 2, 1)]}


# ---------- Through the API: request at delivery, POST /api/v1/reviews, moderation, public list ----------
def _project(doc, projection):
    if not projection or not any(v for k, v in projection.items() if k != "_id"):
        return {k: v for k, v in doc.items() if not (projection or {}).get(k, 1) == 0}
    return {k: v for k, v in doc.items() if projection.get(k)}


class QueryCursor:
    def __init__(self, docs):
        self.docs = docs

    def sort(self, key, direction):
        self.docs.sort(key=lambda d: d.get(key), reverse=direction < 0)
        return self

    def skip(self, n):
        self.docs = self.docs[n:]
        return self

    def limit(self, n):
        self.docs = self.docs[:n]
        return self

    async def to_list(self, n):
        return self.docs[:n]


class QueryCollection(Collection):
    def find(self, flt, projection=None):
        return QueryCursor([_project(d, projection) for d in super().find(flt).docs])

    async def find_one(self, flt, projection=None):
        d = await super().find_one(flt)
        return _project(d, projection) if d else None

    async def update_many(self, flt, update):
        for d in self.docs:
            if _match(d, flt):
                self._apply(d, update)

    async def delete_many(self, flt):
        self.docs = [d for d in self.docs if not _match(d, flt)]

    async def count_documents(self, flt):
        return len(super().find(flt).docs)

    def aggregate(self, pipeline):
        match = next((s["$match"] for s in pipeline if "$match" in s), {})
        field = next(s["$group"]["_id"] for s in pipeline if "$group" in s).lstrip("$")
        groups = {}
        for d in super().find(match).docs:
            groups[d.get(field)] = groups.get(d.get(field), 0) + 1

        async def gen():
            for k, n in groups.items():
                yield {"_id": k, "n": n}
        return gen()


def test_review_flow_through_the_api(monkeypatch):
    from fastapi.testclient import TestClient
    db = FakeDB(order("expediee"), order("livree", oid="o2", user="u2", name="Amira K"))
    db.order_reviews = QueryCollection(unique=("id", "order_id"))
    db.notifications = QueryCollection(unique=("id",))
    db.admin_audit = QueryCollection(unique=("id",))
    monkeypatch.setattr(server, "db", db)
    asked = []

    async def capture(fn, *args):
        asked.append(fn.__name__)
        return []
    monkeypatch.setattr(server, "run_notifications", capture)
    monkeypatch.setattr(server.notify, "email_enabled", lambda: True)

    async def no_loyalty(*_, **__):
        return None
    monkeypatch.setattr(server, "sync_loyalty", no_loyalty)
    user = {"user_id": "u1", "email": "c@x.tn", "name": "Sami", "role": "member"}
    server.app.dependency_overrides[server.current_member] = lambda: user
    for guard in (server.orders_only, server.reviews_only):
        server.app.dependency_overrides[guard] = lambda: {**user, "email": "boss@x.tn", "role": "admin"}
    try:
        api = TestClient(server.app)
        assert api.post("/api/v1/reviews", json={"order_id": "o1", "rating": 5}).status_code == 409  # not delivered
        assert api.post("/api/v1/reviews", json={"order_id": "o2", "rating": 5}).status_code == 404  # not theirs
        assert api.patch("/api/admin/orders/o1/status", json={"status": "livree", "notify": False}).status_code == 200
        assert asked == ["notify_review_request"]  # asked once the order is delivered…
        api.patch("/api/admin/orders/o1/status", json={"status": "expediee", "notify": False})
        api.patch("/api/admin/orders/o1/status", json={"status": "livree", "notify": False})
        assert asked == ["notify_review_request"]  # …and only once per order
        inbox = api.get("/api/v1/notifications").json()  # site notification, also once per order
        assert inbox["unread"] == 1 and len(inbox["items"]) == 1
        n = inbox["items"][0]
        assert n["type"] == "review_request" and n["link"] == "/compte?avis=o1" and "user_id" not in n

        r = api.post("/api/v1/reviews", json={"order_id": "o1", "rating": 4, "comment": "Rapide"})
        assert r.status_code == 201 and r.json()["status"] == "pending"
        assert api.post("/api/v1/reviews", json={"order_id": "o1", "rating": 1}).status_code == 409
        assert api.post("/api/v1/reviews", json={"order_id": "o1", "rating": 7}).status_code == 422
        rid = r.json()["id"]
        inbox = api.get("/api/v1/notifications").json()  # reviewing closes the request
        assert inbox["unread"] == 0 and inbox["items"][0]["done_at"]
        pub = api.get("/api/v1/reviews").json()
        assert pub["items"] == [] and pub["stats"]["count"] == 0  # pending: never public
        assert api.get("/api/v1/reviews/me").json()[0]["status"] == "pending"

        assert api.patch(f"/api/v1/admin/reviews/{rid}/moderation", json={"decision": "rejected"}).status_code == 400
        assert api.patch(f"/api/v1/admin/reviews/{rid}/moderation", json={"decision": "approved"}).json()["status"] == "approved"
        pub = api.get("/api/v1/reviews").json()
        assert pub["stats"]["average"] == 4.0 and pub["items"][0]["author"] == "Sami S."
        assert set(pub["items"][0]) == {"id", "rating", "comment", "author", "created_at", "approved_at"}
        assert api.get("/api/v1/reviews", params={"rating": 5}).json()["items"] == []
        assert api.get("/api/v1/reviews", params={"rating": 4}).json()["total"] == 1

        api.patch(f"/api/v1/admin/reviews/{rid}/moderation", json={"decision": "rejected", "reason": "Hors sujet"})
        assert api.get("/api/v1/reviews").json()["total"] == 0
        queue = api.get("/api/v1/admin/reviews").json()
        assert queue["counts"] == {"pending": 0, "approved": 0, "rejected": 1}
        assert [m["to"] for m in queue["items"][0]["moderation"]] == ["pending", "approved", "rejected"]
    finally:
        server.app.dependency_overrides.clear()


def test_notifications_read_and_backfill():
    from notifications import add_review_request, backfill_review_requests, close_review_request, inbox, mark_read
    db = FakeDB({**order(), "review_request": {"at": "x"}}, {**order(oid="o2"), "review_request": {"at": "x"}}, order(oid="o3"))
    db.order_reviews = QueryCollection(unique=("id", "order_id"))
    db.notifications = QueryCollection(unique=("id",))
    run(db.order_reviews.insert_one({"id": "r", "order_id": "o2", "user_id": "u1"}))
    run(backfill_review_requests(db, "u1"))  # o1 asked and not reviewed; o2 reviewed; o3 never asked
    assert [n["order_id"] for n in db.notifications.docs] == ["o1"]
    assert run(add_review_request(db, order())) is False and len(db.notifications.docs) == 1
    assert run(inbox(db, "other"))["unread"] == 0  # a client only sees their own notifications
    run(mark_read(db, "other"))
    assert run(inbox(db, "u1"))["unread"] == 1
    run(mark_read(db, "u1", db.notifications.docs[0]["id"]))
    run(mark_read(db, "u1"))
    box = run(inbox(db, "u1"))  # read, but no review yet: still shown and counted
    assert box["unread"] == 1 and box["items"][0]["open"] is True
    run(close_review_request(db, "u1", "o1"))
    box = run(inbox(db, "u1"))
    assert box["unread"] == 0 and box["items"][0]["open"] is False


def test_review_request_removed_when_order_deleted_or_no_longer_delivered():
    from notifications import add_review_request, inbox, prune_review_requests
    db = FakeDB(order(), order(oid="o2"), order(oid="o3"))
    db.notifications = QueryCollection(unique=("id",))
    for oid in ("o1", "o2", "o3"):
        run(add_review_request(db, order(oid=oid)))
    db.orders.docs = [o for o in db.orders.docs if o["id"] != "o1"]  # deleted
    db.orders.docs[0]["status"] = "annulee"  # o2 cancelled after delivery
    run(prune_review_requests(db, "u1"))
    box = run(inbox(db, "u1"))
    assert [n["order_id"] for n in box["items"]] == ["o3"] and box["unread"] == 1
