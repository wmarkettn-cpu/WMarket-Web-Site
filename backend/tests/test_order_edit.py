# Articles of an order changed by the shop: every amount, the stock, the points, the credit and the collection follow
import pytest

try:
    from backend import server
    from backend.tests.mongo_api import ADMIN, CLIENT, PREP, api, ok  # noqa: F401
except ModuleNotFoundError:
    import server
    from mongo_api import ADMIN, CLIENT, PREP, api, ok  # noqa: F401


def get(api, o):
    return ok(api.get(f"/api/admin/orders/{o['id']}"))


def edit(api, o, *items, code=200, **kw):
    """items: (index, qty[, option]) for a line of the order, {product_id, qty} for a new one."""
    lines = [i if isinstance(i, dict) else {"index": i[0], "qty": i[1], "option": i[2] if len(i) > 2 else ""} for i in items]
    return ok(api.put(f"/api/admin/orders/{o['id']}/items", json={"items": lines, "seen": o["total"], "seen_units": sum(i["qty"] for i in o["items"]), **kw}), code)


@pytest.fixture
def goods(api):  # noqa: F811
    return api.product(stock=10, purchase_price=60)["id"], api.product("Ceinture", price=50, stock=3, purchase_price=20)["id"]


def test_a_forgotten_article_is_added(api, goods):  # noqa: F811
    bag, belt = goods
    o = api.order((bag, 1))
    api.set("products", {"id": bag}, {"price": 130, "purchase_price": 90})  # the line ordered keeps its price, and its cost
    plan = edit(api, o, (0, 2), {"product_id": belt, "qty": 1}, dry_run=True)
    assert (plan["subtotal"], plan["delivery_fee"], plan["total"], plan["cash_due"], plan["before"]["total"]) == (250, 8, 258, 258, 108)
    assert plan["changes"] == ["Ajouté : 1 × Ceinture", "Sac : 1 → 2"] and (api.stock(bag), api.stock(belt)) == (9, 3)  # nothing saved
    new = edit(api, o, (0, 2), {"product_id": belt, "qty": 1}, reason="Oublié")
    assert new["total"] == 258 and [(i["name"], i["price"], i["qty"]) for i in new["items"]] == [("Sac", 100, 2), ("Ceinture", 50, 1)]
    assert (api.stock(bag), api.stock(belt)) == (8, 2)

    async def costs():
        return (await server.db.orders.find_one({"id": o["id"]}))["costs"]
    assert api.run(costs) == {bag: 60, belt: 20} and "costs" not in new
    assert new["edits"][0]["reason"] == "Oublié" and (new["edits"][0]["total_before"], new["edits"][0]["total_after"]) == (108, 258)
    edit(api, o, (0, 2), {"product_id": belt, "qty": 1}, code=409)  # a double click
    edit(api, new, (0, 2), (1, 1), code=400)  # nothing changed
    less = edit(api, new, (1, 1))
    assert less["total"] == 58 and (api.stock(bag), api.stock(belt)) == (10, 2)
    api.status(less, "annulee")
    assert api.stock(belt) == 3  # what it held, no more


def test_free_delivery_discount_and_stock(api, goods):  # noqa: F811
    bag, belt = goods
    o = api.order((bag, 1))
    o = ok(api.post(f"/api/admin/orders/{o['id']}/discount", json={"type": "pourcent", "value": 10, "reason": "Fidèle"}))
    o = edit(api, o, (0, 5))
    assert (o["subtotal"], o["delivery_fee"], o["admin_discount"], o["total"]) == (500, 0, 50, 450) and o["discount_log"][-1]["action"] == "recalculee"
    assert "Stock insuffisant pour Ceinture" in edit(api, o, (0, 4), {"product_id": belt, "qty": 4}, code=409)["detail"]
    assert (api.stock(bag), api.stock(belt)) == (5, 3)
    o = edit(api, o, (0, 1, "M"))
    assert (o["delivery_fee"], o["total"], o["items"][0]["option"]) == (8, 98, "M") and api.stock(bag) == 9
    api.status(o, "en_attente")  # holds nothing: no move, but the units must exist
    o = edit(api, get(api, o), (0, 3, "M"))
    assert api.stock(bag) == 10
    edit(api, o, (0, 11, "M"), code=409)
    edit(api, o, code=422)
    edit(api, o, (0, 1), (0, 1), code=400)
    edit(api, o, (7, 1), code=400)
    edit(api, o, {"product_id": "x", "qty": 1}, code=400)


def test_promo_code_and_points_follow(api, goods):  # noqa: F811
    bag, belt = goods
    o = api.order((bag, 2))
    promo = {"id": "p", "code": "DIX", "type": "percent", "value": 10, "min_subtotal": 150, "max_discount": None, "discount": 20}
    api.set("orders", {"id": o["id"]}, {"user_id": CLIENT["user_id"], "promo": promo, "promo_discount": 20, "total": 188})
    o = get(api, o)
    o = edit(api, o, (0, 2), {"product_id": belt, "qty": 2})
    assert (o["promo"]["discount"], o["promo_discount"], o["total"]) == (30, 30, 278)
    assert "DIX" in edit(api, o, (0, 1), code=400)["detail"]  # under the minimum of the code
    for s in ("en_preparation", "expediee", "livree"):
        api.status(o, s)
    sold = [h["at"] for h in get(api, o)["history"] if h["status"] == "livree"]
    o = edit(api, get(api, o), (0, 2), (1, 1))

    async def points():
        return (await server.db.loyalty_accounts.find_one({"user_id": CLIENT["user_id"]}))["orders"][o["id"]]["earned"]
    assert o["total"] == 233 and api.run(points) == 225  # 250 of articles − 25
    assert [h["at"] for h in o["history"] if h["status"] == "livree"] == sold  # the day of the sale does not move
    assert "edits" not in ok(api.as_(CLIENT).get(f"/api/orders/me/{o['id']}"))


def test_credit_collection_parcel_and_returns(api, goods):  # noqa: F811
    bag, belt = goods
    url, o = "/api/admin/credits", api.order((bag, 1))
    c = ok(api.post(url, json={"order_id": o["id"]}), 201)
    ok(api.post(f"{url}/{c['id']}/accept", json={"rev": c["rev"], "amount": 108, "mode": "libre", "notify": False}))
    o = edit(api, get(api, o), (0, 1), {"product_id": belt, "qty": 1})
    d = ok(api.get(f"{url}/{c['id']}"))
    assert (o["total"], d["order_total"], d["amount"], d["order"]["cash_due"]) == (158, 158, 108, 50)
    assert c["number"] in edit(api, o, (1, 1), code=409)["detail"]  # 58 DT, under the credit
    for s in ("en_preparation", "expediee", "livree"):
        api.status(o, s)
    hand = ok(api.get("/api/admin/finance/settlements"))["by_hand"]
    assert [x["amount"] for x in hand] == [50]
    o = ok(api.post(f"/api/admin/orders/{o['id']}/returns", json={"items": [{"index": 1, "qty": 1, "damaged": 0}]}))
    edit(api, o, (0, 2), code=409)  # a line returned stays
    held = api.stock(belt)
    o = edit(api, o, (0, 2), (1, 1))
    assert o["items"][1]["restocked_qty"] == 1 and api.stock(belt) == held and api.stock(bag) == 8
    ok(api.post(f"/api/admin/finance/orders/{o['id']}/collected", json={"collected": True, "method": "especes"}))
    assert "encaissée" in edit(api, get(api, o), (0, 3), (1, 1), code=409)["detail"]

    sent = api.order((bag, 1))
    api.parcel(sent, 0)
    assert "transporteur" in edit(api, sent, (0, 2), code=409)["detail"] and api.stock(bag) == 7
    assert edit(api, sent, (0, 1, "L"))["items"][0]["option"] == "L"  # the amount does not move
    gone = api.status(api.order((bag, 1)), "annulee")
    edit(api, gone, (0, 2), code=409)
    api.as_(CLIENT)
    edit(api, sent, (0, 2), code=403)
