# Livraisons: the client's name and phone shown with each shipment and pickup, and found by the search
import asyncio

from fastapi.testclient import TestClient

try:
    from backend import server
    from backend.tests.test_users_admin import DB, SUPER
except ModuleNotFoundError:
    import server
    from tests.test_users_admin import DB, SUPER


def test_shipments_and_pickups_show_the_client(monkeypatch):
    db = DB()
    run = asyncio.run
    run(db.orders.insert_one({"id": "o1", "number": "WM-1", "email": "sami@x.tn", "customer": {
        "full_name": "Sami Ben Ali", "phone": "+216 20 123 456", "gouvernorat": "Ariana", "delegation": "La Soukra", "locality": "Chotrana"}}))
    run(db.orders.insert_one({"id": "o2", "number": "WM-2", "customer": {"full_name": "Amel", "phone": "98000111", "city": "Sfax"}}))
    for sid, oid, n in (("s1", "o1", "WM-1"), ("s2", "o2", "WM-2"), ("s3", "gone", "WM-3")):
        run(db.shipments.insert_one({"id": sid, "order_id": oid, "order_number": n, "status": "sent", "created_at": sid}))
    run(db.pickups.insert_one({"id": "p1", "pickup_id": "123", "shipment_ids": ["s2", "s1"], "order_numbers": ["WM-2", "WM-1"],
                               "barcodes": ["B2", "B1"], "created_at": "t"}))
    monkeypatch.setattr(server, "db", db)
    server.app.dependency_overrides[server.current_member] = lambda: SUPER
    try:
        api = TestClient(server.app)
        items = {s["id"]: s for s in api.get("/api/admin/shipments").json()["items"]}
        assert items["s1"]["customer"] == {"name": "Sami Ben Ali", "phone": "+216 20 123 456", "email": "sami@x.tn",
                                           "city": "Chotrana, La Soukra, Ariana"}
        assert items["s2"]["customer"]["city"] == "Sfax" and items["s3"]["customer"] is None  # order deleted
        for q in ("sami", "20123456", "20 123", "WM-2"):
            found = [s["id"] for s in api.get("/api/admin/shipments", params={"q": q}).json()["items"]]
            assert found == (["s2"] if q == "WM-2" else ["s1"]), q
        assert api.get("/api/admin/shipments/s1").json()["customer"]["name"] == "Sami Ben Ali"
        p = api.get("/api/admin/pickups").json()["items"][0]
        assert [c["name"] for c in p["customers"]] == ["Amel", "Sami Ben Ali"]
    finally:
        server.app.dependency_overrides.clear()
