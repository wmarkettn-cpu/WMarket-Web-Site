# Carts of SHEIN, Amazon...: read by the AI, estimated with the rates of the shop, corrected by the shop, answered by an offer
import json
from urllib.parse import quote

import pytest

try:
    from backend import link_reader, notify, preorders, server
    from backend.tests.mongo_api import ADMIN, CLIENT, PREP, api, ok  # noqa: F401
except ModuleNotFoundError:
    import link_reader
    import notify
    import preorders
    import server
    from mongo_api import ADMIN, CLIENT, PREP, api, ok  # noqa: F401

CONTACT = {"full_name": "Hela", "phone": "22 333 444", "city": "Tunis"}
CART = "https://onelink.shein.com/53/abc?shc=2_x"
DRESS = {"name": "Robe", "option": "Noir, M", "qty": 2, "site_price": 10.5, "site_currency": "EUR"}
BAG = {"name": "Sac", "qty": 1, "site_price": 5, "site_currency": "EUR"}
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 60
RULES = {"rates": {"EUR": 4}, "service_percent": 10, "delivery_fee": 8}


@pytest.fixture(autouse=True)
def no_limit(monkeypatch):
    monkeypatch.setattr(server.preorders, "PER_MINUTE", 1000)


def send(api, *items, code=201, **kw):
    return ok(api.as_(CLIENT).post("/api/preorders/web", json={"items": list(items), "customer": CONTACT, **kw}), code)


def found(**kw):
    return link_reader.Cart(**{"items": [{"name": " Robe  noire", "option": "M", "qty": 2, "price": 10.499}, {"name": "x", "option": "", "qty": 1, "price": 1},
                                         {"name": "Sac", "option": "", "qty": 0, "price": -3}], "total": 26, "currency": "eur", **kw})


@pytest.mark.parametrize("url, site", [(CART, "shein"), ("https://fr.shein.com/a-p-1.html", "shein"), ("https://www.amazon.fr/dp/1", "amazon"), ("https://amazon.com.tr/x", "amazon"),
                                       ("https://amzn.to/x", "amazon"), ("https://shein.com.evil.example/", "autre"), ("https://notshein.com/", "autre"), ("https://amazon.evil.fr/", "autre"), ("http://[", "autre")])
def test_site_of_a_link(url, site):
    assert preorders.site_of(url) == site


def test_estimate():
    e = preorders.estimate([DRESS, BAG], RULES)
    assert (e["totals"], e["prices"], e["subtotal"], e["total"]) == ({"EUR": 26}, [46.2, 22], 114.4, 122.4)
    for items, rules in (([DRESS, {**BAG, "site_price": None}], RULES), ([DRESS], {**RULES, "rates": {}})):  # a part must not look like the whole
        e = preorders.estimate(items, rules)
        assert e["total"] is None and e["missing"] == 1 and e["totals"] == {"EUR": 21}
    assert preorders.estimate([{"name": "A", "qty": 1}], RULES) is None and preorders.estimate([{**BAG, "site_currency": "TND"}], RULES)["total"] == 13.5


def test_what_the_ai_read_is_checked():
    r = link_reader.cart_result(found())
    assert r == {"items": [{"name": "Robe noire", "option": "M", "qty": 2, "price": 10.5}, {"name": "Sac", "option": "", "qty": 1, "price": None}], "total": 26, "currency": "EUR"}
    assert all(i["price"] is None for i in link_reader.cart_result(found(currency="€?"))["items"])
    with pytest.raises(link_reader.LinkError):
        link_reader.cart_result(found(items=[]))


@pytest.mark.parametrize("provider", ["gemini", "grok", "groq", "openrouter"])
def test_each_service_reads_a_cart(monkeypatch, provider):
    answer, sent = json.dumps(found().model_dump()), []
    shape = {"gemini": {"steps": [{"type": "model_output", "content": [{"type": "text", "text": answer}]}]},
             "grok": {"output": [{"type": "message", "content": [{"type": "output_text", "text": answer}]}]}}.get(provider, {"choices": [{"message": {"content": answer}}]})
    monkeypatch.setattr(link_reader.ai, "call_gemini", lambda b: sent.append(b) or shape)
    monkeypatch.setattr(link_reader.ai, "call_bearer", lambda p, u, b: sent.append(b) or shape)
    assert len(link_reader.ask(provider, "le panier", (PNG, "image/png"), True).items) == 3
    assert '"qty"' in json.dumps(sent[0]) and "le panier" in json.dumps(sent[0])


def test_a_cart_fits_the_free_plan_of_groq(monkeypatch):
    sent = []
    monkeypatch.setattr(link_reader.ai, "call_bearer", lambda p, u, b: sent.append(b) or {"choices": [{"message": {"content": json.dumps(found().model_dump())}}]})
    link_reader.ask("groq", "le panier", (PNG, "image/png"), True)
    assert sent[0]["max_completion_tokens"] + 2048 < 7000  # 8000 tokens a minute, the instructions and the picture included


def test_a_client_opens_their_cart(api, monkeypatch):
    async def address(url):
        if "bad" in url:
            raise link_reader.LinkError("no cart")
        return "https://m.shein.com/fr/cart/share/landing?x=1"
    monkeypatch.setattr(link_reader, "cart_address", address)
    url = "/api/preorders/cart-address"
    assert ok(api.as_(CLIENT).get(url, params={"url": CART}))["url"].startswith("https://m.shein.com/fr/")
    assert api.get(url, params={"url": CART + "bad"}).status_code == 422 and api.get(url, params={"url": "javascript:x"}).status_code == 422
    assert api.get("/api/admin/preorders/cart-address", params={"url": CART}).status_code == 403


def test_several_screenshots_in_a_minute(api, monkeypatch):
    monkeypatch.setattr(link_reader.ai, "has_key", lambda p: True)
    monkeypatch.setattr(link_reader, "ask", lambda *a: found())
    api.as_(CLIENT)
    codes = [api.post("/api/preorders/web/read-cart", data={"text": "Robe noire 10 €"}).status_code for _ in range(link_reader.CART_PER_MINUTE)]
    assert set(codes) == {200}


def test_reading_a_cart(api, monkeypatch):
    asked = []
    monkeypatch.setattr(link_reader.ai, "has_key", lambda p: True)
    monkeypatch.setattr(link_reader, "ask", lambda p, t, shot, cart: asked.append((t, shot and shot[1], cart)) or found())
    api.as_(CLIENT)
    url = "/api/preorders/web/read-cart"
    assert ok(api.post(url, files={"file": ("a.png", PNG, "image/png")}))["currency"] == "EUR"
    assert len(ok(api.post(url, data={"text": "Robe noire M 10,50 € x2"}))["items"]) == 2
    assert asked[0][1:] == ("image/png", True) and "Robe noire" in asked[1][0]
    assert api.post(url).status_code == 400 and api.post(url, files={"file": ("a.txt", b"hello", "text/plain")}).status_code == 400
    monkeypatch.setattr(link_reader, "ask", lambda *a: found(items=[]))
    assert "Aucun article" in ok(api.post(url, data={"text": "page vide du panier"}), 422)["detail"]


def test_a_shared_cart_is_estimated_then_offered(api):
    assert ok(api.as_(CLIENT).get("/api/preorders/pricing"))["rates"] == {"EUR": 5}  # the rule of the shop until it changes it
    assert send(api, DRESS, BAG, site="shein", cart_url=CART)["estimate"]["total"] == 138
    usd = {**DRESS, "site_currency": "USD"}
    assert send(api, usd, site="shein", cart_url=CART)["estimate"]["total"] is None  # no rate: no total made up
    assert api.as_(PREP).put("/api/admin/preorders/pricing", json=RULES).status_code == 403
    assert api.as_(ADMIN).put("/api/admin/preorders/pricing", json={**RULES, "rates": {"EUR": 0}}).status_code == 400
    assert api.put("/api/admin/preorders/pricing", json={**RULES, "exchange": {"EUR": -1}}).status_code == 400
    ok(api.put("/api/admin/preorders/pricing", json={**RULES, "exchange": {"EUR": 3.4}}))
    assert ok(api.as_(PREP).get("/api/admin/preorders/pricing"))["exchange"] == {"EUR": 3.4}
    assert api.as_(CLIENT).get("/api/admin/preorders/pricing").status_code == 403
    assert "exchange" not in ok(api.get("/api/preorders/pricing"))  # the client never sees the margin
    w = send(api, DRESS, BAG, site="shein", cart_url=CART, estimate={"total": 1})
    assert w["estimate"]["total"] == 122.4 and w["site"] == "shein" and w["cart_url"] == CART
    text = "".join(notify._preorder_lines(w))
    assert "Robe" in text
    api.as_(ADMIN)
    assert [x["id"] for x in ok(api.get("/api/admin/preorders", params={"site": "shein", "q": "onelink"}))["items"]][0] == w["id"]
    assert ok(api.get("/api/admin/preorders", params={"site": "amazon"}))["items"] == []
    o = ok(api.post(f"/api/admin/preorders/{w['id']}/offer", json={"prices": w["estimate"]["prices"], "delivery_fee": 8, "eta": "2099-05-20"}))
    assert o["offer"]["total"] == w["estimate"]["total"]  # the offer starts from the very figure the client saw


def test_links_asked_for(api):
    plain = {"name": "Lampe", "qty": 1}
    assert "panier SHEIN" in send(api, plain, site="shein", code=400)["detail"]
    send(api, plain, code=400), send(api, plain, cart_url=CART, code=400)  # another site: one link each, as before
    send(api, {**plain, "url": "https://x.tn/1"}), send(api, plain, site="amazon"), send(api, plain, site="shein", cart_url=CART)
    assert "Amazon" in send(api, plain, site="amazon", cart_url=CART, code=400)["detail"]
    send(api, {**plain, "url": "javascript:alert(1)"}, code=422), send(api, plain, site="shein", cart_url="javascript:x", code=422)
    assert "devise" in send(api, {**plain, "url": "https://x.tn/1", "site_price": 3}, code=400)["detail"]
    send(api, *[{**plain, "url": "https://x.tn/1"}] * 51, code=422)


def test_the_shop_details_the_cart(api):
    ok(api.as_(ADMIN).put("/api/admin/preorders/pricing", json=RULES))
    w = send(api, {"name": "Panier SHEIN", "qty": 1}, site="shein", cart_url=CART)
    url, body = f"/api/admin/preorders/{w['id']}", {"items": [DRESS, BAG], "site": "shein", "cart_url": CART}
    assert api.put(f"{url}/items", json=body).status_code == 403
    d = ok(api.as_(PREP).put(f"{url}/items", json=body))
    assert len(d["items"]) == 2 and d["estimate"]["total"] == 122.4 and d["status"] == "en_attente"
    assert len(ok(api.as_(CLIENT).get("/api/preorders/me"))[0]["items"]) == 2
    ok(api.as_(ADMIN).post(f"{url}/offer", json={"prices": [46.2, 22], "delivery_fee": 8, "eta": "2099-05-20"}))
    assert api.put(f"{url}/items", json=body).status_code == 409  # the client is reading the offer
    ok(api.patch(f"{url}/status", json={"status": "annulee"})), ok(api.patch(f"{url}/status", json={"status": "en_cours"}))
    d = ok(api.put(f"{url}/items", json={**body, "items": [DRESS]}))
    assert d["offer"] is None and len(d["items"]) == 1


def test_an_offer_about_other_articles_is_refused(api):
    w = send(api, {"name": "Panier SHEIN", "qty": 1}, site="shein", cart_url=CART)

    async def race():
        seen = await preorders.get(server.db, w["id"])
        await preorders.replace_items(server.db, seen, [DRESS, BAG], {})
        try:
            await preorders.change(server.db, seen, "offre", "a", {"offer": {"id": "x"}})
        except server.HTTPException as e:
            return e.status_code
    assert api.run(race) == 409


def test_shop_enters_a_cart_for_a_client(api):
    d = ok(api.as_(ADMIN).post("/api/admin/preorders", json={"items": [DRESS], "site": "shein", "customer": CONTACT}), 201)
    assert d["site"] == "shein" and d["estimate"]["totals"] == {"EUR": 21}


SHORT = "https://onelink.shein.com/65/6d1mtgz0p1jf?shc=2_Rzt"


def short_page(**kw):
    data = json.dumps({"group_id": "gIzU3f-Q_", "local_country": "FR", "shc": "2_Rzt", **kw})
    return f'<input id="deeplink" value="sheinlink://applink/share_receiver?data={quote(data)}" style="display: none"/>'


def test_the_cart_behind_a_short_link(api, monkeypatch):
    read = []
    monkeypatch.setattr(link_reader, "fetch", lambda url: (read.append(url), (url, short_page()))[1])
    get = lambda url: api.get("/api/admin/preorders/cart-address", params={"url": url})
    assert get(SHORT).json() == {"url": "https://m.shein.com/fr/cart/share/landing?shc=2_Rzt&group_id=gIzU3f-Q_&local_country=FR&cart_share=1"}
    other = "https://m.shein.com/fr/cart/share/landing?group_id=1"
    assert get(other).json() == {"url": other} and get("https://onelink.shein.com.evil.tn/x").status_code == 200
    assert read == [SHORT]  # nothing else is opened by the server
    assert get("javascript:alert(1)").status_code == 422
    assert "/ar-en/" in link_reader.cart_page(SHORT, short_page(local_country="SA"))


@pytest.mark.parametrize("html", ["<p>expired</p>", short_page(group_id="a b"), short_page(local_country="../x"), '"share_receiver?data=%7Bx"'])
def test_a_short_link_without_a_cart(api, monkeypatch, html):
    monkeypatch.setattr(link_reader, "fetch", lambda url: (url, html))
    assert api.get("/api/admin/preorders/cart-address", params={"url": SHORT}).status_code == 422


QR = "https://api-shein.shein.com/h5/sharejump/appjump?link=RztC_b&localcountry=FR&shc=2_RztC"


@pytest.mark.parametrize("kind, code", [("cart", 200), ("goods", 422)])
def test_the_cart_behind_a_qr_code(api, monkeypatch, kind, code):
    monkeypatch.setattr(link_reader, "fetch", lambda url: (url, f'{{"shareId":"gIzU3f","localcountry":"FR","share_type":"{kind}"}}'))
    r = api.as_(ADMIN).get("/api/admin/preorders/cart-address", params={"url": QR})
    assert r.status_code == code
    assert code != 200 or r.json()["url"] == "https://m.shein.com/fr/cart/share/landing?shc=2_RztC&group_id=gIzU3f&local_country=FR&cart_share=1"


def test_a_failing_ai_is_not_a_bad_picture(api, monkeypatch):
    def down(*_):
        raise link_reader.ai.VisionError(503, "Quota épuisé")
    monkeypatch.setattr(link_reader.ai, "has_key", lambda p: True)
    monkeypatch.setattr(link_reader, "ask", down)
    for who, seen in ((ADMIN, True), (CLIENT, False)):
        r = api.as_(who).post("/api/preorders/web/read-cart", data={"text": "Robe 10,50 EUR x2"})
        assert r.status_code == 503 and ("Quota" in r.json()["detail"]) is seen


def test_the_estimate_rounds_as_the_browser():
    prices = [15.12, 15.02, 22.99, 24.49, 16.99, 13.18]
    e = preorders.estimate([{**BAG, "site_price": p} for p in prices], {"rates": {"EUR": 5}, "service_percent": 0, "delivery_fee": 8})
    assert e["prices"] == [75.6, 75.1, 115, 122.5, 84.9, 65.9] and e["total"] == 547


def test_the_photo_of_an_article_is_kept_only_from_its_site(api):
    photo = "https://img.ltwebstatic.com/images3_pi/2024/11/08/87/1_thumbnail_240x.avif"
    assert send(api, {**DRESS, "image": photo}, BAG, site="shein", cart_url=CART)["items"][0]["image"] == photo
    for bad in ("http://img.ltwebstatic.com/a.jpg", "https://evil.example/a.jpg", "https://img.ltwebstatic.com.evil.example/a.jpg", "https://evil.example@shein.com/a", "javascript:x", "/api/files/1"):
        send(api, {**DRESS, "image": bad}, code=422, site="shein", cart_url=CART)
