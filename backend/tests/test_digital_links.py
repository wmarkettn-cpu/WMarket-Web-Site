# Links page (/links): the links shown, their administration, and the statistics without personal data
import json
from pathlib import Path

import pytest

try:
    from backend import digital_links as dl, server
    from backend.tests.mongo_api import ADMIN, BOSS, CLIENT, api, ok  # noqa: F401
except ModuleNotFoundError:
    import digital_links as dl
    import server
    from mongo_api import ADMIN, BOSS, CLIENT, api, ok  # noqa: F401

URL = "/api/admin/links"
IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Version/18.0 Mobile/15E148 Safari/604.1"
ANDROID = "Mozilla/5.0 (Linux; Android 14; SM-S911B) AppleWebKit/537.36 Chrome/130.0 Mobile Safari/537.36"
TABLET = "Mozilla/5.0 (Linux; Android 13; SM-X200) AppleWebKit/537.36 Chrome/130.0 Safari/537.36"
MAC = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 Version/18.0 Safari/605.1.15"
WINDOWS = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/130.0 Safari/537.36"


# ---------- Pure rules ----------
def test_the_page_carries_the_same_links_as_the_server():
    page = Path(__file__).parents[2] / "frontend" / "src" / "links" / "defaults.json"
    assert json.loads(page.read_text(encoding="utf-8")) == [{k: v for k, v in i.items() if k != "active"} for i in dl.DEFAULTS]


def test_official_links():
    urls = {i["id"]: i["url"] for i in dl.DEFAULTS}
    assert list(urls) == ["instagram", "facebook", "tiktok", "whatsapp", "site"] and urls["whatsapp"] == "https://wa.me/21626500936"
    assert all(dl.clean_url(i["platform"], i["url"]) == i["url"] for i in dl.DEFAULTS)


@pytest.mark.parametrize("platform, url", [
    ("autre", "javascript:alert(1)"), ("autre", "data:text/html,x"), ("autre", "http://site.tn"), ("autre", "//site.tn"), ("autre", "site.tn"),
    ("autre", "https://"), ("autre", "https://localhost"), ("autre", "https://a@site.tn"), ("autre", "https://site.tn/a b"), ("autre", "https://[x"),
    ("autre", "https://site.tn:99999"), ("autre", "tel:abc"), ("instagram", "tel:+21626500936"), ("instagram", "https://facebook.com/x"),
    ("instagram", "https://notinstagram.com/x"), ("instagram", "https://instagram.com.evil.tn/x")])
def test_invalid_links_are_refused(platform, url):
    with pytest.raises(ValueError):
        dl.clean_url(platform, url)


@pytest.mark.parametrize("platform, url", [("autre", "tel:+21626500936"), ("autre", "mailto:a@b.tn"), ("youtube", "https://m.youtube.com/@w"),
                                           ("x", "https://x.com/w"), ("autre", "https://sous.site.tn:8443/a?b=c#d")])
def test_valid_links(platform, url):
    assert dl.clean_url(platform, f" {url} ") == url


@pytest.mark.parametrize("agent, touch, device", [(IPHONE, True, "mobile"), (ANDROID, True, "mobile"), (TABLET, True, "tablette"),
                                                  (MAC, True, "tablette"), (MAC, False, "desktop"), (WINDOWS, True, "desktop")])
def test_device(agent, touch, device):
    assert dl.device_of(agent, touch) == device


def test_source():
    assert [dl.clean_source(x) for x in (None, "", "QR", "Flyer Été 2027", "$a.b", "x" * 90)] == ["direct", "direct", "qr", "flyer-t-2027", "a-b", "x" * 40]


# ---------- Administration ----------
def put(api, items, version, code=200):
    return ok(api.put(URL, json={"items": items, "version": version}), code)


def test_only_the_site_settings_permission(api):
    for who in (ADMIN, CLIENT):
        api.as_(who)
        assert api.get(URL).status_code == api.put(URL, json={"items": [], "version": 0}).status_code == 403
        assert api.get(f"{URL}/stats?start=2027-01-01&end=2027-01-02").status_code == 403


def test_edit_reorder_hide_add_and_delete(api):
    r = api.as_(BOSS).get("/api/links")
    assert [i["id"] for i in ok(r)["items"]] == ["instagram", "facebook", "tiktok", "whatsapp", "site"] and "s-maxage" in r.headers["cache-control"]
    first = ok(api.get(URL))
    insta, fb, tik, wa, site = first["items"]
    new = {"platform": "youtube", "title": " Notre  chaîne ", "url": "https://youtube.com/@wmarket"}
    saved = put(api, [wa, {**insta, "title": "Insta", "url": "https://instagram.com/autre"}, {**tik, "active": False}, site, new], first["version"])
    assert [i["title"] for i in saved["items"]] == ["WhatsApp", "Insta", "TikTok", "Site Web", "Notre chaîne"] and saved["version"] == 1
    seen = ok(api.get("/api/links"))["items"]
    assert [i["title"] for i in seen] == ["WhatsApp", "Insta", "Site Web", "Notre chaîne"] and "active" not in seen[0]
    assert seen[1]["id"] == "instagram" and seen[1]["url"] == "https://instagram.com/autre"
    ids = [i["id"] for i in put(api, [insta, insta], 1)["items"]]
    assert ids[0] == "instagram" and ids[1] != "instagram"
    assert put(api, [], 2)["items"] == [] and ok(api.get("/api/links"))["items"] == []


def test_a_stale_or_invalid_list_changes_nothing(api):
    items = ok(api.as_(BOSS).get(URL))["items"]
    put(api, items[:2], 0)
    put(api, items, 0, 409)
    put(api, items, 5, 409)
    assert "instagram.com" in put(api, [{**items[0], "url": "https://x.com/a"}], 1, 400)["detail"]
    put(api, [{**items[0], "platform": "myspace"}], 1, 400)
    put(api, [{**items[0], "title": "   "}], 1, 400)
    put(api, [items[0]] * 21, 1, 422)
    assert len(ok(api.get(URL))["items"]) == 2


# ---------- Statistics ----------
def event(api, agent=IPHONE, ip="1.1.1.1", code=204, **body):
    r = api.post("/api/links/event", json={"type": "view", **body}, headers={"user-agent": agent, "x-forwarded-for": ip})
    assert r.status_code == code, r.text


def stats(api, start=None, end=None):
    return ok(api.as_(BOSS).get(f"{URL}/stats", params={"start": start or dl.today(), "end": end or dl.today()}))


def test_visits_clicks_sources_and_devices(api):
    event(api, source="qr")
    event(api, source="qr")
    event(api, ANDROID, "2.2.2.2", source="flyer")
    event(api, WINDOWS, "3.3.3.3")
    for link in ("whatsapp", "whatsapp", "boutique", "application", "site", "inconnu", None, "a.b"):
        event(api, type="click", link=link, source="qr")
    event(api, "Googlebot/2.1", "4.4.4.4")
    event(api, type="autre", code=422)
    s = stats(api)
    assert (s["views"], s["visitors"], s["clicks"], s["shop_clicks"], s["qr"]) == (4, 3, 5, 2, 2)
    assert {x["id"]: x["clicks"] for x in s["links"]} == {"boutique": 1, "application": 1, "instagram": 0, "facebook": 0, "tiktok": 0, "whatsapp": 2, "site": 1}
    assert s["sources"] == [{"source": "qr", "views": 2, "clicks": 5}, {"source": "direct", "views": 1, "clicks": 0}, {"source": "flyer", "views": 1, "clicks": 0}]
    assert {x["device"]: x["views"] for x in s["devices"]} == {"mobile": 3, "tablette": 0, "desktop": 1}
    assert s["series"] == [{"date": dl.today(), "views": 4, "clicks": 5}]


def test_nothing_personal_is_kept(api):
    event(api, ip="41.226.7.9", source="qr")

    async def dump():
        return {n: await server.db[n].find({}).to_list(None) for n in ("links_stats", "links_visitors")}
    docs = api.run(dump)
    assert "41.226.7.9" not in str(docs) and "iPhone" not in str(docs)
    assert len(docs["links_visitors"]) == 2 and all(d["expires_at"] for d in docs["links_visitors"])


def test_clicks_follow_a_renamed_link_and_outlive_a_deleted_one(api):
    items = ok(api.as_(BOSS).get(URL))["items"]
    event(api, type="click", link="tiktok")
    event(api, type="click", link="facebook")
    put(api, [items[0], {**items[1], "title": "Page FB", "active": False}], 0)
    by_id = {x["id"]: x for x in stats(api)["links"]}
    assert (by_id["facebook"]["title"], by_id["facebook"]["clicks"], by_id["facebook"]["state"]) == ("Page FB", 1, "hidden")
    assert (by_id["tiktok"]["title"], by_id["tiktok"]["clicks"], by_id["tiktok"]["state"]) == ("TikTok", 1, "deleted")


def test_periods(api, monkeypatch):
    monkeypatch.setattr(dl, "today", lambda: "2026-12-31")
    event(api)
    monkeypatch.setattr(dl, "today", lambda: "2027-01-01")
    event(api)
    s = stats(api, "2026-12-30", "2026-12-31")
    assert s["views"] == 1 and [x["views"] for x in s["series"]] == [0, 1]
    s = stats(api, "2026-01-01", "2027-01-31")
    assert s["views"] == 2 and len(s["series"]) == 13 and s["series"][-1] == {"date": "2027-01", "views": 1, "clicks": 0}
    for start, end, code in (("2027-01-02", "2027-01-01", 400), ("2027-02-31", "2027-03-01", 400), ("x", "2027-03-01", 422), ("2020-01-01", "2027-01-01", 400)):
        ok(api.get(f"{URL}/stats", params={"start": start, "end": end}), code)


def test_invented_sources_are_capped(api, monkeypatch):
    monkeypatch.setattr(dl, "MAX_SOURCES", 3)
    for n in range(6):
        event(api, source=f"s{n}")
    event(api, source="qr")
    assert {x["source"]: x["views"] for x in stats(api)["sources"]} == {"s0": 1, "s1": 1, "s2": 1, "autre": 3, "qr": 1}


def test_limit_per_address(api, monkeypatch):
    monkeypatch.setattr(dl, "EVENTS_PER_MINUTE", 2)
    monkeypatch.setattr(server.rate_limit, "WINDOW", 86400)
    for code in (204, 204, 429):
        event(api, ip="9.9.9.9", code=code)
    event(api, ip="8.8.8.8")
