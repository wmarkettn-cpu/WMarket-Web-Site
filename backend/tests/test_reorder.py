# Reordering advice, its Excel file and the daily e-mail
import io
import zipfile

try:
    from backend import reorder, server
    from backend.tests.mongo_api import ADMIN, PREP, api, ok  # noqa: F401
except ModuleNotFoundError:
    import reorder
    import server
    from mongo_api import ADMIN, PREP, api, ok  # noqa: F401


def test_advice():
    assert reorder.advice(stock=5, threshold=3, sold=30, days=30, cover=30) == {"sold_30d": 30, "suggested": 25, "days_left": 5, "low": False}
    assert reorder.advice(stock=1, threshold=3, sold=0, days=30, cover=30) == {"sold_30d": 0, "suggested": 0, "days_left": None, "low": True}
    assert reorder.advice(stock=0, threshold=3, sold=3, days=30, cover=30)["suggested"] == 3


def test_list_and_file(api):
    sold = api.product("Vendu", stock=10, purchase_price=20)
    api.product("Dort", stock=1)
    api.product("Bien", stock=50)
    api.set("products", {"id": sold["id"]}, {"created_at": "2024-01-01T00:00:00+00:00"})
    api.order((sold["id"], 6))
    r = ok(api.put("/api/admin/stock/reorder", json={"cover_days": 60}))
    rows = {x["name"]: x for x in r["items"]}
    assert set(rows) == {"Vendu", "Dort"} and rows["Vendu"]["suggested"] == 8 and rows["Vendu"]["purchase_total"] == 160
    assert rows["Dort"]["suggested"] == 0 and rows["Dort"]["low"]
    x = zipfile.ZipFile(io.BytesIO(api.post("/api/admin/stock/reorder/export", json={"product_ids": [sold["id"]]}).content)).read("xl/sharedStrings.xml").decode()
    assert "Vendu" in x and "Dort" not in x and "Fournisseur" in x
    assert b">Vendu<" not in zipfile.ZipFile(io.BytesIO(api.post("/api/admin/stock/reorder/export", json={"product_ids": ["other"]}).content)).read("xl/sharedStrings.xml")
    # an employee sees the quantities, not the costs nor the supplier
    r = api.as_(PREP).get("/api/admin/stock/reorder")
    assert r.json()["cover_days"] == 60 and "purchase" not in r.text
    x = zipfile.ZipFile(io.BytesIO(api.post("/api/admin/stock/reorder/export", json={"product_ids": [sold["id"]]}).content)).read("xl/sharedStrings.xml").decode()
    assert "Fournisseur" not in x


def test_one_email_when_a_product_becomes_low(api, monkeypatch):
    sent, works = [], {"ok": False}

    async def run(fn, products, *_):
        sent.append([p["name"] for p in products])
        return [works]
    monkeypatch.setattr(server, "run_notifications", run)
    monkeypatch.setattr(server.notify, "email_enabled", lambda: True)
    p = api.product(stock=1)
    api.product("Bien", stock=50)
    api.run(server.alert_low_stock)  # the e-mail fails: it is tried again
    works["ok"] = True
    api.run(server.alert_low_stock)
    api.run(server.alert_low_stock)
    assert sent == [["Sac"], ["Sac"]]
    for stock in (40, 0):  # back in stock, then low again: a new e-mail
        api.set("products", {"id": p["id"]}, {"stock": stock})
        api.run(server.alert_low_stock)
    assert len(sent) == 3


def test_email_content(monkeypatch):
    mails = []
    monkeypatch.setattr(server.notify, "admin_emails", lambda: ["a@x.tn"])
    monkeypatch.setattr(server.notify, "send_email", lambda *a, **k: mails.append(a) or {"ok": True})
    server.notify.notify_low_stock([{"name": "<Sac>", "sku": "S1", "stock": 2}, {"name": "B", "sku": "S2", "stock": 0}])
    assert "&lt;Sac&gt;" in mails[0][2] and "épuisé" in mails[0][3] and "2 produit(s)" in mails[0][1]
