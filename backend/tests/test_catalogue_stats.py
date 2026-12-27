# Stock, purchases and sales figures, compared with a calculation by hand
try:
    from backend import server
    from backend.tests.mongo_api import PREP, api, ok  # noqa: F401
except ModuleNotFoundError:
    import server
    from mongo_api import PREP, api, ok  # noqa: F401


def stats(api, start=None, end=None, code=200):
    today = server.today_tn()
    return ok(api.get("/api/admin/catalogue/stats", params={"start": start or today, "end": end or today}), code)


def test_figures_by_hand(api):
    bag = api.product(price=100, stock=10, purchase_price=60)
    belt = api.product("Ceinture", price=50, stock=2)
    gone = api.product("Archive", stock=9, purchase_price=1)
    api.product("Epuise", stock=0)
    ok(api.post("/api/admin/purchase-orders", json={"supplier": "Ali", "status": "recu", "product_ids": [bag["id"], gone["id"]]}), 201)
    ok(api.post("/api/admin/purchase-orders", json={"product_ids": [belt["id"]]}), 201)  # a draft is not a purchase
    ok(api.patch(f"/api/admin/products/{gone['id']}/status", json={"status": "archived"}))
    o = api.order((bag["id"], 3), (belt["id"], 1))
    api.status(o, "livree")
    api.returns(o, (0, 1, 0))
    lost = api.order((bag["id"], 1))
    api.status(lost, "annulee")

    r = stats(api)
    s = r["stock"]
    assert (s["products"], s["units"], s["out"], s["low"], s["missing_cost"]) == (3, 9, 1, 1, 1)
    assert s["cost_value"] == 8 * 60 and s["sale_value"] == 8 * 100 + 50
    assert r["purchases"]["orders"] == 1 and r["purchases"]["units"] == 19 and r["purchases"]["amount"] == 609
    assert r["purchases"]["suppliers"][0]["supplier"] == "Ali"
    assert (r["sales"]["orders"], r["sales"]["units"], r["sales"]["amount"]) == (1, 3, 250)
    assert [(p["name"], p["units"], p["amount"]) for p in r["sales"]["products"]] == [("Sac", 2, 200), ("Ceinture", 1, 50)]
    assert r["series"] == [{"date": server.today_tn(), "purchases": 609, "sales": 250, "units": 3}]
    moves = {m["reason"]: (m["in"], m["out"]) for m in r["moves"]}
    assert moves["creation"] == (21, 0) and moves["vente"] == (0, 5) and moves["retour"] == (1, 0) and moves["annulation"] == (1, 0)


def test_periods(api):
    assert len(stats(api, "2025-01-01", "2025-12-31")["series"]) == 12 and len(stats(api, "2025-01-01", "2025-01-31")["series"]) == 31
    stats(api, "2026-02-01", "2026-01-01", 400)
    assert api.as_(PREP).get("/api/admin/catalogue/stats", params={"start": "2026-01-01", "end": "2026-01-02"}).status_code == 403
