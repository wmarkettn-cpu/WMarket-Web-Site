# Expenses: who, receipts, filters, history, approval and export
import io
import zipfile

try:
    from backend import server
    from backend.tests.mongo_api import ADMIN, BOSS, PREP, api, ok  # noqa: F401
except ModuleNotFoundError:
    import server
    from mongo_api import ADMIN, BOSS, PREP, api, ok  # noqa: F401

URL = "/api/admin/finance/expenses"
E = {"date": "2026-01-10", "category": "loyer", "amount": 100, "payment_method": "virement", "payee": "  Ali   Ben ", "note": "Janvier"}


def add(api, code=201, **kw):
    return ok(api.post(URL, json={**E, **kw}), code)


def find(api, **params):
    return ok(api.get(URL, params=params))


def profit_expenses(api):
    return ok(api.get("/api/admin/finance/report", params={"start": "2026-01-01", "end": "2026-03-31"}))["totals"]["expenses"]


def test_fields_history_and_audit(api):
    e = add(api)
    assert (e["created_by"], e["payee"], e["status"], e["history"][0]["action"]) == ("admin@x.tn", "Ali Ben", "validee", "creation")
    add(api, code=422, payment_method="troc")
    same = ok(api.put(f"{URL}/{e['id']}", json={**E, "payee": "Ali Ben"}))
    assert len(same["history"]) == 1  # nothing changed
    x = ok(api.as_(BOSS).put(f"{URL}/{e['id']}", json={**E, "amount": 120, "note": ""}))
    assert x["created_by"] == "admin@x.tn" and x["history"][1]["by"] == "boss@x.tn"
    assert [(c["field"], c["from"], c["to"]) for c in x["history"][1]["changes"]] == [("amount", 100, 120), ("note", "Janvier", "")]
    assert api.put(f"{URL}/nope", json=E).status_code == 404
    assert api.as_(PREP).get(URL).status_code == 403


def test_filters_figures_and_export(api):
    add(api)
    add(api, date="2026-03-05", category="publicite", amount=30.5, payee="Meta", note="=1+1")
    add(api.as_(BOSS), date="2026-03-06", category="publicite", amount=10, payment_method="")

    async def legacy():  # an expense recorded before these fields existed
        await server.db.expenses.insert_one({"id": "old", "date": "2026-02-01", "category": "autre", "amount": 5, "note": "", "created_by": "z@x.tn", "created_at": "2026"})
    api.run(legacy)
    r = find(api)
    assert r["stats"]["total"] == 145.5 and r["total"] == 4 and r["users"] == ["admin@x.tn", "boss@x.tn", "z@x.tn"]
    assert [m["amount"] for m in r["stats"]["by_month"]] == [100, 5, 40.5] and r["stats"]["without_receipt"] == 4
    count = lambda **p: find(api, **p)["total"]  # noqa: E731
    assert count(start="2026-03-01") == 2 and count(end="2026-01-31") == 1 and count(start="2026-02-01", end="2026-03-05") == 2
    assert count(category="publicite") == 2 and count(user="boss@x.tn") == 1 and count(payment="virement") == 2 and count(q="meta") == 1
    assert count(q=".*") == 0 and count(status="validee") == 4 and count(status="refusee") == 0
    assert find(api, q="rien")["stats"]["by_month"] == []
    assert api.get(URL, params={"start": "2026-02-31"}).status_code == 400

    f = api.get(f"{URL}/export", params={"category": "publicite"})
    with zipfile.ZipFile(io.BytesIO(f.content)) as z:
        xml = "".join(z.read(n).decode() for n in z.namelist() if n.endswith(".xml"))
    assert "Meta" in xml and "Loyer" not in xml and "<t>=1+1</t>" in xml and "<v>40.5</v>" in xml
    assert api.get(f"{URL}/export", params={"q": "rien"}).status_code == 200


def test_receipts_are_private_and_removed_with_the_expense(api):
    e, pdf = add(api), b"%PDF-1.4 test"

    def send(data, name="reçu/1.pdf"):
        return api.post(f"{URL}/{e['id']}/files", files={"file": (name, data, "application/pdf")})
    a = ok(send(pdf))["attachments"][0]
    assert a["name"] == "reçu 1.pdf" and a["by"] == "admin@x.tn" and a["type"] == "application/pdf"
    r = api.get(f"{URL}/{e['id']}/files/{a['id']}")
    assert r.content == pdf and r.headers["content-disposition"].startswith("attachment") and "no-store" in r.headers["cache-control"]
    assert send(b"<html><script>").status_code == 400 and send(b"%PDF-" + b"x" * (4 * 1024 * 1024)).status_code == 400
    assert api.get(f"/api/files/{a['id']}").status_code == 404 and api.get(f"{URL}/other/files/{a['id']}").status_code == 404
    assert api.as_(PREP).get(f"{URL}/{e['id']}/files/{a['id']}").status_code == 403
    api.as_(ADMIN)
    for _ in range(9):
        ok(send(b"\x89PNG\r\n\x1a\n", "a.png"))
    assert send(pdf).status_code == 409
    left = ok(api.delete(f"{URL}/{e['id']}/files/{a['id']}"))
    assert len(left["attachments"]) == 9 and left["history"][-1]["action"] == "fichier_retire"
    assert api.get(f"{URL}/{e['id']}/files/{a['id']}").status_code == 404
    ok(api.delete(f"{URL}/{e['id']}"))

    async def stored():
        return await server.db["expense_files.files"].count_documents({}) + await server.db["expense_files.chunks"].count_documents({})
    assert api.run(stored) == 0


def test_approval(api):
    kept = add(api, amount=70)
    cfg = {"approval": True, "approval_from": 50}
    assert api.put(f"{URL}/settings", json=cfg).status_code == 403
    ok(api.as_(BOSS).put(f"{URL}/settings", json=cfg))
    assert add(api, amount=60)["status"] == "validee"  # whoever approves needs no approval
    api.as_(ADMIN)
    assert add(api, amount=49)["status"] == "validee"
    big = add(api, amount=200)
    assert big["status"] == "en_attente" and profit_expenses(api) == 179
    r = find(api)
    assert r["waiting"] == 1 and not r["can_approve"] and r["stats"]["total"] == 179 and r["stats"]["waiting"] == {"count": 1, "amount": 200}
    decision = f"{URL}/{big['id']}/decision"
    assert api.post(decision, json={"status": "validee"}).status_code == 403
    assert ok(api.as_(BOSS).post(decision, json={"status": "refusee", "note": "Trop cher"}))["history"][-1]["note"] == "Trop cher"
    assert api.post(decision, json={"status": "validee"}).status_code == 409 and profit_expenses(api) == 179
    api.as_(ADMIN)
    body = {**E, "amount": 150}
    assert ok(api.put(f"{URL}/{big['id']}", json=body))["status"] == "en_attente"  # corrected: asked again
    ok(api.as_(BOSS).post(decision, json={"status": "validee"}))
    assert profit_expenses(api) == 329
    api.as_(ADMIN)
    assert ok(api.put(f"{URL}/{big['id']}", json={**body, "note": "Précision"}))["status"] == "validee"  # a comment only
    assert api.delete(f"{URL}/{kept['id']}").status_code == 403
    assert ok(api.put(f"{URL}/{big['id']}", json={**body, "amount": 400}))["status"] == "en_attente"
    ok(api.delete(f"{URL}/{big['id']}"))
