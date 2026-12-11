"""Copy files stored in Emergent object storage into Vercel Blob.

Each `files` record without a `blob_url` is downloaded from Emergent using its
`storage_path`, uploaded to Blob at the same pathname, and updated with the new
`blob_url`. Product images keep their `/api/files/<path>` URLs, so no product
documents change. Safe to re-run: migrated records are skipped.

Usage (from the backend directory):
    python migrate_emergent_to_blob.py --dry-run
    python migrate_emergent_to_blob.py

Requires MONGO_URL, DB_NAME, EMERGENT_LLM_KEY and BLOB_READ_WRITE_TOKEN.
"""
import argparse
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import requests
from dotenv import load_dotenv
from pymongo import MongoClient

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / ".env")
load_dotenv(ROOT_DIR / ".env.development.local")

from storage import put_object  # noqa: E402

EMERGENT_BASE = (os.environ.get("INTEGRATION_PROXY_URL") or "").strip() or "https://integrations.emergentagent.com"
EMERGENT_STORAGE_URL = EMERGENT_BASE.rstrip("/") + "/objstore/api/v1/storage"


class EmergentStorage:
    def __init__(self, emergent_key: str):
        self.emergent_key = emergent_key
        self.storage_key = None

    def _init(self):
        resp = requests.post(f"{EMERGENT_STORAGE_URL}/init", json={"emergent_key": self.emergent_key}, timeout=30)
        resp.raise_for_status()
        self.storage_key = resp.json()["storage_key"]

    def get(self, path: str) -> tuple[bytes, str]:
        if not self.storage_key:
            self._init()
        resp = requests.get(f"{EMERGENT_STORAGE_URL}/objects/{path}",
                            headers={"X-Storage-Key": self.storage_key}, timeout=120)
        if resp.status_code in (401, 403):
            self._init()
            resp = requests.get(f"{EMERGENT_STORAGE_URL}/objects/{path}",
                                headers={"X-Storage-Key": self.storage_key}, timeout=120)
        resp.raise_for_status()
        return resp.content, resp.headers.get("Content-Type", "application/octet-stream")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true", help="List files to migrate without copying them")
    parser.add_argument("--limit", type=int, default=0, help="Migrate at most N files")
    args = parser.parse_args()

    missing = [k for k in ("MONGO_URL", "DB_NAME", "BLOB_READ_WRITE_TOKEN", "EMERGENT_LLM_KEY") if not os.environ.get(k)]
    if args.dry_run:
        missing = [k for k in missing if k in ("MONGO_URL", "DB_NAME")]
    if missing:
        print(f"Missing environment variables: {', '.join(missing)}", file=sys.stderr)
        return 2

    db = MongoClient(os.environ["MONGO_URL"], serverSelectionTimeoutMS=10000)[os.environ["DB_NAME"]]
    query = {"is_deleted": False, "storage_path": {"$type": "string", "$ne": ""},
             "$or": [{"blob_url": {"$exists": False}}, {"blob_url": None}, {"blob_url": ""}]}
    total = db.files.count_documents(query)
    print(f"{total} file(s) to migrate")
    if args.dry_run or total == 0:
        for record in db.files.find(query, {"_id": 0, "storage_path": 1}).limit(args.limit or 50):
            print(f"  {record['storage_path']}")
        return 0

    emergent = EmergentStorage(os.environ["EMERGENT_LLM_KEY"])
    cursor = db.files.find(query, {"_id": 1, "storage_path": 1, "content_type": 1})
    if args.limit:
        cursor = cursor.limit(args.limit)

    migrated, failed = 0, []
    for record in cursor:
        path = record["storage_path"]
        try:
            data, ctype = emergent.get(path)
            result = put_object(path, data, record.get("content_type") or ctype, allow_overwrite=True)
            db.files.update_one({"_id": record["_id"]}, {"$set": {
                "blob_url": result["url"], "size": result["size"],
                "migrated_from": "emergent", "migrated_at": datetime.now(timezone.utc).isoformat()}})
            migrated += 1
            print(f"  ok    {path}")
        except (requests.RequestException, RuntimeError, KeyError) as e:
            failed.append(path)
            print(f"  FAIL  {path}: {e}", file=sys.stderr)

    print(f"Migrated {migrated}, failed {len(failed)}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
