# Clerk Backend API helpers to create test users / session tokens / sign-in tickets
import os
import requests
from dotenv import load_dotenv
from pymongo import MongoClient

load_dotenv("/app/backend/.env")
SK = os.environ["CLERK_SECRET_KEY"]
H = {"Authorization": f"Bearer {SK}", "User-Agent": "wmarket-test", "Content-Type": "application/json"}
CAPI = "https://api.clerk.com/v1"
PASSWORD = "Test-pass-12345!"


def get_or_create_user(email, first="TEST", last="User"):
    r = requests.get(f"{CAPI}/users", headers=H, params={"email_address": email}, timeout=20)
    r.raise_for_status()
    if r.json():
        return r.json()[0]["id"]
    r = requests.post(f"{CAPI}/users", headers=H, timeout=20, json={
        "email_address": [email], "password": PASSWORD, "first_name": first, "last_name": last,
        "skip_password_checks": True})
    r.raise_for_status()
    return r.json()["id"]


def session_token(user_id):
    r = requests.post(f"{CAPI}/sessions", headers=H, json={"user_id": user_id}, timeout=20)
    r.raise_for_status()
    sid = r.json()["id"]
    r = requests.post(f"{CAPI}/sessions/{sid}/tokens", headers=H, json={"expires_in_seconds": 3600}, timeout=20)
    r.raise_for_status()
    return r.json()["jwt"]


def sign_in_ticket(user_id):
    r = requests.post(f"{CAPI}/sign_in_tokens", headers=H, json={"user_id": user_id, "expires_in_seconds": 3600}, timeout=20)
    r.raise_for_status()
    return r.json()["token"]


def set_role(user_id, role, email=""):
    db = MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
    db.users.update_one({"user_id": user_id}, {"$set": {"role": role, "env": "preview", "email": email}}, upsert=True)


if __name__ == "__main__":
    import json
    out = {}
    for key, email, role in [("superadmin", "superadmin+clerk_test@example.com", "superadmin"),
                             ("admin", "admin+clerk_test@example.com", "admin"),
                             ("member", "member+clerk_test@example.com", "member"),
                             ("member2", "member2+clerk_test@example.com", "member")]:
        uid = get_or_create_user(email)
        set_role(uid, role, email)
        out[key] = {"user_id": uid, "token": session_token(uid), "ticket": sign_in_ticket(uid)}
    json.dump(out, open("/tmp/clerk_tokens.json", "w"))
    print(json.dumps({k: {"user_id": v["user_id"], "ticket": v["ticket"][:20]} for k, v in out.items()}))
