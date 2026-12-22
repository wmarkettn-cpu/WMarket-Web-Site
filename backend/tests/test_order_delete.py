# Order deletion by a super admin, with its dependencies (stock, loyalty, review, notifications, shipments)
import copy

from fastapi.testclient import TestClient

try:
    from backend import server
    from backend.tests.test_loyalty import Collection, FakeDB, _match, run
except ModuleNotFoundError:
    import server
    from tests.test_loyalty import Collection, FakeDB, _match, run


class Res:
    def __init__(self, n):
        self.deleted_count = n


class Coll(Collection):
    """The loyalty stand-in, plus what deleting an order needs."""

    @staticmethod
    def _apply(doc, update, inserting=False):
        Collection._apply(doc, update, inserting)
        for path in update.get("$unset", {}):
            *parents, last = path.split(".")
            for part in parents:
                doc = doc.get(part, {})
            doc.pop(last, None)

    async def count_documents(self, flt):
        return sum(1 for d in self.docs if _match(d, flt))

    async def delete_many(self, flt):
        before = len(self.docs)
        self.docs = [d for d in self.docs if not _match(d, flt)]
        return Res(before - len(self.docs))

    async def find_one_and_delete(self, flt, projection=None):
        d = next((d for d in self.docs if _match(d, flt)), None)
        if d is not None:
            self.docs.remove(d)
        return copy.deepcopy(d)


class DB(FakeDB):
    def __init__(self):
        super().__init__()
        for name in ("loyalty_accounts", "loyalty_transactions", "settings", "products", "orders"):
            old = getattr(self, name)
            new = Coll(unique=old.unique)
            setattr(self, name, new)
        for name in ("order_reviews", "notifications", "shipments", "admin_audit", "users"):
            setattr(self, name, Coll())


CLIENT = {"user_id": "u1", "email": "c@x.tn", "name": "Sami", "role": "member"}
ADMIN = {"user_id": "a1", "email": "admin@x.tn", "role": "admin"}
SUPER = {"user_id": "s1", "email": "boss@x.tn", "role": "superadmin"}
BODY = {"items": [{"product_id": "p1", "qty": 2}], "loyalty_tier": "t100",
        "customer": {"full_name": "Sami Ben Ali", "phone": "20000000", "city": "Tunis", "address": "12 rue X"}}


def setup(monkeypatch):
    db = DB()
    run(db.products.insert_one({"id": "p1", "name": "Sac", "category": "mode", "price": 150.0, "stock": 10,
                                "images": ["a.jpg"], "status": "active", "created_at": "2026-01-01"}))
    monkeypatch.setattr(server, "db", db)

    async def nothing(*_, **__):
        return []
    monkeypatch.setattr(server, "run_notifications", nothing)
    monkeypatch.setattr(server, "ask_for_review", nothing)
    actor = {"who": CLIENT}
    server.app.dependency_overrides[server.current_member] = lambda: actor["who"]
    return db, actor, TestClient(server.app)


def delete(api, oid, **body):
    return api.request("DELETE", f"/api/admin/orders/{oid}", json={"reason": "Commande de test", **body})


def test_delete_order_undoes_everything(monkeypatch):
    db, actor, api = setup(monkeypatch)
    try:
        api.get("/api/loyalty/me")  # creates the account (50 welcome points)
        actor["who"] = SUPER
        api.post("/api/admin/loyalty/accounts/u1/adjust", json={"points": 450, "reason": "Geste", "op_id": "op-12345678"})
        actor["who"] = CLIENT
        assert api.get("/api/loyalty/me").json()["balance"] == 500
        o = api.post("/api/orders", json=BODY).json()  # 100 points used
        actor["who"] = SUPER
        for status in ("confirmee", "expediee", "livree"):  # stock taken, 295 points earned
            assert api.patch(f"/api/admin/orders/{o['id']}/status", json={"status": status, "notify": False}).status_code == 200
        assert run(db.products.find_one({"id": "p1"}))["stock"] == 8
        run(db.order_reviews.insert_one({"id": "r1", "order_id": o["id"], "user_id": "u1", "rating": 5}))
        run(db.notifications.insert_one({"id": "n1", "order_id": o["id"], "user_id": "u1"}))
        run(db.shipments.insert_one({"id": "sh1", "order_id": o["id"], "status": "cancelled", "barcode": "B1"}))

        actor["who"] = ADMIN
        assert api.get(f"/api/admin/orders/{o['id']}/delete-preview").status_code == 403
        assert delete(api, o["id"]).status_code == 403

        actor["who"] = SUPER
        p = api.get(f"/api/admin/orders/{o['id']}/delete-preview").json()
        assert p["stock_units"] == 2 and p["loyalty_redeemed"] == 100 and p["loyalty_earned"] > 0
        assert p["reviews"] == 1 and p["notifications"] == 1 and p["shipments"] == 1 and p["live_shipments"] == []
        assert delete(api, o["id"], reason="x").status_code == 422  # reason required
        r = delete(api, o["id"])
        assert r.status_code == 200, r.text
        d = r.json()
        assert d["restocked_units"] == 2 and d["deleted"]["reviews"] == 1 and d["deleted"]["shipments"] == 1
        assert d["deleted"]["loyalty_transactions"] >= 2 and not d["warnings"]

        assert run(db.orders.find_one({"id": o["id"]})) is None
        assert run(db.products.find_one({"id": "p1"}))["stock"] == 10
        acc = run(db.loyalty_accounts.find_one({"user_id": "u1"}))
        assert acc["balance"] == 500 and acc["used_total"] == 0 and o["id"] not in acc.get("orders", {})
        assert not run(db.loyalty_transactions.count_documents({"order_id": o["id"]}))
        assert not run(db.notifications.count_documents({})) and not run(db.order_reviews.count_documents({}))
        log = run(db.admin_audit.find_one({"action": "order.delete"}))
        assert log["actor_id"] == "s1" and log["target_id"] == "u1" and log["details"]["number"] == o["number"]
        assert delete(api, o["id"]).status_code == 404
    finally:
        server.app.dependency_overrides.clear()


def test_live_shipment_needs_force_and_pending_order_has_no_stock(monkeypatch):
    db, actor, api = setup(monkeypatch)
    try:
        o = api.post("/api/orders", json={**BODY, "loyalty_tier": None}).json()
        run(db.shipments.insert_one({"id": "sh1", "order_id": o["id"], "active_order_id": o["id"], "status": "sent", "barcode": "B9"}))
        actor["who"] = SUPER
        r = delete(api, o["id"])
        assert r.status_code == 409 and "B9" in r.json()["detail"]
        assert run(db.orders.find_one({"id": o["id"]}))  # nothing deleted
        d = delete(api, o["id"], force=True).json()
        assert d["restocked_units"] == 0 and d["deleted"]["shipments"] == 1  # pending: stock was never taken
        assert run(db.products.find_one({"id": "p1"}))["stock"] == 10
    finally:
        server.app.dependency_overrides.clear()
