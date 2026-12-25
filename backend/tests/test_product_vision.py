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


def test_without_a_key_the_admin_is_told(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(pv.VisionError) as e:
        asyncio.run(pv.analyze([(b"abc", "image/png")], CATS, {}))
    assert e.value.status == 503 and "ANTHROPIC_API_KEY" in e.value.message
