# Back-office user management rules (no database needed): roles, permissions, who may act on whom
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException

try:
    from backend import users_admin as ua, server
except ModuleNotFoundError:
    import users_admin as ua
    import server

SUPER = {"user_id": "s1", "role": "superadmin", "email": "boss@wmarket.tn"}
SUPER2 = {"user_id": "s2", "role": "superadmin"}
ADMIN = {"user_id": "a1", "role": "admin"}
ADMIN2 = {"user_id": "a2", "role": "admin"}
CLIENT = {"user_id": "c1", "role": "member"}
ENV = {"env": {"$in": ["preview", None]}}


def status_of(fn, *args):
    with pytest.raises(HTTPException) as e:
        fn(*args)
    return e.value.status_code


def test_superadmin_has_every_admin_permission_and_more():
    s, a = set(ua.permissions_for("superadmin")), set(ua.permissions_for("admin"))
    assert a < s
    assert {"users.manage_staff", "users.audit", "settings.manage", "loyalty.settings", "carrier.config"} <= s - a
    assert ua.permissions_for("member") == []


def test_unknown_role_is_a_client():
    assert ua.effective_role("owner") == "member" and ua.effective_role(None) == "member"
    assert ua.permissions_for("owner") == []


def test_only_superadmin_assigns_roles():
    assert ua.assignable_roles(SUPER) == ["superadmin", "admin", "preparateur", "service_client", "member"]
    assert ua.assignable_roles(ADMIN) == [] and ua.assignable_roles(CLIENT) == []


def test_admin_manages_clients_but_not_staff():
    ua.check_can_act(ADMIN, CLIENT)
    assert status_of(ua.check_can_act, ADMIN, ADMIN2) == 403
    assert status_of(ua.check_can_act, ADMIN, SUPER) == 403
    ua.check_can_act(SUPER, ADMIN)
    ua.check_can_act(SUPER, SUPER2)


def test_nobody_acts_on_own_account():
    assert status_of(ua.check_can_act, SUPER, SUPER) == 400
    assert status_of(ua.check_role_change, SUPER, SUPER, "member", 5) == 400


def test_admin_cannot_promote_client():
    assert status_of(ua.check_role_change, ADMIN, CLIENT, "admin", 1) == 403
    assert status_of(ua.check_role_change, ADMIN, CLIENT, "superadmin", 1) == 403


def test_superadmin_promotes_and_demotes():
    ua.check_role_change(SUPER, CLIENT, "admin", 1)
    ua.check_role_change(SUPER, ADMIN, "superadmin", 1)
    ua.check_role_change(SUPER, SUPER2, "admin", 2)


def test_keep_one_active_superadmin():
    assert status_of(ua.check_role_change, SUPER, SUPER2, "admin", 1) == 409
    assert status_of(ua.check_block, SUPER, SUPER2, True, 1) == 409
    ua.check_block(SUPER, SUPER2, True, 2)


def test_unknown_role_refused():
    assert status_of(ua.check_role_change, SUPER, CLIENT, "owner", 1) == 400


def test_admin_cannot_block_staff():
    ua.check_block(ADMIN, CLIENT, True, 1)
    assert status_of(ua.check_block, ADMIN, ADMIN2, True, 1) == 403


def test_user_filter():
    assert ua.user_filter(ENV) == ENV
    f = ua.user_filter(ENV, q="a.b", role="member", status="blocked")
    parts = f["$and"]
    assert {"role": {"$nin": ["superadmin", "admin", "preparateur", "service_client"]}} in parts and {"blocked": True} in parts
    assert parts[-1]["$or"][0]["email"]["$regex"] == r"a\.b"  # escaped, no regex injection
    assert {"role": {"$in": ["superadmin", "admin", "preparateur", "service_client"]}} in ua.user_filter(ENV, role="staff")["$and"]


def test_sort_rows():
    rows = [ua.row({"user_id": "x", "name": "Zed", "created_at": "2026-01-01"}, {"orders": 1, "spent": 50}),
            ua.row({"user_id": "y", "name": "amy", "created_at": "2026-02-01"}, {"orders": 3, "spent": 10}),
            ua.row({"user_id": "z", "name": "Bob", "created_at": "2025-12-01"})]
    assert [r["user_id"] for r in ua.sort_rows(rows, "new")] == ["y", "x", "z"]
    assert [r["user_id"] for r in ua.sort_rows(rows, "old")] == ["z", "x", "y"]
    assert [r["user_id"] for r in ua.sort_rows(rows, "name")] == ["y", "z", "x"]
    assert [r["user_id"] for r in ua.sort_rows(rows, "spent")] == ["x", "y", "z"]
    assert [r["user_id"] for r in ua.sort_rows(rows, "orders")] == ["y", "x", "z"]
    assert ua.sort_rows(rows, "bogus") == ua.sort_rows(rows, "new")


def test_row_defaults():
    r = ua.row({"user_id": "x", "role": "admin", "admin_note": "  "})
    assert r["orders"] == 0 and r["spent"] == 0 and not r["blocked"] and not r["has_note"] and r["role"] == "admin"


def test_seen_due():
    now = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)
    assert ua.seen_due({}, now)
    assert not ua.seen_due({"last_seen_at": (now - timedelta(minutes=2)).isoformat()}, now)
    assert ua.seen_due({"last_seen_at": (now - timedelta(minutes=11)).isoformat()}, now)
    assert ua.seen_due({"last_seen_at": "garbage"}, now)


def clerk(*emails, verified=True):
    return {"email_addresses": [{"email_address": e, "verification": {"status": "verified" if verified else "unverified"}}
                                for e in emails]}


def test_bootstrap_role(monkeypatch):
    monkeypatch.setenv("ADMIN_EMAIL", "owner@wmarket.tn, staff@wmarket.tn")
    monkeypatch.delenv("SUPERADMIN_EMAIL", raising=False)
    assert server.bootstrap_role(clerk("Owner@WMarket.tn")) == "superadmin"  # defaults to ADMIN_EMAIL
    monkeypatch.setenv("SUPERADMIN_EMAIL", "owner@wmarket.tn")
    assert server.bootstrap_role(clerk("owner@wmarket.tn")) == "superadmin"
    assert server.bootstrap_role(clerk("staff@wmarket.tn")) == "admin"
    assert server.bootstrap_role(clerk("owner@wmarket.tn", verified=False)) == "member"
    assert server.bootstrap_role(clerk("someone@gmail.com")) == "member"


def test_user_rights():
    assert server.user_rights(SUPER, ADMIN) == {"roles": ua.ROLES, "block": True, "note": True, "self": False}
    assert server.user_rights(ADMIN, CLIENT) == {"roles": [], "block": True, "note": True, "self": False}
    assert server.user_rights(ADMIN, SUPER)["block"] is False
    assert server.user_rights(SUPER, SUPER)["self"] is True


# ---------- Endpoints, on a small in-memory MongoDB stand-in ----------
import asyncio
import re as _re


def _match(doc, flt):
    for k, cond in flt.items():
        if k == "$and":
            if not all(_match(doc, c) for c in cond):
                return False
            continue
        if k == "$or":
            if not any(_match(doc, c) for c in cond):
                return False
            continue
        v = doc
        for part in k.split("."):  # dotted paths such as customer.full_name
            v = v.get(part) if isinstance(v, dict) else None
        if isinstance(cond, dict):
            for op, arg in cond.items():
                ok = {"$in": lambda: v in arg, "$nin": lambda: v not in arg, "$ne": lambda: v != arg,
                      "$gte": lambda: v is not None and v >= arg,
                      "$regex": lambda: v is not None and _re.search(arg, str(v), _re.I) is not None,
                      "$options": lambda: True}[op]()
                if not ok:
                    return False
        elif v != cond:
            return False
    return True


class Cursor:
    def __init__(self, docs):
        self.docs = docs

    def sort(self, key, direction=1):
        self.docs.sort(key=lambda d: d.get(key) or "", reverse=direction == -1)
        return self

    def skip(self, n):
        self.docs = self.docs[n:]
        return self

    def limit(self, n):
        self.docs = self.docs[:n]
        return self

    async def to_list(self, n):
        return [dict(d) for d in self.docs[:n]]


class Agg:
    def __init__(self, docs):
        self.docs = docs

    def __aiter__(self):
        async def gen():
            for d in self.docs:
                yield d
        return gen()


def _val(doc, expr):
    if isinstance(expr, str) and expr.startswith("$"):
        return doc.get(expr[1:])
    if isinstance(expr, dict) and "$cond" in expr:
        test, yes, no = expr["$cond"]
        (op, (a, b)), = test.items()
        hit = (_val(doc, a) == b) if op == "$eq" else (_val(doc, a) != b)
        return _val(doc, yes if hit else no)
    return expr


class Coll:
    def __init__(self):
        self.docs = []

    def find(self, flt=None, projection=None):
        return Cursor([d for d in self.docs if _match(d, flt or {})])

    async def find_one(self, flt, projection=None):
        return next((dict(d) for d in self.docs if _match(d, flt)), None)

    async def count_documents(self, flt):
        return sum(1 for d in self.docs if _match(d, flt))

    async def insert_one(self, doc):
        self.docs.append(dict(doc))

    async def update_one(self, flt, change, upsert=False):
        for d in self.docs:
            if _match(d, flt):
                d.update(change.get("$set", {}))
                for k in change.get("$unset", {}):
                    d.pop(k, None)
                return

    def aggregate(self, pipeline):
        docs = [d for d in self.docs if _match(d, pipeline[0]["$match"])]
        spec = pipeline[1]["$group"]
        groups = {}
        for d in docs:
            g = groups.setdefault(_val(d, spec["_id"]), {"_id": _val(d, spec["_id"])})
            for name, acc in spec.items():
                if name == "_id":
                    continue
                (op, expr), = acc.items()
                x = _val(d, expr)
                g[name] = g.get(name, 0) + x if op == "$sum" else max(g.get(name) or "", x or "")
        return Agg(list(groups.values()))


class DB:
    def __getattr__(self, name):
        coll = Coll()
        setattr(self, name, coll)
        return coll


def test_user_management_through_the_api(monkeypatch):
    from fastapi.testclient import TestClient
    db = DB()
    for u in ({**SUPER, "env": "preview", "created_at": "2026-01-01"}, {**SUPER2, "email": "s2@x.tn", "created_at": "2026-02-01"},
              {**ADMIN, "email": "a1@x.tn", "created_at": "2026-03-01"}, {**CLIENT, "email": "sami@x.tn", "name": "Sami", "created_at": "2026-04-01"}):
        asyncio.run(db.users.insert_one(u))
    for i, (status, total) in enumerate([("livree", 100.0), ("annulee", 50.0), ("en_attente", 20.0)]):
        asyncio.run(db.orders.insert_one({"id": f"o{i}", "number": f"WM-{i}", "user_id": "c1", "status": status,
                                          "total": total, "created_at": f"2026-05-0{i + 1}", "items": [{"qty": 2}]}))
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server, "ENV", "preview")
    actor = {"who": SUPER}
    server.app.dependency_overrides[server.current_member] = lambda: {**actor["who"], "env": "preview"}
    try:
        api = TestClient(server.app)
        data = api.get("/api/users", params={"sort": "spent"}).json()
        assert data["summary"]["by_role"] == {"superadmin": 2, "admin": 1, "preparateur": 0, "service_client": 0, "member": 1} and data["total"] == 4
        sami = data["users"][0]
        assert sami["user_id"] == "c1" and sami["orders"] == 3 and sami["spent"] == 120 and sami["cancelled"] == 1
        assert api.get("/api/users", params={"q": "sami", "role": "member"}).json()["total"] == 1

        # super admin promotes the client to admin, then back: both logged
        assert api.patch("/api/users/c1/role", json={"role": "admin"}).status_code == 200
        assert api.patch("/api/users/c1/role", json={"role": "member"}).status_code == 200
        assert api.patch("/api/users/s1/role", json={"role": "member"}).status_code == 400  # own account

        # an admin: no roles, may suspend a client (reason required), not a staff account
        actor["who"] = ADMIN
        assert api.patch("/api/users/c1/role", json={"role": "admin"}).status_code == 403
        assert api.patch("/api/users/c1/block", json={"blocked": True}).status_code == 400
        d = api.patch("/api/users/c1/block", json={"blocked": True, "reason": "Fraude"}).json()
        assert d["blocked"] and d["blocked_reason"] == "Fraude" and d["can"]["roles"] == []
        assert api.patch("/api/users/s2/block", json={"blocked": True, "reason": "Test"}).status_code == 403
        assert api.patch("/api/users/c1/note", json={"note": "Appeler avant livraison"}).json()["admin_note"]
        assert api.get("/api/admin/audit").status_code == 403
        assert api.put("/api/admin/loyalty/settings", json={"tiers": []}).status_code == 403
        assert api.put("/api/admin/settings", json={"theme": "x"}).status_code == 403

        d = api.get("/api/users/c1").json()
        assert [h["action"] for h in d["history"]] == ["user.note", "user.block", "user.role", "user.role"]
        assert d["recent_orders"][0]["number"] == "WM-2" and d["recent_orders"][0]["items"] == 2

        actor["who"] = SUPER
        log = api.get("/api/admin/audit").json()
        assert log["total"] == 4 and log["items"][0]["actor_id"] == "a1"
        assert not api.patch("/api/users/c1/block", json={"blocked": False}).json()["blocked"]
        assert api.patch("/api/users/s2/role", json={"role": "admin"}).status_code == 200
        assert api.get("/api/users", params={"role": "superadmin"}).json()["total"] == 1
    finally:
        server.app.dependency_overrides.clear()


def test_suspended_account_is_refused(monkeypatch):
    from fastapi.testclient import TestClient
    db = DB()
    monkeypatch.setattr(server, "db", db)
    server.app.dependency_overrides[server.load_member] = lambda: {**CLIENT, "blocked": True, "blocked_reason": "Fraude"}
    try:
        api = TestClient(server.app)
        me = api.get("/api/me").json()
        assert me["blocked"] and me["blocked_reason"] == "Fraude" and me["permissions"] == []
        r = api.get("/api/orders/me")
        assert r.status_code == 403 and "suspendu" in r.json()["detail"]
    finally:
        server.app.dependency_overrides.clear()
