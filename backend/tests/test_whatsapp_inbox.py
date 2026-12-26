# WhatsApp conversations: webhook security, reception, answers. Needs a real MongoDB:
#   TEST_MONGO_URL=mongodb://127.0.0.1:27017 pytest tests/test_whatsapp_inbox.py   (its own database, dropped at the end)
import hashlib
import hmac
import json
import time

import pytest
import requests

try:
    from backend import notify, server, wa_inbox, whatsapp
    from backend.tests.test_notifications_channels import REAL_RUN, Reply, meta  # noqa: F401
    from backend.tests.test_purchases import CLIENT, api, ok  # noqa: F401
except ModuleNotFoundError:
    import notify
    import server
    import wa_inbox
    import whatsapp
    from tests.test_notifications_channels import REAL_RUN, Reply, meta  # noqa: F401
    from tests.test_purchases import CLIENT, api, ok  # noqa: F401

HOOK, WA, PHONE = "/api/whatsapp/webhook", "/api/admin/whatsapp", "21622333444"


@pytest.fixture
def wa(api, meta, monkeypatch):  # noqa: F811
    monkeypatch.setenv("WHATSAPP_APP_SECRET", "app-secret")
    monkeypatch.setattr(server, "run_notifications", REAL_RUN)
    api.meta = meta
    return api


def post(api, value, secret="app-secret", number="111", field="messages"):  # noqa: F811
    body = json.dumps({"object": "whatsapp_business_account", "entry": [{"id": "222", "changes": [
        {"field": field, "value": {"metadata": {"phone_number_id": number}, **value}}]}]}).encode()
    sign = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return api.post(HOOK, content=body, headers={"X-Hub-Signature-256": f"sha256={sign}"})


def text(mid="wamid.in1", body="Bonjour", ago=0, **who):
    who = who or {"from": PHONE, "from_user_id": "TN.1"}
    contact = {"profile": {"name": "Hela"}, "user_id": who.get("from_user_id"), **({"wa_id": who["from"]} if "from" in who else {})}
    return {"contacts": [contact], "messages": [{**who, "id": mid, "timestamp": str(int(time.time()) - ago), "type": "text", "text": {"body": body}}]}


def status(mid, name, **extra):
    return {"statuses": [{"id": mid, "status": name, "recipient_id": PHONE, **extra}]}


def thread(api, key=PHONE):  # noqa: F811
    return ok(api.get(f"{WA}/conversations/{key}"))


def test_webhook_check_and_signature(wa, monkeypatch):
    q = {"hub.mode": "subscribe", "hub.challenge": "42", "hub.verify_token": whatsapp.verify_token()}
    r = wa.get(HOOK, params=q)
    assert r.status_code == 200 and r.text == "42"
    assert wa.get(HOOK, params={**q, "hub.verify_token": "é"}).status_code == 403
    assert post(wa, text(), secret="other").status_code == 403
    assert wa.post(HOOK, json={}).status_code == 403
    monkeypatch.delenv("WHATSAPP_APP_SECRET")  # not configured: nothing gets in, not even with an empty secret
    assert post(wa, text(), secret="").status_code == 403
    assert wa.get(HOOK, params={**q, "hub.verify_token": ""}).status_code == 403
    assert ok(wa.get(f"{WA}/conversations"))["items"] == []


def test_receive_then_answer(wa):
    ok(post(wa, text()))
    ok(post(wa, text()))  # sent twice by Meta
    ok(post(wa, text("wamid.other"), number="999"))  # another number of the account
    c = ok(wa.get(f"{WA}/conversations"))["items"]
    assert [(x["id"], x["profile"], x["unread"], x["last_text"]) for x in c] == [(PHONE, "Hela", 1, "Bonjour")]
    assert ok(wa.get(f"{WA}/unread"))["unread"] == 1
    ok(wa.post(f"{WA}/conversations/{PHONE}/read"))
    assert ok(wa.get(f"{WA}/unread"))["unread"] == 0
    assert wa.meta[-1][2]["json"] == {"messaging_product": "whatsapp", "status": "read", "message_id": "wamid.in1"}

    ok(post(wa, status("wamid.1", "delivered")))  # the status may come before the answer is stored
    sent = ok(wa.post(f"{WA}/conversations/{PHONE}/messages", json={"text": " Oui, disponible "}), 201)
    assert sent["status"] == "delivered" and sent["by"] == "admin@x.tn"
    body = wa.meta[-1][2]["json"]
    assert body["to"] == PHONE and body["text"]["body"] == "Oui, disponible"
    ok(post(wa, status("wamid.1", "read")))
    ok(post(wa, status("wamid.1", "sent")))  # late: ignored
    t = thread(wa)
    assert [(m["direction"], m["text"], m.get("status")) for m in t["messages"]] == [("in", "Bonjour", None), ("out", "Oui, disponible", "read")]
    assert "expires_at" not in t["messages"][1]  # never removed by the TTL index
    ok(post(wa, status("wamid.1", "failed", errors=[{"code": 131026, "title": "x"}])))
    assert thread(wa)["messages"][1]["error"] == whatsapp.ERRORS[131026]
    assert wa.post(f"{WA}/conversations/{PHONE}/messages", json={"text": "  "}).status_code == 400


def order(api):  # noqa: F811
    p = ok(api.post("/api/admin/products", json={"name": "Sac", "category": "mode", "price": 100, "stock": 5}))
    return ok(api.post("/api/admin/orders", json={"items": [{"product_id": p["id"], "qty": 1}], "customer": {
        "full_name": "Hela Trabelsi", "phone": "22 333 444", "city": "Tunis", "address": "5 rue X"}}), 201)


def test_order_updates_and_question_after_24_hours(wa):
    o = order(wa)
    assert "log" not in o["notifications"][0]
    t = thread(wa, "22 333 444")
    assert t["contact"]["name"] == "Hela Trabelsi" and o["number"] in t["messages"][0]["text"] and t["open_until"] is None
    assert [x["number"] for x in t["orders"]] == [o["number"]]
    assert wa.post(f"{WA}/conversations/{PHONE}/messages", json={"text": "x"}).status_code == 409
    ok(post(wa, text(ago=25 * 3600)))
    assert thread(wa)["open_until"] is None
    ok(wa.post(f"{WA}/conversations/{PHONE}/question", json={"order_id": o["id"]}), 201)
    template = wa.meta[-1][2]["json"]["template"]
    assert template["name"] == whatsapp.QUESTION_TEMPLATE and len(template["components"][0]["parameters"]) == 2
    assert wa.post(f"{WA}/conversations/{PHONE}/question", json={"order_id": "x"}).status_code == 404
    ok(post(wa, text("wamid.in2")))
    assert thread(wa)["open_until"]


def test_hidden_number_then_merged(wa):
    order(wa)
    ok(post(wa, text("w1", "Salut", from_user_id="TN.9")))
    assert len(ok(wa.get(f"{WA}/conversations"))["items"]) == 2
    ok(wa.post(f"{WA}/conversations/TN.9/messages", json={"text": "Bonjour"}), 201)
    body = wa.meta[-1][2]["json"]
    assert body["recipient"] == "TN.9" and "to" not in body
    ok(post(wa, text("w2", "Mon numéro", **{"from": PHONE, "from_user_id": "TN.9"})))
    items = ok(wa.get(f"{WA}/conversations"))["items"]
    assert [(x["id"], x["user_id"], x["unread"]) for x in items] == [(PHONE, "TN.9", 2)]
    assert {"Salut", "Mon numéro"} <= {m["text"] for m in thread(wa)["messages"]}


def test_media(wa, monkeypatch):
    msg = text("w/+1==")
    msg["messages"][0].update(type="image", image={"id": "55", "mime_type": "image/svg+xml", "caption": "Ce modèle"})
    ok(post(wa, msg))
    assert ok(wa.get(f"{WA}/conversations"))["items"][0]["last_text"] == "Photo : Ce modèle"

    def fake(method, url, **k):
        r = Reply({"url": "https://lookaside.fbsbx.com/x", "file_size": 3})
        r.content = b"abc"
        return r
    monkeypatch.setattr(requests, "request", fake)
    r = wa.get(f"{WA}/media", params={"id": "w/+1=="})
    assert r.content == b"abc" and r.headers["content-type"] == "application/octet-stream"  # an SVG is never served as such
    monkeypatch.setattr(requests, "request", lambda *a, **k: Reply({"url": "https://x", "file_size": 9_000_000}))
    assert wa.get(f"{WA}/media", params={"id": "w/+1=="}).status_code == 404
    assert wa.get(f"{WA}/media", params={"id": "inconnu"}).status_code == 404


def test_access_and_connection(wa, monkeypatch):
    wa.actor["who"] = CLIENT
    for path in ("unread", "conversations", f"conversations/{PHONE}", "media?id=x"):
        assert wa.get(f"{WA}/{path}").status_code == 403
    assert wa.post(f"{WA}/conversations/{PHONE}/messages", json={"text": "x"}).status_code == 403
    calls = []

    def fake(method, url, **k):
        calls.append((method, url.split("/", 4)[4], k))
        return Reply({"id": "777", "success": True, "data": []})
    monkeypatch.setattr(requests, "request", fake)
    wa.actor["who"] = {"user_id": "s1", "email": "boss@x.tn", "role": "superadmin"}
    monkeypatch.delenv("SITE_URL", raising=False)
    ok(wa.post("/api/admin/notifications/webhook"))
    assert [c[:2] for c in calls] == [("GET", "app"), ("POST", "777/subscriptions"), ("POST", "222/subscribed_apps")]
    assert calls[1][2]["json"]["callback_url"] == "https://www.wmarket.tn/api/v1/whatsapp/webhook"
    ok(post(wa, text()))
    s = wa.get("/api/admin/notifications/settings")
    assert s.json()["whatsapp_reception"] and s.json()["webhook_last_at"] and "app-secret" not in s.text


def test_shop_is_emailed_once_per_unread_conversation(wa, monkeypatch):
    for k in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD"):
        monkeypatch.setenv(k, "x")
    monkeypatch.setenv("ORDER_ALERT_EMAILS", "shop@x.tn")
    mails = []
    monkeypatch.setattr(notify, "send_email", lambda *a: mails.append(a) or {"channel": "email", "to": a[0], "ok": True})
    ok(post(wa, text("a", "<b>Prix ?</b>")))
    ok(post(wa, text("b")))
    assert len(mails) == 1 and "&lt;b&gt;Prix ?" in mails[0][2]


@pytest.mark.parametrize("m,line", [
    ({"type": "audio", "audio": {"id": "1", "mime_type": "audio/ogg; codecs=opus"}}, "Message vocal"),
    ({"type": "location", "location": {"latitude": 36.8, "longitude": 10.1}}, "Position : https://www.google.com/maps?q=36.8,10.1"),
    ({"type": "interactive", "interactive": {"type": "button_reply", "button_reply": {"title": "Oui"}}}, "Oui"),
    ({"type": "contacts", "contacts": [{"name": {"formatted_name": "Ali"}, "phones": [{"phone": "+216 1"}]}]}, "Contact : Ali +216 1"),
    ({"type": "text", "text": None}, ""), ({}, "Message d'un type non pris en charge : ouvre-le avec le client")])
def test_message_kinds(m, line):
    assert wa_inbox.summary(wa_inbox.parse_message(m)) == line


def test_messages_of_the_same_second_keep_their_order(wa, monkeypatch):
    monkeypatch.setattr(time, "time", lambda: 1_790_000_000)
    for n in range(5):
        ok(post(wa, text(f"m{n}", str(n))))
    assert [m["text"] for m in thread(wa)["messages"]] == list("01234")
