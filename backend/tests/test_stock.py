# Stock moves, returns put back in stock, receptions and inventory
from concurrent.futures import ThreadPoolExecutor

try:
    from backend import purchases, server, stock
    from backend.tests.mongo_api import ADMIN, BOSS, CLIENT, PREP, api, ok  # noqa: F401
except ModuleNotFoundError:
    import purchases
    import server
    import stock
    from mongo_api import ADMIN, BOSS, CLIENT, PREP, api, ok  # noqa: F401


# ---------- Rules ----------
def test_units_held_leave_out_what_came_back():
    items = [{"product_id": "a", "qty": 3, "restocked_qty": 1, "damaged_qty": 1}, {"product_id": "a", "qty": 2},
             {"product_id": "b", "qty": 2, "returned_qty": 1}]  # returned before stock was followed: never put back
    assert stock.held_units({"items": items}) == {"a": 3, "b": 2}


def test_return_changes():
    assert stock.return_changes({"qty": 3}, 2, 1) == {"returned_qty": 2, "damaged_qty": 1, "restocked_qty": 1}
    assert stock.return_changes({"qty": 3}, 1, 5)["damaged_qty"] == 1
    old = {"qty": 3, "returned_qty": 1}  # an old return stays out of the stock, a new one goes in
    assert stock.return_changes(old, 1, 0)["restocked_qty"] == 0 and stock.return_changes(old, 2, 0)["restocked_qty"] == 1


def test_average_cost():
    assert stock.average_cost({"stock": 2, "purchase_price": 60}, 2, 80) == 70
    assert stock.average_cost({"stock": 0, "purchase_price": 60}, 2, 80) == 80
    assert stock.average_cost({"stock": 2, "purchase_price": None}, 2, 80) == 80
    assert stock.average_cost({"stock": 2, "purchase_price": 60}, 2, None) == 60


# ---------- API ----------
def moves(api, **params):
    return [(m["delta"], m["stock_after"], m["reason"]) for m in ok(api.get("/api/admin/stock/moves", params=params))["items"]][::-1]


def test_every_change_leaves_a_line(api):
    p = api.product()
    o = api.order((p["id"], 2))
    api.status(o, "annulee")
    body = {"name": "Sac", "category": "mode", "price": 100, "stock": 8}
    ok(api.put(f"/api/admin/products/{p['id']}", json=body))
    ok(api.post("/api/admin/stock/adjust", json={"product_id": p["id"], "delta": -1, "reason": "perte", "note": "cassé"}))
    assert moves(api, product_id=p["id"]) == [(5, 5, "creation"), (-2, 3, "vente"), (2, 5, "annulation"), (3, 8, "correction"), (-1, 7, "perte")]
    assert moves(api, q=o["number"]) == [(-2, 3, "vente"), (2, 5, "annulation")] and moves(api, reason="perte") == [(-1, 7, "perte")]
    adjust = {"product_id": p["id"], "reason": "perte", "note": "abc"}
    assert api.post("/api/admin/stock/adjust", json={**adjust, "delta": 1}).status_code == 400
    assert api.post("/api/admin/stock/adjust", json={**adjust, "delta": -99}).status_code == 409
    assert api.post("/api/admin/stock/adjust", json={**adjust, "product_id": "nope", "delta": -1}).status_code == 404
    assert api.stock(p["id"]) == 7


def test_a_sale_made_while_the_form_is_open_is_not_erased(api):
    p = api.product()
    api.order((p["id"], 2))
    body = {"name": "Sac 2", "category": "mode", "price": 90, "stock": 5, "stock_seen": 5}
    saved = ok(api.put(f"/api/admin/products/{p['id']}", json=body))
    assert (saved["stock"], saved["name"], saved["price"]) == (3, "Sac 2", 90) and api.stock(p["id"]) == 3
    assert ok(api.put(f"/api/admin/products/{p['id']}", json={**body, "stock": 9}))["stock"] == 9  # typed: applied


def test_return_then_cancel_or_delete_never_counts_twice(api):
    p = api.product(stock=10)
    o = api.status(api.order((p["id"], 4)), "livree")
    o = api.returns(o, (0, 2, 1))  # 2 back, 1 of them damaged
    assert api.stock(p["id"]) == 7 and (o["items"][0]["restocked_qty"], o["items"][0]["damaged_qty"]) == (1, 1)
    api.returns(o, (0, 2, 1))  # saved again: nothing moves
    assert api.stock(p["id"]) == 7
    api.status(o, "annulee")
    assert api.stock(p["id"]) == 9  # everything but the damaged one
    api.status(o, "confirmee")
    assert api.stock(p["id"]) == 7
    api.status(o, "annulee")
    p2 = api.product("B", stock=10)
    o2 = api.returns(api.status(api.order((p2["id"], 3)), "livree"), (0, 1, 0))
    api.as_(BOSS)
    assert ok(api.get(f"/api/admin/orders/{o2['id']}/delete-preview"))["stock_units"] == 2
    ok(api.request("DELETE", f"/api/admin/orders/{o2['id']}", json={"reason": "essai", "restock": True}))
    assert api.stock(p2["id"]) == 10


def test_correcting_a_return(api):
    p = api.product(stock=2)
    o = api.returns(api.status(api.order((p["id"], 2)), "livree"), (0, 2, 0))
    assert api.stock(p["id"]) == 2
    api.returns(o, (0, 0, 0))
    assert api.stock(p["id"]) == 0
    api.returns(o, (0, 2, 0))
    api.order((p["id"], 2))  # sold again: the return cannot be undone any more
    assert "revendu" in api.returns(o, (0, 0, 0), code=409)["detail"] and api.stock(p["id"]) == 0


def test_same_return_saved_twice_at_once(api):
    p = api.product(stock=10)
    o = api.status(api.order((p["id"], 5)), "livree")
    body = {"items": [{"index": 0, "qty": 3}]}
    with ThreadPoolExecutor(4) as pool:
        codes = list(pool.map(lambda _: api.post(f"/api/admin/orders/{o['id']}/returns", json=body).status_code, range(4)))
    assert set(codes) <= {200, 409} and 200 in codes and api.stock(p["id"]) == 8


def test_confirmation_is_all_or_nothing(api):
    a, b = api.product("A", stock=5), api.product("B", stock=1)
    o = ok(api.post("/api/admin/orders", json={"items": [{"product_id": a["id"], "qty": 2}, {"product_id": b["id"], "qty": 1}], "notify": False,
                    "customer": {"full_name": "Hela", "phone": "22333444", "city": "Tunis", "address": "5 rue X"}}), 201)
    api.order((b["id"], 1))
    assert "B" in api.status(o, "confirmee", code=400)["detail"]
    assert api.stock(a["id"]) == 5 and api.stock(b["id"]) == 0


def test_receive_updates_cost_and_purchase_order(api):
    p = api.product(purchase_price=60)
    po = ok(api.post("/api/admin/purchase-orders", json={"product_ids": [p["id"]]}), 201)
    api.order((p["id"], 3))
    r = ok(api.post("/api/admin/stock/receive", json={"product_id": p["id"], "qty": 2, "unit_cost": 80}))
    assert r["stock"] == 4 and r["purchase_price"] == 70  # 2 at 60 + 2 at 80
    line = ok(api.get(f"/api/admin/purchase-orders/{po['id']}"))["products"][0]
    assert line["purchase_qty"] == 7 and line["purchase_total"] == 460  # 5 × 60 + 2 × 80: what was really paid
    fixed = ok(api.patch(f"/api/admin/purchase-orders/{po['id']}/products/{p['id']}", json={"purchase_price": 50, "purchase_qty": 7}))
    assert fixed["products"][0]["purchase_total"] == 350  # typed by hand: replaces it
    api.as_(PREP)
    assert api.post("/api/admin/stock/receive", json={"product_id": p["id"], "qty": 1, "unit_cost": 5}).status_code == 403
    r = ok(api.post("/api/admin/stock/receive", json={"product_id": p["id"], "qty": 1}))
    assert r == {"id": p["id"], "name": "Sac", "stock": 5}


def test_receptions_at_the_same_time_are_all_counted(api):
    p = api.product(purchase_price=60, stock=0)
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(lambda _: ok(api.post("/api/admin/stock/receive", json={"product_id": p["id"], "qty": 2, "unit_cost": 60})), range(3)))
    assert api.stock(p["id"]) == 6


def test_inventory_refuses_a_stock_that_changed(api):
    a, b, c = api.product("A"), api.product("B"), api.product("C")
    api.order((b["id"], 1))
    out = ok(api.post("/api/admin/stock/inventory", json={"items": [
        {"product_id": a["id"], "expected": 5, "counted": 3}, {"product_id": b["id"], "expected": 5, "counted": 5 - 2},
        {"product_id": c["id"], "expected": 5, "counted": 5}]}))
    assert [x["name"] for x in out["applied"]] == ["A"] and out["unchanged"] == 1
    assert out["conflicts"] == [{"product_id": b["id"], "name": "B", "stock": 4}]
    assert (api.stock(a["id"]), api.stock(b["id"])) == (3, 4)


def test_costs_are_frozen_and_never_sent(api):
    p = api.product(purchase_price=60)
    o = api.order((p["id"], 1))
    assert "costs" not in o and all("costs" not in x for x in ok(api.get("/api/admin/orders")))
    saved = api.run(server.db.orders.find_one, {"id": o["id"]})
    assert saved["costs"] == {p["id"]: 60}
    api.as_(PREP)
    assert "purchase" not in api.get("/api/admin/products").text and "purchase" not in api.get(f"/api/admin/products/{p['id']}").text
    api.as_(CLIENT)
    mine = ok(api.post("/api/orders", json={"items": [{"product_id": p["id"], "qty": 1}], "customer": {"full_name": "Sami", "phone": "20000000",
                       "city": "Tunis", "address": "5 rue X"}}))
    api.as_(ADMIN).status(mine, "confirmee")
    api.as_(CLIENT)
    for path in ("/api/orders/me", f"/api/orders/me/{mine['id']}", "/api/products"):
        text = api.get(path).text
        assert "costs" not in text and "purchase" not in text


def test_purchase_total_without_reception_is_unchanged():
    x = purchases.product_line({"id": "p", "stock": 3, "purchase_price": 60, "purchase_qty": 5}, [])
    assert x["purchase_total"] == 300
