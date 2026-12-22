# Espace client business rules (no database needed): addresses, wishlist availability, client order view
import pytest
from fastapi import HTTPException
from pydantic import ValidationError

try:
    from backend import server, notify
except ModuleNotFoundError:
    import server
    import notify

ADDR = {"full_name": "Sami Ben Ali", "phone": "+216 20 000 000", "gouvernorat": "Ariana", "delegation": "La Soukra",
        "locality": "Chotrana", "postal_code": "2036", "address": "12 rue des Jasmins"}
PRODUCT = {"id": "1234abcd-0000-0000-0000-000000000000", "name": "Montre", "category": "electronique",
           "price": 100.0, "stock": 5, "images": ["a.jpg"], "created_at": "2026-01-01T00:00:00+00:00"}
ENTRY = {"product_id": PRODUCT["id"], "added_at": "2026-12-01T00:00:00+00:00", "name": "Montre (saved)", "image": "old.jpg"}


def test_address_fields_trimmed_and_default_flag_dropped():
    d = server.address_fields(server.AddressIn(**{**ADDR, "address": "  12 rue des Jasmins ", "is_default": True}))
    assert d["address"] == "12 rue des Jasmins" and "is_default" not in d


def test_address_unknown_gouvernorat():
    with pytest.raises(HTTPException) as e:
        server.address_fields(server.AddressIn(**{**ADDR, "gouvernorat": "Paris"}))
    assert e.value.status_code == 400


@pytest.mark.parametrize("field,value", [("postal_code", "123"), ("postal_code", "20a6"), ("phone", "12"),
                                         ("delegation", ""), ("locality", ""), ("address", "x")])
def test_address_required_fields(field, value):
    with pytest.raises(ValidationError):
        server.AddressIn(**{**ADDR, field: value})


def test_addresses_default_first():
    docs = [{"id": "a", "created_at": "1"}, {"id": "b", "created_at": "2", "is_default": True}, {"id": "c", "created_at": "0"}]
    assert [a["id"] for a in server.sort_addresses(docs)] == ["b", "c", "a"]


def test_wishlist_active_product():
    e = server.wishlist_entry(ENTRY, PRODUCT)
    assert e["available"] and e["in_stock"] and e["name"] == "Montre" and e["product"]["price"] == 100


@pytest.mark.parametrize("product", [
    {**PRODUCT, "status": "inactive"},
    {**PRODUCT, "status": "archived"},
    {**PRODUCT, "is_deleted": True},
    None,  # deleted from the database
])
def test_wishlist_never_shows_unavailable_as_available(product):
    e = server.wishlist_entry(ENTRY, product)
    assert not e["available"] and not e["in_stock"] and e["product"] is None
    assert e["name"]  # still listed, with a name, so the client can remove it


def test_wishlist_out_of_stock_still_available_product():
    e = server.wishlist_entry(ENTRY, {**PRODUCT, "stock": 0})
    assert e["available"] and not e["in_stock"]


def test_client_view_hides_internal_fields_and_admin_email():
    order = {"id": "o1", "number": "WM-1", "created_at": "t0", "items": [], "admin_note": "secret",
             "notifications": [{}], "stock_taken": True, "_id": "x",
             "history": [{"status": "en_attente", "at": "t0", "by": "client"},
                         {"status": "confirmee", "at": "t1", "by": "boss@wmarket.tn"}]}
    v = server.client_view(order)
    assert not {"admin_note", "notifications", "stock_taken", "_id"} & v.keys()
    assert [h["by"] for h in v["history"]] == ["client", "wmarket"]
    assert v["delivery"] is None


def test_client_view_history_for_old_orders():
    v = server.client_view({"id": "o1", "created_at": "t0", "items": []})
    assert v["history"] == [{"status": "en_attente", "at": "t0", "by": "client"}]


def test_delivery_tracking_url_must_be_http():
    with pytest.raises(ValidationError):
        server.DeliveryIn(tracking_url="javascript:alert(1)")
    assert server.DeliveryIn(tracking_url="https://track.example/123").tracking_url


def test_customer_postal_code_optional_but_valid():
    base = {"full_name": "Sami", "phone": "20000000", "city": "Tunis", "address": "12 rue X"}
    assert server.CustomerIn(**base).postal_code == ""
    with pytest.raises(ValidationError):
        server.CustomerIn(**base, postal_code="12")


def test_address_line():
    assert notify.address_line({"address": "12 rue X", "city": "Tunis"}) == "12 rue X, Tunis"
    full = {"address": "12 rue X", "city": "Ariana", "delegation": "La Soukra", "locality": "Chotrana", "postal_code": "2036"}
    assert notify.address_line(full) == "12 rue X, 2036 Chotrana, La Soukra, Ariana"
