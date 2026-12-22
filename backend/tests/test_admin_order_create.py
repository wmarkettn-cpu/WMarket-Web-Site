# An order entered by the admin for a client who has no account (phone, WhatsApp, shop counter)
try:
    from backend import server
    from backend.tests.test_loyalty import run
    from backend.tests.test_order_delete import ADMIN, CLIENT, setup
except ModuleNotFoundError:
    import server
    from tests.test_loyalty import run
    from tests.test_order_delete import ADMIN, CLIENT, setup

REAL_ASK_FOR_REVIEW = server.ask_for_review
BODY = {"items": [{"product_id": "p1", "qty": 2}],
        "customer": {"full_name": "Hela Trabelsi", "phone": "22 333 444", "city": "Tunis", "address": "5 rue de Marseille"}}


def test_admin_creates_order_for_client_without_account(monkeypatch):
    db, actor, api = setup(monkeypatch)
    try:
        assert api.post("/api/admin/orders", json=BODY).status_code == 403  # a client cannot use it
        actor["who"] = ADMIN
        r = api.post("/api/admin/orders", json={**BODY, "email": "Hela@Mail.tn", "admin_note": "Appel du 22/12"})
        assert r.status_code == 201, r.text
        o = r.json()
        assert o["user_id"] is None and o["source"] == "admin" and o["created_by"] == "admin@x.tn"
        assert o["email"] == "hela@mail.tn" and o["admin_note"] == "Appel du 22/12"
        assert o["status"] == "en_attente" and o["stock_taken"] is False and o["loyalty"] is None
        assert o["subtotal"] == 300.0 and o["total"] == o["subtotal"] + o["delivery_fee"]  # server prices
        assert o["number"].startswith("WM-") and o["history"][0]["by"] == "admin@x.tn"
        assert run(db.products.find_one({"id": "p1"}))["stock"] == 10  # pending: stock not taken yet
        assert not run(db.loyalty_accounts.count_documents({}))  # no loyalty account created
        log = run(db.admin_audit.find_one({"action": "order.create"}))
        assert log and log["details"]["number"] == o["number"]
        assert run(db.orders.find_one({"id": o["id"]}))["customer"]["full_name"] == "Hela Trabelsi"

        # The usual flow works: confirmed, delivered (no points, no review request since nobody owns it)
        for status in ("confirmee", "expediee", "livree"):
            assert api.patch(f"/api/admin/orders/{o['id']}/status", json={"status": status, "notify": False}).status_code == 200
        assert run(db.products.find_one({"id": "p1"}))["stock"] == 8
        assert not run(db.loyalty_accounts.count_documents({}))
        run(REAL_ASK_FOR_REVIEW(run(db.orders.find_one({"id": o["id"]}))))
        assert not run(db.notifications.count_documents({}))

        actor["who"] = CLIENT  # it shows in no client space
        assert all(x["id"] != o["id"] for x in api.get("/api/orders/me").json())
    finally:
        server.app.dependency_overrides.clear()


def test_admin_order_confirmed_at_once_takes_stock_and_checks_it(monkeypatch):
    db, actor, api = setup(monkeypatch)
    actor["who"] = ADMIN
    try:
        o = api.post("/api/admin/orders", json={**BODY, "confirm": True}).json()
        assert o["status"] == "confirmee" and o["stock_taken"] is True
        assert [h["status"] for h in o["history"]] == ["en_attente", "confirmee"]
        assert run(db.products.find_one({"id": "p1"}))["stock"] == 8
        r = api.post("/api/admin/orders", json={**BODY, "items": [{"product_id": "p1", "qty": 9}], "confirm": True})
        assert r.status_code == 400 and "Stock insuffisant" in r.json()["detail"]
        assert run(db.orders.count_documents({})) == 1
        assert api.post("/api/admin/orders", json={**BODY, "email": "pas-un-email"}).status_code == 422
        assert api.post("/api/admin/orders", json={**BODY, "items": []}).status_code == 422
        assert api.post("/api/admin/orders", json={**BODY, "items": [{"product_id": "nope", "qty": 1}]}).status_code == 400
    finally:
        server.app.dependency_overrides.clear()
