# The stock of a cart: what an order confirmed by the shop took is no longer available to the other carts
try:
    from backend.tests.mongo_api import ADMIN, CLIENT, CUSTOMER, api, ok  # noqa: F401
except ModuleNotFoundError:
    from mongo_api import ADMIN, CLIENT, CUSTOMER, api, ok  # noqa: F401


def cart(api, *ids):
    return ok(api.get("/api/cart", params={"id": ids}))


def test_a_confirmed_order_empties_the_stock_of_the_other_carts(api):
    p, other = api.product(stock=1), api.product("Casque", stock=3)
    ids = (p["id"], other["id"])
    line = {"product_id": p["id"], "qty": 1, "option": ""}
    o = ok(api.as_(CLIENT).post("/api/orders", json={"items": [line], "customer": CUSTOMER}))
    assert cart(api, *ids)[p["id"]] == {"price": 100, "stock": 1}  # not confirmed yet: still for sale
    api.as_(ADMIN).status(o, "confirmee")
    assert {k: v["stock"] for k, v in cart(api, *ids).items()} == {p["id"]: 0, other["id"]: 3}
    api.status(o, "annulee")
    assert cart(api, *ids)[p["id"]]["stock"] == 1


def test_products_no_longer_sold(api):
    hidden, archived = api.product(status="inactive"), api.product("Casque")
    api.set("products", {"id": archived["id"]}, {"status": "archived"})
    assert cart(api, hidden["id"], archived["id"], "nope") == {hidden["id"]: {"price": 100, "stock": 0}}
    assert cart(api) == {}
    assert api.get("/api/cart", params={"id": ["x"] * 61}).status_code == 422
