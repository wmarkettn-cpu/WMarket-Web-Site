# Products cashed in: they leave the next calculations, are never taken twice, and come back when the closing is undone
import io
import zipfile

import pytest

try:
    from backend import closings, purchases, server
    from backend.tests.mongo_api import ADMIN, PREP, api, ok  # noqa: F401
except ModuleNotFoundError:
    import closings
    import purchases
    import server
    from mongo_api import ADMIN, PREP, api, ok  # noqa: F401

URL = "/api/admin/closings"


def plan(*ids, **kw):
    return {"product_ids": list(ids), "date": server.today_tn(), **kw}


def cash(api, *ids, code=201, expected=None, **kw):
    if expected is None:
        expected = ok(api.post(f"{URL}/preview", json={k: v for k, v in plan(*ids, **kw).items() if k not in ("shares", "person", "label", "note")}))["totals"]["amount"]
    return ok(api.post(URL, json={"person": "Hela", "expected": expected, **plan(*ids, **kw)}), code)


def collect(api, o):
    return ok(api.post(f"/api/admin/finance/orders/{o['id']}/collected", json={"collected": True, "method": "especes"}))


def deliver(api, o, paid=True):
    for s in ("en_preparation", "expediee", "livree"):
        api.status(o, s)
    if paid:
        collect(api, o)


@pytest.fixture
def shop(api):  # noqa: F811
    """bag: 10 bought at 60, 3 delivered and 1 only confirmed, sold 100. belt: 2 bought at 20, both delivered, sold 50."""
    bag, belt = api.product(price=100, stock=10, purchase_price=60), api.product("Ceinture", price=50, stock=2, purchase_price=20)
    po = ok(api.post("/api/admin/purchase-orders", json={"supplier": "Ali", "status": "recu", "product_ids": [bag["id"], belt["id"]]}), 201)
    first = api.order((bag["id"], 3), (belt["id"], 2))
    deliver(api, first)
    second = api.order((bag["id"], 1))
    return {"bag": bag["id"], "belt": belt["id"], "po": po["id"], "first": first, "second": second}


def books(api, shop):
    b = ok(api.get(f"/api/admin/purchase-orders/{shop['po']}"))
    t = [purchases.totals(closings.book(b["products"], k)) for k in ("open", "cashed")]
    assert all(x["profit"] == x["revenue"] - x["sold_cost"] for x in t)
    return tuple((x["units"], x["sold_units"], x["revenue"], x["profit"]) for x in t)


def test_what_is_cashed_in_leaves_the_next_calculation(api, shop):  # noqa: F811
    assert books(api, shop) == ((12, 6, 500, 220), (0, 0, 0, 0))
    todo = {x["name"]: x for x in ok(api.get(URL))["ready"]}  # what the filters of the page need
    assert todo["Ceinture"]["supplier"] == "Ali" and todo["Ceinture"]["purchase_order"].startswith("BC-") and todo["Ceinture"]["category_name"]
    assert (todo["Sac"]["ready"]["qty"], todo["Sac"]["ready"]["waiting"], todo["Sac"]["ready"]["amount"], todo["Sac"]["ready"]["profit"]) == (3, 1, 300, 120)
    r = cash(api, shop["bag"], shop["belt"], deduction=30, label="Cloture 2026", shares=[{"name": "Ali", "percent": 60}, {"name": "Sami", "percent": 40}])
    assert r["totals"] == {"products": 2, "qty": 5, "amount": 400, "cost": 220, "profit": 180, "deduction": 30, "net": 150}
    assert [s["amount"] for s in r["shares"]] == [90, 60] and r["person"] == "Hela" and r["by"] == "admin@x.tn" and r["number"].endswith("-01")
    assert books(api, shop) == ((7, 1, 100, 40), (5, 5, 400, 180))  # the confirmed order waits; the belt is over
    p = {x["id"]: x for x in ok(api.get(f"/api/admin/purchase-orders/{shop['po']}"))["products"]}
    assert p[shop["belt"]]["finished"] and p[shop["belt"]]["closing"]["person"] == "Hela" and not p[shop["bag"]]["finished"] and p[shop["bag"]]["ready"]["waiting"] == 1
    s = ok(api.get("/api/admin/products/stats"))
    assert (s["sold_units"], s["revenue"], s["profit"], s["cashed"]["profit"]) == (6, 100, 40, 180)
    deliver(api, shop["second"])
    assert cash(api, shop["bag"])["totals"]["amount"] == 100  # only the new sale
    assert ok(api.get(f"{URL}/defaults"))["shares"] == [{"name": "Ali", "percent": 60}, {"name": "Sami", "percent": 40}]
    listed = ok(api.get(URL))
    assert len(listed["items"]) == 2 and listed["ready"] == []


def test_an_order_not_paid_in_full_is_not_cashed_in(api, shop):  # noqa: F811
    credits = "/api/admin/credits"

    def ready(pid=shop["bag"]):
        return next((x["ready"] for x in ok(api.get(URL))["ready"] if x["id"] == pid), None)
    # Delivered by hand, 308 DT with the delivery: 200 on credit, 108 at the door
    o = api.order((shop["bag"], 3))
    total = o["total"]
    c = ok(api.post(credits, json={"order_id": o["id"]}), 201)
    c = ok(api.post(f"{credits}/{c['id']}/accept", json={"rev": c["rev"], "amount": 200, "mode": "libre", "notify": False}))
    r = ready()
    assert (r["qty"], r["waiting"], r["unpaid"]) == (3, 1, 3)  # before the delivery too: the option « undelivered » would not take it
    deliver(api, o, paid=False)
    r = ready()
    assert (r["qty"], r["amount"], r["unpaid"]) == (3, 300, 3)
    assert r["all"] == {"qty": 7, "amount": 700, "cost": 420, "profit": 280}  # all that is sold and not cashed in, paid or not
    assert [(d["number"], d["credit"]["number"], d["credit"]["rest"], d["cash"]) for d in r["debts"]] == [(o["number"], c["number"], 200, total - 200)]
    p = ok(api.post(f"{URL}/preview", json=plan(shop["bag"], undelivered=True)))
    assert p["totals"]["qty"] == 4 and p["unpaid"] == {"qty": 3, "orders": 1, "credit": 200, "cash": total - 200, "total": total}
    hand = next(x for x in ok(api.get("/api/admin/finance/settlements"))["by_hand"] if x["order_id"] == o["id"])
    assert hand["amount"] == total - 200 and hand["credit"]["rest"] == 200
    cash(api, shop["bag"], undelivered=True)
    assert "pas tout payé" in cash(api, shop["bag"], code=409)["detail"] and ready()["unpaid"] == 3
    # The cash, then the credit in two times: the sale is free with the last payment only
    collect(api, o)
    assert ready()["debts"][0]["cash"] == 0 and ready()["count"] == 0
    for amount, left in ((150, 50), (50, None)):
        c = ok(api.post(f"{credits}/{c['id']}/payments", json={"rev": c["rev"], "amount": amount, "date": server.today_tn(), "method": "especes", "notify": False}), 201)
        assert ready()["debts"][0]["credit"]["rest"] == left if left else ready()["qty"] == 3 and ready()["unpaid"] == 0
    assert cash(api, shop["bag"])["totals"]["amount"] == 300


def test_what_the_carrier_delivered_is_paid(api, shop):  # noqa: F811
    o = api.order((shop["bag"], 1))
    api.parcel(o, 2)
    deliver(api, o, paid=False)
    assert next(x["ready"] for x in ok(api.get(URL))["ready"] if x["id"] == shop["bag"])["qty"] == 4


def test_nothing_left_changed_sales_and_wrong_shares_are_refused(api, shop):  # noqa: F811
    assert "changé" in cash(api, shop["bag"], code=409, expected=1)["detail"]
    for shares in ([{"name": "Ali", "percent": 60}], [{"name": " ", "percent": 100}], [{"name": "Ali", "percent": 50}, {"name": "ali", "percent": 50}]):
        cash(api, shop["bag"], code=400, shares=shares)
    cash(api, shop["bag"], code=400, date="2999-01-01", expected=0)
    assert "Aucune vente" in cash(api, shop["bag"], code=409, date="2020-01-01")["detail"]  # delivered later: for the next time
    cash(api, shop["bag"])
    assert "Aucune vente" in cash(api, shop["bag"], code=409)["detail"]
    assert api.as_(PREP).get(URL).status_code == 403


def test_a_product_without_its_price_is_not_cashed_in(api):  # noqa: F811
    p = api.product(price=100, stock=5)
    deliver(api, api.order((p["id"], 1)))
    assert "prix d'achat manquant" in cash(api, p["id"], code=409)["detail"]
    out = api.product("Hors site", stock=3, purchase_price=10, purchase_sold=2, purchase_sold_price=25)
    assert cash(api, out["id"])["totals"]["profit"] == 30


def test_a_return_after_the_closing_is_taken_off_the_next_one(api, shop):  # noqa: F811
    cash(api, shop["bag"], shop["belt"])
    api.set("orders", {"id": shop["first"]["id"], "items.product_id": shop["bag"]}, {"items.$.returned_qty": 1})
    r = cash(api, shop["bag"])
    assert (r["totals"]["qty"], r["totals"]["amount"], r["totals"]["profit"]) == (-1, -100, -40)
    assert books(api, shop)[1] == (4, 4, 300, 140)


def test_undelivered_orders_on_request_then_cancelled(api, shop):  # noqa: F811
    assert cash(api, shop["bag"], undelivered=True)["totals"]["qty"] == 4
    api.status(shop["second"], "annulee")
    assert cash(api, shop["bag"])["totals"]["amount"] == -100


def test_undoing_a_closing_brings_its_sales_back(api, shop):  # noqa: F811
    before = books(api, shop)
    first = cash(api, shop["bag"], shop["belt"])
    assert ok(api.get(f"{URL}/{first['id']}"))["lines"][0]["purchase_order"].startswith("BC-")
    ok(api.delete(f"{URL}/{first['id']}"))
    assert books(api, shop) == before and api.get(f"{URL}/{first['id']}").status_code == 404
    assert cash(api, shop["bag"], shop["belt"])["number"].endswith("-02")  # a number is never given twice


def test_two_people_cannot_cash_in_the_same_sale(api, shop):  # noqa: F811
    async def twice():
        await server.db.closing_items.create_index([("product_id", 1), ("order_id", 1), ("seq", 1)], unique=True, name="sale")
        body = server.ClosingPlanIn(**plan(shop["bag"], shop["belt"]))
        a, b = await server.closing_plan(body, []), await server.closing_plan(body, [])
        info = {"date": body.date, "person": "Hela", "label": "", "note": "", "undelivered": False}
        await closings.create(server.db, a, info, "a")
        try:
            await closings.create(server.db, b, info, "b")
        except closings.ClosingError as e:
            assert e.status == 409
        return await server.db.closings.count_documents({}), await server.db.closing_items.count_documents({})
    assert api.run(twice) == (1, 2)


def test_the_report_only_has_the_products_asked(api, shop):  # noqa: F811
    cash(api, shop["belt"])
    over = ok(api.get("/api/admin/purchase-orders"))["items"][0]
    assert over["totals"]["sold_cost"] == 280 and {x["name"]: x["finished"] for x in over["lines"]} == {"Sac": False, "Ceinture": True}

    def report(book, *ids, kind="xlsx"):
        r = api.post("/api/admin/purchase-orders/report", json={"product_ids": list(ids), "book": book, "format": kind, "filters": "Vendu"})
        if kind == "pdf" or r.status_code != 200:
            return r
        with zipfile.ZipFile(io.BytesIO(r.content)) as z:
            return z.read("xl/sharedStrings.xml").decode() + z.read("xl/worksheets/sheet1.xml").decode()
    xml = report("all", shop["bag"], shop["belt"])
    assert [w for w in ("Prix d'achat", "Vendu en partie", "encaissé : 2", "<v>280", "<v>500") if w not in xml] == []
    both = [report("all", *ids) for ids in ((shop["bag"], shop["belt"]), (shop["belt"], shop["bag"]))]
    assert [x.index("Sac") < x.index("Ceinture") for x in both] == [True, False]  # in the order of the page
    assert "Ceinture" not in report("all", shop["bag"]) and "Ceinture" not in report("open", shop["bag"], shop["belt"])
    assert report("open", shop["belt"]).status_code == 404 and report("all", shop["bag"], kind="pdf").content.startswith(b"%PDF")
    api.as_(PREP)
    assert report("all", shop["bag"]).status_code == 403


def test_paid_closings(api, shop):  # noqa: F811
    a, b = cash(api, shop["bag"]), cash(api, shop["belt"])
    today = server.today_tn()

    def pay(*ids, code=200, **kw):
        return ok(api.post(f"{URL}/paid", json={"ids": list(ids), **kw}), code)

    def paid():
        return {x["id"]: x.get("paid") for x in ok(api.get(URL))["items"]}
    assert pay(a["id"], a["id"], "nope", date=today) == {"changed": 1}
    p = paid()
    assert (p[a["id"]]["date"], p[a["id"]]["user_id"], p[a["id"]]["email"]) == (today, "a1", "admin@x.tn") and not p[b["id"]]
    assert pay(a["id"], b["id"], date="2026-01-02") == {"changed": 1}  # the first payment keeps its day
    assert [paid()[x["id"]]["date"] for x in (a, b)] == [today, "2026-01-02"]
    assert "payée" in ok(api.delete(f"{URL}/{a['id']}"), 409)["detail"] and ok(api.get(f"{URL}/{a['id']}"))["paid"]
    pay(a["id"], code=400, date="2999-01-01")
    assert pay(a["id"]) == {"changed": 1} and pay(a["id"]) == {"changed": 0} and not paid()[a["id"]]
    ok(api.delete(f"{URL}/{a['id']}"))
    assert api.as_(PREP).post(f"{URL}/paid", json={"ids": [b["id"]], "date": today}).status_code == 403


def ready_of(api, pid):
    return next((x["ready"] for x in ok(api.get(URL))["ready"] if x["id"] == pid), None)


def test_a_sale_outside_the_site_put_in_an_order_is_not_taken_off(api):  # noqa: F811
    bag = api.product("Robe", price=80, stock=0, purchase_price=30, purchase_sold=2, purchase_sold_price=70)["id"]
    other = api.product(stock=5, purchase_price=10)["id"]
    assert cash(api, bag)["totals"]["profit"] == 80
    o = api.order((other, 1))
    o = ok(api.put(f"/api/admin/orders/{o['id']}/items", json={"items": [{"index": 0, "qty": 1}, {"product_id": bag, "qty": 1, "sold": True}], "seen": o["total"], "seen_units": 1}))
    assert ready_of(api, bag) is None  # one of the two is now this order's: nothing is cancelled, nothing is sold again
    deliver(api, o, paid=False)
    assert ready_of(api, bag) is None  # the 10 DT more wait for the client's money
    collect(api, o)
    r = ready_of(api, bag)
    assert (r["qty"], r["amount"], r["cost"], r["profit"], r["corrections"]) == (0, 10, 0, 10, [])
    assert cash(api, bag)["totals"]["amount"] == 10 and ready_of(api, bag) is None
    api.status(o, "livree")
    ok(api.post(f"/api/admin/finance/orders/{o['id']}/collected", json={"collected": False}))
    api.status(o, "annulee")
    r = ready_of(api, bag)  # now it is really cancelled
    assert (r["qty"], r["amount"], r["cost"]) == (-1, -80, -30) and len(r["corrections"]) >= 1


def test_what_is_taken_off_says_why_at_the_cost_cashed_in(api, shop):  # noqa: F811
    n = cash(api, shop["bag"])["number"]
    api.set("products", {"id": shop["bag"]}, {"purchase_price": 75})
    api.set("orders", {"id": shop["first"]["id"], "items.product_id": shop["bag"]}, {"items.$.returned_qty": 1})
    r = ready_of(api, shop["bag"])
    assert (r["qty"], r["amount"], r["cost"], r["profit"]) == (-1, -100, -60, -40)
    assert r["all"] == {"qty": 1, "amount": 100, "cost": 75, "profit": 25}  # never negative
    assert [(c["why"], c["closing"], c["number"]) for c in r["corrections"]] == [("article retourné ou retiré de la commande", n, shop["first"]["number"])]
    assert cash(api, shop["bag"])["totals"]["cost"] == -60 and not ready_of(api, shop["bag"])["corrections"]


def test_a_correction_is_deleted(api, shop):  # noqa: F811
    def drop(amount, code=200, oid=shop["first"]["id"]):
        return ok(api.request("DELETE", f"{URL}/corrections", json={"sales": [{"product_id": shop["bag"], "order_id": oid}], "expected": amount}), code)
    n = cash(api, shop["bag"])
    drop(0, 409)  # nothing changed yet
    api.run(lambda: server.db.orders.delete_one({"id": shop["first"]["id"]}))
    assert [(r["state"], r["amount"]) for r in ready_of(api, shop["bag"])["rows"] if r["number"] == shop["first"]["number"]] == [("fix", -300)]
    drop(-200, 409), drop(-300, 409, shop["second"]["id"])
    api.as_(PREP)
    drop(-300, 403)
    api.as_(ADMIN)
    assert drop(-300) == {"deleted": 1}
    drop(-300, 409)  # a double click
    r = ready_of(api, shop["bag"])
    assert (r["corrections"], r["waiting"], len(r["rows"])) == ([], 1, 1)
    assert books(api, shop)[1] == (0, 0, 0, 0) and ok(api.get(f"{URL}/{n['id']}"))["totals"] == n["totals"]  # the closing does not change
    deliver(api, shop["second"])
    assert cash(api, shop["bag"])["totals"]["amount"] == 100  # nothing taken off
    ok(api.delete(f"{URL}/{n['id']}"))
    assert ready_of(api, shop["bag"]) is None  # no sale appears from the mark left alone


def test_a_deleted_correction_follows_its_closing(api, shop):  # noqa: F811
    first = {"id": shop["first"]["id"], "items.product_id": shop["bag"]}
    a = cash(api, shop["bag"])
    api.set("orders", first, {"items.$.returned_qty": 1})
    ok(api.request("DELETE", f"{URL}/corrections", json={"sales": [{"product_id": shop["bag"], "order_id": first["id"]}], "expected": -100}))
    assert ready_of(api, shop["bag"])["rows"][0]["state"] == "waiting"
    api.set("orders", first, {"items.$.returned_qty": 0})  # sold after all: to be cashed in again, once
    b = cash(api, shop["bag"])
    assert b["totals"]["qty"] == 1
    ok(api.delete(f"{URL}/{b['id']}"))
    assert ready_of(api, shop["bag"])["qty"] == 1  # the mark was there before this closing: it stays
    ok(api.delete(f"{URL}/{a['id']}"))
    assert ready_of(api, shop["bag"])["qty"] == 3


def test_articles_added_after_a_closing_wait_for_the_money_and_credits_are_shown(api, shop):  # noqa: F811
    url, o = "/api/admin/credits", shop["second"]
    c = ok(api.post(url, json={"order_id": o["id"]}), 201)
    c = ok(api.post(f"{url}/{c['id']}/accept", json={"rev": c["rev"], "amount": 100, "mode": "libre", "notify": False}))
    ok(api.post(f"{url}/{c['id']}/payments", json={"rev": c["rev"], "amount": 40, "date": server.today_tn(), "method": "especes", "notify": False}), 201)
    deliver(api, o)
    r = ready_of(api, shop["bag"])
    assert [(x["order_number"], x["number"], x["amount"], x["paid"], x["rest"]) for x in r["credits"]] == [(o["number"], c["number"], 100, 40, 60)]
    c = ok(api.get(f"{url}/{c['id']}"))
    ok(api.post(f"{url}/{c['id']}/payments", json={"rev": c["rev"], "amount": 60, "date": server.today_tn(), "method": "especes", "notify": False}), 201)
    r = ready_of(api, shop["bag"])
    assert (r["unpaid"], r["credits"][0]["paid"], r["credits"][0]["rest"]) == (0, 100, 0)  # paid in full: still shown until cashed in
    cash(api, shop["bag"])
    ok(api.post(f"/api/admin/finance/orders/{o['id']}/collected", json={"collected": False}))
    o = ok(api.get(f"/api/admin/orders/{o['id']}"))
    ok(api.put(f"/api/admin/orders/{o['id']}/items", json={"items": [{"index": 0, "qty": 2}], "seen": o["total"], "seen_units": 1}))
    r = ready_of(api, shop["bag"])
    assert (r["qty"], r["unpaid"]) == (0, 1)


def test_where_the_money_of_an_order_is(api):  # noqa: F811
    bag = api.product(stock=9, purchase_price=60)["id"]

    def money(o):
        return ok(api.get(f"/api/admin/finance/orders/{o['id']}/money"))
    o = api.order((bag, 1))
    assert (money(o)["state"], money(o)["due"], money(o)["credit"]) == ("aucun", 108, None)
    deliver(api, o)
    assert (money(o)["state"], money(o)["amount"], money(o)["method"]) == ("encaissee", 108, "especes")
    sent = api.order((bag, 1))
    p = api.parcel(sent, 0)
    assert money(sent)["state"] == "transport"
    api.set("shipments", {"id": p["id"]}, {"state_code": 2})
    m = money(sent)
    assert (m["state"], m["amount"], m["shipment_id"]) == ("a_recevoir", 108, p["id"])
    s = ok(api.post("/api/admin/finance/settlements", json={"date": server.today_tn(), "reference": "V1", "amount": 100, "fees": 8, "shipment_ids": [p["id"]]}), 201)
    assert s["gap"] == 0 and (money(sent)["state"], money(sent)["reference"]) == ("verse", "V1")
    back = api.order((bag, 1))
    api.parcel(back, 5)
    assert money(back)["state"] == "aucun"  # returned: the shop can still sell it by hand

    # The credit: its order in the list, in the file of the client and in its own page
    url, owing = "/api/admin/credits", api.order((bag, 1))
    c = ok(api.post(url, json={"order_id": owing["id"]}), 201)
    ok(api.post(f"{url}/{c['id']}/accept", json={"rev": c["rev"], "amount": 108, "mode": "libre", "notify": False}))
    assert (money(owing)["state"], money(owing)["credit"]["rest"]) == ("credit", 108)
    short = {"id": owing["id"], "status": "confirmee", "total": 108, "units": 1, "names": ["Sac"]}
    assert ok(api.get(url))["items"][0]["order"] == short and ok(api.get(f"{url}/clients/{c['client_id']}"))["credits"][0]["order"] == short
    d = ok(api.get(f"{url}/{c['id']}"))["order"]
    assert d["money"]["state"] == "credit" and d["items"][0]["name"] == "Sac"
    api.status(back, "annulee")
    assert money(back)["state"] == "annulee"
    assert api.as_(PREP).get(f"/api/admin/finance/orders/{o['id']}/money").status_code == 403


def test_sales_are_listed_and_cashed_in_order_by_order(api, shop):  # noqa: F811
    other = api.order((shop["bag"], 2))
    deliver(api, other)
    listed = ok(api.get(URL))
    rows = {(x["name"], r["number"]): (r["state"], r["qty"], r["amount"], r["cost"]) for x in listed["ready"] for r in x["ready"]["rows"]}
    first, second = shop["first"]["number"], shop["second"]["number"]
    assert rows == {("Sac", first): ("ready", 3, 300, 180), ("Ceinture", first): ("ready", 2, 100, 40), ("Sac", second): ("waiting", 1, 100, 60), ("Sac", other["number"]): ("ready", 2, 200, 120)}
    assert listed["orders"][shop["second"]["id"]]["money"]["state"] == "aucun" and listed["orders"][other["id"]]["money"]["state"] == "encaissee"
    sales = [{"product_id": shop["bag"], "order_id": other["id"]}]
    assert cash(api, shop["bag"], sales=sales)["totals"]["amount"] == 200  # not the other orders of the bag
    assert ready_of(api, shop["bag"])["amount"] == 300
    assert "Aucune vente" in cash(api, shop["bag"], sales=sales, code=409)["detail"]


def test_an_order_and_its_credit_are_received_at_once(api, shop):  # noqa: F811
    credits, o = "/api/admin/credits", shop["second"]
    c = ok(api.post(credits, json={"order_id": o["id"]}), 201)
    ok(api.post(f"{credits}/{c['id']}/accept", json={"rev": c["rev"], "amount": 60, "mode": "libre", "notify": False}))
    url = f"/api/admin/finance/orders/{o['id']}/money"

    def receive(code=200, **kw):
        return ok(api.post(url, json={"date": server.today_tn(), **kw}), code)
    receive(400)
    receive(400, cash=True, credit=70, credit_seen=60)
    receive(409, cash=True, credit=50, credit_seen=50)
    receive(409, carrier=40)
    receive(400, cash=True, date="2999-01-01")
    assert ok(api.get(url))["state"] == "aucun"  # nothing was written
    n = receive(cash=True, credit=20, credit_seen=60, method="cheque")
    assert n["status"] == "livree" and n["cash_collected"]["amount"] == 48
    m = ok(api.get(url))
    assert (m["state"], m["credit"]["paid"], m["credit"]["rest"]) == ("encaissee", 20, 40)
    receive(409, cash=True, credit=40, credit_seen=40)  # a double click pays neither again
    receive(credit=40, credit_seen=40)
    assert ready_of(api, shop["bag"])["qty"] == 4 and ok(api.get(f"{credits}/{c['id']}"))["status"] == "soldee"

    sent = api.order((shop["bag"], 1))
    api.parcel(sent, 2)
    url = f"/api/admin/finance/orders/{sent['id']}/money"
    receive(400, carrier=200)
    receive(carrier=100)
    assert ok(api.get(url))["state"] == "verse"
    s = ok(api.get("/api/admin/finance/settlements"))["settlements"][0]
    assert (s["amount"], s["fees"], s["gap"]) == (100, 8, 0)
    api.as_(PREP)
    receive(403, cash=True)


def test_money_recorded_by_mistake_is_deleted(api, shop):  # noqa: F811
    credits, o = "/api/admin/credits", shop["second"]
    c = ok(api.post(credits, json={"order_id": o["id"]}), 201)
    ok(api.post(f"{credits}/{c['id']}/accept", json={"rev": c["rev"], "amount": 60, "mode": "libre", "notify": False}))
    url, day = f"/api/admin/finance/orders/{o['id']}/money", server.today_tn()

    def delete(code=200, **kw):
        return ok(api.request("DELETE", url, json=kw), code)
    delete(400), delete(409, own=True), delete(409, payments=["x"])
    ok(api.post(url, json={"date": day, "cash": True, "pickup": True, "credit": 20, "credit_seen": 60}))
    ok(api.post(url, json={"date": day, "credit": 40, "credit_seen": 40}))
    first, last = [p["id"] for p in ok(api.get(url))["payments"]]
    delete(409, own=True, payments=[first, "x"])
    assert ok(api.get(url))["state"] == "encaissee"  # nothing was written
    n = delete(own=True, payments=[last], reason="Erreur")
    m = ok(api.get(url))
    assert (n["status"], n["cash_collected"], n["total"]) == ("livree", None, o["total"])  # the delivery fee is back
    assert (m["state"], m["credit"]["rest"], [p["id"] for p in m["payments"]]) == ("aucun", 40, [first])
    delete(409, own=True), delete(409, payments=[last])  # a double click
    delete(payments=[first])
    assert ok(api.get(url))["credit"]["rest"] == 60

    two = [api.order((shop["bag"], 1)) for _ in range(2)]
    for x in two:
        api.parcel(x, 2)
    ids = [p["id"] for p in ok(api.get("/api/admin/finance/settlements"))["parcels"] if p["order_id"] in {x["id"] for x in two}]
    s = ok(api.post("/api/admin/finance/settlements", json={"date": day, "amount": 200, "fees": 16, "shipment_ids": ids}), 201)
    url = f"/api/admin/finance/orders/{two[0]['id']}/money"
    assert ok(api.get(url))["state"] == "verse"
    delete(own=True)
    assert ok(api.get(url))["state"] == "a_recevoir"
    left = next(x for x in ok(api.get("/api/admin/finance/settlements"))["settlements"] if x["id"] == s["id"])
    assert (left["count"], left["gap"]) == (1, s["gap"])  # the other parcel keeps its settlement
    api.as_(PREP)
    delete(403, own=True)
