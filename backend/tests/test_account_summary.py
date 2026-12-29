# Client dashboard (GET /api/me/summary): purchases, credit and points of one account
from datetime import date, timedelta

try:
    from backend import server
    from backend.tests.mongo_api import ADMIN, CLIENT, CLIENT2, api, ok  # noqa: F401
except ModuleNotFoundError:
    import server
    from mongo_api import ADMIN, CLIENT, CLIENT2, api, ok  # noqa: F401

CREDITS = "/api/admin/credits"


def summary(api, who=CLIENT):
    out = ok(api.as_(who).get("/api/me/summary"))
    api.as_(ADMIN)
    return out


def mine(api, *items, who=CLIENT, **values):
    o = api.order(*items)
    api.set("orders", {"id": o["id"]}, {"user_id": who["user_id"], **values})
    return o


def day(n):
    return (date.fromisoformat(server.today_tn()) + timedelta(days=n)).isoformat()


def grant(api, o, **plan):
    c = ok(api.post(CREDITS, json={"order_id": o["id"]}), 201)
    c = ok(api.post(f"{CREDITS}/{c['id']}/accept", json={"rev": c["rev"], **plan}))
    api.set("credits", {"id": c["id"]}, {"user_id": CLIENT["user_id"]})
    return c


def test_new_account(api):
    s = summary(api)
    assert s["purchases"] == {"total": 0, "delivered": 0, "saved": 0, "open": 0, "open_due": 0, "recent": []}
    assert s["credit"] is None and (s["loyalty"]["balance"], s["loyalty"]["earned"], s["loyalty"]["used"]) == (50, 50, 0)


def test_purchases_count_delivered_orders_less_returns(api):
    p = api.product(stock=50)["id"]
    a = mine(api, (p, 2))  # 208, one of the two bags comes back
    api.status(a, "livree")
    api.returns(a, (0, 1, 0))
    b = mine(api, (p, 2), promo_discount=20, total=188)  # one back: 90 of the 180 paid for the bags
    api.status(b, "livree")
    api.returns(b, (0, 1, 0))
    mine(api, (p, 1))  # on its way: 108
    api.status(mine(api, (p, 1)), "annulee")
    api.status(mine(api, (p, 3), who=CLIENT2), "livree")  # someone else's
    s = summary(api)["purchases"]
    assert (s["total"], s["delivered"], s["saved"], s["open"], s["open_due"]) == (108 + 98, 2, 20, 1, 108)
    assert len(s["recent"]) == 3 and s["recent"][0]["status"] == "annulee"
    assert summary(api, CLIENT2)["purchases"]["total"] == 308


def test_credit_adds_up_every_credit(api):
    p = api.product(stock=50)["id"]
    first, second = mine(api, (p, 1)), mine(api, (p, 1))
    a = grant(api, first, amount=108, mode="echeancier", installments=[{"due": day(5), "amount": 54}, {"due": day(35), "amount": 54}])
    grant(api, second, amount=60, mode="echeancier", installments=[{"due": day(5), "amount": 60}])
    ok(api.post(f"{CREDITS}/{a['id']}/payments", json={"rev": a["rev"], "amount": 24, "date": day(0), "method": "especes"}), 201)
    s = summary(api)
    c = s["credit"]
    assert (c["granted"], c["paid"], c["balance"], c["late"], c["active"], c["requests"]) == (168, 24, 144, 0, 2, 0)
    assert c["next_due"] == {"due": day(5), "amount": 90}  # 30 left of the first one + 60
    assert s["purchases"]["open_due"] == 48  # the rest is paid later
    assert summary(api, CLIENT2)["credit"] is None


def test_credit_request_waiting(api):
    o = mine(api, (api.product()["id"], 1))
    c = ok(api.post(CREDITS, json={"order_id": o["id"]}), 201)
    api.set("credits", {"id": c["id"]}, {"user_id": CLIENT["user_id"]})
    c = summary(api)["credit"]
    assert (c["requests"], c["granted"], c["balance"], c["next_due"]) == (1, 0, 0, None)
