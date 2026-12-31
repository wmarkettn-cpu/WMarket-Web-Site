# Supplier purchase orders: figures, unique reference, Excel import. The API flow needs a real MongoDB:
#   TEST_MONGO_URL=mongodb://127.0.0.1:27017 pytest tests/test_purchases.py   (its own database, dropped at the end)
import io
import os
import uuid
import zipfile
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from motor.motor_asyncio import AsyncIOMotorClient

try:
    from backend import product_import, purchase_export, purchases, server
except ModuleNotFoundError:
    import product_import
    import purchase_export
    import purchases
    import server

ADMIN = {"user_id": "a1", "email": "admin@x.tn", "role": "admin"}
CLIENT = {"user_id": "u1", "email": "c@x.tn", "role": "member"}
CATS = [{"slug": "beaute", "name": "Beauté", "ar": ""}]


def order(status, qty=1, price=100, returned=0, discount=0, pid="p1"):
    return {"id": "o1", "number": "WM-1", "status": status, "created_at": "2026-12-25", "loyalty_discount": discount,
            "customer": {"full_name": "Sami", "phone": "20000000"},
            "items": [{"product_id": pid, "price": price, "qty": qty, "returned_qty": returned}]}


def line(*orders, **product):
    p = {"id": "p1", "name": "Sac", "price": 100, "stock": 3, "purchase_price": 60, "purchase_qty": 5, **product}
    return purchases.product_line(p, [s for o in orders for s in purchases.order_sales(o).get("p1", [])])


# ---------- Figures ----------
def test_only_confirmed_orders_count_as_sales():
    x = line(order("en_attente", 2), order("confirmee"), order("livree"))
    assert (x["sold_qty"], x["pending_qty"], x["revenue"], x["delivered_revenue"]) == (2, 2, 200, 100)
    assert x["purchase_total"] == 300 and x["profit"] == 80 and x["sale_state"] == "partiel"
    assert x["sales"][0]["client"] == "Sami" and x["sales"][0]["sold"] == 0
    assert line(order("en_attente"))["sale_state"] == "non_vendu"


def test_returns_and_loyalty_discount_lower_the_turnover():
    x = line(order("livree", qty=3, returned=1, discount=30))  # 300 DT of articles paid 270: 90 DT each
    assert x["sold_qty"] == 2 and x["revenue"] == 180 and x["profit"] == 60
    assert line(order("livree", returned=1))["revenue"] == 0


def test_sold_out_and_quantity_never_typed():
    assert line(order("livree", 5), stock=0)["sale_state"] == "vendu"
    x = line(order("livree", 2), purchase_qty=None)
    assert x["purchase_qty"] == 5 and x["sale_state"] == "partiel"


def test_units_sold_outside_the_site():
    x = line(order("livree"), stock=0, purchase_qty=3, purchase_sold=2, purchase_sold_price=90)
    assert (x["sold_qty"], x["revenue"], x["delivered_revenue"], x["profit"], x["sale_state"]) == (3, 280, 280, 100, "vendu")
    y = line(stock=0, purchase_qty=1, purchase_sold=1)  # nobody wrote the price down: sold, but no invented loss
    assert (y["sold_qty"], y["revenue"], y["profit"], y["sale_state"]) == (1, 0, None, "vendu")
    t = purchases.totals([x, y])
    assert t["profit"] == 100 and t["missing_sale_price"] == 1 and t["missing_cost"] == 0
    assert not [k for k in server.public_view({"id": "p1", "name": "Sac", "price": 1, "purchase_sold": 2, "purchase_sold_price": 90}) if "sold" in k]


def test_profit_leaves_out_products_without_purchase_price():
    t = purchases.totals([line(order("livree")), line(order("livree"), purchase_price=None)])
    assert t["revenue"] == 200 and t["profit"] == 40 and t["missing_cost"] == 1 and t["purchase_total"] == 300
    assert t["articles"] == 2 and t["units"] == 10 and t["partiel"] == 2
    assert purchases.totals([])["profit"] == 0


# ---------- Import and secrecy ----------
def test_purchase_price_column():
    rows = [["Nom", "Prix", "Catégorie", "Prix d'achat (DT)"], ["A", "100", "beaute", "60,500"], ["B", "100", "beaute", ""],
            ["C", "100", "beaute", "abc"], ["D", "100", "beaute", "120"]]
    _, (a, b, c, d) = product_import.rows_to_products(rows, CATS, None)
    assert a["product"]["purchase_price"] == 60.5 and a["product"]["price"] == 100
    assert b["product"]["purchase_price"] is None and not b["errors"]
    assert c["errors"] and any("supérieur" in w for w in d["warnings"])


def test_shop_never_sees_purchase_data():
    seen = server.public_view({"id": "p1", "name": "Sac", "price": 100, "purchase_price": 60, "purchase_order_id": "x", "purchase_qty": 5})
    assert not [k for k in seen if k.startswith("purchase")]


# ---------- PDF and Excel files ----------
def exported(*lines, **fields):
    return {"reference": "BC-20261225-01", "date": "2026-12-25", "supplier": "Grossiste", "supplier_phone": "", "note": "SECRET",
            "status": "brouillon", "totals": purchases.totals(list(lines)), "products": list(lines), **fields}


def sheet_xml(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return "".join(z.read(n).decode() for n in z.namelist() if n.endswith(".xml"))


def test_excel_file_holds_the_purchase_and_nothing_internal():
    po = exported(line(order("livree", price=777), price=777), line(name="=1+1", purchase_price=None))
    xml = sheet_xml(purchase_export.to_xlsx(po))
    assert "BC-20261225-01" in xml and "25/12/2026" in xml and "Grossiste" in xml
    assert "<v>300</v>" in xml and "SUM(F10:F11)" in xml and "1 article(s) sans prix" in xml
    assert "<t>=1+1</t>" in xml and "<f>1+1</f>" not in xml
    assert not [s for s in ("Sami", "20000000", "777", "SECRET") if s in xml]


def test_files_of_empty_long_and_arabic_purchase_orders():
    many = [line(name=f"Produit {i} " + "long " * 30) for i in range(80)]
    for po in (exported(), exported(*many), exported(line(name="سماعة بلوتوث\n", brand="Sony"), supplier="شركة")):
        assert purchase_export.to_pdf(po).startswith(b"%PDF")
        assert zipfile.ZipFile(io.BytesIO(purchase_export.to_xlsx(po))).testzip() is None


def test_amounts_and_names():
    assert purchase_export.amount(1234567.5) == "1\u00a0234\u00a0567,500" and purchase_export.amount(0) == "0,000"
    assert purchase_export.designation({"brand": "Nike", "name": "NIKE Air"}) == "NIKE Air"
    assert purchase_export.designation({"brand": "Nike", "name": "Air"}) == "Nike Air"


# ---------- API on a real MongoDB ----------
@pytest.fixture
def api(monkeypatch):
    url = os.environ.get("TEST_MONGO_URL")
    if not url:
        pytest.skip("TEST_MONGO_URL not set")
    client = AsyncIOMotorClient(url, serverSelectionTimeoutMS=5000)
    name = f"wm_test_{uuid.uuid4().hex[:10]}"
    monkeypatch.setattr(server, "db", client[name])

    async def nothing(*_, **__):
        return []
    monkeypatch.setattr(server, "seed_products", nothing)
    monkeypatch.setattr(server, "run_notifications", nothing)
    monkeypatch.setattr(server.rate_limit, "SENSITIVE_PER_MINUTE", 10000)
    actor = {"who": ADMIN}
    server.app.dependency_overrides[server.current_member] = lambda: actor["who"]
    try:
        with TestClient(server.app) as c:
            c.actor = actor
            c.portal.call(server.ensure_indexes)
            yield c
            c.portal.call(client.drop_database, name)
    finally:
        server.app.dependency_overrides.clear()
        client.close()


def ok(r, code=200):
    assert r.status_code == code, r.text
    return r.json()


def product(api, name="Sac", **kw):
    return ok(api.post("/api/admin/products", json={"name": name, "category": "mode", "price": 100, "stock": 5, **kw}))


def sell(api, pid, qty=1, status="livree"):
    o = ok(api.post("/api/admin/orders", json={"items": [{"product_id": pid, "qty": qty}], "confirm": True, "notify": False,
                    "customer": {"full_name": "Hela", "phone": "22333444", "city": "Tunis", "address": "5 rue X"}}), 201)
    return ok(api.patch(f"/api/admin/orders/{o['id']}/status", json={"status": status, "notify": False}))


PO = "/api/admin/purchase-orders"


def test_purchase_order_flow(api):
    a, b = product(api, "A", purchase_price=60), product(api, "B")
    sell(api, b["id"], 2)
    po = ok(api.post(PO, json={"supplier": "  Grossiste   Sfax ", "product_ids": [a["id"]]}), 201)
    day = server.today_tn().replace("-", "")
    assert po["reference"] == f"BC-{day}-01" and po["supplier"] == "Grossiste Sfax" and po["status"] == "brouillon"
    po = ok(api.post(f"{PO}/{po['id']}/products", json={"ids": [a["id"], b["id"]]}))
    assert po["assigned"] == 1 and po["reference"] == f"BC-{day}-01"  # the content does not change it
    lines = {x["name"]: x for x in po["products"]}
    assert lines["B"]["purchase_qty"] == 5 and lines["B"]["stock"] == 3  # 3 left + 2 already sold
    assert lines["B"]["sales"][0]["client"] == "Hela" and lines["B"]["sale_state"] == "partiel"
    assert po["totals"]["purchase_total"] == 300 and po["totals"]["revenue"] == 200 and po["totals"]["missing_cost"] == 1
    po = ok(api.patch(f"{PO}/{po['id']}/products/{b['id']}", json={"purchase_price": 40, "purchase_qty": 5}))
    assert po["totals"]["purchase_total"] == 500 and po["totals"]["profit"] == 120
    over = ok(api.get(PO))
    assert over["totals"]["purchase_total"] == 500 and over["unassigned"] == 0 and over["suppliers"] == ["Grossiste Sfax"]

    closed = ok(api.put(f"{PO}/{po['id']}", json={"supplier": "Grossiste Sfax", "status": "cloture"}))
    assert closed["status"] == "cloture" and closed["totals"] == po["totals"]
    assert api.put(f"{PO}/{po['id']}", json={"status": "autre"}).status_code == 422

    # Product table and form
    rows = ok(api.get("/api/admin/products", params={"purchase_order": po["id"]}))["items"]
    assert {r["name"]: (r["sold_qty"], r["purchase_order_ref"]) for r in rows} == {"A": (0, po["reference"]), "B": (2, po["reference"])}
    base = {"name": "A", "category": "mode", "price": 100, "stock": 5}
    assert ok(api.put(f"/api/admin/products/{a['id']}", json=base))["purchase_price"] == 60  # not sent: kept
    moved = ok(api.put(f"/api/admin/products/{a['id']}", json={**base, "purchase_price": 55, "purchase_order_id": None}))
    assert moved["purchase_price"] == 55 and moved["purchase_order_id"] is None
    assert api.put(f"/api/admin/products/{a['id']}", json={**base, "purchase_order_id": "nope"}).status_code == 400
    assert [p["name"] for p in ok(api.get(f"{PO}/none"))["products"]] == ["A"]
    assert all("purchase_price" not in p for p in ok(api.get("/api/products")))

    # Deleting it keeps the products, and its number is not given again
    assert ok(api.delete(f"{PO}/{po['id']}"))["products"] == 1
    assert ok(api.get(f"/api/admin/products/{b['id']}"))["purchase_price"] == 40
    assert api.get(f"{PO}/{po['id']}").status_code == 404
    assert ok(api.post(PO, json={}), 201)["number"] == f"BC-{day}-02"
    api.actor["who"] = CLIENT
    assert api.get(PO).status_code == 403 and api.post(PO, json={}).status_code == 403


def test_export_route(api):
    po = ok(api.post(PO, json={"supplier": "Ali", "product_ids": [product(api, "A", purchase_price=60)["id"]]}), 201)
    for kind, start in (("pdf", b"%PDF"), ("xlsx", b"PK")):
        r = api.get(f"{PO}/{po['id']}/export", params={"format": kind})
        assert r.status_code == 200 and r.content.startswith(start)
        assert r.headers["content-type"] == purchase_export.MEDIA_TYPES[kind]
        assert f'{po["reference"]}.{kind}' in r.headers["content-disposition"]
    assert api.get(f"{PO}/{po['id']}/export", params={"format": "doc"}).status_code == 422
    assert api.get(f"{PO}/nope/export").status_code == 404 and api.get(f"{PO}/none/export").status_code == 404
    api.actor["who"] = CLIENT
    assert api.get(f"{PO}/{po['id']}/export").status_code == 403


def test_import_creates_its_purchase_order(api):
    def send(data="Nom;Prix;Categorie;Prix achat;Stock\nA;100;mode;60;3\nB;50;mode;;2\nC;;mode;1;1\n", **params):
        return ok(api.post("/api/admin/products/import", params=params, files={"file": ("p.csv", data.encode())}))
    assert send(dry_run=True)["purchase_order"] is None and not ok(api.get(PO))["items"]
    r = send(dry_run=False, supplier="Ali")
    assert r["created"] == 2 and r["purchase_order"]["reference"].endswith("-01")
    po = ok(api.get(f"{PO}/{r['purchase_order']['id']}"))
    assert po["supplier"] == "Ali" and po["totals"]["units"] == 5 and po["totals"]["purchase_total"] == 180
    assert send(dry_run=False, purchase_order=po["id"])["purchase_order"]["reference"] == po["reference"]
    assert send(dry_run=False, purchase_order="none")["purchase_order"] is None
    assert send("Nom;Prix;Categorie\nX;;mode\n", dry_run=False)["created"] == 0
    assert len(ok(api.get(PO))["items"]) == 1  # nothing imported: no empty purchase order


def test_import_of_units_already_sold(api):
    text = ("Nom;Référence;Prix;Categorie;Prix achat;Stock;Vendu;Prix vendu\nA;A1;100;mode;60;0;1;80\nB;B1;50;mode;20;2;1;\n"
            "C;C1;50;mode;20;;oui;40\nD;D1;50;mode;20;1;;\n")
    r = ok(api.post("/api/admin/products/import", params={"dry_run": False}, files={"file": ("p.csv", text.encode())}))
    assert r["created"] == 4 and any("Prix vendu inconnu" in w for w in r["rows"][1]["warnings"])
    po = ok(api.get(f"{PO}/{r['purchase_order']['id']}"))
    lines = {p["name"]: p for p in po["products"]}
    assert {k: (p["purchase_qty"], p["stock"], p["sold_qty"], p["profit"]) for k, p in lines.items()} == {
        "A": (1, 0, 1, 20), "B": (3, 2, 1, None), "C": (1, 0, 1, 20), "D": (1, 1, 0, 0)}
    # Taken out of the order then put back: the units sold are still counted as bought
    b = lines["B"]["id"]
    ok(api.post(f"{PO}/{po['id']}/products/remove", json={"ids": [b]}))
    again = ok(api.post(f"{PO}/{po['id']}/products", json={"ids": [b]}))
    assert next(p for p in again["products"] if p["id"] == b)["purchase_qty"] == 3
    # A caller that ignores this field does not erase it; the form can change it
    body = {"name": "B", "category": "mode", "price": 50, "stock": 2, "purchase_order_id": po["id"]}
    p = ok(api.put(f"/api/admin/products/{b}", json=body))
    assert p["purchase_qty"] == 3 and ok(api.get(f"/api/admin/products/{b}"))["purchase_sold"] == 1
    p = ok(api.put(f"/api/admin/products/{b}", json={**body, "purchase_sold": 2, "purchase_sold_price": 45}))
    assert (p["purchase_qty"], p["purchase_sold"], p["purchase_sold_price"]) == (4, 2, 45)


def test_reference_can_be_typed_and_renamed(api):
    day = server.today_tn().replace("-", "")
    a = ok(api.post(PO, json={"number": "  Facture   n°12/é ", "note": "Payer le 5", "product_ids": [product(api)["id"]]}), 201)
    assert a["reference"] == "Facture n°12/é" and a["note"] == "Payer le 5"
    r = api.get(f"{PO}/{a['id']}/export", params={"format": "xlsx"})
    assert r.status_code == 200 and 'filename="Facture-n-12.xlsx"' in r.headers["content-disposition"]
    b = ok(api.post(PO, json={}), 201)
    assert b["reference"] == f"BC-{day}-01"
    assert api.post(PO, json={"number": "FACTURE n°12/É"}).status_code == 409
    assert api.put(f"{PO}/{b['id']}", json={"number": "facture n°12/é"}).status_code == 409
    renamed = ok(api.put(f"{PO}/{a['id']}", json={"number": f"BC-{day}-02", "note": "x"}))
    assert renamed["reference"] == f"BC-{day}-02" and len(renamed["products"]) == 1
    assert ok(api.put(f"{PO}/{a['id']}", json={"number": " "}))["reference"] == f"BC-{day}-02"  # empty: unchanged
    assert ok(api.get("/api/admin/products"))["items"][0]["purchase_order_ref"] == f"BC-{day}-02"
    assert ok(api.post(PO, json={}), 201)["reference"] == f"BC-{day}-03"  # skips the typed one
    assert api.put(f"{PO}/nope", json={"number": "Z"}).status_code == 404


def test_import_with_typed_reference_and_note(api):
    def send(**data):
        return api.post("/api/admin/products/import", params={"dry_run": False}, data=data,
                        files={"file": ("p.csv", b"Nom;Prix;Categorie\nA;100;mode\n")})
    po = ok(send(number="LOT-7", note="Arrivage"))["purchase_order"]
    assert po["reference"] == "LOT-7" and ok(api.get(f"{PO}/{po['id']}"))["note"] == "Arrivage"
    assert send(number="lot-7").status_code == 409
    assert ok(api.get("/api/admin/products"))["total"] == 1  # refused: nothing imported
    auto = ok(send())["purchase_order"]
    assert auto["reference"].startswith("BC-") and ok(api.get(f"{PO}/{auto['id']}"))["note"] == "Import p.csv"


def test_numbers_are_unique_when_created_together(api):
    with ThreadPoolExecutor(8) as pool:
        numbers = list(pool.map(lambda _: ok(api.post(PO, json={}), 201)["number"], range(24)))
    assert len(set(numbers)) == 24


def test_selling_price_typed_in_the_purchase_order(api):
    p = product(api, "A", purchase_price=60)
    po = ok(api.post(PO, json={"supplier": "Ali", "product_ids": [p["id"]]}), 201)
    url, line = f"{PO}/{po['id']}/products/{p['id']}", {"purchase_price": 60, "purchase_qty": 5}
    x = ok(api.patch(url, json={**line, "price": 150.5}))["products"][0]
    assert (x["price"], x["purchase_price"], x["purchase_qty"]) == (150.5, 60, 5)
    assert ok(api.patch(url, json=line))["products"][0]["price"] == 150.5  # not sent: kept
    assert ok(api.get(f"/api/products/{p['id']}"))["price"] == 150.5  # the shop follows
    assert api.patch(url, json={**line, "price": 0}).status_code == 422

    async def promo():
        await server.db.products.update_one({"id": p["id"]}, {"$set": {"promo_price": 100}})
    api.portal.call(promo)
    assert "promo" in ok(api.patch(url, json={**line, "price": 90}), 409)["detail"]
    assert ok(api.patch(url, json={**line, "price": 120}))["products"][0]["price"] == 120
    assert api.patch(f"{PO}/nope/products/{p['id']}", json={**line, "price": 120}).status_code == 404


def test_turnover_typed_in_the_purchase_order(api):
    p, q = product(api, "A", purchase_price=60, purchase_sold=3), product(api, "B", purchase_price=60)
    po = ok(api.post(PO, json={"supplier": "Ali", "product_ids": [p["id"], q["id"]]}), 201)
    url, line = f"{PO}/{po['id']}/products/", {"purchase_price": 60, "purchase_qty": 8}

    def read(r, pid):
        x = next(x for x in ok(r)["products"] if x["id"] == pid)
        return x["revenue"], x["profit"], x["missing_sale_price"]
    assert read(api.get(f"{PO}/{po['id']}"), p["id"]) == (0, None, True)
    assert read(api.patch(url + p["id"], json={**line, "revenue": 250}), p["id"]) == (250, 70, False)  # 3 pieces: nothing lost in the division
    assert read(api.patch(url + p["id"], json=line), p["id"]) == (250, 70, False)
    assert "commandes du site" in ok(api.patch(url + q["id"], json={**line, "revenue": 10}), 409)["detail"]
    assert api.patch(url + "nope", json={**line, "revenue": 10}).status_code == 404
