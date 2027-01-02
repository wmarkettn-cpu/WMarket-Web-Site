# Which role opens which back-office route, and who receives purchase prices.
import re

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

try:
    from backend import server, users_admin as ua
except ModuleNotFoundError:
    import server
    import users_admin as ua

GRANTED = 418  # answered instead of running the route, once its permission is granted
STAFF_ONLY = {"/api/users", "/api/v1/whatsapp"}
PUBLIC = {"/api/v1/whatsapp/webhook"}


def back_office():
    for r in server.app.routes:
        path = getattr(r, "path", "")
        if "/admin/" in path or path.startswith(tuple(STAFF_ONLY)) and path not in PUBLIC:
            for method in r.methods - {"HEAD", "OPTIONS"}:
                yield method, path


@pytest.fixture
def ask(monkeypatch):
    async def granted(_member):
        raise HTTPException(status_code=GRANTED)
    monkeypatch.setattr(server, "staff_guard", granted)
    async def free(*_):
        return None
    monkeypatch.setattr(server.rate_limit, "enforce", free)
    who = {}
    server.app.dependency_overrides[server.current_member] = lambda: who
    client = TestClient(server.app)  # no « with »: the startup tasks do not run

    def call(role, method, path):
        who.clear()
        who.update(user_id="x", email="x@x.tn", role=role)
        return client.request(method, re.sub(r"\{[^}]+\}", "x", path)).status_code
    yield call
    server.app.dependency_overrides.clear()


def allowed(ask, role):
    return {f"{m} {p}" for m, p in back_office() if ask(role, m, p) == GRANTED}


def test_every_route_is_closed_to_clients_and_open_to_the_super_admin(ask):
    routes = {f"{m} {p}" for m, p in back_office()}
    assert len(routes) > 90
    assert allowed(ask, "member") == set() and allowed(ask, "inconnu") == set()
    assert allowed(ask, "superadmin") == routes


def test_admin_keeps_everything_but_the_super_admin_routes(ask):
    closed = {f"{m} {p}" for m, p in back_office()} - allowed(ask, "admin")
    known = ("settings", "config", "/ai/", "/notifications/", "/api/admin/links", "audit", "delete-preview", "DELETE /api/admin/orders", "DELETE /api/admin/preorders/{preorder_id}", "DELETE /api/admin/credits/{credit_id}", "DELETE /api/v1/whatsapp",
             "whatsapp/sync", "whatsapp/connect", "POST /api/v1/whatsapp/templates", "expenses/{expense_id}/decision")
    assert [r for r in closed if not any(w in r for w in known)] == []


@pytest.mark.parametrize("role, prefixes", [
    ("preparateur", ("/api/admin/orders", "/api/admin/preorders", "/api/admin/ship", "/api/admin/pickups", "/api/admin/carriers", "/api/admin/stock")),
    ("service_client", ("/api/admin/orders", "/api/admin/preorders", "/api/admin/whatsapp", "/api/v1/whatsapp", "/api/v1/admin/reviews", "/api/admin/loyalty")),
])
def test_employees_only_open_their_own_routes(ask, role, prefixes):
    common = {"POST /api/v1/whatsapp/orders/{order_id}/notify", "GET /api/admin/stats", "GET /api/admin/products", "GET /api/admin/products/stats", "GET /api/admin/products/{product_id}"}
    mine = allowed(ask, role)
    assert common <= mine
    assert all(r.split(" ")[1].startswith(prefixes) for r in mine - common), mine
    assert not [r for r in mine if "/finance" in r or "purchase" in r or "/promos" in r or r.startswith("DELETE")]


def test_details_of_the_two_roles(ask):
    prep, service = allowed(ask, "preparateur"), allowed(ask, "service_client")
    returns = "POST /api/admin/orders/{order_id}/returns"
    assert returns in prep and returns not in service
    assert not [r for r in service if "shipment" in r] and not [r for r in prep if "conversations" in r or "loyalty" in r]
    assert not [r for r in service if "loyalty" in r and not r.startswith("GET")]


def test_purchase_data_needs_finance_view():
    p = server.admin_view({"id": "p", "price": 100, "purchase_price": 60, "purchase_qty": 3, "purchase_order_id": "o"})
    p["purchase_order_ref"] = "BC-1"
    assert server.staff_view(p, {"role": "admin"})["purchase_price"] == 60
    for role in ("preparateur", "service_client", "member"):
        assert not [k for k in server.staff_view(p, {"role": role}) if k.startswith("purchase")]


def test_who_edits_products_sees_their_cost():
    # Otherwise saving the form would erase a purchase price its author never received
    assert all("finance.view" in perms for perms in ua.PERMISSIONS.values() if "products.manage" in perms)


def test_employees_are_staff():
    boss, admin = {"user_id": "s", "role": "superadmin"}, {"user_id": "a", "role": "admin"}
    for role in ("preparateur", "service_client"):
        assert ua.is_staff({"role": role})
        ua.check_role_change(boss, {"user_id": "c", "role": "member"}, role, 1)
        with pytest.raises(HTTPException):  # an admin does not manage the team
            ua.check_block(admin, {"user_id": "e", "role": role}, True, 1)
