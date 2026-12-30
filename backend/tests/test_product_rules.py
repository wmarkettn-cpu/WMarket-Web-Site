# Catalogue business rules (no database needed): promotion, status, legacy data, validation
import pytest
from fastapi import HTTPException
from pydantic import ValidationError

try:
    from backend import server
except ModuleNotFoundError:
    import server

BASE = {"id": "1234abcd-0000-0000-0000-000000000000", "name": "Montre", "category": "electronique",
        "price": 100.0, "stock": 5, "created_at": "2026-01-01T00:00:00+00:00"}


def fields(**kw):
    return server.product_fields(server.ProductIn(**{"name": "Montre", "category": "electronique", "price": 100, **kw}))


def test_promo_must_be_below_normal_price():
    with pytest.raises(HTTPException) as e:
        fields(promo_price=100)
    assert e.value.status_code == 400
    assert fields(promo_price=80)["promo_price"] == 80


def test_promo_period_order():
    with pytest.raises(HTTPException):
        fields(promo_price=80, promo_start="2026-05-10", promo_end="2026-05-01")
    assert fields(promo_price=80, promo_start="2026-05-01", promo_end="2026-05-01")["promo_end"] == "2026-05-01"


def test_dates_dropped_without_promo():
    f = fields(promo_start="2026-05-01", promo_end="2026-05-10")
    assert f["promo_start"] is None and f["promo_end"] is None


def test_negative_stock_rejected():
    with pytest.raises(ValidationError):
        fields(stock=-1)


def test_archived_status_not_settable_from_form():
    with pytest.raises(ValidationError):
        fields(status="archived")


def test_unknown_category():
    with pytest.raises(HTTPException):
        fields(category="zzz")


def test_legacy_old_price_becomes_promotion():
    f = fields(price=80, old_price=100)
    assert (f["price"], f["promo_price"]) == (100, 80) and "old_price" not in f


@pytest.mark.parametrize("start,end,today,active", [
    (None, None, "2026-06-01", True),
    ("2026-06-01", "2026-06-30", "2026-06-01", True),   # first day included
    ("2026-06-01", "2026-06-30", "2026-06-30", True),   # last day included
    ("2026-06-01", "2026-06-30", "2026-05-31", False),
    ("2026-06-01", "2026-06-30", "2026-07-01", False),
])
def test_promo_period(start, end, today, active):
    p = {**BASE, "promo_price": 80.0, "promo_start": start, "promo_end": end}
    assert server.promo_is_active(p, today) is active


def test_public_view_prices(monkeypatch):
    monkeypatch.setattr(server, "today_tn", lambda: "2026-06-15")
    p = server.public_view({**BASE, "promo_price": 80.0, "promo_end": "2026-06-30", "status": "active"})
    assert (p["price"], p["old_price"], p["promo_end"], p["available"]) == (80.0, 100.0, "2026-06-30", True)
    expired = server.public_view({**BASE, "promo_price": 80.0, "promo_end": "2026-06-01"})
    assert (expired["price"], expired["old_price"]) == (100.0, None)


def test_details_saved_and_shown_in_the_shop():
    f = fields(details="  Matière : cuir\nSemelle : gomme\n")
    assert f["details"] == "Matière : cuir\nSemelle : gomme"
    assert server.public_view({**BASE, **f})["details"] == f["details"]
    assert server.public_view(BASE)["details"] == "" and server.admin_view(BASE)["details"] == ""  # older products
    with pytest.raises(ValidationError):
        fields(details="x" * 5001)


def test_inactive_never_available():
    p = server.public_view({**BASE, "status": "inactive"})
    assert p["available"] is False and p["stock"] == 0


def test_legacy_documents():
    p = server.with_defaults({**BASE, "price": 80.0, "old_price": 100.0, "is_deleted": True})
    assert p["status"] == "archived" and (p["price"], p["promo_price"]) == (100.0, 80.0)
    assert p["sku"] == "P-1234ABCD" and p["updated_at"] == BASE["created_at"]


def test_admin_view_stock_flags():
    assert server.admin_view({**BASE, "stock": 2, "low_stock_threshold": 2})["low_stock"] is True
    assert server.admin_view({**BASE, "stock": 3, "low_stock_threshold": 2})["low_stock"] is False
    v = server.admin_view({**BASE, "stock": 0})
    assert v["out_of_stock"] is True and v["low_stock"] is False
