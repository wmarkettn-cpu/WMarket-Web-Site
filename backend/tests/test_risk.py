# Clients who refuse their parcels


try:
    from backend import risk, server
    from backend.tests.mongo_api import ADMIN, CLIENT, CUSTOMER, api, ok  # noqa: F401
except ModuleNotFoundError:
    import risk
    import server
    from mongo_api import ADMIN, CLIENT, CUSTOMER, api, ok  # noqa: F401


def test_levels():
    assert [risk.level(*x) for x in ((3, 0), (0, 1), (5, 1), (1, 2), (2, 2), (3, 2))] == ["", "warn", "warn", "high", "high", "warn"]
    assert risk.phone_key("+216 22 333 444") == risk.phone_key("22333444") == "22333444" and risk.phone_key("12") is None


def test_same_phone_written_differently(api):
    p = api.product(stock=20)
    a, b, c = (api.order((p["id"], 1), phone=x) for x in ("22333444", "+216 22 333 444", "22 333 444"))
    other = api.order((p["id"], 1), phone="55666777")
    api.parcel(a, 5)
    api.parcel(b, 30)
    api.parcel(c, 2)
    api.parcel(other, 2)
    found = {o["id"]: o["risk"] for o in ok(api.get("/api/admin/orders"))}
    assert found[a["id"]] == found[c["id"]] == {"delivered": 1, "returned": 2, "level": "high"} and found[other["id"]] is None
    assert api.order((p["id"], 1))["risk"]["returned"] == 2  # seen as soon as the order is entered


def test_old_orders_and_nothing_for_the_client(api):
    p = api.product(stock=20)
    o = ok(api.as_(CLIENT).post("/api/orders", json={"items": [{"product_id": p["id"], "qty": 1}], "customer": CUSTOMER}))
    api.parcel(o, 5)

    async def forget():
        await server.db.orders.update_many({}, {"$unset": {"phone_key": ""}})
        return await risk.backfill(server.db), await risk.backfill(server.db)
    assert api.run(forget) == (1, 0)
    assert ok(api.as_(ADMIN).get("/api/admin/orders"))[0]["risk"]["level"] == "warn"
    api.set("orders", {}, {"cash_collected": {"by": "x"}, "costs": {"a": 1}})
    mine = api.as_(CLIENT).get("/api/orders/me").text
    assert o["number"] in mine
    for word in ("risk", "phone_key", "cash_collected", "costs"):
        assert word not in mine and word not in str(o)
