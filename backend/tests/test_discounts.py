# Discount given by the shop on an order: amounts, rights, trace, files, what the client sees
import pytest

try:
    from backend import discounts, server
    from backend.tests.mongo_api import ADMIN, CLIENT, PREP, api, ok  # noqa: F401
except ModuleNotFoundError:
    import discounts
    import server
    from mongo_api import ADMIN, CLIENT, PREP, api, ok  # noqa: F401

BUY = {"full_name": "Hela", "phone": "22333444", "city": "Tunis", "address": "5 rue X"}


def url(o, path=""):
    return f"/api/admin/orders/{o['id']}/discount{path}"


def give(api, o, type="pourcent", value=10, code=200, reason="Client fidèle"):
    return ok(api.post(url(o), json={"type": type, "value": value, "reason": reason}), code)


@pytest.mark.parametrize("rule,base,amount", [
    (None, 100, 0), ({"type": "pourcent", "value": 10}, 99.99, 9.999), ({"type": "fixe", "value": 20}, 100, 20),
    ({"type": "fixe", "value": 20}, 15, 15), ({"type": "pourcent", "value": 100}, 0, 0)])
def test_amounts(rule, base, amount):
    assert discounts.amount_of(rule, base) == amount


def test_discount_changes_the_order_and_keeps_its_trace(api):
    o = api.order((api.product()["id"], 2))  # 200 + delivery
    fee = o["delivery_fee"]
    o1 = give(api, o)
    assert (o1["admin_discount"], o1["total"], o1["subtotal"]) == (20, 180 + fee, 200)
    o2 = give(api, o, "fixe", 50.5, reason="Geste commercial")
    assert o2["total"] == 149.5 + fee
    o3 = ok(api.post(url(o, "/remove"), json={"reason": "Erreur"}))
    assert (o3["admin_discount"], o3["admin_discount_rule"], o3["total"]) == (0, None, o["total"])
    assert [(e["action"], e["type"], e["value"], e["amount"], e["by"]) for e in o3["discount_log"]] == [
        ("accordee", "pourcent", 10, 20, ADMIN["email"]), ("modifiee", "fixe", 50.5, 50.5, ADMIN["email"]), ("retiree", None, 0, 0, ADMIN["email"])]
    assert o3["discount_log"][1]["total_before"] == 180 + fee and all(e["at"] and e["reason"] for e in o3["discount_log"])
    ok(api.post(url(o, "/remove"), json={"reason": "Encore"}), 409)
    for bad in (("pourcent", 101, 400), ("fixe", 200.001, 400), ("fixe", 0, 422), ("autre", 5, 422)):
        give(api, o, *bad)
    give(api, o, reason="x", code=422)


def test_only_the_administration(api):
    o = api.order((api.product()["id"], 1))
    for who in (PREP, CLIENT):
        assert api.as_(who).post(url(o), json={"type": "fixe", "value": 5, "reason": "abc"}).status_code == 403
        assert api.post(url(o, "/remove"), json={"reason": "abc"}).status_code == 403


def test_refused_when_the_money_is_settled(api):
    p = api.product(stock=20)
    collected, shipped, credit, cancelled = (api.order((p["id"], 1)) for _ in range(4))
    ok(api.post(f"/api/admin/finance/orders/{collected['id']}/collected", json={"collected": True, "deliver": True}))
    api.parcel(shipped, 1)
    c = ok(api.post("/api/admin/credits", json={"order_id": credit["id"]}), 201)
    ok(api.post(f"/api/admin/credits/{c['id']}/accept", json={"rev": c["rev"], "amount": 50, "mode": "libre"}))
    api.status(cancelled, "annulee")
    for o in (collected, shipped, credit, cancelled):
        give(api, o, code=409)


def test_the_client_sees_the_amount_only_and_it_follows_their_changes(api):
    p = api.product(stock=20)
    body = {"items": [{"product_id": p["id"], "qty": 1}], "customer": BUY}
    o = ok(api.as_(CLIENT).post("/api/orders", json=body))
    give(api.as_(ADMIN), o, reason="secret interne")
    api.as_(CLIENT)
    seen = ok(api.get("/api/orders/me"))[0]
    assert seen["admin_discount"] == 10 and seen["total"] == o["total"] - 10
    assert "secret" not in str(seen) and ADMIN["email"] not in str(seen) and "discount_log" not in seen
    body["items"][0]["qty"] = 2
    new = ok(api.put(f"/api/orders/{o['id']}", json=body))
    assert new["admin_discount"] == 20 and new["total"] == 180 + new["delivery_fee"] and "discount_log" not in new
    log = ok(api.as_(ADMIN).get("/api/admin/orders", params={"q": o["number"]}))[0]["discount_log"]
    assert [(e["action"], e["amount"], e["by"]) for e in log] == [("accordee", 10, ADMIN["email"]), ("recalculee", 20, "client")]
    # Points and sales count what is really paid
    api.status(o, "livree")
    assert ok(api.get("/api/admin/orders", params={"q": o["number"]}))[0]["loyalty_points"] == 180
    day = server.today_tn()
    assert ok(api.get("/api/admin/finance/report", params={"start": day, "end": day}))["totals"]["revenue"] == new["total"]


def test_documents(api):
    o = api.order((api.product()["id"], 1))
    pdf = {"file": ("accord.pdf", b"%PDF-1.4 test", "application/pdf")}
    assert api.post(url(o, "/files"), files=pdf).status_code == 409  # no discount yet
    give(api, o)
    d = ok(api.post(url(o, "/files"), files=pdf))["discount_documents"][0]
    assert (d["name"], d["by"]) == ("accord.pdf", ADMIN["email"])
    assert api.get(url(o, f"/files/{d['id']}")).content == b"%PDF-1.4 test"
    assert api.post(url(o, "/files"), files={"file": ("x.html", b"<html>", "text/html")}).status_code == 400
    assert api.get(url(o, "/files/x")).status_code == 404
    assert api.as_(PREP).get(url(o, f"/files/{d['id']}")).status_code == 403
    api.as_(ADMIN)
    ok(api.post(url(o, "/remove"), json={"reason": "Erreur"}))  # the files stay with the history
    assert api.get(url(o, f"/files/{d['id']}")).status_code == 200
