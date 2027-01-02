"""The site's API is replaced by a fake one: nothing leaves the computer."""
import asyncio
import base64
import io
import json
import re
import time

import httpx
import pytest
from PIL import Image

import catalogue
import main


def prod(pid, name="Aron", size="42", stock=1, price=100.0, **kw):
    return {"id": pid, "name": name, "brand": "Nike", "category": "chaussures", "subcategory": "", "options": [size] if size else [], "stock": stock,
            "price": price, "old_price": None, "images": [f"/api/files/{pid}.jpg"], "gender": "homme", "condition": "neuf", "featured": False,
            "created_at": f"2027-01-0{pid[-1]}", "available": True, **kw}


PRODUCTS = [prod("p5", size="44", stock=0), prod("p4", size="42"), prod("p3", name="Élan", price=250.0, brand="Puma", old_price=300.0),
            prod("p2", name="Casque", size="", category="electronique", price=600.0, gender=""), prod("p1", name="Vieux", stock=0)]

_png = io.BytesIO()
Image.new("RGB", (1600, 1200), "red").save(_png, "PNG")
PNG = _png.getvalue()


def token(exp=3600, **claims):
    part = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip("=")
    return {"Authorization": f"Bearer {part({'alg': 'RS256'})}.{part({'sub': 'user_1', 'exp': time.time() + exp, **claims})}.sig"}


@pytest.fixture
def site(monkeypatch):
    seen = []

    def answer(request: httpx.Request):
        path = request.url.path.removeprefix("/api")
        seen.append(request)
        if site_state["down"]:
            raise site_state["down"]("down", request=request)
        fixed = {"/products": PRODUCTS, "/settings": {"theme": "custom", "custom": {"bg": "#101418"}}, "/v1/reviews": {"items": [], "stats": {"count": 0}},
                 "/categories": [{"slug": "chaussures", "name": "Chaussures", "count": 4}, {"slug": "sport", "name": "Sport", "count": 0}],
                 "/me": {"user_id": "user_1", "email": "a@b.tn", "name": "A", "phone": "", "role": "superadmin", "permissions": ["x"], "blocked": False, "blocked_reason": ""}}
        if request.url.path.endswith(".png"):
            return httpx.Response(200, content=PNG if "ok" in path else b"<html>")
        if path in fixed:
            return httpx.Response(200, json=fixed[path])
        if path == "/cart":
            ids = request.url.params.get_list("id")
            return httpx.Response(200, json={p["id"]: {"price": p["price"], "stock": p["stock"]} for p in PRODUCTS if p["id"] in ids})
        if m := re.fullmatch(r"/products/(\w+)", path):
            found = [p for p in PRODUCTS if p["id"] == m[1]]
            return httpx.Response(200, json=found[0]) if found else httpx.Response(404, json={"detail": "x"})
        return httpx.Response(200, json={"path": path, "auth": request.headers.get("authorization"), "body": request.content.decode()})

    site_state = {"down": None}
    monkeypatch.setattr(main, "_client", httpx.AsyncClient(transport=httpx.MockTransport(answer)))
    monkeypatch.setattr(main, "_cache", {})
    monkeypatch.setattr(main, "_lock", asyncio.Lock())
    seen_state = type("Site", (), {"seen": seen, "state": site_state})
    return seen_state


def ask(method, path, **kw):
    async def go():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://t") as c:
            return await c.request(method, path, **kw)
    return asyncio.run(go())


def test_sizes_of_one_model_make_one_card(site):
    items = ask("GET", "/mobile/catalog").json()["items"]
    aron = next(i for i in items if i["name"] == "Aron")
    assert aron["id"] == "p4" and not aron["sold_out"]
    assert aron["sizes"] == [{"size": "42", "product_id": "p4", "available": True}, {"size": "44", "product_id": "p5", "available": False}]
    assert items[-1]["name"] == "Vieux"  # sold out: last


@pytest.mark.parametrize("query,names", [
    ("q=elan", ["Élan"]), ("q=puma%20elan", ["Élan"]), ("q=rien", []), ("size=44", []), ("size=42&brand=nike", ["Aron"]),
    ("brand=nike&brand=puma&stock=1", ["Aron", "Casque", "Élan"]), ("promo=1", ["Élan"]), ("price=500", ["Casque"]), ("category=electronique", ["Casque"]),
    ("gender=femme", []),
])
def test_filters(site, query, names):
    assert sorted(i["name"] for i in ask("GET", f"/mobile/catalog?{query}").json()["items"]) == sorted(names, key=str)


def test_sort_and_pages(site):
    r = ask("GET", "/mobile/catalog?sort=price_desc&limit=2&page=2").json()
    assert r["total"] == 4 and r["pages"] == 2 and [i["price"] for i in r["items"]] == [100.0, 100.0]


def test_a_unisex_product_is_for_everyone():
    p = prod("p1", gender="unisexe")
    assert catalogue.passes(p, {"gender": {"femme"}}) and not catalogue.passes(p, {"gender": {"enfant"}})


def test_home_and_product(site):
    h = ask("GET", "/mobile/home").json()
    assert [c["slug"] for c in h["categories"]] == ["chaussures"]
    assert [r["key"] for r in h["rows"]] == ["new", "promo"]
    p = ask("GET", "/mobile/products/p4").json()
    assert {v["id"] for v in p["variants"]} == {"p4", "p5"} and [c["id"] for c in p["similar"]] == ["p3"]
    assert ask("GET", "/mobile/products/zzz").status_code == 404


def test_catalogue_is_kept_when_the_site_is_down(site, monkeypatch):
    assert ask("GET", "/mobile/home").status_code == 200
    monkeypatch.setitem(main._cache, "at", -1e9)
    monkeypatch.setattr(main, "_lock", asyncio.Lock())
    site.state["down"] = httpx.ConnectError
    assert ask("GET", "/mobile/home").status_code == 200


def test_an_order_goes_to_the_site_with_the_clients_session(site):
    auth = token()
    r = ask("POST", "/mobile/orders", headers=auth, json={"items": []})
    assert r.json() == {"path": "/orders", "auth": auth["Authorization"], "body": '{"items":[]}'}


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer x"}, {"Authorization": "Bearer a.b.c"}, token(exp=-60)])
def test_no_valid_session_never_reaches_the_site(site, headers):
    assert ask("GET", "/mobile/orders/me", headers=headers).status_code == 401
    assert not site.seen


def test_an_order_without_answer_is_not_called_a_failure(site):
    site.state["down"] = httpx.ReadTimeout
    r = ask("POST", "/mobile/orders", headers=token(), json={})
    assert r.status_code == 504 and "Vérifie" in r.json()["detail"] and len(site.seen) == 1  # never sent twice


@pytest.mark.parametrize("path", ["/mobile/admin/orders", "/mobile/admin/products", "/mobile/users", "/mobile/v1/admin/reviews", "/mobile/orders/me/..%2F..%2Fadmin",
                                  "/mobile/wishlist/..%2Fadmin", "/mobile/products/..%2Fadmin%2Forders", "/mobile/cron/whatsapp", "/docs", "/openapi.json"])
def test_the_administration_does_not_exist_here(site, path):
    assert ask("GET", path, headers=token()).status_code in (404, 405)
    assert not [r for r in site.seen if "admin" in r.url.path]


def test_no_relayed_route_is_an_admin_one():
    assert not [p for _, p in main.PUBLIC + main.RELAYED if "admin" in p or "cron" in p or "users" in p]


def test_the_profile_hides_the_role(site):
    assert set(ask("GET", "/mobile/me", headers=token()).json()) == {"user_id", "email", "name", "phone", "blocked", "blocked_reason"}


def test_too_long_a_body_is_refused(site):
    assert ask("POST", "/mobile/orders", headers=token(), content=b"x" * 70000).status_code == 413


def test_cart_prices(site):
    assert ask("GET", "/mobile/cart?id=p3&id=p5&id=gone").json() == {"p5": {"price": 100.0, "stock": 0}, "p3": {"price": 250.0, "stock": 1}}


def test_a_picture_is_made_smaller(site):
    r = ask("GET", "/mobile/img/500/api/files/wmarket/products/ok.png")
    assert r.headers["content-type"] == "image/webp" and "max-age=31536000" in r.headers["cache-control"]
    assert Image.open(io.BytesIO(r.content)).size == (500, 375)
    assert str(site.seen[0].url) == "https://www.wmarket.tn/api/files/wmarket/products/ok.png"


@pytest.mark.parametrize("path", ["500/api/files/wmarket/products/bad.png", "501/ok.png", "500/api/admin/orders", "500/api/files/wmarket/../../admin/x.png",
                                  "500/api/files/wmarket/%2e%2e/%2e%2e/admin/x.png", "500/https://evil.tn/ok.png", "500//evil.tn/ok.png"])
def test_only_the_shops_pictures(site, path):
    assert ask("GET", f"/mobile/img/{path}").status_code == 404
    assert not [r for r in site.seen if "admin" in r.url.path or "evil" in str(r.url)]
