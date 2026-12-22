"""Request rate limits shared by every serverless instance (collection rate_limits).

Vercel runs the API as short-lived functions that share no memory, so the counters live in MongoDB:
one document per (key, fixed one-minute window), removed by a TTL index once the window is over.
A database error never blocks a request (fail open): the limit is a brake, not the access control.
"""
import logging
import time
from datetime import datetime, timezone
from typing import Optional

from fastapi import HTTPException, Request
from pymongo import ReturnDocument

logger = logging.getLogger(__name__)

WINDOW = 60  # seconds
STAFF_PER_MINUTE = 120  # any back-office call, per staff account
SENSITIVE_PER_MINUTE = 30  # uploads, imports, deletions, role changes, per staff account
AUTH_FAILURES_PER_MINUTE = 30  # rejected session tokens, per IP


def client_ip(request: Request) -> str:
    """The caller's address: Vercel puts it first in x-forwarded-for (x-vercel-forwarded-for when set)."""
    for header in ("x-vercel-forwarded-for", "x-forwarded-for", "x-real-ip"):
        value = request.headers.get(header, "").split(",")[0].strip()
        if value:
            return value
    return request.client.host if request.client else "unknown"


async def hit(db, key: str, limit: int, window: int = WINDOW, now: Optional[float] = None) -> Optional[int]:
    """Counts one request for `key`. Returns the seconds to wait when the limit is passed, else None."""
    now = time.time() if now is None else now
    start = int(now // window) * window
    try:
        doc = await db.rate_limits.find_one_and_update(
            {"key": key, "window": start},
            {"$inc": {"count": 1},
             "$setOnInsert": {"expires_at": datetime.fromtimestamp(start + 2 * window, timezone.utc)}},
            upsert=True, projection={"_id": 0, "count": 1}, return_document=ReturnDocument.AFTER)
    except Exception as exc:
        logger.error("rate limit %s not counted: %s", key, exc)
        return None
    if (doc or {}).get("count", 0) > limit:
        return max(1, int(start + window - now))
    return None


async def enforce(db, key: str, limit: int, window: int = WINDOW) -> None:
    """Raises 429 (with Retry-After) once `key` has passed `limit` requests in the current window."""
    retry_after = await hit(db, key, limit, window)
    if retry_after:
        logger.warning("rate limit reached: %s", key)
        raise HTTPException(status_code=429, detail="Trop de requêtes : réessaie dans un instant",
                            headers={"Retry-After": str(retry_after)})
