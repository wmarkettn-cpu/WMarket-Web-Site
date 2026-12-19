# WMARKET backend regression tests: public catalogue, auth/roles, orders, admin products/upload/orders/users
import io
import json
import os
import struct
import zlib

import pytest
import requests
from dotenv import load_dotenv

load_dotenv("/app/frontend/.env")
BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
API = f"{BASE_URL}/api"
TOK = json.load(open("/tmp/clerk_tokens.json"))  # produced by clerk_helper.py


def hdr(who):
    return {"Authorization": f"Bearer {TOK[who]['token']}"}


def tiny_png():
    raw = b"\x00\xff\x00\x00"
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


@pytest.fixture(scope="module")
def test_product():
    payload = {"name": "TEST_Produit Pytest", "brand": "TEST", "category": "maison", "price": 100.0,
               "old_price": 120.0, "images": [], "description": "test", "stock": 5, "options": ["A", "B"], "featured": False}
    r = requests.post(f"{API}/admin/products", json=payload, headers=hdr("admin"))
    assert r.status_code == 200, r.text
    p = r.json()
    yield p
    requests.delete(f"{API}/admin/products/{p['id']}", headers=hdr("admin"))


# ---- Public catalogue ----
class TestPublic:
    def test_categories(self):
        r = requests.get(f"{API}/categories")
        assert r.status_code == 200
        cats = r.json()
        assert len(cats) == 6
        assert {c["slug"] for c in cats} == {"electronique", "mode", "maison", "beaute", "sport", "enfants"}
        assert all(isinstance(c["count"], int) for c in cats)

    def test_products_list(self):
        r = requests.get(f"{API}/products")
        assert r.status_code == 200
        names = [p["name"] for p in r.json() if not p["name"].startswith("TEST_")]
        assert len(names) == 16
        assert all("_id" not in p for p in r.json())

    def test_filter_category(self):
        r = requests.get(f"{API}/products", params={"category": "electronique"})
        assert r.status_code == 200 and len(r.json()) == 5
        assert all(p["category"] == "electronique" for p in r.json())

    def test_search(self):
        r = requests.get(f"{API}/products", params={"q": "montre"})
        assert r.status_code == 200 and len(r.json()) == 3

    def test_search_special_chars_no_500(self):
        r = requests.get(f"{API}/products", params={"q": "("})
        assert r.status_code == 200, f"regex injection -> {r.status_code}"

    def test_sort(self):
        asc = [p["price"] for p in requests.get(f"{API}/products", params={"sort": "price_asc"}).json()]
        desc = [p["price"] for p in requests.get(f"{API}/products", params={"sort": "price_desc"}).json()]
        assert asc == sorted(asc) and desc == sorted(desc, reverse=True)

    def test_product_404(self):
        r = requests.get(f"{API}/products/nope-xyz")
        assert r.status_code == 404


# ---- Auth & roles ----
class TestAuth:
    def test_me_no_token(self):
        assert requests.get(f"{API}/me").status_code == 401

    def test_me_bad_token(self):
        assert requests.get(f"{API}/me", headers={"Authorization": "Bearer abc.def.ghi"}).status_code == 401

    def test_me_member(self):
        r = requests.get(f"{API}/me", headers=hdr("member"))
        assert r.status_code == 200 and r.json()["role"] == "member"

    def test_me_admin(self):
        r = requests.get(f"{API}/me", headers=hdr("admin"))
        assert r.status_code == 200 and r.json()["role"] == "admin"

    def test_member_forbidden_admin(self):
        for m, path in [("get", "/admin/orders"), ("get", "/admin/stats"), ("get", "/users"), ("post", "/admin/products")]:
            r = getattr(requests, m)(f"{API}{path}", headers=hdr("member"), json={})
            assert r.status_code == 403, f"{path} -> {r.status_code}"


# ---- Admin products CRUD ----
class TestAdminProducts:
    def test_create_visible(self, test_product):
        r = requests.get(f"{API}/products/{test_product['id']}")
        assert r.status_code == 200 and r.json()["name"] == "TEST_Produit Pytest"

    def test_invalid_category(self):
        r = requests.post(f"{API}/admin/products", headers=hdr("admin"), json={"name": "TEST_x", "category": "zzz", "price": 1})
        assert r.status_code == 400

    def test_update(self, test_product):
        body = {**{k: test_product[k] for k in ["name", "brand", "category", "price", "old_price", "images", "description", "stock", "options", "featured"]}, "price": 110.0}
        r = requests.put(f"{API}/admin/products/{test_product['id']}", headers=hdr("admin"), json=body)
        assert r.status_code == 200 and r.json()["price"] == 110.0
        assert requests.get(f"{API}/products/{test_product['id']}").json()["price"] == 110.0
        body["price"] = 100.0
        requests.put(f"{API}/admin/products/{test_product['id']}", headers=hdr("admin"), json=body)

    def test_soft_delete(self):
        r = requests.post(f"{API}/admin/products", headers=hdr("admin"), json={"name": "TEST_ToDelete", "category": "sport", "price": 5})
        pid = r.json()["id"]
        assert requests.delete(f"{API}/admin/products/{pid}", headers=hdr("admin")).status_code == 200
        assert requests.get(f"{API}/products/{pid}").status_code == 404
        assert pid not in [p["id"] for p in requests.get(f"{API}/products").json()]
        assert requests.delete(f"{API}/admin/products/{pid}", headers=hdr("admin")).status_code == 404

    def test_upload_image_and_serve(self):
        r = requests.post(f"{API}/admin/upload", headers=hdr("admin"), files={"file": ("t.png", tiny_png(), "image/png")})
        assert r.status_code == 200, r.text
        url = r.json()["url"]
        assert url.startswith("/api/files/")
        g = requests.get(f"{BASE_URL}{url}")
        assert g.status_code == 200 and g.headers["content-type"].startswith("image/png")
        assert g.content == tiny_png()

    def test_upload_non_image(self):
        r = requests.post(f"{API}/admin/upload", headers=hdr("admin"), files={"file": ("t.txt", b"hello", "text/plain")})
        assert r.status_code == 400

    def test_upload_member_forbidden(self):
        r = requests.post(f"{API}/admin/upload", headers=hdr("member"), files={"file": ("t.png", tiny_png(), "image/png")})
        assert r.status_code == 403


# ---- Orders ----
class TestOrders:
    def test_order_requires_auth(self, test_product):
        r = requests.post(f"{API}/orders", json={"items": [{"product_id": test_product["id"], "qty": 1}],
                                                 "customer": {"full_name": "TEST A", "phone": "20000000", "city": "Tunis", "address": "Rue test"}})
        assert r.status_code == 401

    def test_create_order_flow(self, test_product):
        before = requests.get(f"{API}/products/{test_product['id']}").json()["stock"]
        r = requests.post(f"{API}/orders", headers=hdr("member"), json={
            "items": [{"product_id": test_product["id"], "qty": 2, "option": "A"}],
            "customer": {"full_name": "W MARKET", "phone": "+216 26 500 936", "city": "Sfax", "address": "Rue test 1"}})
        assert r.status_code == 200, r.text
        o = r.json()
        assert o["number"].startswith("WM-") and len(o["number"]) == 9
        assert o["subtotal"] == 200.0 and o["delivery_fee"] == 8.0 and o["total"] == 208.0
        assert o["status"] == "en_attente" and o["payment"] == "cash_on_delivery"
        stock = lambda: requests.get(f"{API}/products/{test_product['id']}").json()["stock"]
        assert stock() == before  # stock is only taken on confirmation
        mine = requests.get(f"{API}/orders/me", headers=hdr("member")).json()
        assert o["id"] in [x["id"] for x in mine]
        other = requests.get(f"{API}/orders/me", headers=hdr("member2")).json()
        assert o["id"] not in [x["id"] for x in other]
        # admin sees & updates status
        all_o = requests.get(f"{API}/admin/orders", headers=hdr("admin")).json()
        assert o["id"] in [x["id"] for x in all_o]
        p = requests.patch(f"{API}/admin/orders/{o['id']}/status", headers=hdr("admin"), json={"status": "confirmee"})
        assert p.status_code == 200 and p.json()["status"] == "confirmee"
        assert stock() == before - 2
        assert requests.patch(f"{API}/admin/orders/{o['id']}/status", headers=hdr("admin"), json={"status": "expediee", "notify": False}).status_code == 200
        assert stock() == before - 2  # not taken twice
        assert requests.patch(f"{API}/admin/orders/{o['id']}/status", headers=hdr("admin"), json={"status": "bad"}).status_code == 400
        assert requests.patch(f"{API}/admin/orders/nope/status", headers=hdr("admin"), json={"status": "livree"}).status_code == 404
        mine = requests.get(f"{API}/orders/me", headers=hdr("member")).json()
        assert [x for x in mine if x["id"] == o["id"]][0]["status"] == "expediee"

    def test_free_delivery_and_server_price(self, test_product):
        # client cannot send price; 3 x 100 = 300 => free delivery
        r = requests.post(f"{API}/orders", headers=hdr("member"), json={
            "items": [{"product_id": test_product["id"], "qty": 3, "price": 1}],
            "customer": {"full_name": "TEST Client", "phone": "20000000", "city": "Tunis", "address": "Rue test 2"}})
        assert r.status_code == 200, r.text
        assert r.json()["subtotal"] == 500.0 and r.json()["delivery_fee"] == 0.0

    def test_insufficient_stock(self, test_product):
        r = requests.post(f"{API}/orders", headers=hdr("member"), json={
            "items": [{"product_id": test_product["id"], "qty": 50}],
            "customer": {"full_name": "TEST Client", "phone": "20000000", "city": "Tunis", "address": "Rue test"}})
        assert r.status_code == 400

    def test_duplicate_lines_oversell(self, test_product):
        # create fresh 2-stock product and send two lines of qty 2
        r = requests.post(f"{API}/admin/products", headers=hdr("admin"), json={"name": "TEST_Oversell", "category": "sport", "price": 10, "stock": 2})
        pid = r.json()["id"]
        try:
            o = requests.post(f"{API}/orders", headers=hdr("member"), json={
                "items": [{"product_id": pid, "qty": 2, "option": "A"}, {"product_id": pid, "qty": 2, "option": "B"}],
                "customer": {"full_name": "TEST Client", "phone": "20000000", "city": "Tunis", "address": "Rue test"}})
            stock = requests.get(f"{API}/products/{pid}").json()["stock"]
            assert o.status_code == 400 and stock >= 0, f"oversold: status={o.status_code} stock={stock}"
        finally:
            requests.delete(f"{API}/admin/products/{pid}", headers=hdr("admin"))

    def test_admin_order_management(self):
        r = requests.post(f"{API}/admin/products", headers=hdr("admin"), json={"name": "TEST_Gestion", "category": "sport", "price": 10, "stock": 3})
        pid = r.json()["id"]
        stock = lambda: requests.get(f"{API}/products/{pid}").json()["stock"]
        try:
            o = requests.post(f"{API}/orders", headers=hdr("member"), json={
                "items": [{"product_id": pid, "qty": 2}],
                "customer": {"full_name": "TEST Gestion", "phone": "20000000", "city": "Tunis", "address": "Rue test"}}).json()
            # unique product reference stored on each line; internal fields hidden from the client
            assert o["items"][0]["ref"] == "P-" + pid.replace("-", "")[:8].upper()
            assert "admin_note" not in o and "notifications" not in o
            assert o["history"][0]["status"] == "en_attente"
            # search by number and by product reference
            for q in (o["number"], o["items"][0]["ref"]):
                found = requests.get(f"{API}/admin/orders", headers=hdr("admin"), params={"q": q}).json()
                assert o["id"] in [x["id"] for x in found]
            s = requests.get(f"{API}/admin/orders/summary", headers=hdr("admin")).json()
            assert set(s["counts"]) == {"en_attente", "confirmee", "expediee", "livree", "annulee"} and "notifications" in s
            # internal note
            n = requests.patch(f"{API}/admin/orders/{o['id']}/note", headers=hdr("admin"), json={"note": "Rappeler"})
            assert n.status_code == 200 and n.json()["admin_note"] == "Rappeler"
            mine = [x for x in requests.get(f"{API}/orders/me", headers=hdr("member")).json() if x["id"] == o["id"]][0]
            assert "admin_note" not in mine
            # pending holds no stock; confirm takes it, cancel puts it back, history is kept
            st = lambda s: requests.patch(f"{API}/admin/orders/{o['id']}/status", headers=hdr("admin"), json={"status": s, "notify": False})
            assert stock() == 3
            assert st("confirmee").status_code == 200 and stock() == 1
            assert st("annulee").status_code == 200 and stock() == 3
            a = st("en_attente")
            assert a.status_code == 200 and stock() == 3
            assert [h["status"] for h in a.json()["history"]] == ["en_attente", "confirmee", "annulee", "en_attente"]
            assert st("confirmee").status_code == 200 and stock() == 1
            assert requests.patch(f"{API}/admin/orders/{o['id']}/note", headers=hdr("member"), json={"note": "x"}).status_code == 403
        finally:
            requests.delete(f"{API}/admin/products/{pid}", headers=hdr("admin"))

    def test_client_edit_and_cancel_pending_order(self):
        r = requests.post(f"{API}/admin/products", headers=hdr("admin"), json={"name": "TEST_Client_Edit", "category": "sport", "price": 10, "stock": 3})
        pid = r.json()["id"]
        stock = lambda: requests.get(f"{API}/products/{pid}").json()["stock"]
        cust = {"full_name": "TEST Edit", "phone": "20000000", "city": "Tunis", "address": "Rue test"}
        try:
            o = requests.post(f"{API}/orders", headers=hdr("member"), json={"items": [{"product_id": pid, "qty": 1}], "customer": cust}).json()
            # edit while pending: quantity and address, totals recomputed at server price
            e = requests.put(f"{API}/orders/{o['id']}", headers=hdr("member"), json={
                "items": [{"product_id": pid, "qty": 3, "price": 1}], "customer": {**cust, "address": "Rue modifiée"}})
            assert e.status_code == 200, e.text
            e = e.json()
            assert e["items"][0]["qty"] == 3 and e["subtotal"] == 30.0 and e["total"] == 38.0
            assert e["customer"]["address"] == "Rue modifiée" and e["status"] == "en_attente"
            assert "notifications" not in e and "admin_note" not in e and stock() == 3
            # over stock, other client, empty order are refused
            assert requests.put(f"{API}/orders/{o['id']}", headers=hdr("member"), json={"items": [{"product_id": pid, "qty": 4}], "customer": cust}).status_code == 400
            assert requests.put(f"{API}/orders/{o['id']}", headers=hdr("member2"), json={"items": [{"product_id": pid, "qty": 1}], "customer": cust}).status_code == 404
            assert requests.post(f"{API}/orders/{o['id']}/cancel", headers=hdr("member2")).status_code == 404
            assert requests.put(f"{API}/orders/{o['id']}", headers=hdr("member"), json={"items": [], "customer": cust}).status_code == 422
            # cancel while pending
            c = requests.post(f"{API}/orders/{o['id']}/cancel", headers=hdr("member"))
            assert c.status_code == 200 and c.json()["status"] == "annulee" and stock() == 3
            assert requests.post(f"{API}/orders/{o['id']}/cancel", headers=hdr("member")).status_code == 409
            # once confirmed by the shop, the client can no longer change it
            o2 = requests.post(f"{API}/orders", headers=hdr("member"), json={"items": [{"product_id": pid, "qty": 1}], "customer": cust}).json()
            assert requests.patch(f"{API}/admin/orders/{o2['id']}/status", headers=hdr("admin"), json={"status": "confirmee", "notify": False}).status_code == 200
            assert requests.put(f"{API}/orders/{o2['id']}", headers=hdr("member"), json={"items": [{"product_id": pid, "qty": 2}], "customer": cust}).status_code == 409
            assert requests.post(f"{API}/orders/{o2['id']}/cancel", headers=hdr("member")).status_code == 409
            assert stock() == 2
        finally:
            requests.delete(f"{API}/admin/products/{pid}", headers=hdr("admin"))

    def test_invalid_customer(self, test_product):
        r = requests.post(f"{API}/orders", headers=hdr("member"), json={
            "items": [{"product_id": test_product["id"], "qty": 1}],
            "customer": {"full_name": "T", "phone": "1", "city": "", "address": ""}})
        assert r.status_code == 422


# ---- Users / roles admin ----
class TestUsers:
    def test_list_users(self):
        r = requests.get(f"{API}/users", headers=hdr("admin"))
        assert r.status_code == 200
        d = r.json()
        assert set(d["roles"]) == {"admin", "member"}
        assert TOK["member"]["user_id"] in [u["user_id"] for u in d["users"]]

    def test_role_change_and_last_admin(self):
        uid = TOK["member2"]["user_id"]
        r = requests.patch(f"{API}/users/{uid}/role", headers=hdr("admin"), json={"role": "admin"})
        assert r.status_code == 200 and r.json()["role"] == "admin"
        assert requests.get(f"{API}/me", headers=hdr("member2")).json()["role"] == "admin"
        r = requests.patch(f"{API}/users/{uid}/role", headers=hdr("admin"), json={"role": "member"})
        assert r.status_code == 200
        r = requests.patch(f"{API}/users/{TOK['admin']['user_id']}/role", headers=hdr("admin"), json={"role": "member"})
        assert r.status_code == 409
        assert requests.patch(f"{API}/users/nope/role", headers=hdr("admin"), json={"role": "member"}).status_code == 404
        assert requests.patch(f"{API}/users/{uid}/role", headers=hdr("admin"), json={"role": "god"}).status_code == 403

    def test_stats(self):
        r = requests.get(f"{API}/admin/stats", headers=hdr("admin"))
        assert r.status_code == 200
        assert {"products", "orders", "pending", "revenue"} <= set(r.json())


# ---- Site settings ----
class TestSiteSettings:

    def test_public_settings(self):
        r = requests.get(f"{API}/settings")
        assert r.status_code == 200
        d = r.json()
        assert d["theme"] in d["themes"] and {"urbain", "elegance"} <= set(d["themes"])

    def test_member_cannot_change(self):
        r = requests.put(f"{API}/admin/settings", headers=hdr("member"), json={"theme": "elegance"})
        assert r.status_code == 403

    def test_unknown_theme_rejected(self):
        r = requests.put(f"{API}/admin/settings", headers=hdr("admin"), json={"theme": "nope"})
        assert r.status_code == 400

    def test_admin_switch_and_restore(self):
        before = requests.get(f"{API}/settings").json()["theme"]
        try:
            r = requests.put(f"{API}/admin/settings", headers=hdr("admin"), json={"theme": "elegance"})
            assert r.status_code == 200 and r.json()["theme"] == "elegance"
            assert requests.get(f"{API}/settings").json()["theme"] == "elegance"
        finally:
            requests.put(f"{API}/admin/settings", headers=hdr("admin"), json={"theme": before})

    def test_custom_theme(self):
        before = requests.get(f"{API}/settings").json()
        custom = {"bg": "#faf7f2", "accent": "#8a5a2b", "text": "#1d1a16", "style": "raffine"}
        try:
            r = requests.put(f"{API}/admin/settings", headers=hdr("admin"), json={"theme": "custom", "custom": custom})
            assert r.status_code == 200 and r.json()["theme"] == "custom" and r.json()["custom"] == custom
            bad = requests.put(f"{API}/admin/settings", headers=hdr("admin"), json={"theme": "custom", "custom": {**custom, "bg": "red"}})
            assert bad.status_code == 422
            bad = requests.put(f"{API}/admin/settings", headers=hdr("admin"), json={"theme": "custom", "custom": {**custom, "style": "x"}})
            assert bad.status_code == 400
        finally:
            requests.put(f"{API}/admin/settings", headers=hdr("admin"), json={"theme": before["theme"], "custom": before["custom"]})
