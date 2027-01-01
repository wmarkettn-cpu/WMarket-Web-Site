# Pre-orders: out-of-stock products, quotes on articles of other sites, and the order created from them
from concurrent.futures import ThreadPoolExecutor

import pytest

try:
    from backend import notify, server
    from backend.tests.mongo_api import ADMIN, CLIENT, CLIENT2, CUSTOMER, PREP, api, ok  # noqa: F401
except ModuleNotFoundError:
    import notify
    import server
    from mongo_api import ADMIN, CLIENT, CLIENT2, CUSTOMER, PREP, api, ok  # noqa: F401

CONTACT = {"full_name": "Hela", "phone": "22 333 444", "city": "Tunis"}
LINK = {"url": "https://shop.example/p/1?x=2", "name": "Lampe", "option": "Noir", "qty": 2}


@pytest.fixture(autouse=True)
def no_limit(monkeypatch):
    monkeypatch.setattr(server.preorders, "PER_MINUTE", 1000)


def ask(api, p, code=201, who=CLIENT, **kw):
    return ok(api.as_(who).post("/api/preorders", json={"product_id": p["id"], "customer": CONTACT, **kw}), code)


def quote(api, *items, code=201):
    return ok(api.as_(CLIENT).post("/api/preorders/web", json={"items": list(items) or [LINK], "customer": CONTACT, "note": "cadeau"}), code)


def offer(api, w, code=200, **kw):
    return ok(api.as_(ADMIN).post(f"/api/admin/preorders/{w['id']}/offer", json={"prices": [50], "delivery_fee": 8, "eta": "2099-05-20", **kw}), code)


def answer(api, w, o, accept=True, code=200, who=CLIENT):
    return ok(api.as_(who).post(f"/api/preorders/{w['id']}/answer", json={"offer_id": o["offer"]["id"], "accept": accept}), code)


def status(api, w, to, code=200):
    return ok(api.as_(ADMIN).patch(f"/api/admin/preorders/{w['id']}/status", json={"status": to}), code)


def order(api, w, *items, code=201, **kw):
    return ok(api.as_(ADMIN).post("/api/admin/orders", json={"items": [{"product_id": p, "qty": q} for p, q in items], "customer": CUSTOMER,
                                                             "preorder_id": w["id"], "notify": False, **kw}), code)


def test_only_a_sold_out_product_on_sale(api):
    out, there, hidden = api.product(stock=0, options=["40", "41"]), api.product("B", stock=1), api.product("C", stock=0, status="inactive")
    ask(api, there, 409), ask(api, hidden, 400), ask(api, {"id": "x"}, 400)
    ask(api, out, 400), ask(api, out, 400, option="  ")  # a product with sizes needs one
    ask(api, out, 400, option="40", customer={**CONTACT, "city": "Paris"}), ask(api, out, 422, option="40", qty=0)
    d = ask(api, out, option="40", qty=2)
    assert d["number"].startswith("PC-") and d["status"] == "en_attente" and d["items"][0]["price"] == 100
    assert not {"user_id", "admin_note", "open_key"} & set(d)
    ask(api, out, 409, option=" 40 ")  # already asked
    assert ask(api, out, option=" 42 Large ")["items"][0]["option"] == "42 Large"  # typed freely
    ask(api, out, 409, option="42 large"), ask(api, out, 422, option="x" * 81)
    ask(api, out, option="41"), ask(api, out, option="40", who=CLIENT2)
    assert api.as_(ADMIN).get("/api/admin/orders").json() == [] and api.stock(out["id"]) == 0  # not orders


def test_double_click_sends_one_request(api):
    p = api.product(stock=0)
    api.as_(CLIENT)
    with ThreadPoolExecutor(5) as pool:
        codes = sorted(r.status_code for r in pool.map(lambda _: api.post("/api/preorders", json={"product_id": p["id"], "customer": CONTACT}), range(5)))
    assert codes == [201] + [409] * 4


def test_shop_follows_and_client_cancels(api):
    p = api.product(stock=0)
    d = ask(api, p)
    assert api.as_(CLIENT).get("/api/admin/preorders").status_code == 403
    ok(api.as_(PREP).get("/api/admin/preorders"))
    api.as_(ADMIN)
    assert ok(api.get("/api/admin/preorders/todo")) == {"todo": 1}
    assert status(api, d, "en_cours")["stock_now"] == 0
    status(api, d, "convertie", 400), status(api, d, "acceptee", 400)
    ok(api.patch(f"/api/admin/preorders/{d['id']}/note", json={"note": "rappeler"}))
    listed = ok(api.get("/api/admin/preorders", params={"q": d["number"], "kind": "stock"}))
    assert listed["items"][0]["admin_note"] == "rappeler" and listed["counts"]["en_cours"] == 1
    assert ok(api.get("/api/admin/preorders", params={"kind": "web"}))["items"] == []
    mine = ok(api.as_(CLIENT).get("/api/preorders/me"))[0]
    assert "admin_note" not in mine and mine["history"][-1]["by"] == "wmarket"
    assert ok(api.as_(CLIENT2).get("/api/preorders/me")) == []
    assert api.post(f"/api/preorders/{d['id']}/cancel").status_code == 404  # someone else's
    ok(api.as_(CLIENT).post(f"/api/preorders/{d['id']}/cancel"))
    ask(api, p)  # a cancelled request no longer blocks a new one
    status(api, d, "en_cours", 409)  # reopening it would make two


def test_order_from_a_stock_preorder(api):
    p, other = api.product(stock=0), api.product("Autre")
    d = ask(api, p, qty=2)
    order(api, d, (p["id"], 2), code=400)  # still out of stock
    api.set("products", {"id": p["id"]}, {"stock": 3})
    order(api, d, (other["id"], 1), code=400)
    o = order(api, d, (p["id"], 2), confirm=True, whatsapp_consent=True)
    assert o["user_id"] == CLIENT["user_id"] and o["preorder"]["number"] == d["number"] and api.stock(p["id"]) == 1
    order(api, d, (p["id"], 1), code=409)  # only once
    status(api, d, "annulee", 409)
    seen = ok(api.as_(CLIENT).get("/api/orders/me"))[0]
    assert seen["number"] == o["number"] and ADMIN["email"] not in str(seen)  # nothing about the staff
    assert ok(api.get("/api/preorders/me"))[0]["order"]["number"] == o["number"]
    ask(api, p, 409)  # in stock again
    api.as_(ADMIN).status(o, "livree")
    assert api.stock(p["id"]) == 1


def test_failed_order_gives_the_request_back(api, monkeypatch):
    p = api.product(stock=0)
    d = ask(api, p)
    api.set("products", {"id": p["id"]}, {"stock": 3})

    async def boom(_):
        raise RuntimeError("db")
    monkeypatch.setattr(server, "current_costs", boom)
    with pytest.raises(RuntimeError):
        order(api, d, (p["id"], 1), confirm=True)
    back = ok(api.get("/api/admin/preorders"))["items"][0]
    assert back["status"] == "en_attente" and back["order"] is None and len(back["history"]) == 1 and api.stock(p["id"]) == 3
    ask(api, p, 409)


def test_quote_offer_and_answer(api):
    for url in ("javascript:alert(1)", "ftp://x.tn/a", "shop.example/p", "https://", "https://a b"):
        quote(api, {**LINK, "url": url}, code=422)
    quote(api, *[LINK] * 51, code=422)
    w = quote(api, LINK, {**LINK, "name": "Tapis", "qty": 1})
    two = {"prices": [50.5, None]}
    offer(api, w, 400), offer(api, w, 400, prices=[None, None]), offer(api, w, 400, prices=[0, 1])
    offer(api, w, 400, eta="2020-01-01", **two), offer(api, w, 400, eta="2099-02-31", **two)
    o1 = offer(api, w, message="Coloris au choix", **two)
    assert o1["status"] == "offre" and o1["offer"]["subtotal"] == 101 and o1["offer"]["total"] == 109
    api.as_(CLIENT)
    assert ok(api.get("/api/v1/notifications"))["unread"] == 1
    assert "by" not in ok(api.get("/api/preorders/me"))[0]["offer"]
    o2 = offer(api, w, prices=[45, 30])  # replaces the first one
    answer(api, w, o1, code=409), answer(api, w, o2, code=404, who=CLIENT2)
    assert answer(api, w, o2)["status"] == "acceptee"
    assert ok(api.get("/api/v1/notifications"))["items"] == []
    answer(api, w, o2, False, 409), offer(api, w, 409, prices=[1, 1])
    assert ok(api.as_(ADMIN).get("/api/admin/preorders/todo")) == {"todo": 1}
    p = api.product("Lampe", stock=2, price=45)
    assert order(api, w, (p["id"], 2))["user_id"] == CLIENT["user_id"]


def test_refused_offer_can_be_followed_by_another(api):
    w = quote(api)
    status(api, w, "terminee", 409)
    p = api.product()
    order(api, w, (p["id"], 1), code=409)  # not accepted yet
    assert answer(api, w, offer(api, w), False)["status"] == "refusee"
    answer(api, w, offer(api, w, prices=[40]))
    assert status(api, w, "terminee")["status"] == "terminee"
    stock = ask(api, api.product("Z", stock=0))
    offer(api, stock, 400)


def enter(api, code=201, **kw):
    return ok(api.as_(ADMIN).post("/api/admin/preorders", json={"customer": CONTACT, **kw}), code)


def account(api, who, **kw):
    async def insert():
        await server.db.users.insert_one({**who, **kw})
    api.run(insert)


def test_shop_enters_a_preorder_for_an_account(api):
    account(api, CLIENT, name="Hela Ben", phone="22333444")
    account(api, CLIENT2, name="Hela Bloquée", blocked=True)
    p = api.product(stock=0, options=["40"])
    who = {"product_id": p["id"], "option": "40", "user_id": CLIENT["user_id"]}
    assert api.as_(CLIENT).post("/api/admin/preorders", json={"customer": CONTACT, **who}).status_code == 403
    assert api.get("/api/admin/preorders/clients", params={"q": "hela"}).status_code == 403
    found = ok(api.as_(PREP).get("/api/admin/preorders/clients", params={"q": "hela"}))
    assert [c["user_id"] for c in found] == [CLIENT["user_id"]] and set(found[0]) == {"user_id", "email", "name", "phone", "city"}
    enter(api, 404, **{**who, "user_id": "nobody"}), enter(api, 400, **{**who, "option": ""})
    enter(api, 400), enter(api, 400, **who, items=[LINK])  # one kind or the other
    d = enter(api, **who, admin_note="appel du matin", email="other@x.tn")
    assert d["status"] == "en_cours" and d["email"] == CLIENT["email"] and d["history"][0]["by"] == ADMIN["email"]
    enter(api, 409, **who), ask(api, p, 409, option="40")
    mine = ok(api.as_(CLIENT).get("/api/preorders/me"))
    assert [m["number"] for m in mine] == [d["number"]] and "appel" not in str(mine) and ADMIN["email"] not in str(mine)


def test_shop_enters_a_preorder_without_account(api):
    p = api.product(stock=2)  # in stock, but not enough
    d = enter(api, product_id=p["id"], qty=3)
    assert d["user_id"] is None and d["stock_now"] == 2
    enter(api, 409, product_id=p["id"], customer={**CONTACT, "phone": "+216 22333444"})  # same client
    enter(api, product_id=p["id"], customer={**CONTACT, "phone": "55 333 444"})
    api.set("products", {"id": p["id"]}, {"stock": 3})
    o = order(api, d, (p["id"], 3), confirm=True)
    assert o["user_id"] is None and o["preorder"]["number"] == d["number"] and api.stock(p["id"]) == 0


def test_answer_of_a_client_without_account(api):
    enter(api, 422, items=[{**LINK, "url": "javascript:alert(1)"}])
    w = enter(api, items=[{"name": "Lampe vue en photo"}])
    assert w["kind"] == "web" and w["status"] == "en_attente"
    o = offer(api, w)

    async def news():
        return await server.db.notifications.count_documents({})
    assert api.run(news) == 0

    def reply(x, accept, code=200):
        return ok(api.as_(ADMIN).post(f"/api/admin/preorders/{x['id']}/answer", json={"offer_id": x["offer"]["id"], "accept": accept}), code)
    assert reply(o, False)["status"] == "refusee"
    o2 = offer(api, w, prices=[40])
    reply(o, True, 409)  # the previous offer
    assert reply(o2, True)["status"] == "acceptee"
    reply(o2, True, 409)
    reply(offer(api, quote(api)), True, 409)  # this one has an account


def test_offer_email_without_account(monkeypatch):
    sent = []
    monkeypatch.setattr(notify, "email_enabled", lambda: True)
    monkeypatch.setattr(notify, "send_email", lambda *a: sent.append(a) or {"channel": "email", "to": a[0], "ok": True})
    doc = {"number": "PC-1", "email": "c@x.tn", "user_id": None, "customer": CONTACT, "items": [LINK],
           "offer": {"prices": [50], "delivery_fee": 0, "total": 100, "eta": "2099-05-20", "message": ""}}
    notify.notify_offer(doc), notify.notify_offer({**doc, "user_id": "u1"})
    assert "/compte" not in sent[0][2] + sent[0][3] and "WhatsApp" in sent[0][3]
    assert "/compte" in sent[1][2] and "/compte" in sent[1][3]


def test_emails(monkeypatch):
    sent = []
    monkeypatch.setattr(notify, "email_enabled", lambda: True)
    monkeypatch.setattr(notify, "admin_emails", lambda: ["shop@x.tn"])
    monkeypatch.setattr(notify, "send_email", lambda *a: sent.append(a) or {"channel": "email", "to": a[0], "ok": True})
    doc = {"number": "PC-1", "email": "c@x.tn", "customer": {**CONTACT, "full_name": "<b>Hela"}, "note": "<i>", "items": [LINK, {**LINK, "name": "Tapis"}],
           "offer": {"prices": [50, None], "delivery_fee": 0, "total": 100, "eta": "2099-05-20", "message": "<script>"}}
    notify.notify_preorder(doc, "Nouvelle demande de devis")
    notify.notify_offer(doc)
    assert [m[0] for m in sent] == ["shop@x.tn", "c@x.tn"]
    assert "20/05/2099" in sent[1][2] and "indisponible" in sent[1][3] and "100 DT" in sent[1][1]
    assert not any(x in m[2] for m in sent for x in ("<b>Hela", "<i>", "<script>"))


def test_form_filled_from_a_link(api, monkeypatch):
    seen = []

    async def read(url, provider):
        seen.append(url)
        if "bad" in url:
            raise server.link_reader.LinkError("private address")
        return {"name": "Basket"}
    monkeypatch.setattr(server.link_reader, "read", read)
    api.as_(CLIENT)
    assert ok(api.post("/api/preorders/web/read", json={"url": "https://x.tn/a"})) == {"name": "Basket"}
    r = api.post("/api/preorders/web/read", json={"url": "https://bad.tn/a"})
    assert r.status_code == 422 and "private" not in r.text
    assert api.post("/api/preorders/web/read", json={"url": "ftp://x.tn/a"}).status_code == 422 and len(seen) == 2
    codes = [api.post("/api/preorders/web/read", json={"url": "https://x.tn/a"}).status_code for _ in range(server.link_reader.PER_MINUTE)]
    assert codes[-1] == 429


def test_screenshot_route(api, monkeypatch):
    seen = []

    async def read_shot(data, ctype, provider):
        seen.append(ctype)
        if b"blurred" in data:
            raise server.link_reader.LinkError("no article")
        return {"name": "Basket"}
    monkeypatch.setattr(server.link_reader, "read_shot", read_shot)
    api.as_(CLIENT)

    def send(data, name="a.png"):
        return api.post("/api/preorders/web/read-shot", files={"file": (name, data, "image/png")})
    png = b"\x89PNG\r\n\x1a\n"
    assert ok(send(png)) == {"name": "Basket"} and seen == ["image/png"]
    assert "capture" in ok(send(png + b"blurred"), 422)["detail"]
    ok(send(b"<html>"), 400)  # its name and announced type are not trusted
    ok(send(png + b"0" * server.product_vision.MAX_PHOTO_BYTES), 400)
    assert len(seen) == 2
    codes = [send(png).status_code for _ in range(server.link_reader.PER_MINUTE)]
    assert codes[-1] == 429


def test_super_admin_deletes_a_preorder(api):
    boss = {"user_id": "s1", "email": "boss@x.tn", "role": "superadmin"}
    def delete(w, seen, code=200, who=boss):
        return ok(api.as_(who).delete(f"/api/admin/preorders/{w['id']}", params={"status": seen}), code)
    p = api.product(stock=0)
    w, d = quote(api), ask(api, p)
    o = offer(api, w)
    for who in (CLIENT, PREP, ADMIN):
        delete(w, "offre", 403, who)
    delete(w, "x", 422)
    answer(api, w, o)
    delete(w, "offre", 409)  # accepted while the page was open
    assert delete(w, "acceptee") == {"deleted": w["number"]}
    delete(w, "acceptee", 404)
    w = quote(api)
    offer(api, w)
    mine = lambda: [n for n in ok(api.as_(CLIENT).get("/api/v1/notifications"))["items"] if n.get("order_number") == w["number"]]
    assert mine()
    delete(w, "offre")
    assert not mine() and [x["id"] for x in ok(api.get("/api/preorders/me"))] == [d["id"]]
    delete(d, "en_attente")
    d = ask(api, p)  # the client can ask again
    api.set("products", {"id": p["id"]}, {"stock": 3})
    made = order(api, d, (p["id"], 1), confirm=True)
    delete(d, "convertie")  # its order stays, and its stock too
    assert [x["number"] for x in ok(api.as_(ADMIN).get("/api/admin/orders"))] == [made["number"]] and api.stock(p["id"]) == 2
    log = [e for e in ok(api.as_(boss).get("/api/admin/audit", params={"action": "preorder.delete"}))["items"]]
    assert len(log) == 4 and log[0]["details"]["order"] == made["number"] and log[0]["details"]["label"].startswith(d["number"])
