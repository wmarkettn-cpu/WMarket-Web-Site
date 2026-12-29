# Order messages by e-mail and WhatsApp (Meta Cloud API): who gets what, and nothing secret in the results
import re

import pytest
import requests

try:
    from backend import credits, notify, server, whatsapp
    from backend.tests.test_loyalty import run
    from backend.tests.test_order_delete import ADMIN, SUPER, setup
except ModuleNotFoundError:
    import credits
    import notify
    import server
    import whatsapp
    from tests.test_loyalty import run
    from tests.test_order_delete import ADMIN, SUPER, setup

REAL_RUN = server.run_notifications
BODY = {"items": [{"product_id": "p1", "qty": 2}],
        "customer": {"full_name": "Hela Trabelsi", "phone": "22 333 444", "city": "Tunis", "address": "5 rue de Marseille"}}


class Reply:
    def __init__(self, data, status=200):
        self.data, self.status_code, self.text = data, status, str(data)

    def json(self):
        return self.data


@pytest.fixture
def meta(monkeypatch):
    """WhatsApp configured, Meta replaced by a recorder."""
    for name in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "CALLMEBOT_PHONE", "CALLMEBOT_APIKEY", "WHATSAPP_API_VERSION"):
        monkeypatch.delenv(name, raising=False)
    for name, value in {"WHATSAPP_TOKEN": "secret-token", "WHATSAPP_PHONE_NUMBER_ID": "111", "WHATSAPP_BUSINESS_ID": "222",
                        "WHATSAPP_ALERT_PHONES": "20 111 222"}.items():
        monkeypatch.setenv(name, value)
    calls = []

    def fake(method, url, **kwargs):
        calls.append((method, url, kwargs))
        return Reply({"messages": [{"id": "wamid.1"}]})
    monkeypatch.setattr(requests, "request", fake)
    return calls


def order(**changes):
    return {**notify.sample_order(), **changes}


def sent(calls):
    return sorted((k["json"]["to"], k["json"]["template"]["name"]) for _, _, k in calls)


@pytest.mark.parametrize("raw,expected", [("22 333 444", "21622333444"), ("+216 22 333 444", "21622333444"),
                                          ("0033612345678", "33612345678"), ("123", ""), ("", ""), (None, "")])
def test_phone(raw, expected):
    assert whatsapp.phone_e164(raw) == expected


def test_templates_follow_meta_rules():
    assert {whatsapp.client_template(s) for s in [*notify.STATUS_LABELS, "modifiee"]} | {whatsapp.SHOP_TEMPLATE, whatsapp.QUESTION_TEMPLATE, whatsapp.MESSAGE_TEMPLATE} | {
        f"wmarket_credit_{kind}" for kind in [*credits.MESSAGES, "bilan"]} == set(whatsapp.TEMPLATES)
    for name, t in whatsapp.TEMPLATES.items():
        numbers = [int(n) for n in re.findall(r"\{\{(\d+)\}\}", t["text"])]
        assert numbers == list(range(1, len(t["sample"]) + 1)), name
        assert not t["text"].startswith("{{") and not t["text"].endswith("}}")
    assert whatsapp.clean_param("a\n b\t c") == "a b c" and whatsapp.clean_param("") == "-"
    assert len(whatsapp.clean_param("x" * 900)) == whatsapp.PARAM_MAX


def test_new_order_alerts_shop_and_client(meta):
    results = notify.notify_new_order(order(status="en_attente"))
    assert sent(meta) == [("21620000000", "wmarket_commande_en_attente"), ("21620111222", "wmarket_alerte_boutique")]
    assert all(r["ok"] and r["channel"] == "whatsapp" for r in results) and len(results) == 2
    for _, _, k in meta:  # as many parameters as the template expects
        t = k["json"]["template"]
        assert len(t["components"][0]["parameters"]) == len(whatsapp.TEMPLATES[t["name"]]["sample"])


def test_client_change(meta):
    notify.notify_client_change(order(), "modifiee")
    notify.notify_client_change(order(), "annulee")
    assert [n for _, n in sent(meta)] == ["wmarket_commande_annulee", "wmarket_commande_modifiee"] + ["wmarket_alerte_boutique"] * 2


def test_failures_are_readable_and_hold_no_secret(meta, monkeypatch):
    monkeypatch.setattr(requests, "request", lambda *a, **k: Reply({"error": {"code": 132001, "message": "x"}}, 404))
    r = notify.notify_client(order(), "livree")[0]
    assert r.pop("log")["template"] == "wmarket_commande_livree"
    assert r == {"channel": "whatsapp", "to": "21620000000", "ok": False, "error": whatsapp.ERRORS[132001]}

    def boom(*_, **kwargs):
        raise requests.ConnectionError(f"failed {kwargs}")
    monkeypatch.setattr(requests, "request", boom)
    monkeypatch.setattr(requests, "get", boom)
    monkeypatch.setenv("CALLMEBOT_PHONE", "21620111222")
    monkeypatch.setenv("CALLMEBOT_APIKEY", "secret-key")
    results = notify.notify_client(order(), "livree") + [notify.send_callmebot("x")]
    assert not any(r["ok"] for r in results) and "secret" not in str(results)


def test_callmebot_is_the_fallback(meta, monkeypatch):
    monkeypatch.delenv("WHATSAPP_TOKEN")
    monkeypatch.setenv("CALLMEBOT_PHONE", "21620111222")
    monkeypatch.setenv("CALLMEBOT_APIKEY", "k")
    asked = []
    monkeypatch.setattr(requests, "get", lambda url, **k: asked.append(k["params"]) or Reply("queued"))
    assert [r["ok"] for r in notify.notify_new_order(order())] == [True]
    assert len(asked) == 1 and not meta
    monkeypatch.setattr(requests, "get", lambda url, **k: Reply("APIKey is invalid", 203))
    assert notify.send_callmebot("x")["ok"] is False


def test_status_change_reaches_client_without_email(meta, monkeypatch):
    db, actor, api = setup(monkeypatch)
    monkeypatch.setattr(server, "run_notifications", REAL_RUN)
    actor["who"] = ADMIN
    try:
        o = api.post("/api/admin/orders", json=BODY).json()
        assert sent(meta) == [("21622333444", "wmarket_commande_en_attente")]
        r = api.patch(f"/api/admin/orders/{o['id']}/status", json={"status": "confirmee"})
        assert r.status_code == 200 and r.json()["notifications"][-1]["ok"]
        assert meta[-1][2]["json"]["template"]["name"] == "wmarket_commande_confirmee"
        api.patch(f"/api/admin/orders/{o['id']}/status", json={"status": "expediee", "notify": False})
        assert len(meta) == 2
        assert api.post(f"/api/admin/orders/{o['id']}/notify").status_code == 200
        assert meta[-1][2]["json"]["template"]["name"] == "wmarket_commande_expediee"
        monkeypatch.delenv("WHATSAPP_TOKEN")
        assert api.post(f"/api/admin/orders/{o['id']}/notify").status_code == 400  # no channel left
        assert len(run(db.orders.find_one({"id": o["id"]}))["notifications"]) == 3
    finally:
        server.app.dependency_overrides.clear()


def test_settings_page(meta, monkeypatch):
    _, actor, api = setup(monkeypatch)
    monkeypatch.setattr(server, "run_notifications", REAL_RUN)
    existing = [{"name": "wmarket_commande_livree", "status": "APPROVED", "language": "fr"}]
    created = []

    def fake(method, url, **kwargs):
        if method == "GET":
            return Reply({"data": existing})
        created.append(kwargs["json"])
        return Reply({"id": "1", "status": "PENDING"})
    monkeypatch.setattr(requests, "request", fake)
    try:
        actor["who"] = ADMIN  # super admin only
        assert api.get("/api/admin/notifications/settings").status_code == 403
        actor["who"] = SUPER
        r = api.get("/api/admin/notifications/settings")
        assert r.status_code == 200 and "secret-token" not in r.text
        assert {t["name"]: t["status"] for t in r.json()["templates"]}["wmarket_commande_livree"] == "APPROVED"
        assert len(api.post("/api/admin/notifications/templates").json()["results"]) == len(whatsapp.TEMPLATES) - 1
        assert "wmarket_commande_livree" not in [c["name"] for c in created]
        created.clear()
        assert api.post("/api/admin/notifications/test", json={"channel": "whatsapp_client"}).json()["results"][0]["ok"]
        assert created[0]["to"] == "21620111222"  # the shop's own number
        assert api.post("/api/admin/notifications/test", json={"channel": "autre"}).status_code == 422
        monkeypatch.delenv("WHATSAPP_ALERT_PHONES")
        assert api.post("/api/admin/notifications/test", json={"channel": "whatsapp_client"}).status_code == 400
    finally:
        server.app.dependency_overrides.clear()
