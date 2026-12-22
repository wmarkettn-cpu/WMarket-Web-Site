# Loyalty managed from Admin > Utilisateurs: open an account, correct points (logged), never one's own points
from fastapi.testclient import TestClient

try:
    from backend import server
    from backend.tests.test_loyalty import run
    from backend.tests.test_order_delete import DB, ADMIN, SUPER
except ModuleNotFoundError:
    import server
    from tests.test_loyalty import run
    from tests.test_order_delete import DB, ADMIN, SUPER


def test_loyalty_from_user_management(monkeypatch):
    db = DB()
    run(db.users.insert_one({"user_id": "u1", "email": "sami@x.tn", "name": "Sami", "role": "member"}))
    monkeypatch.setattr(server, "db", db)
    actor = {"who": ADMIN}
    server.app.dependency_overrides[server.current_member] = lambda: actor["who"]
    try:
        api = TestClient(server.app)
        assert api.get("/api/admin/loyalty/accounts/u1").status_code == 404
        assert api.post("/api/admin/loyalty/accounts/nope").status_code == 404  # unknown user
        acc = api.post("/api/admin/loyalty/accounts/u1").json()
        assert acc["balance"] == 50 and acc["email"] == "sami@x.tn" and acc["card_number"].startswith("WMF-")
        assert api.post("/api/admin/loyalty/accounts/u1").status_code == 409  # already open

        adj = {"points": 120, "reason": "Geste commercial", "op_id": "op-aaaaaaaa"}
        assert api.post("/api/admin/loyalty/accounts/u1/adjust", json=adj).json()["balance"] == 170
        assert api.post("/api/admin/loyalty/accounts/u1/adjust", json=adj).json()["balance"] == 170  # same op: once
        r = api.post("/api/admin/loyalty/accounts/u1/adjust", json={**adj, "points": -500, "op_id": "op-bbbbbbbb"})
        assert r.status_code == 409  # never below 0

        actor["who"] = {**SUPER, "user_id": "u1"}  # a super admin on their own account
        r = api.post("/api/admin/loyalty/accounts/u1/adjust", json={**adj, "op_id": "op-cccccccc"})
        assert r.status_code == 400

        logs = [d for d in db.admin_audit.docs if d["target_id"] == "u1"]
        assert [d["action"] for d in logs] == ["loyalty.account_create", "loyalty.adjust"]
        assert logs[1]["details"] == {"points": 120, "reason": "Geste commercial", "balance_after": 170}
        assert logs[1]["actor_id"] == "a1"
    finally:
        server.app.dependency_overrides.clear()
