# Orders collected at the shop or at a relay point: settings, fee, region, address, messages, carrier
import pytest

try:
    from backend import first_delivery, notify, server
    from backend.tests.mongo_api import ADMIN, BOSS, CLIENT, CUSTOMER, PREP, api, ok  # noqa: F401
except ModuleNotFoundError:
    import first_delivery
    import notify
    import server
    from mongo_api import ADMIN, BOSS, CLIENT, CUSTOMER, PREP, api, ok  # noqa: F401

URL = "/api/admin/settings/pickup"
RELAY = {"name": "Librairie Ibn", "gouvernorat": "Sousse", "address": "3 rue de la Plage", "fee": 4.5, "hours": "9h à 18h"}
WHO = {"full_name": "Hela", "phone": "22333444"}


def order(api, p, city="Tunis", code=201, qty=1, **kw):
    return ok(api.post("/api/admin/orders", json={"items": [{"product_id": p["id"], "qty": qty}], "confirm": True, "notify": False,
                                                  "customer": {**WHO, "city": city}, **kw}), code)


def add(api, **kw):
    r = ok(api.as_(BOSS).post(f"{URL}/relays", json={**RELAY, **kw}), 201)
    api.as_(ADMIN)
    return next(x for x in r["relays"] if x["name"] == kw.get("name", RELAY["name"]))


def test_settings_are_for_the_super_admin(api):
    r = add(api)
    assert api.post(f"{URL}/relays", json=RELAY).status_code == 403 and api.as_(CLIENT).get("/api/admin/orders/pickup-points").status_code == 403
    seen = ok(api.as_(PREP).get("/api/admin/orders/pickup-points"))
    assert seen["shop"]["enabled"] and seen["shop"]["address"] == "Kelibia" and [x["fee"] for x in seen["relays"]] == [4.5]
    api.as_(BOSS)
    for bad in ({"gouvernorat": "Paris"}, {"name": "   "}, {"locality_id": 999}):
        ok(api.post(f"{URL}/relays", json={**RELAY, **bad}), 400)
    ok(api.post(f"{URL}/relays", json={**RELAY, "fee": -1}), 422)
    assert ok(api.put(f"{URL}/relays/{r['id']}", json={**RELAY, "fee": 6}))["relays"][0]["fee"] == 6
    ok(api.put(f"{URL}/relays/x", json=RELAY), 404)
    assert ok(api.delete(f"{URL}/relays/{r['id']}"))["relays"] == []
    ok(api.delete(f"{URL}/relays/{r['id']}"), 404)


def test_collected_at_the_shop_for_free(api):
    p = api.product(stock=20)
    o = order(api, p, delivery="boutique")
    assert (o["delivery_fee"], o["total"], o["customer"]["city"]) == (0, 100, "Nabeul") and o["customer"]["address"] == "Retrait en boutique : Kelibia"
    assert "boutique" in ok(api.post(f"/api/admin/orders/{o['id']}/shipment/preview", json={}))["problems"][0]
    home = ok(api.post("/api/admin/orders", json={"items": [{"product_id": p["id"], "qty": 1}], "confirm": True, "notify": False,
                                                  "customer": CUSTOMER}), 201)
    assert home["pickup_point"] is None and home["delivery_fee"] == 8
    assert [x["id"] for x in ok(api.get("/api/admin/carriers/first-delivery/overview"))["to_ship"]] == [home["id"]]
    ok(api.as_(BOSS).put(f"{URL}/shop", json={"enabled": False, "address": "Kelibia", "gouvernorat": "Nabeul"}))
    order(api.as_(ADMIN), p, delivery="boutique", code=409)
    order(api, p, code=400)  # delivered at home: the address is needed


def test_relay_point_of_the_region_with_its_fee(api):
    p, r, off = api.product(stock=20), add(api), add(api, name="Fermé", active=False)
    order(api, p, "Tunis", 400, delivery="relais", relay_id=r["id"])
    for bad in (off["id"], "x", None):
        order(api, p, "Sousse", 409, delivery="relais", relay_id=bad)
    o = order(api, p, "Sousse", delivery="relais", relay_id=r["id"])
    assert (o["delivery_fee"], o["total"]) == (4.5, 104.5) and o["customer"]["address"] == "Point relais Librairie Ibn : 3 rue de la Plage"
    assert order(api, p, "Sousse", qty=5, delivery="relais", relay_id=r["id"])["delivery_fee"] == 0  # free from 500 DT, as at home
    ok(api.as_(BOSS).delete(f"{URL}/relays/{r['id']}"))
    assert ok(api.as_(ADMIN).patch(f"/api/admin/orders/{o['id']}/note", json={"note": "x"}))["pickup_point"]["name"] == "Librairie Ibn"


def test_the_client_edits_the_order_but_not_the_place(api):
    p, r = api.product(stock=20), add(api)
    o = order(api, p, "Sousse", delivery="relais", relay_id=r["id"])
    api.set("orders", {"id": o["id"]}, {"user_id": CLIENT["user_id"], "status": "en_attente", "stock_taken": False})
    n = ok(api.as_(CLIENT).put(f"/api/orders/{o['id']}", json={"items": [{"product_id": p["id"], "qty": 2}], "customer": {**CUSTOMER, "full_name": "Sami"}}))
    assert (n["total"], n["customer"]["full_name"], n["customer"]["city"], n["customer"]["address"]) == (204.5, "Sami", "Sousse", o["customer"]["address"])


@pytest.mark.parametrize("kind, word", [("boutique", "venir la retirer"), ("relais", "point relais")])
def test_messages(monkeypatch, kind, word):
    point = {"type": kind, "name": "Ici", "address": "rue X", "city": "Sousse", "hours": "9h", "phone": ""}
    o = {"number": "WM-1", "customer": {**CUSTOMER}, "pickup_point": point, "items": [], "total": 10, "delivery_fee": 0}
    text = notify.status_message(o, "expediee")
    assert word in text and "rue X" in text and "livreur" not in text
    assert notify.status_message({**o, "pickup_point": None}, "expediee") == notify.STATUS_MESSAGES["expediee"]
    assert notify.status_message(o, "annulee") == notify.STATUS_MESSAGES["annulee"]
    assert "au retrait" in notify._wrap("x", "y", o)
    monkeypatch.setattr(notify, "client_channels", lambda o: ["email", "whatsapp"])
    assert len(notify._client_jobs(o, "expediee")) == 1 and len(notify._client_jobs(o, "confirmee")) == 2


def test_the_client_chooses_at_checkout(api):
    p, r = api.product(stock=20), add(api)
    add(api, name="Fermé", active=False)
    api.as_(CLIENT)
    seen = ok(api.get("/api/pickup-points"))
    assert [x["name"] for x in seen["relays"]] == [r["name"]] and seen["shop"]["address"] == "Kelibia"

    def buy(code=200, **kw):
        body = {"items": [{"product_id": p["id"], "qty": 1}], "customer": {**WHO, "city": "Sousse"}, **kw}
        return ok(api.post("/api/orders", json=body), code)
    buy(400)  # at home, without an address
    o = buy(delivery="relais", relay_id=r["id"])
    assert (o["total"], o["pickup_point"]["name"], o["customer"]["city"]) == (104.5, r["name"], "Sousse")
    buy(400, delivery="relais", relay_id=r["id"], customer={**WHO, "city": "Tunis"})
    o = buy(delivery="boutique")
    assert o["total"] == 100
    # A credit is open to those delivered in Kelibia, or who come to the shop; not to the relay point of another town
    there = {**WHO, "city": "Nabeul", "locality": "Kelibia", "address": "5 rue X"}
    assert buy(customer=there, credit_request="")["credit_request"]
    assert buy(credit_request="", delivery="boutique")["credit_request"]
    buy(403, credit_request="", delivery="relais", relay_id=r["id"])
    api.set("credit_clients", {}, {"blocked": True})
    buy(403, credit_request="", delivery="boutique")
    api.set("credit_clients", {}, {"blocked": False})
    ok(api.as_(ADMIN).put("/api/admin/credits/settings", json={"open_areas": [], "default_limit": None, "auto_reminders": True, "remind_before": 3, "remind_every": 7}))
    api.as_(CLIENT)
    buy(403, credit_request="", delivery="boutique")  # only the clients of the list
    ok(api.as_(BOSS).put(f"{URL}/shop", json={"enabled": False, "address": "Kelibia", "gouvernorat": "Nabeul"}))
    assert ok(api.get("/api/pickup-points"))["shop"] is None
