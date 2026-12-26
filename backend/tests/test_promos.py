# Promo codes: rules, limits taken atomically, uses given back
from concurrent.futures import ThreadPoolExecutor

import pytest

try:
    from backend import promos, server
    from backend.tests.mongo_api import ADMIN, CLIENT, CLIENT2, CUSTOMER, PREP, api, ok  # noqa: F401
except ModuleNotFoundError:
    import promos
    import server
    from mongo_api import ADMIN, CLIENT, CLIENT2, CUSTOMER, PREP, api, ok  # noqa: F401


def rule(**kw):
    return {"id": "x", "code": "ETE", "type": "amount", "value": 10, "min_subtotal": 0, "max_discount": None, **kw}


def test_discounts():
    assert promos.discount_of(rule(), 100) == 10 and promos.discount_of(rule(), 6) == 6
    assert promos.discount_of(rule(type="percent", value=15), 33.3) == 4.995
    assert promos.discount_of(rule(type="percent", value=50, max_discount=20), 100) == 20
    with pytest.raises(promos.PromoError):
        promos.discount_of(rule(min_subtotal=100), 99)


def make(api, code="ETE10", **kw):
    return ok(api.as_(ADMIN).post("/api/admin/promos", json={"code": code, "type": "amount", "value": 10, **kw}), 201)


def basket(p, qty=1, code="ETE10", **kw):
    return {"items": [{"product_id": p["id"], "qty": qty}], "customer": CUSTOMER, "promo_code": code, **kw}


def uses(api):
    return ok(api.as_(ADMIN).get("/api/admin/promos"))[0]["uses"]


def test_order_with_a_code(api):
    p = api.product(stock=20)
    make(api, "ete 10")
    check = ok(api.as_(CLIENT).post("/api/promos/check", json={"code": " ete10 ", "items": basket(p)["items"]}))
    assert check == {"code": "ETE10", "discount": 10, "subtotal": 100}
    o = ok(api.post("/api/orders", json=basket(p, code="ete10")))
    assert o["promo_discount"] == 10 and o["total"] == 90 + o["delivery_fee"] and o["promo"]["code"] == "ETE10"
    r = api.post("/api/orders", json=basket(p))  # one use per client
    assert r.status_code == 409 and "déjà" in r.json()["detail"]
    assert api.post("/api/orders", json=basket(p, loyalty_tier="x")).status_code == 400
    assert api.post("/api/orders", json=basket(p, code="FAUX")).status_code == 404
    listed = api.as_(ADMIN).get("/api/admin/promos")
    assert listed.json()[0]["discount_total"] == 10 and "clients" not in listed.json()[0] and "orders" not in listed.json()[0]


def test_edit_cancel_and_reactivate(api):
    p = api.product(stock=20)
    make(api, type="percent", value=10, min_subtotal=150, max_uses=1, per_client=None)
    o = ok(api.as_(CLIENT).post("/api/orders", json=basket(p, 2)))
    assert o["promo_discount"] == 20
    url = f"/api/orders/{o['id']}"
    assert ok(api.put(url, json=basket(p, 3)))["promo_discount"] == 30
    assert api.put(url, json=basket(p, 1)).status_code == 400  # under the minimum
    assert uses(api) == 1
    api.status(o, "annulee")
    assert uses(api) == 0
    api.status(o, "annulee", 200)
    api.status(o, "confirmee")
    assert uses(api) == 1 and api.stock(p["id"]) == 17
    api.status(o, "annulee")
    other = ok(api.as_(CLIENT2).post("/api/orders", json=basket(p, 2)))  # takes the only use
    api.as_(ADMIN)
    r = api.patch(f"/api/admin/orders/{o['id']}/status", json={"status": "confirmee", "notify": False})
    assert r.status_code == 409 and "ETE10" in r.json()["detail"] and api.stock(p["id"]) == 20
    ok(api.as_(CLIENT2).post(f"/api/orders/{other['id']}/cancel"))
    assert uses(api) == 0


def test_last_use_for_two_clients(api):
    p = api.product(stock=50)
    make(api, max_uses=1, per_client=None)
    api.as_(CLIENT)
    with ThreadPoolExecutor(6) as pool:
        codes = sorted(r.status_code for r in pool.map(lambda _: api.post("/api/orders", json=basket(p)), range(6)))
    assert codes == [200] + [409] * 5 and uses(api) == 1


def test_use_given_back_when_the_order_is_not_saved(api, monkeypatch):
    p = api.product()
    make(api)

    async def boom():
        raise RuntimeError("db")

    class Orders:
        async def insert_one(self, _):
            await boom()

        def __getattr__(self, name):
            return getattr(real.orders, name)
    real = server.db

    class Db:
        orders = Orders()

        def __getattr__(self, name):
            return getattr(real, name)

        def __getitem__(self, name):
            return real[name]
    monkeypatch.setattr(server, "db", Db())
    with pytest.raises(RuntimeError):
        api.as_(CLIENT).post("/api/orders", json=basket(p))
    monkeypatch.setattr(server, "db", real)
    assert uses(api) == 0


def test_dates_and_switch(api):
    p = api.product()
    c = make(api, end="2020-01-01")
    send = lambda: api.as_(CLIENT).post("/api/orders", json=basket(p)).status_code  # noqa: E731
    put = lambda **kw: ok(api.as_(ADMIN).put(f"/api/admin/promos/{c['id']}", json={"code": "ETE10", "type": "amount", "value": 10, **kw}))  # noqa: E731
    assert send() == 400
    put(start="2099-01-01")
    assert send() == 404
    put(active=False)
    assert send() == 404
    put()
    assert send() == 200


def test_admin_rules(api):
    c = make(api)
    new = {"code": "NOEL", "type": "amount", "value": 5}
    post = lambda **kw: api.as_(ADMIN).post("/api/admin/promos", json={**new, **kw}).status_code  # noqa: E731
    assert post(code="ete10") == 409 and post(type="percent", value=101) == 400 and post(code="É!!") == 400
    assert post(start="2026-02-01", end="2026-01-01") == 400 and post(value=0) == 422
    assert api.as_(PREP).get("/api/admin/promos").status_code == 403
    ok(api.as_(ADMIN).delete(f"/api/admin/promos/{c['id']}"))
    assert api.delete(f"/api/admin/promos/{c['id']}").status_code == 404


def test_guessing_is_limited(api, monkeypatch):
    monkeypatch.setattr(server, "PROMO_CHECKS_PER_MINUTE", 2)
    p = api.product()
    api.as_(CLIENT)
    codes = [api.post("/api/promos/check", json={"code": "NON", "items": basket(p)["items"]}).status_code for _ in range(4)]
    assert codes[0] == 404 and codes[-1] == 429
