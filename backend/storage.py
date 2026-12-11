import os
from urllib.parse import urlparse

import requests

BLOB_API_URL = "https://vercel.com/api/blob"
BLOB_API_VERSION = "12"
APP_NAME = "wmarket"


def _token() -> str:
    token = os.environ.get("BLOB_READ_WRITE_TOKEN")
    if not token:
        raise RuntimeError("BLOB_READ_WRITE_TOKEN is not configured")
    return token


def _is_store_url(url: str) -> bool:
    parsed = urlparse(url)
    return parsed.scheme == "https" and parsed.hostname is not None and \
        parsed.hostname.endswith(".private.blob.vercel-storage.com")


def put_object(path: str, data: bytes, content_type: str, allow_overwrite: bool = False) -> dict:
    resp = requests.put(
        f"{BLOB_API_URL}/",
        params={"pathname": path},
        headers={
            "authorization": f"Bearer {_token()}",
            "x-api-version": BLOB_API_VERSION,
            "x-vercel-blob-access": "private",
            "x-content-type": content_type,
            "x-add-random-suffix": "0",
            "x-allow-overwrite": "1" if allow_overwrite else "0",
        },
        data=data,
        timeout=120,
    )
    resp.raise_for_status()
    blob = resp.json()
    return {"path": blob["pathname"], "url": blob["url"], "size": len(data)}


def get_object(url: str) -> tuple[bytes, str]:
    if not _is_store_url(url):
        raise ValueError("Not a Vercel Blob URL")
    resp = requests.get(url, headers={"authorization": f"Bearer {_token()}"}, timeout=60)
    resp.raise_for_status()
    return resp.content, resp.headers.get("Content-Type", "application/octet-stream")
