# Client credit: request, acceptance, limit, instalments, payments, order and carrier amounts, reminders, files
import io
import zipfile
from datetime import date, timedelta

import pytest

try:
    from backend import credits, first_delivery, notify, server
    from backend.tests.mongo_api import ADMIN, BOSS, CLIENT, CLIENT2, PREP, api, ok  # noqa: F401
except ModuleNotFoundError:
    import credits
    import first_delivery
    import notify
    import server
    from mongo_api import ADMIN, BOSS, CLIENT, CLIENT2, PREP, api, ok  # noqa: F401

URL = "/api/admin/credits"
SETTINGS = {"open_areas": ["Kelibia"], "default_limit": None, "auto_reminders": True, "remind_before": 3, "remind_every": 7}


def d(n=0):
    return (date.fromisoformat(server.today_tn()) + timedelta(days=n)).isoformat()


def rows(*pairs):
    return [{"due": d(n), "amount": a} for n, a in pairs]


def new(api, order=None, **customer):
    """A request on a 108 DT order (100 + delivery)."""
    order = order or api.order((api.product()["id"], 1), **customer)
    return ok(api.post(URL, json={"order_id": order["id"]}), 201)


def do(api, c, action, code=200, **body):
    return ok(api.post(f"{URL}/{c['id']}/{action}", json={"rev": c["rev"], **body}), code)


def accept(api, c, code=200, **body):
    return do(api, c, "accept", code, **{"amount": 108, "mode": "libre", **body})


def pay(api, c, amount, code=201, **body):
    return do(api, c, "payments", code, **{"amount": amount, "date": d(), "method": "especes", **body})


def allow(api, who, phone, **kw):
    """Puts an account on the list of the clients who may ask."""
    async def account():
        await server.db.users.update_one({"user_id": who["user_id"]}, {"$set": {**who, "name": "Hela", "env": "preview"}}, upsert=True)
    api.run(account)
    return ok(api.as_(ADMIN).post(f"{URL}/clients", json={"name": "Hela", "phone": phone, "user_id": who["user_id"], "allowed": True, **kw}), 201)


def order_of(api, c):
    return ok(api.get(f"{URL}/{c['id']}"))["order"]


def backdate(api, c, *pairs):
    """Instalments cannot be created in the past: time goes by."""
    api.set("credits", {"id": c["id"]}, {"installments": rows(*pairs)})
    return ok(api.get(f"{URL}/{c['id']}"))


def test_credit_from_an_order_with_instalments(api):
    c = new(api)
    assert (c["status"], c["number"], c["client"]["name"], c["client"]["user_id"], c["order"]["cash_due"]) == ("demande", "CR-00001", "Hela", None, 108)
    assert ok(api.post(URL, json={"order_id": c["order_id"]}), 409) and ok(api.post(URL, json={"order_id": "x"}), 404)
    plan = {"mode": "echeancier", "amount": 90}
    accept(api, c, 400, **plan, installments=rows((30, 50), (60, 30)))  # 80, not 90
    accept(api, c, 400, **plan, installments=rows((-1, 50), (60, 40)))
    accept(api, c, 400, **plan, installments=rows((30, 50), (30, 40)))
    accept(api, c, 400, **plan, installments=[])
    accept(api, c, 400, amount=108.001)
    c = accept(api, c, **plan, installments=rows((60, 40), (30, 50)))
    assert (c["status"], c["amount"], c["balance"], c["order"]["cash_due"]) == ("active", 90, 90, 18)
    assert [r["amount"] for r in c["rows"]] == [50, 40] and c["next_due"] == {"due": d(30), "amount": 50}
    old = c
    c = pay(api, c, 60)
    assert [(r["paid"], r["rest"], r["status"]) for r in c["rows"]] == [(50, 0, "payee"), (10, 30, "partielle")]
    pay(api, old, 60, 409)  # a double click carries the same rev
    pay(api, c, 30.001, 400)
    pay(api, c, 5, 400, date=d(1))
    c = pay(api, c, 30, method="cheque", reference="123")
    assert (c["status"], c["balance"], c["paid"]) == ("soldee", 0, 90)
    pay(api, c, 1, 409)
    c = do(api, c, f"payments/{c['payments'][1]['id']}/cancel", reason="Chèque impayé")
    assert (c["status"], c["balance"], c["paid"], len(c["payments"])) == ("active", 30, 60, 2) and c["payments"][1]["cancelled"]["by"] == ADMIN["email"]
    assert [h["action"] for h in c["history"]] == ["demande", "acceptation", "paiement", "paiement", "solde", "paiement_annule"]
    assert "credit.payment" in [a["action"] for a in ok(api.as_({**ADMIN, "role": "superadmin"}).get("/api/admin/audit"))["items"]]


def test_new_dates_waiver_and_payment_cancelled_after_new_dates(api):
    c = accept(api, new(api), mode="echeancier", installments=rows((10, 54), (40, 54)))
    c = pay(api, c, 40)
    do(api, c, "plan", 400, mode="echeancier", installments=rows((20, 108)))  # only the 68 left are planned
    c = do(api, c, "plan", mode="echeancier", installments=rows((20, 30), (50, 38)))
    assert [r["rest"] for r in c["rows"]] == [30, 38] and c["history"][-1]["before"]["installments"][0]["amount"] == 54
    c = do(api, c, "waive", amount=40, reason="Article retourné")
    assert (c["balance"], c["waived"], [r["amount"] for r in c["rows"]]) == (28, 40, [28])
    do(api, c, "waive", 400, amount=29, reason="Trop")
    c = do(api, c, f"payments/{c['payments'][0]['id']}/cancel", reason="Erreur")
    assert c["balance"] == 68 and [(r["due"], r["rest"]) for r in c["rows"]] == [(d(), 40), (d(20), 28)]
    c = do(api, c, "waive", amount=68, reason="Geste")
    assert c["status"] == "soldee" and c["rows"] == []


def test_limit_blocked_client_and_same_phone(api):
    ok(api.put(f"{URL}/settings", json={**SETTINGS, "default_limit": 150}))
    a = accept(api, new(api))
    b = new(api)
    assert b["client_id"] == a["client_id"] and b["client"]["available"] == 42
    accept(api, b, 409)
    assert order_of(api, b).get("credit") is None
    b = accept(api, b, override=True)
    assert b["history"][-1]["over_limit"] is True
    f = ok(api.get(f"{URL}/clients"))[0]
    assert (f["balance"], f["effective_limit"], f["credits"]) == (216, 150, 2)
    body = {"name": "Hela T", "phone": "22 333 444", "limit": 0, "blocked": True}
    ok(api.put(f"{URL}/clients/{f['id']}", json=body))
    assert ok(api.get(f"{URL}/{a['id']}"))["client_name"] == "Hela T"
    o = api.order((api.product()["id"], 1))
    assert api.post(URL, json={"order_id": o["id"]}).status_code == 403
    assert api.delete(f"{URL}/clients/{f['id']}").status_code == 409
    twin = ok(api.post(f"{URL}/clients", json={"name": "Hela bis", "phone": "+216 22333444"}), 201)
    assert ok(api.get(f"{URL}/clients/{twin['id']}"))["same_phone"] == [{"id": f["id"], "name": "Hela T", "balance": 216}]
    assert ok(api.delete(f"{URL}/clients/{twin['id']}"))["ok"]


def test_order_and_credit_stay_consistent(api):
    p = api.product(stock=10)
    c = accept(api, new(api, api.order((p["id"], 1))))
    o = order_of(api, c)
    c = pay(api, c, 10)
    assert "déjà payé" in api.status(o, "annulee", 409)["detail"]
    do(api, c, "cancel", 409, reason="Erreur")
    c = do(api, c, f"payments/{c['payments'][0]['id']}/cancel", reason="Remboursé")
    assert api.status(o, "annulee").get("credit") is None
    c = ok(api.get(f"{URL}/{c['id']}"))
    assert (c["status"], c["balance"]) == ("annulee", 0)
    api.status(o, "en_attente")
    again = new(api, o)  # the order may have another one
    assert again["number"] == "CR-00002"
    again = accept(api, again)
    again = do(api, again, "cancel", reason="Erreur")
    assert again["status"] == "annulee" and "credit" not in order_of(api, again)
    refused = new(api, o)
    do(api, refused, "refuse", 422, reason="")
    refused = do(api, refused, "refuse", reason="Dossier incomplet")
    assert refused["status"] == "refusee" and refused["refusal"] == "Dossier incomplet"
    accept(api, refused, 409)


def test_cash_to_collect_leaves_the_credit_out(api):
    p = api.product(stock=10)
    full, part = api.order((p["id"], 1)), api.order((p["id"], 1))
    accept(api, new(api, full))
    c = accept(api, new(api, part), amount=100)
    for o in (full, part):
        api.status(o, "livree")
    hand = lambda: {x["order_id"]: x["amount"] for x in ok(api.get("/api/admin/finance/settlements"))["by_hand"]}  # noqa: E731
    assert hand() == {part["id"]: 8}
    o = order_of(api, c)
    place = {"locality_id": 1, "governorate_name": "Tunis", "locality_name": "Tunis"}
    assert first_delivery.build_payload({**o, "items": part["items"]}, place)["Produit"]["prix"] == 8
    api.parcel(part, 2, payload=None)  # linked by hand: no amount was sent from the site
    assert [x["amount"] for x in ok(api.get("/api/admin/finance/settlements"))["parcels"]] == [8]
    # A parcel already travelling with its full amount to collect
    o = api.order((p["id"], 1))
    s = api.parcel(o, 1)
    late = new(api, o)
    assert s["barcode"] in accept(api, late, 409)["detail"] and "credit" not in order_of(api, late)
    api.set("shipments", {"id": s["id"]}, {"state_code": 5})
    accept(api, late)
    # Cash already received
    o = api.order((p["id"], 1))
    api.status(o, "livree")
    ok(api.post(f"/api/admin/finance/orders/{o['id']}/collected", json={"collected": True}))
    assert api.post(URL, json={"order_id": o["id"]}).status_code == 409
    assert o["number"] not in [x["number"] for x in ok(api.get(f"{URL}/orders"))]


def test_client_requests_and_only_sees_their_own(api):
    p = api.product(stock=10)
    body = {"items": [{"product_id": p["id"], "qty": 1}], "customer": {"full_name": "Hela", "phone": "22333444", "city": "Tunis", "address": "5 rue X"}}
    ghost = new(api)  # a file without account, same phone
    ok(api.put(f"{URL}/clients/{ghost['client_id']}", json={"name": "Hela", "phone": "22333444", "note": "secret"}))
    o = ok(api.as_(CLIENT).post("/api/orders", json=body))
    ask = f"/api/orders/{o['id']}/credit"
    assert api.post(ask, json={}).status_code == 403  # not on the list
    allow(api, CLIENT, "22333444")
    assert api.as_(CLIENT2).post(ask, json={}).status_code == 404
    mine = ok(api.as_(CLIENT).post(ask, json={"message": "En 2 fois"}), 201)
    assert mine["status"] == "demande" and api.post(ask, json={}).status_code == 409
    full = ok(api.as_(ADMIN).get(f"{URL}/{mine['id']}"))
    assert full["client_id"] != ghost["client_id"] and full["client"]["same_phone"][0]["id"] == ghost["client_id"]
    c = accept(api, full, note="note interne", amount=58)
    pay(api, c, 8, note="note interne")
    api.as_(CLIENT)
    seen = ok(api.get("/api/credits/me"))
    assert seen["open"] and [(x["balance"], x["payments"][0]["amount"]) for x in seen["items"]] == [(50, 8)]
    assert not [w for w in ("interne", "admin@", "history", "note") if w in str(seen)]
    n = next(x for x in ok(api.get("/api/v1/notifications"))["items"] if x["type"] == "credit")
    assert n["title"].startswith("Paiement reçu") and n["link"] == "/compte?tab=credits"
    api.set("orders", {"id": o["id"]}, {"status": "en_attente"})
    assert api.put(f"/api/orders/{o['id']}", json=body).status_code == 409 and api.post(f"/api/orders/{o['id']}/cancel").status_code == 409
    assert ok(api.as_(CLIENT2).get("/api/credits/me"))["items"] == []
    assert api.post(f"/api/credits/{mine['id']}/withdraw").status_code == 404
    # A request follows its order, or is taken back
    api.as_(CLIENT)
    o2 = ok(api.post("/api/orders", json=body))
    r = ok(api.post(f"/api/orders/{o2['id']}/credit", json={}), 201)
    assert ok(api.post(f"/api/credits/{r['id']}/withdraw"))["status"] == "annulee"
    r = ok(api.post(f"/api/orders/{o2['id']}/credit", json={}), 201)
    ok(api.post(f"/api/orders/{o2['id']}/cancel"))
    assert next(x for x in ok(api.get("/api/credits/me"))["items"] if x["id"] == r["id"])["status"] == "annulee"


def test_the_shop_joins_an_account_to_a_file_made_without_one(api):
    c = new(api)
    o = api.order((api.product()["id"], 1))
    api.set("orders", {"id": o["id"]}, {"user_id": "u1"})

    async def account():
        await server.db.users.insert_one({"user_id": "u1", "email": "c@x.tn", "name": "Hela", "role": "member", "env": "preview"})
    api.run(account)
    assert ok(api.get(f"{URL}/accounts", params={"q": "c@x"}))[0]["user_id"] == "u1"
    linked = new(api, o)
    assert linked["client_id"] == c["client_id"] and linked["client"]["user_id"] == "u1"
    assert ok(api.get(f"{URL}/accounts", params={"q": "c@x"})) == []
    twin = {"name": "Autre", "phone": "55666777"}
    assert api.post(f"{URL}/clients", json={**twin, "user_id": "u1"}).status_code == 409
    assert api.post(f"{URL}/clients", json={**twin, "user_id": "nope"}).status_code == 400


def test_late_figures_reminders_and_message(api, monkeypatch):
    calls = []

    async def record(fn, *args):
        calls.append((fn.__name__, args))
        return []
    c = accept(api, new(api), mode="echeancier", installments=rows((10, 54), (40, 54)))
    soon = accept(api, new(api, phone="55666777"), due_date=d(2))
    calm = accept(api, new(api, phone="99888777"))
    monkeypatch.setattr(server, "run_notifications", record)
    c = backdate(api, c, (-40, 54), (2, 54))
    assert (c["late_amount"], c["late_days"], c["next_due"]["amount"]) == (54, 40, 54)
    s = ok(api.get(URL))
    assert (s["counts"]["retard"], s["stats"]["late"], s["stats"]["ages"]["31-60"], s["stats"]["balance"]) == (1, 54, 54, 324)
    assert s["stats"]["soon"] == 162 and [x["number"] for x in ok(api.get(URL, params={"status": "retard"}))["items"]] == [c["number"]]
    assert [x["number"] for x in ok(api.get(URL, params={"q": "55 666 777"}))["items"]] == [soon["number"]]
    assert ok(api.get(f"{URL}/todo")) == {"todo": 1}
    assert api.run(server.send_credit_reminders) == {"due": 2, "sent": 2}
    assert [n for n, _ in calls] == ["notify_credit", "notify_credit", "notify_credits_due"]
    assert {a[1]["template"] for n, a in calls if n == "notify_credit"} == {"wmarket_credit_retard", "wmarket_credit_rappel"}
    assert api.run(server.send_credit_reminders) == {"due": 0, "sent": 0}  # once
    assert do(api, c, "message", kind="rappel")["messages"][-1]["kind"] == "retard"
    do(api, calm, "message", 409, kind="rappel")
    do(api, calm, "message", 400, kind="libre", text=" ")
    assert do(api, calm, "message", kind="libre", text="Passe à la boutique")["messages"][-1]["text"] == "Passe à la boutique"
    ok(api.put(f"{URL}/settings", json={**SETTINGS, "auto_reminders": False}))
    api.set("credits", {"id": soon["id"]}, {"due_date": d(-1)})
    assert api.run(server.send_credit_reminders) == {"due": 1, "sent": 0}  # the shop still knows


REAL_SEND = server.run_notifications  # the api fixture replaces it: nothing leaves during the tests


def test_one_message_for_all_the_credits_of_a_client(api, monkeypatch):
    mails, templates, texts = [], [], []
    a = accept(api, new(api), mode="echeancier", installments=rows((10, 54), (40, 54)))
    b = accept(api, new(api))
    backdate(api, a, (-5, 54), (2, 54))
    u = f"{URL}/clients/{a['client_id']}"
    assert b["client_id"] == a["client_id"]
    monkeypatch.setattr(server, "run_notifications", REAL_SEND)
    monkeypatch.setattr(notify, "email_enabled", lambda: True)
    monkeypatch.setattr(notify, "send_email", lambda to, *x: mails.append((to, x)) or {"channel": "email", "to": to, "ok": True})
    monkeypatch.setattr(server.whatsapp, "enabled", lambda: True)
    monkeypatch.setattr(server.whatsapp, "send_template", lambda to, name, params: templates.append((name, params)) or {"channel": "whatsapp", "to": to, "ok": True, "message_id": "m1"})
    monkeypatch.setattr(server.whatsapp, "send_text", lambda contact, text: texts.append(text) or ("m2", ""))
    ok(api.put(u, json={"name": "Hela", "phone": "22333444", "email": "hela@x.tn"}))
    f = ok(api.get(u))
    assert "216 DT (2 crédits)" in f["summary"] and "54 DT en retard" in f["summary"] and a["number"] in f["summary"] and b["number"] in f["summary"]
    assert f["reach"]["problems"]["email"] == f["reach"]["problems"]["whatsapp"] == "" and not f["reach"]["chat"]

    def send(code=200, **body):
        return ok(api.post(f"{u}/message", json=body), code)
    # Every channel: the template, because the client has not written lately
    f = send(kind="bilan", channels=["email", "whatsapp"])
    last = f["messages"][-1]
    assert (last["kind"], [(s["channel"], s["ok"]) for s in last["sent"]]) == ("bilan", [("email", True), ("whatsapp", True)])
    assert mails[0][0] == "hela@x.tn" and templates[0][0] == "wmarket_credit_bilan" and templates[0][1][1:3] == ["2 crédits", "216 DT"]
    assert len(templates[0][1]) == len(server.whatsapp.TEMPLATES["wmarket_credit_bilan"]["sample"])
    # One channel only
    send(kind="bilan", channels=["email"])
    assert (len(mails), len(templates)) == (2, 1)
    # Nothing leaves when one of the channels cannot be used
    send(409, kind="libre", text="Passe nous voir", channels=["email", "whatsapp"])
    send(409, kind="bilan", channels=["email", "site"])
    send(400, kind="libre", text=" ", channels=["email"])
    send(422, kind="bilan", channels=[])
    assert (len(mails), len(templates), len(texts)) == (2, 1, 0)

    async def wrote():
        await server.db.wa_contacts.update_one({"phone": "21622333444"}, {"$set": {"last_inbound_at": server.now_iso()}})
    api.run(wrote)
    assert send(kind="libre", text="Passe nous voir", channels=["whatsapp"])["messages"][-1]["sent"][0]["ok"] and "Passe nous voir" in texts[0]
    # With an account: also on the site
    api.set("credit_clients", {"id": a["client_id"]}, {"user_id": CLIENT["user_id"]})
    assert send(kind="bilan", channels=["site"])["messages"][-1]["site"]

    async def bell():
        return await server.db.notifications.find_one({"user_id": CLIENT["user_id"], "order_id": f"credit-client:{a['client_id']}"})
    assert "216 DT" in api.run(bell)["message"]
    assert "messages" not in ok(api.get(f"{URL}/clients"))[0]
    # Refused WhatsApp on the latest order; owes nothing
    api.set("orders", {"id": b["order_id"]}, {"whatsapp_consent": {"accepted": False}, "created_at": "2999-01-01"})
    send(409, kind="bilan", channels=["whatsapp"])
    for c in (a, b):
        api.set("credits", {"id": c["id"]}, {"status": "soldee", "balance": 0})
    assert ok(api.get(u))["summary"] is None
    send(409, kind="bilan", channels=["email"])
    assert api.as_(PREP).post(f"{u}/message", json={"kind": "bilan", "channels": ["email"]}).status_code == 403


def test_files_and_pdfs(api):
    c = accept(api, new(api, full_name="هالة الطرابلسي"), mode="echeancier", installments=rows((10, 54), (40, 54)))
    c = pay(api, c, 20, reference="=1+1")
    u, pdf = f"{URL}/{c['id']}", b"%PDF-1.4 test"
    for path in (f"{u}/pdf", f"{u}/payments/{c['payments'][0]['id']}/receipt", f"{URL}/clients/{c['client_id']}/statement"):
        r = api.get(path)
        assert r.status_code == 200 and r.content.startswith(b"%PDF-") and "no-store" in r.headers["cache-control"], path
    r = api.get(f"{URL}/export")
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        assert "<t>=1+1</t>" in z.read("xl/sharedStrings.xml").decode()
    a = ok(api.post(f"{u}/files", files={"file": ("facture.pdf", pdf, "application/pdf")}, data={"kind": "facture"}))["documents"][0]
    assert (a["kind"], a["name"]) == ("facture", "facture.pdf") and api.get(f"{u}/files/{a['id']}").content == pdf
    assert api.post(f"{u}/files", files={"file": ("x.html", b"<html>", "text/html")}).status_code == 400
    assert api.as_(PREP).get(f"{u}/files/{a['id']}").status_code == 403 and api.get(URL).status_code == 403
    assert ok(api.as_(ADMIN).delete(f"{u}/files/{a['id']}"))["documents"] == []


@pytest.mark.parametrize("kind", list(credits.MESSAGES))
def test_every_message_matches_its_template(kind):
    c = {"number": "CR-1", "order_number": "WM-1", "client_name": "Hela", "amount": 1200.5, "waived": 0, "paid": 0, "balance": 1200.5, "status": "active", "mode": "libre",
         "installments": [], "plan_base": 0, "due_date": "2026-01-31", "payments": [], "refusal": "non"}
    m = credits.message(kind, credits.view(c, "2026-02-05" if kind == "retard" else "2026-01-05"), payment={"amount": 3})
    t = notify.whatsapp.TEMPLATES[m["template"]]
    assert len(m["params"]) == len(t["sample"]) and "{" not in m["title"] + m["text"]
    if kind in ("rappel", "retard"):
        assert "1 200.5 DT" in m["text"] and "31/01/2026" in m["text"]


def test_order_messages_ask_for_what_is_paid_at_the_door():
    o = {**notify.sample_order(), "credit": {"id": "c", "number": "CR-00001", "amount": 100}}
    page = notify._wrap("T", "", o)
    assert "CR-00001" in page and "27 DT" in page.split("payer à la livraison")[1]


def test_only_the_clients_on_the_list_can_ask_at_checkout(api):
    p = api.product(stock=10)
    body = {"items": [{"product_id": p["id"], "qty": 1}], "customer": {"full_name": "Hela", "phone": "22333444", "city": "Tunis", "address": "5 rue X"}}
    asking = {**body, "credit_request": " En 3 fois "}
    # Not on the list: refused before the order is placed; an ordinary order still goes through
    assert api.as_(CLIENT).post("/api/orders", json=asking).status_code == 403
    assert ok(api.get("/api/orders/me")) == [] and ok(api.get("/api/credits/me"))["open"] is False
    assert "credit_request" not in ok(api.post("/api/orders", json=body))
    f = allow(api, CLIENT, "22333444")
    url = f"{URL}/clients/{f['id']}"
    assert [c["id"] for c in ok(api.get(f"{URL}/clients", params={"allowed": True}))] == [f["id"]]
    assert ok(api.as_(CLIENT).get("/api/credits/me"))["open"] and not ok(api.as_(CLIENT2).get("/api/credits/me"))["open"]
    assert api.post("/api/orders", json=asking).status_code == 403  # someone else
    o = ok(api.as_(CLIENT).post("/api/orders", json=asking))
    c = ok(api.get("/api/credits/me"))["items"][0]
    assert (c["number"], c["order_id"], c["status"]) == (o["credit_request"], o["id"], "demande")
    assert ok(api.get("/api/orders/me"))[0]["total"] == o["total"] and "credit" not in ok(api.get("/api/orders/me"))[0]  # still paid at delivery
    api.as_(ADMIN)
    full = ok(api.get(f"{URL}/{c['id']}"))
    assert full["client_id"] == f["id"] and full["message"] == "En 3 fois"
    assert accept(api, full, amount=o["total"])["order"]["cash_due"] == 0
    # Off the list: no new request, the credit under way stays
    ok(api.put(f"{url}/allowed", json={"allowed": False}))
    seen = ok(api.as_(CLIENT).get("/api/credits/me"))
    assert seen["open"] is False and seen["items"][0]["status"] == "active"
    assert api.post("/api/orders", json=asking).status_code == 403
    # A blocked client or a file without account cannot be on it
    api.as_(ADMIN)
    base = {"name": "Hela", "phone": "22333444", "user_id": CLIENT["user_id"]}
    assert ok(api.put(url, json={**base, "blocked": True, "allowed": True}))["allowed"] is False
    assert api.put(f"{url}/allowed", json={"allowed": True}).status_code == 409
    alone = ok(api.post(f"{URL}/clients", json={"name": "Sami", "phone": "55666777", "allowed": True}), 201)
    assert alone["allowed"] is False and api.put(f"{URL}/clients/{alone['id']}/allowed", json={"allowed": True}).status_code == 400
    assert ok(api.get(f"{URL}/clients", params={"allowed": True})) == []


def test_clients_delivered_in_kelibia_can_ask_by_default(api):
    p = api.product(stock=20)

    def buy(code=200, **where):
        return ok(api.post("/api/orders", json={"items": [{"product_id": p["id"], "qty": 1}], "credit_request": "", "customer": {
            "full_name": "Hela", "phone": "22333444", "city": "Nabeul", "address": "5 rue X", **where}}), code)
    api.as_(CLIENT)
    assert {k: ok(api.get("/api/credits/me"))[k] for k in ("open", "areas")} == {"open": False, "areas": ["Kelibia"]}
    assert buy(delegation="Kélibia")["credit_request"] and buy(locality="KELIBIA-Est")["credit_request"]
    buy(403), buy(403, delegation="Hammamet", address="Route de Kélibia"), buy(403, delegation="Kelibiana")
    # The shop changes the towns, or blocks one client
    ok(api.as_(ADMIN).put(f"{URL}/settings", json={**SETTINGS, "open_areas": ["Menzel Temime"]}))
    api.as_(CLIENT)
    buy(403, delegation="Kelibia"), buy(delegation="Menzel  temime")
    api.as_(ADMIN)
    f = next(c for c in ok(api.get(f"{URL}/clients")) if c["user_id"] == CLIENT["user_id"])
    allow(api, CLIENT2, "55666777")  # their account exists too
    api.set("credit_clients", {"id": f["id"]}, {"blocked": True})
    api.as_(CLIENT)
    buy(403, delegation="Menzel Temime")
    assert ok(api.get("/api/credits/me"))["areas"] == []
    assert api.as_(ADMIN).put(f"{URL}/settings", json={**SETTINGS, "open_areas": [""]}).status_code == 422


def test_order_made_from_a_preorder_can_be_sold_on_credit(api):
    p = api.product(stock=0)
    pre = ok(api.as_(CLIENT).post("/api/preorders", json={"product_id": p["id"], "option": "M", "customer": {"full_name": "Hela", "phone": "22333444", "city": "Tunis"}}), 201)
    api.set("products", {"id": p["id"]}, {"stock": 3})
    o = ok(api.as_(ADMIN).post("/api/admin/orders", json={"items": [{"product_id": p["id"], "qty": 1}], "preorder_id": pre["id"], "notify": False,
                                                          "customer": {"full_name": "Hela", "phone": "22333444", "city": "Tunis", "address": "5 rue X"}}), 201)
    c = accept(api, new(api, o), amount=o["total"])
    assert c["client"]["user_id"] == CLIENT["user_id"] and c["order"]["cash_due"] == 0
    assert [x["number"] for x in ok(api.as_(CLIENT).get("/api/credits/me"))["items"]] == [c["number"]]
    # Both features tell the client in the same bell, and each has its own counter for the shop
    assert [n["type"] for n in ok(api.get("/api/v1/notifications"))["items"]] == ["credit"]
    api.as_(ADMIN)
    assert ok(api.get("/api/admin/credits/todo"))["todo"] == ok(api.get("/api/admin/preorders/todo"))["todo"] == 0


def test_payment_in_several_times(api):
    p = api.product(stock=20)
    body = {"items": [{"product_id": p["id"], "qty": 1}], "customer": {"full_name": "Hela", "phone": "22333444", "city": "Tunis", "address": "5 rue X"}}
    allow(api, CLIENT, "22333444")
    ok(api.put(f"{URL}/settings", json={**SETTINGS, "split_counts": [2, 3], "split_min": 105}))
    api.as_(CLIENT)
    offer = ok(api.get("/api/credits/me"))
    assert (offer["splits"], offer["split_min"]) == ([2, 3], 105)
    o = ok(api.post("/api/orders", json=body))
    ask = f"/api/orders/{o['id']}/credit"
    assert api.post(ask, json={"split": 4}).status_code == 400 and api.post(ask, json={"split": 5}).status_code == 422
    mine = ok(api.post(ask, json={"split": 3}), 201)
    assert (mine["status"], mine["split"], mine["rows"]) == ("demande", 3, [])
    assert "credit" not in ok(api.get("/api/orders/me"))[0]  # nothing is granted yet
    api.as_(ADMIN)
    listed = next(x for x in ok(api.get("/api/admin/orders")) if x["id"] == o["id"])
    assert listed["credit_request"] == {"id": mine["id"], "number": mine["number"], "split": 3}
    c = ok(api.get(f"{URL}/{mine['id']}"))
    refused = do(api, c, "refuse", reason="Trop tôt")
    assert refused["status"] == "refusee" and not refused["rows"] and refused["messages"][-1]["site"]
    api.as_(CLIENT)
    assert "credit" not in ok(api.get("/api/orders/me"))[0]
    again = ok(api.post(ask, json={"split": 2}), 201)
    full = accept(api, ok(api.as_(ADMIN).get(f"{URL}/{again['id']}")), mode="echeancier", installments=rows((30, 54), (60, 54)))
    assert [r["amount"] for r in full["rows"]] == [54, 54] and full["messages"][-1]["kind"] == "acceptation"
    # Below the minimum, refused before the order is placed
    ok(api.put(f"{URL}/settings", json={**SETTINGS, "split_min": 500}))
    api.as_(CLIENT)
    count = len(ok(api.get("/api/orders/me")))
    assert api.post("/api/orders", json={**body, "credit_request": "", "credit_split": 2}).status_code == 400
    assert len(ok(api.get("/api/orders/me"))) == count
    assert ok(api.post("/api/orders", json={**body, "credit_request": ""}))["credit_request"]


def count(api, collection, flt):
    async def n():
        return await server.db[collection].count_documents(flt)
    return api.run(n)


def erase(api, o):
    return ok(api.as_(BOSS).request("DELETE", f"/api/admin/orders/{o['id']}", json={"reason": "essai"}))


def test_deleting_an_order_erases_its_credits_even_paid(api):
    p = api.product(stock=10)
    o, other = api.order((p["id"], 1)), api.order((p["id"], 1))
    do(api, new(api, o), "refuse", reason="Incomplet")
    c = pay(api, accept(api, new(api, o)), 10)
    kept = accept(api, new(api, other))
    ok(api.post(f"{URL}/{c['id']}/files", files={"file": ("a.pdf", b"%PDF-1.4 x", "application/pdf")}, data={"kind": "facture"}))

    async def news():
        for x in (c, kept):
            await server.db.notifications.insert_one({"id": x["id"], "user_id": "u1", "type": "credit", "order_id": f"credit:{x['id']}"})
    api.run(news)
    assert count(api, "credit_files.files", {}) == 1
    seen = ok(api.as_(BOSS).get(f"/api/admin/orders/{o['id']}/delete-preview"))
    assert sorted((x["status"], x["paid"]) for x in seen["credits"]) == [("active", 10), ("refusee", 0)]
    assert erase(api, o)["deleted"]["credits"] == 2
    assert [x["id"] for x in ok(api.as_(ADMIN).get(URL))["items"]] == [kept["id"]]
    assert count(api, "credits", {}) == 1 and count(api, "notifications", {}) == 1
    assert count(api, "credit_files.files", {}) == 0 and count(api, "credit_files.chunks", {}) == 0


def test_deleting_a_credit_keeps_its_order(api):
    o = api.order((api.product()["id"], 1))
    c = pay(api, accept(api, new(api, o)), 10)
    body = {"rev": c["rev"], "reason": "Erreur"}

    def delete(code, **kw):
        return ok(api.request("DELETE", f"{URL}/{c['id']}", json={**body, **kw}), code)
    delete(403)  # an admin cannot
    api.as_(BOSS)
    delete(422, reason="")
    delete(409, rev=c["rev"] - 1)  # changed in the meantime
    sent = api.parcel(o, 1, payload={"Produit": {"prix": 0}})
    assert "transporteur" in delete(409)["detail"]  # it would be delivered without asking for the money
    api.set("shipments", {"id": sent["id"]}, {"status": "cancelled"})
    assert delete(200)["number"] == c["number"]
    delete(404)
    assert count(api, "credits", {}) == 0 and count(api, "orders", {"id": o["id"], "credit": {"$exists": False}}) == 1
    assert count(api, "admin_audit", {"action": "credit.delete", "details.paid": 10}) == 1
    assert new(api, o)["status"] == "demande"  # the order may have another one


def test_deleting_a_credit_whose_order_is_gone(api):
    o = api.order((api.product()["id"], 1))
    c = accept(api, new(api, o))

    async def lose():
        await server.db.orders.delete_one({"id": o["id"]})
    api.run(lose)
    ok(api.as_(BOSS).request("DELETE", f"{URL}/{c['id']}", json={"rev": c["rev"], "reason": "reste"}))
    assert count(api, "credits", {}) == 0


def test_everything_left_paid_at_once(api):
    c = accept(api, new(api), mode="echeancier", installments=rows((10, 36), (40, 36), (70, 36)))
    c = pay(api, c, 20)
    c = pay(api, c, c["balance"], method="carte")
    assert (c["status"], c["paid"], c["balance"]) == ("soldee", 108, 0) and {r["status"] for r in c["rows"]} == {"payee"}


def test_credit_without_order_for_an_article_not_on_the_site(api):
    f = ok(api.post(f"{URL}/clients", json={"name": "Hela", "phone": "22333444", "limit": 300}), 201)

    def direct(code=201, **body):
        return ok(api.post(f"{URL}/direct", json={"client_id": f["id"], "article": " Montre  noire ", "amount": 250, "mode": "libre", **body}), code)
    c = direct(advance=50, method="carte", mode="echeancier", installments=rows((30, 100), (60, 100)))
    assert (c["status"], c["article"], c["order"], c["amount"], c["paid"], c["balance"]) == ("active", "Montre noire", None, 250, 50, 200)
    assert [(r["rest"], r["status"]) for r in c["rows"]] == [(100, "a_venir")] * 2 and [h["action"] for h in c["history"]] == ["acceptation", "paiement"]
    assert c["payments"][0]["method"] == "carte" and "« Montre noire »" in c["messages"][0]["text"] and "reste à payer : 200 DT" in c["messages"][0]["text"]
    assert ok(api.get("/api/admin/orders")) == [] and [x["id"] for x in ok(api.get(URL, params={"q": "montre"}))["items"]] == [c["id"]]
    assert api.get(f"{URL}/{c['id']}/pdf").content[:4] == b"%PDF"
    assert "Plafond" in direct(409, amount=100.001)["detail"]
    second = direct(amount=101, override=True, notify=False)  # two credits without order live side by side
    assert second["balance"] == 101 and second["messages"] == []
    direct(400, advance=250)
    direct(400, mode="echeancier", advance=50, installments=rows((30, 250)))  # the plan covers what is left only
    direct(400, article="   ")
    direct(404, client_id="x")
    c = pay(api, c, 200)
    assert c["status"] == "soldee"
    c = do(api, c, f"payments/{c['payments'][0]['id']}/cancel", reason="Avance rendue")  # the advance is due again today
    assert c["balance"] == 50 and sum(r["rest"] for r in c["rows"]) == 50
    assert do(api, second, "cancel", reason="Erreur")["status"] == "annulee"
    ok(api.put(f"{URL}/clients/{f['id']}", json={"name": "Hela", "phone": "22333444", "blocked": True}))
    direct(403, amount=1)
    api.as_(PREP)
    direct(403)


def test_credit_without_order_attached_to_an_order(api):
    def direct(f, **body):
        return ok(api.post(f"{URL}/direct", json={"client_id": f["id"], "article": "Montre", "amount": 100, "mode": "libre", "notify": False, **body}), 201)

    def attach(c, o, code=200, **body):
        return do(api, c, "order", code, order_id=o["id"], **body)

    def found(o, **params):
        return [(x["number"], x["same_client"]) for x in ok(api.get(f"{URL}/attachable", params={"order_id": o["id"], **params}))]
    hela = ok(api.post(f"{URL}/clients", json={"name": "Hela", "phone": "+216 22 333 444"}), 201)
    sami = ok(api.post(f"{URL}/clients", json={"name": "Sami", "phone": "55666777"}), 201)
    c, other = direct(hela, advance=40, mode="echeancier", installments=rows((30, 60))), direct(sami)
    p = api.product(stock=50)["id"]
    o, second = api.order((p, 1)), api.order((p, 1), full_name="Nour", phone="99888777")  # 108 DT each
    # Each side offers what belongs to the same client, and everything else by searching
    assert found(o) == [(c["number"], True)] and found(second) == [] and found(o, q="sami") == [(other["number"], False)]
    listed = ok(api.get(f"{URL}/orders", params={"client_id": hela["id"]}))
    assert [(x["number"], x["same_client"]) for x in listed] == [(o["number"], True)]
    assert [x["same_client"] for x in ok(api.get(f"{URL}/orders", params={"client_id": hela["id"], "q": "nour"}))] == [False]

    assert "confirme" in attach(c, second, 409)["detail"] and ok(api.get(f"/api/admin/orders/{second['id']}")).get("credit") is None
    done = attach(c, o)
    assert (done["order_number"], done["order_total"], done["article"], done["order"]["cash_due"]) == (o["number"], 108, "Montre", 8)
    assert (done["status"], done["paid"], done["balance"], done["rows"][0]["due"]) == ("active", 40, 60, d(30))  # nothing else moves
    assert ok(api.get(f"/api/admin/orders/{o['id']}"))["credit"] == {"id": c["id"], "number": c["number"], "amount": 100}
    attach(c, o, 409)  # a double click
    attach(done, second, 409, other_client=True)  # one order per credit
    assert "déjà un crédit" in attach(other, o, 409, other_client=True)["detail"]  # one credit per order
    assert found(o) == [] and api.status(o, "annulee", 409)  # paid in part: refund first
    back = do(api, done, "order/detach")
    assert (back["order"], back["order_number"], back["order_total"], back["paid"], back["balance"]) == (None, "", 100, 40, 60)
    assert ok(api.get(f"/api/admin/orders/{o['id']}")).get("credit") is None
    do(api, back, "order/detach", 409)
    assert attach(back, second, other_client=True)["order_number"] == second["number"]
    assert [h["action"] for h in ok(api.get(f"{URL}/{c['id']}"))["history"]][-3:] == ["rattachement", "detachement", "rattachement"]

    # Refused: too small, cancelled, collected, a parcel that asks for the whole price, a request already made
    big = direct(sami, amount=108.001)
    assert "dépasse" in attach(big, o, 400, other_client=True)["detail"]
    cancelled = api.status(api.order((p, 1), full_name="Sami", phone="55666777"), "annulee")
    attach(other, cancelled, 409)
    paid = api.order((p, 1), full_name="Sami", phone="55666777")
    api.status(paid, "livree")
    ok(api.post(f"/api/admin/finance/orders/{paid['id']}/collected", json={"collected": True, "method": "especes"}))
    assert "encaissée" in attach(other, paid, 409)["detail"]
    shipped = api.order((p, 1), full_name="Sami", phone="55666777")
    api.parcel(shipped, 0)
    assert "transporteur" in attach(other, shipped, 409)["detail"] and ok(api.get(f"/api/admin/orders/{shipped['id']}")).get("credit") is None
    asked = new(api, full_name="Sami", phone="55666777")
    assert asked["number"] in attach(other, {"id": asked["order_id"]}, 409)["detail"]
    do(api, accept(api, asked), "order/detach", 409)  # born with its order
    attach(other, {"id": "x"}, 404)
    api.as_(PREP)
    assert api.get(f"{URL}/attachable", params={"order_id": o["id"]}).status_code == 403
    attach(other, o, 403)


def test_attached_credit_is_seen_by_the_account_of_the_order(api):
    f = ok(api.post(f"{URL}/clients", json={"name": "Hela", "phone": "22333444"}), 201)
    c = ok(api.post(f"{URL}/direct", json={"client_id": f["id"], "article": "Montre", "amount": 100, "mode": "libre", "notify": False}), 201)
    o = api.order((api.product()["id"], 1))
    api.set("orders", {"id": o["id"]}, {"user_id": CLIENT["user_id"]})
    done = do(api, c, "order", order_id=o["id"])
    assert done["client"]["user_id"] == done["user_id"] == CLIENT["user_id"]
    assert [x["number"] for x in ok(api.as_(CLIENT).get("/api/credits/me"))["items"]] == [c["number"]]


def three(api):
    """Late and due again soon (Hela), due today (Sami), no date (Nour), and a settled credit of Hela."""
    late = backdate(api, accept(api, new(api), mode="echeancier", installments=rows((10, 54), (40, 54))), (-40, 54), (5, 54))
    today = accept(api, new(api, full_name="Sami", phone="55666777"), due_date=d())
    free = accept(api, new(api, full_name="Nour", phone="99888777"))
    done = pay(api, accept(api, new(api)), 108)
    return late, today, free, done


def test_filters_of_the_two_lists(api):
    late, today, free, done = three(api)
    asked = new(api, full_name="Ali", phone="44555666")

    def numbers(**params):
        return [c["number"] for c in ok(api.get(URL, params=params))["items"]]
    r = ok(api.get(URL, params={"status": "ouvert", "sort": "due"}))
    assert [c["number"] for c in r["items"]] == [asked["number"], late["number"], today["number"], free["number"]]  # settled left out, urgent first
    assert (r["total"], r["hidden"], r["due_clients"], r["counts"]["ouvert"], r["counts"]["soldee"]) == (4, 1, 2, 4, 1)
    f = ok(api.get(URL, params={"status": "ouvert", "due": "aujourdhui"}))  # every figure follows the filters, but the badge of the tab
    assert (f["stats"]["balance"], f["stats"]["late"], f["stats"]["asked"], f["counts"]["ouvert"], f["shop"]["balance"], f["shop"]["asked"], f["todo"]) == (108, 0, 0, 1, 324, 1, 2)
    assert r["totals"] == {"amount": 324, "paid": 0, "balance": 324, "late_amount": 54}
    assert len(numbers()) == 5 and numbers(status="soldee") == [done["number"]]
    assert set(numbers(due="venue")) == {late["number"], today["number"]} and numbers(due="aujourdhui") == [today["number"]]
    assert set(numbers(due="7")) == {late["number"], today["number"]} and numbers(due="sans_date") == [free["number"]]
    assert numbers(age="31-60") == [late["number"]] and numbers(age="1-30") == []
    assert numbers(kind="article") == [] and len(numbers(kind="commande")) == 5 and numbers(start=d(1)) == [] and len(numbers(start=d(), end=d())) == 5
    assert len(numbers(least=108)) == 3 and numbers(sort="-client")[0] == today["number"]
    assert api.get(URL, params={"due": "x"}).status_code == 422

    def clients(**params):
        return ok(api.get(f"{URL}/clients/table", params=params))
    ok(api.post(f"{URL}/clients", json={"name": "Zero", "phone": "21000000", "limit": 0}), 201)
    t = clients()
    assert [x["name"] for x in t["items"]] == ["Hela", "Sami", "Nour"] and (t["hidden"], t["all"]) == (2, 5)  # nothing owed: left out
    hela = t["items"][0]
    assert (hela["active"], hela["granted"], hela["paid"], hela["balance"], hela["due_now"], hela["next_due"]) == (1, 216, 108, 108, 54, {"due": d(5), "amount": 54})
    assert t["totals"]["balance"] == 324 and t["counts"]["venue"] == 2 and t["counts"]["zero"] == 2
    assert [x["name"] for x in clients(situation="sans_date")["items"]] == ["Nour"] and {x["name"] for x in clients(situation="zero")["items"]} == {"Ali", "Zero"}
    assert clients(account="avec")["items"] == [] and [x["name"] for x in clients(sort="-name")["items"]] == ["Sami", "Nour", "Hela"]
    assert clients(q="zero")["hidden"] == 1


def test_statistics_of_a_period_and_every_export(api):
    late, *_ = three(api)
    do(api, late, "waive", amount=4, reason="Geste")
    s = ok(api.get(f"{URL}/stats", params={"start": d(), "end": d()}))
    p = s["period"]
    assert (p["granted"], p["count"], p["average"], p["paid"], p["payments"], p["waived"], p["closed"], p["days_to_pay"]) == (432, 4, 108, 108, 1, 4, 1, 0)
    assert p["methods"] == [{"method": "especes", "count": 1, "amount": 108}]
    assert {f["key"]: f["amount"] for f in s["forecast"]} == {"retard": 54, "7": 158, "30": 0, "60": 0, "90": 0, "plus": 0, "sans_date": 108}
    assert sum(f["amount"] for f in s["forecast"]) == s["balance"] == 320 and s["today"] == 108
    assert ok(api.get(f"{URL}/stats", params={"start": d(1)}))["period"]["count"] == 0
    assert len(s["by_month"]) == 1 and len(ok(api.get(f"{URL}/stats", params={"start": "2025-01-01", "end": "2025-06-30"}))["by_month"]) == 6
    assert len(ok(api.get(f"{URL}/stats"))["by_month"]) == 12
    for path, params in (("export", {"status": "ouvert", "sort": "due"}), ("export", {"client_id": late["client_id"]}), ("clients/export", {}), ("stats/export", {"start": d()}),
                         ("campaigns/export", {"target": "venue"}), ("export", {"format": "pdf"}), ("clients/export", {"format": "pdf", "situation": ""})):
        r = api.get(f"{URL}/{path}", params=params)
        assert r.status_code == 200, r.text
        if params.get("format") == "pdf":
            assert r.content.startswith(b"%PDF-")
            continue
        with zipfile.ZipFile(io.BytesIO(r.content)) as z:
            strings = z.read("xl/sharedStrings.xml").decode()
        assert path == "stats/export" or late["client_name"] in strings
        assert ("Nour" in strings) == (path != "campaigns/export" and "client_id" not in params)
    api.as_(PREP)
    for path in ("stats", "stats/export", "clients/table", "clients/export", "campaigns", "campaigns/export"):
        assert api.get(f"{URL}/{path}").status_code == 403


def test_campaign_to_the_clients_whose_date_has_come(api, monkeypatch):
    late, today, free, _ = three(api)
    mails = []
    monkeypatch.setattr(server, "run_notifications", REAL_SEND)
    monkeypatch.setattr(notify, "email_enabled", lambda: True)
    monkeypatch.setattr(notify, "send_email", lambda to, *x: mails.append((to, x)) or {"channel": "email", "to": to, "ok": True})
    ok(api.put(f"{URL}/clients/{late['client_id']}", json={"name": "Hela", "phone": "22333444", "email": "hela@x.tn"}))
    r = ok(api.get(f"{URL}/campaigns"))
    assert [(c["name"], c["due_now"], c["problems"]["email"], c["last_notice"]) for c in r["clients"]] == [("Hela", 54, "", None), ("Sami", 108, "aucune adresse e-mail sur la fiche", None)]
    assert "54 DT en retard" in r["clients"][0]["text"] and r["campaigns"] == []
    everyone = [late["client_id"], today["client_id"], free["client_id"]]

    def create(code=201, **body):
        return ok(api.post(f"{URL}/campaigns", json={"target": "venue", "kind": "bilan", "channels": ["email", "whatsapp"], "client_ids": everyone, **body}), code)
    c = create()
    assert [x["name"] for x in c["clients"]] == ["Hela", "Sami"] and c["counts"]["en_attente"] == 2 and mails == []  # no date: not concerned
    c = ok(api.post(f"{URL}/campaigns/{c['id']}/send"))
    assert [(x["state"], x["via"]) for x in c["clients"]] == [("envoye", ["email"]), ("echec", [])] and "aucune adresse" in c["clients"][1]["error"]
    ok(api.post(f"{URL}/campaigns/{c['id']}/send"))
    assert [m[0] for m in mails] == ["hela@x.tn"]  # once, whatever the number of calls
    r = ok(api.get(f"{URL}/campaigns"))
    assert r["clients"][0]["last_notice"] and r["campaigns"][0]["counts"]["envoye"] == 1
    # Written by hand on WhatsApp
    ok(api.post(f"{URL}/clients/{today['client_id']}/opened"))
    assert ok(api.get(f"{URL}/campaigns"))["clients"][1]["last_notice"]
    # Paid between the two steps: nothing leaves
    c = create(client_ids=[late["client_id"]])
    pay(api, ok(api.get(f"{URL}/{late['id']}")), 54, notify=False)
    n = len(mails)
    assert ok(api.post(f"{URL}/campaigns/{c['id']}/send"))["clients"][0]["state"] == "ignore" and len(mails) == n
    # Free words: WhatsApp only takes them within 24 hours
    c = create(kind="libre", text="Fermé lundi", target="doit", client_ids=[late["client_id"]])
    assert ok(api.post(f"{URL}/campaigns/{c['id']}/send"))["clients"][0]["via"] == ["email"] and "Fermé lundi" in mails[-1][1][2]
    create(400, kind="libre", text=" ")
    create(409, client_ids=["x"])
    create(422, channels=[])
    assert api.post(f"{URL}/campaigns/x/send").status_code == 404
    assert api.as_(PREP).post(f"{URL}/campaigns/{c['id']}/send").status_code == 403
