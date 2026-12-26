"""API tests on a real MongoDB (its own database, dropped at the end): TEST_MONGO_URL=mongodb://127.0.0.1:27017 pytest"""
import os
import uuid

import pytest
from fastapi.testclient import TestClient
from motor.motor_asyncio import AsyncIOMotorClient

try:
    from backend import server
except ModuleNotFoundError:
    import server

ADMIN = {"user_id": "a1", "email": "admin@x.tn", "role": "admin"}
BOSS = {"user_id": "s1", "email": "boss@x.tn", "role": "superadmin"}
PREP = {"user_id": "e1", "email": "prep@x.tn", "role": "preparateur"}
CLIENT = {"user_id": "u1", "email": "c@x.tn", "role": "member"}
CLIENT2 = {"user_id": "u2", "email": "d@x.tn", "role": "member"}
CUSTOMER = {"full_name": "Hela", "phone": "22333444", "city": "Tunis", "address": "5 rue X"}


def ok(r, code=200):
    assert r.status_code == code, r.text
    return r.json()


class Api:
    """The test client, plus the actions most tests start with."""

    def __init__(self, http, actor):
        self.http, self.actor = http, actor

    def as_(self, who):
        self.actor["who"] = who
        return self

    def __getattr__(self, name):
        return getattr(self.http, name)

    def run(self, fn, *args):
        return self.http.portal.call(fn, *args)

    def product(self, name="Sac", **kw):
        return ok(self.post("/api/admin/products", json={"name": name, "category": "mode", "price": 100, "stock": 5, **kw}))

    def stock(self, pid):
        return ok(self.get(f"/api/admin/products/{pid}"))["stock"]

    def order(self, *items, **customer):
        """items: (product_id, qty). Confirmed at once."""
        return ok(self.post("/api/admin/orders", json={"items": [{"product_id": p, "qty": q} for p, q in items], "confirm": True,
                                                       "notify": False, "customer": {**CUSTOMER, **customer}}), 201)

    def status(self, o, status, code=200):
        return ok(self.patch(f"/api/admin/orders/{o['id']}/status", json={"status": status, "notify": False}), code)

    def returns(self, o, *lines, code=200):
        """lines: (index, qty, damaged)"""
        return ok(self.post(f"/api/admin/orders/{o['id']}/returns",
                            json={"items": [{"index": i, "qty": q, "damaged": d} for i, q, d in lines]}), code)


@pytest.fixture
def api(monkeypatch):
    url = os.environ.get("TEST_MONGO_URL")
    if not url:
        pytest.skip("TEST_MONGO_URL not set")
    client = AsyncIOMotorClient(url, serverSelectionTimeoutMS=5000)
    name = f"wm_test_{uuid.uuid4().hex[:10]}"
    monkeypatch.setattr(server, "db", client[name])

    async def nothing(*_, **__):
        return []
    monkeypatch.setattr(server, "seed_products", nothing)
    monkeypatch.setattr(server, "run_notifications", nothing)
    monkeypatch.setattr(server.rate_limit, "SENSITIVE_PER_MINUTE", 10000)
    monkeypatch.setattr(server.rate_limit, "STAFF_PER_MINUTE", 10000)
    actor = {"who": ADMIN}
    server.app.dependency_overrides[server.current_member] = lambda: actor["who"]
    try:
        with TestClient(server.app) as c:
            c.portal.call(server.ensure_indexes)
            yield Api(c, actor)
            c.portal.call(client.drop_database, name)
    finally:
        server.app.dependency_overrides.clear()
        client.close()
