# Programme de fidélité (EPIC 05): pure rules, then the account flows on an in-memory MongoDB stand-in
import asyncio
import copy

import pytest
from pydantic import ValidationError
from pymongo.errors import DuplicateKeyError

try:
    from backend import loyalty, server
except ModuleNotFoundError:
    import loyalty
    import server

MISSING = object()


def _get(doc, path):
    for part in path.split("."):
        if isinstance(doc, list) and part.isdigit() and int(part) < len(doc):
            doc = doc[int(part)]
        elif isinstance(doc, dict) and part in doc:
            doc = doc[part]
        else:
            return MISSING
    return doc


def _set(doc, path, value):
    *parents, last = path.split(".")
    for part in parents:
        doc = doc[int(part)] if isinstance(doc, list) else doc.setdefault(part, {})
    if isinstance(doc, list):
        doc[int(last)] = value
    else:
        doc[last] = value


def _match(doc, flt):
    for path, cond in flt.items():
        v = _get(doc, path)
        if isinstance(cond, dict) and any(k.startswith("$") for k in cond):
            for op, arg in cond.items():
                if op == "$in" and not any((v is MISSING and a is None) or v == a for a in arg):
                    return False
                if op == "$gte" and (v is MISSING or v < arg):
                    return False
                if op == "$exists" and (v is not MISSING) != arg:
                    return False
                if op == "$ne" and v == arg:
                    return False
        elif v != cond and not (cond is None and v is MISSING):
            return False
    return True


class Res:
    def __init__(self, upserted_id=None, matched_count=0):
        self.upserted_id, self.matched_count = upserted_id, matched_count


class Cursor:
    def __init__(self, docs):
        self.docs = docs

    def sort(self, key, direction):
        self.docs.sort(key=lambda d: d.get(key), reverse=direction < 0)
        return self

    async def to_list(self, n):
        return self.docs[:n]

    async def __aiter__(self):
        for d in self.docs:
            yield d


class Collection:
    def __init__(self, unique=()):
        self.docs, self.unique = [], unique

    def _check_unique(self, doc, ignore=None):
        for f in self.unique:
            if f in doc and any(d is not ignore and d.get(f) == doc[f] for d in self.docs):
                raise DuplicateKeyError(f"dup {f}")

    @staticmethod
    def _apply(doc, update, inserting=False):
        for path, v in update.get("$set", {}).items():
            _set(doc, path, copy.deepcopy(v))
        for path, v in update.get("$inc", {}).items():
            cur = _get(doc, path)
            _set(doc, path, (0 if cur is MISSING else cur) + v)
        for path, v in update.get("$push", {}).items():
            cur = _get(doc, path)
            _set(doc, path, ([] if cur is MISSING else cur) + (v["$each"] if isinstance(v, dict) and "$each" in v else [v]))
        if inserting:
            for path, v in update.get("$setOnInsert", {}).items():
                _set(doc, path, copy.deepcopy(v))

    async def find_one(self, flt, projection=None):
        d = next((d for d in self.docs if _match(d, flt)), None)
        return copy.deepcopy(d) if d else None

    def find(self, flt, projection=None):
        return Cursor([copy.deepcopy(d) for d in self.docs if _match(d, flt)])

    async def insert_one(self, doc):
        self._check_unique(doc)
        self.docs.append(copy.deepcopy(doc))

    async def insert_many(self, docs):
        for doc in docs:
            await self.insert_one(doc)

    async def update_one(self, flt, update, upsert=False):
        d = next((d for d in self.docs if _match(d, flt)), None)
        if d is None and upsert:
            new = {k: v for k, v in flt.items() if not isinstance(v, dict)}
            self._apply(new, update, inserting=True)
            self._check_unique(new)
            self.docs.append(new)
            return Res(upserted_id="new")
        if d is not None:
            self._apply(d, update)
        return Res(matched_count=int(d is not None))

    async def find_one_and_update(self, flt, update, projection=None, return_document=None):
        d = next((d for d in self.docs if _match(d, flt)), None)
        if d is None:
            return None
        self._apply(d, update)
        return copy.deepcopy(d)


class FakeDB:
    def __init__(self):
        self.loyalty_accounts = Collection(unique=("user_id", "card_number"))
        self.loyalty_transactions = Collection(unique=("key",))
        self.settings = Collection()
        self.products = Collection()
        self.orders = Collection()
        self.users = Collection()
        self.admin_audit = Collection()
        self.stock_moves = Collection()
        self.shipments = Collection()
        self.credits = Collection()


def run(coro):
    return asyncio.run(coro)


def item(price, qty, **kw):
    return {"product_id": "p", "name": "Article", "price": price, "qty": qty, **kw}


def order(status="en_attente", items=None, redeem=None, oid="o1"):
    return {"id": oid, "number": "WM-1", "user_id": "u1", "email": "c@x.tn", "customer": {"full_name": "Sami"},
            "status": status, "items": items or [item(120.5, 1), item(30, 2)], "loyalty": redeem}


async def balance(db):
    return (await db.loyalty_accounts.find_one({"user_id": "u1"}))["balance"]


# ---------- US-05.2: points rule ----------
def test_one_point_per_dt_rounded_down_delivery_excluded():
    assert loyalty.order_points({"items": [item(120.5, 1), item(30, 2)], "delivery_fee": 8}) == 180


def test_non_eligible_products_earn_nothing():
    assert loyalty.order_points({"items": [item(100, 1), item(50, 1, loyalty_eligible=False)]}) == 100


def test_points_discount_is_prorated():
    # 200 DT of articles, 10 DT points discount: 190 DT really paid
    assert loyalty.order_points({"items": [item(100, 2)], "loyalty": {"discount": 10}}) == 190


def test_returned_items_earn_nothing():
    assert loyalty.order_points({"items": [item(50, 3, returned_qty=2)]}) == 50


def test_points_only_once_delivered_and_used_points_given_back_on_cancel():
    used = {"points_used": 100, "discount": 5}
    assert loyalty.target_points(order("expediee", redeem=used)) == {"earned": 0, "redeemed": 100}
    assert loyalty.target_points(order("livree", redeem=used))["earned"] > 0
    assert loyalty.target_points(order("annulee", redeem=used)) == {"earned": 0, "redeemed": 0}


# ---------- US-05.4: tiers ----------
def test_tiers_sorted_and_validated():
    tiers = loyalty.clean_tiers([{"points": 500, "value": 25}, {"id": "a", "points": 100, "value": 5}])
    assert [t["points"] for t in tiers] == [100, 500] and tiers[0]["id"] == "a" and tiers[1]["id"]
    with pytest.raises(loyalty.LoyaltyError):
        loyalty.clean_tiers([{"points": 100, "value": 5}, {"points": 100, "value": 5}])
    with pytest.raises(ValidationError):
        server.LoyaltyTierIn(points=0, value=5)


def test_redemption_rules():
    tiers = loyalty.DEFAULT_TIERS + [{"id": "off", "points": 50, "value": 2, "active": False}]
    assert loyalty.redemption(tiers, "t100", 40) == {"tier_id": "t100", "points_used": 100, "discount": 5.0}
    for tier_id, subtotal in [("off", 40), ("nope", 40), ("t500", 20)]:  # disabled, unknown, above the articles
        with pytest.raises(loyalty.LoyaltyError):
            loyalty.redemption(tiers, tier_id, subtotal)


def test_order_totals_free_delivery_decided_before_discount():
    t = server.order_totals(500, {"discount": 25})
    assert t == {"subtotal": 500, "delivery_fee": 0, "loyalty_discount": 25, "promo_discount": 0, "total": 475}
    assert server.order_totals(100, None)["total"] == 108


def test_card_number_format():
    import re
    assert re.fullmatch(r"WMF-\d{4}-\d{4}-\d{4}", loyalty.new_card_number())


# ---------- US-05.1 / US-05.3: account and welcome bonus ----------
def test_account_created_once_with_welcome_bonus():
    db = FakeDB()

    async def go():
        a = await loyalty.ensure_account(db, "u1", "c@x.tn", "Sami")
        b = await loyalty.ensure_account(db, "u1")
        return a, b
    a, b = run(go())
    assert a["card_number"] == b["card_number"] and a["balance"] == loyalty.WELCOME_BONUS == 50
    txs = db.loyalty_transactions.docs
    assert [(t["type"], t["points"], t["balance_after"]) for t in txs] == [("welcome", 50, 50)]


def test_welcome_history_written_once_even_if_recorded_twice():
    db = FakeDB()

    async def go():
        await loyalty.record(db, "u1", "welcome", 50, 50, key="welcome:u1")
        return await loyalty.record(db, "u1", "welcome", 50, 50, key="welcome:u1")
    assert run(go()) is None and len(db.loyalty_transactions.docs) == 1


# ---------- US-05.2 / US-05.6: order flows ----------
def test_delivery_credits_once_then_cancel_reverses():
    db = FakeDB()

    async def go():
        await loyalty.ensure_account(db, "u1")
        o = order("livree")
        await loyalty.sync_order(db, o)
        await loyalty.sync_order(db, o)  # no duplicate
        after_delivery = await balance(db)
        await loyalty.sync_order(db, {**o, "status": "annulee"})
        return after_delivery, await balance(db)
    delivered, cancelled = run(go())
    assert delivered == 50 + 180 and cancelled == 50
    assert [t["type"] for t in db.loyalty_transactions.docs] == ["welcome", "earn", "reversal"]


def test_redeem_needs_balance_and_cancel_gives_points_back():
    db = FakeDB()

    async def go():
        await loyalty.ensure_account(db, "u1")
        o = order(redeem={"points_used": 100, "discount": 5})
        with pytest.raises(loyalty.LoyaltyError) as e:
            await loyalty.move_order_points(db, o, "redeemed", 100)
        assert e.value.status == 409
        await loyalty.adjust(db, "u1", 60, "Geste commercial", "op-00000001", "admin@x.tn")
        await loyalty.move_order_points(db, o, "redeemed", 100)
        await loyalty.move_order_points(db, o, "redeemed", 100)  # retry: taken once
        used = await balance(db)
        await loyalty.sync_order(db, {**o, "status": "annulee"})
        return used, await balance(db)
    used, refunded = run(go())
    assert used == 10 and refunded == 110
    acc = db.loyalty_accounts.docs[0]
    assert acc["used_total"] == 0 and acc["earned_total"] == 110
    assert [t["type"] for t in db.loyalty_transactions.docs][-2:] == ["redeem", "refund"]


def test_return_takes_back_points_of_returned_items():
    db = FakeDB()

    async def go():
        await loyalty.ensure_account(db, "u1")
        o = order("livree", items=[item(50, 3)])
        await loyalty.sync_order(db, o)
        o["items"][0]["returned_qty"] = 2
        await loyalty.sync_order(db, o, cause="return")
        return await balance(db)
    assert run(go()) == 50 + 50
    assert db.loyalty_transactions.docs[-1]["type"] == "return" and db.loyalty_transactions.docs[-1]["regularisation"]


def test_no_account_created_for_an_order_worth_nothing():
    db = FakeDB()
    run(loyalty.sync_order(db, order("en_attente")))
    assert db.loyalty_accounts.docs == []


def test_points_usable_only_from_the_minimum_balance():
    db = FakeDB()

    async def go():
        await loyalty.ensure_account(db, "u1")
        await loyalty.adjust(db, "u1", 449, "Achats", "op-00000010", "admin")  # 499 points
        o = order(redeem={"points_used": 100, "discount": 5})
        with pytest.raises(loyalty.LoyaltyError) as e:
            await loyalty.move_order_points(db, o, "redeemed", 100, min_balance=500)
        await loyalty.adjust(db, "u1", 1, "Achats", "op-00000011", "admin")  # 500 points: unlocked
        await loyalty.move_order_points(db, o, "redeemed", 100, min_balance=500)
        return e.value, await balance(db)
    err, left = run(go())
    assert err.status == 409 and "500" in err.detail and left == 400
    assert loyalty.can_redeem(500, 500) and not loyalty.can_redeem(499, 500)


def test_admin_adjust_once_per_operation_and_never_negative():
    db = FakeDB()

    async def go():
        await loyalty.ensure_account(db, "u1")
        await loyalty.adjust(db, "u1", -20, "Erreur de saisie", "op-00000002", "admin")
        await loyalty.adjust(db, "u1", -20, "Erreur de saisie", "op-00000002", "admin")  # double click
        with pytest.raises(loyalty.LoyaltyError):
            await loyalty.adjust(db, "u1", -100, "Trop", "op-00000003", "admin")
        return await balance(db)
    assert run(go()) == 30
    assert [t["type"] for t in db.loyalty_transactions.docs] == ["welcome", "adjust"]


def test_client_history_hides_admin_email():
    tx = loyalty.tx_view({"type": "adjust", "by": "boss@wmarket.tn", "points": 5})
    assert tx["by"] == "wmarket" and tx["label"] == "Correction WMARKET"


# ---------- Through the API: checkout with points, cancel, delivery, return ----------
def test_order_flow_through_the_api(monkeypatch):
    from fastapi.testclient import TestClient
    db = FakeDB()
    run(db.products.insert_one({"id": "p1", "name": "Sac", "category": "mode", "price": 150.0, "stock": 10,
                                "images": ["a.jpg"], "status": "active", "created_at": "2026-01-01"}))
    monkeypatch.setattr(server, "db", db)

    async def no_notifications(*_):
        return []
    monkeypatch.setattr(server, "run_notifications", no_notifications)
    client_user = {"user_id": "u1", "email": "c@x.tn", "name": "Sami", "role": "member"}
    server.app.dependency_overrides[server.current_member] = lambda: client_user
    for guard in (server.orders_only, server.stock_only, server.loyalty_view, server.loyalty_manage):
        server.app.dependency_overrides[guard] = lambda: {**client_user, "user_id": "a1", "email": "boss@x.tn", "role": "admin"}
    try:
        api = TestClient(server.app)
        body = {"items": [{"product_id": "p1", "qty": 1}], "loyalty_tier": "t100",
                "customer": {"full_name": "Sami Ben Ali", "phone": "20000000", "city": "Tunis", "address": "12 rue X"}}
        me = api.get("/api/loyalty/me").json()
        assert me["min_balance"] == 500 and not me["can_redeem"] and not any(t["affordable"] for t in me["tiers"])
        api.post("/api/admin/loyalty/accounts/u1/adjust", json={"points": 100, "reason": "Geste", "op_id": "op-12345678"})
        r = api.post("/api/orders", json=body)  # 150 points: enough for the tier, but below the 500 minimum
        assert r.status_code == 409 and "500 points cumulés" in r.json()["detail"]
        assert api.post("/api/admin/loyalty/accounts/u1/adjust",
                        json={"points": 350, "reason": "Geste", "op_id": "op-12345679"}).json()["balance"] == 500
        assert api.get("/api/loyalty/me").json()["can_redeem"]

        o = api.post("/api/orders", json=body).json()
        assert o["loyalty_discount"] == 5 and o["total"] == 150 + 8 - 5 and o["loyalty_points"] == 145
        assert api.get("/api/loyalty/me").json()["balance"] == 400
        assert api.post(f"/api/orders/{o['id']}/cancel").status_code == 200
        me = api.get("/api/loyalty/me").json()
        assert me["balance"] == 500 and me["used_total"] == 0 and me["history"][0]["type"] == "refund"

        o2 = api.post("/api/orders", json={**body, "loyalty_tier": None}).json()
        for status in ("confirmee", "expediee", "livree"):
            assert api.patch(f"/api/admin/orders/{o2['id']}/status", json={"status": status, "notify": False}).status_code == 200
        assert api.get("/api/loyalty/me").json()["balance"] == 500 + 150
        r = api.post(f"/api/admin/orders/{o2['id']}/returns", json={"items": [{"index": 0, "qty": 1}]})
        assert r.status_code == 200 and r.json()["loyalty_points"] == 0
        me = api.get("/api/loyalty/me").json()
        assert me["balance"] == 500 and me["history"][0]["type"] == "return" and me["history"][0]["by"] == "wmarket"
    finally:
        server.app.dependency_overrides.clear()
