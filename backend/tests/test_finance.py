# Profit of a period, compared with a calculation by hand
from datetime import date, timedelta

try:
    from backend import finance, server
    from backend.tests.mongo_api import PREP, api, ok  # noqa: F401
except ModuleNotFoundError:
    import finance
    import server
    from mongo_api import PREP, api, ok  # noqa: F401


def test_previous_period():
    assert finance.previous("2026-03-01", "2026-03-31") == ("2026-01-29", "2026-02-28")
    assert finance.previous("2026-03-05", "2026-03-05") == ("2026-03-04", "2026-03-04")


def report(api, start=None, end=None):
    today = server.today_tn()
    return ok(api.get("/api/admin/finance/report", params={"start": start or today, "end": end or today}))


def test_profit_by_hand(api):
    today = server.today_tn()
    bag = api.product(price=100, stock=10, purchase_price=60)
    belt = api.product("Ceinture", price=50, stock=10)  # no purchase price
    ok(api.put("/api/admin/finance/settlements/settings", json={"fee_delivered": 7, "fee_returned": 4, "alert_days": 7, "start_date": None}))
    o = api.order((bag["id"], 3), (belt["id"], 1))
    refused = api.order((bag["id"], 1))
    waiting = api.order((bag["id"], 1))
    # 350 DT of articles with a 35 DT discount: every article is paid 90 %
    api.set("orders", {"id": o["id"]}, {"promo_discount": 35, "total": o["total"] - 35})
    # the purchase price changes after the confirmation: the frozen cost is used
    api.set("products", {"id": bag["id"]}, {"purchase_price": 999})
    api.status(o, "livree")
    api.parcel(o, 2)
    api.parcel(refused, 5)
    api.returns(o, (0, 2, 1))  # two bags back, one damaged
    for amount in (12, 3.5):
        ok(api.post("/api/admin/finance/expenses", json={"date": today, "category": "publicite", "amount": amount}), 201)

    r = report(api)
    t, delivery = r["totals"], o["delivery_fee"]
    assert (t["orders"], t["units"], t["missing_units"]) == (1, 2, 1)
    assert t["articles"] == 90 + 45 and t["delivery"] == delivery
    assert t["cost"] == 2 * 60  # one bag kept, one damaged; the other is back in stock
    assert t["fees"] == 11 and t["expenses"] == 15.5
    assert t["profit"] == round(135 + delivery - 120 - 11 - 15.5, 3)
    assert r["series"] == [{"date": today, "orders": 1, "revenue": 135 + delivery, "profit": t["profit"]}]
    assert r["in_progress"] == {"orders": 2, "amount": 200}
    assert r["expenses_by_category"] == {"publicite": 15.5}
    assert {p["name"]: p["margin"] for p in r["products"]} == {"Sac": -30, "Ceinture": None}
    assert waiting["id"]

    # the day after, this day is the previous period
    tomorrow = (date.fromisoformat(today) + timedelta(days=1)).isoformat()
    later = report(api, tomorrow, tomorrow)
    assert later["totals"]["profit"] == 0 and later["previous"]["totals"]["profit"] == t["profit"]


def test_the_fee_kept_with_a_settlement_does_not_change(api):
    cfg = {"fee_delivered": 7, "fee_returned": 4, "alert_days": 7, "start_date": None}
    o = api.order((api.product(purchase_price=10)["id"], 1))
    api.status(o, "livree")
    s = api.parcel(o, 2)
    ok(api.put("/api/admin/finance/settlements/settings", json=cfg))
    ok(api.post("/api/admin/finance/settlements", json={"date": "2026-01-05", "amount": 1, "shipment_ids": [s["id"]]}), 201)
    ok(api.put("/api/admin/finance/settlements/settings", json={**cfg, "fee_delivered": 9}))
    assert report(api)["totals"]["fees"] == 7


def test_products_that_do_not_sell(api):
    old, new = api.product("Vieux", purchase_price=20), api.product("Nouveau")
    api.set("products", {"id": old["id"]}, {"created_at": "2024-01-01T00:00:00+00:00"})
    r = report(api)
    assert [(x["name"], x["value"]) for x in r["dormant"]] == [("Vieux", 100)] and new["id"]
    api.order((old["id"], 1))
    assert not report(api)["dormant"]


def test_periods_and_expenses_checked(api):
    get = lambda a, b: api.get("/api/admin/finance/report", params={"start": a, "end": b}).status_code  # noqa: E731
    assert get("2026-02-01", "2026-01-01") == 400 and get("2020-01-01", "2026-01-01") == 400 and get("2026-02-30", "2026-03-01") == 400
    assert len(report(api, "2025-01-01", "2025-12-31")["series"]) == 12
    e = {"date": "2026-01-01", "category": "loyer", "amount": 100}
    assert api.post("/api/admin/finance/expenses", json={**e, "amount": 0}).status_code == 422
    assert api.post("/api/admin/finance/expenses", json={**e, "category": "x"}).status_code == 422
    doc = ok(api.post("/api/admin/finance/expenses", json=e), 201)
    ok(api.delete(f"/api/admin/finance/expenses/{doc['id']}"))
    assert api.delete(f"/api/admin/finance/expenses/{doc['id']}").status_code == 404
    assert api.as_(PREP).get("/api/admin/finance/report").status_code == 403
