# WhatsApp: order commands from the phone, retries, Coexistence, history, consent. Needs a real MongoDB:
#   TEST_MONGO_URL=mongodb://127.0.0.1:27017 pytest tests/test_whatsapp_commands.py   (its own database, dropped at the end)
import time

import pytest
import requests

try:
    from backend import server, wa_commands, wa_inbox, whatsapp
    from backend.tests.test_notifications_channels import Reply, meta  # noqa: F401
    from backend.tests.test_purchases import CLIENT, api, ok  # noqa: F401
    from backend.tests.test_whatsapp_inbox import PHONE, order, post, status, text, wa  # noqa: F401
except ModuleNotFoundError:
    import server
    import wa_commands
    import wa_inbox
    import whatsapp
    from tests.test_notifications_channels import Reply, meta  # noqa: F401
    from tests.test_purchases import CLIENT, api, ok  # noqa: F401
    from tests.test_whatsapp_inbox import PHONE, order, post, status, text, wa  # noqa: F401

V1, BOSS = "/api/v1/whatsapp", "21620111222"
SUPER = {"user_id": "s1", "email": "boss@x.tn", "role": "superadmin"}
ADMIN = {"user_id": "a1", "email": "admin@x.tn", "role": "admin"}


@pytest.fixture
def shop(wa, monkeypatch):  # noqa: F811
    """The shop's phone may send commands; Meta gives each message its own id."""
    n = iter(range(1000))

    def fake(method, url, **k):
        wa.meta.append((method, url, k))
        return Reply({"messages": [{"id": f"wamid.out{next(n)}"}]})
    monkeypatch.setattr(requests, "request", fake)
    wa.actor["who"] = SUPER
    ok(wa.put(f"{V1}/settings", json={"command_phones": ["20 111 222"]}))
    wa.actor["who"] = ADMIN
    return wa


def say(api, body, mid=None, phone=BOSS):  # noqa: F811
    ok(post(api, text(mid or f"in{time.monotonic_ns()}", body, **{"from": phone})))
    sent = [k["json"] for _, _, k in api.meta if k.get("json", {}).get("type") == "text"]
    return sent[-1]["text"]["body"] if sent and sent[-1]["to"] == phone else None


def state(api, o):  # noqa: F811
    return next(x for x in ok(api.get("/api/admin/orders")) if x["id"] == o["id"])


@pytest.mark.parametrize("raw,expected", [
    ("CONFIRMER WM-123456", ("CONFIRMER", "WM-123456")), ("  confirmer wm 123456. ", ("CONFIRMER", "WM-123456")),
    ("Expédier 123456", ("EXPEDIER", "WM-123456")), ("préparation WM123456", ("PREPARATION", "WM-123456")),
    ("CONFIRMER", ("CONFIRMER", "")), ("CONFIRMER WM-123456 et WM-999999", ("CONFIRMER", "")), ("aide", ("AIDE", "")),
    ("je veux confirmer WM-123456", None), ("", None), ("CONFIRMERWM-123456", None)])
def test_parse(raw, expected):
    assert wa_commands.parse(raw) == expected


def test_order_from_confirmation_to_shipping(shop):
    o = order(shop)
    num = o["number"]
    assert "En attente" in say(shop, f"STATUT {num}") and "Hela Trabelsi" in say(shop, f"statut {num}")
    assert "refusée" in say(shop, f"EXPEDIER {num}") and state(shop, o)["status"] == "en_attente"
    assert "✅" in say(shop, f"CONFIRMER {num}", "cmd1")
    got = state(shop, o)
    assert got["status"] == "confirmee" and got["stock_taken"] and got["history"][-1]["by"] == f"+{BOSS} (WhatsApp)"
    assert got["notifications"][-1]["to"] == PHONE  # the client was told
    n = len(shop.meta)
    say(shop, f"CONFIRMER {num}", "cmd1")  # the same message, sent twice by Meta
    assert len(shop.meta) == n
    assert "déjà" in say(shop, f"CONFIRMER {num}")
    say(shop, f"PREPARATION {num}")
    assert state(shop, o)["status"] == "en_preparation" and state(shop, o)["stock_taken"]
    say(shop, f"EXPEDIER {num}")
    assert state(shop, o)["status"] == "expediee"
    assert "refusée" in say(shop, f"REFUSER {num}")
    assert "introuvable" in say(shop, "CONFIRMER WM-111") and "Commandes possibles" in say(shop, "confirmer")
    assert ok(shop.get("/api/admin/whatsapp/unread"))["unread"] == 0  # a command is not a message to answer


def test_refuse_gives_the_stock_back_and_short_stock_is_explained(shop):
    o = order(shop)
    pid = o["items"][0]["product_id"]
    say(shop, f"CONFIRMER {o['number']}")
    assert ok(shop.get(f"/api/admin/products/{pid}"))["stock"] == 4
    say(shop, f"REFUSER {o['number']}")
    assert state(shop, o)["status"] == "annulee" and ok(shop.get(f"/api/admin/products/{pid}"))["stock"] == 5


def test_other_numbers_are_refused_and_logged(shop):
    o = order(shop)
    assert say(shop, f"CONFIRMER {o['number']}", phone=PHONE) is None  # no answer: nothing to learn from trying
    assert state(shop, o)["status"] == "en_attente"
    shop.actor["who"] = SUPER
    log = ok(shop.get("/api/admin/audit", params={"action": "whatsapp.command_denied"}))["items"]
    assert [(e["actor_email"], e["details"]["number"]) for e in log] == [(f"+{PHONE} (WhatsApp)", o["number"])]
    assert ok(shop.get(f"{V1}/conversations"))["items"][0]["unread"] == 1  # still a client message
    ok(shop.put(f"{V1}/settings", json={"command_phones": []}))
    assert say(shop, f"CONFIRMER {o['number']}") is None and state(shop, o)["status"] == "en_attente"
    assert shop.put(f"{V1}/settings", json={"command_phones": ["12"]}).status_code == 400


def rewind(api):  # noqa: F811
    async def go():
        await server.db.wa_messages.update_many({"status": "pending"}, {"$set": {"retry.next_at": "2020-01-01"}})
    api.portal.call(go)


@pytest.fixture
def busy(shop, monkeypatch):
    """Meta answers `busy.reply` when set."""
    real = requests.request
    shop.reply = None
    monkeypatch.setattr(requests, "request", lambda *a, **k: shop.reply() if shop.reply else real(*a, **k))
    return shop


def failed(code, http=500):
    return lambda: Reply({"error": {"code": code, "message": "x"}}, http)


def messages(api, **params):  # noqa: F811
    return ok(api.get(f"{V1}/messages", params=params))["items"]


def test_temporary_error_is_sent_again_once(busy):
    busy.reply = failed(130429, 429)
    o = order(busy)
    assert "nouvel essai" in o["notifications"][0]["error"]
    m = messages(busy, status="pending")
    assert len(m) == 1 and m[0]["order_number"] == o["number"]
    busy.reply = None
    ok(busy.get("/api/admin/whatsapp/unread"))
    assert len(messages(busy, status="pending")) == 1  # not due yet
    rewind(busy)
    ok(busy.get("/api/admin/whatsapp/unread"))
    ok(busy.get("/api/admin/whatsapp/unread"))
    assert [(x["status"], x["order_number"]) for x in messages(busy)] == [("sent", o["number"])]
    assert state(busy, o)["notifications"][-1]["ok"]


def test_retries_stop(busy):
    busy.reply = failed(131000)
    a, b = order(busy), None
    for _ in range(len(wa_inbox.RETRY_MINUTES)):
        rewind(busy)
        ok(busy.get("/api/admin/whatsapp/unread"))
    assert [m["status"] for m in messages(busy)] == ["failed"]
    b = order(busy)  # its status changes before the retry: the old message would be wrong
    ok(busy.patch(f"/api/admin/orders/{b['id']}/status", json={"status": "annulee", "notify": False}))
    busy.reply = None
    rewind(busy)
    ok(busy.get("/api/admin/whatsapp/unread"))
    assert "a changé" in messages(busy, order=b["number"])[0]["error"] and a["number"] != b["number"]


def test_permanent_error_and_expired_token_are_shown(busy):
    busy.reply = failed(190, 401)
    order(busy)
    assert [m["status"] for m in messages(busy)] == ["failed"]
    assert ok(busy.get(f"{V1}/health"))["token_error_at"]
    s = ok(busy.get(f"{V1}/stats"))
    assert s["failed"] == 1 and s["delivery_rate"] == 0 and s["errors"][0]["error"] == whatsapp.ERRORS[190]
    busy.reply = None
    order(busy)
    assert ok(busy.get(f"{V1}/health"))["token_error_at"] is None


def test_answer_lost_is_not_sent_again(busy):
    def lost():
        raise requests.ReadTimeout()
    busy.reply = lost
    order(busy)
    assert [m["status"] for m in messages(busy)] == ["failed"]


def test_messages_sent_from_the_phone(shop):
    ok(post(shop, text("a1", "Prix ?", ago=60)))
    echo = {"message_echoes": [{"from": "21626500936", "to": PHONE, "id": "e1", "timestamp": str(int(time.time())), "type": "text", "text": {"body": "100 DT"}}]}
    ok(post(shop, echo, field="smb_message_echoes"))
    ok(post(shop, {**echo, "x": 1}, field="smb_message_echoes"))
    t = ok(shop.get(f"{V1}/conversations/{PHONE}"))
    assert [(m["direction"], m["text"], m.get("by")) for m in t["messages"]] == [("in", "Prix ?", None), ("out", "100 DT", "téléphone")]
    assert t["contact"]["unread"] == 0


def test_past_chats_and_contacts(shop):
    o = order(shop)
    old = {"metadata": {"phone_number_id": "111", "display_phone_number": "+216 26 500 936"}, "history": [{"threads": [{"id": PHONE, "messages": [
        {"from": PHONE, "id": "h1", "timestamp": str(int(time.time()) - 600), "type": "text", "text": {"body": f"CONFIRMER {o['number']}"}},
        {"from": "21626500936", "id": "h2", "timestamp": str(int(time.time()) - 500), "type": "media_placeholder", "history_context": {"status": "READ"}}]}]}]}
    for n in range(2):
        ok(post(shop, {**old, "n": n}, field="history"))
    t = ok(shop.get(f"{V1}/conversations/{PHONE}"))
    assert [m["id"] for m in t["messages"]][:2] == ["h1", "h2"] and len(t["messages"]) == 3 and t["messages"][1]["status"] == "read"
    assert t["open_until"] is None and t["contact"]["unread"] == 0 and state(shop, o)["status"] == "en_attente"
    assert ok(shop.get(f"{V1}/stats"))["received"] == 0
    ok(post(shop, text("z", "Salut", **{"from": "21655000111"})))
    ok(post(shop, {"state_sync": [{"type": "contact", "action": "add", "contact": {"full_name": n, "phone_number": p}} for n, p in
                                  (("Ali", "21655000111"), ("Maman", "21655999999"))]}, field="smb_app_state_sync"))
    names = [c.get("name") for c in ok(shop.get(f"{V1}/conversations"))["items"]]
    assert "Ali" in names and "Maman" not in names


def test_consent(shop):
    p = ok(shop.post("/api/admin/products", json={"name": "Sac", "category": "mode", "price": 100, "stock": 5}))
    body = {"items": [{"product_id": p["id"], "qty": 1}], "customer": {"full_name": "Hela", "phone": "22 333 444", "city": "Tunis", "address": "5 rue X"}}
    no = ok(shop.post("/api/admin/orders", json={**body, "whatsapp_consent": False}), 201)
    assert no["notifications"] == [] and no["whatsapp_consent"]["accepted"] is False
    assert shop.post(f"/api/admin/whatsapp/conversations/{PHONE}/question", json={"order_id": no["id"]}).status_code == 409
    yes = ok(shop.post("/api/admin/orders", json={**body, "whatsapp_consent": True}), 201)
    assert yes["notifications"][0]["ok"] and yes["whatsapp_consent"]["phone"] == PHONE and yes["whatsapp_consent"]["text"]


def test_shop_alert_holds_the_whole_order(shop):
    p = ok(shop.post("/api/admin/products", json={"name": "Sac", "category": "mode", "price": 100, "stock": 5}))
    shop.actor["who"] = CLIENT
    ok(shop.post("/api/orders", json={"whatsapp_consent": False, "items": [{"product_id": p["id"], "qty": 2}], "customer": {
        "full_name": "Hela", "phone": "22 333 444", "city": "Tunis", "address": "5 rue X"}}))
    shop.actor["who"] = ADMIN
    m = messages(shop)
    assert len(m) == 1 and m[0]["shop"] and m[0]["contact_id"] == BOSS
    for part in ("nouvelle (", "Hela", "22 333 444", "5 rue X", "Sac x2 à 100 DT", "208 DT dont livraison 8 DT", "paiement à la livraison"):
        assert part in m[0]["text"], part
    assert ok(shop.get(f"{V1}/conversations"))["items"] == []  # an alert is not a conversation


def test_history_filters_link_to_the_order_and_deletion(shop):
    o = order(shop)
    ok(post(shop, text("q1", f"Où est ma commande {o['number'].lower()} ?")))
    assert [m["id"] for m in messages(shop, direction="in", order=o["number"])] == ["q1"]
    assert len([m for m in messages(shop, q="hela") if not m.get("shop")]) == 2 and messages(shop, q="introuvable") == [] and messages(shop, date_to="2020-01-01") == []
    ok(post(shop, status("wamid.out0", "delivered")))
    s = ok(shop.get(f"{V1}/stats"))
    assert (s["received"], s["sent"], s["delivered"], s["delivery_rate"], s["active_conversations"]) == (1, 2, 1, 50.0, 1)  # the shop was alerted too
    assert shop.delete(f"{V1}/conversations/{PHONE}").status_code == 403
    shop.actor["who"] = SUPER
    assert ok(shop.delete(f"{V1}/conversations/{PHONE}"))["deleted"] == 3
    assert messages(shop) == []


def test_failed_webhook_is_kept_then_processed(shop, monkeypatch):
    real = wa_inbox._receive

    async def boom(*_):
        raise RuntimeError("x")
    monkeypatch.setattr(wa_inbox, "_receive", boom)
    event = text("w1")
    assert post(shop, event).status_code == 500
    assert ok(shop.get(f"{V1}/health"))["webhook_errors_24h"] == 1
    monkeypatch.setattr(wa_inbox, "_receive", real)
    ok(post(shop, event))
    assert ok(shop.get(f"{V1}/health"))["webhook_errors_24h"] == 0 and len(messages(shop, direction="in")) == 1


def test_access_cron_and_retention(shop, monkeypatch):
    ok(post(shop, text("old", ago=40 * 86400)))
    ok(post(shop, text("new")))
    shop.actor["who"] = SUPER
    ok(shop.put(f"{V1}/settings", json={"command_phones": [], "retention_days": 30}))
    monkeypatch.setenv("CRON_SECRET", "s")
    assert shop.get("/api/cron/whatsapp").status_code == 401
    assert ok(shop.get("/api/cron/whatsapp", headers={"Authorization": "Bearer s"}))["purged"] == 1
    assert [m["id"] for m in messages(shop, direction="in")] == ["new"]
    s = ok(shop.get(f"{V1}/status"))
    assert s["enabled"] and "secret-token" not in str(s) and len(ok(shop.get(f"{V1}/templates"))["items"]) == len(whatsapp.TEMPLATES)
    ok(shop.post(f"{V1}/sync"))
    shop.actor["who"] = ADMIN
    assert shop.post(f"{V1}/sync").status_code == 403 and shop.put(f"{V1}/settings", json={"command_phones": []}).status_code == 403
    assert ok(shop.post(f"{V1}/send", json={"phone": "22 333 444", "text": "Bonjour"}), 201)["status"] == "sent"
    shop.actor["who"] = CLIENT
    for path in ("status", "health", "messages", "stats", "templates", "conversations"):
        assert shop.get(f"{V1}/{path}").status_code == 403, path
