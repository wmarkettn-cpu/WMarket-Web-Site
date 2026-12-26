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
               "images": [], "description": "test", "stock": 5, "options": ["A", "B"], "featured": False}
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
        body = {**{k: test_product[k] for k in ["name", "brand", "category", "price", "images", "description", "stock", "options", "featured"]}, "price": 110.0}
        r = requests.put(f"{API}/admin/products/{test_product['id']}", headers=hdr("admin"), json=body)
        assert r.status_code == 200 and r.json()["price"] == 110.0
        assert requests.get(f"{API}/products/{test_product['id']}").json()["price"] == 110.0
        body["price"] = 100.0
        requests.put(f"{API}/admin/products/{test_product['id']}", headers=hdr("admin"), json=body)

    def test_promo_and_status(self, test_product):
        body = {k: test_product[k] for k in ["name", "brand", "category", "price", "images", "description", "stock", "options", "featured"]}
        r = requests.put(f"{API}/admin/products/{test_product['id']}", headers=hdr("admin"), json={**body, "promo_price": test_product["price"]})
        assert r.status_code == 400  # promo price must be below the normal price
        r = requests.put(f"{API}/admin/products/{test_product['id']}", headers=hdr("admin"), json={**body, "promo_price": 90.0})
        pub = requests.get(f"{API}/products/{test_product['id']}").json()
        assert r.status_code == 200 and pub["price"] == 90.0 and pub["old_price"] == test_product["price"]
        assert requests.patch(f"{API}/admin/products/{test_product['id']}/status", headers=hdr("admin"), json={"status": "inactive"}).status_code == 200
        assert test_product["id"] not in [p["id"] for p in requests.get(f"{API}/products").json()]
        assert requests.get(f"{API}/products/{test_product['id']}").json()["available"] is False
        requests.patch(f"{API}/admin/products/{test_product['id']}/status", headers=hdr("admin"), json={"status": "active"})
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
        r = requests.get(f"{API}/users", headers=hdr("admin"), params={"limit": 100})
        assert r.status_code == 200
        d = r.json()
        assert d["roles"] == []  # only a super admin changes roles
        assert TOK["member"]["user_id"] in [u["user_id"] for u in d["users"]]
        r = requests.get(f"{API}/users", headers=hdr("superadmin"))
        assert set(r.json()["roles"]) == {"superadmin", "admin", "preparateur", "service_client", "member"}

    def test_role_change_and_last_superadmin(self):
        uid = TOK["member2"]["user_id"]
        assert requests.patch(f"{API}/users/{uid}/role", headers=hdr("admin"), json={"role": "admin"}).status_code == 403
        r = requests.patch(f"{API}/users/{uid}/role", headers=hdr("superadmin"), json={"role": "admin"})
        assert r.status_code == 200 and r.json()["role"] == "admin"
        assert requests.get(f"{API}/me", headers=hdr("member2")).json()["role"] == "admin"
        r = requests.patch(f"{API}/users/{uid}/role", headers=hdr("superadmin"), json={"role": "member"})
        assert r.status_code == 200
        r = requests.patch(f"{API}/users/{TOK['superadmin']['user_id']}/role", headers=hdr("superadmin"), json={"role": "member"})
        assert r.status_code == 400  # own account
        assert requests.patch(f"{API}/users/nope/role", headers=hdr("superadmin"), json={"role": "member"}).status_code == 404
        assert requests.patch(f"{API}/users/{uid}/role", headers=hdr("superadmin"), json={"role": "god"}).status_code == 400

    def test_block_member(self):
        uid = TOK["member2"]["user_id"]
        r = requests.patch(f"{API}/users/{uid}/block", headers=hdr("admin"), json={"blocked": True, "reason": "Test pytest"})
        assert r.status_code == 200 and r.json()["blocked"]
        assert requests.get(f"{API}/orders/me", headers=hdr("member2")).status_code == 403
        assert requests.get(f"{API}/me", headers=hdr("member2")).json()["blocked"]
        r = requests.patch(f"{API}/users/{uid}/block", headers=hdr("admin"), json={"blocked": False})
        assert r.status_code == 200 and not r.json()["blocked"]
        assert requests.get(f"{API}/admin/audit", headers=hdr("admin")).status_code == 403
        assert requests.get(f"{API}/admin/audit", headers=hdr("superadmin")).status_code == 200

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

    def test_member_and_admin_cannot_change(self):
        for who in ("member", "admin"):  # site settings: super admin only
            r = requests.put(f"{API}/admin/settings", headers=hdr(who), json={"theme": "elegance"})
            assert r.status_code == 403

    def test_unknown_theme_rejected(self):
        r = requests.put(f"{API}/admin/settings", headers=hdr("superadmin"), json={"theme": "nope"})
        assert r.status_code == 400

    def test_admin_switch_and_restore(self):
        before = requests.get(f"{API}/settings").json()["theme"]
        try:
            r = requests.put(f"{API}/admin/settings", headers=hdr("superadmin"), json={"theme": "elegance"})
            assert r.status_code == 200 and r.json()["theme"] == "elegance"
            assert requests.get(f"{API}/settings").json()["theme"] == "elegance"
        finally:
            requests.put(f"{API}/admin/settings", headers=hdr("superadmin"), json={"theme": before})

    def test_custom_theme(self):
        before = requests.get(f"{API}/settings").json()
        custom = {"bg": "#faf7f2", "accent": "#8a5a2b", "text": "#1d1a16", "style": "raffine"}
        try:
            r = requests.put(f"{API}/admin/settings", headers=hdr("superadmin"), json={"theme": "custom", "custom": custom})
            assert r.status_code == 200 and r.json()["theme"] == "custom" and r.json()["custom"] == custom
            bad = requests.put(f"{API}/admin/settings", headers=hdr("superadmin"), json={"theme": "custom", "custom": {**custom, "bg": "red"}})
            assert bad.status_code == 422
            bad = requests.put(f"{API}/admin/settings", headers=hdr("superadmin"), json={"theme": "custom", "custom": {**custom, "style": "x"}})
            assert bad.status_code == 400
        finally:
            requests.put(f"{API}/admin/settings", headers=hdr("superadmin"), json={"theme": before["theme"], "custom": before["custom"]})


# ---- Espace client: addresses, wishlist, order tracking ----
ADDR = {"full_name": "TEST Adresse", "phone": "+216 20 000 000", "gouvernorat": "Ariana", "delegation": "La Soukra",
        "locality": "Chotrana", "postal_code": "2036", "address": "12 rue des Jasmins"}


class TestCustomerSpace:
    def test_addresses_crud_and_default(self):
        for a in requests.get(f"{API}/addresses", headers=hdr("member")).json():
            requests.delete(f"{API}/addresses/{a['id']}", headers=hdr("member"))
        assert requests.get(f"{API}/addresses").status_code == 401
        first = requests.post(f"{API}/addresses", headers=hdr("member"), json=ADDR)
        assert first.status_code == 200, first.text
        a1 = first.json()[0]
        assert a1["is_default"] and "user_id" not in a1  # the first address is the default one
        lst = requests.post(f"{API}/addresses", headers=hdr("member"), json={**ADDR, "label": "Travail", "is_default": True}).json()
        a2 = next(a for a in lst if a["label"] == "Travail")
        assert lst[0]["id"] == a2["id"] and sum(a["is_default"] for a in lst) == 1
        # edit, then switch the default back
        lst = requests.put(f"{API}/addresses/{a1['id']}", headers=hdr("member"), json={**ADDR, "address": "14 rue des Jasmins"}).json()
        assert next(a for a in lst if a["id"] == a1["id"])["address"] == "14 rue des Jasmins"
        lst = requests.post(f"{API}/addresses/{a1['id']}/default", headers=hdr("member")).json()
        assert lst[0]["id"] == a1["id"] and sum(a["is_default"] for a in lst) == 1
        # another client can neither see nor change them
        assert a1["id"] not in [a["id"] for a in requests.get(f"{API}/addresses", headers=hdr("member2")).json()]
        assert requests.put(f"{API}/addresses/{a1['id']}", headers=hdr("member2"), json=ADDR).status_code == 404
        assert requests.delete(f"{API}/addresses/{a1['id']}", headers=hdr("member2")).status_code == 404
        # invalid data
        assert requests.post(f"{API}/addresses", headers=hdr("member"), json={**ADDR, "gouvernorat": "Paris"}).status_code == 400
        assert requests.post(f"{API}/addresses", headers=hdr("member"), json={**ADDR, "postal_code": "12"}).status_code == 422
        # deleting the default hands it to the remaining address
        lst = requests.delete(f"{API}/addresses/{a1['id']}", headers=hdr("member")).json()
        assert [a["id"] for a in lst] == [a2["id"]] and lst[0]["is_default"]
        requests.delete(f"{API}/addresses/{a2['id']}", headers=hdr("member"))

    def test_wishlist_unique_and_availability(self, test_product):
        pid = test_product["id"]
        assert requests.post(f"{API}/wishlist/{pid}").status_code == 401
        for _ in range(2):  # adding twice keeps one entry
            assert requests.post(f"{API}/wishlist/{pid}", headers=hdr("member")).status_code == 200
        mine = [w for w in requests.get(f"{API}/wishlist", headers=hdr("member")).json() if w["product_id"] == pid]
        assert len(mine) == 1 and mine[0]["available"]
        assert pid not in [w["product_id"] for w in requests.get(f"{API}/wishlist", headers=hdr("member2")).json()]
        assert requests.post(f"{API}/wishlist/nope-xyz", headers=hdr("member")).status_code == 404
        try:  # a deactivated product stays in the list but is not available
            requests.patch(f"{API}/admin/products/{pid}/status", headers=hdr("admin"), json={"status": "inactive"})
            w = next(w for w in requests.get(f"{API}/wishlist", headers=hdr("member")).json() if w["product_id"] == pid)
            assert not w["available"] and w["product"] is None
        finally:
            requests.patch(f"{API}/admin/products/{pid}/status", headers=hdr("admin"), json={"status": "active"})
        assert requests.delete(f"{API}/wishlist/{pid}", headers=hdr("member")).status_code == 200
        assert pid not in [w["product_id"] for w in requests.get(f"{API}/wishlist", headers=hdr("member")).json()]

    def test_order_tracking_own_orders_only(self, test_product):
        o = requests.post(f"{API}/orders", headers=hdr("member"), json={
            "items": [{"product_id": test_product["id"], "qty": 1}],
            "customer": {**{k: ADDR[k] for k in ("full_name", "phone", "address", "delegation", "locality", "postal_code")}, "city": "Ariana"}}).json()
        assert o["customer"]["postal_code"] == "2036"
        requests.patch(f"{API}/admin/orders/{o['id']}/status", headers=hdr("admin"), json={"status": "confirmee", "notify": False})
        d = requests.patch(f"{API}/admin/orders/{o['id']}/delivery", headers=hdr("admin"),
                           json={"carrier": "Aramex", "tracking_number": "AX123", "expected_date": "2026-12-30"})
        assert d.status_code == 200 and d.json()["delivery"]["carrier"] == "Aramex"
        assert requests.patch(f"{API}/admin/orders/{o['id']}/delivery", headers=hdr("member"), json={"carrier": "x"}).status_code == 403
        mine = requests.get(f"{API}/orders/me/{o['id']}", headers=hdr("member"))
        assert mine.status_code == 200
        v = mine.json()
        assert v["delivery"]["tracking_number"] == "AX123" and [h["status"] for h in v["history"]] == ["en_attente", "confirmee"]
        assert v["history"][1]["by"] == "wmarket" and "admin_note" not in v  # no admin e-mail exposed
        assert requests.get(f"{API}/orders/me/{o['id']}", headers=hdr("member2")).status_code == 404
        requests.patch(f"{API}/admin/orders/{o['id']}/status", headers=hdr("admin"), json={"status": "annulee", "notify": False})
