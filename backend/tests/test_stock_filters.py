# Tables of the Stocks menu: filters taking several values, and the sort of each column
try:
    from backend import server
    from backend.tests.mongo_api import PREP, api, ok  # noqa: F401
except ModuleNotFoundError:
    import server
    from mongo_api import PREP, api, ok  # noqa: F401

URL = "/api/admin/products"


def names(api, **params):
    return [p["name"] for p in ok(api.get(URL, params=params))["items"]]


def shop(api):
    bag = api.product("sac 10", price=100, stock=10, purchase_price=60, brand="Zara", subcategory="Sacs", options=["42"])
    belt = api.product("Sac 9", price=50, stock=2, category="sport", brand="Nike", options=["9", "41"])
    shoe = api.product("Écharpe", price=70, stock=0, purchase_price=20, promo_price=30, options=["M"])
    return bag, belt, shoe


def test_filters_take_several_values(api):
    bag, belt, shoe = shop(api)
    po = ok(api.post("/api/admin/purchase-orders", json={"supplier": "Ali", "product_ids": [bag["id"]]}), 201)
    api.order((belt["id"], 2))
    assert len(names(api, category=["mode", "sport"])) == 3 and names(api, category="sport") == ["Sac 9"] and len(names(api, category="")) == 3
    assert set(names(api, brand=["Zara", "Nike"])) == {"sac 10", "Sac 9"} and names(api, brand=["Zara", "Nike"], category=["mode"]) == ["sac 10"]
    assert set(names(api, size=["41", "M"])) == {"Sac 9", "Écharpe"}
    assert len(names(api, stock=["out", "in"])) == 3
    assert set(names(api, stock=["out"])) == {"Sac 9", "Écharpe"}
    assert names(api, sale_state=["vendu"]) == ["Sac 9"] and set(names(api, sale_state=["non_vendu", "partiel"])) == {"sac 10", "Écharpe"}
    assert set(names(api, purchase_order=[po["id"], "none"])) == {"sac 10", "Sac 9", "Écharpe"} and set(names(api, purchase_order="none")) == {"Sac 9", "Écharpe"}
    r = ok(api.get(URL, params={"sale_state": "vendu"}))
    assert (r["total"], r["counts"]["active"], r["counts"]["out_of_stock"]) == (1, 1, 1)
    assert r["choices"] == {"brands": ["Nike", "Zara"], "sizes": ["41", "42", "9", "M"]}
    s = ok(api.get(f"{URL}/stats", params={"brand": ["Zara", "Nike"], "sale_state": ["vendu", "non_vendu"]}))
    assert (s["articles"], s["sold_units"], s["revenue"]) == (2, 2, 100)
    assert len(names(api.as_(PREP), purchase_order=po["id"])) == 3  # an employee does not see the purchase orders


def test_every_column_sorts(api):
    bag, belt, shoe = shop(api)
    api.order((bag["id"], 3), (belt["id"], 1))
    b, c, e = "sac 10", "Sac 9", "Écharpe"
    assert names(api) == [e, c, b] and names(api, sort="created") == [b, c, e] and names(api, sort="whatever") == [e, c, b]
    assert names(api, sort="name") == [e, c, b] and names(api, sort="-name") == [b, c, e]
    assert names(api, sort="price") == [e, c, b] and names(api, sort="-price") == [b, c, e]  # the promotional price counts
    assert names(api, sort="stock") == [e, c, b] and names(api, sort="-sold") == [b, c, e] and names(api, sort="sold")[0] == e
    assert names(api, sort="purchase_price") == [e, b, c] and names(api, sort="-purchase_price") == [b, e, c]  # unknown stays last
    assert names(api, sort="size") == [c, b, e] and names(api, sort="-size") == [e, b, c]
    assert names(api, sort="category")[-1] == c or names(api, sort="category")[0] == c
    assert [names(api, sort="-sold", page=i, page_size=1) for i in (1, 2, 3)] == [[b], [c], [e]]
    assert names(api.as_(PREP), sort="purchase_price") == names(api, sort="-created")  # the order would tell the costs


def test_moves(api):
    bag, belt, _ = shop(api)
    api.order((bag["id"], 3))
    api.as_(PREP)
    ok(api.post("/api/admin/stock/adjust", json={"product_id": belt["id"], "delta": -1, "reason": "perte", "note": "cassé"}))

    def read(**params):
        r = ok(api.get("/api/admin/stock/moves", params=params))
        return [(m["name"], m["delta"]) for m in r["items"]]
    assert read(reason=["vente", "perte"]) == [("Sac 9", -1), ("sac 10", -3)] == read(way="out") and len(read(way=["in", "out"])) == len(read())
    assert read(sort="delta")[0] == ("sac 10", -3) and read(sort="-delta")[0] == ("sac 10", 10) and read(sort="name")[0][0] != "sac 10"
    people = ok(api.get("/api/admin/stock/moves"))["people"]
    mine = [m["by"] for m in ok(api.get("/api/admin/stock/moves", params={"reason": "perte"}))["items"]]
    assert len(people) == 2 and read(by=mine) == [("Sac 9", -1)] and len(read(by=people)) == len(read())
    api.set("stock_moves", {"reason": "perte"}, {"at": "2026-03-09T23:30:00+00:00"})  # already the 10th in Tunisia
    assert read(start="2026-03-10", end="2026-03-10") == [("Sac 9", -1)] and read(end="2026-03-09") == []
    assert api.get("/api/admin/stock/moves", params={"start": "2026-02-31"}).status_code == 400


def test_statistics_with_several_values(api):
    bag, belt, _ = shop(api)
    for name, p in (("Ali, fils", bag), ("Sami", belt)):
        ok(api.post("/api/admin/purchase-orders", json={"supplier": name, "status": "recu", "product_ids": [p["id"]]}), 201)
    api.order((bag["id"], 3), (belt["id"], 1))

    def units(**params):
        r = ok(api.get("/api/admin/catalogue/stats", params={"start": server.today_tn(), "end": server.today_tn(), **params}))
        return r["sales"]["units"], r["purchases"]["orders"]
    assert units() == units(category=["mode", "sport"]) == units(supplier=["Ali, fils", "Sami"]) == units(brand=["Zara", "Nike"]) == (4, 2)
    assert units(supplier="Ali, fils") == units(brand="Zara") == (3, 1) and units(supplier=["Sami"], brand=["Zara"]) == (0, 0)


def test_purchase_order_lines_have_their_category(api):
    bag, *_ = shop(api)
    po = ok(api.post("/api/admin/purchase-orders", json={"product_ids": [bag["id"]]}), 201)
    assert ok(api.get("/api/admin/purchase-orders"))["items"][0]["lines"][0]["category"] == "mode"
    assert ok(api.get(f"/api/admin/purchase-orders/{po['id']}"))["products"][0]["category"] == "mode"
