# « Commander depuis un lien » filled from the link: addresses refused, page read, AI answer checked (no network)
import asyncio
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import link_reader as lr  # noqa: E402

URL = "https://shop.example/p/runner?color=noir"
HTML = """<html><head><title>Runner | Shop</title><meta property="og:title" content="Runner - Shop">
<meta property="og:image" content="/i/1.jpg"><script>var x = "secret js";</script>
<script type="application/ld+json">{"@graph": [{"@type": "BreadcrumbList"}, {"@type": "Product", "name": "Basket Runner",
"offers": [{"price": "79.90", "priceCurrency": "EUR"}]}]}</script></head><body><h1>Basket</h1><p>Taille 42 &amp; 43</p></body></html>"""


def reading(**kw):
    return lr.Reading(**{"page_ok": True, "name": " Basket  Runner noire ", "option": "Noir", "choices": ["42", "43", "42", " "],
                         "price": 10, "currency": "usd", **kw})


def resolve(monkeypatch, *ips):
    monkeypatch.setattr(lr.socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", (ip, 443)) for ip in ips])


@pytest.mark.parametrize("ip", ["127.0.0.1", "10.0.0.5", "192.168.1.1", "172.16.0.1", "169.254.169.254", "100.64.0.1", "0.0.0.0", "224.0.0.1"])
def test_private_addresses_are_refused(monkeypatch, ip):
    resolve(monkeypatch, "93.184.216.34", ip)
    with pytest.raises(lr.LinkError, match="private"):
        lr.public_ip("x.tn", 443)


@pytest.mark.parametrize("url", ["ftp://x.tn/a", "file:///etc/passwd", "http://x.tn:8080/", "https://a:b@x.tn/", "https:///a", "http://x.tn:99999/", "http://[::1"])
def test_addresses_refused_before_any_connection(monkeypatch, url):
    monkeypatch.setattr(lr.socket, "getaddrinfo", lambda *a, **k: pytest.fail("resolved"))
    with pytest.raises(lr.LinkError):
        lr.open_once(url, 5)


class Answer:
    def __init__(self, status=200, body=b"", **headers):
        self.status, self.body, self.headers = status, body, {"Content-Type": "text/html", **headers}

    def stream(self, *_, **__):
        yield from (self.body[i:i + 65536] for i in range(0, len(self.body), 65536))

    def close(self):
        pass


def test_redirects_are_checked_again(monkeypatch):
    real, seen = lr.open_once, []

    def once(url, s):
        seen.append(url)
        return (Answer(), Answer(302, Location="http://169.254.169.254/latest")) if len(seen) == 1 else real(url, s)
    monkeypatch.setattr(lr, "open_once", once)
    with pytest.raises(lr.LinkError, match="private"):
        lr.fetch(URL)
    monkeypatch.setattr(lr, "open_once", lambda u, s: (Answer(), Answer(302, Location="/again")))
    with pytest.raises(lr.LinkError, match="redirects"):
        lr.fetch(URL)


def test_page_size_and_kind(monkeypatch):
    monkeypatch.setattr(lr, "open_once", lambda u, s: (Answer(), Answer(body=b"x" * 5_000_000)))
    assert len(lr.fetch(URL)[1]) == lr.MAX_BYTES
    for bad in (Answer(403), Answer(200, **{"Content-Type": "application/pdf"})):
        monkeypatch.setattr(lr, "open_once", lambda u, s, bad=bad: (Answer(), bad))
        with pytest.raises(lr.LinkError):
            lr.fetch(URL)


def test_page_is_described():
    p = lr.describe(URL, HTML)
    assert (p["name"], p["price"], p["currency"], p["image"]) == ("Basket Runner", 79.9, "EUR", "https://shop.example/i/1.jpg")
    assert "Taille 42 & 43" in p["text"] and "secret" not in p["text"]
    assert "Basket Runner" in lr.question(URL, p)
    odd = lr.describe(URL, '<script type="application/ld+json">{bad</script><script type="application/ld+json">{"@type":["Product"],"name":"A","offers":{"price":"1.299,00"},"image":{"url":"http://x/i.jpg"}}</script>')
    assert (odd["name"], odd["price"], odd["image"]) == ("A", None, "")


def test_result():
    page = lr.describe(URL, HTML)
    r = lr.result(page, reading())
    assert r["name"] == "Basket Runner noire" and r["choices"] == ["42", "43"] and (r["price"], r["currency"]) == (79.9, "EUR")  # the page's own price wins
    r = lr.result(page, reading(page_ok=False))  # robot check: nothing of the page is kept
    assert r["source"] == "link" and r["price"] is None and r["choices"] == [] and r["image"] == ""
    assert lr.result(page, None)["name"] == "Basket Runner"  # no AI
    assert lr.result({**page, "price": None}, reading(currency="?"))["price"] is None
    for nothing in ((None, None), (page, reading(name=" "))):
        with pytest.raises(lr.LinkError):
            lr.result(*nothing)


ANSWER = json.dumps(reading().model_dump())
SHAPES = {"gemini": {"steps": [{"type": "model_output", "content": [{"type": "text", "text": ANSWER}]}]},
          "grok": {"output": [{"type": "message", "content": [{"type": "output_text", "text": ANSWER}]}]},
          "groq": {"choices": [{"message": {"content": ANSWER}}]}, "openrouter": {"choices": [{"message": {"content": f"```json\n{ANSWER}\n```"}}]}}


@pytest.mark.parametrize("provider", SHAPES)
def test_each_service(monkeypatch, provider):
    sent = []
    monkeypatch.setattr(lr.ai, "call_gemini", lambda b: sent.append(b) or SHAPES["gemini"])
    monkeypatch.setattr(lr.ai, "call_bearer", lambda p, u, b: sent.append(b) or SHAPES[p])
    assert lr.ask(provider, "le lien").choices[0] == "42"
    assert "le lien" in json.dumps(sent[0], ensure_ascii=False)


def test_claude(monkeypatch):
    import anthropic
    from types import SimpleNamespace as NS
    sent = {}

    class Fake:
        def __init__(self, **_): self.messages = self
        def __enter__(self): return self
        def __exit__(self, *_): pass
        def create(self, **kw): sent.update(kw); return NS(stop_reason="end_turn", content=[NS(type="text", text=ANSWER)])
    monkeypatch.setattr(anthropic, "Anthropic", Fake)
    assert lr.ask("claude", "le lien").name and sent["output_config"]["format"]["schema"] == lr.SCHEMA


def test_ai_failure_falls_back_on_the_page(monkeypatch):
    def broken(*_):
        raise lr.ai.VisionError(503, "Clé refusée")
    monkeypatch.setattr(lr.ai, "has_key", lambda p: True)
    monkeypatch.setattr(lr, "ask", broken)
    monkeypatch.setattr(lr, "fetch", lambda u: (u, HTML))
    assert asyncio.run(lr.read(URL, "gemini"))["name"] == "Basket Runner"

    def closed(u):
        raise lr.LinkError("answer 403")
    monkeypatch.setattr(lr, "fetch", closed)
    with pytest.raises(lr.LinkError):
        asyncio.run(lr.read(URL, "gemini"))
    monkeypatch.setattr(lr, "ask", lambda p, t: reading(page_ok=False))
    assert asyncio.run(lr.read(URL, "gemini"))["source"] == "link"


PNG = (b"\x89PNG\r\n\x1a\nshot", "image/png")


@pytest.mark.parametrize("provider", SHAPES)
def test_a_screenshot_reaches_each_service(monkeypatch, provider):
    sent = []
    monkeypatch.setattr(lr.ai, "call_gemini", lambda b: sent.append(b) or SHAPES["gemini"])
    monkeypatch.setattr(lr.ai, "call_bearer", lambda p, u, b: sent.append(b) or SHAPES[p])
    lr.ask(provider, "la capture", PNG)
    body = json.dumps(sent[0], ensure_ascii=False)
    assert lr.base64.b64encode(PNG[0]).decode() in body and "capture d'écran" in body and "la capture" in body


def test_screenshot_reading(monkeypatch):
    monkeypatch.setattr(lr.ai, "has_key", lambda p: True)
    monkeypatch.setattr(lr, "ask", lambda p, t, shot: reading())
    r = asyncio.run(lr.read_shot(*PNG, "gemini"))
    assert (r["source"], r["name"], r["choices"], r["price"], r["currency"]) == ("shot", "Basket Runner noire", ["42", "43"], 10, "USD")

    def broken(*_):
        raise lr.ai.VisionError(503, "quota")
    for answer in (lambda *_: reading(page_ok=False), lambda *_: reading(name=""), broken):
        monkeypatch.setattr(lr, "ask", answer)
        with pytest.raises(lr.LinkError):
            asyncio.run(lr.read_shot(*PNG, "gemini"))
    monkeypatch.setattr(lr.ai, "has_key", lambda p: False)
    with pytest.raises(lr.LinkError, match="no AI"):
        asyncio.run(lr.read_shot(*PNG, "gemini"))
