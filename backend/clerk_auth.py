"""Clerk authentication for the API.

The frontend signs users in with Clerk (REACT_APP_CLERK_PUBLISHABLE_KEY) and sends the
session token as `Authorization: Bearer <token>`. This module verifies that token
against Clerk's signing keys (JWKS), using CLERK_SECRET_KEY.
"""

import logging
import os
from functools import lru_cache

import jwt
from fastapi import APIRouter, HTTPException, Request

CLERK_BACKEND_API = "https://api.clerk.com/v1"
USER_AGENT = "wmarket-api"

# Kept so server.py can include it; Clerk needs no backend routes of its own.
clerk_router = APIRouter(prefix="/api")
logger = logging.getLogger(__name__)


def _secret_key() -> str:
    return os.environ.get("CLERK_SECRET_KEY", "")


@lru_cache(maxsize=1)
def _jwks_client(secret_key: str) -> jwt.PyJWKClient:
    # Caches Clerk's signing keys and refetches when it meets a new key id.
    return jwt.PyJWKClient(
        f"{CLERK_BACKEND_API}/jwks",
        # Clerk's edge rejects urllib's default User-Agent (Cloudflare 1010).
        headers={"Authorization": f"Bearer {secret_key}", "User-Agent": USER_AGENT},
        lifespan=3600,
        timeout=10,
    )


def verify_session_token(token: str) -> dict:
    """Return the verified claims of a Clerk session token, or raise 401."""
    try:
        key = _jwks_client(_secret_key()).get_signing_key_from_jwt(token).key
        # Clock-skew tolerance in seconds. Keep the default (5) in production; raise it only
        # locally (CLERK_JWT_LEEWAY in .env.local) if this machine's clock is out of sync.
        leeway = int(os.environ.get("CLERK_JWT_LEEWAY", "5"))
        return jwt.decode(token, key=key, algorithms=["RS256"], leeway=leeway)
    except jwt.PyJWTError as exc:
        logger.warning("Clerk token rejected: %s: %s", type(exc).__name__, exc)
        raise HTTPException(status_code=401, detail="Invalid or expired session")


def require_user(request: Request) -> dict:
    """FastAPI dependency: the signed-in user from `Authorization: Bearer`
    (frontend getToken()) or Clerk's `__session` cookie; user["user_id"] is stable."""
    if not _secret_key():
        raise HTTPException(status_code=503, detail="Clerk is not configured")
    auth = request.headers.get("authorization", "")
    token = auth[7:] if auth.lower().startswith("bearer ") else request.cookies.get("__session", "")
    if not token:
        raise HTTPException(status_code=401, detail="Not signed in")
    claims = verify_session_token(token)
    return {"user_id": claims["sub"], "session_id": claims.get("sid"), "claims": claims}
