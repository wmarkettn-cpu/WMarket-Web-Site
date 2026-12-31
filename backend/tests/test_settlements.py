# Carrier payments: parcels due, settlements, gap, cash received by hand
from concurrent.futures import ThreadPoolExecutor

try:
    from backend import server, settlements
    from backend.tests.mongo_api import ADMIN, BOSS, CLIENT, CUSTOMER, api, ok  # noqa: F401
except ModuleNotFoundError:
    import server
    import settlements
    from mongo_api import ADMIN, BOSS, CLIENT, CUSTOMER, api, ok  # noqa: F401


URL = "/api/admin/finance/settlements"
CFG = {"fee_delivered": 7, "fee_returned": 4, "alert_days": 7, "start_date": None}


def body(*parcels, amount=0):
    return {"date": "2026-01-05", "reference": "VIR 1", "amount": amount, "shipment_ids": [p["id"] for p in parcels]}


def test_barcodes_and_days():
    assert settlements.split_barcodes("123456789012, 123456789012\n999999999999;12") == ["123456789012", "999999999999"]
    assert settlements.day("2026-01-01T23:30:00+00:00") == "2026-01-02" and settlements.day("2026-01-01") == "2026-01-01"


def test_a_settlement_and_its_gap(api):
    p = api.product(stock=20)
    a, b, c = (api.order((p["id"], n)) for n in (1, 2, 1))
    pa, pb = api.parcel(a, 2, at="2025-01-01T10:00:00+00:00"), api.parcel(b, 2)
    back, on_the_way = api.parcel(c, 5), api.parcel(api.order((p["id"], 1)), 1)
    ok(api.put(f"{URL}/settings", json=CFG))
    o = ok(api.get(URL))
    due = a["total"] + b["total"]
    assert o["totals"]["due"] == due - 7 * 2 - 4 and o["totals"]["parcels"] == 2 and o["totals"]["returns"] == 1
    assert o["totals"]["late_count"] == 1 and o["totals"]["late"] == a["total"] and o["totals"]["to_mark"] == 2

    found = ok(api.post(f"{URL}/barcodes", json={"text": f"{pa['barcode']} {on_the_way['barcode']} 000000000000"}))
    assert [x["id"] for x in found["parcels"]] == [pa["id"]] and len(found["problems"]) == 2

    s = ok(api.post(URL, json=body(pa, pb, back, amount=due - 20)), 201)
    assert (s["expected"], s["gap"], s["fees"], s["count"]) == (due - 18, -2, 18, 3)
    assert api.post(URL, json=body(pa, amount=1)).status_code == 409
    after = ok(api.get(URL))
    assert not after["parcels"] and [x["id"] for x in after["settlements"]] == [s["id"]]
    assert len(ok(api.get(f"{URL}/{s['id']}"))["parcels"]) == 3
    # entered by mistake: the parcels are due again
    ok(api.delete(f"{URL}/{s['id']}"))
    assert len(ok(api.get(URL))["parcels"]) == 3
    assert api.delete(f"{URL}/{s['id']}").status_code == 404


def test_fees_typed_for_the_whole_settlement(api):
    assert settlements.share(10, [0, 0, 0]) == [3.333, 3.334, 3.333] and settlements.share(20, [7, 7, 4]) == [7.778, 7.778, 4.444]
    p = api.product(stock=20, purchase_price=60)
    a, b = api.order((p["id"], 1)), api.order((p["id"], 1))
    pa, pb = api.parcel(a, 2), api.parcel(b, 2)
    for o in (a, b):
        api.status(o, "livree")
    ok(api.put(f"{URL}/settings", json=CFG))
    due = a["total"] + b["total"]
    s = ok(api.post(URL, json={**body(pa, pb, amount=due - 25), "fees": 25}), 201)
    assert (s["fees"], s["expected"], s["gap"], [x["fee"] for x in s["parcels"]]) == (25, due - 25, 0, [12.5, 12.5])
    today = server.today_tn()
    fees = lambda: ok(api.get("/api/admin/finance/report", params={"start": today, "end": today}))["totals"]["fees"]
    assert fees() == 25
    ok(api.delete(f"{URL}/{s['id']}"))
    assert fees() == 14  # the rates again
    assert ok(api.post(URL, json={**body(pa, pb, amount=due), "fees": 0}), 201)["fees"] == 0
    assert api.post(URL, json={**body(pa, amount=1), "fees": -1}).status_code == 422


def test_orders_without_carrier_collected_in_a_lot(api):
    p = api.product(stock=20, purchase_price=60)
    a, b, c, shipped = (api.order((p["id"], 1)) for _ in range(4))
    for o in (a, b, shipped):
        api.status(o, "livree")
    api.parcel(shipped, 2)
    url, today = "/api/admin/finance/collections", server.today_tn()
    lot = lambda *orders, **kw: {"order_ids": [o["id"] for o in orders], "date": today, "method": "virement", "note": " lot 1 ", "fees": 15, **kw}
    profit = lambda: ok(api.get("/api/admin/finance/report", params={"start": today, "end": today}))["totals"]["profit"]
    before = profit()
    assert api.post(url, json=lot(a, c)).status_code == 409  # c is not delivered
    assert api.post(url, json=lot(a, shipped)).status_code == 409  # paid to the carrier
    assert api.post(url, json=lot(a, date="2999-01-01")).status_code == 400
    assert len(ok(api.get(URL))["by_hand"]) == 2 and not ok(api.get(URL))["collected"]  # nothing kept of the refused ones
    done = ok(api.post(url, json=lot(a, b, a)), 201)
    assert (done["count"], done["amount"], done["net"]) == (2, a["total"] + b["total"], a["total"] + b["total"] - 15)
    view = ok(api.get(URL))
    assert not view["by_hand"] and {(x["lot"], x["fee"], x["method"], x["note"]) for x in view["collected"]} == {(done["id"], 7.5, "virement", "lot 1")}
    assert profit() == before - 15
    assert api.post(url, json=lot(a)).status_code == 409  # twice
    assert ok(api.delete(f"{url}/{done['id']}")) == {"count": 2} and len(ok(api.get(URL))["by_hand"]) == 2 and profit() == before
    assert api.delete(f"{url}/{done['id']}").status_code == 404
    with ThreadPoolExecutor(6) as pool:
        codes = sorted(r.status_code for r in pool.map(lambda _: api.post(url, json=lot(a, b)), range(6)))
    assert codes.count(201) <= 1 and len({x["lot"] for x in ok(api.get(URL))["collected"]}) == codes.count(201)
    assert api.as_(CLIENT).post(url, json=lot(a)).status_code == 403


def test_a_refused_settlement_keeps_no_parcel(api):
    p = api.product(stock=20)
    good, not_delivered = api.parcel(api.order((p["id"], 1)), 2), api.parcel(api.order((p["id"], 1)), 1)
    assert api.post(URL, json=body(good, not_delivered)).status_code == 409
    assert [x["id"] for x in ok(api.get(URL))["parcels"]] == [good["id"]]


def test_two_settlements_at_once_for_one_parcel(api):
    s = api.parcel(api.order((api.product()["id"], 1)), 2)
    with ThreadPoolExecutor(6) as pool:
        codes = sorted(r.status_code for r in pool.map(lambda _: api.post(URL, json=body(s, amount=10)), range(6)))
    assert codes == [201] + [409] * 5 and len(ok(api.get(URL))["settlements"]) == 1


def test_cash_received_without_the_carrier(api):
    p = api.product(stock=20)
    o, shipped = api.order((p["id"], 1)), api.order((p["id"], 1))
    assert api.post(f"/api/admin/finance/orders/{o['id']}/collected", json={"collected": True}).status_code == 404  # not delivered
    for x in (o, shipped):
        api.status(x, "livree")
    api.parcel(shipped, 2)
    assert [x["order_id"] for x in ok(api.get(URL))["by_hand"]] == [o["id"]]
    ok(api.post(f"/api/admin/finance/orders/{o['id']}/collected", json={"collected": True}))
    assert not ok(api.get(URL))["by_hand"]
    ok(api.post(f"/api/admin/finance/orders/{o['id']}/collected", json={"collected": False}))
    assert len(ok(api.get(URL))["by_hand"]) == 1


def test_collected_at_the_shop_before_any_delivery(api):
    p = api.product(stock=20)
    o = api.order((p["id"], 1))
    url = f"/api/admin/finance/orders/{o['id']}/collected"
    pay = {"collected": True, "deliver": True, "method": "virement", "date": "2026-01-05", "note": " reçu 12 "}
    assert api.post(url, json={**pay, "date": "2999-01-01"}).status_code == 400
    done = ok(api.post(url, json=pay))
    c = done["cash_collected"]
    assert done["status"] == "livree" and (c["amount"], c["method"], c["date"], c["note"]) == (o["total"], "virement", "2026-01-05", "reçu 12")
    assert api.post(url, json=pay).status_code == 409  # twice
    view = ok(api.get(URL))
    assert not view["by_hand"] and [(x["order_id"], x["amount"]) for x in view["collected"]] == [(o["id"], o["total"])]
    api.status(o, "annulee", 409)  # the money first
    assert ok(api.post(url, json={"collected": False}))["cash_collected"] is None
    assert not ok(api.get(URL))["collected"]
    api.status(o, "annulee")
    assert api.post(url, json=pay).status_code == 409


def test_no_delivery_fee_when_the_client_comes_to_the_shop(api):
    p = api.product(stock=1)
    o = api.order((p["id"], 1))
    url = f"/api/admin/finance/orders/{o['id']}/collected"
    done = ok(api.post(url, json={"collected": True, "deliver": True, "pickup": True}))
    assert o["delivery_fee"] > 0 and (done["delivery_fee"], done["total"], done["cash_collected"]["amount"]) == (0, o["subtotal"], o["subtotal"])
    back = ok(api.post(url, json={"collected": False}))
    assert (back["delivery_fee"], back["total"], back["status"]) == (o["delivery_fee"], o["total"], "livree")


def test_nothing_is_collected_when_the_stock_is_short(api):
    p = api.product(stock=1)
    o = ok(api.post("/api/admin/orders", json={"items": [{"product_id": p["id"], "qty": 1}], "notify": False, "customer": CUSTOMER}), 201)
    api.order((p["id"], 1))
    assert api.post(f"/api/admin/finance/orders/{o['id']}/collected", json={"collected": True, "deliver": True, "pickup": True}).status_code == 400
    now = ok(api.get("/api/admin/orders", params={"q": o["number"]}))[0]
    assert (now["status"], now["total"], now["cash_collected"]) == ("en_attente", o["total"], None)


def test_the_carrier_collects_its_parcels(api):
    p = api.product(stock=20)
    pay = {"collected": True, "deliver": True}
    shipped, back = api.order((p["id"], 1)), api.order((p["id"], 1))
    api.parcel(shipped, 1), api.parcel(back, 5)
    assert api.post(f"/api/admin/finance/orders/{shipped['id']}/collected", json=pay).status_code == 409
    assert ok(api.get("/api/admin/orders", params={"q": shipped["number"]}))[0]["status"] == "confirmee"
    ok(api.post(f"/api/admin/finance/orders/{back['id']}/collected", json=pay))  # came back, then taken at the shop


def test_two_collections_at_once(api):
    o = api.order((api.product()["id"], 1))
    api.status(o, "livree")
    with ThreadPoolExecutor(6) as pool:
        codes = sorted(r.status_code for r in pool.map(lambda _: api.post(f"/api/admin/finance/orders/{o['id']}/collected", json={"collected": True}), range(6)))
    assert codes == [200] + [409] * 5


def test_nothing_before_the_start_date(api):
    api.parcel(api.order((api.product()["id"], 1)), 2, at="2025-01-01T10:00:00+00:00")
    ok(api.put(f"{URL}/settings", json={**CFG, "start_date": "2025-06-01"}))
    assert not ok(api.get(URL))["parcels"]
    assert api.put(f"{URL}/settings", json={**CFG, "start_date": "2025-02-31"}).status_code == 400


def test_deleting_an_order_erases_its_money(api):
    p = api.product(stock=20)
    a, b, c = (api.order((p["id"], n)) for n in (1, 2, 1))
    pa, pb = api.parcel(a, 2), api.parcel(b, 2)
    ok(api.put(f"{URL}/settings", json=CFG))
    due = a["total"] + b["total"] - 14
    s = ok(api.post(URL, json=body(pa, pb, amount=due - 2)), 201)
    ok(api.post(f"/api/admin/finance/orders/{c['id']}/collected", json={"collected": True, "deliver": True}))

    def erase(o):
        url = f"/api/admin/orders/{o['id']}"
        seen = ok(api.as_(BOSS).get(f"{url}/delete-preview"))
        ok(api.request("DELETE", url, json={"reason": "essai", "force": True}))
        api.as_(ADMIN)
        return seen
    seen = erase(c)
    assert (seen["cash_collected"], seen["settled_parcels"]) == (c["total"], 0) and not ok(api.get(URL))["collected"]
    assert erase(a)["settled_parcels"] == 1
    left = ok(api.get(f"{URL}/{s['id']}"))
    assert [x["id"] for x in left["parcels"]] == [pb["id"]]
    assert (left["count"], left["expected"], left["amount"], left["gap"]) == (1, b["total"] - 7, b["total"] - 9, -2)
    erase(b)
    view = ok(api.get(URL))
    assert not view["settlements"] and not view["parcels"]


def test_a_preorder_forgets_a_deleted_order(api):
    o = api.order((api.product()["id"], 1))

    async def link():
        await server.db.preorders.insert_one({"id": "pre1", "number": "P1", "status": "convertie", "order": {"id": o["id"], "number": o["number"]}})
        await server.db.orders.update_one({"id": o["id"]}, {"$set": {"preorder": {"id": "pre1", "number": "P1"}}})

    async def read():
        return await server.db.preorders.find_one({"id": "pre1"}, {"_id": 0, "order": 1})
    api.run(link)
    ok(api.as_(BOSS).request("DELETE", f"/api/admin/orders/{o['id']}", json={"reason": "essai"}))
    assert api.run(read) == {"order": None}


def test_an_order_opened_from_its_number(api):  # noqa: F811
    o = api.order((api.product()["id"], 1))
    x = ok(api.get(f"/api/admin/orders/{o['id']}"))
    assert x["number"] == o["number"] and "costs" not in x and x["risk"] == ok(api.get("/api/admin/orders"))[0]["risk"]
    assert api.get("/api/admin/orders/nope").status_code == 404
    assert "counts" in ok(api.get("/api/admin/orders/summary"))  # the fixed routes come first
    assert api.as_(CLIENT).get(f"/api/admin/orders/{o['id']}").status_code == 403
