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


def test_every_figure_follows_the_filters(api):
    bag = api.product(price=100, stock=10, purchase_price=60)
    belt = api.product("Ceinture", price=50, stock=4, purchase_price=20, category="sport")
    ok(api.post("/api/admin/purchase-orders", json={"supplier": "Ali", "status": "recu", "product_ids": [bag["id"]]}), 201)
    ok(api.post("/api/admin/purchase-orders", json={"supplier": "Sami", "status": "recu", "product_ids": [belt["id"]]}), 201)
    api.order((bag["id"], 3), (belt["id"], 1))
    api.order((belt["id"], 2))

    def read(**params):
        today = server.today_tn()
        r = ok(api.get("/api/admin/catalogue/stats", params={"start": today, "end": today, **params}))
        return (r["sales"]["orders"], r["sales"]["units"], r["sales"]["amount"], r["purchases"]["orders"], r["purchases"]["amount"], r["stock"]["units"],
                r["series"][0]["units"], sum(m["out"] for m in r["moves"]))
    assert read() == (2, 6, 450, 2, 680, 8, 6, 6)
    assert read(category="mode") == read(supplier="Ali") == read(q=" sac ") == (1, 3, 300, 1, 600, 7, 3, 3)
    assert read(category="sport") == read(supplier="Sami") == (2, 3, 150, 1, 80, 1, 3, 3)
    assert read(category="mode", supplier="Sami") == (0, 0, 0, 0, 0, 0, 0, 0)
    assert ok(api.get("/api/admin/catalogue/stats", params={"start": server.today_tn(), "end": server.today_tn()}))["choices"]["suppliers"] == ["Ali", "Sami"]


def test_figures_above_the_product_table(api):
    bag = api.product(price=100, stock=10, purchase_price=60)
    belt = api.product("Ceinture", price=50, stock=4, category="sport")
    api.product("Epuise", stock=0)
    api.order((bag["id"], 3), (belt["id"], 1))
    url = "/api/admin/products/stats"

    def read(**params):
        s = ok(api.get(url, params=params))
        return s["articles"], s["stock_units"], s["sold_units"], s["revenue"], s["sale_value"]
    assert read() == (3, 10, 4, 350, 850) and read(category="sport") == (1, 3, 1, 50, 150)
    assert read(q="sac") == read(category="mode", stock="in") == (1, 7, 3, 300, 700) and read(status="archived") == (0, 0, 0, 0, 0)
    c = ok(api.get("/api/admin/products", params={"category": "mode", "stock": "in", "page_size": 1}))
    assert (c["total"], c["counts"]["active"], c["counts"]["out_of_stock"]) == (1, 2, 1)  # the buttons follow the other filters
    s = ok(api.as_(PREP).get(url))  # the team sees what was sold, not what it earned
    assert s["sold_units"] == 4 and not {"revenue", "profit", "cost_value", "missing_cost"} & set(s)


def test_counts_of_the_other_lists_follow_their_filters(api):
    p = api.product(stock=20)
    api.order((p["id"], 1))
    api.status(api.order((p["id"], 2), full_name="Sami"), "annulee")
    s = ok(api.get("/api/admin/orders/summary", params={"q": "sami"}))
    assert s["total"] == 2 and s["shown"]["annulee"] == {"n": 1, "amount": 208} and s["shown"]["confirmee"]["n"] == 0
    assert ok(api.get("/api/admin/orders/summary"))["shown"]["confirmee"] == {"n": 1, "amount": 108}
    assert ok(api.get("/api/admin/orders/summary", params={"date_from": "2999-01-01"}))["shown"]["confirmee"]["n"] == 0
    for o, state in zip(ok(api.get("/api/admin/orders")), (2, 5)):
        api.parcel(o, state)
    r = ok(api.get("/api/admin/shipments", params={"q": "sami", "status": "failed"}))
    assert (r["total"], r["by_status"]["sent"]) == (0, 1)

    async def fill():
        await server.db.users.insert_many([{"user_id": u, "name": n, "email": f"{u}@x.tn", "env": "preview", "role": r, "blocked": b, "created_at": server.now_iso()}
                                           for u, n, r, b in (("x1", "Hela", "member", False), ("x2", "Sami", "member", True), ("x3", "Ali", "admin", False))])
        await server.db.loyalty_accounts.insert_many([{"user_id": u, "name": n, "card_number": u, "balance": b, "earned_total": b, "used_total": 0} for u, n, b in (("x1", "Hela", 50), ("x2", "Sami", 70))])
        await server.db.order_reviews.insert_many([{"id": str(n), "order_id": str(n), "user_id": "x1", "rating": n, "status": s, "created_at": server.now_iso()} for n, s in ((5, "approved"), (2, "approved"), (1, "pending"))])
    api.run(fill)

    def users(**params):
        s = ok(api.get("/api/users", params=params))["summary"]
        return s["total"], s["by_role"]["member"], s["blocked"], s["new_30d"]
    assert users() == (3, 2, 1, 3) and users(q="sami") == users(status="blocked") == (1, 1, 1, 1) and users(role="admin") == (1, 0, 0, 1)
    assert ok(api.get("/api/admin/loyalty/accounts", params={"q": "sami"}))["summary"]["balance"] == 70
    r = ok(api.get("/api/v1/admin/reviews", params={"rating": 5}))
    assert r["counts"] == {"pending": 0, "approved": 1, "rejected": 0} and r["stats"]["average"] == 5
