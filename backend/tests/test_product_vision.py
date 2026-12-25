# Product form filled from photos: request sent to the AI, checks on its answer (no network, no server)
import asyncio
import json
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import product_vision as pv  # noqa: E402

CATS = [{"slug": "mode", "name": "Mode & Accessoires"}, {"slug": "beaute", "name": "Beauté & Parfums"}]
SLUGS = ["mode", "beaute"]
GOOD = {"is_product": True, "name": " Montre Casio F-91W ", "name_ar": "ساعة Casio F-91W", "brand": "Casio", "category": "mode",
        "subcategory": "Montres", "gender": "unisexe", "description": "Montre digitale", "description_ar": "ساعة رقمية",
        "options": ["Noir", "Noir", " ", "42,5"], "price": 89.5, "confidence": "haute", "to_check": ""}


def answer(stop="end_turn", raw=None, **over):
    text = json.dumps({**GOOD, **over}) if raw is None else raw
    return NS(stop_reason=stop, content=[NS(type="thinking"), NS(type="text", text=text)])


def test_request_carries_photos_and_shop_categories():
    r = pv.build_request([(b"abc", "image/png")], CATS, {"mode": ["Montres"]})
    image, text = r["messages"][0]["content"]
    assert image["source"] == {"type": "base64", "media_type": "image/png", "data": "YWJj"}
    assert "Montres" in text["text"]
    schema = r["output_config"]["format"]["schema"]
    assert schema["properties"]["category"]["enum"] == SLUGS
    assert set(schema["required"]) == set(pv.Proposal.model_fields)
    g = pv.build_gemini_request([(b"abc", "image/png")], CATS, {"mode": ["Montres"]})
    assert g["input"][0] == {"type": "image", "mime_type": "image/png", "data": "YWJj"} and "Montres" in g["input"][1]["text"]
    assert g["response_format"]["schema"] == schema and g["store"] is False


def test_good_answer_is_cleaned():
    p = pv.read_response(answer(), SLUGS)
    assert p["name"] == "Montre Casio F-91W" and p["price"] == 89.5 and "is_product" not in p
    assert p["options"] == ["Noir", "42.5"]  # the form separates options with commas


def test_values_out_of_bounds_are_dropped_or_cut():
    p = pv.read_response(answer(name="x" * 500, category="maison", price=0), SLUGS)
    assert len(p["name"]) == 200 and p["category"] == "" and p["price"] is None


@pytest.mark.parametrize("response,status", [
    (answer("refusal"), 422), (answer("max_tokens", raw='{"name": "Mon'), 502), (answer("schema_enforcement_failed"), 502),
    (answer(raw="not json"), 502), (NS(stop_reason="end_turn", content=[]), 502),
    (answer(is_product=False), 422), (answer(name=" "), 422)])
def test_unusable_answers_become_clear_errors(response, status):
    with pytest.raises(pv.VisionError) as e:
        pv.read_response(response, SLUGS)
    assert e.value.status == status


@pytest.mark.parametrize("provider,key", [("gemini", "GEMINI_API_KEY"), ("claude", "ANTHROPIC_API_KEY")])
def test_without_a_key_the_admin_is_told(monkeypatch, provider, key):
    monkeypatch.delenv(key, raising=False)
    with pytest.raises(pv.VisionError) as e:
        asyncio.run(pv.analyze([(b"abc", "image/png")], CATS, {}, provider))
    assert e.value.status == 503 and key in e.value.message


def test_service_choice(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    assert pv.active_provider(None) == "claude" and pv.active_provider("gemini") == "gemini"
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    assert pv.active_provider(None) == "gemini" and pv.active_provider("claude") == "claude"


def gemini(monkeypatch, *replies):
    """Plays the given (status, body) replies; returns the number of calls made so far."""
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    calls = []

    def post(url, **kw):
        status, body = replies[len(calls)]
        calls.append(kw)
        return NS(status_code=status, ok=status < 400, json=lambda: body)
    monkeypatch.setattr(pv.requests, "post", post)
    return calls


def gemini_answer(status="completed", **over):
    return {"status": status, "steps": [{"type": "thought", "signature": "s"}, {"type": "model_output", "content": [
        {"type": "text", "text": json.dumps({**GOOD, **over})}]}]}


def ask(provider="gemini"):
    return asyncio.run(pv.analyze([(b"abc", "image/png")], CATS, {}, provider))


def test_gemini_answer_is_read_after_one_retry(monkeypatch):
    calls = gemini(monkeypatch, (503, {}), (200, gemini_answer(gender="aucun")))
    p = ask()
    assert p["name"] == "Montre Casio F-91W" and p["gender"] == "" and len(calls) == 2


@pytest.mark.parametrize("reply,status,word", [
    ((401, {"error": {"code": "authentication", "message": "bad"}}), 503, "refusée"),
    ((400, {"error": {"code": "invalid_request", "message": "API key not valid"}}), 503, "refusée"),
    ((400, [{"error": {"code": 400, "message": "API key not valid. Please pass a valid API key."}}]), 503, "refusée"),
    ((429, [{"error": {"code": 429, "message": "", "details": [{"quotaId": "GenerateRequestsPerDayPerProject"}]}}]), 503, "demain"),
    ((429, {"error": {"code": "quota_exceeded", "message": ""}}), 503, "demain"),
    ((429, {"error": {"code": "rate_limit_exceeded", "message": ""}}), 503, "minute"),
    ((400, []), 502, "échoué"), ((200, gemini_answer("incomplete")), 502, "inutilisable"), ((200, {"status": "failed"}), 502, "inutilisable")])
def test_gemini_failures_are_explained(monkeypatch, reply, status, word):
    gemini(monkeypatch, reply)
    with pytest.raises(pv.VisionError) as e:
        ask()
    assert e.value.status == status and word in e.value.message


def test_check_accepts_a_picture_without_product(monkeypatch):
    gemini(monkeypatch, (200, gemini_answer(is_product=False)), (401, {}))
    asyncio.run(pv.check("gemini", CATS))
    with pytest.raises(pv.VisionError):
        asyncio.run(pv.check("gemini", CATS))
