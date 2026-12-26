# Back-office protection: uploads, session tokens, two-factor authentication, request limits, API docs
import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import Depends, FastAPI, HTTPException
from fastapi.testclient import TestClient

try:
    from backend import clerk_auth, rate_limit, server, users_admin
    from backend.tests.test_loyalty import Collection, run
except ModuleNotFoundError:
    import clerk_auth
    import rate_limit
    import server
    import users_admin
    from tests.test_loyalty import Collection, run

JPEG = b"\xff\xd8\xff\xe0\x00\x10JFIF" + b"\x00" * 32
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
WEBP = b"RIFF\x24\x00\x00\x00WEBPVP8 " + b"\x00" * 32
SVG = b'<svg xmlns="http://www.w3.org/2000/svg" onload="alert(document.cookie)"/>'
HTML = b"<!doctype html><script>fetch('/api/users')</script>"


# ---------- Uploads ----------
@pytest.mark.parametrize("data,ctype", [(JPEG, "image/jpeg"), (PNG, "image/png"), (WEBP, "image/webp"),
                                        (b"GIF89a" + b"\x00" * 16, "image/gif"),
                                        (b"\x00\x00\x00\x1cftypavif" + b"\x00" * 16, "image/avif")])
def test_real_images_are_recognised_by_their_bytes(data, ctype):
    assert server.sniff_image(data) == ctype


@pytest.mark.parametrize("data", [SVG, HTML, b"", b"%PDF-1.7", b"MZ\x90\x00"])
def test_anything_else_is_not_an_image(data):
    assert server.sniff_image(data) is None


def test_files_are_served_so_the_browser_never_runs_them():
    r = server.file_response(JPEG, "image/jpeg")
    assert r.media_type == "image/jpeg" and r.headers["x-content-type-options"] == "nosniff"
    assert "sandbox" in r.headers["content-security-policy"] and r.headers["content-disposition"] == "inline"
    # An SVG stored before this check (or any unexpected type) is downloaded, never displayed as a page
    old = server.file_response(SVG, "image/svg+xml")
    assert old.media_type == "application/octet-stream" and old.headers["content-disposition"] == "attachment"


class FakeFS:
    def __init__(self):
        self.saved = []

    async def upload_from_stream(self, path, data, metadata=None):
        self.saved.append((path, metadata))
        return "gridfs-id"


class SecDB:
    def __init__(self):
        self.files, self.admin_audit, self.users = Collection(), Collection(), Collection()


@pytest.fixture
def admin_api(monkeypatch):
    db, fs = SecDB(), FakeFS()
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server, "images_fs", lambda: fs)
    server.app.dependency_overrides[server.products_only] = lambda: {"user_id": "a1", "email": "boss@x.tn", "role": "admin"}
    server.app.dependency_overrides[server.sensitive_limit] = lambda: None
    try:
        yield TestClient(server.app), db, fs
    finally:
        server.app.dependency_overrides.clear()


def test_upload_trusts_the_bytes_not_the_name_or_the_declared_type(admin_api):
    api, db, fs = admin_api
    disguised = api.post("/api/admin/upload", files={"file": ("photo.png", SVG, "image/png")})
    assert disguised.status_code == 400 and not fs.saved
    ok = api.post("/api/admin/upload", files={"file": ("photo.svg", PNG, "image/svg+xml")})
    assert ok.status_code == 200 and ok.json()["url"].endswith(".png")
    assert fs.saved[0][1] == {"content_type": "image/png"} and db.files.docs[0]["content_type"] == "image/png"
    assert [e["action"] for e in db.admin_audit.docs] == ["file.upload"]


# ---------- Session tokens ----------
@pytest.fixture
def signer(monkeypatch):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    class Jwks:
        def get_signing_key_from_jwt(self, _token):
            return type("K", (), {"key": key.public_key()})()

    monkeypatch.setenv("CLERK_SECRET_KEY", "sk_test_x")
    monkeypatch.setattr(clerk_auth, "_jwks_client", lambda _secret: Jwks())

    def sign(**claims):
        now = int(time.time())
        return jwt.encode({"sub": "user_1", "iat": now, "exp": now + 60, **claims}, key, algorithm="RS256")
    return sign


def auth_app():
    app = FastAPI()

    @app.get("/who")
    def who(user: dict = Depends(clerk_auth.require_user)):
        return {"user_id": user["user_id"]}
    return TestClient(app)


def test_only_the_authorization_header_is_accepted_not_the_cookie(signer):
    api, token = auth_app(), signer()
    assert api.get("/who", headers={"Authorization": f"Bearer {token}"}).json() == {"user_id": "user_1"}
    assert api.get("/who", cookies={"__session": token}).status_code == 401


def test_token_from_another_site_is_refused(signer, monkeypatch):
    monkeypatch.setenv("CLERK_AUTHORIZED_PARTIES", "https://www.wmarket.tn, http://localhost:3000/")
    assert clerk_auth.verify_session_token(signer(azp="https://www.wmarket.tn"))["sub"] == "user_1"
    assert clerk_auth.verify_session_token(signer(azp="http://localhost:3000"))["sub"] == "user_1"
    with pytest.raises(HTTPException) as e:
        clerk_auth.verify_session_token(signer(azp="https://evil.example"))
    assert e.value.status_code == 401


def test_token_without_expiry_is_refused(signer):
    with pytest.raises(HTTPException):
        clerk_auth.verify_session_token(signer(exp=None))


# ---------- Request limits ----------
class Counters:
    """rate_limits stand-in: find_one_and_update with $inc and upsert."""

    def __init__(self, fail=False):
        self.docs, self.fail = {}, fail

    async def find_one_and_update(self, flt, update, upsert=False, projection=None, return_document=None):
        if self.fail:
            raise RuntimeError("database down")
        key = (flt["key"], flt["window"])
        self.docs[key] = self.docs.get(key, 0) + update["$inc"]["count"]
        return {"count": self.docs[key]}


class LimitDB:
    def __init__(self, fail=False):
        self.rate_limits = Counters(fail)


def test_limit_counts_per_key_and_window():
    db, t = LimitDB(), 1_000_040.0  # 20 s into the minute that starts at 1_000_020
    assert all(run(rate_limit.hit(db, "staff:a1", 3, now=t)) is None for _ in range(3))
    assert run(rate_limit.hit(db, "staff:a1", 3, now=t)) == 40  # seconds left in the minute
    assert run(rate_limit.hit(db, "staff:a2", 3, now=t)) is None  # another account has its own counter
    assert run(rate_limit.hit(db, "staff:a1", 3, now=t + 60)) is None  # next minute starts again


def test_limit_never_blocks_when_the_database_fails():
    assert run(rate_limit.hit(LimitDB(fail=True), "staff:a1", 0)) is None


def test_enforce_answers_429_with_retry_after():
    db = LimitDB()
    run(rate_limit.enforce(db, "k", 1))
    with pytest.raises(HTTPException) as e:
        run(rate_limit.enforce(db, "k", 1))
    assert e.value.status_code == 429 and int(e.value.headers["Retry-After"]) >= 1


def test_client_ip_is_read_from_the_proxy_headers():
    req = type("R", (), {"headers": {"x-forwarded-for": "41.226.1.2, 10.0.0.1"}, "client": None})()
    assert rate_limit.client_ip(req) == "41.226.1.2"


# ---------- Two-factor authentication for staff ----------
class StaffDB(LimitDB):
    def __init__(self):
        super().__init__()
        self.users, self.admin_audit = Collection(), Collection()


@pytest.fixture
def staff(monkeypatch):
    db, clerk = StaffDB(), {"two_factor_enabled": False, "calls": 0}
    monkeypatch.setattr(server, "db", db)

    def fake_clerk_user(_uid):
        clerk["calls"] += 1
        return {"two_factor_enabled": clerk["two_factor_enabled"]}
    monkeypatch.setattr(server, "_clerk_user", fake_clerk_user)
    db.users.docs.append({"user_id": "a1", "role": "admin"})
    return db, clerk


def test_mfa_not_required_by_default(staff, monkeypatch):
    monkeypatch.delenv("ADMIN_REQUIRE_MFA", raising=False)
    run(server.staff_guard({"user_id": "a1", "role": "admin"}))
    assert staff[1]["calls"] == 0


def test_staff_without_2fa_is_refused_then_let_in_once_enabled(staff, monkeypatch):
    db, clerk = staff
    monkeypatch.setenv("ADMIN_REQUIRE_MFA", "true")
    with pytest.raises(HTTPException) as e:
        run(server.staff_guard({"user_id": "a1", "role": "admin"}))
    assert e.value.status_code == 403 and "2FA" in e.value.detail
    assert db.users.docs[0]["mfa_enabled"] is False
    assert [a["action"] for a in db.admin_audit.docs] == ["auth.mfa_denied"]
    clerk["two_factor_enabled"] = True
    member = {**db.users.docs[0], "mfa_checked_at": "2000-01-01T00:00:00+00:00"}  # last check is old
    run(server.staff_guard(member))
    assert db.users.docs[0]["mfa_enabled"] is True
    calls = clerk["calls"]
    run(server.staff_guard(dict(db.users.docs[0])))  # checked a moment ago: Clerk is not asked again
    assert clerk["calls"] == calls


def test_me_tells_staff_that_2fa_is_missing(staff, monkeypatch):
    monkeypatch.setenv("ADMIN_REQUIRE_MFA", "1")
    assert run(server.mfa_status({"user_id": "a1", "role": "admin"})) == {"mfa_required": True, "mfa_enabled": False}
    assert run(server.mfa_status({"user_id": "c1", "role": "member"})) == {"mfa_required": False}


def test_sensitive_limit_is_for_staff_only(staff):
    with pytest.raises(HTTPException) as e:
        run(server.sensitive_limit({"user_id": "c1", "role": "member"}))
    assert e.value.status_code == 403
    run(server.sensitive_limit({"user_id": "a1", "role": "admin"}))


def test_new_audit_actions_are_listed():
    assert {"product.update", "order.status", "file.upload", "auth.mfa_denied"} <= set(users_admin.AUDIT_ACTIONS)


# ---------- API documentation ----------
def test_api_docs_are_hidden_in_production():
    live = TestClient(FastAPI(**server.docs_settings(True)))
    assert live.get("/docs").status_code == 404 and live.get("/openapi.json").status_code == 404
    assert TestClient(FastAPI(**server.docs_settings(False))).get("/openapi.json").status_code == 200
