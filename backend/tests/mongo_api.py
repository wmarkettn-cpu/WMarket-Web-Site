"""API tests on a real MongoDB: TEST_MONGO_URL=mongodb://127.0.0.1:27017 pytest

One database per test process, emptied after each test (creating the indexes takes seconds) and dropped at the end."""
import atexit
import os
import uuid

import pytest
from fastapi.testclient import TestClient
from motor.motor_asyncio import AsyncIOMotorClient
from pymongo import MongoClient

try:
    from backend import server
except ModuleNotFoundError:
    import server

NAME = f"wm_test_{uuid.uuid4().hex[:10]}"
_ready = []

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

    def parcel(self, o, code, at=None, **kw):
        """A parcel of this order, in this state at the carrier (2 delivered, 5 returned...)."""
        doc = {"id": uuid.uuid4().hex, "order_id": o["id"], "order_number": o["number"], "status": "sent", "state_code": code,
               "barcode": str(uuid.uuid4().int)[:12], "state_at": at or server.now_iso(), "created_at": server.now_iso(),
               "payload": {"Produit": {"prix": o["total"]}}, **kw}

        async def insert():
            await server.db.shipments.insert_one(dict(doc))
        self.run(insert)
        return doc

    def set(self, collection, flt, values):
        async def update():
            await server.db[collection].update_many(flt, {"$set": values})
        self.run(update)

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
    monkeypatch.setattr(server, "db", client[NAME])
    if not _ready:
        _ready.append(True)
        atexit.register(lambda: MongoClient(url, serverSelectionTimeoutMS=5000).drop_database(NAME))
    else:
        monkeypatch.setattr(server, "INDEXES", {})

    async def nothing(*_, **__):
        return []
    async def empty():
        for name in await client[NAME].list_collection_names():
            await client[NAME][name].delete_many({})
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
            c.portal.call(empty)
    finally:
        server.app.dependency_overrides.clear()
        client.close()
