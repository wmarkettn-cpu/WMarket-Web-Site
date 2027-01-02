import asyncio
import hmac
import json
import os
import logging
import random
import re
import uuid
from contextlib import suppress
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Annotated, Dict, List, Literal, Optional
from urllib.parse import quote

import gridfs
import requests
from dotenv import load_dotenv
from fastapi import FastAPI, APIRouter, Query, Depends, Header, HTTPException, UploadFile, File, Form, Request, Response
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorGridFSBucket
from pydantic import BaseModel, Field
from pymongo import ASCENDING, DESCENDING, IndexModel, ReturnDocument
from pymongo.errors import BulkWriteError, DuplicateKeyError
from starlette.concurrency import run_in_threadpool
from starlette.middleware.cors import CORSMiddleware
from starlette.responses import JSONResponse

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')
# Git-ignored local secrets (e.g. the MongoDB Atlas URL) take priority over the defaults in .env
load_dotenv(ROOT_DIR / '.env.local', override=True)
load_dotenv(ROOT_DIR / '.env.development.local', override=True)

try:
    from backend.clerk_auth import clerk_router, require_user
    from backend.storage import get_object, APP_NAME
    from backend import product_import, notify, loyalty, reviews, notifications
    from backend import first_delivery as fd
    from backend import categories as shop_categories
    from backend import closings, settlements, finance, expenses, catalogue_stats, reorder, risk, promos, preorders, pickup_points
    from backend import credits, credit_export, credit_import, account_summary, link_reader, order_edit
    from backend import digital_links, discounts
    from backend import import_products as product_imports
    from backend import stock, users_admin, rate_limit, purchases, purchase_export, purchase_report, whatsapp, wa_commands, wa_inbox, product_vision
except ModuleNotFoundError:
    from clerk_auth import clerk_router, require_user
    from storage import get_object, APP_NAME
    import product_import
    import notify
    import loyalty
    import reviews
    import notifications
    import first_delivery as fd
    import categories as shop_categories
    import closings
    import settlements
    import finance
    import expenses
    import catalogue_stats
    import import_products as product_imports
    import reorder
    import risk
    import promos
    import credits
    import credit_export
    import credit_import
    import order_edit
    import account_summary
    import link_reader
    import digital_links
    import discounts
    import preorders
    import pickup_points
    import stock
    import users_admin
    import rate_limit
    import purchases
    import purchase_export
    import purchase_report
    import whatsapp
    import wa_commands
    import wa_inbox
    import product_vision

mongo_url = os.environ['MONGO_URL']
client = AsyncIOMotorClient(mongo_url, serverSelectionTimeoutMS=10000, connectTimeoutMS=10000, appname="wmarket-api")
db = client[os.environ['DB_NAME']]
# Uploaded images live in MongoDB GridFS (collections images.files / images.chunks)
_images_fs: Optional[AsyncIOMotorGridFSBucket] = None


def images_fs() -> AsyncIOMotorGridFSBucket:
    # Created on first use so it binds to the running event loop
    global _images_fs
    if _images_fs is None:
        _images_fs = AsyncIOMotorGridFSBucket(db, bucket_name="images")
    return _images_fs

INDEXES: dict[str, list[IndexModel]] = {
    "products": [
        IndexModel([("id", ASCENDING)], name="id", unique=True),
        IndexModel([("category", ASCENDING)], name="category"),
        IndexModel([("category", ASCENDING), ("gender", ASCENDING)], name="category_gender"),
        IndexModel([("created_at", DESCENDING)], name="created_desc"),
        IndexModel([("status", ASCENDING), ("created_at", DESCENDING)], name="status_created"),
        IndexModel([("sku", ASCENDING)], name="sku", unique=True,
                   partialFilterExpression={"sku": {"$type": "string"}}),
        IndexModel([("purchase_order_id", ASCENDING)], name="purchase_order"),
    ],
    # Supplier purchase orders: the number is the unique part of the reference
    "purchase_orders": [
        IndexModel([("id", ASCENDING)], name="id", unique=True),
        IndexModel([("number", ASCENDING)], name="number", unique=True),
        IndexModel([("created_at", DESCENDING)], name="created_desc"),
    ],
    "orders": [
        IndexModel([("id", ASCENDING)], name="id", unique=True),
        IndexModel([("user_id", ASCENDING), ("created_at", DESCENDING)], name="user_created"),
        IndexModel([("created_at", DESCENDING)], name="created_desc"),
        IndexModel([("number", ASCENDING)], name="number"),
        IndexModel([("items.product_id", ASCENDING)], name="items_product"),
        IndexModel([("phone_key", ASCENDING)], name="phone_key"),
        IndexModel([("status", ASCENDING), ("created_at", DESCENDING)], name="status_created"),
    ],
    "users": [
        IndexModel([("user_id", ASCENDING)], name="user_id", unique=True),
        IndexModel([("role", ASCENDING)], name="role"),
        IndexModel([("created_at", DESCENDING)], name="created_desc"),
    ],
    # Audit log of administrative actions (roles, suspensions, notes, configuration)
    "admin_audit": [
        IndexModel([("id", ASCENDING)], name="id", unique=True),
        IndexModel([("at", DESCENDING)], name="at_desc"),
        IndexModel([("target_id", ASCENDING), ("at", DESCENDING)], name="target_at"),
        IndexModel([("action", ASCENDING), ("at", DESCENDING)], name="action_at"),
    ],
    "addresses": [
        IndexModel([("id", ASCENDING)], name="id", unique=True),
        IndexModel([("user_id", ASCENDING), ("created_at", ASCENDING)], name="user_created"),
    ],
    # Rule: a wishlist never holds the same product twice
    "wishlist": [IndexModel([("user_id", ASCENDING), ("product_id", ASCENDING)], name="user_product", unique=True)],
    "files": [IndexModel([("storage_path", ASCENDING)], name="storage_path")],
    # Loyalty: one account per client, one card number per account
    "loyalty_accounts": [
        IndexModel([("user_id", ASCENDING)], name="user_id", unique=True),
        IndexModel([("card_number", ASCENDING)], name="card_number", unique=True),
        IndexModel([("updated_at", DESCENDING)], name="updated_desc"),
    ],
    "loyalty_transactions": [
        IndexModel([("id", ASCENDING)], name="id", unique=True),
        IndexModel([("user_id", ASCENDING), ("at", DESCENDING)], name="user_at"),
        IndexModel([("order_id", ASCENDING)], name="order_id"),
        # Keyed operations (welcome bonus, admin corrections) are written to the history only once
        IndexModel([("key", ASCENDING)], name="key", unique=True, partialFilterExpression={"key": {"$type": "string"}}),
    ],
    # Order reviews: one review per order; public lists read approved reviews by date or by rating
    "order_reviews": [
        IndexModel([("id", ASCENDING)], name="id", unique=True),
        IndexModel([("order_id", ASCENDING)], name="order_id", unique=True),
        IndexModel([("user_id", ASCENDING), ("created_at", DESCENDING)], name="user_created"),
        IndexModel([("status", ASCENDING), ("created_at", DESCENDING)], name="status_created"),
        IndexModel([("status", ASCENDING), ("rating", ASCENDING), ("created_at", DESCENDING)], name="status_rating"),
    ],
    # Client notifications on the site: one « rate your order » notification per order
    "notifications": [
        IndexModel([("id", ASCENDING)], name="id", unique=True),
        IndexModel([("user_id", ASCENDING), ("created_at", DESCENDING)], name="user_created"),
        IndexModel([("user_id", ASCENDING), ("type", ASCENDING), ("order_id", ASCENDING)], name="user_type_order", unique=True),
    ],
    # First Delivery: one active shipment per order (double click / retry), one shipment per barcode
    "shipments": [
        IndexModel([("id", ASCENDING)], name="id", unique=True),
        IndexModel([("active_order_id", ASCENDING)], name="active_order_id", unique=True,
                   partialFilterExpression={"active_order_id": {"$type": "string"}}),
        IndexModel([("barcode", ASCENDING)], name="barcode", unique=True,
                   partialFilterExpression={"barcode": {"$type": "string"}}),
        IndexModel([("order_id", ASCENDING), ("created_at", DESCENDING)], name="order_created"),
        IndexModel([("status", ASCENDING), ("created_at", DESCENDING)], name="status_created"),
        IndexModel([("state_code", ASCENDING), ("created_at", DESCENDING)], name="state_created"),
        IndexModel([("status", ASCENDING), ("retryable", ASCENDING), ("next_retry_at", ASCENDING)], name="retry_due"),
        IndexModel([("created_at", DESCENDING)], name="created_desc"),
    ],
    "carrier_localities": [
        IndexModel([("carrier", ASCENDING), ("locality_id", ASCENDING)], name="carrier_locality", unique=True),
        IndexModel([("carrier", ASCENDING), ("gov_key", ASCENDING), ("active", ASCENDING)], name="carrier_gov"),
    ],
    "carrier_logs": [
        IndexModel([("id", ASCENDING)], name="id", unique=True),
        IndexModel([("at", DESCENDING)], name="at_desc"),
        IndexModel([("ok", ASCENDING), ("at", DESCENDING)], name="ok_at"),
        IndexModel([("shipment_ids", ASCENDING), ("at", DESCENDING)], name="shipment_at"),
        IndexModel([("expires_at", ASCENDING)], name="expires", expireAfterSeconds=0),
    ],
    "pickups": [
        IndexModel([("id", ASCENDING)], name="id", unique=True),
        IndexModel([("pickup_id", ASCENDING)], name="pickup_id", unique=True),
        IndexModel([("created_at", DESCENDING)], name="created_desc"),
    ],
    # WhatsApp conversations (wa_inbox.py)
    "wa_contacts": [
        IndexModel([("id", ASCENDING)], name="id", unique=True),
        IndexModel([("phone", ASCENDING)], name="phone", unique=True, partialFilterExpression={"phone": {"$type": "string"}}),
        IndexModel([("user_id", ASCENDING)], name="user_id", unique=True, partialFilterExpression={"user_id": {"$type": "string"}}),
        IndexModel([("last_at", DESCENDING)], name="last_desc"),
    ],
    "wa_messages": [
        IndexModel([("id", ASCENDING)], name="id", unique=True),
        IndexModel([("contact_id", ASCENDING), ("at", DESCENDING)], name="contact_at"),
        IndexModel([("at", DESCENDING)], name="at_desc"),
        IndexModel([("retry.next_at", ASCENDING)], name="retry_due", sparse=True),
        IndexModel([("expires_at", ASCENDING)], name="expires", expireAfterSeconds=0),
    ],
    "wa_events": [
        IndexModel([("key", ASCENDING)], name="key", unique=True),
        IndexModel([("processed", ASCENDING), ("received_at", DESCENDING)], name="processed_received"),
        IndexModel([("expires_at", ASCENDING)], name="expires", expireAfterSeconds=0),
    ],
    # Why the stock of a product changed (stock.py)
    "stock_moves": [
        IndexModel([("id", ASCENDING)], name="id", unique=True),
        IndexModel([("product_id", ASCENDING), ("at", DESCENDING)], name="product_at"),
        IndexModel([("reason", ASCENDING), ("at", DESCENDING)], name="reason_at"),
        IndexModel([("at", DESCENDING)], name="at_desc"),
    ],
    # Carrier payments, expenses and promo codes (settlements.py, finance.py, promos.py)
    "settlements": [
        IndexModel([("id", ASCENDING)], name="id", unique=True),
        IndexModel([("date", DESCENDING)], name="date_desc"),
    ],
    # Products cashed in (closings.py): the unique index keeps a sale from being taken twice
    "closings": [
        IndexModel([("id", ASCENDING)], name="id", unique=True),
        IndexModel([("created_at", DESCENDING)], name="created_desc"),
    ],
    "closing_items": [
        IndexModel([("product_id", ASCENDING), ("order_id", ASCENDING), ("seq", ASCENDING)], name="sale", unique=True),
        IndexModel([("closing_id", ASCENDING)], name="closing_id"),
    ],
    "expenses": [
        IndexModel([("id", ASCENDING)], name="id", unique=True),
        IndexModel([("date", DESCENDING)], name="date_desc"),
    ],
    # Product import: saved column mappings and reports (import_products.py)
    "import_mappings": [IndexModel([("name", ASCENDING)], name="name", unique=True)],
    "import_reports": [
        IndexModel([("id", ASCENDING)], name="id", unique=True),
        IndexModel([("at", DESCENDING)], name="at_desc"),
    ],
    # Requests for out-of-stock products and quotes on articles of other sites (preorders.py)
    "preorders": [
        IndexModel([("id", ASCENDING)], name="id", unique=True),
        IndexModel([("number", ASCENDING)], name="number", unique=True),
        IndexModel([("open_key", ASCENDING)], name="open_key", unique=True,
                   partialFilterExpression={"open_key": {"$type": "string"}}),
        IndexModel([("user_id", ASCENDING), ("created_at", DESCENDING)], name="user_created"),
        IndexModel([("status", ASCENDING), ("created_at", DESCENDING)], name="status_created"),
        IndexModel([("created_at", DESCENDING)], name="created_desc"),
    ],
    "relay_points": [IndexModel([("id", ASCENDING)], name="id", unique=True)],
    "categories": [IndexModel([("slug", ASCENDING)], name="slug", unique=True)],
    # Links page (digital_links.py): counters per day; the visitors of a day are forgotten once it is over
    "links_stats": [IndexModel([("day", ASCENDING), ("source", ASCENDING)], name="day_source")],
    "links_visitors": [IndexModel([("expires_at", ASCENDING)], name="expires", expireAfterSeconds=0)],
    "promo_codes": [
        IndexModel([("id", ASCENDING)], name="id", unique=True),
        IndexModel([("code", ASCENDING)], name="code", unique=True),
    ],
    # Client credit (credits.py): one file per account, one live credit per order
    "credit_clients": [
        IndexModel([("id", ASCENDING)], name="id", unique=True),
        IndexModel([("user_id", ASCENDING)], name="user_id", unique=True, partialFilterExpression={"user_id": {"$type": "string"}}),
        IndexModel([("phone_key", ASCENDING)], name="phone_key"),
    ],
    "credits": [
        IndexModel([("id", ASCENDING)], name="id", unique=True),
        IndexModel([("number", ASCENDING)], name="number", unique=True),
        IndexModel([("active_order_id", ASCENDING)], name="active_order_id", unique=True,
                   partialFilterExpression={"active_order_id": {"$type": "string"}}),
        IndexModel([("import_key", ASCENDING)], name="import_key", unique=True, partialFilterExpression={"import_key": {"$type": "string"}}),
        IndexModel([("client_id", ASCENDING), ("status", ASCENDING)], name="client_status"),
        IndexModel([("user_id", ASCENDING), ("created_at", DESCENDING)], name="user_created"),
        IndexModel([("status", ASCENDING)], name="status"),
    ],
    "credit_campaigns": [
        IndexModel([("id", ASCENDING)], name="id", unique=True),
        IndexModel([("at", DESCENDING)], name="at_desc"),
    ],
    # Request counters (rate_limit.py): one per key and minute, deleted once the window is over
    "rate_limits": [
        IndexModel([("key", ASCENDING), ("window", ASCENDING)], name="key_window", unique=True),
        IndexModel([("expires_at", ASCENDING)], name="expires", expireAfterSeconds=0),
    ],
}


async def ensure_indexes() -> None:
    for collection, models in INDEXES.items():
        for model in models:
            try:
                await db[collection].create_indexes([model])
            except Exception as exc:
                logging.getLogger(__name__).error("ensure_indexes(%s.%s): %s", collection, model.document["name"], exc)

# The interactive API documentation (/docs, /redoc, /openapi.json) would hand anyone the map of the
# back-office routes: only kept in preview / local (Clerk test keys).
IS_LIVE = os.environ.get("CLERK_SECRET_KEY", "").startswith("sk_live_")


def docs_settings(live: bool) -> dict:
    return {"docs_url": None, "redoc_url": None, "openapi_url": None} if live else {}


app = FastAPI(**docs_settings(IS_LIVE))
api_router = APIRouter(prefix="/api")
api_v1 = APIRouter(prefix="/api/v1")
logger = logging.getLogger(__name__)

DELIVERY_FEE = 8.0
FREE_DELIVERY_FROM = 500.0
ORDER_STATUSES = ["en_attente", "confirmee", "en_preparation", "expediee", "livree", "annulee"]
CATEGORIES = shop_categories.DEFAULTS  # the original ones; those in use: shop_categories.load(db)
CATEGORY_SLUGS = {c["slug"] for c in CATEGORIES}
GOUVERNORATS = ["Tunis", "Ariana", "Ben Arous", "Manouba", "Nabeul", "Zaghouan", "Bizerte", "Béja", "Jendouba",
                "Le Kef", "Siliana", "Sousse", "Monastir", "Mahdia", "Sfax", "Kairouan", "Kasserine", "Sidi Bouzid",
                "Gabès", "Médenine", "Tataouine", "Gafsa", "Tozeur", "Kébili"]
MAX_ADDRESSES = 20
MAX_WISHLIST = 200

# Product status: "active" = on sale, "inactive" = hidden from the shop, "archived" = removed from the
# catalogue but kept for the order history. `is_deleted` is the legacy flag for archived products.
PRODUCT_STATUSES = ["active", "inactive", "archived"]
NOT_ARCHIVED = {"status": {"$ne": "archived"}, "is_deleted": {"$ne": True}}
ACTIVE = NOT_ARCHIVED  # kept for init_db.py
# `None` also matches products created before the status field existed (they are active)
VISIBLE = {"status": {"$in": ["active", None]}, "is_deleted": {"$ne": True}}
ARCHIVED = {"$or": [{"status": "archived"}, {"is_deleted": True}]}
DEFAULT_LOW_STOCK = 3
TN_TZ = timezone(timedelta(hours=1))  # Tunisia: UTC+1 all year
DATE_RX = r"^\d{4}-\d{2}-\d{2}$"
OPTIONAL_DATE_RX = r"^(\d{4}-\d{2}-\d{2})?$"

# ---------- Roles ----------
ROLES = users_admin.ROLES  # superadmin > admin > member
DEFAULT_ROLE = users_admin.DEFAULT_ROLE
RETIRED_ROLES = {}
RANK = users_admin.RANK
ENV = "live" if IS_LIVE else "preview"
IN_ENV = {"env": {"$in": [ENV, None]}}


def effective_role(role) -> str:
    return users_admin.effective_role(role, RETIRED_ROLES)


def _clerk_user(user_id: str) -> dict:
    r = requests.get(f"https://api.clerk.com/v1/users/{user_id}", timeout=10,
                     headers={"Authorization": f"Bearer {os.environ['CLERK_SECRET_KEY']}", "User-Agent": "wmarket-api"})
    r.raise_for_status()
    return r.json()


def _emails(var: str) -> set:
    return {e.strip().lower() for e in os.environ.get(var, "").split(",") if e.strip()}


def superadmin_emails() -> set:
    # SUPERADMIN_EMAIL defaults to ADMIN_EMAIL: the site owner is super admin
    return _emails("SUPERADMIN_EMAIL") if os.environ.get("SUPERADMIN_EMAIL", "").strip() else _emails("ADMIN_EMAIL")


def _verified_emails(data: dict) -> set:
    return {e["email_address"].lower() for e in data.get("email_addresses") or []
            if (e.get("verification") or {}).get("status") == "verified"}


def bootstrap_role(data: dict) -> str:
    """Role of a new account: a verified address listed in SUPERADMIN_EMAIL / ADMIN_EMAIL gives the staff role."""
    verified = _verified_emails(data)
    if verified & superadmin_emails():
        return "superadmin"
    return "admin" if verified & _emails("ADMIN_EMAIL") else DEFAULT_ROLE


def profile_from_clerk(data: dict) -> dict:
    return {"email": (data.get("email_addresses") or [{}])[0].get("email_address", ""),
            "name": " ".join(filter(None, [data.get("first_name"), data.get("last_name")]))}


async def signed_in_user(request: Request) -> dict:
    """require_user, plus a per-IP limit on rejected tokens (each unknown key id makes us refetch Clerk's keys)."""
    try:
        return await run_in_threadpool(require_user, request)
    except HTTPException as exc:
        if exc.status_code == 401:
            await rate_limit.enforce(db, f"authfail:{rate_limit.client_ip(request)}", rate_limit.AUTH_FAILURES_PER_MINUTE)
        raise


async def open_loyalty_at_signup(member: dict) -> None:
    """A new client gets their loyalty card, with the welcome points, as soon as they sign up (given once:
    ensure_account does nothing if the card exists). A failure never blocks the sign-in: the card is then
    opened on the client's first order or visit to their loyalty page, as before."""
    try:
        await loyalty.ensure_account(db, member["user_id"], member.get("email", ""), member.get("name", ""))
    except Exception as exc:
        logger.error("Loyalty card not opened at sign-up for %s: %s", member["user_id"], exc)


async def load_member(user: dict = Depends(signed_in_user)) -> dict:
    """The signed-in account, created on first use. Suspended accounts are returned too (see current_member)."""
    uid = user["user_id"]
    member = await db.users.find_one({"user_id": uid}, {"_id": 0})
    if member is None or not member.get("role"):
        data = await run_in_threadpool(_clerk_user, uid)
        role = bootstrap_role(data)
        await db.users.update_one({"user_id": uid, "role": {"$in": [None, ""]}}, {"$set": {"role": role}})
        member = await db.users.find_one_and_update(
            {"user_id": uid},
            {"$setOnInsert": {"user_id": uid, "role": role, **profile_from_clerk(data),
                              "created_at": datetime.now(timezone.utc).isoformat()}},
            upsert=True, projection={"_id": 0}, return_document=ReturnDocument.AFTER)
        if effective_role(member.get("role")) == DEFAULT_ROLE:
            await open_loyalty_at_signup(member)
    elif effective_role(member["role"]) == "admin" and (member.get("email") or "").lower() in superadmin_emails():
        # An existing admin listed in SUPERADMIN_EMAIL becomes super admin, once Clerk confirms the address is verified
        if bootstrap_role(await run_in_threadpool(_clerk_user, uid)) == "superadmin":
            await db.users.update_one({"user_id": uid}, {"$set": {"role": "superadmin"}})
            await users_admin.log(db, None, "user.superadmin_bootstrap", member, {"from": "admin", "to": "superadmin"})
            member = {**member, "role": "superadmin"}
    updates = {}
    if member.get("env") != ENV:
        updates["env"] = ENV
    if users_admin.seen_due(member):
        updates["last_seen_at"] = member["last_seen_at"] = now_iso()
    if updates:
        await db.users.update_one({"user_id": uid}, {"$set": updates})
    return {**member, "env": ENV, "role": effective_role(member["role"])}


async def current_member(member: dict = Depends(load_member)) -> dict:
    if member.get("blocked"):
        raise HTTPException(status_code=403, detail="Compte suspendu : contacte WMARKET")
    return member


# ---------- Back-office protection: two-factor authentication and request limits ----------
MFA_MESSAGE = "Active la double authentification (2FA) sur ton compte pour accéder à l'administration"
MFA_RECHECK = timedelta(minutes=10)  # 2FA on: Clerk is asked again every 10 minutes (it may have been turned off)
MFA_RECHECK_OFF = timedelta(seconds=30)  # 2FA off: asked again soon, so access opens right after turning it on


def mfa_required() -> bool:
    """ADMIN_REQUIRE_MFA=true: staff accounts need two-factor authentication enabled in Clerk."""
    return os.environ.get("ADMIN_REQUIRE_MFA", "").strip().lower() in ("1", "true", "yes", "on")


async def staff_mfa_enabled(member: dict) -> bool:
    """Whether the account has two-factor authentication in Clerk (cached on the user: mfa_enabled, mfa_checked_at)."""
    enabled = member.get("mfa_enabled") is True
    if not users_admin.due(member.get("mfa_checked_at"), MFA_RECHECK if enabled else MFA_RECHECK_OFF):
        return enabled
    try:
        data = await run_in_threadpool(_clerk_user, member["user_id"])
    except Exception as exc:  # Clerk unreachable: keep the last known answer (never checked = refused)
        logger.error("2FA status of %s unavailable: %s", member["user_id"], exc)
        return enabled
    now_enabled = bool(data.get("two_factor_enabled"))
    member.update(mfa_enabled=now_enabled, mfa_checked_at=now_iso())
    await db.users.update_one({"user_id": member["user_id"]},
                              {"$set": {"mfa_enabled": now_enabled, "mfa_checked_at": member["mfa_checked_at"]}})
    if not now_enabled:
        await users_admin.log(db, member, "auth.mfa_denied", member)
    return now_enabled


async def staff_guard(member: dict) -> None:
    """Runs on every back-office request, once the permission is granted."""
    if mfa_required() and not await staff_mfa_enabled(member):
        raise HTTPException(status_code=403, detail=MFA_MESSAGE)
    await rate_limit.enforce(db, f"staff:{member['user_id']}", rate_limit.STAFF_PER_MINUTE)


def require_permission(permission: str):
    async def check(member: dict = Depends(current_member)) -> dict:
        if not users_admin.has(member, permission):
            raise HTTPException(status_code=403, detail="Not allowed")
        await staff_guard(member)
        return member
    return check


def require_role(*roles: str):
    async def check(member: dict = Depends(current_member)) -> dict:
        if member["role"] not in roles:
            raise HTTPException(status_code=403, detail="Not allowed")
        await staff_guard(member)
        return member
    return check


async def sensitive_limit(member: dict = Depends(current_member)) -> None:
    """Tighter limit for uploads, imports, deletions and role changes (on top of the route's permission)."""
    if not users_admin.is_staff(member):
        raise HTTPException(status_code=403, detail="Not allowed")
    await rate_limit.enforce(db, f"sensitive:{member['user_id']}", rate_limit.SENSITIVE_PER_MINUTE)


SENSITIVE = [Depends(sensitive_limit)]


# Every back-office route names the permission it needs (users_admin.PERMISSIONS: which role has it)
staff_only = require_permission("admin.access")  # any member of the team
orders_only = require_permission("orders.manage")
shipping_only = require_permission("shipping.manage")
stock_only = require_permission("stock.manage")
products_only = require_permission("products.manage")
finance_only = require_permission("finance.view")
discounts_only = require_permission("orders.discount")
expense_approver = require_permission("expenses.approve")
messages_only = require_permission("messages.manage")
reviews_only = require_permission("reviews.manage")
loyalty_view = require_permission("loyalty.view")
loyalty_manage = require_permission("loyalty.manage")
promos_only = require_permission("promos.manage")
credits_only = require_permission("credits.manage")
superadmin_only = require_role("superadmin")

# ---------- Models ----------
class ProductIn(BaseModel):
    sku: str = Field(default="", max_length=64)  # empty = generated from the id (P-XXXXXXXX)
    name: str = Field(min_length=1, max_length=200)
    name_ar: str = Field(default="", max_length=200)
    brand: str = Field(default="", max_length=100)
    category: str
    subcategory: str = Field(default="", max_length=80)
    price: float = Field(gt=0)  # normal selling price (DT)
    promo_price: Optional[float] = Field(default=None, gt=0)
    promo_start: Optional[str] = Field(default=None, pattern=DATE_RX)  # YYYY-MM-DD, inclusive
    promo_end: Optional[str] = Field(default=None, pattern=DATE_RX)
    old_price: Optional[float] = None  # legacy input (crossed-out price): turned into a promotion
    images: List[str] = []  # the first one is the main image
    description: str = ""
    description_ar: str = ""
    details: str = Field(default="", max_length=5000)  # "Détail produit": folding section of the product page
    stock: int = Field(ge=0, default=10)
    stock_seen: Optional[int] = None  # stock shown when the form was opened: unchanged in the form = the stock is not written
    low_stock_threshold: int = Field(ge=0, le=100000, default=DEFAULT_LOW_STOCK)
    options: List[str] = []
    featured: bool = False
    condition: str = Field(default="neuf", pattern="^(neuf|occasion)$")
    gender: str = Field(default="", pattern="^(|homme|femme|enfant|unisexe)$")
    status: str = Field(default="active", pattern="^(active|inactive)$")
    loyalty_eligible: bool = True  # earns loyalty points
    # Purchase (back-office only, never sent to the shop): see purchases.py
    purchase_price: Optional[float] = Field(default=None, ge=0)  # unit cost (DT)
    purchase_order_id: Optional[str] = Field(default=None, max_length=64)
    purchase_qty: Optional[int] = Field(default=None, ge=0, le=1000000)  # units bought; empty = stock + sold
    purchase_sold: int = Field(default=0, ge=0, le=1000000)  # units sold outside the site (no order here)
    purchase_sold_price: Optional[float] = Field(default=None, ge=0)  # what one of them was really sold for (DT); empty = unknown


class PurchaseOrderIn(BaseModel):
    number: Optional[str] = Field(default=None, max_length=60)  # reference; empty = automatic, or unchanged on update
    supplier: str = Field(default="", max_length=120)
    supplier_phone: str = Field(default="", max_length=40)
    status: str = Field(default="brouillon", pattern="^(brouillon|commande|recu|cloture)$")
    note: str = Field(default="", max_length=2000)


class PurchaseOrderCreateIn(PurchaseOrderIn):
    product_ids: List[str] = Field(default=[], max_length=1000)


class ProductPhotosIn(BaseModel):
    images: List[str] = Field(min_length=1, max_length=product_vision.MAX_PHOTOS)  # urls returned by /admin/upload


class ProductIdsIn(BaseModel):
    ids: List[str] = Field(min_length=1, max_length=1000)


class PurchaseLineIn(BaseModel):
    purchase_price: Optional[float] = Field(default=None, ge=0)
    purchase_qty: int = Field(ge=0, le=1000000)
    price: Optional[float] = Field(default=None, gt=0, le=10000000)  # selling price on the shop; None = not touched
    revenue: Optional[float] = Field(default=None, ge=0, le=10000000)  # what the units sold brought in; only the ones sold outside the site can change


class ProductStatusIn(BaseModel):
    status: str = Field(pattern="^(active|inactive|archived)$")


class BulkStatusIn(ProductStatusIn):
    ids: List[str] = Field(min_length=1, max_length=500)


class OrderItemIn(BaseModel):
    product_id: str
    qty: int = Field(ge=1, le=50)
    option: str = ""


class CustomerIn(BaseModel):
    full_name: str = Field(min_length=2)
    phone: str = Field(min_length=8)
    city: str = Field(min_length=2)  # the gouvernorat
    address: str = Field(min_length=4)
    delegation: str = Field(default="", max_length=80)
    locality: str = Field(default="", max_length=80)  # ville
    postal_code: str = Field(default="", pattern=r"^(|\d{4})$")
    locality_id: Optional[int] = Field(default=None, ge=1)  # First Delivery locality (FD-02)
    note: str = ""


class AddressIn(BaseModel):
    label: str = Field(default="", max_length=40)  # e.g. "Maison", "Travail"
    full_name: str = Field(min_length=2, max_length=120)
    phone: str = Field(pattern=r"^[0-9+\s]{8,20}$")
    gouvernorat: str
    delegation: str = Field(min_length=2, max_length=80)
    locality: str = Field(min_length=2, max_length=80)  # ville
    postal_code: str = Field(pattern=r"^\d{4}$")
    address: str = Field(min_length=4, max_length=300)
    locality_id: Optional[int] = Field(default=None, ge=1)  # First Delivery locality (FD-02)
    is_default: bool = False


class DeliveryIn(BaseModel):
    carrier: str = Field(default="", max_length=80)
    tracking_number: str = Field(default="", max_length=80)
    tracking_url: str = Field(default="", max_length=500, pattern=r"^(|https?://\S+)$")
    expected_date: Optional[str] = Field(default=None, pattern=DATE_RX)
    note: str = Field(default="", max_length=500)  # shown to the client


class OrderCustomerIn(CustomerIn):
    address: str = ""  # only needed for a delivery at home (checked_customer)


class DeliveryChoiceIn(BaseModel):
    delivery: Literal["domicile", "boutique", "relais"] = "domicile"
    relay_id: Optional[str] = Field(default=None, max_length=64)  # with « relais »


class OrderIn(DeliveryChoiceIn):
    items: List[OrderItemIn] = Field(min_length=1)
    customer: OrderCustomerIn
    loyalty_tier: Optional[str] = Field(default=None, max_length=40)  # points converted into a discount
    promo_code: Optional[str] = Field(default=None, max_length=40)  # not with a loyalty discount
    whatsapp_consent: Optional[bool] = None  # the checkout box; None = not asked (order edited later)
    credit_request: Optional[str] = Field(default=None, max_length=500)  # asks to pay later, with this message; None = pays at delivery
    credit_split: Optional[int] = Field(default=None, ge=2, le=4)  # with credit_request: in this many payments


class AdminOrderItemIn(OrderItemIn):
    sold: bool = False  # it had already left the stock: the units left are not touched


class AdminOrderIn(DeliveryChoiceIn):
    """An order the shop enters for a client who has no account (phone, WhatsApp, shop counter...)."""
    items: List[AdminOrderItemIn] = Field(min_length=1, max_length=50)
    customer: OrderCustomerIn
    email: str = Field(default="", max_length=200, pattern=r"^(|[^@\s]+@[^@\s]+\.[^@\s]+)$")  # optional
    confirm: bool = False  # created directly as « confirmée » (stock taken now)
    notify: bool = True  # tell the client (e-mail and WhatsApp, whichever is available)
    admin_note: str = Field(default="", max_length=2000)
    whatsapp_consent: Optional[bool] = None  # the client told the shop whether they accept WhatsApp messages
    preorder_id: Optional[str] = Field(default=None, max_length=64)  # the pre-order it answers: the order goes to that client's account


class StatusIn(BaseModel):
    status: str
    notify: bool = True


class AdminNoteIn(BaseModel):
    note: str = Field(default="", max_length=2000)


class ReturnLineIn(BaseModel):
    index: int = Field(ge=0)  # position of the line in the order
    qty: int = Field(ge=0, le=50)  # total quantity returned for this line (0 = none)
    damaged: int = Field(default=0, ge=0, le=50)  # of which not sellable: the others are put back in stock


class ReturnsIn(BaseModel):
    items: List[ReturnLineIn] = Field(min_length=1, max_length=100)
    note: str = Field(default="", max_length=300)


class LoyaltyTierIn(BaseModel):
    id: Optional[str] = Field(default=None, pattern=r"^[A-Za-z0-9_-]{1,40}$")
    points: int = Field(gt=0, le=1_000_000)
    value: float = Field(gt=0, le=100_000)  # DT
    active: bool = True


class LoyaltySettingsIn(BaseModel):
    tiers: List[LoyaltyTierIn] = Field(max_length=loyalty.MAX_TIERS)
    min_balance: int = Field(default=loyalty.MIN_REDEEM_BALANCE, ge=0, le=1_000_000)  # points needed before redeeming


class LoyaltyAdjustIn(BaseModel):
    points: int = Field(ge=-1_000_000, le=1_000_000)
    reason: str = Field(min_length=3, max_length=300)
    op_id: str = Field(pattern=r"^[A-Za-z0-9-]{8,64}$")  # sent again on a retry: applied once


class ReviewIn(BaseModel):
    order_id: str = Field(min_length=1, max_length=64)
    rating: int = Field(ge=1, le=5, strict=True)  # required, whole stars only
    comment: Optional[str] = Field(default=None, max_length=reviews.MAX_COMMENT)


class ModerationIn(BaseModel):
    decision: str = Field(pattern=r"^(approved|rejected)$")
    reason: str = Field(default="", max_length=300)  # required to reject


def product_ref(product_id: str) -> str:
    """Short, stable, human-readable product reference derived from the product's unique id."""
    return "P-" + (product_id or "").replace("-", "")[:8].upper()


def with_refs(order: dict) -> dict:
    # Orders placed before refs existed: derive them from product_id
    for i in order.get("items", []):
        i.setdefault("ref", product_ref(i.get("product_id", "")))
    order.pop("phone_key", None)
    order.pop("costs", None)  # purchase prices: read from the database by finance.py only
    order["loyalty_points"] = loyalty.order_points(order)  # what the order earns once delivered
    return order


async def run_notifications(fn, *args) -> list:
    """Send notifications without ever failing the request (bounded wait, serverless-safe)."""
    try:
        res = await asyncio.wait_for(run_in_threadpool(fn, *args), timeout=25)
    except Exception as exc:
        logger.error("notifications failed: %s", exc)
        return [{"channel": "system", "to": "", "ok": False, "error": str(exc)[:200] or "timeout", "at": now_iso()}]
    res = res if isinstance(res, list) else [res]
    for r in res:  # order updates also show in the client's WhatsApp conversation
        log = r.pop("log", None)
        if r["channel"] == "whatsapp":
            try:
                await wa_inbox.note_health(db, r.get("error", ""))
                if log and fn is not notify.send_test and await wa_inbox.record_result(db, r, log):
                    r["error"] += " (nouvel essai automatique prévu)"
            except Exception as exc:
                logger.error("WhatsApp message to %s not stored: %s", r["to"], exc)
        r.pop("retry", None)
    return [{**r, "at": now_iso()} for r in res]


class RoleIn(BaseModel):
    role: str


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def delivery_for(subtotal: float, point: Optional[dict] = None) -> float:
    """`point`: where the client collects the order (pickup_points.py), with its own fee; free above the same amount."""
    return 0.0 if subtotal >= FREE_DELIVERY_FROM else point["fee"] if point else DELIVERY_FEE

# ---------- Products: rules shared by the shop and the back-office ----------
PRODUCT_DEFAULTS = {"sku": "", "name_ar": "", "brand": "", "subcategory": "", "promo_price": None, "promo_start": None,
                    "promo_end": None, "images": [], "description": "", "description_ar": "", "details": "", "stock": 0,
                    "low_stock_threshold": DEFAULT_LOW_STOCK, "options": [], "featured": False, "condition": "neuf",
                    "gender": "", "status": "active", "loyalty_eligible": True, "purchase_price": None,
                    "purchase_order_id": None, "purchase_qty": None, "purchase_sold": 0, "purchase_sold_price": None}


def today_tn() -> str:
    return datetime.now(TN_TZ).date().isoformat()


def with_defaults(p: dict) -> dict:
    p = {**PRODUCT_DEFAULTS, **{k: v for k, v in p.items() if k != "_id"}}
    if p.pop("is_deleted", False):
        p["status"] = "archived"
    p["sku"] = p["sku"] or product_ref(p.get("id", ""))
    p.setdefault("updated_at", p.get("created_at"))
    old = p.pop("old_price", None)  # not migrated yet: read the crossed-out price as a promotion
    if old and p["promo_price"] is None and old > p["price"]:
        p["price"], p["promo_price"] = float(old), p["price"]
    return p


def promo_is_active(p: dict, today: Optional[str] = None) -> bool:
    """Rules 4 and 5: a promotion counts only below the normal price and inside its period."""
    promo, today = p.get("promo_price"), today or today_tn()
    return (promo is not None and promo < p["price"]
            and (not p.get("promo_start") or p["promo_start"] <= today)
            and (not p.get("promo_end") or p["promo_end"] >= today))


def effective_price_expr(today: str) -> dict:
    """MongoDB expression of the price a customer pays today (same rule as promo_is_active)."""
    active = {"$and": [{"$ne": [{"$ifNull": ["$promo_price", None]}, None]},
                       {"$lt": ["$promo_price", "$price"]},
                       {"$lte": [{"$ifNull": ["$promo_start", ""]}, today]},
                       {"$gte": [{"$ifNull": ["$promo_end", "9999-12-31"]}, today]}]}
    return {"$cond": [active, "$promo_price", "$price"]}


PUBLIC_FIELDS = ["id", "sku", "name", "name_ar", "brand", "category", "subcategory", "images", "description",
                 "description_ar", "details", "stock", "options", "featured", "condition", "gender", "loyalty_eligible", "created_at"]


def public_view(p: dict) -> dict:
    """What the shop sees: `price` is the price to pay, `old_price` the crossed-out normal price."""
    p = with_defaults(p)
    out = {k: p.get(k) for k in PUBLIC_FIELDS}
    promo = promo_is_active(p)
    out["price"] = p["promo_price"] if promo else p["price"]
    out["old_price"] = p["price"] if promo else None
    out["promo_end"] = p["promo_end"] if promo else None
    # Rule 3: an inactive product is never shown as available
    out["available"] = p["status"] == "active"
    if not out["available"]:
        out["stock"] = 0
    return out


def admin_view(p: dict, today: Optional[str] = None) -> dict:
    p = with_defaults(p)
    promo = promo_is_active(p, today)
    return {**p, "promo_active": promo, "effective_price": p["promo_price"] if promo else p["price"],
            "out_of_stock": p["stock"] <= 0, "low_stock": 0 < p["stock"] <= p["low_stock_threshold"]}


def staff_view(p: dict, member: dict) -> dict:
    """A product for this member of the team: what it cost and where it was bought need finance.view."""
    if users_admin.has(member, "finance.view"):
        return p
    return {k: v for k, v in p.items() if not k.startswith("purchase")}


async def category_slugs() -> set:
    return {c["slug"] for c in await shop_categories.load(db)}


def product_fields(body: ProductIn, slugs=CATEGORY_SLUGS) -> dict:
    """Validated product fields to store (raises 400 when a business rule is broken). `slugs`: the shop's categories."""
    d = body.model_dump()
    d.pop("stock_seen")
    legacy = d.pop("old_price", None)
    if legacy and d["promo_price"] is None and legacy > d["price"]:
        d["price"], d["promo_price"] = float(legacy), d["price"]
    if d["category"] not in slugs:
        raise HTTPException(status_code=400, detail="Catégorie invalide")
    for k in ("sku", "name", "name_ar", "brand", "subcategory", "details"):
        d[k] = d[k].strip()
    if not d["name"]:
        raise HTTPException(status_code=400, detail="Le nom est obligatoire")
    d["images"] = list(dict.fromkeys(i for i in d["images"] if i))
    if d["promo_price"] is None:
        d["promo_start"] = d["promo_end"] = None
    else:
        if d["promo_price"] >= d["price"]:
            raise HTTPException(status_code=400, detail="Le prix promotionnel doit être inférieur au prix normal")
        if d["promo_start"] and d["promo_end"] and d["promo_end"] < d["promo_start"]:
            raise HTTPException(status_code=400, detail="La fin de la promotion doit être après son début")
    d["purchase_order_id"] = d["purchase_order_id"] or None
    if not d["purchase_sold"]:
        d["purchase_sold_price"] = None
    if not d["purchase_order_id"]:
        d["purchase_qty"] = None  # a quantity bought only means something inside a purchase order
    return d


async def check_purchase_order(order_id: Optional[str]) -> None:
    if order_id and not await db.purchase_orders.find_one({"id": order_id}, {"_id": 1}):
        raise HTTPException(status_code=400, detail="Bon de commande introuvable")


async def check_sku(sku: str, exclude_id: Optional[str] = None) -> None:
    query = {"sku": {"$regex": f"^{re.escape(sku)}$", "$options": "i"}}
    if exclude_id:
        query["id"] = {"$ne": exclude_id}
    if await db.products.find_one(query, {"_id": 1}):
        raise HTTPException(status_code=409, detail=f"La référence « {sku} » est déjà utilisée par un autre produit")


def new_product_doc(fields: dict) -> dict:
    pid, now = str(uuid.uuid4()), now_iso()
    return {**fields, "id": pid, "sku": fields.get("sku") or product_ref(pid), "created_at": now, "updated_at": now}


# ---------- Public ----------
@api_router.get("/")
async def root():
    return {"message": "WMARKET API"}


@api_router.get("/categories")
async def public_categories():
    stats = {d["_id"]: d async for d in db.products.aggregate([
        {"$match": VISIBLE},
        {"$group": {"_id": "$category", "n": {"$sum": 1}, "subs": {"$addToSet": "$subcategory"}}}])}
    return [{**c, "count": stats.get(c["slug"], {}).get("n", 0),
             "subcategories": sorted((s for s in stats.get(c["slug"], {}).get("subs", []) if s), key=str.lower)}
            for c in await shop_categories.load(db)]


# ---------- Site settings ----------
THEMES = ["urbain", "elegance", "ivoire", "bordeaux", "custom"]
THEME_STYLES = ["urbain", "raffine", "moderne"]
DEFAULT_CUSTOM = {"bg": "#101418", "accent": "#2bb673", "text": "#f4f6f5", "style": "moderne"}
DEFAULT_SETTINGS = {"theme": "urbain", "custom": DEFAULT_CUSTOM}
HEX_COLOR = r"^#[0-9a-fA-F]{6}$"


class CustomThemeIn(BaseModel):
    bg: str = Field(pattern=HEX_COLOR)
    accent: str = Field(pattern=HEX_COLOR)
    text: str = Field(pattern=HEX_COLOR)
    style: str = "moderne"


class SettingsIn(BaseModel):
    theme: Optional[str] = None
    custom: Optional[CustomThemeIn] = None


async def load_settings() -> dict:
    doc = await db.settings.find_one({"_id": "site"}, {"_id": 0, "updated_at": 0}) or {}
    settings = {**DEFAULT_SETTINGS, **doc}
    if settings["theme"] not in THEMES:
        settings["theme"] = DEFAULT_SETTINGS["theme"]
    settings["custom"] = {**DEFAULT_CUSTOM, **(settings.get("custom") or {})}
    return {**settings, "themes": THEMES}


@api_router.get("/settings")
async def get_settings():
    return await load_settings()


@api_router.put("/admin/settings")
async def update_settings(body: SettingsIn, admin: dict = Depends(require_permission("settings.manage"))):
    changes = body.model_dump(exclude_none=True)
    if "theme" in changes and changes["theme"] not in THEMES:
        raise HTTPException(status_code=400, detail="Thème inconnu")
    if "custom" in changes and changes["custom"]["style"] not in THEME_STYLES:
        raise HTTPException(status_code=400, detail="Style inconnu")
    if changes:
        await db.settings.update_one({"_id": "site"}, {"$set": {**changes, "updated_at": now_iso()}}, upsert=True)
        await users_admin.log(db, admin, "settings.update", details={"fields": sorted(changes), "theme": changes.get("theme")})
    return await load_settings()


class AiSettingsIn(BaseModel):
    provider: Literal["gemini", "groq", "openrouter", "claude", "grok"]  # product_vision.PROVIDERS


async def ai_provider() -> str:
    doc = await db.settings.find_one({"_id": "ai"}) or {}
    return product_vision.active_provider(doc.get("provider"))


async def ai_settings_view() -> dict:
    return {"provider": await ai_provider(),
            "providers": [{"id": k, **p, "configured": product_vision.has_key(k)} for k, p in product_vision.PROVIDERS.items()]}


@api_router.get("/admin/ai/settings")
async def ai_settings(_: dict = Depends(require_permission("settings.manage"))):
    """The AI that reads product photos. Keys are server environment variables: only their presence is told."""
    return await ai_settings_view()


@api_router.put("/admin/ai/settings")
async def update_ai_settings(body: AiSettingsIn, admin: dict = Depends(require_permission("settings.manage"))):
    await db.settings.update_one({"_id": "ai"}, {"$set": {"provider": body.provider, "updated_at": now_iso()}}, upsert=True)
    await users_admin.log(db, admin, "settings.update", details={"fields": ["ai.provider"], "provider": body.provider})
    return await ai_settings_view()


@api_router.post("/admin/ai/test", dependencies=SENSITIVE)
async def test_ai(body: AiSettingsIn, _: dict = Depends(require_permission("settings.manage"))):
    try:
        await product_vision.check(body.provider, await shop_categories.load(db))
    except product_vision.VisionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    return {"ok": True}


class NotificationTestIn(BaseModel):
    channel: Literal["email", "whatsapp_admin", "whatsapp_client"]


@api_router.get("/admin/notifications/settings")
async def notification_settings(_: dict = Depends(require_permission("settings.manage"))):
    seen = await db.settings.find_one({"_id": "whatsapp"}) or {}
    return {**await run_in_threadpool(notify.settings_view), "webhook_last_at": seen.get("webhook_last_at")}


@api_v1.post("/whatsapp/connect")
@api_router.post("/admin/notifications/webhook")
async def connect_whatsapp_webhook(admin: dict = Depends(require_permission("settings.manage"))):
    """Asks Meta to send the clients' WhatsApp messages to the published site."""
    error = await run_in_threadpool(whatsapp.connect_webhook, notify.webhook_url())
    if error:
        raise HTTPException(status_code=400, detail=error)
    await users_admin.log(db, admin, "settings.update", details={"fields": ["notifications.webhook"]})
    return {"ok": True}


@api_router.post("/admin/notifications/test")
async def test_notifications(body: NotificationTestIn, admin: dict = Depends(require_permission("settings.manage"))):
    """Sends a sample to the shop's own configured addresses and numbers."""
    sent = await run_notifications(notify.send_test, body.channel)
    if not sent:
        raise HTTPException(status_code=400, detail="Aucun destinataire : renseigne "
                            + ("ORDER_ALERT_EMAILS" if body.channel == "email" else "WHATSAPP_ALERT_PHONES"))
    await users_admin.log(db, admin, "settings.update", details={"fields": ["notifications.test"], "channel": body.channel})
    return {"results": sent}


@api_v1.post("/whatsapp/templates")
@api_router.post("/admin/notifications/templates")
async def submit_whatsapp_templates(admin: dict = Depends(require_permission("settings.manage"))):
    """Submits to Meta the WhatsApp message templates it does not have yet."""
    results, error = await run_in_threadpool(whatsapp.submit_templates)
    if error:
        raise HTTPException(status_code=400, detail=error)
    await users_admin.log(db, admin, "settings.update", details={"fields": ["notifications.templates"], "sent": len(results)})
    return {"results": results}


@api_router.get("/products")
async def list_products(category: Optional[str] = None, q: Optional[str] = None, sort: str = "new",
                        featured: Optional[bool] = None, condition: Optional[str] = None,
                        size: Optional[str] = None, brand: Optional[str] = None,
                        gender: Optional[str] = None, subcategory: Optional[str] = None,
                        limit: int = Query(100, ge=1, le=200)):
    query: dict = dict(VISIBLE)
    if category:
        query["category"] = category
    if subcategory:
        query["subcategory"] = subcategory
    if featured is not None:
        query["featured"] = featured
    if condition:
        query["condition"] = "occasion" if condition == "occasion" else {"$ne": "occasion"}
    if size:
        query["options"] = size
    if gender:
        # A unisex product is for men and for women too
        query["gender"] = {"$in": [gender, "unisexe"]} if gender in ("homme", "femme") else gender
    if brand:
        query["brand"] = {"$regex": f"^{re.escape(brand.strip())}$", "$options": "i"}
    if q:
        rx = re.escape(q)
        query["$or"] = [{f: {"$regex": rx, "$options": "i"}} for f in ("name", "name_ar", "brand", "sku")]
    order = {"new": {"created_at": -1}, "price_asc": {"_price": 1, "created_at": -1},
             "price_desc": {"_price": -1, "created_at": -1}}.get(sort, {"created_at": -1})
    docs = await db.products.aggregate([
        {"$match": query}, {"$addFields": {"_price": effective_price_expr(today_tn())}},
        {"$sort": order}, {"$limit": limit}, {"$project": {"_id": 0, "_price": 0}}]).to_list(limit)
    return [public_view(p) for p in docs]


@api_router.get("/products/{product_id}")
async def get_product(product_id: str):
    # Inactive products stay reachable (old links, carts) but are shown as unavailable
    p = await db.products.find_one({"id": product_id, **NOT_ARCHIVED}, {"_id": 0})
    if not p:
        raise HTTPException(status_code=404, detail="Produit introuvable")
    return public_view(p)


@api_router.get("/cart")
async def cart_state(response: Response, id: List[str] = Query([], max_length=60)):
    """Today's price and stock of the products of a cart (carts live in the clients' browsers and phones: each one asks, then drops
    what was sold to somebody else). A product that is not in the answer no longer exists."""
    response.headers["Cache-Control"] = "no-store"
    found = await db.products.find({"id": {"$in": id}, **NOT_ARCHIVED}, {"_id": 0}).to_list(60)
    return {p["id"]: {"price": p["price"], "stock": max(0, p["stock"] or 0)} for p in map(public_view, found)}


# Uploaded files are served from the site's own domain: anything but these image types (SVG, HTML...) could
# run scripts with the visitor's session, so they are refused on upload and never served as such.
IMAGE_TYPES = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp", "image/gif": "gif", "image/avif": "avif"}


def sniff_image(data: bytes) -> Optional[str]:
    """The image type read from the file's first bytes (the name and the browser's claim are not trusted)."""
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[4:8] == b"ftyp" and data[8:12] in (b"avif", b"avis"):
        return "image/avif"
    return None


def file_response(data: bytes, content_type: Optional[str]) -> Response:
    ctype = content_type if content_type in IMAGE_TYPES else "application/octet-stream"
    return Response(content=data, media_type=ctype, headers={
        "Cache-Control": "public, max-age=86400",
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; sandbox",
        "Content-Disposition": "inline" if ctype in IMAGE_TYPES else "attachment",
    })


async def read_file(path: str) -> tuple:
    """(bytes, content type) of an uploaded file."""
    record = await db.files.find_one({"storage_path": path, "is_deleted": False}, {"_id": 0})
    if not record:
        raise HTTPException(status_code=404, detail="File not found")
    if record.get("gridfs_id") is not None:
        try:
            stream = await images_fs().open_download_stream(record["gridfs_id"])
        except gridfs.NoFile:
            raise HTTPException(status_code=404, detail="File not found")
        return await stream.read(), record.get("content_type")
    if not record.get("blob_url"):
        raise HTTPException(status_code=404, detail="File not found")
    # Legacy: images uploaded to Vercel Blob before the switch to GridFS
    try:
        data, ctype = await run_in_threadpool(get_object, record["blob_url"])
    except requests.HTTPError as e:
        status = e.response.status_code if e.response is not None else 502
        raise HTTPException(status_code=404 if status == 404 else 502, detail="File unavailable")
    return data, record.get("content_type") or ctype


@api_router.get("/files/{path:path}")
async def download(path: str):
    return file_response(*await read_file(path))


# ---------- Customer ----------
@api_router.get("/me")
async def me(member: dict = Depends(load_member)):
    """Also answers for a suspended account, so the site can tell the client why nothing works."""
    return {"user_id": member["user_id"], "role": member["role"], "email": member.get("email", ""),
            "name": member.get("name", ""), "phone": member.get("phone", ""), "permissions": users_admin.permissions_for(member["role"]),
            "blocked": bool(member.get("blocked")), "blocked_reason": member.get("blocked_reason", ""),
            **(await mfa_status(member))}


@api_router.get("/me/summary")
async def my_summary(member: dict = Depends(current_member)):
    """The client's dashboard: purchases, credit and loyalty points."""
    acc = await loyalty.ensure_account(db, member["user_id"], member.get("email", ""), member.get("name", ""))
    points = await loyalty_overview(member["user_id"], acc)
    return {**await account_summary.summary(db, member["user_id"], today_tn()),
            "loyalty": {"balance": points["balance"], "earned": points["earned_total"], "used": points["used_total"],
                        "pending": points["pending_points"], "min_balance": points["min_balance"], "can_redeem": points["can_redeem"],
                        "best_value": max((t["value"] for t in points["tiers"] if t["affordable"]), default=0)}}


class PhoneIn(BaseModel):
    phone: str = Field(max_length=20)  # empty = removed


@api_router.put("/me/phone")
async def set_my_phone(body: PhoneIn, member: dict = Depends(current_member)):
    """The phone number of the client's profile (typed by them, not verified): it fills their orders and pre-orders."""
    phone = body.phone.strip()
    if phone and not (re.fullmatch(r"\+?[0-9\s]+", phone) and len(re.sub(r"\D", "", phone)) >= 8):
        raise HTTPException(status_code=400, detail="Numéro de téléphone invalide")
    await db.users.update_one({"user_id": member["user_id"]}, {"$set": {"phone": phone}})
    return {"phone": phone}


async def mfa_status(member: dict) -> dict:
    if not (users_admin.is_staff(member) and mfa_required()):
        return {"mfa_required": False}
    return {"mfa_required": True, "mfa_enabled": await staff_mfa_enabled(member)}


async def order_line(product_id: str, qty: int, option: str, any_status: bool = False) -> dict:
    """The line of an order for a product on sale, at today's price. `any_status`: one no longer on sale too (the shop only)."""
    p = await db.products.find_one({"id": product_id, **({} if any_status else NOT_ARCHIVED)}, {"_id": 0})
    if not p:
        raise HTTPException(status_code=400, detail="Produit introuvable")
    p = public_view(p)
    if not p["available"] and not any_status:
        raise HTTPException(status_code=400, detail=f"{p['name']} n'est plus disponible")
    return {"product_id": p["id"], "ref": p["sku"], "name": p["name"], "brand": p.get("brand", ""), "price": p["price"],
            "qty": qty, "option": option, "image": (p.get("images") or [""])[0],
            "loyalty_eligible": p.get("loyalty_eligible", True) is not False}


async def priced_items(lines: List[OrderItemIn], any_status: bool = False, gone: Optional[dict] = None):
    """Order lines at server prices, after checking there is enough stock. Returns (items, subtotal).
    `any_status`: products no longer on sale too; `gone`: {product id: units} that had already left the stock."""
    items, subtotal, totals = [], 0.0, {}
    for it in lines:
        i = await order_line(it.product_id, it.qty, it.option, any_status)
        totals[i["product_id"]] = (totals.get(i["product_id"], (0, i["name"]))[0] + it.qty, i["name"])
        items.append(i)
        subtotal += i["price"] * it.qty
    # Stock is only checked here; it is taken when the admin confirms the order.
    for pid, (qty, name) in totals.items():
        need = qty - (gone or {}).get(pid, 0)
        if need > 0 and not await db.products.find_one({"id": pid, "stock": {"$gte": need}}, {"_id": 1}):
            raise HTTPException(status_code=400, detail=f"Stock insuffisant pour {name}")
    return items, subtotal


PROMO_CHECKS_PER_MINUTE = 10  # per client: a code cannot be guessed by trying them all
CLIENT_HIDDEN = {"_id": 0, "costs": 0, "phone_key": 0, "cash_collected": 0, "admin_note": 0, "notifications": 0, "stock_taken": 0, "shipment": 0,
                 "created_by": 0, "source": 0, "discount_log": 0, "discount_documents": 0, "edits": 0, "whatsapp_consent": 0}  # these name the staff member who entered the order


async def checked_customer(c: CustomerIn, point: Optional[dict] = None) -> dict:
    """The order's customer block; a First Delivery locality must exist and be in the chosen gouvernorat.
    `point`: where the client collects the order, which takes the place of the address."""
    d = c.model_dump()
    if point:
        return pickup_points.on_customer(d, point)
    if len(d["address"].strip()) < 4:
        raise HTTPException(status_code=400, detail="Indique l'adresse de livraison")
    d["locality_id"] = await fd.check_locality(db, d.get("locality_id"), d["city"])
    return d


def client_view(order: dict) -> dict:
    """What a client sees of their order: no internal fields, and no admin e-mail in the history."""
    o = with_refs({k: v for k, v in order.items() if k not in CLIENT_HIDDEN})
    history = o.get("history") or [{"status": "en_attente", "at": o.get("created_at"), "by": "client"}]
    o["history"] = [{**h, "by": "client" if h.get("by") == "client" else "wmarket"} for h in history]
    o["delivery"] = o.get("delivery") or None
    return o


def order_totals(subtotal: float, redeem: Optional[dict], promo: Optional[dict] = None, rule: Optional[dict] = None,
                 point: Optional[dict] = None) -> dict:
    """Amounts of an order: free delivery is decided on the articles, before any discount. `rule`: the shop's own (discounts.py)."""
    delivery = delivery_for(subtotal, point)
    discount = (redeem or {}).get("discount", 0)
    if discount > subtotal:
        raise HTTPException(status_code=400, detail="La réduction fidélité dépasse le montant des articles")
    off = (promo or {}).get("discount", 0)
    gift = discounts.amount_of(rule, round(subtotal - discount - off, 3))
    return {"subtotal": round(subtotal, 3), "delivery_fee": delivery, "loyalty_discount": discount, "promo_discount": off,
            **({"admin_discount": gift} if rule else {}), "total": round(subtotal + delivery - discount - off - gift, 3)}


async def sync_loyalty(order: dict, by: str = "system", cause: str = "") -> None:
    """Applies the order's points to the client's account; a failure is logged, never fails the request."""
    try:
        await loyalty.sync_order(db, order, by=by, cause=cause)
    except Exception as exc:
        logger.error("loyalty sync failed for order %s: %s", order.get("number"), exc)


CONSENT_TEXT = "J'accepte de recevoir le suivi de ma commande sur WhatsApp à ce numéro."


def consent_record(accepted: Optional[bool], phone: str, source: str, by: str) -> dict:
    """Proof of the client's choice, kept with the order. Empty when the question was not asked."""
    if accepted is None:
        return {}
    return {"whatsapp_consent": {"accepted": accepted, "at": now_iso(), "phone": whatsapp.phone_e164(phone), "source": source,
                                 "by": by, "text": CONSENT_TEXT}}


async def new_order_number() -> str:
    number = f"WM-{random.randint(100000, 999999)}"
    for _ in range(10):
        if not await db.orders.find_one({"number": number}, {"_id": 1}):
            break
        number = f"WM-{random.randint(100000, 999999)}"
    return number


class PromoCheckIn(BaseModel):
    code: str = Field(min_length=1, max_length=40)
    items: List[OrderItemIn] = Field(min_length=1, max_length=100)


@api_router.post("/promos/check")
async def check_promo(body: PromoCheckIn, member: dict = Depends(current_member)):
    """What a code takes off this basket. Nothing is reserved before the order is placed."""
    await rate_limit.enforce(db, f"promo:{member['user_id']}", PROMO_CHECKS_PER_MINUTE)
    rule = await promos.find_valid(db, body.code, member["user_id"], today_tn())
    _, subtotal = await priced_items(body.items)
    return {"code": rule["code"], "discount": promos.discount_of(rule, subtotal), "subtotal": round(subtotal, 3)}


@api_router.post("/orders")
async def create_order(body: OrderIn, member: dict = Depends(current_member)):
    point = await pickup_points.choose(db, body.delivery, body.relay_id, body.customer.city)
    customer = await checked_customer(body.customer, point)
    if body.credit_request is not None and not await credits.may_ask(db, member["user_id"], {"customer": customer, "pickup_point": point}):
        raise HTTPException(status_code=403, detail=credits.NOT_ALLOWED)
    items, subtotal = await priced_items(body.items)
    await loyalty.ensure_account(db, member["user_id"], member.get("email", ""), body.customer.full_name)
    redeem, min_balance, promo = None, 0, None
    if body.promo_code and body.promo_code.strip():
        if body.loyalty_tier:
            raise HTTPException(status_code=400, detail="Un code promo ne se cumule pas avec une réduction fidélité")
        promo = promos.snapshot(await promos.find_valid(db, body.promo_code, member["user_id"], today_tn()), subtotal)
    if body.loyalty_tier:
        settings = await loyalty.load_settings(db)
        redeem, min_balance = loyalty.redemption(settings["tiers"], body.loyalty_tier, subtotal), settings["min_balance"]
    totals = order_totals(subtotal, redeem, promo, point=point)
    if body.credit_request is not None and body.credit_split:
        await credits.check_split(db, body.credit_split, totals["total"])
    number = await new_order_number()
    created = now_iso()
    order = {
        "id": str(uuid.uuid4()), "number": number, "user_id": member["user_id"],
        "email": member.get("email", ""), "items": items, "customer": customer, **totals, "pickup_point": point,
        "loyalty": redeem, "promo": promo, "phone_key": risk.phone_key(customer["phone"]), "payment": "cash_on_delivery", "status": "en_attente", "created_at": created,
        "history": [{"status": "en_attente", "at": created, "by": "client"}],
        "admin_note": "", "notifications": [], "stock_taken": False,
        **consent_record(body.whatsapp_consent, customer["phone"], "checkout", "client"),
    }
    await promos.take(db, promo, order["id"], member["user_id"])  # atomic, limits checked; given back if the order is not saved
    if redeem:  # points are taken first (atomic, balance checked), and given back if the order is not saved
        await loyalty.move_order_points(db, order, "redeemed", redeem["points_used"], by="client", min_balance=min_balance)
    try:
        await db.orders.insert_one(dict(order))
    except Exception:
        await promos.give_back(db, promo, order["id"], member["user_id"])
        if redeem:
            await loyalty.move_order_points(db, order, "redeemed", 0, by="system", cause="Commande non enregistrée")
        raise
    sent = await run_notifications(notify.notify_new_order, order)
    if sent:
        await db.orders.update_one({"id": order["id"]}, {"$push": {"notifications": {"$each": sent}}})
    if body.credit_request is None:
        return client_view(order)
    # The order is placed whatever happens here; `credit_request`: the number of the request, None if it could not be made
    try:
        asked = await credits.request(db, order["id"], "client", body.credit_request.strip(), member["user_id"], body.credit_split)
        await run_notifications(notify.notify_credit_request, asked)
    except Exception as exc:
        logger.error("credit request failed for order %s: %s", order["number"], exc)
        asked = {"number": None}
    return {**client_view(order), "credit_request": asked["number"]}


@api_router.get("/orders/me")
async def my_orders(member: dict = Depends(current_member)):
    orders = await db.orders.find({"user_id": member["user_id"]}, CLIENT_HIDDEN).sort("created_at", -1).to_list(200)
    return [client_view(o) for o in orders]


@api_router.get("/orders/me/{order_id}")
async def my_order(order_id: str, member: dict = Depends(current_member)):
    # Rule: a client only ever sees their own orders (someone else's id answers 404)
    o = await db.orders.find_one({"id": order_id, "user_id": member["user_id"]}, CLIENT_HIDDEN)
    if not o:
        raise HTTPException(status_code=404, detail="Commande introuvable")
    return client_view(o)


async def _pending_order(order_id: str, member: dict) -> dict:
    """The client's own order, only while it is still pending (not yet confirmed by the shop)."""
    o = await db.orders.find_one({"id": order_id, "user_id": member["user_id"]}, {"_id": 0})
    if not o:
        raise HTTPException(status_code=404, detail="Commande introuvable")
    if o["status"] != "en_attente":
        raise HTTPException(status_code=409, detail="Cette commande est déjà prise en charge : contacte-nous pour la modifier")
    if o.get("credit"):
        raise HTTPException(status_code=409, detail="Un crédit est accordé sur cette commande : contacte-nous pour la modifier")
    return o


async def _client_change(current: dict, changes: dict, action: str, log: Optional[dict] = None) -> dict:
    """Applies a client change only if the order is still pending, then alerts the shop."""
    entry = {"status": changes.get("status", "en_attente"), "at": now_iso(), "by": "client", "action": action}
    o = await db.orders.find_one_and_update(
        {"id": current["id"], "user_id": current["user_id"], "status": "en_attente", "credit": None, "cash_collected": None, "total": current["total"]},
        {"$set": {**changes, "stock_taken": False, "client_action": action}, "$push": {"history": entry, **({"discount_log": log} if log else {})}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not o:  # confirmed by the shop in the meantime, or given a discount
        raise HTTPException(status_code=409, detail="Cette commande vient d'être mise à jour par WMARKET : recharge la page")
    if _holds_stock(current):  # orders from before stock was taken on confirmation
        await _restock(current, +1, "client")
    if action == "annulee":
        await promos.give_back(db, o.get("promo"), o["id"], o.get("user_id"))
        await credits.close_for_order(db, o["id"], "client", "Commande annulée par le client")
        await sync_loyalty(o, by="client", cause="Commande annulée par le client")
    sent = await run_notifications(notify.notify_client_change, o, action)
    if sent:
        await db.orders.update_one({"id": o["id"]}, {"$push": {"notifications": {"$each": sent}}})
    return client_view(o)


@api_router.put("/orders/{order_id}")
async def update_my_order(order_id: str, body: OrderIn, member: dict = Depends(current_member)):
    current = await _pending_order(order_id, member)
    items, subtotal = await priced_items(body.items)
    # The points discount or the promo code chosen at checkout is kept (it cannot be changed here)
    promo = current.get("promo") and promos.snapshot(current["promo"], subtotal)
    rule = current.get("admin_discount_rule")  # the shop's discount follows the new articles
    point = current.get("pickup_point")  # chosen with the shop: it cannot be changed here
    totals = order_totals(subtotal, current.get("loyalty"), promo, rule, point)
    log = rule and totals["admin_discount"] != current["admin_discount"] and discounts.entry(
        "recalculee", rule, totals["admin_discount"], current["total"], totals["total"], "client", "Commande modifiée par le client")
    return await _client_change(current, {"items": items, "customer": await checked_customer(body.customer, point), "promo": promo,
                                          "phone_key": risk.phone_key(body.customer.phone), **totals,
                                          **consent_record(body.whatsapp_consent, body.customer.phone, "checkout", "client")}, "modifiee", log)


@api_router.post("/orders/{order_id}/cancel")
async def cancel_my_order(order_id: str, member: dict = Depends(current_member)):
    current = await _pending_order(order_id, member)
    return await _client_change(current, {"status": "annulee"}, "annulee")

# ---------- Customer: delivery addresses ----------
# Addresses belong to the signed-in Clerk user (user_id): no separate account system.
ADDRESS_HIDDEN = {"_id": 0, "user_id": 0}


def address_fields(body: AddressIn) -> dict:
    d = body.model_dump()
    d.pop("is_default")
    d = {k: v.strip() if isinstance(v, str) else v for k, v in d.items()}
    d["phone"] = re.sub(r"\s+", " ", d["phone"])
    if d["gouvernorat"] not in GOUVERNORATS:
        raise HTTPException(status_code=400, detail="Gouvernorat invalide")
    return d


def sort_addresses(docs: list) -> list:
    """Default address first, then the others oldest first."""
    return sorted(docs, key=lambda a: (not a.get("is_default"), a.get("created_at", "")))


async def _user_addresses(user_id: str) -> list:
    return sort_addresses(await db.addresses.find({"user_id": user_id}, ADDRESS_HIDDEN).to_list(MAX_ADDRESSES))


async def _make_default(user_id: str, address_id: str) -> None:
    await db.addresses.update_many({"user_id": user_id, "id": {"$ne": address_id}}, {"$set": {"is_default": False}})
    await db.addresses.update_one({"user_id": user_id, "id": address_id}, {"$set": {"is_default": True}})


async def _own_address(user_id: str, address_id: str) -> dict:
    a = await db.addresses.find_one({"id": address_id, "user_id": user_id}, ADDRESS_HIDDEN)
    if not a:
        raise HTTPException(status_code=404, detail="Adresse introuvable")
    return a


@api_router.get("/addresses")
async def list_addresses(member: dict = Depends(current_member)):
    return await _user_addresses(member["user_id"])


@api_router.post("/addresses")
async def add_address(body: AddressIn, member: dict = Depends(current_member)):
    uid = member["user_id"]
    count = await db.addresses.count_documents({"user_id": uid})
    if count >= MAX_ADDRESSES:
        raise HTTPException(status_code=400, detail=f"Maximum {MAX_ADDRESSES} adresses")
    now = now_iso()
    fields = address_fields(body)
    fields["locality_id"] = await fd.check_locality(db, fields.get("locality_id"), fields["gouvernorat"])
    doc = {**fields, "id": str(uuid.uuid4()), "user_id": uid, "is_default": False,
           "created_at": now, "updated_at": now}
    await db.addresses.insert_one(dict(doc))
    if body.is_default or count == 0:  # the first address is the default one
        await _make_default(uid, doc["id"])
    return await _user_addresses(uid)


@api_router.put("/addresses/{address_id}")
async def update_address(address_id: str, body: AddressIn, member: dict = Depends(current_member)):
    uid = member["user_id"]
    await _own_address(uid, address_id)
    fields = address_fields(body)
    fields["locality_id"] = await fd.check_locality(db, fields.get("locality_id"), fields["gouvernorat"])
    await db.addresses.update_one({"id": address_id, "user_id": uid}, {"$set": {**fields, "updated_at": now_iso()}})
    # Unticking "default" does nothing: there is always one default, changed by choosing another one
    if body.is_default:
        await _make_default(uid, address_id)
    return await _user_addresses(uid)


@api_router.post("/addresses/{address_id}/default")
async def set_default_address(address_id: str, member: dict = Depends(current_member)):
    await _own_address(member["user_id"], address_id)
    await _make_default(member["user_id"], address_id)
    return await _user_addresses(member["user_id"])


@api_router.delete("/addresses/{address_id}")
async def delete_address(address_id: str, member: dict = Depends(current_member)):
    uid = member["user_id"]
    a = await _own_address(uid, address_id)
    await db.addresses.delete_one({"id": address_id, "user_id": uid})
    if a.get("is_default"):  # hand the default over to the most recent remaining address
        latest = await db.addresses.find_one({"user_id": uid}, {"_id": 0, "id": 1}, sort=[("created_at", -1)])
        if latest:
            await _make_default(uid, latest["id"])
    return await _user_addresses(uid)

# ---------- Customer: wishlist ----------
def is_archived(p: dict) -> bool:
    return p.get("status") == "archived" or bool(p.get("is_deleted"))


def wishlist_entry(entry: dict, product: Optional[dict]) -> dict:
    """A favourite with the product as the shop sees it today. Rule: a product that was deleted,
    archived or deactivated is never presented as available (only its saved name and image remain)."""
    view = public_view(product) if product and not is_archived(product) else None
    available = bool(view and view["available"])
    return {"product_id": entry["product_id"], "added_at": entry["added_at"],
            "name": view["name"] if view else entry.get("name", ""),
            "image": (view.get("images") or [""])[0] if view else entry.get("image", ""),
            "available": available, "in_stock": available and view["stock"] > 0,
            "product": view if available else None}


@api_router.get("/wishlist")
async def get_wishlist(member: dict = Depends(current_member)):
    entries = await db.wishlist.find({"user_id": member["user_id"]}, {"_id": 0}).sort("added_at", -1).to_list(MAX_WISHLIST)
    ids = [e["product_id"] for e in entries]
    products = {p["id"]: p async for p in db.products.find({"id": {"$in": ids}}, {"_id": 0})}
    return [wishlist_entry(e, products.get(e["product_id"])) for e in entries]


@api_router.post("/wishlist/{product_id}")
async def add_to_wishlist(product_id: str, member: dict = Depends(current_member)):
    uid = member["user_id"]
    p = await db.products.find_one({"id": product_id, **NOT_ARCHIVED}, {"_id": 0})
    if not p:
        raise HTTPException(status_code=404, detail="Produit introuvable")
    if await db.wishlist.count_documents({"user_id": uid}) >= MAX_WISHLIST:
        raise HTTPException(status_code=400, detail=f"Maximum {MAX_WISHLIST} favoris")
    # Upsert + unique index: adding the same product twice keeps a single entry
    with suppress(DuplicateKeyError):
        await db.wishlist.update_one(
            {"user_id": uid, "product_id": product_id},
            {"$setOnInsert": {"user_id": uid, "product_id": product_id, "added_at": now_iso(),
                              "name": p["name"], "image": (p.get("images") or [""])[0]}},
            upsert=True)
    return {"product_id": product_id, "in_wishlist": True}


@api_router.delete("/wishlist/{product_id}")
async def remove_from_wishlist(product_id: str, member: dict = Depends(current_member)):
    await db.wishlist.delete_one({"user_id": member["user_id"], "product_id": product_id})
    return {"product_id": product_id, "in_wishlist": False}

# ---------- Admin ----------
# Columns of the product table the database can sort (« - » first: descending). "sold" and "size" are worked out by product_ids_by.
ADMIN_SORTS = {"created": "$created_at", "updated": {"$ifNull": ["$updated_at", "$created_at"]}, "name": "$name", "price": "$_price",
               "stock": "$stock", "status": "$status", "purchase_price": "$purchase_price"}
LOW_STOCK_EXPR = {"$and": [{"$gt": ["$stock", 0]},
                           {"$lte": ["$stock", {"$ifNull": ["$low_stock_threshold", DEFAULT_LOW_STOCK]}]}]}


def _promo_cond(today: str) -> dict:
    return {"$expr": {"$ne": [effective_price_expr(today), "$price"]}}


INACTIVE = {"status": "inactive", "is_deleted": {"$ne": True}}
STOCK_STATES = {"out": {"stock": {"$lte": 0}}, "in": {"stock": {"$gt": 0}}, "low": {"$expr": LOW_STOCK_EXPR}}


def many() -> list:
    """A filter that takes several values (?category=mode&category=sport): a product passes with any of them."""
    return Query([], max_length=300)


def one_of(field: str, values: list, keep_none: bool = False) -> List[dict]:
    values = [v for v in values if v or (keep_none and v is None)]
    return [{field: {"$in": values}}] if values else []


async def product_filters(q: Optional[str] = None, category: List[str] = many(), subcategory: List[str] = many(), brand: List[str] = many(),
                          size: List[str] = many(), status: str = "", stock: List[str] = many(), promo: str = "", featured: Optional[bool] = None,
                          sale_state: List[str] = many(), purchase_order: List[str] = many(), member: dict = Depends(staff_only)) -> dict:
    """The filters of the product table, as conditions: `shown` (state and stock, counted on their own buttons) and `base` (the others)."""
    today, conds = today_tn(), []
    if q and q.strip():
        rx = {"$regex": re.escape(q.strip()), "$options": "i"}
        conds.append({"$or": [{f: rx} for f in ("name", "name_ar", "sku", "brand", "subcategory")]})
    conds += [*one_of("category", category), *one_of("subcategory", subcategory), *one_of("brand", brand), *one_of("options", size)]
    if promo == "yes":
        conds.append(_promo_cond(today))
    elif promo == "no":
        conds.append({"$nor": [_promo_cond(today)]})
    if featured is not None:
        conds.append({"featured": featured})
    if users_admin.has(member, "finance.view"):
        conds += one_of("purchase_order_id", [None if x == purchases.NO_ORDER else x for x in purchase_order if x], keep_none=True)
    shown = [{"active": VISIBLE, "inactive": INACTIVE, "archived": ARCHIVED, "all": {}}.get(status, NOT_ARCHIVED)]
    states = [STOCK_STATES[x] for x in stock if x in STOCK_STATES]
    if any(sale_state):  # sold or not is worked out from the orders
        lines = await purchases.lines_of(db, {"$and": conds} if conds else {})
        conds.append({"id": {"$in": [x["id"] for x in lines if x["sale_state"] in sale_state]}})
    return {"shown": [*shown, *([{"$or": states}] if states else [])], "base": conds}


async def product_ids_by(key: str, down: bool, query: dict) -> List[str]:
    """Every product of the query, by units sold or by size. What is unknown stays at the end both ways."""
    if key == "sold":
        values = {x["id"]: x["sold_qty"] for x in await purchases.lines_of(db, query)}
    else:
        def rank(options: list):
            try:
                return 0, float(str(options[0]).replace(",", ".")), ""
            except ValueError:
                return 1, 0.0, str(options[0]).lower()
        docs = await db.products.find(query, {"_id": 0, "id": 1, "options": 1}).sort([("created_at", -1), ("id", 1)]).to_list(None)
        values = {p["id"]: rank(p["options"]) if p.get("options") else None for p in docs}
    known = sorted((i for i, v in values.items() if v is not None), key=values.get, reverse=down)
    return known + [i for i, v in values.items() if v is None]


async def product_page(query: dict, sort: str, skip: int, limit: int, today: str) -> List[dict]:
    key, down = sort.lstrip("-"), sort.startswith("-")
    if key in ("sold", "size"):
        ids = (await product_ids_by(key, down, query))[skip:skip + limit]
        found = {p["id"]: p async for p in db.products.find({"id": {"$in": ids}}, {"_id": 0})}
        return [found[i] for i in ids if i in found]
    if key == "category":  # by the names shown, not by the slugs
        order = [c["slug"] for c in sorted(await shop_categories.load(db), key=lambda c: c["name"].lower())]
        value = {"$indexOfArray": [order, "$category"]}
    elif key in ADMIN_SORTS:
        value = ADMIN_SORTS[key]
    else:
        value, down = ADMIN_SORTS["created"], True
    return await db.products.aggregate([
        {"$match": query}, {"$addFields": {"_price": effective_price_expr(today)}}, {"$addFields": {"_key": value}},
        {"$addFields": {"_none": {"$in": [{"$ifNull": ["$_key", None]}, [None, ""]]}}},
        {"$sort": {"_none": 1, "_key": -1 if down else 1, **({"subcategory": -1 if down else 1} if key == "category" else {}), "name": 1, "id": 1}},
        {"$skip": skip}, {"$limit": limit}, {"$project": {"_id": 0, "_price": 0, "_key": 0, "_none": 0}}],
        collation={"locale": "fr", "numericOrdering": key == "name"}).to_list(limit)


@api_router.get("/admin/products")
async def admin_products(sort: str = "-created", page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=100),
                         filters: dict = Depends(product_filters), member: dict = Depends(staff_only)):
    """Back-office product table: search, filters, sort and pagination done by the database."""
    today = today_tn()
    query = {"$and": [*filters["shown"], *filters["base"]]}
    total = await db.products.count_documents(query)
    if sort.lstrip("-") == "purchase_price" and not users_admin.has(member, "finance.view"):
        sort = "-created"  # the order alone would tell the purchase prices
    docs = await product_page(query, sort, (page - 1) * page_size, page_size, today)
    ids = [p["id"] for p in docs]
    used = {d["_id"]: d["n"] async for d in db.orders.aggregate([
        {"$match": {"items.product_id": {"$in": ids}}}, {"$unwind": "$items"},
        {"$match": {"items.product_id": {"$in": ids}}},
        {"$group": {"_id": "$items.product_id", "orders": {"$addToSet": "$id"}}},
        {"$project": {"n": {"$size": "$orders"}}}])}
    subs = {d["_id"]: sorted((s for s in d["subs"] if s), key=str.lower) async for d in db.products.aggregate([
        {"$match": NOT_ARCHIVED}, {"$group": {"_id": "$category", "subs": {"$addToSet": "$subcategory"}}}])}
    sales = await purchases.sales_by_product(db, ids)
    refs = {o["id"]: o["reference"] for o in await purchases.references(db, (p.get("purchase_order_id") for p in docs))}

    def row(p: dict) -> dict:
        line = purchases.product_line(p, sales.get(p["id"], []))
        return {**admin_view(p, today), "order_count": used.get(p["id"], 0), "sold_qty": line["sold_qty"],
                "sale_state": line["sale_state"], "purchase_order_ref": refs.get(p.get("purchase_order_id"))}
    return {"items": [staff_view(row(p), member) for p in docs],
            "total": total, "page": page, "page_size": page_size, "pages": max(1, -(-total // page_size)),
            "counts": await product_counts(filters["base"]), "subcategories": subs,
            "choices": {k: sorted({str(v) for v in await db.products.distinct(field) if v}, key=str.lower) for k, field in (("brands", "brand"), ("sizes", "options"))}}


@api_router.get("/admin/products/stats")
async def admin_product_stats(filters: dict = Depends(product_filters), member: dict = Depends(staff_only)):
    """The figures above the product table: every product its filters keep, not only the page shown. Sales since the beginning; the money
    leaves out what was already cashed in (closings.py), given apart."""
    docs = await purchases.lines_of(db, {"$and": [*filters["shown"], *filters["base"]]})
    t = purchases.totals(docs)
    out = {k: t[k] for k in ("articles", "stock_units", "sold_units", "pending_units", "vendu", "partiel", "non_vendu")}
    out["sale_value"] = purchases.money(sum(max(0, p.get("stock") or 0) * (p.get("price") or 0) for p in docs))
    if users_admin.has(member, "finance.view"):
        left, cashed = (purchases.totals(closings.book(docs, k)) for k in ("open", "cashed"))
        out.update({k: left[k] for k in ("revenue", "delivered_revenue", "profit", "missing_cost", "missing_sale_price")})
        out["cashed"] = {k: cashed[k] for k in ("sold_units", "revenue", "profit")}
        out["cost_value"] = purchases.money(sum(max(0, p.get("stock") or 0) * (p.get("purchase_price") or 0) for p in docs))
    return out


async def product_counts(base: Optional[list] = None) -> dict:
    """How many products in each state, among those the other filters keep (`base`)."""
    async def count(cond: dict) -> int:
        return await db.products.count_documents({"$and": [cond, *(base or [])]})
    return {"active": await count(VISIBLE), "inactive": await count(INACTIVE), "archived": await count(ARCHIVED),
            "low_stock": await count({**NOT_ARCHIVED, **STOCK_STATES["low"]}), "out_of_stock": await count({**NOT_ARCHIVED, **STOCK_STATES["out"]})}


@api_router.get("/admin/products/{product_id}")
async def admin_product(product_id: str, member: dict = Depends(staff_only)):
    p = await db.products.find_one({"id": product_id}, {"_id": 0})
    if not p:
        raise HTTPException(status_code=404, detail="Produit introuvable")
    return staff_view({**admin_view(p), "order_count": await db.orders.count_documents({"items.product_id": product_id})}, member)


@api_router.post("/admin/products")
async def create_product(body: ProductIn, admin: dict = Depends(products_only)):
    fields = product_fields(body, await category_slugs())
    if fields["sku"]:
        await check_sku(fields["sku"])
    await check_purchase_order(fields["purchase_order_id"])
    if fields["purchase_order_id"] and fields["purchase_qty"] is None:
        fields["purchase_qty"] = fields["stock"] + fields["purchase_sold"]
    doc = new_product_doc(fields)
    await db.products.insert_one(dict(doc))
    await stock.record(db, [stock.line(doc, doc["stock"], "creation", _by(admin))])
    await users_admin.log(db, admin, "product.create", details=product_details(doc))
    return admin_view(doc)


@api_router.post("/admin/products/analyze", dependencies=SENSITIVE)
async def analyze_product_photos(body: ProductPhotosIn, admin: dict = Depends(products_only)):
    """Proposes the product's fields from photos already sent to /admin/upload. Saves no product."""
    prefix, photos = "/api/files/", []
    for url in body.images:
        if not url.startswith(prefix):  # only our own files: the server never fetches a given address
            raise HTTPException(status_code=400, detail="Seules les photos envoyées sur le site peuvent être analysées")
        data, ctype = await read_file(url[len(prefix):])
        if ctype not in product_vision.PHOTO_TYPES or len(data) > product_vision.MAX_PHOTO_BYTES:
            raise HTTPException(status_code=400, detail="Photo trop lourde ou format non pris en charge (JPEG, PNG, WebP) : reprends-la")
        photos.append((data, ctype))
    subs = {d["_id"]: sorted((s for s in d["subs"] if s), key=str.lower) async for d in db.products.aggregate([
        {"$match": NOT_ARCHIVED}, {"$group": {"_id": "$category", "subs": {"$addToSet": "$subcategory"}}}])}
    try:
        found = await product_vision.analyze(photos, await shop_categories.load(db), subs, await ai_provider())
    except product_vision.VisionError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    await users_admin.log(db, admin, "product.analyze", details={"label": found["name"], "photos": len(photos)})
    return found


def product_details(p: dict, **extra) -> dict:
    """What the audit log keeps of a product: its id and a readable label (reference · name)."""
    return {"product_id": p.get("id"), "label": " · ".join(filter(None, [p.get("sku"), p.get("name")])), **extra}


class MappedColumnIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    field: str = Field(max_length=40)


class ImportMappingIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    columns: List[MappedColumnIn] = Field(min_length=1, max_length=200)


@api_router.get("/admin/products/import/mappings")
async def import_mappings(_: dict = Depends(products_only)):
    return await product_imports.mappings(db)


@api_router.post("/admin/products/import/mappings")
async def save_import_mapping(body: ImportMappingIn, admin: dict = Depends(products_only)):
    name, columns = purchases.clean_line(body.name), [c.model_dump() for c in body.columns if c.field]
    if not name or not columns:
        raise HTTPException(status_code=400, detail="Donne un nom et au moins une colonne")
    if any(c["field"] not in product_import.HEADERS for c in columns):
        raise HTTPException(status_code=400, detail="Champ inconnu dans la correspondance des colonnes")
    return await product_imports.save_mapping(db, name, columns, _by(admin))


@api_router.delete("/admin/products/import/mappings/{mapping_id}")
async def delete_import_mapping(mapping_id: str, _: dict = Depends(products_only)):
    if not (await db.import_mappings.delete_one({"id": mapping_id})).deleted_count:
        raise HTTPException(status_code=404, detail="Correspondance introuvable")
    return {"ok": True}


@api_router.get("/admin/products/import/reports")
async def import_reports(_: dict = Depends(products_only)):
    return await product_imports.reports(db)


@api_router.get("/admin/products/import/reports/{report_id}")
async def import_report(report_id: str, _: dict = Depends(products_only)):
    doc = await db.import_reports.find_one({"id": report_id}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="Rapport introuvable")
    return doc


async def _import_update(row: dict, slugs: set) -> dict:
    """The stored fields once this row's filled cells replace those of the product. Raises 400 / ValueError when they do not fit."""
    p = await db.products.find_one({"id": row["product_id"], **NOT_ARCHIVED}, {"_id": 0})
    if not p:
        raise HTTPException(status_code=404, detail="Produit introuvable ou archivé")
    p, new = with_defaults(p), product_imports.changes(row)
    if "promo_price" in new or "old_price" in new:  # the dates of the former promotion do not apply to the new one
        p.update(promo_price=None, promo_start=None, promo_end=None)
    known = {k: v for k, v in p.items() if k in ProductIn.model_fields}
    fields = product_fields(ProductIn(**{**known, **new}), slugs)
    keep = set(new) - {"old_price"} | ({"price", "promo_price", "promo_start", "promo_end"} if {"promo_price", "old_price"} & set(new) else set())
    return {k: fields[k] for k in keep}


@api_router.post("/admin/products/import", dependencies=SENSITIVE)
async def import_products(file: UploadFile = File(...), dry_run: bool = True, sheet: Optional[str] = None,
                          default_category: Optional[str] = None,
                          purchase_order: str = Query("new", max_length=64), supplier: str = Query("", max_length=120),
                          duplicates: Literal["skip", "update", "stock"] = "skip",
                          number: str = Form("", max_length=60), note: str = Form("", max_length=2000),
                          mapping: str = Form("", max_length=20000), admin: dict = Depends(products_only)):
    """Excel/CSV product list. dry_run=true only returns the preview; false saves the valid rows and their report.
    `mapping`: {column index: field} as JSON, else the columns are recognized by their title. A file whose needed columns are
    not known yet gives a preview without rows (`missing`). `duplicates`: see import_products.py.
    `purchase_order`: « new » (default) files the created products in a new purchase order, « none » in none, else in that one.
    `number` (reference, automatic if empty), `supplier` and `note` only describe a new purchase order."""
    data = await file.read(10 * 1024 * 1024 + 1)
    if len(data) > 10 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Fichier trop lourd (max 10 Mo)")
    shop_cats = await shop_categories.load(db)
    slugs = {c["slug"] for c in shop_cats}
    if default_category and default_category not in slugs:
        raise HTTPException(status_code=400, detail="Catégorie invalide")
    if purchase_order not in ("new", purchases.NO_ORDER):
        await check_purchase_order(purchase_order)
    existing = duplicates != "skip"
    try:
        sheets = await run_in_threadpool(product_import.read_file, file.filename, data)
        sheets = [(n, rows) for n, rows in sheets if any(any(c for c in r) for r in rows)]
        if not sheets:
            raise ValueError("Le fichier est vide")
        chosen = next((s for s in sheets if s[0] == sheet), None)
        if not chosen:  # first sheet that has the needed columns
            chosen = next((s for s in sheets if {"name", "price"} <= set(product_import.find_header(s[1])[1].values())), sheets[0])
        headers = product_import.columns_of(chosen[1])[1]
        chosen_map = product_imports.parse_mapping(mapping)
        if chosen_map is not None:
            headers = [{**h, "field": chosen_map.get(h["index"], "")} for h in headers]
        chosen_map = {h["index"]: h["field"] for h in headers if h["field"]}
        missing = product_import.missing_fields(chosen_map.values(), existing)
        if missing and dry_run:
            return {"sheets": [name for name, _rows in sheets], "sheet": chosen[0], "headers": headers, "missing": missing,
                    "columns": list(chosen_map.values()), "rows": [], "created": 0, "purchase_order": None, "report": None}
        columns, rows = product_import.rows_to_products(chosen[1], shop_cats, default_category, chosen_map, existing)
        await product_imports.classify(db, rows, duplicates)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Product import failed to read {file.filename}: {e}")
        raise HTTPException(status_code=400, detail="Impossible de lire ce fichier")
    for r in rows:  # last checks, shown in the preview too
        try:
            if r["action"] == "create":
                r["doc"] = new_product_doc(product_fields(ProductIn(**r["product"]), slugs))
            elif r["action"] == "update":
                r["doc"] = await _import_update(r, slugs)
        except (HTTPException, ValueError) as e:
            r["action"] = "error"
            r["errors"].append(e.detail if isinstance(e, HTTPException) else "Valeur trop longue ou invalide")
    po, report = None, None
    if not dry_run:
        po = await _save_import(rows, admin, file.filename or "", purchase_order,
                                {"number": number, "supplier": supplier, "note": note.strip() or f"Import {file.filename or ''}".strip()[:200]})
        report = await product_imports.save_report(db, rows, (file.filename or "")[:200], chosen[0], duplicates, _by(admin), po)
        n = report["counts"]
        done = [f"{n[k]} {label}" for k, label in (("created", "créé(s)"), ("updated", "mis à jour"), ("restocked", "réapprovisionné(s)")) if n[k]]
        if done:
            await users_admin.log(db, admin, "product.import", details={
                "label": " · ".join(filter(None, [", ".join(done), file.filename, po and po["reference"]]))[:200],
                "count": n["created"] + n["updated"] + n["restocked"], "report_id": report["id"]})
    hidden = ("doc", "filled", "blank")
    return {"sheets": [name for name, _rows in sheets], "sheet": chosen[0], "headers": headers, "missing": [], "columns": columns,
            "rows": [{k: v for k, v in r.items() if k not in hidden} for r in rows],
            "created": report["counts"]["created"] if report else 0, "purchase_order": po, "report": report}


async def _save_import(rows: list, admin: dict, filename: str, purchase_order: str, new_order: dict) -> Optional[dict]:
    """Writes the rows, marks the ones that could not be saved, and returns the purchase order of the created products."""
    new, by, po_id = [r for r in rows if r["action"] == "create"], _by(admin), None
    if new:
        if purchase_order != purchases.NO_ORDER:
            po_id = purchase_order
            if purchase_order == "new":
                po_id = (await new_purchase_order(admin, status="recu", source="import", **new_order))["id"]
            for r in new:
                r["doc"].update(purchase_order_id=po_id, purchase_qty=r["doc"]["stock"] + r["doc"]["purchase_sold"])
        try:
            await db.products.insert_many([r["doc"] for r in new], ordered=False)
        except BulkWriteError as e:  # the other rows are saved: only these are reported
            for err in e.details.get("writeErrors", []):
                r = new[err["index"]]
                r["action"] = "error"
                r["errors"].append("Référence déjà utilisée" if err.get("code") == 11000 else "Enregistrement refusé par la base")
        except Exception:
            # No empty purchase order left behind; kept if some of the products did get in
            if purchase_order == "new" and po_id and not await db.products.find_one({"purchase_order_id": po_id}, {"_id": 1}):
                await db.purchase_orders.delete_one({"id": po_id})
            raise
        saved = [r["doc"] for r in new if r["action"] == "create"]
        await stock.record(db, [stock.line(d, d["stock"], "creation", by, note=f"Import {filename}"[:200]) for d in saved])
        if not saved and purchase_order == "new" and po_id:
            await db.purchase_orders.delete_one({"id": po_id})
            po_id = None
    for r in rows:
        try:
            if r["action"] == "update":
                res = await db.products.update_one({"id": r["product_id"], **NOT_ARCHIVED},
                                                   {"$set": {**r["doc"], "updated_at": now_iso()}, "$unset": {"old_price": ""}})
                ok = res.matched_count
            elif r["action"] == "stock":
                ok = await product_imports.add_stock(db, r, by, filename)
            else:
                continue
            if not ok:
                raise ValueError("product gone")
        except Exception as e:  # one line must not stop the others: the report says which ones failed
            logger.error("Import of %s, line %s: %s", filename, r["line"], e)
            r["action"] = "error"
            r["errors"].append("Produit introuvable ou modifié entre-temps : rien n'a été changé")
    return (await purchases.references(db, [po_id]))[0] if po_id else None


@api_router.put("/admin/products/{product_id}")
async def update_product(product_id: str, body: ProductIn, admin: dict = Depends(products_only)):
    fields = product_fields(body, await category_slugs())
    fields["sku"] = fields["sku"] or product_ref(product_id)
    await check_sku(fields["sku"], exclude_id=product_id)
    if "purchase_sold" not in body.model_fields_set:  # same for the sales outside the site
        fields = {k: v for k, v in fields.items() if k not in ("purchase_sold", "purchase_sold_price")}
    if "purchase_order_id" not in body.model_fields_set:  # a caller that ignores purchases must not erase them
        fields = {k: v for k, v in fields.items() if k not in ("purchase_price", "purchase_order_id", "purchase_qty")}
    elif fields["purchase_order_id"]:
        await check_purchase_order(fields["purchase_order_id"])
        if fields["purchase_qty"] is None:
            sales = (await purchases.sales_by_product(db, [product_id])).get(product_id, [])
            outside = fields if "purchase_sold" in fields else await db.products.find_one({"id": product_id}, {"_id": 0, "purchase_sold": 1}) or {}
            fields["purchase_qty"] = fields["stock"] + (outside.get("purchase_sold") or 0) + sum(s["sold"] for s in sales)
    if body.stock_seen == fields["stock"]:  # not touched in the form: a sale made meanwhile must not be erased
        fields.pop("stock")
    fields["updated_at"] = now_iso()
    before = await db.products.find_one_and_update(
        {"id": product_id, **NOT_ARCHIVED}, {"$set": fields, "$unset": {"old_price": ""}},
        projection={"_id": 0}, return_document=ReturnDocument.BEFORE)
    if not before:
        raise HTTPException(status_code=404, detail="Produit introuvable (ou archivé : restaure-le d'abord)")
    p = {**{k: v for k, v in before.items() if k != "old_price"}, **fields}
    await stock.record(db, [stock.line(p, (p.get("stock") or 0) - (before.get("stock") or 0), "correction", _by(admin), note="Fiche produit")])
    await users_admin.log(db, admin, "product.update", details=product_details(p))
    return admin_view(p)


def _status_update(status: str) -> dict:
    update: dict = {"$set": {"status": status, "updated_at": now_iso()}}
    if status != "archived":
        update["$unset"] = {"is_deleted": ""}  # restoring a product archived the legacy way
    return update


@api_router.patch("/admin/products/{product_id}/status")
async def set_product_status(product_id: str, body: ProductStatusIn, admin: dict = Depends(products_only)):
    """Quick actions: activate, deactivate, archive, restore."""
    p = await db.products.find_one_and_update({"id": product_id}, _status_update(body.status),
                                              projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not p:
        raise HTTPException(status_code=404, detail="Produit introuvable")
    await users_admin.log(db, admin, "product.status", details=product_details(p, status=body.status))
    return admin_view(p)


@api_router.post("/admin/products/status")
async def bulk_product_status(body: BulkStatusIn, admin: dict = Depends(products_only)):
    res = await db.products.update_many({"id": {"$in": body.ids}}, _status_update(body.status))
    await users_admin.log(db, admin, "product.status", details={"label": f"{res.matched_count} produit(s)", "status": body.status,
                                                               "product_ids": body.ids[:200]})
    return {"updated": res.matched_count}


@api_router.post("/admin/products/{product_id}/announce", dependencies=SENSITIVE)
async def announce_product(product_id: str, admin: dict = Depends(products_only)):
    """Product form: tells every client (site notification, in the bell) that this product is new. Only a
    product on sale can be announced; each client is told once per product, so sending again only reaches
    the clients who signed up since."""
    p = await db.products.find_one({"id": product_id, **VISIBLE}, {"_id": 0})
    if not p:
        raise HTTPException(status_code=409, detail="Seul un produit actif (en vente sur la boutique) peut être annoncé")
    clients = [u["user_id"] async for u in db.users.find(
        {"role": DEFAULT_ROLE, "blocked": {"$ne": True}, **IN_ENV}, {"_id": 0, "user_id": 1})]
    sent = await notifications.announce_product(db, p, clients)
    at = now_iso()
    total = await db.notifications.count_documents({"type": notifications.NEW_PRODUCT, "product_id": product_id})
    await db.products.update_one({"id": product_id}, {"$set": {"announced_at": at, "announced_count": total}})
    await users_admin.log(db, admin, "product.announce", details=product_details(p, sent=sent))
    return {"sent": sent, "already": len(clients) - sent, "clients": len(clients), "announced_at": at, "announced_count": total}


@api_router.delete("/admin/products/{product_id}", dependencies=SENSITIVE)
async def delete_product(product_id: str, admin: dict = Depends(products_only)):
    """Rule 7: a product that appears in orders is archived instead of deleted, so their history stays
    complete (orders also keep their own copy of name, reference, price and image)."""
    p = await db.products.find_one({"id": product_id}, {"_id": 0, "id": 1, "sku": 1, "name": 1, "status": 1, "is_deleted": 1})
    if not p:
        raise HTTPException(status_code=404, detail="Produit introuvable")
    n = await db.orders.count_documents({"items.product_id": product_id})
    if n:
        if with_defaults({"price": 0, **p})["status"] == "archived":
            raise HTTPException(status_code=409, detail=f"Produit présent dans {n} commande(s) : il reste archivé pour garder leur historique")
        await db.products.update_one({"id": product_id}, _status_update("archived"))
        await users_admin.log(db, admin, "product.status", details=product_details(p, status="archived"))
        return {"ok": True, "archived": True, "orders": n}
    await db.products.delete_one({"id": product_id})
    await users_admin.log(db, admin, "product.delete", details=product_details(p))
    return {"ok": True, "deleted": True}


# ---------- Supplier purchase orders (bons de commande): rules in purchases.py ----------
def number_conflict(number: str) -> HTTPException:
    return HTTPException(status_code=409, detail=f"La référence « {number} » est déjà utilisée par un autre bon")


async def new_purchase_order(admin: dict, supplier: str = "", supplier_phone: str = "", status: str = "brouillon",
                             note: str = "", source: str = "admin", number: Optional[str] = None) -> dict:
    day, now = today_tn(), now_iso()
    typed = purchases.clean_line(number)
    if typed and await purchases.number_taken(db, typed):
        raise number_conflict(typed)
    ref = typed or await purchases.next_number(db, day)
    while not typed and await purchases.number_taken(db, ref):  # someone typed this automatic number: take the next
        ref = await purchases.next_number(db, day)
    doc = {"id": str(uuid.uuid4()), "number": ref, "date": day,
           "supplier": purchases.clean_line(supplier), "supplier_phone": supplier_phone.strip(), "status": status,
           "note": note.strip(), "source": source, "created_by": _by(admin), "created_at": now, "updated_at": now}
    try:
        await db.purchase_orders.insert_one(dict(doc))
    except DuplicateKeyError:  # same reference typed twice at the same moment
        raise number_conflict(ref)
    return doc


async def purchase_order_or_404(order_id: str) -> dict:
    po = await purchases.detail(db, order_id)
    if not po:
        raise HTTPException(status_code=404, detail="Bon de commande introuvable")
    return po


async def log_purchase(admin: dict, action: str, po: dict, **extra) -> None:
    label = " · ".join(filter(None, [po["reference"], po.get("supplier")]))
    await users_admin.log(db, admin, action, details={"purchase_order_id": po["id"], "label": label, **extra})


@api_router.get("/admin/purchase-orders")
async def list_purchase_orders(_: dict = Depends(finance_only)):
    return await purchases.overview(db)


@api_router.get("/admin/purchase-orders/choices")
async def purchase_order_choices(_: dict = Depends(finance_only)):
    """Reference and supplier only: the lists of the product form, of the import and of the bulk action."""
    return await purchases.references(db)


class PurchaseReportIn(BaseModel):
    product_ids: List[str] = Field(min_length=1, max_length=5000)  # the ones the filters of the page keep, or the ones ticked
    book: Literal["open", "cashed", "all"] = "all"
    format: Literal["pdf", "xlsx"] = "xlsx"
    filters: str = Field(default="", max_length=300)  # said at the top of the file


@api_router.post("/admin/purchase-orders/report")
async def purchase_report_file(body: PurchaseReportIn, _: dict = Depends(finance_only)):
    """Purchase and sale figures of these products, for the shop only: see purchase_report.py."""
    lines = closings.book(await purchases.lines_of(db, {"id": {"$in": body.product_ids}}), body.book)
    if not lines:
        raise HTTPException(status_code=404, detail="Aucun produit à exporter")
    refs = {o["id"]: o["reference"] for o in await purchases.references(db, (x["purchase_order_id"] for x in lines))}
    place = {pid: i for i, pid in enumerate(body.product_ids)}  # in the order of the page
    lines = sorted(({**x, "purchase_order": refs.get(x["purchase_order_id"], "")} for x in lines), key=lambda x: place[x["id"]])
    used = {x["purchase_order"] for x in lines}
    title = f"Bon de commande {used.pop()}" if len(used) == 1 and "" not in used else "Produits sans bon de commande" if used == {""} else "Bons de commande"
    data = await run_in_threadpool(purchase_report.build, lines, body.book, body.format, title, purchases.clean_line(body.filters), today_tn())
    return Response(data, media_type=purchase_export.MEDIA_TYPES[body.format], headers={"Cache-Control": "no-store"})


@api_router.get("/admin/purchase-orders/{order_id}")
async def get_purchase_order(order_id: str, _: dict = Depends(finance_only)):
    """Products of a purchase order with their sales (« none »: the products that are in no purchase order)."""
    return await purchase_order_or_404(order_id)


@api_router.get("/admin/purchase-orders/{order_id}/export")
async def export_purchase_order(order_id: str, kind: Literal["pdf", "xlsx"] = Query("pdf", alias="format"),
                                _: dict = Depends(finance_only)):
    """The purchase order as a file for the supplier (no sales, clients or profit): see purchase_export.py."""
    if order_id == purchases.NO_ORDER:
        raise HTTPException(status_code=404, detail="Bon de commande introuvable")
    po = await purchase_order_or_404(order_id)
    data = await run_in_threadpool(purchase_export.build, po, kind)
    # The reference is free text: plain ASCII name, plus the exact one for the browsers that read filename*
    plain = re.sub(r"[^A-Za-z0-9._-]+", "-", po["reference"]).strip("-.") or "bon-de-commande"
    exact = quote(f'{po["reference"]}.{kind}', safe="")
    return Response(data, media_type=purchase_export.MEDIA_TYPES[kind], headers={
        "Content-Disposition": f"attachment; filename=\"{plain}.{kind}\"; filename*=UTF-8''{exact}", "Cache-Control": "no-store"})


@api_router.post("/admin/purchase-orders", status_code=201)
async def create_purchase_order(body: PurchaseOrderCreateIn, admin: dict = Depends(finance_only)):
    doc = await new_purchase_order(admin, **body.model_dump(exclude={"product_ids"}))
    if body.product_ids:
        await purchases.assign(db, doc["id"], body.product_ids, now_iso())
    po = await purchase_order_or_404(doc["id"])
    await log_purchase(admin, "purchase.create", po)
    return po


@api_router.put("/admin/purchase-orders/{order_id}")
async def update_purchase_order(order_id: str, body: PurchaseOrderIn, admin: dict = Depends(finance_only)):
    before = await db.purchase_orders.find_one({"id": order_id}, {"_id": 0, "number": 1})
    if not before:
        raise HTTPException(status_code=404, detail="Bon de commande introuvable")
    number = purchases.clean_line(body.number) or before["number"]
    renamed = number != before["number"]
    if renamed and await purchases.number_taken(db, number, order_id):
        raise number_conflict(number)
    fields = {**body.model_dump(exclude={"number"}), "supplier": purchases.clean_line(body.supplier),
              "supplier_phone": body.supplier_phone.strip(), "note": body.note.strip(), "updated_at": now_iso()}
    if renamed:
        fields["number"] = number
    try:
        await db.purchase_orders.update_one({"id": order_id}, {"$set": fields})
    except DuplicateKeyError:
        raise number_conflict(number)
    po = await purchase_order_or_404(order_id)
    await log_purchase(admin, "purchase.update", po, status=po["status"], **({"old_reference": before["number"]} if renamed else {}))
    return po


@api_router.delete("/admin/purchase-orders/{order_id}", dependencies=SENSITIVE)
async def delete_purchase_order(order_id: str, admin: dict = Depends(finance_only)):
    """Deletes the purchase order only: its products stay in the catalogue, in no purchase order."""
    po = next(iter(await purchases.references(db, [order_id])), None)
    if not po:
        raise HTTPException(status_code=404, detail="Bon de commande introuvable")
    await db.purchase_orders.delete_one({"id": order_id})
    n = await purchases.detach(db, order_id, now_iso())
    await log_purchase(admin, "purchase.delete", po, products=n)
    return {"ok": True, "products": n}


@api_router.post("/admin/purchase-orders/{order_id}/products")
async def assign_products(order_id: str, body: ProductIdsIn, admin: dict = Depends(finance_only)):
    await check_purchase_order(order_id)
    n = await purchases.assign(db, order_id, body.ids, now_iso())
    po = await purchase_order_or_404(order_id)
    await log_purchase(admin, "purchase.products", po, added=n)
    return {**po, "assigned": n}


@api_router.post("/admin/purchase-orders/{order_id}/products/remove")
async def detach_products(order_id: str, body: ProductIdsIn, admin: dict = Depends(finance_only)):
    await check_purchase_order(order_id)
    n = await purchases.detach(db, order_id, now_iso(), body.ids)
    po = await purchase_order_or_404(order_id)
    await log_purchase(admin, "purchase.products", po, removed=n)
    return po


@api_router.patch("/admin/purchase-orders/{order_id}/products/{product_id}")
async def update_purchase_line(order_id: str, product_id: str, body: PurchaseLineIn, admin: dict = Depends(finance_only)):
    """Purchase price, quantity, selling price and turnover of a product, typed directly in the purchase order.
    The orders already placed keep the price the client agreed to."""
    flt, fields = {"id": product_id, "purchase_order_id": order_id}, body.model_dump(exclude_none=True, exclude={"revenue"})
    fields["purchase_price"] = body.purchase_price  # empty = unknown
    if body.revenue is not None:
        line = next(iter(await purchases.lines_of(db, flt)), None)
        outside = next((s for s in line["sales"] if s["status"] == purchases.OUTSIDE), None) if line else None
        if line and not outside:
            raise HTTPException(status_code=409, detail="Ce chiffre vient des commandes du site : pour le changer, fais une remise dans la commande")
        if line:
            orders = purchases.money(line["revenue"] - outside["amount"])
            if body.revenue < orders:
                raise HTTPException(status_code=409, detail=f"Les commandes du site font déjà {orders:g} DT pour ce produit : le chiffre ne peut pas être plus bas")
            flt["purchase_sold"] = outside["qty"]
            fields["purchase_sold_price"] = round((body.revenue - orders) / outside["qty"], 6)  # enough digits for the total to be exact
    update: dict = {"$set": {**fields, "updated_at": now_iso()}}
    if body.price is not None:
        if not users_admin.has(admin, "products.manage"):
            raise HTTPException(status_code=403, detail="Tu n'as pas le droit de modifier le prix de vente")
        flt["$or"] = [{"promo_price": None}, {"promo_price": {"$lt": body.price}}]
        update["$unset"] = {"old_price": ""}
    before = await db.products.find_one_and_update(flt, update, projection={"_id": 0, "price": 1})
    if not before:
        p = await db.products.find_one({"id": product_id, "purchase_order_id": order_id}, {"_id": 0, "promo_price": 1})
        if p:
            raise HTTPException(status_code=409, detail=f"Ce produit a un prix promo de {p['promo_price']:g} DT : le prix de vente doit être plus élevé. Change d'abord la promo dans sa fiche.")
        raise HTTPException(status_code=404, detail="Produit introuvable dans ce bon de commande")
    po = await purchase_order_or_404(order_id)
    await log_purchase(admin, "purchase.products", po, product_id=product_id, **fields, **({"old_price": before.get("price")} if body.price is not None else {}))
    return po


@api_router.post("/admin/upload", dependencies=SENSITIVE)
async def upload(file: UploadFile = File(...), admin: dict = Depends(products_only)):
    data = await file.read(8 * 1024 * 1024 + 1)
    if len(data) > 8 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Image trop lourde (max 8 Mo)")
    ctype = sniff_image(data)
    if not ctype:
        raise HTTPException(status_code=400, detail="Image uniquement (JPEG, PNG, WebP, GIF ou AVIF)")
    path = f"{APP_NAME}/products/{uuid.uuid4()}.{IMAGE_TYPES[ctype]}"
    try:
        gridfs_id = await images_fs().upload_from_stream(path, data, metadata={"content_type": ctype})
    except Exception as e:
        logger.error(f"GridFS upload failed: {e}")
        raise HTTPException(status_code=502, detail="Échec de l'envoi de l'image")
    await db.files.insert_one({"id": str(uuid.uuid4()), "storage_path": path, "gridfs_id": gridfs_id,
                               "original_filename": (file.filename or "")[:200],
                               "content_type": ctype, "size": len(data), "is_deleted": False,
                               "uploaded_by": admin["user_id"], "created_at": now_iso()})
    await users_admin.log(db, admin, "file.upload", details={"label": path.rsplit("/", 1)[-1], "size": len(data)})
    return {"url": f"/api/files/{path}"}


ORDER_SORTS = {"new": [("created_at", -1)], "old": [("created_at", 1)],
               "total_desc": [("total", -1)], "total_asc": [("total", 1)]}


def order_filters(q: Optional[str] = None, date_from: Optional[str] = None, date_to: Optional[str] = None) -> dict:
    """The filters of the list of orders, except the status."""
    query: dict = {}
    if q and q.strip():
        rx = {"$regex": re.escape(q.strip()), "$options": "i"}
        query["$or"] = [{"number": rx}, {"email": rx}, {"customer.full_name": rx}, {"customer.phone": rx},
                        {"customer.city": rx}, {"items.name": rx}, {"items.ref": rx}, {"items.brand": rx}]
    if date_from or date_to:
        query["created_at"] = {**({"$gte": date_from} if date_from else {}),
                               **({"$lte": date_to + "T23:59:59.999999+00:00"} if date_to else {})}
    return query


@api_router.get("/admin/orders")
async def admin_orders(status: Optional[str] = None, sort: str = "new", filters: dict = Depends(order_filters), _: dict = Depends(orders_only)):
    query = {**filters, **({"status": status} if status else {})}
    orders = await db.orders.find(query, {"_id": 0}).sort(ORDER_SORTS.get(sort, ORDER_SORTS["new"])).to_list(500)
    return await team_orders(orders)


async def team_orders(orders: List[dict]) -> List[dict]:
    """Orders as the back-office shows them: references, risk of the client, credit asked for."""
    asked = await credits.requests_of(db, [o["id"] for o in orders])
    return [{**with_refs(o), **({"credit_request": asked[o["id"]]} if o["id"] in asked else {})} for o in await risk.attach(db, orders)]


@api_router.get("/admin/orders/summary")
async def admin_orders_summary(filters: dict = Depends(order_filters), _: dict = Depends(orders_only)):
    """`counts`, `total`: the whole shop. `shown`: {status: {n, amount}} of the orders the search and the dates keep."""
    async def by_status(flt: dict) -> dict:
        found = {d["_id"]: d async for d in db.orders.aggregate([
            {"$match": flt}, {"$group": {"_id": "$status", "n": {"$sum": 1}, "amount": {"$sum": "$total"}}}])}
        return {s: {"n": found.get(s, {}).get("n", 0), "amount": purchases.money(found.get(s, {}).get("amount"))} for s in ORDER_STATUSES}
    everything = await by_status({})
    return {"counts": {s: x["n"] for s, x in everything.items()}, "total": sum(x["n"] for x in everything.values()),
            "shown": await by_status(filters) if filters else everything,
            "notifications": notify.config()}


STOCK_HOLDING_STATUSES = {"confirmee", "en_preparation", "expediee", "livree"}


def _holds_stock(order: dict) -> bool:
    # Orders created before this rule took their stock at creation: they hold it unless cancelled.
    return order.get("stock_taken", order["status"] != "annulee")


async def _restock(order: dict, sign: int, by: str = "system", note: str = "") -> None:
    """sign=+1 puts back the units the order still holds (cancel / back to pending / deletion); sign=-1 takes them
    (confirm), all or nothing. Units already returned are left out, so they are never put back twice."""
    units = {pid: sign * n for pid, n in stock.held_units(order).items()}
    short = await stock.move_all(db, units, "annulation" if sign > 0 else "vente", by, order=order, note=note)
    if short:
        name = next((i["name"] for i in order["items"] if i["product_id"] == short), short)
        raise HTTPException(status_code=400, detail=f"Stock insuffisant pour confirmer : {name}")


async def current_costs(order: dict) -> dict:
    """{product_id: purchase price} at the time the order is confirmed: a later price does not change past profits."""
    ids = list({i["product_id"] for i in order["items"]})
    return {p["id"]: p["purchase_price"] async for p in db.products.find({"id": {"$in": ids}}, {"_id": 0, "id": 1, "purchase_price": 1})
            if p.get("purchase_price") is not None}


@api_router.patch("/admin/orders/{order_id}/status")
async def set_order_status(order_id: str, body: StatusIn, admin: dict = Depends(orders_only)):
    if body.status not in ORDER_STATUSES:
        raise HTTPException(status_code=400, detail="Statut invalide")
    current = await db.orders.find_one({"id": order_id}, {"_id": 0})
    if not current:
        raise HTTPException(status_code=404, detail="Commande introuvable")
    if current["status"] == body.status:
        return with_refs(current)
    return await change_order_status(current, body, admin)


async def change_order_status(current: dict, body: StatusIn, admin: dict) -> dict:
    """Stock, loyalty, history, audit and client notification of a status change, from the back-office or from a
    WhatsApp command. Refused if the order is no longer as `current`."""
    order_id = current["id"]
    if body.status == "annulee" and (reason := await credits.hold(db, order_id)):
        raise HTTPException(status_code=409, detail=reason)
    if current.get("cash_collected") and body.status != "livree":  # else it could be shipped, and paid twice
        raise HTTPException(status_code=409, detail="Cette commande est encaissée : annule d'abord l'encaissement")
    had, want = _holds_stock(current), body.status in STOCK_HOLDING_STATUSES
    move = -1 if want and not had else (+1 if had and not want else 0)
    by = admin.get("email") or "admin"
    if move:
        await _restock(current, move, by)
    # Reactivating a cancelled order takes its points again: done first, so a short balance refuses the change
    used = (current.get("loyalty") or {}).get("points_used", 0)
    retake = current["status"] == "annulee" and used > 0
    if retake:
        try:
            await loyalty.move_order_points(db, current, "redeemed", used, by=by, cause="Commande réactivée")
        except loyalty.LoyaltyError as exc:
            if move:
                await _restock(current, -move, by, "Changement de statut refusé")
            raise HTTPException(status_code=409, detail=f"Impossible de réactiver avec la réduction fidélité : {exc.detail}")
    if current["status"] == "annulee" and current.get("promo"):
        try:
            await promos.take(db, current["promo"], order_id, current["user_id"])
        except promos.PromoError as exc:
            if move:
                await _restock(current, -move, by, "Changement de statut refusé")
            if retake:
                await loyalty.move_order_points(db, current, "redeemed", 0, by=by, cause="Réactivation annulée")
            raise HTTPException(status_code=409, detail=f"Impossible de réactiver : {exc.detail}")
    entry = {"status": body.status, "at": now_iso(), "by": by}
    o = await db.orders.find_one_and_update(
        {"id": order_id, "status": current["status"]},
        {"$set": {"status": body.status, "stock_taken": want, **({"costs": await current_costs(current)} if move < 0 else {})}, "$push": {"history": entry},
         **({"$unset": {"client_action": ""}} if current.get("client_action") == "annulee" else {})},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not o:  # changed concurrently: undo our stock move
        if move:
            await _restock(current, -move, by, "Commande modifiée entre-temps")
        if retake:
            await loyalty.move_order_points(db, current, "redeemed", 0, by=by, cause="Réactivation annulée")
        now = await db.orders.find_one({"id": order_id}, {"_id": 0, "status": 1}) or {"status": "annulee"}
        if current["status"] == "annulee" and now["status"] == "annulee":
            await promos.give_back(db, current.get("promo"), order_id, current.get("user_id"))
        raise HTTPException(status_code=409, detail="La commande a été modifiée entre-temps, recharge la page")
    if body.status == "annulee":
        await promos.give_back(db, o.get("promo"), order_id, o.get("user_id"))
        await credits.close_for_order(db, order_id, by, "Commande annulée")
        o.pop("credit", None)
    await sync_loyalty(o, by=by, cause=f"Statut : {body.status}")
    await users_admin.log(db, admin, "order.status", order_client(o),
                          {"order_id": order_id, "number": o.get("number"), "from": current["status"], "to": body.status})
    if body.status == "livree":
        await ask_for_review(o)
    if body.notify and notify.client_channels(o):
        sent = await run_notifications(notify.notify_client, o, body.status)
        o = await db.orders.find_one_and_update({"id": order_id}, {"$push": {"notifications": {"$each": sent}}},
                                                projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    return with_refs(o)


@api_router.post("/admin/orders", status_code=201)
async def admin_create_order(body: AdminOrderIn, admin: dict = Depends(orders_only)):
    """An order entered by the shop for a client who has no account (phone, WhatsApp, shop counter).

    It belongs to no user: no client space, no loyalty points, no review request. Prices, availability,
    stock and delivery fee follow the same rules as an order placed on the site. An admin can also sell a product no longer on sale,
    or enter a sale already made (`sold`): the order is then confirmed at once, and the stock left does not move.
    Created from a pre-order (`preorder_id`), it belongs to the client of the request, if they have an account."""
    pre = await preorders.get(db, body.preorder_id) if body.preorder_id else None
    if pre:
        preorders.check_convertible(pre, {i.product_id for i in body.items})
    point = await pickup_points.choose(db, body.delivery, body.relay_id, body.customer.city)
    gone, manager = order_edit.gone([i.model_dump() for i in body.items]), users_admin.has(admin, "products.manage")
    if gone and not manager:
        raise HTTPException(status_code=403, detail="Seul un admin peut ajouter un article déjà vendu")
    if gone and not body.confirm:
        raise HTTPException(status_code=409, detail="Une commande avec un article déjà vendu se crée directement en « Confirmée »")
    items, subtotal = await priced_items(body.items, manager, gone)
    customer = await checked_customer(body.customer, point)
    by, created = _by(admin), now_iso()
    order = {
        "id": str(uuid.uuid4()), "number": await new_order_number(), "user_id": pre["user_id"] if pre else None,
        "email": body.email.strip().lower(), "items": items, "customer": customer, **order_totals(subtotal, None, point=point), "pickup_point": point,
        "loyalty": None, "phone_key": risk.phone_key(customer["phone"]), "payment": "cash_on_delivery", "status": "en_attente", "created_at": created,
        "history": [{"status": "en_attente", "at": created, "by": by, "action": "creee_admin"}],
        "admin_note": body.admin_note.strip(), "notifications": [], "stock_taken": False,
        "source": "admin", "created_by": by, **consent_record(body.whatsapp_consent, customer["phone"], "admin", by),
    }
    if pre:  # claimed first: a double click cannot create two orders from the same request
        order["preorder"] = {"id": pre["id"], "number": pre["number"]}
        await preorders.change(db, pre, "convertie", by, {"order": {"id": order["id"], "number": order["number"]}})
    outside = None
    try:
        if body.confirm:  # taken now, as a confirmation would (refused if the stock is short)
            outside = await release_gone(gone, by, order)
            await _restock(order, -1, by)
            order.update(status="confirmee", stock_taken=True)
            order["costs"] = await current_costs(order)
            order["history"].append({"status": "confirmee", "at": created, "by": by})
        await db.orders.insert_one(dict(order))
    except Exception:
        if order["stock_taken"]:
            await _restock(order, +1, by, "Commande non enregistrée")
        if outside is not None:
            await release_gone(gone, by, order, outside)
        if pre:
            await preorders.release(db, pre)
        raise
    await users_admin.log(db, admin, "order.create", order_client(order),
                          {"order_id": order["id"], "number": order["number"], "status": order["status"],
                           "total": order["total"], "customer": customer["full_name"], **({"preorder": pre["number"]} if pre else {})})
    if body.notify and notify.client_channels(order):
        sent = await run_notifications(notify.notify_client, order, order["status"])
        await db.orders.update_one({"id": order["id"]}, {"$push": {"notifications": {"$each": sent}}})
        order["notifications"] = sent
    return with_refs((await risk.attach(db, [order]))[0])


# ---------- Articles of an order changed by the shop (order_edit.py) ----------
class EditedLineIn(BaseModel):
    index: Optional[int] = Field(default=None, ge=0)  # the line of the order; none = an article added
    product_id: str = Field(default="", max_length=64)
    qty: int = Field(ge=1, le=50)
    option: str = Field(default="", max_length=80)
    sold: bool = False  # an article added that had already left the stock: the units left are not touched


class OrderItemsIn(BaseModel):
    items: List[EditedLineIn] = Field(min_length=1, max_length=order_edit.MAX_LINES)
    seen: float  # the total the person had on the screen, and the number of articles
    seen_units: int
    reason: str = Field(default="", max_length=300)
    notify: bool = False
    dry_run: bool = False  # only works out the new amounts


async def edited_order(o: dict, body: OrderItemsIn) -> dict:
    """The order with its new articles and every amount that depends on them, not saved: {items, promo, totals, changes, moves}."""
    order_edit.check_open(o)
    if abs(o["total"] - body.seen) > 0.0005 or sum(i["qty"] for i in o["items"]) != body.seen_units:
        raise HTTPException(status_code=409, detail="La commande a été modifiée entre-temps, recharge la page")
    lines = [x.model_dump() for x in body.items]
    added = {(x["product_id"], x["qty"], x["option"]): await order_line(x["product_id"], x["qty"], x["option"], any_status=True) for x in lines if x["index"] is None}
    items = order_edit.new_items(o, lines, lambda *key: dict(added[key]))
    subtotal, point = sum(i["price"] * i["qty"] for i in items), o.get("pickup_point")
    promo = o.get("promo") and promos.snapshot(o["promo"], subtotal)
    totals = order_totals(subtotal, o.get("loyalty"), promo, o.get("admin_discount_rule"), point)
    if abs(delivery_for(o["subtotal"], point) - o["delivery_fee"]) > 0.0005:  # a fee that was not the usual one stays as it is
        totals["total"] = round(totals["total"] - totals["delivery_fee"] + o["delivery_fee"], 3)
        totals["delivery_fee"] = o["delivery_fee"]
    credit = o.get("credit")
    if credit and totals["total"] < credit["amount"]:
        raise HTTPException(status_code=409, detail=f"Le nouveau total ({credits.dt(totals['total'])}) serait inférieur au crédit {credit['number']} ({credits.dt(credit['amount'])}) : "
                                                    "annule ou détache d'abord ce crédit")
    try:
        await credits.check_parcels(db, {**o, **totals})
    except credits.CreditError as exc:
        raise HTTPException(status_code=409, detail=exc.detail if o["status"] != "livree" else
                            "Le transporteur a déjà encaissé cette commande : crée une nouvelle commande pour les articles ajoutés, ou enregistre un retour")
    moves = order_edit.moves(stock.held_units(o), stock.held_units({"items": items}))
    names = {i["product_id"]: i["name"] for i in items}
    gone = order_edit.gone(lines)
    if gone and not _holds_stock(o):  # it would be asked for again when the order is confirmed
        raise HTTPException(status_code=409, detail="Confirme d'abord la commande pour y ajouter un article déjà vendu")
    for pid, n in moves.items():  # said before anything moves; taken for good, all or nothing, when it is saved
        # an order not confirmed yet holds nothing: all its units must be there
        need = -n - gone.get(pid, 0) if _holds_stock(o) else stock.held_units({"items": items}).get(pid, 0)
        if n < 0 and need > 0 and not await db.products.find_one({"id": pid, "stock": {"$gte": need}}, {"_id": 1}):
            raise HTTPException(status_code=409, detail=f"Stock insuffisant pour {names[pid]}")
    return {"items": items, "promo": promo, "totals": totals, "changes": order_edit.changes(o, lines, items), "moves": moves if _holds_stock(o) else {}, "gone": gone}


async def sold_twice(order_id: str, gone: dict) -> List[str]:
    """Articles said to be already sold whose every unit is already in the sales of other orders."""
    out, sales = [], await purchases.sales_by_product(db, gone)
    async for p in db.products.find({"id": {"$in": list(gone)}}, {"_id": 0}):
        found = [s for s in sales.get(p["id"], []) if s["sold"] > 0]
        others = [s["number"] for s in found if s["order_id"] != order_id]
        bought = p.get("purchase_qty")
        free = (bought or 0) - max(0, p.get("stock") or 0) - sum(s["sold"] for s in found)  # those sold outside the site are free: they join the order
        if others and (bought is None or free < gone[p["id"]]):
            out.append(f"{p['name']} est déjà dans une autre vente ({', '.join(dict.fromkeys(others[:3]))}) : vérifie que ce n'est pas la même pièce")
    return out


async def release_gone(gone: dict, by: str, order: dict, done: Optional[dict] = None) -> dict:
    """Units that had left the stock without an order, about to be taken by this one: written back in the stock, and taken off the sales
    outside the site, so they are counted once. Returns what was taken off; given back as `done`, undoes it all."""
    if done is not None:
        await stock.move_all(db, {p: -n for p, n in gone.items()}, "correction", by, order=order, note="Modification non enregistrée")
        for pid, n in done.items():
            await db.products.update_one({"id": pid}, {"$inc": {"purchase_sold": n}})
        return {}
    outside = {}
    for pid, n in gone.items():
        p = await db.products.find_one({"id": pid}, {"_id": 0, "purchase_sold": 1}) or {}
        k = min(n, p.get("purchase_sold") or 0)
        if k and (await db.products.update_one({"id": pid, "purchase_sold": {"$gte": k}}, {"$inc": {"purchase_sold": -k}})).modified_count:
            outside[pid] = k
    await stock.move_all(db, gone, "correction", by, order=order, note="Déjà vendu, rattaché à la commande")
    return outside


@api_router.get("/admin/orders/products")
async def products_for_order(q: str = Query("", max_length=80), ids: List[str] = Query(default=[], max_length=order_edit.MAX_LINES), admin: dict = Depends(orders_only)):
    """Products to put in an order, on sale or not, with their real stock. `ids`: these ones, else a search."""
    if not ids and len(q.strip()) < 2:
        return []
    rx = {"$regex": re.escape(q.strip()), "$options": "i"}
    docs = await db.products.find({"id": {"$in": ids}} if ids else {"$or": [{f: rx} for f in ("name", "name_ar", "brand", "sku")]}, {"_id": 0}).sort("created_at", -1).to_list(200)
    rows = [{**{k: v for k, v in public_view(p).items() if k in ("id", "sku", "name", "brand", "price", "options", "images")}, "stock": p.get("stock") or 0,
             "status": "archived" if p.get("is_deleted") else p.get("status") or "active", "outside": p.get("purchase_sold") or 0} for p in docs]
    return rows if ids else sorted(rows, key=lambda p: (p["status"] != "active", p["stock"] <= 0))[:20]


@api_router.put("/admin/orders/{order_id}/items")
async def edit_order_items(order_id: str, body: OrderItemsIn, admin: dict = Depends(orders_only)):
    """Adds, changes or takes off articles. The stock, the discounts, the points, the credit and what is left to collect follow."""
    o = await db.orders.find_one({"id": order_id}, {"_id": 0})
    if not o:
        raise HTTPException(status_code=404, detail="Commande introuvable")
    new = await edited_order(o, body)
    after = {**o, "items": new["items"], "promo": new["promo"], **new["totals"]}
    if body.dry_run:
        return {**new["totals"], "changes": new["changes"], "cash_due": settlements.cash_due(after), "points": loyalty.order_points(after) if o.get("user_id") else 0,
                "before": {k: o.get(k) or 0 for k in ("subtotal", "delivery_fee", "loyalty_discount", "promo_discount", "admin_discount", "total")},
                "stock": sum(abs(n) for n in new["moves"].values()), "warnings": await sold_twice(order_id, new["gone"])}
    if not new["changes"]:
        raise HTTPException(status_code=400, detail="Aucun changement à enregistrer")
    by, reason, rule, total = _by(admin), body.reason.strip(), o.get("admin_discount_rule"), new["totals"]["total"]
    taken, back = ({p: n for p, n in new["moves"].items() if (n < 0) == less} for less in (True, False))
    gone = new["gone"]
    outside = await release_gone(gone, by, o)
    if short := await stock.move_all(db, taken, "vente", by, order=o, note="Commande modifiée"):
        await release_gone(gone, by, o, outside)
        raise HTTPException(status_code=409, detail=f"Stock insuffisant pour {next(i['name'] for i in new['items'] if i['product_id'] == short)}")
    fields = {"items": new["items"], "promo": new["promo"], **new["totals"]}
    if _holds_stock(o):  # the articles already there keep the purchase price of the day they were confirmed
        fields["costs"] = {**await current_costs(after), **(o.get("costs") or {})}
    push = {"edits": order_edit.entry(o, new["changes"], total, reason, by)}
    if rule and new["totals"]["admin_discount"] != (o.get("admin_discount") or 0):
        push["discount_log"] = discounts.entry("recalculee", rule, new["totals"]["admin_discount"], o["total"], total, by, "Articles de la commande modifiés")
    # The order as it was read: a payment, a credit, a parcel or another change may be saved at the same moment
    out = await db.orders.find_one_and_update(
        {"id": order_id, "status": o["status"], "items": o["items"], "total": o["total"], "cash_collected": None, "credit.amount": (o.get("credit") or {}).get("amount")},
        {"$set": fields, "$push": push}, projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not out:
        await stock.move_all(db, {p: -n for p, n in taken.items()}, "annulation", by, order=o, note="Modification non enregistrée")
        await release_gone(gone, by, o, outside)
        raise HTTPException(status_code=409, detail="La commande a été modifiée entre-temps, recharge la page")
    await stock.move_all(db, back, "annulation", by, order=o, note="Commande modifiée")
    await db.credits.update_many({"active_order_id": order_id}, {"$set": {"order_total": total}})
    await sync_loyalty(out, by=by, cause="Articles de la commande modifiés")
    await users_admin.log(db, admin, "order.items", order_client(out), {
        "order_id": order_id, "number": o.get("number"), "changes": new["changes"][:20], "total_before": o["total"], "total_after": total, "reason": reason})
    if body.notify and notify.client_channels(out):
        sent = await run_notifications(notify.notify_client, out, out["status"])
        out = await db.orders.find_one_and_update({"id": order_id}, {"$push": {"notifications": {"$each": sent}}}, projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    return with_refs(out)


# ---------- Collected at the shop or at a relay point (pickup_points.py) ----------
class PickupShopIn(BaseModel):
    enabled: bool
    address: str = Field(min_length=4, max_length=200)
    gouvernorat: str
    phone: str = Field(default="", max_length=30)
    hours: str = Field(default="", max_length=200)


class RelayPointIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    gouvernorat: str
    address: str = Field(min_length=4, max_length=200)
    fee: float = Field(ge=0, le=1000)
    phone: str = Field(default="", max_length=30)
    hours: str = Field(default="", max_length=200)
    delegation: str = Field(default="", max_length=80)
    locality: str = Field(default="", max_length=80)
    locality_id: Optional[int] = Field(default=None, ge=1)  # First Delivery locality: the carrier can then bring the parcel there
    active: bool = True


pickup_settings_only = require_permission("settings.manage")


async def pickup_fields(body: BaseModel) -> dict:
    values = {k: v.strip() if isinstance(v, str) else v for k, v in body.model_dump().items()}
    if values["gouvernorat"] not in GOUVERNORATS:
        raise HTTPException(status_code=400, detail="Gouvernorat invalide")
    if len(values["address"]) < 4 or len(values.get("name", "ok")) < 2:
        raise HTTPException(status_code=400, detail="Indique le nom et l'adresse")
    if "fee" in values:
        values["fee"] = settlements.money(values["fee"])
        values["locality_id"] = await fd.check_locality(db, values["locality_id"], values["gouvernorat"])
    return values


async def pickup_saved(admin: dict, label: str) -> dict:
    await users_admin.log(db, admin, "settings.update", details={"label": label})
    return await pickup_points.overview(db)


@api_router.get("/pickup-points")
async def offered_pickup_points():
    """For the order forms: the shop, if clients can collect there, and the relay points in use."""
    return await pickup_points.offered(db)


@api_router.get("/admin/orders/pickup-points")
async def get_pickup_points(_: dict = Depends(orders_only)):
    return await pickup_points.overview(db)


@api_router.put("/admin/settings/pickup/shop")
async def save_pickup_shop(body: PickupShopIn, admin: dict = Depends(pickup_settings_only)):
    await pickup_points.save_shop(db, await pickup_fields(body))
    return await pickup_saved(admin, f"Retrait en boutique {'activé' if body.enabled else 'désactivé'}")


@api_router.post("/admin/settings/pickup/relays", status_code=201)
async def add_relay_point(body: RelayPointIn, admin: dict = Depends(pickup_settings_only)):
    values = await pickup_fields(body)
    await pickup_points.save_relay(db, values)
    return await pickup_saved(admin, f"Point relais ajouté : {values['name']} ({values['gouvernorat']}, {values['fee']:g} DT)")


@api_router.put("/admin/settings/pickup/relays/{relay_id}")
async def update_relay_point(relay_id: str, body: RelayPointIn, admin: dict = Depends(pickup_settings_only)):
    values = await pickup_fields(body)
    await pickup_points.save_relay(db, values, relay_id)
    return await pickup_saved(admin, f"Point relais modifié : {values['name']} ({values['gouvernorat']}, {values['fee']:g} DT)")


@api_router.delete("/admin/settings/pickup/relays/{relay_id}")
async def delete_relay_point(relay_id: str, admin: dict = Depends(pickup_settings_only)):
    r = await pickup_points.delete_relay(db, relay_id)
    return await pickup_saved(admin, f"Point relais supprimé : {r['name']} ({r['gouvernorat']})")


# ---------- Links page and its QR code (digital_links.py) ----------
class DigitalLinkIn(BaseModel):
    id: Optional[str] = Field(default=None, max_length=40)
    platform: str = Field(max_length=20)
    title: str = Field(min_length=1, max_length=40)
    description: str = Field(default="", max_length=120)
    url: str = Field(min_length=1, max_length=500)
    active: bool = True


class DigitalLinksIn(BaseModel):
    items: List[DigitalLinkIn] = Field(max_length=digital_links.MAX_LINKS)
    version: int = Field(ge=0)  # the one the list was read with


class LinkEventIn(BaseModel):
    type: Literal["view", "click"]
    link: Optional[str] = Field(default=None, max_length=40)
    source: Optional[str] = Field(default=None, max_length=100)
    touch: bool = False


@api_router.get("/links")
async def public_links(response: Response):
    links = await digital_links.public(db)
    # Served by Vercel's cache: the page opens at once after a scan, and a change shows within a minute or so
    response.headers["Cache-Control"] = "public, max-age=0, s-maxage=30, stale-while-revalidate=600"
    return links


@api_router.post("/links/event", status_code=204)
async def link_event(body: LinkEventIn, request: Request):
    ip = rate_limit.client_ip(request)
    await rate_limit.enforce(db, f"links:{ip}", digital_links.EVENTS_PER_MINUTE)
    await digital_links.record(db, body.type, body.link, body.source, request.headers.get("user-agent", "")[:400], ip, body.touch)
    return Response(status_code=204)


@api_router.get("/admin/links")
async def admin_links(_: dict = Depends(require_permission("settings.manage"))):
    return await digital_links.overview(db)


@api_router.put("/admin/links")
async def save_links(body: DigitalLinksIn, admin: dict = Depends(require_permission("settings.manage"))):
    saved = await digital_links.save(db, [i.model_dump() for i in body.items], body.version)
    shown = [i["title"] for i in saved["items"] if i["active"]]
    await users_admin.log(db, admin, "settings.update", details={"label": f"Page de liens : {', '.join(shown) or 'aucun lien affiché'}"})
    return saved


@api_router.get("/admin/links/stats")
async def links_stats(start: str = Query(pattern=DATE_RX), end: str = Query(pattern=DATE_RX),
                      _: dict = Depends(require_permission("settings.manage"))):
    try:
        days = (datetime.strptime(end, "%Y-%m-%d") - datetime.strptime(start, "%Y-%m-%d")).days
    except ValueError:
        raise HTTPException(status_code=400, detail="Date invalide")
    if not 0 <= days <= 1100:
        raise HTTPException(status_code=400, detail="Choisis une période de trois ans au plus")
    return await digital_links.stats(db, start, end)


# ---------- Discount given by the shop (discounts.py) ----------
class DiscountReasonIn(BaseModel):
    reason: str = Field(min_length=3, max_length=300)


class DiscountIn(DiscountReasonIn):
    type: Literal["fixe", "pourcent"]
    value: float = Field(gt=0, le=1000000)


async def discount_done(admin: dict, o: dict) -> dict:
    e = o["discount_log"][-1]
    await sync_loyalty(o, by=_by(admin), cause="Remise sur la commande")
    await users_admin.log(db, admin, "order.discount", order_client(o), {"order_id": o["id"], "number": o.get("number"), **{
        k: e[k] for k in ("action", "type", "value", "amount", "total_before", "total_after", "reason")}})
    return with_refs(o)


@api_router.post("/admin/orders/{order_id}/discount")
async def set_discount(order_id: str, body: DiscountIn, admin: dict = Depends(discounts_only)):
    return await discount_done(admin, await discounts.change(db, order_id, {"type": body.type, "value": body.value}, body.reason.strip(), _by(admin)))


@api_router.post("/admin/orders/{order_id}/discount/remove")
async def remove_discount(order_id: str, body: DiscountReasonIn, admin: dict = Depends(discounts_only)):
    return await discount_done(admin, await discounts.change(db, order_id, None, body.reason.strip(), _by(admin)))


async def private_document(file: UploadFile) -> tuple:
    """(content, type) of a PDF or an image sent by the team."""
    data = await file.read(credits.MAX_FILE_BYTES + 1)
    if len(data) > credits.MAX_FILE_BYTES:
        raise HTTPException(status_code=400, detail="Fichier trop lourd (max 4 Mo)")
    ctype = "application/pdf" if data[:5] == b"%PDF-" else sniff_image(data)
    if not ctype:
        raise HTTPException(status_code=400, detail="Document en PDF ou en image uniquement (JPEG, PNG, WebP, GIF ou AVIF)")
    return data, ctype


def private_response(a: dict, data: bytes) -> Response:
    return Response(data, media_type=a["type"], headers={
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff", "Content-Security-Policy": "default-src 'none'; sandbox",
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(a['name'], safe='')}"})


@api_router.post("/admin/orders/{order_id}/discount/files", dependencies=SENSITIVE)
async def add_discount_file(order_id: str, file: UploadFile = File(...), admin: dict = Depends(discounts_only)):
    data, ctype = await private_document(file)
    return with_refs(await discounts.attach(db, order_id, file.filename or "", ctype, data, _by(admin)))


@api_router.get("/admin/orders/{order_id}/discount/files/{file_id}")
async def read_discount_file(order_id: str, file_id: str, _: dict = Depends(discounts_only)):
    return private_response(*await discounts.read_document(db, order_id, file_id))


# ---------- Pre-orders (preorders.py) ----------
class PreorderContactIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    phone: str = Field(pattern=r"^[0-9+\s]{8,20}$")
    city: str = Field(max_length=40)  # the gouvernorat


class PreorderIn(BaseModel):
    """A product of the shop that is out of stock."""
    product_id: str = Field(max_length=64)
    option: str = Field(default="", max_length=80)  # typed freely: the size wanted may not be one of the product's
    qty: int = Field(default=1, ge=1, le=50)
    customer: PreorderContactIn
    note: str = Field(default="", max_length=1000)


class WebLinkIn(BaseModel):
    url: str = Field(max_length=2000, pattern=r"^[Hh][Tt][Tt][Pp][Ss]?://[^\s/]+\S*$")  # opened by the shop: http(s) only


OPTIONAL_LINK = r"^$|^[Hh][Tt][Tt][Pp][Ss]?://[^\s/]+\S*$"


class WebItemIn(BaseModel):
    url: str = Field(default="", max_length=2000, pattern=OPTIONAL_LINK)  # may be missing from a cart, or when the shop enters it
    name: str = Field(min_length=2, max_length=200)
    option: str = Field(default="", max_length=120)  # size, colour...
    qty: int = Field(default=1, ge=1, le=50)
    site_price: Optional[float] = Field(default=None, gt=0, le=1_000_000)  # of one piece, as seen on the site
    site_currency: str = Field(default="", pattern=r"^([A-Z]{3})?$")
    image: str = Field(default="", max_length=500, pattern=preorders.PHOTO_RX)  # shown to the team: only from the site itself


class WebCartIn(BaseModel):
    site: Literal[preorders.SITES] = "autre"
    cart_url: str = Field(default="", max_length=2000, pattern=OPTIONAL_LINK)  # the cart or the list the client shares


class WebPreorderIn(WebCartIn):
    """Articles of other sites: the shop answers with an offer."""
    items: List[WebItemIn] = Field(min_length=1, max_length=link_reader.MAX_CART)
    customer: PreorderContactIn
    note: str = Field(default="", max_length=1000)


class WebItemsIn(WebCartIn):
    items: List[WebItemIn] = Field(min_length=1, max_length=link_reader.MAX_CART)


class PreorderPricingIn(BaseModel):
    rates: Dict[Literal[preorders.CURRENCIES], float]  # dinars asked for one unit
    exchange: Dict[Literal[preorders.CURRENCIES], float] = Field(default_factory=dict)  # dinars one unit is worth
    service_percent: float = Field(default=0, ge=0, le=200)
    delivery_fee: float = Field(default=0, ge=0, le=10000)


class AdminPreorderIn(WebCartIn):
    """Entered by the shop for a client: a product of the shop (`product_id`), or else articles to quote (`items`)."""
    user_id: Optional[str] = Field(default=None, max_length=64)  # the client's account; None = no account
    email: str = Field(default="", max_length=200, pattern=r"^(|[^@\s]+@[^@\s]+\.[^@\s]+)$")  # without an account
    product_id: Optional[str] = Field(default=None, max_length=64)
    option: str = Field(default="", max_length=80)
    qty: int = Field(default=1, ge=1, le=50)
    items: List[WebItemIn] = Field(default=[], max_length=link_reader.MAX_CART)
    customer: PreorderContactIn
    note: str = Field(default="", max_length=1000)
    admin_note: str = Field(default="", max_length=2000)


class OfferAnswerIn(BaseModel):
    offer_id: str = Field(max_length=64)  # the offer the client is looking at: a newer one refuses the answer
    accept: bool


class OfferIn(BaseModel):
    prices: List[Optional[float]] = Field(min_length=1, max_length=link_reader.MAX_CART)  # unit price of each article, None = cannot be found
    delivery_fee: float = Field(default=0, ge=0, le=10000)
    eta: str = Field(pattern=DATE_RX)
    message: str = Field(default="", max_length=1000)


class PreorderStatusIn(BaseModel):
    status: str = Field(max_length=20)


def preorder_contact(c: PreorderContactIn) -> dict:
    if c.city not in GOUVERNORATS:
        raise HTTPException(status_code=400, detail="Gouvernorat invalide")
    return {"full_name": c.full_name.strip(), "phone": c.phone.strip(), "city": c.city}


async def log_preorder(admin: dict, action: str, p: dict, **extra) -> None:
    await users_admin.log(db, admin, action, {"user_id": p["user_id"], "email": p["email"]},
                          {"preorder_id": p["id"], "number": p["number"], **extra})


async def preorder_product(product_id: str) -> dict:
    p = await db.products.find_one({"id": product_id, **NOT_ARCHIVED}, {"_id": 0})
    p = p and public_view(p)
    if not p or not p["available"]:
        raise HTTPException(status_code=400, detail="Ce produit n'est plus proposé à la vente")
    return p


def preorder_item(p: dict, option: str, qty: int) -> dict:
    option = option.strip()
    if p["options"] and not option:
        raise HTTPException(status_code=400, detail="Indique la taille ou l'option souhaitée")
    return {"product_id": p["id"], "ref": p["sku"], "name": p["name"], "brand": p["brand"], "price": p["price"],
            "image": (p["images"] or [""])[0], "option": option, "qty": qty}


async def web_request(body: WebCartIn) -> tuple:
    """(articles, {site, cart_url, estimate}) of a request about another site. The estimate is worked out here, never taken from the client."""
    if body.cart_url and body.site != "autre" and preorders.site_of(body.cart_url) != body.site:
        raise HTTPException(status_code=400, detail=f"Ce lien n'est pas un lien {body.site.capitalize()}")
    items = []
    for i in body.items:
        if i.site_price and not i.site_currency:
            raise HTTPException(status_code=400, detail="Indique la devise des prix")
        items.append({**i.model_dump(), "name": i.name.strip(), "option": i.option.strip(), "site_currency": i.site_currency if i.site_price else ""})
    return items, {"site": body.site, "cart_url": body.cart_url, "estimate": preorders.estimate(items, await preorders.pricing(db))}


@api_router.post("/preorders", status_code=201)
async def create_preorder(body: PreorderIn, member: dict = Depends(current_member)):
    await rate_limit.enforce(db, f"preorder:{member['user_id']}", preorders.PER_MINUTE)
    p = await preorder_product(body.product_id)
    if p["stock"] > 0:
        raise HTTPException(status_code=409, detail="Ce produit est de nouveau en stock : tu peux le commander")
    item = preorder_item(p, body.option, body.qty)
    doc = await preorders.create(db, "stock", member, [item], preorder_contact(body.customer), body.note)
    await run_notifications(notify.notify_preorder, doc, "Nouvelle précommande")
    return preorders.client_view(doc)


@api_router.post("/preorders/web", status_code=201)
async def create_web_preorder(body: WebPreorderIn, member: dict = Depends(current_member)):
    await rate_limit.enforce(db, f"preorder:{member['user_id']}", preorders.PER_MINUTE)
    # The shop must be able to find the articles: a link each, or the cart; on Amazon, which shares no cart, the names are enough
    if body.site != "amazon" and not (body.site == "shein" and body.cart_url) and not all(i.url for i in body.items):
        raise HTTPException(status_code=400, detail="Colle le lien de ton panier SHEIN" if body.site == "shein" else "Colle le lien de chaque article")
    items, extra = await web_request(body)
    doc = await preorders.create(db, "web", member, items, preorder_contact(body.customer), body.note, extra=extra)
    await run_notifications(notify.notify_preorder, doc, "Nouvelle demande de devis")
    return preorders.client_view(doc)


async def limit_readings(member: dict, per_minute: int = link_reader.PER_MINUTE) -> None:
    """Links and screenshots count together: they share the AI's quota. The team reads the carts of many clients."""
    more = 5 if users_admin.has(member, "orders.manage") else 1
    await rate_limit.enforce(db, f"link:{member['user_id']}", per_minute * more)
    await rate_limit.enforce(db, f"link-day:{member['user_id']}", link_reader.PER_DAY * more, 86400)


async def read_shot_file(file: UploadFile) -> tuple:
    data = await file.read(product_vision.MAX_PHOTO_BYTES + 1)
    ctype = sniff_image(data)
    if ctype not in product_vision.PHOTO_TYPES or len(data) > product_vision.MAX_PHOTO_BYTES:
        raise HTTPException(status_code=400, detail="Capture trop lourde ou format non pris en charge (JPEG, PNG ou WebP)")
    return data, ctype


@api_router.get("/preorders/pricing")
async def preorder_pricing(_: dict = Depends(current_member)):
    """The rates behind the estimate shown while the client fills a cart. The exchange rates would show the margin: left out."""
    return {k: v for k, v in (await preorders.pricing(db)).items() if k != "exchange"}


@api_router.get("/admin/preorders/pricing")
async def admin_preorder_pricing(_: dict = Depends(orders_only)):
    return await preorders.pricing(db)


@api_router.get("/preorders/cart-address")
async def my_cart_address(url: str = Query(max_length=2000, pattern=r"^[Hh][Tt][Tt][Pp][Ss]?://[^\s/]+\S*$"), member: dict = Depends(current_member)):
    """The page of the client's own shared cart, to open it on a computer and copy it from there."""
    await rate_limit.enforce(db, f"cart-address:{member['user_id']}", preorders.PER_MINUTE)
    try:
        return {"url": await link_reader.cart_address(url)}
    except link_reader.LinkError:
        raise HTTPException(status_code=422, detail="Panier introuvable derrière ce lien : partage-le à nouveau depuis SHEIN")


@api_router.post("/preorders/web/read-cart")
async def read_web_cart(file: Optional[UploadFile] = File(None), text: str = Form("", max_length=link_reader.MAX_CART_TEXT), member: dict = Depends(current_member)):
    """The articles of a cart, from a screenshot or from the text copied on its page. Saves nothing."""
    if not file and len(text.strip()) < 10:
        raise HTTPException(status_code=400, detail="Ajoute une capture du panier, ou colle le texte de sa page")
    await limit_readings(member, link_reader.CART_PER_MINUTE)
    try:
        return await link_reader.read_cart(await ai_provider(), await read_shot_file(file) if file else None, text)
    except link_reader.AiDown as exc:  # the reason is for the team: a client can do nothing about it
        raise HTTPException(status_code=503, detail=f"Lecture impossible pour le moment. {exc}" if users_admin.has(member, "orders.manage")
                            else "La lecture automatique ne répond pas pour le moment : envoie seulement ton lien, ou ajoute les articles à la main")
    except link_reader.LinkError:
        raise HTTPException(status_code=422, detail=link_reader.UNREADABLE_CART)


@api_router.post("/preorders/web/read-shot")
async def read_web_shot(file: UploadFile = File(...), member: dict = Depends(current_member)):
    """Same as read_web_link, from a screenshot of the article. The picture is not kept."""
    await limit_readings(member)
    data, ctype = await read_shot_file(file)
    try:
        return await link_reader.read_shot(data, ctype, await ai_provider())
    except link_reader.LinkError:
        raise HTTPException(status_code=422, detail=link_reader.UNREADABLE_SHOT)


@api_router.post("/preorders/web/read")
async def read_web_link(body: WebLinkIn, member: dict = Depends(current_member)):
    """Proposes the name and the choices of an article from its link. Saves nothing."""
    await limit_readings(member)
    try:
        return await link_reader.read(body.url, await ai_provider())
    except link_reader.LinkError:
        raise HTTPException(status_code=422, detail=link_reader.UNREADABLE)


@api_router.get("/preorders/me")
async def my_preorders(member: dict = Depends(current_member)):
    docs = await db.preorders.find({"user_id": member["user_id"]}, {"_id": 0}).sort("created_at", -1).to_list(200)
    return [preorders.client_view(d) for d in docs]


@api_router.post("/preorders/{preorder_id}/answer")
async def answer_offer(preorder_id: str, body: OfferAnswerIn, member: dict = Depends(current_member)):
    doc = await preorders.get(db, preorder_id, member["user_id"])
    if doc["status"] != "offre":
        raise HTTPException(status_code=409, detail="Il n'y a pas d'offre en attente de ta réponse, recharge la page")
    doc = await preorders.change(db, doc, "acceptee" if body.accept else "refusee", "client", offer_id=body.offer_id)
    await notifications.close_offer(db, doc)
    await run_notifications(notify.notify_preorder, doc, "Offre acceptée" if body.accept else "Offre refusée")
    return preorders.client_view(doc)


@api_router.post("/preorders/{preorder_id}/cancel")
async def cancel_my_preorder(preorder_id: str, member: dict = Depends(current_member)):
    doc = await preorders.get(db, preorder_id, member["user_id"])
    if doc["status"] not in preorders.CANCELLABLE:
        raise HTTPException(status_code=409, detail="Cette précommande ne peut plus être annulée ici : contacte-nous")
    doc = await preorders.change(db, doc, "annulee", "client")
    await notifications.close_offer(db, doc)
    return preorders.client_view(doc)


@api_router.get("/admin/preorders")
async def admin_preorders(status: Literal[("", *preorders.STATUSES)] = "", kind: Literal[("", *preorders.KINDS)] = "",
                          site: Literal[("", *preorders.SITES)] = "", q: str = Query("", max_length=80), _: dict = Depends(orders_only)):
    return await preorders.listing(db, status, kind, q, site)


@api_router.put("/admin/preorders/pricing")
async def set_preorder_pricing(body: PreorderPricingIn, admin: dict = Depends(finance_only)):
    """Used by the next estimates: the ones already made keep the rates of their day."""
    if any(not 0 < r <= 1000 for r in (*body.rates.values(), *body.exchange.values())):
        raise HTTPException(status_code=400, detail="Un taux doit être supérieur à 0")
    await db.settings.update_one({"_id": preorders.PRICING_ID}, {"$set": body.model_dump()}, upsert=True)
    await users_admin.log(db, admin, "preorder.pricing", details={"label": " · ".join([*(f"1 {c} = {r:g} DT" for c, r in body.rates.items()), *(f"change {c} {r:g}" for c, r in body.exchange.items()), f"service {body.service_percent:g} %"])})
    return await preorders.pricing(db)


@api_router.get("/admin/preorders/cart-address")
async def preorder_cart_address(url: str = Query(max_length=2000, pattern=r"^[Hh][Tt][Tt][Pp][Ss]?://[^\s/]+\S*$"), _: dict = Depends(orders_only)):
    """The page of a shared cart behind its short link, for the team to open it on a computer."""
    try:
        return {"url": await link_reader.cart_address(url)}
    except link_reader.LinkError:
        raise HTTPException(status_code=422, detail="Panier introuvable derrière ce lien : il a peut-être expiré, demande un nouveau lien au client")


@api_router.put("/admin/preorders/{preorder_id}/items")
async def set_preorder_items(preorder_id: str, body: WebItemsIn, admin: dict = Depends(orders_only)):
    """The articles as the shop found them in the cart of the client, before its offer."""
    before = await preorders.get(db, preorder_id)
    doc = await preorders.replace_items(db, before, *await web_request(body))
    await log_preorder(admin, "preorder.items", doc, label=f"{doc['number']} · {len(doc['items'])} article(s)")
    return (await preorders.with_stock(db, [doc]))[0]


@api_router.post("/admin/preorders", status_code=201)
async def admin_create_preorder(body: AdminPreorderIn, admin: dict = Depends(orders_only)):
    """A pre-order entered by the shop for a client (phone, WhatsApp, shop counter). With an account, the client follows
    it in their client space. A product still in stock is accepted: the size or the quantity wanted may be missing."""
    if bool(body.product_id) == bool(body.items):
        raise HTTPException(status_code=400, detail="Choisis un produit de la boutique, ou décris les articles à chercher")
    client = {"user_id": None, "email": body.email.strip().lower()}
    if body.user_id:
        client = await db.users.find_one({"$and": [IN_ENV, {"user_id": body.user_id}]}, {"_id": 0, "user_id": 1, "email": 1})
        if not client:
            raise HTTPException(status_code=404, detail="Compte client introuvable")
    items, extra = ([preorder_item(await preorder_product(body.product_id), body.option, body.qty)], None) if body.product_id else await web_request(body)
    doc = await preorders.create(db, "stock" if body.product_id else "web", client, items, preorder_contact(body.customer), body.note,
                                 _by(admin), body.admin_note, extra)
    await log_preorder(admin, "preorder.create", doc, customer=doc["customer"]["full_name"])
    return (await preorders.with_stock(db, [doc]))[0]


@api_router.get("/admin/preorders/clients")
async def preorder_clients(q: str = Query(min_length=2, max_length=80), _: dict = Depends(orders_only)):
    """Accounts to enter a pre-order for, with the contact of their last order to fill the form."""
    rx = {"$regex": re.escape(q.strip()), "$options": "i"}
    found = await db.users.find({"$and": [IN_ENV, {"blocked": {"$ne": True}}, {"$or": [{"email": rx}, {"name": rx}, {"phone": rx}]}]},
                                {"_id": 0, "user_id": 1, "email": 1, "name": 1, "phone": 1}).to_list(10)
    out = []
    for u in found:
        last = await db.orders.find_one({"user_id": u["user_id"]}, {"_id": 0, "customer": 1}, sort=[("created_at", -1)])
        c = (last or {}).get("customer") or {}
        out.append({"user_id": u["user_id"], "email": u.get("email") or "", "name": u.get("name") or c.get("full_name", ""),
                    "phone": u.get("phone") or c.get("phone", ""), "city": c.get("city", "")})
    return out


@api_router.get("/admin/preorders/todo")
async def preorders_todo(_: dict = Depends(orders_only)):
    """How many requests wait for the shop: new ones and accepted offers."""
    return {"todo": await db.preorders.count_documents({"status": {"$in": list(preorders.TODO)}})}


@api_router.patch("/admin/preorders/{preorder_id}/status")
async def set_preorder_status(preorder_id: str, body: PreorderStatusIn, admin: dict = Depends(orders_only)):
    before = await preorders.get(db, preorder_id)
    doc = await preorders.set_status(db, before, body.status, _by(admin))
    if doc["status"] != before["status"]:
        await notifications.close_offer(db, doc)
        await log_preorder(admin, "preorder.status", doc, **{"from": before["status"], "to": doc["status"]})
    return (await preorders.with_stock(db, [doc]))[0]


@api_router.delete("/admin/preorders/{preorder_id}", dependencies=SENSITIVE)
async def delete_preorder(preorder_id: str, status: Literal[preorders.STATUSES], admin: dict = Depends(require_permission("orders.delete"))):
    """Deletes a pre-order for good, with the notification of its offer. `status`: the one seen by the person who deletes it."""
    doc = await preorders.delete(db, preorder_id, status)
    await notifications.close_offer(db, doc)
    await log_preorder(admin, "preorder.delete", doc, label=" · ".join([doc["number"], doc["customer"]["full_name"], f"{len(doc['items'])} article(s)"]),
                       status=doc["status"], customer=doc["customer"], items=[{k: i.get(k) for k in ("name", "option", "qty")} for i in doc["items"][:50]],
                       **({"order": doc["order"]["number"]} if doc.get("order") else {}))
    return {"deleted": doc["number"]}


@api_router.patch("/admin/preorders/{preorder_id}/note")
async def set_preorder_note(preorder_id: str, body: AdminNoteIn, admin: dict = Depends(orders_only)):
    doc = await db.preorders.find_one_and_update({"id": preorder_id}, {"$set": {"admin_note": body.note.strip()}},
                                                 projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not doc:
        raise HTTPException(status_code=404, detail="Précommande introuvable")
    await log_preorder(admin, "preorder.note", doc)
    return (await preorders.with_stock(db, [doc]))[0]


@api_router.post("/admin/preorders/{preorder_id}/offer")
async def send_offer(preorder_id: str, body: OfferIn, admin: dict = Depends(orders_only)):
    """Answers a quote request; sent again, it replaces the previous offer. `email`: whether the client got the e-mail
    (None: e-mail is not set up, or no address). With an account, they also see the offer in their notifications and their account."""
    if any(p is not None and not 0 < p <= 1_000_000 for p in body.prices):
        raise HTTPException(status_code=400, detail="Un prix doit être supérieur à 0")
    doc = await preorders.get(db, preorder_id)
    offer = preorders.build_offer(doc, body.prices, body.delivery_fee, body.eta, body.message, _by(admin), today_tn())
    doc = await preorders.change(db, doc, "offre", _by(admin), {"offer": offer})
    await log_preorder(admin, "preorder.offer", doc, total=offer["total"], eta=offer["eta"])
    if doc["user_id"]:
        await notifications.add_offer(db, doc)
    sent = await run_notifications(notify.notify_offer, doc)
    return {**doc, "email": all(r["ok"] for r in sent) if sent else None}


@api_router.post("/admin/preorders/{preorder_id}/answer")
async def record_offer_answer(preorder_id: str, body: OfferAnswerIn, admin: dict = Depends(orders_only)):
    """The answer a client without an account gave by phone, WhatsApp or at the shop."""
    before = await preorders.get(db, preorder_id)
    if before["user_id"]:
        raise HTTPException(status_code=409, detail="Ce client a un compte : il répond depuis son espace client")
    if before["status"] != "offre":
        raise HTTPException(status_code=409, detail="Il n'y a pas d'offre en attente de réponse, recharge la page")
    doc = await preorders.change(db, before, "acceptee" if body.accept else "refusee", _by(admin), offer_id=body.offer_id)
    await log_preorder(admin, "preorder.status", doc, **{"from": before["status"], "to": doc["status"]})
    return doc


@api_router.patch("/admin/orders/{order_id}/note")
async def set_order_note(order_id: str, body: AdminNoteIn, admin: dict = Depends(orders_only)):
    o = await db.orders.find_one_and_update({"id": order_id}, {"$set": {"admin_note": body.note}},
                                            projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not o:
        raise HTTPException(status_code=404, detail="Commande introuvable")
    await users_admin.log(db, admin, "order.note", order_client(o), {"order_id": order_id, "number": o.get("number"),
                                                                    "length": len(body.note)})
    return with_refs(o)


def order_client(o: dict) -> dict:
    """The audit log target of an order action: the client who placed it."""
    return {"user_id": o.get("user_id"), "email": o.get("email", "")}


@api_router.patch("/admin/orders/{order_id}/delivery")
async def set_order_delivery(order_id: str, body: DeliveryIn, admin: dict = Depends(orders_only)):
    """Delivery details the client sees in their order tracking (carrier, tracking number, date)."""
    d = {k: v.strip() if isinstance(v, str) else v for k, v in body.model_dump().items()}
    delivery = {**d, "updated_at": now_iso()} if any(d.values()) else None
    o = await db.orders.find_one_and_update({"id": order_id}, {"$set": {"delivery": delivery}},
                                            projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not o:
        raise HTTPException(status_code=404, detail="Commande introuvable")
    await users_admin.log(db, admin, "order.delivery", order_client(o), {"order_id": order_id, "number": o.get("number"),
                                                                        "fields": sorted(k for k, v in d.items() if v)})
    return with_refs(o)


@api_router.post("/admin/orders/{order_id}/returns")
async def set_order_returns(order_id: str, body: ReturnsIn, admin: dict = Depends(stock_only)):
    """Items brought back after delivery: put back in stock unless damaged, and their loyalty points are taken back
    (both undone if the return is corrected)."""
    current = await db.orders.find_one({"id": order_id}, {"_id": 0})
    if not current:
        raise HTTPException(status_code=404, detail="Commande introuvable")
    if current["status"] != "livree":
        raise HTTPException(status_code=409, detail="Un retour n'est possible que sur une commande livrée")
    changes, moves = {}, {}
    for line in {x.index: x for x in body.items}.values():
        if line.index >= len(current["items"]):
            raise HTTPException(status_code=400, detail="Ligne de commande inconnue")
        if line.qty > current["items"][line.index]["qty"]:
            raise HTTPException(status_code=400, detail=f"Quantité retournée trop élevée : {current['items'][line.index]['name']}")
        item = current["items"][line.index]
        new = stock.return_changes(item, line.qty, line.damaged)
        changes.update({f"items.{line.index}.{k}": v for k, v in new.items()})
        moves[item["product_id"]] = moves.get(item["product_id"], 0) + new["restocked_qty"] - (item.get("restocked_qty") or 0)
    by = admin.get("email") or "admin"
    short = await stock.move_all(db, moves, "retour", by, order=current, note=body.note.strip())
    if short:
        name = next(i["name"] for i in current["items"] if i["product_id"] == short)
        raise HTTPException(status_code=409, detail=f"Correction impossible : {name} a déjà été revendu, le stock est insuffisant")
    log = {"at": now_iso(), "by": by, "note": body.note.strip(), "items": [l.model_dump() for l in body.items]}
    # `items` as they were read: two returns saved at the same time must not both move the stock
    o = await db.orders.find_one_and_update({"id": order_id, "status": "livree", "items": current["items"]},
                                            {"$set": changes, "$push": {"returns": log}},
                                            projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not o:
        await stock.move_all(db, {pid: -n for pid, n in moves.items()}, "retour", by, order=current, note="Retour non enregistré")
        raise HTTPException(status_code=409, detail="La commande a été modifiée entre-temps, recharge la page")
    await loyalty.sync_order(db, o, by=by, cause="return")
    await users_admin.log(db, admin, "order.returns", order_client(o), {"order_id": order_id, "number": o.get("number"),
                                                                       "items": len(body.items)})
    return with_refs(o)


@api_v1.post("/whatsapp/orders/{order_id}/notify")
@api_router.post("/admin/orders/{order_id}/notify")
async def resend_order_notification(order_id: str, _: dict = Depends(orders_only)):
    o = await db.orders.find_one({"id": order_id}, {"_id": 0})
    if not o:
        raise HTTPException(status_code=404, detail="Commande introuvable")
    if not notify.client_channels(o):
        raise HTTPException(status_code=400, detail="Aucun canal disponible pour ce client : configure WhatsApp ou l'e-mail "
                                                    "(WhatsApp > Configuration)")
    sent = await run_notifications(notify.notify_client, o, o["status"])
    o = await db.orders.find_one_and_update({"id": order_id}, {"$push": {"notifications": {"$each": sent}}},
                                            projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    return with_refs(o)


# ---------- Stock: moves, receptions, losses and inventory (rules in stock.py) ----------
class StockReceiveIn(BaseModel):
    product_id: str = Field(min_length=1, max_length=64)
    qty: int = Field(ge=1, le=100000)
    unit_cost: Optional[float] = Field(default=None, ge=0)  # empty = same purchase price as before
    note: str = Field(default="", max_length=300)


class StockAdjustIn(BaseModel):
    product_id: str = Field(min_length=1, max_length=64)
    delta: int = Field(ge=-100000, le=100000)
    reason: Literal["perte", "correction"]
    note: str = Field(min_length=3, max_length=300)


class CountIn(BaseModel):
    product_id: str = Field(min_length=1, max_length=64)
    expected: int = Field(ge=0)  # the stock shown when it was counted
    counted: int = Field(ge=0, le=100000)


class InventoryIn(BaseModel):
    items: List[CountIn] = Field(min_length=1, max_length=500)
    note: str = Field(default="", max_length=300)


@api_router.get("/admin/stock/moves")
async def stock_moves(product_id: str = Query("", max_length=64), reason: List[str] = many(), by: List[str] = many(), way: List[str] = many(),
                      start: str = Query("", pattern=OPTIONAL_DATE_RX), end: str = Query("", pattern=OPTIONAL_DATE_RX), q: str = Query("", max_length=80),
                      sort: str = Query("-at", max_length=20), page: int = Query(default=1, ge=1, le=10000), _: dict = Depends(stock_only)):
    for d in filter(None, (start, end)):
        valid_day(d)
    return await stock.moves(db, product_id, reason, q, page, by=by, way=way, start=start, end=end, sort=sort)


@api_router.post("/admin/stock/receive")
async def stock_receive(body: StockReceiveIn, admin: dict = Depends(stock_only)):
    if body.unit_cost is not None and not users_admin.has(admin, "finance.view"):
        raise HTTPException(status_code=403, detail="Le prix d'achat est réservé aux administrateurs")
    p = await stock.receive(db, body.product_id, body.qty, body.unit_cost, _by(admin), body.note.strip())
    if not p:
        raise HTTPException(status_code=404, detail="Produit introuvable")
    await users_admin.log(db, admin, "stock.receive", details=product_details(p, qty=body.qty))
    return staff_view({"id": p["id"], "name": p["name"], "stock": p["stock"], "purchase_price": p.get("purchase_price")}, admin)


@api_router.post("/admin/stock/adjust")
async def stock_adjust(body: StockAdjustIn, admin: dict = Depends(stock_only)):
    if not body.delta or (body.reason == "perte" and body.delta > 0):
        raise HTTPException(status_code=400, detail="Une perte se saisit avec une quantité négative" if body.delta else "Indique une quantité")
    p = await stock.move(db, body.product_id, body.delta, body.reason, _by(admin), note=body.note.strip())
    if not p:
        if not await db.products.find_one({"id": body.product_id}, {"_id": 1}):
            raise HTTPException(status_code=404, detail="Produit introuvable")
        raise HTTPException(status_code=409, detail="Il n'y a pas autant d'unités en stock")
    await users_admin.log(db, admin, "stock.adjust", details=product_details(p, qty=body.delta, reason=body.reason))
    return {"id": p["id"], "name": p["name"], "stock": p["stock"]}


@api_router.post("/admin/stock/inventory")
async def stock_inventory(body: InventoryIn, admin: dict = Depends(stock_only)):
    """Applies the counted quantities; a product whose stock changed since it was shown is refused and reported."""
    lines = list({x.product_id: x.model_dump() for x in body.items}.values())
    out = await stock.inventory(db, lines, _by(admin), body.note.strip())
    await users_admin.log(db, admin, "stock.inventory", details={"label": f"{len(lines)} produit(s) compté(s), {len(out['applied'])} corrigé(s)"})
    return out


# ---------- Categories (rules in categories.py) ----------
class CategoryIn(BaseModel):
    name: str = Field(min_length=2, max_length=60)
    ar: str = Field(default="", max_length=60)
    icon: str = Field(default="Tag", pattern=r"^[A-Za-z0-9]{1,40}$")  # lucide icon, shown when there is no photo
    description: str = Field(default="", max_length=200)
    image: str = Field(default="", max_length=500)
    image_y: int = Field(default=50, ge=0, le=100)  # part of the photo kept in the card: 0 top, 100 bottom
    wide: bool = False  # card twice as wide on the home page
    gendered: bool = False  # its products are for men, women...
    on_home: bool = True  # card on the home page (its products stay on sale either way)


class CategoryOrderIn(BaseModel):
    slugs: List[str] = Field(min_length=1, max_length=200)


class SubcategoryIn(BaseModel):
    old: str = Field(min_length=1, max_length=80)
    new: str = Field(default="", max_length=80)


def category_fields(body: CategoryIn) -> dict:
    d = {k: v.strip() if isinstance(v, str) else v for k, v in body.model_dump().items()}
    return {**d, "image": shop_categories.check_image(d["image"])}


@api_router.get("/admin/categories")
async def admin_categories(_: dict = Depends(products_only)):
    return await shop_categories.listing(db)


@api_router.post("/admin/categories", status_code=201)
async def create_category(body: CategoryIn, admin: dict = Depends(products_only)):
    doc = await shop_categories.create(db, category_fields(body))
    await users_admin.log(db, admin, "category.create", details={"label": doc["name"]})
    return doc


@api_router.put("/admin/categories/order")
async def order_categories(body: CategoryOrderIn, admin: dict = Depends(products_only)):
    await shop_categories.reorder(db, body.slugs)
    await users_admin.log(db, admin, "category.update", details={"label": "Ordre d'affichage"})
    return await shop_categories.listing(db)


@api_router.put("/admin/categories/{slug}")
async def update_category(slug: str, body: CategoryIn, admin: dict = Depends(products_only)):
    doc = await shop_categories.update(db, slug, category_fields(body))
    await users_admin.log(db, admin, "category.update", details={"label": doc["name"]})
    return doc


@api_router.patch("/admin/categories/{slug}/subcategories")
async def rename_subcategory(slug: str, body: SubcategoryIn, admin: dict = Depends(products_only)):
    new = body.new.strip()
    n = await shop_categories.rename_sub(db, slug, body.old, new)
    await users_admin.log(db, admin, "category.update", details={"label": f"{body.old} → {new or 'aucune'} ({n} produit(s))"})
    return {"products": n}


@api_router.delete("/admin/categories/{slug}")
async def delete_category(slug: str, move_to: Optional[str] = Query(None, max_length=60), admin: dict = Depends(products_only)):
    done = await shop_categories.delete(db, slug, move_to or None)
    await users_admin.log(db, admin, "category.delete", details={
        "label": done["name"] + (f" · {done['moved']} produit(s) déplacé(s) vers {move_to}" if done["moved"] else "")})
    return done


# ---------- Reordering (rules in reorder.py) ----------
class CoverIn(BaseModel):
    cover_days: int = Field(ge=1, le=365)


@api_router.get("/admin/stock/reorder")
async def stock_reorder(member: dict = Depends(stock_only)):
    cover, finance_ok = await reorder.cover_days(db), users_admin.has(member, "finance.view")
    rows = await reorder.suggestions(db, cover, DEFAULT_LOW_STOCK)
    return {"cover_days": cover, "items": [r if finance_ok else {**staff_view(r, member), "supplier": ""} for r in rows]}


@api_router.put("/admin/stock/reorder")
async def set_cover_days(body: CoverIn, member: dict = Depends(stock_only)):
    await reorder.save_cover_days(db, body.cover_days)
    return await stock_reorder(member)


class ReorderExportIn(BaseModel):
    product_ids: List[str] = Field(min_length=1, max_length=20000)


@api_router.post("/admin/stock/reorder/export")
async def export_reorder(body: ReorderExportIn, member: dict = Depends(stock_only)):
    """The products shown on the page, in its order."""
    cover, place = await reorder.cover_days(db), {x: i for i, x in enumerate(body.product_ids)}
    rows = sorted((r for r in await reorder.suggestions(db, cover, DEFAULT_LOW_STOCK) if r["suggested"] and r["id"] in place), key=lambda r: place[r["id"]])
    data = await run_in_threadpool(reorder.to_xlsx, rows, cover, users_admin.has(member, "finance.view"))
    return Response(data, media_type=purchase_export.MEDIA_TYPES["xlsx"],
                    headers={"Content-Disposition": f'attachment; filename="a-commander-{today_tn()}.xlsx"'})


async def alert_low_stock() -> dict:
    """Daily e-mail (cron) with the products that just went under their threshold. They are marked once it is sent."""
    products = await reorder.newly_low(db, LOW_STOCK_EXPR)
    if not products or not notify.email_enabled():
        return {"products": len(products), "sent": 0}
    sent = await run_notifications(notify.notify_low_stock, products)
    if any(r.get("ok") for r in sent):
        await reorder.mark_alerted(db, products, now_iso())
    return {"products": len(products), "sent": sum(1 for r in sent if r.get("ok"))}


# ---------- Finances: carrier payments (settlements.py), profit and expenses (finance.py) ----------
class SettlementSettingsIn(BaseModel):
    fee_delivered: float = Field(ge=0, le=1000)
    fee_returned: float = Field(ge=0, le=1000)
    alert_days: int = Field(ge=1, le=90)
    start_date: Optional[str] = Field(default=None, pattern=DATE_RX)


class SettlementIn(BaseModel):
    date: str = Field(pattern=DATE_RX)
    reference: str = Field(default="", max_length=120)
    amount: float = Field(ge=-1000000, le=10000000)  # below 0: more return fees than parcels delivered
    note: str = Field(default="", max_length=500)
    shipment_ids: List[str] = Field(min_length=1, max_length=1000)
    fees: Optional[float] = Field(default=None, ge=0, le=1000000)  # typed for the whole payment; None = the rates of the settings


class CollectionLotIn(BaseModel):
    order_ids: List[str] = Field(min_length=1, max_length=500)
    date: str = Field(pattern=DATE_RX)
    method: Literal["especes", "carte", "virement", "cheque", "mobile", "autre"] = "especes"
    fees: float = Field(default=0, ge=0, le=1000000)  # of the whole lot
    note: str = Field(default="", max_length=300)


class ShareIn(BaseModel):
    name: str = Field(max_length=80)
    percent: float = Field(gt=0, le=100)


class SaleIn(BaseModel):
    product_id: str = Field(max_length=64)
    order_id: str = Field(max_length=64)


class ClosingPlanIn(BaseModel):
    product_ids: List[str] = Field(min_length=1, max_length=5000)
    date: str = Field(pattern=DATE_RX)  # day of the operation: the sales delivered later are left for the next one
    undelivered: bool = False  # also the orders confirmed but not delivered yet
    sales: Optional[List[SaleIn]] = Field(default=None, max_length=20000)  # only these sales of the products; none = all of them
    deduction: float = Field(default=0, ge=0, le=10000000)  # expenses taken off before the profit is shared
    shares: List[ShareIn] = Field(default=[], max_length=20)


class CorrectionsIn(BaseModel):
    sales: List[SaleIn] = Field(min_length=1, max_length=500)
    expected: float  # their amount on the screen: refused if it changed since


class ClosingIn(ClosingPlanIn):
    person: str = Field(min_length=1, max_length=80)
    label: str = Field(default="", max_length=120)
    note: str = Field(default="", max_length=1000)
    expected: float  # the sales shown on the screen: refused if they changed since


class BarcodesIn(BaseModel):
    text: str = Field(min_length=1, max_length=50000)


class CollectedIn(BaseModel):
    collected: bool  # False: undoes a collection entered by mistake
    method: Literal["especes", "carte", "virement", "cheque", "mobile", "autre"] = "especes"
    date: Optional[str] = Field(default=None, pattern=DATE_RX)  # None = today
    note: str = Field(default="", max_length=300)
    deliver: bool = False  # the client took the goods at the shop: the order is marked delivered at the same time
    notify: bool = False  # with `deliver`: tells the client
    pickup: bool = False  # the client came to the shop: they do not pay the delivery


class OrderMoneyIn(BaseModel):
    """What was received for an order, in one go: its own money, by hand or from the carrier, and its credit."""
    date: str = Field(pattern=DATE_RX)
    method: Literal["especes", "carte", "virement", "cheque", "mobile", "autre"] = "especes"
    note: str = Field(default="", max_length=300)
    cash: bool = False  # the order itself, paid to the shop: what is due, without the credit
    pickup: bool = False  # with `cash`: the client came to the shop, they do not pay the delivery
    carrier: Optional[float] = Field(default=None, ge=0, le=1000000)  # what the carrier paid for the parcel; the rest is its fee
    credit: float = Field(default=0, ge=0, le=1000000)
    credit_seen: float = 0  # what was left of the credit on the screen
    notify: bool = False


class OrderMoneyUndoIn(BaseModel):
    """What was recorded by mistake for an order: its own money, payments of its credit."""
    own: bool = False
    payments: List[str] = Field(default_factory=list, max_length=100)
    reason: str = Field(default="", max_length=300)


class ExpenseIn(BaseModel):
    date: str = Field(pattern=DATE_RX)
    category: Literal["publicite", "emballage", "loyer", "salaires", "transport", "autre"]
    amount: float = Field(gt=0, le=10000000)
    payment_method: Literal["", "especes", "carte", "virement", "cheque", "mobile", "autre"] = ""
    payee: str = Field(default="", max_length=120)
    note: str = Field(default="", max_length=1000)


class ExpenseDecisionIn(BaseModel):
    status: Literal["validee", "refusee"]
    note: str = Field(default="", max_length=300)


class ExpenseSettingsIn(BaseModel):
    approval: bool
    approval_from: float = Field(default=0, ge=0, le=10000000)


def valid_day(value: str) -> str:
    try:
        return datetime.strptime(value, "%Y-%m-%d").date().isoformat()
    except ValueError:
        raise HTTPException(status_code=400, detail="Date invalide")


@api_router.get("/admin/finance/settlements")
async def settlements_overview(_: dict = Depends(finance_only)):
    return await settlements.overview(db, today_tn())


@api_router.put("/admin/finance/settlements/settings")
async def settlements_settings(body: SettlementSettingsIn, admin: dict = Depends(finance_only)):
    if body.start_date:
        valid_day(body.start_date)
    await settlements.save_settings(db, body.model_dump())
    await users_admin.log(db, admin, "settlement.settings", details={"label": f"{body.fee_delivered:g} / {body.fee_returned:g} DT"})
    return await settlements.overview(db, today_tn())


@api_router.post("/admin/finance/settlements/barcodes")
async def settlement_barcodes(body: BarcodesIn, _: dict = Depends(finance_only)):
    codes = settlements.split_barcodes(body.text)
    if not codes:
        raise HTTPException(status_code=400, detail="Aucun code-barres de 12 chiffres trouvé")
    return await settlements.find_barcodes(db, codes[:1000])


@api_router.post("/admin/finance/settlements", status_code=201)
async def create_settlement(body: SettlementIn, admin: dict = Depends(finance_only)):
    doc = await settlements.create(db, valid_day(body.date), body.reference.strip(), body.amount, body.note.strip(), body.shipment_ids, _by(admin),
                                   body.fees)
    await users_admin.log(db, admin, "settlement.create", details={"label": f"{doc['amount']:g} DT · {doc['count']} colis", "gap": doc["gap"]})
    return doc


@api_router.get("/admin/finance/settlements/{settlement_id}")
async def get_settlement(settlement_id: str, _: dict = Depends(finance_only)):
    doc = await db.settlements.find_one({"id": settlement_id}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="Versement introuvable")
    return doc


@api_router.delete("/admin/finance/settlements/{settlement_id}")
async def delete_settlement(settlement_id: str, admin: dict = Depends(finance_only)):
    doc = await settlements.delete(db, settlement_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Versement introuvable")
    await users_admin.log(db, admin, "settlement.delete", details={"label": f"{doc['amount']:g} DT · {doc['count']} colis"})
    return {"ok": True}


# ---------- Products cashed in (closings.py) ----------
async def closing_plan(body: ClosingPlanIn, shares: List[dict]) -> dict:
    day = valid_day(body.date)
    if day > today_tn():
        raise HTTPException(status_code=400, detail="La date de l'opération est dans le futur")
    lines = await purchases.lines_of(db, {"id": {"$in": body.product_ids}})
    only = None
    if body.sales is not None:
        only = {}
        for s in body.sales:
            only.setdefault(s.product_id, set()).add(s.order_id)
    plan = closings.prepare(lines, await closings.items_of(db, body.product_ids), day, body.undelivered, body.deduction, shares, only)
    refs = {o["id"]: o["reference"] for o in await purchases.references(db, (r["purchase_order_id"] for r in plan["lines"]))}
    return {**plan, "lines": [{**r, "purchase_order": refs.get(r["purchase_order_id"], "")} for r in plan["lines"]]}


@api_router.get("/admin/closings")
async def list_closings(_: dict = Depends(finance_only)):
    """The closings, newest first, and the products with something to cash in, of every purchase order."""
    done = await db.closings.find({}, {"_id": 0, "lines": 0}).sort("created_at", -1).to_list(None)
    lines = [x for x in await purchases.lines_of(db, {}) if x["ready"]["count"] or x["ready"]["waiting"] or x["ready"]["unpaid"]]
    refs = {o["id"]: o for o in await purchases.references(db, (x["purchase_order_id"] for x in lines))}
    names = {c["slug"]: c["name"] async for c in db.categories.find({}, {"_id": 0, "slug": 1, "name": 1})}
    keep = ("id", "name", "sku", "brand", "category", "image", "ready", "blocked", "purchase_order_id", "price", "unit_cost")

    def row(x: dict) -> dict:
        po = refs.get(x["purchase_order_id"]) or {}
        return {**{k: x[k] for k in keep}, "category_name": names.get(x["category"], x["category"]), "purchase_order": po.get("reference", ""), "supplier": po.get("supplier", "")}
    ids = list({r["order_id"] for x in lines for r in x["ready"]["rows"]} - {closings.OUTSIDE})
    orders = await db.orders.find({"id": {"$in": ids}}, {"_id": 0, "id": 1, "number": 1, "status": 1, "created_at": 1, "total": 1, "delivery_fee": 1, "pickup_point": 1,
                                                         "credit": 1, "cash_collected": 1, "customer.full_name": 1, "customer.phone": 1}).to_list(None)
    money = await settlements.moneys_of(db, orders)
    return {"items": done, "ready": [row(x) for x in lines], "orders": {o["id"]: {**o, "money": money[o["id"]]} for o in orders}}


@api_router.get("/admin/closings/defaults")
async def closing_defaults(member: dict = Depends(finance_only)):
    return await closings.defaults(db, member)


@api_router.post("/admin/closings/preview")
async def preview_closing(body: ClosingPlanIn, _: dict = Depends(finance_only)):
    """The figures of a closing before it is saved. The shares are worked out on the screen, then again when it is saved."""
    return await closing_plan(body, [])


@api_router.post("/admin/closings", status_code=201)
async def create_closing(body: ClosingIn, admin: dict = Depends(finance_only)):
    person = purchases.clean_line(body.person)
    if not person:
        raise HTTPException(status_code=400, detail="Indique la personne qui traite l'opération")
    plan = await closing_plan(body, closings.clean_shares([s.model_dump() for s in body.shares]))
    if abs(plan["totals"]["amount"] - body.expected) > 0.0005:
        raise HTTPException(status_code=409, detail="Les ventes ont changé entre-temps : vérifie les nouveaux montants puis recommence")
    doc = await closings.create(db, plan, {"date": body.date, "person": person, "label": purchases.clean_line(body.label), "note": body.note.strip(),
                                           "undelivered": body.undelivered}, _by(admin))
    await users_admin.log(db, admin, "closing.create", details={"label": f"{doc['number']} · {doc['totals']['qty']} pièce(s) · bénéfice {doc['totals']['net']:g} DT", "person": person})
    return doc


class ClosingsPaidIn(BaseModel):
    ids: List[str] = Field(min_length=1, max_length=500)
    date: Optional[str] = Field(default=None, pattern=DATE_RX)  # none: not paid after all


@api_router.post("/admin/closings/paid")
async def pay_closings(body: ClosingsPaidIn, admin: dict = Depends(finance_only)):
    """Marks closings as paid (day, account), or takes this mark off."""
    day = valid_day(body.date) if body.date else None
    if day and day > today_tn():
        raise HTTPException(status_code=400, detail="La date du paiement est dans le futur")
    changed = await closings.set_paid(db, body.ids, day, admin)
    for c in changed:
        await users_admin.log(db, admin, "closing.paid" if day else "closing.unpaid", details={"label": f"{c['number']} · bénéfice {c['totals']['net']:g} DT"})
    return {"changed": len(changed)}


@api_router.delete("/admin/closings/corrections", dependencies=SENSITIVE)
async def delete_corrections(body: CorrectionsIn, admin: dict = Depends(finance_only)):
    """Sales cashed in that changed since: not taken off the next closing after all. Declared before /{closing_id}."""
    only: Dict[str, set] = {}
    for s in body.sales:
        only.setdefault(s.product_id, set()).add(s.order_id)
    lines = await purchases.lines_of(db, {"id": {"$in": list(only)}})
    done = await closings.dismiss(db, lines, only, body.expected, _by(admin))
    await users_admin.log(db, admin, "closing.correction", details={"label": " · ".join([*sorted({m["number"] or "Ventes hors site" for m in done}), f"{sum(m['amount'] for m in done):g} DT"])})
    return {"deleted": len(done)}


@api_router.get("/admin/closings/{closing_id}")
async def get_closing(closing_id: str, _: dict = Depends(finance_only)):
    doc = await db.closings.find_one({"id": closing_id}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="Clôture introuvable")
    return doc


@api_router.delete("/admin/closings/{closing_id}", dependencies=SENSITIVE)
async def delete_closing(closing_id: str, admin: dict = Depends(finance_only)):
    """Entered by mistake: its sales are to be cashed in again."""
    doc = await closings.undo(db, closing_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Clôture introuvable")
    await users_admin.log(db, admin, "closing.delete", details={"label": f"{doc['number']} · {doc['totals']['qty']} pièce(s) · bénéfice {doc['totals']['net']:g} DT", "person": doc["person"]})
    return {"ok": True}


@api_router.post("/admin/finance/collections", status_code=201)
async def collect_orders(body: CollectionLotIn, admin: dict = Depends(finance_only)):
    """Several delivered orders without carrier, paid together, with the fees of the lot."""
    day = valid_day(body.date)
    if day > today_tn():
        raise HTTPException(status_code=400, detail="La date d'encaissement est dans le futur")
    lot = await settlements.collect_lot(db, body.order_ids, day, body.method, body.note.strip(), body.fees, _by(admin),
                                        {"status": {"$in": list(credits.LIVE_PARCEL)}, "state_code": {"$nin": credits.NOT_COLLECTING}})
    await users_admin.log(db, admin, "order.collected", details={
        "number": f"Lot de {lot['count']} commande(s) · {lot['amount']:g} DT · frais {lot['fees']:g} DT", "collected": True, "lot": lot["id"]})
    return lot


@api_router.delete("/admin/finance/collections/{lot_id}")
async def undo_collection(lot_id: str, admin: dict = Depends(finance_only)):
    count = await settlements.undo_lot(db, lot_id)
    if not count:
        raise HTTPException(status_code=404, detail="Lot introuvable")
    await users_admin.log(db, admin, "order.collected", details={"number": f"Lot de {count} commande(s) annulé", "collected": False, "lot": lot_id})
    return {"count": count}


@api_router.get("/admin/finance/orders/{order_id}/money")
async def order_money(order_id: str, _: dict = Depends(finance_only)):
    """Is the money of this order recorded in the finances, and where?"""
    o = await db.orders.find_one({"id": order_id}, {"_id": 0})
    if not o:
        raise HTTPException(status_code=404, detail="Commande introuvable")
    m = await settlements.money_of(db, o)
    paid = (await credits.get(db, m["credit"]["id"]))["payments"] if m["credit"] else []
    return {**m, "payments": [{k: p.get(k) for k in ("id", "amount", "date", "method")} for p in paid if not p.get("cancelled")]}


@api_router.delete("/admin/finance/orders/{order_id}/money")
async def delete_order_money(order_id: str, body: OrderMoneyUndoIn, admin: dict = Depends(finance_only)):
    """Deletes what was recorded for an order: its collection by hand, or its parcel in a settlement, and the chosen payments of its credit
    (crossed out in the credit). The order stays delivered, and can be collected again. Everything is checked before anything is written."""
    o = await db.orders.find_one({"id": order_id}, {"_id": 0})
    if not o:
        raise HTTPException(status_code=404, detail="Commande introuvable")
    m, chosen = await settlements.money_of(db, o), list(dict.fromkeys(body.payments))
    changed = HTTPException(status_code=409, detail="L'argent de cette commande a changé entre-temps : recharge la page")
    if not body.own and not chosen:
        raise HTTPException(status_code=400, detail="Rien à supprimer")
    if body.own and m["state"] not in ("encaissee", "verse"):
        raise changed
    if chosen:
        if not users_admin.has(admin, "credits.manage"):
            raise HTTPException(status_code=403, detail="Accès refusé")
        there = {p["id"] for p in (await credits.get(db, m["credit"]["id"]))["payments"] if not p.get("cancelled")} if m["credit"] else set()
        if not set(chosen) <= there:
            raise changed
    if body.own and m["state"] == "encaissee":
        await order_collected(order_id, CollectedIn(collected=False), admin)
    elif body.own:
        if not await settlements.take_out(db, m["shipment_id"]):
            raise changed
        await users_admin.log(db, admin, "order.collected", order_client(o), {"order_id": order_id, "number": o["number"], "collected": False,
                                                                              "amount": m["amount"], "settlement": m["reference"]})
    reason = body.reason.strip()
    for payment_id in chosen:
        rev = (await credits.get(db, m["credit"]["id"]))["rev"]
        await cancel_credit_payment(m["credit"]["id"], payment_id, CreditReasonIn(rev=rev, reason=reason if len(reason) >= 3 else "Encaissement supprimé", notify=False), admin)
    return with_refs(await db.orders.find_one({"id": order_id}, {"_id": 0}))


@api_router.post("/admin/finance/orders/{order_id}/money")
async def receive_order_money(order_id: str, body: OrderMoneyIn, admin: dict = Depends(finance_only)):
    """Records what was received for an order, and for its credit. Everything is checked before anything is written."""
    o = await db.orders.find_one({"id": order_id}, {"_id": 0})
    if not o:
        raise HTTPException(status_code=404, detail="Commande introuvable")
    m, credit = await settlements.money_of(db, o), None
    if valid_day(body.date) > today_tn():
        raise HTTPException(status_code=400, detail="La date d'encaissement est dans le futur")
    if not body.cash and body.carrier is None and not body.credit:
        raise HTTPException(status_code=400, detail="Rien à encaisser")
    if (body.cash and m["state"] != "aucun") or (body.carrier is not None and m["state"] != "a_recevoir"):
        raise HTTPException(status_code=409, detail="L'argent de cette commande a changé entre-temps : recharge la page")
    if body.carrier is not None and body.carrier > m["amount"]:
        raise HTTPException(status_code=400, detail=f"Le client a payé {credits.dt(m['amount'])} au transporteur, qui ne peut pas verser plus")
    if body.credit:
        if not users_admin.has(admin, "credits.manage"):
            raise HTTPException(status_code=403, detail="Accès refusé")
        if not m["credit"] or abs(m["credit"]["rest"] - body.credit_seen) > 0.0005:
            raise HTTPException(status_code=409, detail="Le crédit de cette commande a changé entre-temps : recharge la page")
        if body.credit > m["credit"]["rest"]:
            raise HTTPException(status_code=400, detail=f"Le paiement dépasse le reste du crédit ({credits.dt(m['credit']['rest'])})")
        credit = await credits.get(db, m["credit"]["id"])
    if body.cash:
        await order_collected(order_id, CollectedIn(collected=True, method=body.method, date=body.date, note=body.note, deliver=o["status"] != "livree",
                                                    notify=body.notify, pickup=body.pickup), admin)
    elif body.carrier is not None:
        await create_settlement(SettlementIn(date=body.date, reference=body.note[:120], amount=body.carrier, fees=settlements.money(m["amount"] - body.carrier),
                                             shipment_ids=[m["shipment_id"]]), admin)
    if credit:
        try:
            await add_credit_payment(credit["id"], CreditPaymentIn(rev=credit["rev"], amount=body.credit, date=body.date, method=body.method, note=body.note, notify=body.notify), admin)
        except (credits.CreditError, HTTPException) as exc:
            if not body.cash and body.carrier is None:
                raise
            raise HTTPException(status_code=409, detail=f"La commande est encaissée, mais pas son crédit : {exc.detail}")
    return with_refs(await db.orders.find_one({"id": order_id}, {"_id": 0}))


@api_router.post("/admin/finance/orders/{order_id}/collected")
async def order_collected(order_id: str, body: CollectedIn, admin: dict = Depends(finance_only)):
    """Money of an order the carrier does not transport (taken at the shop, delivered by hand), or its cancellation."""
    o = await db.orders.find_one({"id": order_id}, {"_id": 0})
    if not o or (o["status"] != "livree" and not (body.collected and body.deliver)):
        raise HTTPException(status_code=404, detail="Commande livrée introuvable")
    # As it was read: another collection, a discount or a credit may be saved at the same moment
    flt = {"id": order_id, "status": o["status"], "total": o["total"], "delivery_fee": o["delivery_fee"]}
    kept = {"cash_collected": o.get("cash_collected"), "total": o["total"], "delivery_fee": o["delivery_fee"]}
    if body.collected:
        day = valid_day(body.date) if body.date else today_tn()
        if day > today_tn():
            raise HTTPException(status_code=400, detail="La date d'encaissement est dans le futur")
        if o["status"] == "annulee":
            raise HTTPException(status_code=409, detail="Cette commande est annulée")
        if o.get("cash_collected"):
            raise HTTPException(status_code=409, detail="Cette commande est déjà encaissée")
        fee = o["delivery_fee"] if body.pickup else 0
        due = settlements.cash_due({**o, "total": o["total"] - fee})
        if due <= 0:
            raise HTTPException(status_code=409, detail="Rien à encaisser : cette commande est payée à crédit")
        if await db.shipments.find_one({"order_id": order_id, "status": {"$in": list(credits.LIVE_PARCEL)}, "state_code": {"$nin": credits.NOT_COLLECTING}}):
            raise HTTPException(status_code=409, detail="Un colis est chez le transporteur, qui encaisse cette commande : annule d'abord l'expédition")
        value = {"at": now_iso(), "by": _by(admin), "date": day, "method": body.method, "amount": due, "note": body.note.strip(), "fee_removed": fee}
        flt.update({"cash_collected": None, "credit.amount": (o.get("credit") or {}).get("amount")})
        fields = {"cash_collected": value, "total": settlements.money(o["total"] - fee), "delivery_fee": settlements.money(o["delivery_fee"] - fee)}
    else:  # the delivery fee taken off for a pick-up comes back
        value, fee = None, (o.get("cash_collected") or {}).get("fee_removed") or 0
        flt["cash_collected"] = o.get("cash_collected")
        fields = {"cash_collected": None, "total": settlements.money(o["total"] + fee), "delivery_fee": settlements.money(o["delivery_fee"] + fee)}
    o = await db.orders.find_one_and_update(flt, {"$set": fields}, projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not o:
        raise HTTPException(status_code=409, detail="La commande a été modifiée entre-temps, recharge la page")
    if value and o["status"] != "livree":
        try:
            o = await change_order_status(o, StatusIn(status="livree", notify=body.notify), admin)
        except Exception:  # stock too short...: nothing was collected
            await db.orders.update_one({"id": order_id, "cash_collected": value}, {"$set": kept})
            raise
    await users_admin.log(db, admin, "order.collected", order_client(o), {"order_id": order_id, "number": o.get("number"), "collected": body.collected,
                                                                          **({"amount": value["amount"], "method": body.method} if value else {})})
    return with_refs(o)


def _report_period(start: str, end: str) -> None:
    a, b = datetime.fromisoformat(valid_day(start)), datetime.fromisoformat(valid_day(end))
    if b < a or (b - a).days > finance.MAX_DAYS:
        raise HTTPException(status_code=400, detail="Période invalide (deux ans au maximum)")


@api_router.get("/admin/catalogue/stats")
async def catalogue_statistics(start: str = Query(pattern=DATE_RX), end: str = Query(pattern=DATE_RX), category: List[str] = many(),
                               supplier: List[str] = many(), brand: List[str] = many(), q: str = Query("", max_length=80), _: dict = Depends(finance_only)):
    _report_period(start, end)
    names = {c["slug"]: c["name"] for c in await shop_categories.load(db)}
    out = await catalogue_stats.report(db, start, end, DEFAULT_LOW_STOCK, category, supplier, q, brand)
    out["choices"]["categories"] = [{"slug": k, "name": v} for k, v in names.items()]
    for part in (out["stock"], out["sales"]):
        part["categories"] = [{**c, "name": names.get(c["category"], c["category"])} for c in part["categories"]]
    return out


@api_router.get("/admin/finance/report")
async def finance_report(start: str = Query(pattern=DATE_RX), end: str = Query(pattern=DATE_RX), _: dict = Depends(finance_only)):
    _report_period(start, end)
    names = {c["slug"]: c["name"] for c in await shop_categories.load(db)}
    out = await finance.report(db, start, end, today_tn())
    return {**out, "categories": [{**c, "name": names.get(c["category"], c["category"])} for c in out["categories"]]}


# ---------- Expenses (rules in expenses.py) ----------
def expense_filters(start: str = Query("", pattern=r"^(\d{4}-\d{2}-\d{2})?$"), end: str = Query("", pattern=r"^(\d{4}-\d{2}-\d{2})?$"),
                    category: str = Query("", max_length=40), user: str = Query("", max_length=200), payment: str = Query("", max_length=40),
                    status: Literal["", "validee", "en_attente", "refusee"] = "", q: str = Query("", max_length=80)) -> dict:
    return {"start": start and valid_day(start), "end": end and valid_day(end), "category": category, "user": user, "payment": payment,
            "status": status, "q": q}


def expense_fields(body: ExpenseIn) -> dict:
    return {**body.model_dump(), "date": valid_day(body.date), "payee": purchases.clean_line(body.payee), "note": body.note.strip()}


async def expense_or_404(expense_id: str) -> dict:
    e = await expenses.get(db, expense_id)
    if not e:
        raise HTTPException(status_code=404, detail="Dépense introuvable")
    return e


async def log_expense(admin: dict, action: str, e: dict, **extra) -> None:
    label = " · ".join(filter(None, [f"{e['amount']:g} DT", e["category"], e["payee"]]))
    await users_admin.log(db, admin, action, details={"expense_id": e["id"], "label": label, **extra})


def can_approve(member: dict) -> bool:
    return users_admin.has(member, "expenses.approve")


CHANGED_MEANWHILE = "Cette dépense a été modifiée entre-temps : recharge la page"


@api_router.get("/admin/finance/expenses")
async def list_expenses(filters: dict = Depends(expense_filters), admin: dict = Depends(finance_only)):
    return {**await expenses.overview(db, **filters), "can_approve": can_approve(admin)}


@api_router.get("/admin/finance/expenses/export")
async def export_expenses(filters: dict = Depends(expense_filters), _: dict = Depends(finance_only)):
    data = await run_in_threadpool(expenses.to_xlsx, await expenses.find(db, **filters))
    return Response(data, media_type=purchase_export.MEDIA_TYPES["xlsx"], headers={
        "Content-Disposition": f'attachment; filename="depenses-{today_tn()}.xlsx"', "Cache-Control": "no-store"})


@api_router.put("/admin/finance/expenses/settings")
async def set_expense_settings(body: ExpenseSettingsIn, admin: dict = Depends(expense_approver)):
    cfg = await expenses.save_settings(db, body.model_dump())
    await users_admin.log(db, admin, "expense.settings", details={
        "label": f"Validation à partir de {cfg['approval_from']:g} DT" if cfg["approval"] else "Sans validation"})
    return cfg


@api_router.post("/admin/finance/expenses", status_code=201)
async def add_expense(body: ExpenseIn, admin: dict = Depends(finance_only)):
    e = await expenses.add(db, expense_fields(body), _by(admin), can_approve(admin))
    await log_expense(admin, "expense.create", e)
    return e


@api_router.put("/admin/finance/expenses/{expense_id}")
async def update_expense(expense_id: str, body: ExpenseIn, admin: dict = Depends(finance_only)):
    e = await expenses.update(db, await expense_or_404(expense_id), expense_fields(body), _by(admin), can_approve(admin))
    if not e:
        raise HTTPException(status_code=409, detail=CHANGED_MEANWHILE)
    await log_expense(admin, "expense.update", e)
    return e


@api_router.post("/admin/finance/expenses/{expense_id}/decision")
async def decide_expense(expense_id: str, body: ExpenseDecisionIn, admin: dict = Depends(expense_approver)):
    before = await expense_or_404(expense_id)
    if before["status"] != "en_attente":
        raise HTTPException(status_code=409, detail="Cette dépense n'attend plus de validation")
    e = await expenses.decide(db, before, body.status, _by(admin), body.note.strip())
    if not e:
        raise HTTPException(status_code=409, detail=CHANGED_MEANWHILE)
    await log_expense(admin, "expense.decision", e, status=body.status)
    return e


@api_router.delete("/admin/finance/expenses/{expense_id}")
async def delete_expense(expense_id: str, admin: dict = Depends(finance_only)):
    e = await expense_or_404(expense_id)
    if e["status"] == "validee" and not can_approve(admin) and (await expenses.load_settings(db))["approval"]:
        raise HTTPException(status_code=403, detail="Une dépense validée ne peut être supprimée que par un super admin")
    e = await expenses.delete(db, expense_id) or e
    await log_expense(admin, "expense.delete", e, date=e["date"], note=e["note"], created_by=e["created_by"])
    return {"ok": True}


@api_router.post("/admin/finance/expenses/{expense_id}/files", dependencies=SENSITIVE)
async def add_expense_file(expense_id: str, file: UploadFile = File(...), admin: dict = Depends(finance_only)):
    await expense_or_404(expense_id)
    data = await file.read(expenses.MAX_FILE_BYTES + 1)
    if len(data) > expenses.MAX_FILE_BYTES:
        raise HTTPException(status_code=400, detail="Fichier trop lourd (max 4 Mo)")
    ctype = "application/pdf" if data[:5] == b"%PDF-" else sniff_image(data)
    if not ctype:
        raise HTTPException(status_code=400, detail="Justificatif en PDF ou en image uniquement (JPEG, PNG, WebP, GIF ou AVIF)")
    e = await expenses.attach(db, expense_id, file.filename or "", ctype, data, _by(admin))
    if not e:
        raise HTTPException(status_code=409, detail=f"{expenses.MAX_FILES} justificatifs au maximum par dépense")
    return e


@api_router.get("/admin/finance/expenses/{expense_id}/files/{file_id}")
async def read_expense_file(expense_id: str, file_id: str, _: dict = Depends(finance_only)):
    found = await expenses.read_attachment(db, expense_id, file_id)
    if not found:
        raise HTTPException(status_code=404, detail="Justificatif introuvable")
    return Response(found[1], media_type=found[0]["type"], headers={
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff", "Content-Security-Policy": "default-src 'none'; sandbox",
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(found[0]['name'], safe='')}"})


@api_router.delete("/admin/finance/expenses/{expense_id}/files/{file_id}")
async def delete_expense_file(expense_id: str, file_id: str, admin: dict = Depends(finance_only)):
    before = await expense_or_404(expense_id)
    if before["status"] == "validee" and not can_approve(admin) and (await expenses.load_settings(db))["approval"]:
        raise HTTPException(status_code=403, detail="Les justificatifs d'une dépense validée ne peuvent être retirés que par un super admin")
    e = await expenses.detach(db, expense_id, file_id, _by(admin))
    if not e:
        raise HTTPException(status_code=404, detail="Justificatif introuvable")
    return e


# ---------- Promo codes (rules in promos.py) ----------
class PromoCodeIn(BaseModel):
    code: str = Field(min_length=3, max_length=40)
    type: Literal["amount", "percent"]
    value: float = Field(gt=0, le=100000)
    min_subtotal: float = Field(default=0, ge=0, le=100000)
    max_discount: Optional[float] = Field(default=None, gt=0, le=100000)
    start: Optional[str] = Field(default=None, pattern=DATE_RX)
    end: Optional[str] = Field(default=None, pattern=DATE_RX)
    max_uses: Optional[int] = Field(default=None, ge=1, le=100000)
    per_client: Optional[int] = Field(default=1, ge=1, le=1000)
    active: bool = True


@api_router.get("/admin/promos")
async def list_promos(_: dict = Depends(promos_only)):
    return await promos.listing(db)


@api_router.post("/admin/promos", status_code=201)
async def create_promo(body: PromoCodeIn, admin: dict = Depends(promos_only)):
    doc = await promos.save(db, body.model_dump(), _by(admin))
    await users_admin.log(db, admin, "promo.create", details={"label": doc["code"]})
    return doc


@api_router.put("/admin/promos/{code_id}")
async def update_promo(code_id: str, body: PromoCodeIn, admin: dict = Depends(promos_only)):
    doc = await promos.save(db, body.model_dump(), _by(admin), code_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Code promo introuvable")
    await users_admin.log(db, admin, "promo.update", details={"label": doc["code"]})
    return doc


@api_router.delete("/admin/promos/{code_id}")
async def delete_promo(code_id: str, admin: dict = Depends(promos_only)):
    doc = await promos.delete(db, code_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Code promo introuvable")
    await users_admin.log(db, admin, "promo.delete", details={"label": doc["code"]})
    return {"ok": True}


# ---------- Client credit (rules in credits.py) ----------
class CreditClientIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    phone: str = Field(pattern=r"^[0-9+\s]{8,20}$")
    email: str = Field(default="", max_length=200, pattern=r"^(|[^@\s]+@[^@\s]+\.[^@\s]+)$")
    address: str = Field(default="", max_length=300)
    note: str = Field(default="", max_length=2000)  # internal
    user_id: Optional[str] = Field(default=None, max_length=100)  # the account, if the client has one
    limit: Optional[float] = Field(default=None, ge=0, le=1000000)  # None = the default limit
    blocked: bool = False
    allowed: bool = False  # may ask for a credit themselves: needs an account


class CreditAllowedIn(BaseModel):
    allowed: bool


class CreditSettingsIn(BaseModel):
    split_counts: List[Literal[2, 3, 4]] = Field(default=[2, 3, 4], max_length=3)  # what the clients may choose; none = free request only
    split_min: float = Field(default=0, ge=0, le=1000000)  # smallest order that can be paid in several times
    open_areas: List[Annotated[str, Field(min_length=2, max_length=60)]] = Field(max_length=20)  # orders delivered there: any client may ask
    default_limit: Optional[float] = Field(default=None, ge=0, le=1000000)  # None = no limit
    auto_reminders: bool
    remind_before: int = Field(ge=0, le=30)
    remind_every: int = Field(ge=1, le=60)


class InstallmentIn(BaseModel):
    due: str = Field(pattern=DATE_RX)
    amount: float = Field(gt=0, le=1000000)


class CreditPlanIn(BaseModel):
    mode: Literal["echeancier", "libre"]
    installments: List[InstallmentIn] = Field(default=[], max_length=credits.MAX_INSTALLMENTS)
    due_date: Optional[str] = Field(default=None, pattern=DATE_RX)  # free payments: last day to have paid everything
    note: str = Field(default="", max_length=500)  # internal
    notify: bool = True


class CreditReplanIn(CreditPlanIn):
    rev: int


class CreditAcceptIn(CreditReplanIn):
    amount: float = Field(gt=0, le=1000000)  # the rest of the order is paid at delivery
    override: bool = False  # accepted over the client's limit


class CreditCreateIn(BaseModel):
    order_id: str = Field(max_length=64)
    note: str = Field(default="", max_length=500)


class CreditRevIn(BaseModel):
    rev: int


class CreditAttachIn(CreditRevIn):
    order_id: str = Field(max_length=64)
    other_client: bool = False  # confirmed: the order is under another name


class CreditDirectIn(CreditPlanIn):
    """A credit without order: an existing client file, and an article that is not on the site."""
    client_id: str = Field(max_length=64)
    article: str = Field(min_length=2, max_length=300)
    amount: float = Field(gt=0, le=1000000)  # the price; the plan covers what the advance leaves
    advance: float = Field(default=0, ge=0, le=1000000)  # received today
    method: Literal["especes", "carte", "virement", "cheque", "mobile", "autre"] = "especes"
    override: bool = False  # granted over the client's limit


class CreditReasonIn(BaseModel):
    rev: int
    reason: str = Field(min_length=3, max_length=300)
    notify: bool = True


class CreditWaiveIn(CreditReasonIn):
    amount: float = Field(gt=0, le=1000000)


class CreditPaymentIn(BaseModel):
    rev: int
    amount: float = Field(gt=0, le=1000000)
    date: str = Field(pattern=DATE_RX)
    method: Literal["especes", "carte", "virement", "cheque", "mobile", "autre"]
    reference: str = Field(default="", max_length=120)
    note: str = Field(default="", max_length=300)
    notify: bool = True


class CreditMessageIn(BaseModel):
    kind: Literal["rappel", "libre"]
    text: str = Field(default="", max_length=1000)


class CreditClientMessageIn(BaseModel):
    kind: Literal["bilan", "libre"]
    channels: List[Literal["site", "email", "whatsapp"]] = Field(min_length=1, max_length=3)
    text: str = Field(default="", max_length=1000)


class CreditCampaignIn(BaseModel):
    target: Literal["venue", "aujourdhui", "retard", "semaine", "sans_date", "doit"]
    kind: Literal["bilan", "libre"]
    channels: List[Literal["site", "email", "whatsapp"]] = Field(min_length=1, max_length=3)
    client_ids: List[Annotated[str, Field(max_length=64)]] = Field(min_length=1, max_length=2000)
    text: str = Field(default="", max_length=1000)


class CreditRequestIn(BaseModel):
    message: str = Field(default="", max_length=500)
    split: Optional[int] = Field(default=None, ge=2, le=4)  # in this many payments; None = as the message says


CREDITS = "/admin/credits"


def credit_filters(status: Literal["", "ouvert", "demande", "active", "soldee", "refusee", "annulee", "retard"] = "", q: str = Query("", max_length=80),
                   due: Literal["", "venue", "aujourdhui", "7", "30", "sans_date"] = "", age: Literal["", "1-30", "31-60", "61-90", "90+"] = "",
                   kind: Literal["", "commande", "article"] = "", start: str = Query("", pattern=OPTIONAL_DATE_RX), end: str = Query("", pattern=OPTIONAL_DATE_RX),
                   least: float = Query(0, ge=0, le=1000000), sort: str = Query("", pattern=r"^-?[a-z]*$", max_length=12)) -> dict:
    """The filters of the list of credits, the same for the page and its files."""
    return {"status": status, "q": q, "due": due, "age": age, "kind": kind, "start": start, "end": end, "least": least, "sort": sort}


def credit_client_filters(q: str = Query("", max_length=80), account: Literal["", "avec", "sans"] = "", sort: str = Query("", pattern=r"^-?[a-z]*$", max_length=12),
                          situation: Literal["", "doit", "venue", "retard", "semaine", "sans_date", "plafond", "bloque", "zero"] = "doit") -> dict:
    return {"q": q, "account": account, "situation": situation, "sort": sort}


def credit_plan(body: CreditPlanIn) -> dict:
    return {"mode": body.mode, "installments": [{"due": valid_day(i.due), "amount": i.amount} for i in body.installments],
            "due_date": body.due_date and valid_day(body.due_date), "note": body.note.strip()}


async def credit_client_fields(body: CreditClientIn) -> dict:
    if body.user_id and not await db.users.find_one({"user_id": body.user_id}, {"_id": 1}):
        raise HTTPException(status_code=400, detail="Compte client introuvable")
    return {**body.model_dump(), "allowed": body.allowed and bool(body.user_id) and not body.blocked}


async def log_credit(admin: dict, action: str, c: dict, **extra) -> None:
    await users_admin.log(db, admin, action, {"user_id": c.get("user_id"), "email": ""},
                          {"credit_id": c["id"], "label": f"{c['number']} · {c['client_name']} · {credits.subject(c)}", **extra})


async def tell_credit_client(c: dict, kind: str, by: str, text: str = "", payment: Optional[dict] = None) -> list:
    """News of a credit: on the site, by e-mail and WhatsApp, and kept in the credit's messages. Never fails the request."""
    try:
        client = await credits.get_client(db, c["client_id"])
        order = await db.orders.find_one({"id": c["order_id"]}, {"_id": 0, "id": 1, "number": 1, "whatsapp_consent": 1, "email": 1}) or {}
        m = credits.message(kind, credits.view(c, today_tn()), text, payment)
        if c.get("user_id"):
            await notifications.add_credit(db, c, m)
        contact = {"name": client["name"], "phone": client["phone"], "email": client["email"] or order.get("email", ""), "account": bool(c.get("user_id"))}
        sent = await run_notifications(notify.notify_credit, contact, m, order)
        entry = {"at": now_iso(), "by": by, "kind": kind, "text": m["text"], "site": bool(c.get("user_id")), "sent": sent}
        await db.credits.update_one({"id": c["id"]}, {"$push": {"messages": {"$each": [entry], "$slice": -200}}})
        return sent
    except Exception as exc:
        logger.error("credit message failed for %s: %s", c.get("number"), exc)
        return [{"channel": "system", "to": "", "ok": False, "error": "Message non envoyé", "at": now_iso()}]


async def credit_done(admin: dict, action: str, c: dict, kind: str = "", payment: Optional[dict] = None, **extra) -> dict:
    """End of every change: journal, message to the client if asked, fresh detail."""
    await log_credit(admin, action, c, **extra)
    if kind:
        await tell_credit_client(c, kind, _by(admin), payment=payment)
    return await credits.detail(db, await credits.get(db, c["id"]), today_tn())


def credit_file(data: bytes, name: str, kind: str = "pdf") -> Response:
    return Response(data, media_type=purchase_export.MEDIA_TYPES[kind], headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(name, safe='')}", "Cache-Control": "private, no-store"})


@api_router.get(CREDITS)
async def list_credits(filters: dict = Depends(credit_filters), _: dict = Depends(credits_only)):
    return await credits.overview(db, today_tn(), **filters)


@api_router.get(f"{CREDITS}/todo")
async def credits_todo(_: dict = Depends(credits_only)):
    return {"todo": await credits.todo(db, today_tn())}


@api_router.get(f"{CREDITS}/export")
async def export_credits(filters: dict = Depends(credit_filters), format: Literal["xlsx", "pdf"] = "xlsx", client_id: str = Query("", max_length=64),
                         _: dict = Depends(credits_only)):
    rows = await credits.find(db, today_tn(), client_id=client_id, **filters)
    data = await (run_in_threadpool(credit_export.credits_pdf, rows, today_tn()) if format == "pdf" else run_in_threadpool(credit_export.to_xlsx, rows))
    return credit_file(data, f"credits-{today_tn()}.{format}", format)


@api_router.get(f"{CREDITS}/stats")
async def credit_stats(start: str = Query("", pattern=OPTIONAL_DATE_RX), end: str = Query("", pattern=OPTIONAL_DATE_RX), _: dict = Depends(credits_only)):
    return credits.analysis(await credits.find(db, today_tn()), today_tn(), start, end)


@api_router.get(f"{CREDITS}/stats/export")
async def export_credit_stats(start: str = Query("", pattern=OPTIONAL_DATE_RX), end: str = Query("", pattern=OPTIONAL_DATE_RX), _: dict = Depends(credits_only)):
    s = credits.analysis(await credits.find(db, today_tn()), today_tn(), start, end)
    return credit_file(await run_in_threadpool(credit_export.stats_xlsx, s, start, end, today_tn()), f"statistiques-credits-{today_tn()}.xlsx", "xlsx")


@api_router.get(f"{CREDITS}/campaigns")
async def credit_campaigns(target: Literal["venue", "aujourdhui", "retard", "semaine", "sans_date", "doit"] = "venue", _: dict = Depends(credits_only)):
    """Who a campaign would reach, on which channels, with the message of each; and the latest campaigns."""
    found = await credits.campaign_clients(db, target, today_tn())
    gate = asyncio.Semaphore(20)

    async def reach(x: dict) -> dict:
        async with gate:
            return await credit_client_reach(x)
    reaches = await asyncio.gather(*(reach(x) for x in found))
    keep = ("id", "name", "phone", "active", "balance", "late_amount", "late_since", "late_days", "due_now", "next_due", "last_notice")
    return {"clients": [{**{k: x[k] for k in keep}, "text": x["summary"]["text"], "problems": r["problems"], "chat": bool(r["chat"])} for x, r in zip(found, reaches)],
            "campaigns": await credits.campaigns(db)}


@api_router.get(f"{CREDITS}/campaigns/export")
async def export_credit_campaign(target: Literal["venue", "aujourdhui", "retard", "semaine", "sans_date", "doit"] = "venue", _: dict = Depends(credits_only)):
    found = await credits.campaign_clients(db, target, today_tn())
    return credit_file(await run_in_threadpool(credit_export.campaign_xlsx, found), f"relances-{today_tn()}.xlsx", "xlsx")


@api_router.post(f"{CREDITS}/campaigns", status_code=201, dependencies=SENSITIVE)
async def add_credit_campaign(body: CreditCampaignIn, admin: dict = Depends(credits_only)):
    """Written first, sent by the calls to /send: nothing leaves here."""
    text = body.text.strip()
    if body.kind == "libre" and not text:
        raise HTTPException(status_code=400, detail="Écris le message")
    c = await credits.create_campaign(db, body.target, body.kind, text, list(dict.fromkeys(body.channels)), body.client_ids, _by(admin), today_tn())
    await users_admin.log(db, admin, "credit.campaign", details={"label": f"{credits.TARGETS[body.target]} · {len(c['clients'])} client(s)", "channels": body.channels})
    return credits.campaign_view(c)


@api_router.post(f"{CREDITS}/campaigns/{{campaign_id}}/send")
async def send_credit_campaign(campaign_id: str, admin: dict = Depends(credits_only)):
    """Writes to the next clients for a few seconds; the page calls again until nobody is left (`counts.en_attente`)."""
    camp, end = await credits.get_campaign(db, campaign_id), asyncio.get_running_loop().time() + 12
    while client_id := await credits.claim_campaign_client(db, campaign_id):
        try:
            result = await write_campaign_client(camp, client_id, _by(admin))
        except Exception as exc:
            logger.error("credit campaign %s failed for %s: %s", campaign_id, client_id, exc)
            result = ("echec", [], "Erreur pendant l'envoi : vérifie la fiche avant de réécrire")
        await credits.close_campaign_client(db, campaign_id, client_id, *result)
        if asyncio.get_running_loop().time() > end:
            break
    return credits.campaign_view(await credits.get_campaign(db, campaign_id))


async def write_campaign_client(camp: dict, client_id: str, by: str) -> tuple:
    """(state, channels used, error). The figures are read again: the client may have paid since the campaign was made."""
    today = today_tn()
    c, rows = await credits.get_client(db, client_id), await credits.find(db, today, client_id=client_id)
    if not credits.CLIENT_SITUATIONS[camp["target"]]({**c, **credits.client_figures(rows, today)}, today):
        return "ignore", [], "N'est plus concerné : a payé, ou ses dates ont changé"
    m = credits.summary(c, rows) if camp["kind"] == "bilan" else free_credit_message(camp["text"])
    reach = await credit_client_reach(c)
    channels = [k for k in camp["channels"] if not credit_channel_problem(reach, k, m)]
    if not channels:
        return "echec", [], " · ".join(f"{CHANNEL_NAMES[k]} : {credit_channel_problem(reach, k, m)}" for k in camp["channels"])
    site, sent = await deliver_credit_client(c, m, reach, channels, by, camp["kind"], campaign_id=camp["id"])
    via = [*(["site"] if site else []), *(s["channel"] for s in sent if s["ok"])]
    return ("envoye" if via else "echec"), via, " · ".join(f"{CHANNEL_NAMES.get(s['channel'], 'Envoi')} : {s.get('error') or 'échec'}" for s in sent if not s["ok"])


@api_router.put(f"{CREDITS}/settings")
async def set_credit_settings(body: CreditSettingsIn, admin: dict = Depends(credits_only)):
    cfg = await credits.save_settings(db, body.model_dump())
    await users_admin.log(db, admin, "credit.settings", details={
        "label": f"Villes autorisées : {', '.join(cfg['open_areas']) or 'aucune'} · plafond {'aucun' if cfg['default_limit'] is None else credits.dt(cfg['default_limit'])}"})
    return cfg


@api_router.get(f"{CREDITS}/orders")
async def credit_orders(q: str = Query("", max_length=80), client_id: str = Query("", max_length=64), _: dict = Depends(credits_only)):
    return await credits.eligible_orders(db, q, await credits.get_client(db, client_id) if client_id else None)


@api_router.get(f"{CREDITS}/attachable")
async def attachable_credits(order_id: str = Query(max_length=64), q: str = Query("", max_length=80), _: dict = Depends(credits_only)):
    return await credits.attachable(db, order_id, q, today_tn())


@api_router.get(f"{CREDITS}/accounts")
async def credit_accounts(q: str = Query(min_length=2, max_length=80), _: dict = Depends(credits_only)):
    """Accounts without a file yet, to create one from them."""
    taken = await db.credit_clients.distinct("user_id", {"user_id": {"$type": "string"}})
    rx = {"$regex": re.escape(q.strip()), "$options": "i"}
    return await db.users.find({"$and": [IN_ENV, {"user_id": {"$nin": taken}}, {"$or": [{"email": rx}, {"name": rx}, {"phone": rx}]}]},
                               {"_id": 0, "user_id": 1, "email": 1, "name": 1, "phone": 1}).to_list(10)


@api_router.get(f"{CREDITS}/clients")
async def credit_clients(q: str = Query("", max_length=80), allowed: bool = False, _: dict = Depends(credits_only)):
    return await credits.clients(db, q, today_tn(), allowed)


@api_router.get(f"{CREDITS}/clients/table")
async def credit_client_table(filters: dict = Depends(credit_client_filters), _: dict = Depends(credits_only)):
    return await credits.client_table(db, today_tn(), **filters)


@api_router.get(f"{CREDITS}/clients/export")
async def export_credit_clients(filters: dict = Depends(credit_client_filters), format: Literal["xlsx", "pdf"] = "xlsx", _: dict = Depends(credits_only)):
    t = await credits.client_table(db, today_tn(), **filters)
    data = await (run_in_threadpool(credit_export.clients_pdf, t["items"], today_tn()) if format == "pdf" else run_in_threadpool(credit_export.clients_xlsx, t["items"]))
    return credit_file(data, f"clients-credits-{today_tn()}.{format}", format)


@api_router.post(f"{CREDITS}/clients", status_code=201)
async def add_credit_client(body: CreditClientIn, admin: dict = Depends(credits_only)):
    c = await credits.save_client(db, await credit_client_fields(body), _by(admin))
    await users_admin.log(db, admin, "credit.client", {"user_id": c["user_id"], "email": c["email"]}, {"label": c["name"], "created": True})
    return c


@api_router.get(f"{CREDITS}/clients/{{client_id}}")
async def credit_client(client_id: str, _: dict = Depends(credits_only)):
    return await credit_client_file(client_id)


async def credit_client_reach(c: dict) -> dict:
    """How the client can be written to. `problems`: why a channel cannot be used. `chat`: they wrote on WhatsApp less than
    24 hours ago, so any text may be sent there; otherwise only the approved template."""
    order = await credits.last_contact(db, c)
    email, phone = c["email"] or order.get("email", ""), whatsapp.phone_e164(c["phone"])
    chat = await wa_inbox.conversation(db, phone) if phone else None
    problems = {
        "site": "" if c.get("user_id") else "pas de compte sur le site",
        "email": "aucune adresse e-mail sur la fiche" if not email else "" if notify.email_enabled() else "e-mail non configuré",
        "whatsapp": ("numéro de téléphone invalide" if not phone else "ce client a refusé les messages WhatsApp" if not notify.whatsapp_accepted(order)
                     else "" if whatsapp.enabled() else "envoi automatique non configuré")}
    return {"email": email, "problems": problems, "chat": chat if chat and wa_inbox.open_until(chat) else None}


async def credit_client_file(client_id: str) -> dict:
    c = await credits.get_client(db, client_id)
    rows = await credits.find(db, today_tn(), client_id=client_id)
    reach, m = await credit_client_reach(c), credits.summary(c, rows)
    return {**c, **credits.client_figures(rows, today_tn()), **await credits.standing(db, c), "credits": await credits.with_orders(db, [credits.light(v) for v in rows]), "messages": c.get("messages", []),
            "summary": m and m["text"], "reach": {**reach, "chat": bool(reach["chat"])}}


CHANNEL_NAMES = {"site": "Site", "email": "E-mail", "whatsapp": "WhatsApp"}


def free_credit_message(text: str) -> dict:
    return {"title": "Message au sujet de tes crédits WMARKET", "text": text, "template": "", "params": []}


def credit_channel_problem(reach: dict, channel: str, m: dict) -> str:
    """Why this message cannot leave on this channel, or nothing."""
    if reach["problems"][channel]:
        return reach["problems"][channel]
    return whatsapp.ERRORS[131047] if channel == "whatsapp" and not reach["chat"] and not m["template"] else ""


@api_router.post(f"{CREDITS}/clients/{{client_id}}/opened")
async def credit_whatsapp_opened(client_id: str, admin: dict = Depends(credits_only)):
    """The shop opened WhatsApp with the message ready: kept in the file, since the site cannot see whether it was sent."""
    c = await credits.get_client(db, client_id)
    m = credits.summary(c, await credits.find(db, today_tn(), client_id=client_id))
    if not m:
        raise HTTPException(status_code=409, detail="Ce client ne doit rien")
    entry = {"at": now_iso(), "by": _by(admin), "kind": "bilan", "text": m["text"], "site": False, "sent": [], "manual": True}
    await credits.add_client_message(db, client_id, entry)
    return {"at": entry["at"]}


@api_router.post(f"{CREDITS}/clients/{{client_id}}/message")
async def message_credit_client(client_id: str, body: CreditClientMessageIn, admin: dict = Depends(credits_only)):
    """One message about all the credits of a client, on the channels the shop picked."""
    c, text = await credits.get_client(db, client_id), body.text.strip()
    if body.kind == "bilan":
        m = credits.summary(c, await credits.find(db, today_tn(), client_id=client_id))
        if not m:
            raise HTTPException(status_code=409, detail="Ce client ne doit rien : écris un message libre")
    elif not text:
        raise HTTPException(status_code=400, detail="Écris le message")
    else:
        m = free_credit_message(text)
    reach = await credit_client_reach(c)
    blocked = [f"{CHANNEL_NAMES[k]} : {problem}" for k in CHANNEL_NAMES if k in body.channels and (problem := credit_channel_problem(reach, k, m))]
    if blocked:  # before anything leaves: no half-sent message
        raise HTTPException(status_code=409, detail=" · ".join(blocked))
    await deliver_credit_client(c, m, reach, body.channels, _by(admin), body.kind)
    await users_admin.log(db, admin, "credit.client_message", {"user_id": c["user_id"], "email": c["email"]},
                          {"label": c["name"], "channels": body.channels})
    return await credit_client_file(client_id)


async def deliver_credit_client(c: dict, m: dict, reach: dict, channels: list, by: str, kind: str, **extra) -> tuple:
    """(on the site?, results of the other channels), kept in the client's file. Only channels without problem."""
    site, sent = "site" in channels, []
    if site:
        await notifications.add_credit_client(db, c, m)
    chat = reach["chat"] if "whatsapp" in channels else None
    contact = {"name": c["name"], "phone": c["phone"] if "whatsapp" in channels else "",
               "email": reach["email"] if "email" in channels else "", "account": bool(c.get("user_id"))}
    if contact["email"] or (contact["phone"] and not chat):
        sent = await run_notifications(notify.notify_credit, contact, {**m, "template": "" if chat else m["template"]}, {})
    if chat:
        full = f"Bonjour {c['name']},\n\n{m['text']}\n\nWMARKET"
        message_id, error = await run_in_threadpool(whatsapp.send_text, chat, full)
        sent.append({"channel": "whatsapp", "to": whatsapp.phone_e164(c["phone"]), "ok": not error, **({"error": error} if error else {}), "at": now_iso()})
        try:
            await wa_inbox.note_health(db, error)
            if not error:
                await wa_inbox.record_sent(db, chat, message_id, full, by, c["name"])
        except Exception as exc:  # the message left: never invite the shop to send it again
            logger.error("WhatsApp message not stored: %s", exc)
    await credits.add_client_message(db, c["id"], {"at": now_iso(), "by": by, "kind": kind, "text": m["text"], "site": site, "sent": sent, **extra})
    return site, sent


@api_router.put(f"{CREDITS}/clients/{{client_id}}")
async def update_credit_client(client_id: str, body: CreditClientIn, admin: dict = Depends(credits_only)):
    before = await credits.get_client(db, client_id)
    c = await credits.save_client(db, await credit_client_fields(body), _by(admin), client_id)
    await users_admin.log(db, admin, "credit.client", {"user_id": c["user_id"], "email": c["email"]},
                          {"label": c["name"], "changes": {k: [before.get(k), c[k]] for k in ("limit", "blocked", "allowed") if before.get(k) != c.get(k)}})
    return c


@api_router.put(f"{CREDITS}/clients/{{client_id}}/allowed")
async def allow_credit_client(client_id: str, body: CreditAllowedIn, admin: dict = Depends(credits_only)):
    """Adds the client to the list of those who may ask for a credit, or takes them off it."""
    c = await credits.allow(db, client_id, body.allowed, _by(admin))
    await users_admin.log(db, admin, "credit.client", {"user_id": c["user_id"], "email": c["email"]},
                          {"label": c["name"], "changes": {"allowed": [not body.allowed, body.allowed]}})
    return c


@api_router.delete(f"{CREDITS}/clients/{{client_id}}")
async def delete_credit_client(client_id: str, admin: dict = Depends(credits_only)):
    c = await credits.delete_client(db, client_id)
    await users_admin.log(db, admin, "credit.client", {"user_id": c["user_id"], "email": c["email"]}, {"label": c["name"], "deleted": True})
    return {"ok": True}


@api_router.get(f"{CREDITS}/clients/{{client_id}}/statement")
async def credit_client_statement(client_id: str, _: dict = Depends(credits_only)):
    c = await credits.get_client(db, client_id)
    rows = [v for v in await credits.find(db, today_tn(), client_id=client_id) if v["status"] in ("active", "soldee")]
    return credit_file(await run_in_threadpool(credit_export.statement, c, rows[::-1], today_tn()), f"releve-{today_tn()}.pdf")


@api_router.post(CREDITS, status_code=201)
async def add_credit(body: CreditCreateIn, admin: dict = Depends(credits_only)):
    """A request entered by the shop, from an existing order. It is then accepted or refused like any other."""
    c = await credits.request(db, body.order_id, _by(admin), body.note.strip())
    return await credit_done(admin, "credit.create", c)


@api_router.post(f"{CREDITS}/direct", status_code=201)
async def add_direct_credit(body: CreditDirectIn, admin: dict = Depends(credits_only)):
    """A credit without order, for an article that is not on the site. It is granted at once."""
    article = " ".join(body.article.split())
    if len(article) < 2:
        raise HTTPException(status_code=400, detail="Indique l'article vendu")
    sale = {**body.model_dump(include={"client_id", "amount", "advance", "method"}), "article": article}
    c = await credits.open_direct(db, sale, {**credit_plan(body), "override": body.override}, _by(admin), today_tn())
    return await credit_done(admin, "credit.accept", c, "acceptation" if body.notify else "", amount=c["amount"], paid=c["paid"], over_limit=c["history"][0]["over_limit"])


@api_router.post(f"{CREDITS}/import", dependencies=SENSITIVE)
async def import_credits(file: UploadFile = File(...), dry_run: bool = True, admin: dict = Depends(credits_only)):
    """The shop's former Excel file of credits (credit_import.py). dry_run=true only says what would be imported."""
    data = await file.read(credits.MAX_FILE_BYTES + 1)
    if len(data) > credits.MAX_FILE_BYTES:
        raise HTTPException(status_code=400, detail="Fichier trop lourd (max 4 Mo)")
    try:
        parsed = credit_import.parse(await run_in_threadpool(product_import.read_file, file.filename, data), today_tn())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if dry_run:
        return await credit_import.preview(db, parsed)
    out = await credit_import.run(db, parsed, _by(admin))
    await users_admin.log(db, admin, "credit.import", details={"label": f"{(file.filename or '')[:120]} · {out['imported']} crédit(s)", "amount": out["amount"], "paid": out["paid"]})
    return out


@api_router.get(f"{CREDITS}/{{credit_id}}")
async def get_credit(credit_id: str, _: dict = Depends(credits_only)):
    return await credits.detail(db, await credits.get(db, credit_id), today_tn())


@api_router.post(f"{CREDITS}/{{credit_id}}/order")
async def attach_credit_order(credit_id: str, body: CreditAttachIn, admin: dict = Depends(credits_only)):
    """Attaches a credit made without order to an order that exists."""
    c = await credits.attach_order(db, credit_id, body.rev, body.order_id, body.other_client, _by(admin))
    return await credit_done(admin, "credit.attach", c, article=c["article"])


@api_router.post(f"{CREDITS}/{{credit_id}}/order/detach")
async def detach_credit_order(credit_id: str, body: CreditRevIn, admin: dict = Depends(credits_only)):
    c = await credits.detach_order(db, credit_id, body.rev, _by(admin))
    return await credit_done(admin, "credit.detach", c, order=c["history"][-1]["note"])


@api_router.post(f"{CREDITS}/{{credit_id}}/accept")
async def accept_credit(credit_id: str, body: CreditAcceptIn, admin: dict = Depends(credits_only)):
    c = await credits.accept(db, credit_id, body.rev, {**credit_plan(body), "amount": body.amount, "override": body.override}, _by(admin), today_tn())
    return await credit_done(admin, "credit.accept", c, "acceptation" if body.notify else "", amount=c["amount"], over_limit=c["history"][-1]["over_limit"])


@api_router.post(f"{CREDITS}/{{credit_id}}/refuse")
async def refuse_credit(credit_id: str, body: CreditReasonIn, admin: dict = Depends(credits_only)):
    c = await credits.refuse(db, credit_id, body.rev, body.reason.strip(), _by(admin))
    return await credit_done(admin, "credit.refuse", c, "refus" if body.notify else "", reason=c["refusal"])


@api_router.post(f"{CREDITS}/{{credit_id}}/plan")
async def replan_credit(credit_id: str, body: CreditReplanIn, admin: dict = Depends(credits_only)):
    c = await credits.replan(db, credit_id, body.rev, credit_plan(body), _by(admin), today_tn())
    return await credit_done(admin, "credit.plan", c, "echeancier" if body.notify else "")


@api_router.post(f"{CREDITS}/{{credit_id}}/payments", status_code=201)
async def add_credit_payment(credit_id: str, body: CreditPaymentIn, admin: dict = Depends(credits_only)):
    p = {"amount": body.amount, "date": valid_day(body.date), "method": body.method, "reference": body.reference.strip(), "note": body.note.strip()}
    c = await credits.pay(db, credit_id, body.rev, p, _by(admin), today_tn())
    p = c["payments"][-1]
    return await credit_done(admin, "credit.payment", c, "paiement" if body.notify else "", payment=p, amount=p["amount"])


@api_router.post(f"{CREDITS}/{{credit_id}}/payments/{{payment_id}}/cancel")
async def cancel_credit_payment(credit_id: str, payment_id: str, body: CreditReasonIn, admin: dict = Depends(credits_only)):
    c = await credits.cancel_payment(db, credit_id, body.rev, payment_id, body.reason.strip(), _by(admin), today_tn())
    return await credit_done(admin, "credit.payment_cancel", c, amount=c["history"][-1]["amount"], reason=body.reason.strip())


@api_router.get(f"{CREDITS}/{{credit_id}}/payments/{{payment_id}}/receipt")
async def credit_receipt(credit_id: str, payment_id: str, _: dict = Depends(credits_only)):
    c = await credits.get(db, credit_id)
    p = next((x for x in c["payments"] if x["id"] == payment_id and not x.get("cancelled")), None)
    if not p:
        raise HTTPException(status_code=404, detail="Paiement introuvable ou annulé")
    return credit_file(await run_in_threadpool(credit_export.receipt, c, p), f"recu-{c['number']}-{p['date']}.pdf")


@api_router.post(f"{CREDITS}/{{credit_id}}/waive")
async def waive_credit(credit_id: str, body: CreditWaiveIn, admin: dict = Depends(credits_only)):
    c = await credits.waive(db, credit_id, body.rev, body.amount, body.reason.strip(), _by(admin))
    return await credit_done(admin, "credit.waive", c, amount=body.amount, reason=body.reason.strip())


@api_router.post(f"{CREDITS}/{{credit_id}}/cancel")
async def cancel_credit(credit_id: str, body: CreditReasonIn, admin: dict = Depends(credits_only)):
    c = await credits.cancel(db, credit_id, body.rev, body.reason.strip(), _by(admin))
    return await credit_done(admin, "credit.cancel", c, reason=body.reason.strip())


@api_router.delete(f"{CREDITS}/{{credit_id}}", dependencies=SENSITIVE)
async def delete_credit(credit_id: str, body: CreditReasonIn, admin: dict = Depends(require_permission("credits.delete"))):
    """Deletes a credit for good, whatever its state; the log keeps the amounts erased."""
    c = await credits.delete(db, credit_id, body.rev)
    await log_credit(admin, "credit.delete", c, reason=body.reason.strip(), status=c["status"], amount=c["amount"], paid=c["paid"])
    return {"ok": True, "number": c["number"]}


@api_router.post(f"{CREDITS}/{{credit_id}}/message")
async def message_credit(credit_id: str, body: CreditMessageIn, admin: dict = Depends(credits_only)):
    c = await credits.get(db, credit_id)
    kind, text = body.kind, body.text.strip()
    if kind == "rappel":
        if c["status"] != "active":
            raise HTTPException(status_code=409, detail="Rien à rappeler : ce crédit n'est pas en cours")
        v = credits.view(c, today_tn())
        if not (v["late_amount"] or v["next_due"]):
            raise HTTPException(status_code=409, detail="Ce crédit n'a pas de date de paiement : écris un message libre")
        kind = "retard" if v["late_amount"] else "rappel"
    elif not text:
        raise HTTPException(status_code=400, detail="Écris le message")
    await tell_credit_client(c, kind, _by(admin), text)
    return await credits.detail(db, await credits.get(db, credit_id), today_tn())


@api_router.get(f"{CREDITS}/{{credit_id}}/pdf")
async def credit_pdf(credit_id: str, _: dict = Depends(credits_only)):
    c = await credits.get(db, credit_id)
    if c["status"] not in ("active", "soldee"):
        raise HTTPException(status_code=409, detail="Ce crédit n'est pas accordé")
    d = await credits.detail(db, c, today_tn())
    return credit_file(await run_in_threadpool(credit_export.agreement, d), f"credit-{c['number']}.pdf")


@api_router.post(f"{CREDITS}/{{credit_id}}/files", dependencies=SENSITIVE)
async def add_credit_file(credit_id: str, file: UploadFile = File(...), kind: Literal["facture", "contrat", "identite", "paiement", "autre"] = Form("autre"),
                          admin: dict = Depends(credits_only)):
    data, ctype = await private_document(file)
    c = await credits.attach(db, credit_id, kind, file.filename or "", ctype, data, _by(admin))
    return await credits.detail(db, c, today_tn())


@api_router.get(f"{CREDITS}/{{credit_id}}/files/{{file_id}}")
async def read_credit_file(credit_id: str, file_id: str, _: dict = Depends(credits_only)):
    return private_response(*await credits.read_document(db, credit_id, file_id))


@api_router.delete(f"{CREDITS}/{{credit_id}}/files/{{file_id}}")
async def delete_credit_file(credit_id: str, file_id: str, admin: dict = Depends(credits_only)):
    c = await credits.detach(db, credit_id, file_id, _by(admin))
    await log_credit(admin, "credit.file_delete", c)
    return await credits.detail(db, c, today_tn())


@api_router.get("/credits/me")
async def my_credits(member: dict = Depends(current_member)):
    """`open` and `areas`: which orders the client may ask to pay later (credits.access)."""
    found = await db.credits.find({"user_id": member["user_id"]}, {"_id": 0}).sort("created_at", -1).to_list(200)
    return {**await credits.access(db, member["user_id"]), "items": [credits.client_view(c, today_tn()) for c in found]}


@api_router.post("/orders/{order_id}/credit", status_code=201)
async def ask_credit(order_id: str, body: CreditRequestIn, member: dict = Depends(current_member)):
    await rate_limit.enforce(db, f"credit:{member['user_id']}", 5)
    c = await credits.request(db, order_id, "client", body.message.strip(), member["user_id"], body.split)
    await run_notifications(notify.notify_credit_request, c)
    return credits.client_view(c, today_tn())


@api_router.post("/credits/{credit_id}/withdraw")
async def withdraw_credit(credit_id: str, member: dict = Depends(current_member)):
    return credits.client_view(await credits.withdraw(db, credit_id, member["user_id"]), today_tn())


async def send_credit_reminders(budget_s: float = 25) -> dict:
    """Daily (cron): the clients' reminders, then one e-mail to the shop with the credits concerned."""
    end, auto, sent = asyncio.get_running_loop().time() + budget_s, (await credits.load_settings(db))["auto_reminders"], 0
    due = []
    async for c, kind in credits.claim_reminders(db, today_tn()):
        due.append((c, kind))
        if auto:
            await tell_credit_client(c, kind, "système")
            sent += 1
        if asyncio.get_running_loop().time() > end:  # the others are reminded by the next run
            break
    if due:
        await run_notifications(notify.notify_credits_due, [(credits.view(c, today_tn()), kind) for c, kind in due])
    return {"due": len(due), "sent": sent}


# ---------- Order deletion (super admin) ----------
# A shipment still live at the carrier: deleting its order would leave a parcel without an order
LIVE_SHIPMENT = ("sending", "sent", "unknown")


class OrderDeleteIn(BaseModel):
    reason: str = Field(min_length=3, max_length=300)
    restock: bool = True  # put back the stock the order holds (confirmed, shipped or delivered)
    force: bool = False  # delete even with a shipment still live at the carrier


async def order_dependencies(order: dict) -> dict:
    """Everything attached to an order, as deleting it would remove or undo it."""
    oid, uid = order["id"], order.get("user_id")
    acc = await db.loyalty_accounts.find_one({"user_id": uid}, {"_id": 0, f"orders.{oid}": 1}) if uid else None
    points = ((acc or {}).get("orders") or {}).get(oid) or {}
    shipments = await db.shipments.find({"order_id": oid}, {"_id": 0, "id": 1, "status": 1, "barcode": 1,
                                                            "active_order_id": 1, "settlement_id": 1}).to_list(100)
    owed, cash = await credits.of_order(db, oid), order.get("cash_collected")
    return {
        "order_id": oid, "number": order.get("number", ""), "status": order["status"], "total": order.get("total", 0),
        "email": order.get("email", ""), "user_id": uid,
        "stock_units": sum(stock.held_units(order).values()) if _holds_stock(order) else 0,
        "loyalty_earned": points.get("earned", 0) or 0, "loyalty_redeemed": points.get("redeemed", 0) or 0,
        "loyalty_transactions": await db.loyalty_transactions.count_documents({"order_id": oid}),
        "reviews": await db.order_reviews.count_documents({"order_id": oid}),
        "notifications": await db.notifications.count_documents({"order_id": oid}),
        "shipments": len(shipments),
        "credits": [{k: c.get(k) for k in ("number", "status", "amount", "paid")} for c in owed],
        # The first collections by hand kept no amount
        "cash_collected": cash.get("amount", settlements.cash_due(order)) if cash else None,
        "settled_parcels": sum(1 for s in shipments if s.get("settlement_id")),
        "live_shipments": [{"id": s["id"], "barcode": s.get("barcode"), "status": s["status"]} for s in shipments
                           if s.get("active_order_id") and s["status"] in LIVE_SHIPMENT],
    }


@api_router.get("/admin/orders/{order_id}/delete-preview")
async def order_delete_preview(order_id: str, _: dict = Depends(require_permission("orders.delete"))):
    order = await db.orders.find_one({"id": order_id}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Commande introuvable")
    return await order_dependencies(order)


@api_router.get("/admin/orders/{order_id}")
async def admin_order(order_id: str, _: dict = Depends(orders_only)):
    """One order, opened from its number on another page."""
    order = await db.orders.find_one({"id": order_id}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Cette commande n'existe plus")
    return (await team_orders([order]))[0]


@api_router.delete("/admin/orders/{order_id}", dependencies=SENSITIVE)
async def delete_order(order_id: str, body: OrderDeleteIn, admin: dict = Depends(require_permission("orders.delete"))):
    """Deletes an order for good, with its dependencies: stock it holds put back, loyalty points it earned or used
    undone and its loyalty lines removed, its review, its notifications, its shipments, its credits (even paid) and the
    money collected for it. The action is logged, with the amounts erased."""
    order = await db.orders.find_one({"id": order_id}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Commande introuvable")
    deps = await order_dependencies(order)
    if deps["live_shipments"] and not body.force:
        codes = ", ".join(s["barcode"] or s["status"] for s in deps["live_shipments"])
        raise HTTPException(status_code=409, detail=f"Expédition encore active chez le transporteur ({codes}) : "
                                                    "annule-la d'abord, ou force la suppression")
    # Removed first and atomically: a second click or a concurrent call cannot undo the stock or the points twice
    order = await db.orders.find_one_and_delete({"id": order_id}, projection={"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Commande déjà supprimée")
    by, uid, warnings = _by(admin), order.get("user_id"), []
    await promos.give_back(db, order.get("promo"), order_id, uid)
    erased = await credits.delete_for_order(db, order_id)
    settled = await settlements.remove_parcels(db, await db.shipments.find({"order_id": order_id}, {"_id": 0, "id": 1, "settlement_id": 1}).to_list(100))
    if order.get("preorder"):  # the client's request stays, without a link to an order that no longer exists
        await db.preorders.update_one({"id": order["preorder"]["id"], "order.id": order_id}, {"$set": {"order": None}})
    await discounts.drop_documents(db, order)
    restocked = body.restock and _holds_stock(order)
    if restocked:
        await _restock(order, +1, by, "Commande supprimée")
    if uid:
        # The balance goes back to what it would be without this order (it may go below 0 if earned points were spent)
        for field in ("earned", "redeemed"):
            if deps[f"loyalty_{field}"]:
                try:
                    await loyalty.move_order_points(db, order, field, 0, by=by, cause="Commande supprimée")
                except loyalty.LoyaltyError as exc:
                    warnings.append(f"Points ({field}) non régularisés : {exc.detail}")
        await db.loyalty_accounts.update_one({"user_id": uid}, {"$unset": {f"orders.{order_id}": ""}})
    deleted = {
        "loyalty_transactions": (await db.loyalty_transactions.delete_many({"order_id": order_id})).deleted_count,
        "reviews": (await db.order_reviews.delete_many({"order_id": order_id})).deleted_count,
        "notifications": (await db.notifications.delete_many({"order_id": order_id})).deleted_count,
        "shipments": (await db.shipments.delete_many({"order_id": order_id})).deleted_count,
        "credits": len(erased),
    }
    money = {"credits": [{k: c.get(k) for k in ("number", "amount", "paid")} for c in erased],
             "cash_collected": deps["cash_collected"], "settled": settled}
    await users_admin.log(db, admin, "order.delete", {"user_id": uid, "email": order.get("email", "")}, {
        "number": order.get("number"), "status": order["status"], "total": order.get("total", 0),
        "reason": body.reason.strip(), "restocked_units": deps["stock_units"] if restocked else 0,
        "loyalty_earned": deps["loyalty_earned"], "loyalty_redeemed": deps["loyalty_redeemed"],
        "forced": bool(deps["live_shipments"]), "deleted": deleted, "money": money, "warnings": warnings})
    return {"ok": True, "number": order.get("number"), "restocked_units": deps["stock_units"] if restocked else 0,
            "deleted": deleted, "warnings": warnings}


@api_router.get("/admin/stats")
async def admin_stats(member: dict = Depends(staff_only)):
    counts = await product_counts()
    reviews_pending = await db.order_reviews.count_documents({"status": "pending"})
    out = {"products": counts["active"] + counts["inactive"], **{f"products_{k}": v for k, v in counts.items()},
           "reviews_pending": reviews_pending,
           "orders": await db.orders.count_documents({"status": {"$ne": "annulee"}}),
           "pending": await db.orders.count_documents({"status": "en_attente"})}
    if users_admin.has(member, "finance.view"):
        # Same rule as the purchase orders: confirmed orders only, returns and discounts taken off, delivery excluded
        revenue = 0.0
        async for o in db.orders.find({"status": {"$in": list(purchases.SOLD_STATUSES)}}, purchases.ORDER_FIELDS):
            revenue += sum(s["amount"] for lines in purchases.order_sales(o).values() for s in lines)
        out["revenue"] = round(revenue, 3)
    return out


# ---------- Users (back-office) ----------
class BlockIn(BaseModel):
    blocked: bool
    reason: str = Field(default="", max_length=300)


class UserNoteIn(BaseModel):
    note: str = Field(default="", max_length=2000)


async def staff_target(user_id: str) -> dict:
    target = await db.users.find_one({"user_id": user_id, **IN_ENV}, {"_id": 0})
    if target is None:
        raise HTTPException(status_code=404, detail="Utilisateur introuvable")
    return target


def user_rights(actor: dict, target: dict) -> dict:
    """What the actor may do on this account (the buttons the back-office shows)."""
    try:
        users_admin.check_can_act(actor, target)
        can_act = True
    except HTTPException:
        can_act = False
    return {"roles": users_admin.assignable_roles(actor) if can_act else [], "block": can_act, "note": can_act,
            "self": actor["user_id"] == target["user_id"]}


@api_router.get("/users")
async def list_users(q: Optional[str] = Query(default=None, max_length=80), role: Optional[str] = None,
                     status: Optional[str] = None, sort: str = "new",
                     page: int = Query(default=1, ge=1, le=10000), limit: int = Query(default=25, ge=1, le=100),
                     admin: dict = Depends(require_permission("users.view"))):
    out = await users_admin.list_users(db, IN_ENV, q, role, status, sort, page, limit)
    for u in out["users"]:
        u["can"] = user_rights(admin, u)
    return {**out, "roles": users_admin.assignable_roles(admin), "all_roles": ROLES,
            "summary": await users_admin.summary(db, users_admin.user_filter(IN_ENV, q, role, status)),
            "permissions": users_admin.PERMISSIONS, "permission_labels": users_admin.PERMISSION_LABELS}


@api_router.get("/users/export")
async def export_users(q: Optional[str] = Query(default=None, max_length=80), role: Optional[str] = None,
                       status: Optional[str] = None, sort: str = "new",
                       _: dict = Depends(require_permission("users.view"))):
    return {"users": await users_admin.export_users(db, IN_ENV, q, role, status, sort)}


@api_router.get("/users/{user_id}")
async def user_detail(user_id: str, admin: dict = Depends(require_permission("users.view"))):
    u = await staff_target(user_id)
    stats = (await users_admin.order_stats(db, [user_id])).get(user_id)
    acc = await db.loyalty_accounts.find_one({"user_id": user_id}, {"_id": 0, "card_number": 1, "balance": 1,
                                                                     "earned_total": 1, "used_total": 1})
    orders = await db.orders.find({"user_id": user_id}, {"_id": 0, "id": 1, "number": 1, "status": 1, "total": 1,
                                                         "created_at": 1, "items": 1}).sort("created_at", -1).to_list(10)
    return {
        **users_admin.row(u, stats, (acc or {}).get("balance")),
        "admin_note": u.get("admin_note", ""), "note_updated_at": u.get("note_updated_at"),
        "note_updated_by": u.get("note_updated_by", ""), "blocked_by": u.get("blocked_by", ""),
        "loyalty": acc,
        "addresses": await db.addresses.count_documents({"user_id": user_id}),
        "wishlist": await db.wishlist.count_documents({"user_id": user_id}),
        "reviews": await db.order_reviews.count_documents({"user_id": user_id}),
        "recent_orders": [{**{k: o.get(k) for k in ("id", "number", "status", "total", "created_at")},
                           "items": sum(i.get("qty", 1) for i in o.get("items", []))} for o in orders],
        "history": (await users_admin.audit_list(db, target_id=user_id, limit=50))["items"],
        "permissions": users_admin.permissions_for(u.get("role")),
        "can": user_rights(admin, u),
    }


@api_router.patch("/users/{user_id}/role", dependencies=SENSITIVE)
async def set_role(user_id: str, body: RoleIn, admin: dict = Depends(require_permission("users.view"))):
    target = await staff_target(user_id)
    before = effective_role(target.get("role"))
    users_admin.check_role_change(admin, target, body.role, await users_admin.active_superadmins(db, IN_ENV))
    if before != body.role:
        await db.users.update_one({"user_id": user_id}, {"$set": {"role": body.role}})
        await users_admin.log(db, admin, "user.role", target, {"from": before, "to": body.role})
    return {"user_id": user_id, "role": body.role}


@api_router.patch("/users/{user_id}/block")
async def set_blocked(user_id: str, body: BlockIn, admin: dict = Depends(require_permission("users.view"))):
    target = await staff_target(user_id)
    users_admin.check_block(admin, target, body.blocked, await users_admin.active_superadmins(db, IN_ENV))
    reason = body.reason.strip()
    if body.blocked and len(reason) < 3:
        raise HTTPException(status_code=400, detail="Indique le motif de la suspension")
    if body.blocked:
        change = {"$set": {"blocked": True, "blocked_reason": reason, "blocked_at": now_iso(), "blocked_by": _by(admin)}}
    else:
        change = {"$set": {"blocked": False}, "$unset": {"blocked_reason": "", "blocked_at": "", "blocked_by": ""}}
    if bool(target.get("blocked")) != body.blocked or (body.blocked and reason != target.get("blocked_reason")):
        await db.users.update_one({"user_id": user_id}, change)
        await users_admin.log(db, admin, "user.block" if body.blocked else "user.unblock", target,
                              {"reason": reason} if reason else {})
    return await user_detail(user_id, admin)


@api_router.patch("/users/{user_id}/note")
async def set_user_note(user_id: str, body: UserNoteIn, admin: dict = Depends(require_permission("users.view"))):
    target = await staff_target(user_id)
    users_admin.check_can_act(admin, target)
    note = body.note.strip()
    if note != (target.get("admin_note") or ""):
        await db.users.update_one({"user_id": user_id}, {"$set": {"admin_note": note, "note_updated_at": now_iso(),
                                                                  "note_updated_by": _by(admin)}})
        await users_admin.log(db, admin, "user.note", target, {"length": len(note)})
    return await user_detail(user_id, admin)


@api_router.post("/users/{user_id}/sync")
async def sync_user(user_id: str, admin: dict = Depends(require_permission("users.view"))):
    """Takes the e-mail and name again from Clerk (they are only copied when the account is created)."""
    target = await staff_target(user_id)
    try:
        data = await run_in_threadpool(_clerk_user, user_id)
    except requests.HTTPError as e:
        status = e.response.status_code if e.response is not None else 502
        raise HTTPException(status_code=404 if status == 404 else 502,
                            detail="Compte introuvable chez Clerk" if status == 404 else "Clerk indisponible")
    profile = profile_from_clerk(data)
    changed = {k: v for k, v in profile.items() if v and v != target.get(k)}
    if changed:
        await db.users.update_one({"user_id": user_id}, {"$set": changed})
        await users_admin.log(db, admin, "user.sync", target, {"fields": sorted(changed)})
    return await user_detail(user_id, admin)


@api_router.get("/admin/audit")
async def admin_audit(action: Optional[str] = None, target_id: Optional[str] = None, actor_id: Optional[str] = None,
                      page: int = Query(default=1, ge=1, le=10000), limit: int = Query(default=50, ge=1, le=100),
                      _: dict = Depends(require_permission("users.audit"))):
    return {**await users_admin.audit_list(db, target_id, action, actor_id, page, limit),
            "actions": list(users_admin.AUDIT_ACTIONS)}

# ---------- Loyalty programme ----------
async def loyalty_overview(user_id: str, account: dict) -> dict:
    """Balance, totals, tiers and history of one account, plus the points of orders not delivered yet."""
    settings = await loyalty.load_settings(db)
    open_orders = await db.orders.find({"user_id": user_id, "status": {"$in": ["en_attente", "confirmee", "en_preparation", "expediee"]}},
                                       {"_id": 0, "items": 1, "loyalty": 1}).to_list(200)
    unlocked = loyalty.can_redeem(account["balance"], settings["min_balance"])
    tiers = [{**t, "affordable": unlocked and account["balance"] >= t["points"]} for t in settings["tiers"] if t["active"]]
    return {**account, "pending_points": sum(loyalty.order_points(o) for o in open_orders), "tiers": tiers,
            "min_balance": settings["min_balance"], "can_redeem": unlocked,
            "points_per_dt": settings["points_per_dt"], "welcome_bonus": settings["welcome_bonus"],
            "history": await loyalty.history(db, user_id)}


@api_router.get("/loyalty/program")
async def loyalty_program():
    s = await loyalty.load_settings(db)
    return {**s, "tiers": [t for t in s["tiers"] if t["active"]]}


@api_router.get("/loyalty/me")
async def my_loyalty(member: dict = Depends(current_member)):
    acc = await loyalty.ensure_account(db, member["user_id"], member.get("email", ""), member.get("name", ""))
    out = await loyalty_overview(member["user_id"], acc)
    out["history"] = [loyalty.tx_view(t) for t in out["history"]]
    return out


@api_router.get("/admin/loyalty/settings")
async def admin_loyalty_settings(_: dict = Depends(loyalty_view)):
    return await loyalty.load_settings(db)


@api_router.put("/admin/loyalty/settings")
async def update_loyalty_settings(body: LoyaltySettingsIn, admin: dict = Depends(require_permission("loyalty.settings"))):
    saved = await loyalty.save_settings(db, [t.model_dump() for t in body.tiers], body.min_balance)
    await users_admin.log(db, admin, "loyalty.settings", details={"tiers": len(body.tiers), "min_balance": body.min_balance})
    return saved


@api_router.get("/admin/loyalty/accounts")
async def admin_loyalty_accounts(q: Optional[str] = None, _: dict = Depends(loyalty_view)):
    query: dict = {}
    if q and q.strip():
        rx = {"$regex": re.escape(q.strip()), "$options": "i"}
        query["$or"] = [{"email": rx}, {"name": rx}, {"card_number": rx}]
    accounts = await db.loyalty_accounts.find(query, loyalty.ACCOUNT_HIDDEN).sort("updated_at", -1).to_list(300)
    totals = await db.loyalty_accounts.aggregate([{"$match": query}, {"$group": {"_id": None, "n": {"$sum": 1}, "balance": {"$sum": "$balance"},
                                                              "earned": {"$sum": "$earned_total"}, "used": {"$sum": "$used_total"}}}]).to_list(1)
    t = totals[0] if totals else {}
    return {"accounts": accounts, "summary": {"accounts": t.get("n", 0), "balance": t.get("balance", 0),
                                              "earned": t.get("earned", 0), "used": t.get("used", 0)}}


@api_router.get("/admin/loyalty/accounts/{user_id}")
async def admin_loyalty_account(user_id: str, _: dict = Depends(loyalty_view)):
    acc = await loyalty.get_account(db, user_id)
    if not acc:
        raise HTTPException(status_code=404, detail="Compte fidélité introuvable")
    return await loyalty_overview(user_id, acc)


@api_router.post("/admin/loyalty/accounts/{user_id}")
async def create_loyalty_account(user_id: str, admin: dict = Depends(loyalty_manage)):
    """Opens the loyalty account of a client who has none yet (from Admin > Utilisateurs), welcome bonus included."""
    user = await staff_target(user_id)
    if await loyalty.get_account(db, user_id):
        raise HTTPException(status_code=409, detail="Ce client a déjà un compte fidélité")
    acc = await loyalty.ensure_account(db, user_id, user.get("email", ""), user.get("name", ""))
    await users_admin.log(db, admin, "loyalty.account_create", user, {"card_number": acc.get("card_number")})
    return await loyalty_overview(user_id, acc)


@api_router.post("/admin/loyalty/accounts/{user_id}/adjust")
async def adjust_loyalty(user_id: str, body: LoyaltyAdjustIn, admin: dict = Depends(loyalty_manage)):
    if user_id == admin["user_id"]:
        raise HTTPException(status_code=400, detail="Tu ne peux pas corriger tes propres points")
    before = await loyalty.get_account(db, user_id)
    acc = await loyalty.adjust(db, user_id, body.points, body.reason.strip(), body.op_id, admin.get("email") or "admin")
    if before and acc["balance"] != before["balance"]:  # not logged again when the same op_id is sent twice
        target = await db.users.find_one({"user_id": user_id}, {"_id": 0, "user_id": 1, "email": 1}) or {"user_id": user_id, "email": acc.get("email", "")}
        await users_admin.log(db, admin, "loyalty.adjust", target, {"points": body.points, "reason": body.reason.strip(),
                                                                    "balance_after": acc["balance"]})
    return await admin_loyalty_account(user_id, admin)

# ---------- Seed ----------
# ---------- Order reviews (EPIC 06) ----------
# ---------- Transporteur First Delivery (FD-01 … FD-09): rules in first_delivery.py ----------
FD = "/admin/carriers/first-delivery"
SHIPMENT_LIST_HIDDEN = {"_id": 0, "payload": 0, "errors": 0}


async def order_customers(order_ids) -> dict:
    """Name, phone and place of the client of each order (read from the order, so always up to date)."""
    ids = [i for i in dict.fromkeys(order_ids) if i]
    if not ids:
        return {}
    docs = await db.orders.find({"id": {"$in": ids}}, {"_id": 0, "id": 1, "customer": 1, "email": 1}).to_list(len(ids))
    out = {}
    for o in docs:
        c = o.get("customer") or {}
        out[o["id"]] = {"name": c.get("full_name", ""), "phone": c.get("phone", ""), "email": o.get("email", ""),
                        "city": ", ".join(filter(None, [c.get("locality"), c.get("delegation"), c.get("gouvernorat") or c.get("city")]))}
    return out


async def with_customers(shipments: list) -> list:
    customers = await order_customers(s.get("order_id") for s in shipments)
    return [{**s, "customer": customers.get(s.get("order_id"))} for s in shipments]


async def orders_matching_customer(q: str) -> list:
    """Orders whose client name or phone matches the search (digits compared without spaces)."""
    rx = {"$regex": re.escape(q), "$options": "i"}
    ors = [{"customer.full_name": rx}, {"customer.phone": rx}]
    digits = re.sub(r"\D", "", q)
    if len(digits) >= 4:  # « 20 123 456 » finds « 20123456 » and the other way round
        ors.append({"customer.phone": {"$regex": r"\D*".join(digits)}})
    docs = await db.orders.find({"$or": ors}, {"_id": 0, "id": 1}).to_list(500)
    return [d["id"] for d in docs]


class CarrierConfigIn(BaseModel):
    enabled: Optional[bool] = None
    api_url: Optional[str] = Field(default=None, max_length=200)
    token: Optional[str] = Field(default=None, max_length=4000)  # "" removes the saved token; never sent back
    fragile_default: Optional[bool] = None
    open_parcel_default: Optional[bool] = None
    auto_sync: Optional[bool] = None


class ShipmentOptionsIn(BaseModel):
    fragile: Optional[bool] = None  # None = default from the configuration
    open_parcel: Optional[bool] = None
    commentaire: Optional[str] = Field(default=None, max_length=250)  # None = the client's note
    exchanges: int = Field(default=0, ge=0, le=20)


class ShipmentCreateIn(ShipmentOptionsIn):
    force: bool = False  # resend an uncertain shipment without looking for it at the carrier first


class BulkShipmentIn(ShipmentOptionsIn):
    order_ids: List[str] = Field(min_length=1, max_length=fd.MAX_BATCH)


class ShipmentIdsIn(BaseModel):
    shipment_ids: List[str] = Field(min_length=1, max_length=fd.MAX_BATCH)
    reason: str = Field(default="", max_length=300)


class LinkBarcodeIn(BaseModel):
    barcode: str = Field(min_length=12, max_length=12, pattern=r"^\d{12}$")
    order_id: str = Field(default="", max_length=60)
    order_number: str = Field(default="", max_length=20)  # used when order_id is empty (search results)


class OrderLocalityIn(BaseModel):
    locality_id: int = Field(ge=1)


class CarrierSearchIn(BaseModel):
    barcode: str = Field(default="", max_length=12)
    date_from: str = Field(default="", pattern=r"^(|\d{4}-\d{2}-\d{2})$")
    date_to: str = Field(default="", pattern=r"^(|\d{4}-\d{2}-\d{2})$")
    state: Optional[int] = None
    page: int = Field(default=1, ge=1, le=10000)
    limit: int = Field(default=20, ge=1, le=100)


def _by(admin: dict) -> str:
    return admin.get("email") or "admin"


def _options(body: ShipmentOptionsIn) -> dict:
    return body.model_dump(include={"fragile", "open_parcel", "commentaire", "exchanges"})


def _date_range(date_from: Optional[str], date_to: Optional[str]) -> dict:
    for d in (date_from, date_to):
        if d and not re.match(DATE_RX, d):
            raise HTTPException(status_code=400, detail="Date invalide (AAAA-MM-JJ)")
    return {**({"$gte": date_from} if date_from else {}), **({"$lte": date_to + "T23:59:59.999999+00:00"} if date_to else {})}


@api_router.get("/localities")
async def public_localities(gouvernorat: Optional[str] = Query(default=None, max_length=40),
                            q: Optional[str] = Query(default=None, max_length=80)):
    """Delivery localities for the address forms (FD-US-006): only the carrier's ids and names."""
    if not gouvernorat and not (q and q.strip()):
        return {"items": []}
    return {"items": await fd.list_localities(db, gouvernorat, q)}


@api_router.get(f"{FD}/config")
async def carrier_config(_: dict = Depends(shipping_only)):
    return fd.public_config(await fd.load_config(db))


@api_router.put(f"{FD}/config")
async def update_carrier_config(body: CarrierConfigIn, admin: dict = Depends(require_permission("carrier.config"))):
    saved = await fd.save_config(db, body.model_dump(), _by(admin))
    changed = body.model_dump(exclude_none=True)
    # The token itself is never written to the log, only the fact that it changed
    await users_admin.log(db, admin, "carrier.config", details={
        "fields": sorted(changed), **{k: v for k, v in changed.items() if k != "token"}})
    return saved


@api_router.post(f"{FD}/test")
async def test_carrier(_: dict = Depends(shipping_only)):
    return await fd.test_connection(db)


@api_router.post(f"{FD}/localities/sync")
async def sync_carrier_localities(_: dict = Depends(shipping_only)):
    return await fd.sync_localities(db, await fd.make_client(db, require_enabled=False))


@api_router.get(f"{FD}/localities")
async def carrier_localities(gouvernorat: Optional[str] = None, q: Optional[str] = Query(default=None, max_length=80),
                             inactive: bool = False, _: dict = Depends(shipping_only)):
    items = await fd.list_localities(db, gouvernorat, q, include_inactive=inactive, limit=5000)
    config = await fd.load_config(db)
    return {"items": items, "count": len(items), "synced_at": config.get("localities_synced_at")}


async def _to_ship(limit: int = 200) -> list:
    """FD-US-033: confirmed orders with no shipment at the carrier yet, and why each one can or cannot be sent."""
    query = {"status": {"$in": ["confirmee", "en_preparation"]}, "pickup_point.type": {"$ne": "boutique"}, "$or": [{"shipment": None}, {"shipment.status": {"$in": ["failed", "unknown", "cancelled"]}}]}
    orders = await db.orders.find(query, {"_id": 0, "id": 1, "number": 1, "customer": 1, "total": 1, "status": 1, "items": 1,
                                          "created_at": 1, "shipment": 1, "credit": 1}).sort("created_at", 1).to_list(limit)
    ids = {o["customer"].get("locality_id") for o in orders if o.get("customer", {}).get("locality_id")}
    locs = {l["locality_id"]: l async for l in db.carrier_localities.find({"carrier": fd.CARRIER, "locality_id": {"$in": list(ids)}}, {"_id": 0})}
    return [{"id": o["id"], "number": o["number"], "total": settlements.cash_due(o), "created_at": o["created_at"], "customer": o["customer"],
             "units": sum(i["qty"] for i in o["items"]), "shipment": o.get("shipment"),
             "locality": fd.locality_view(locs[o["customer"]["locality_id"]]) if o["customer"].get("locality_id") in locs else None,
             "problems": fd.order_problems(o, locs.get(o["customer"].get("locality_id")))} for o in orders]


@api_router.get(f"{FD}/overview")
async def carrier_overview(_: dict = Depends(shipping_only)):
    by_status = {d["_id"]: d["n"] async for d in db.shipments.aggregate([{"$group": {"_id": "$status", "n": {"$sum": 1}}}])}
    by_state = {str(d["_id"]): d["n"] async for d in db.shipments.aggregate(
        [{"$match": {"status": "sent"}}, {"$group": {"_id": "$state_code", "n": {"$sum": 1}}}])}
    since = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
    errors_24h = await db.carrier_logs.count_documents({"ok": False, "at": {"$gte": since}})
    config = fd.public_config(await fd.load_config(db))
    return {"config": config, "by_status": {s: by_status.get(s, 0) for s in fd.SEND_STATUSES}, "by_state": by_state,
            "errors_24h": errors_24h, "to_ship": await _to_ship(), "states": fd.STATES, "final_states": fd.FINAL_STATES,
            "max_batch": fd.MAX_BATCH}


@api_router.get("/admin/shipments")
async def admin_shipments(status: Optional[str] = None, state: Optional[int] = None, q: Optional[str] = Query(default=None, max_length=80),
                          date_from: Optional[str] = None, date_to: Optional[str] = None, pickup: Optional[str] = None,
                          page: int = Query(default=1, ge=1, le=10000), limit: int = Query(default=50, ge=1, le=200),
                          _: dict = Depends(shipping_only)):
    """FD-05/06: shipments known to WMARKET, by send status, carrier state, period, barcode or order number."""
    query: dict = {}
    if state is not None:
        query["state_code"] = state
    if q and q.strip():
        rx = {"$regex": re.escape(q.strip()), "$options": "i"}
        query["$or"] = [{"barcode": rx}, {"order_number": rx}, {"order_id": {"$in": await orders_matching_customer(q.strip())}}]
    if date_from or date_to:
        query["created_at"] = _date_range(date_from, date_to)
    if pickup == "none":
        query["pickup_id"] = None
    elif pickup == "any":
        query["pickup_id"] = {"$type": "string"}
    sent = {d["_id"]: d["n"] async for d in db.shipments.aggregate([{"$match": query}, {"$group": {"_id": "$status", "n": {"$sum": 1}}}])}
    if status:
        query["status"] = status
    total = await db.shipments.count_documents(query)
    items = await db.shipments.find(query, SHIPMENT_LIST_HIDDEN).sort("created_at", -1).skip((page - 1) * limit).to_list(limit)
    return {"items": await with_customers(items), "total": total, "page": page, "pages": max(1, -(-total // limit)), "limit": limit,
            "by_status": {s: sent.get(s, 0) for s in fd.SEND_STATUSES}}


@api_router.get("/admin/shipments/{shipment_id}")
async def admin_shipment(shipment_id: str, _: dict = Depends(shipping_only)):
    s = await db.shipments.find_one({"id": shipment_id}, {"_id": 0})
    if not s:
        raise HTTPException(status_code=404, detail="Expédition introuvable")
    logs = await db.carrier_logs.find({"shipment_ids": shipment_id}, {"_id": 0, "expires_at": 0}).sort("at", -1).to_list(30)
    return {**(await with_customers([s]))[0], "logs": logs}


@api_router.get("/admin/orders/{order_id}/shipments")
async def order_shipments(order_id: str, _: dict = Depends(shipping_only)):
    """Every shipment of an order (the cancelled ones too), newest first."""
    return await db.shipments.find({"order_id": order_id}, {"_id": 0}).sort("created_at", -1).to_list(50)


@api_router.post("/admin/orders/{order_id}/shipment/preview")
async def preview_shipment(order_id: str, body: ShipmentOptionsIn, _: dict = Depends(shipping_only)):
    return await fd.preview(db, order_id, _options(body))


@api_router.post("/admin/orders/{order_id}/shipment")
async def create_shipment(order_id: str, body: ShipmentCreateIn, admin: dict = Depends(shipping_only)):
    return await fd.create_shipment(db, await fd.make_client(db), order_id, _by(admin), _options(body), force=body.force)


@api_router.patch("/admin/orders/{order_id}/locality")
async def set_order_locality(order_id: str, body: OrderLocalityIn, _: dict = Depends(orders_only)):
    """FD-US-006: the back office picks a valid locality; the gouvernorat, délégation and ville follow it."""
    loc = await fd.get_locality(db, body.locality_id)
    if not loc or not loc.get("active", True):
        raise HTTPException(status_code=400, detail="Localité inconnue")
    gov = next((g for g in GOUVERNORATS if fd.gov_key(g) == loc["gov_key"]), None)
    if not gov:
        raise HTTPException(status_code=400, detail=f"Gouvernorat inconnu : {loc['governorate_name']}")
    if await db.shipments.find_one({"order_id": order_id, "status": {"$in": ["sending", "sent"]}}, {"_id": 1}):
        raise HTTPException(status_code=409, detail="Expédition déjà envoyée : annule-la avant de changer l'adresse")
    o = await db.orders.find_one_and_update(
        {"id": order_id}, {"$set": {"customer.locality_id": loc["locality_id"], "customer.city": gov,
                                    "customer.delegation": loc["delegation_name"], "customer.locality": loc["locality_name"]}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not o:
        raise HTTPException(status_code=404, detail="Commande introuvable")
    return with_refs(o)


@api_router.post("/admin/shipments/bulk-create")
async def bulk_create_shipments(body: BulkShipmentIn, admin: dict = Depends(shipping_only)):
    return await fd.bulk_create(db, await fd.make_client(db), body.order_ids, _by(admin), _options(body))


@api_router.post("/admin/shipments/link")
async def link_shipment(body: LinkBarcodeIn, admin: dict = Depends(shipping_only)):
    """Attaches an existing First Delivery barcode to an order that was not synchronised."""
    if not body.order_id and not body.order_number:
        raise HTTPException(status_code=400, detail="Commande manquante")
    return await fd.link_barcode(db, await fd.make_client(db), body.barcode, _by(admin), body.order_id, body.order_number)


@api_router.post("/admin/shipments/sync")
async def sync_shipments(_: dict = Depends(shipping_only)):
    return await fd.sync_statuses(db, await fd.make_client(db), budget_s=25)


@api_router.post("/admin/shipments/retry-due")
async def retry_shipments(_: dict = Depends(shipping_only)):
    return await fd.retry_due(db, await fd.make_client(db), limit=10, budget_s=25)


@api_router.post("/admin/shipments/cancel")
async def cancel_shipments(body: ShipmentIdsIn, admin: dict = Depends(shipping_only)):
    return await fd.cancel_shipments(db, await fd.make_client(db), body.shipment_ids, _by(admin), body.reason)


@api_router.post("/admin/shipments/{shipment_id}/refresh")
async def refresh_shipment(shipment_id: str, _: dict = Depends(shipping_only)):
    return await fd.refresh_one(db, await fd.make_client(db), shipment_id)


@api_router.post(f"{FD}/search")
async def search_carrier(body: CarrierSearchIn, _: dict = Depends(shipping_only)):
    return await fd.search_remote(db, await fd.make_client(db), body.barcode, body.date_from, body.date_to, body.state,
                                  body.page, body.limit)


@api_router.get("/admin/pickups")
async def admin_pickups(page: int = Query(default=1, ge=1, le=10000), _: dict = Depends(shipping_only)):
    total = await db.pickups.count_documents({})
    items = await db.pickups.find({}, {"_id": 0}).sort("created_at", -1).skip((page - 1) * 50).to_list(50)
    # The client of each parcel of the pickup, in the same order as its barcodes
    ship = {s["id"]: s.get("order_id") for s in await db.shipments.find(
        {"id": {"$in": [sid for p in items for sid in p.get("shipment_ids", [])]}}, {"_id": 0, "id": 1, "order_id": 1}).to_list(5000)}
    customers = await order_customers(ship.values())
    for p in items:
        p["customers"] = [customers.get(ship.get(sid)) for sid in p.get("shipment_ids", [])]
    return {"items": items, "total": total, "page": page, "pages": max(1, -(-total // 50))}


@api_router.post("/admin/pickups")
async def create_pickup(body: ShipmentIdsIn, admin: dict = Depends(shipping_only)):
    return await fd.create_pickup(db, await fd.make_client(db), body.shipment_ids, _by(admin))


@api_router.post("/admin/pickups/{pickup_id}/print")
async def print_pickup(pickup_id: str, admin: dict = Depends(shipping_only)):
    return await fd.print_pickup(db, await fd.make_client(db), pickup_id, _by(admin))


@api_router.get(f"{FD}/logs")
async def carrier_logs(ok: Optional[bool] = None, operation: Optional[str] = Query(default=None, max_length=30),
                       page: int = Query(default=1, ge=1, le=10000), _: dict = Depends(shipping_only)):
    """FD-US-030/031: every call to the carrier (request, answer, duration, error)."""
    query: dict = {}
    if ok is not None:
        query["ok"] = ok
    if operation:
        query["operation"] = operation
    total = await db.carrier_logs.count_documents(query)
    items = await db.carrier_logs.find(query, {"_id": 0, "expires_at": 0}).sort("at", -1).skip((page - 1) * 50).to_list(50)
    return {"items": items, "total": total, "page": page, "pages": max(1, -(-total // 50))}


def check_cron(authorization: str) -> None:
    """Vercel Cron (vercel.json) sends `Authorization: Bearer $CRON_SECRET`."""
    secret = os.environ.get("CRON_SECRET", "")
    if not secret or not hmac.compare_digest(authorization.encode(), f"Bearer {secret}".encode()):
        raise HTTPException(status_code=401, detail="Non autorisé")


@api_router.get("/cron/first-delivery")
async def cron_first_delivery(authorization: str = Header(default="")):
    check_cron(authorization)
    out = await fd.run_scheduled(db, budget_s=40)
    try:  # never fails the carrier's synchronisation
        out["low_stock"] = await alert_low_stock()
    except Exception as exc:
        logger.error("low stock e-mail failed: %s", exc)
        out["low_stock"] = {"error": type(exc).__name__}
    return out


# ---------- WhatsApp conversations ----------
WA = "/admin/whatsapp"


@api_v1.get("/whatsapp/webhook")
@api_router.get("/whatsapp/webhook")
async def verify_whatsapp_webhook(request: Request):
    """Meta checks the address once: it expects its challenge back."""
    q, token = request.query_params, whatsapp.verify_token()
    if not token or q.get("hub.mode") != "subscribe" or not hmac.compare_digest(q.get("hub.verify_token", "").encode(), token.encode()):
        raise HTTPException(status_code=403, detail="Non autorisé")
    return Response(q.get("hub.challenge", ""), media_type="text/plain")


@api_v1.post("/whatsapp/webhook")
@api_router.post("/whatsapp/webhook")
async def receive_whatsapp(request: Request):
    """Incoming messages and delivery statuses, signed by Meta. An error here makes Meta send them again later."""
    body = await request.body()
    if not whatsapp.signature_ok(body, request.headers.get("x-hub-signature-256", "")):
        raise HTTPException(status_code=403, detail="Non autorisé")
    try:
        payload = json.loads(body)
    except ValueError:
        raise HTTPException(status_code=400, detail="JSON invalide")
    payload = payload if isinstance(payload, dict) else {}
    key = await wa_inbox.begin_event(db, body, payload)
    if not key:  # sent again by Meta, already processed
        return {"ok": True}
    try:
        todo = await wa_inbox.handle(db, payload)
    except Exception as exc:
        logger.exception("WhatsApp webhook not processed")
        await wa_inbox.end_event(db, key, payload, type(exc).__name__)
        raise HTTPException(status_code=500, detail="Événement non traité")
    await wa_inbox.end_event(db, key, payload)
    await db.settings.update_one({"_id": "whatsapp"}, {"$set": {"webhook_last_at": now_iso()}}, upsert=True)
    # The messages are stored: nothing below may fail the call, or Meta would send them again for nothing
    for command in todo["command"]:
        await answer_command(command)
    for d in todo["denied"]:
        await users_admin.log(db, {"user_id": f"whatsapp:{d['phone']}", "email": f"+{d['phone']} (WhatsApp)"}, "whatsapp.command_denied",
                              details={"number": d["number"], "command": d["action"]})
    for contact in todo["alert"][:5]:
        await run_notifications(notify.notify_new_message, contact)
    await wa_retries()
    return {"ok": True}


async def wa_retries() -> None:
    try:
        await wa_inbox.retry_due(db)
    except Exception as exc:
        logger.error("WhatsApp retries failed: %s", exc)


async def run_command(command: dict) -> str:
    """Applies an order command from an allowed phone. Returns the answer to send back."""
    action, number = command["action"], command["number"]
    if not number:
        return wa_commands.HELP
    order = await db.orders.find_one({"number": number}, {"_id": 0})
    if not order:
        return f"Commande {number} introuvable."
    await db.wa_messages.update_one({"id": command["id"]}, {"$set": {"order_id": order["id"], "order_number": number}})
    label, (status, allowed_from) = notify.STATUS_LABELS[order["status"]], wa_commands.ACTIONS[action]
    if status is None:
        return f"{number} : {label}\nClient : {order['customer']['full_name']}\nTotal : {order['total']:g} DT"
    if order["status"] == status:
        return f"{number} est déjà « {label} »."
    if order["status"] not in allowed_from:
        return f"Action refusée : {number} est « {label} », {action} n'est pas possible."
    before = len(order.get("notifications") or [])
    who = {"user_id": f"whatsapp:{command['phone']}", "email": f"+{command['phone']} (WhatsApp)", "role": "admin"}
    try:
        order = await change_order_status(order, StatusIn(status=status), who)
    except HTTPException as exc:
        return f"{number} non modifiée : {exc.detail}"
    told = any(n.get("ok") for n in (order.get("notifications") or [])[before:])
    return f"{number} : {notify.STATUS_LABELS[status]} ✅" + ("" if told or not notify.client_channels(order) else "\nLe client n'a pas pu être prévenu.")


async def answer_command(command: dict) -> None:
    try:
        reply = await run_command(command)
    except Exception:
        logger.exception("WhatsApp command failed")
        reply = "Erreur : vérifie la commande dans l'administration."
    try:
        message_id, error = await run_in_threadpool(whatsapp.send_text, command["contact"], reply)
        if not error:
            await wa_inbox.record_sent(db, command["contact"], message_id, reply, "système")
    except Exception as exc:
        logger.error("WhatsApp command answer not sent: %s", exc)


class WhatsappTextIn(BaseModel):
    text: str = Field(min_length=1, max_length=4096)


class WhatsappQuestionIn(BaseModel):
    order_id: str


class WhatsappSendIn(WhatsappTextIn):
    phone: str = Field(min_length=8, max_length=20)


class WhatsappSettingsIn(BaseModel):
    command_phones: List[str] = Field(max_length=10)  # may change orders from WhatsApp; empty = nobody
    retention_days: Optional[int] = Field(default=None, ge=30, le=3650)  # None = messages are kept


async def wa_contact(contact_id: str) -> dict:
    contact = await wa_inbox.conversation(db, contact_id)
    if not contact:
        raise HTTPException(status_code=404, detail="Conversation introuvable")
    return contact


@api_router.get(f"{WA}/unread")
async def whatsapp_unread(_: dict = Depends(messages_only)):
    """Conversations with a message nobody has opened yet (badge of the WhatsApp tab)."""
    await wa_retries()
    return {"unread": await db.wa_contacts.count_documents({"unread": {"$gt": 0}}), "enabled": whatsapp.enabled()}


@api_v1.get("/whatsapp/conversations")
@api_router.get(f"{WA}/conversations")
async def whatsapp_conversations(q: str = Query(default="", max_length=80), _: dict = Depends(messages_only)):
    return {"items": await wa_inbox.conversations(db, q), "enabled": whatsapp.enabled()}


@api_v1.get("/whatsapp/conversations/{contact_id}")
@api_router.get(f"{WA}/conversations/{{contact_id}}")
async def whatsapp_conversation(contact_id: str, _: dict = Depends(messages_only)):
    contact = await wa_contact(contact_id)
    return {"contact": contact, "messages": await wa_inbox.thread(db, contact["id"]), "open_until": wa_inbox.open_until(contact),
            "orders": await wa_inbox.client_orders(db, contact.get("phone", ""))}


@api_router.post(f"{WA}/conversations/{{contact_id}}/read")
async def read_whatsapp_conversation(contact_id: str, _: dict = Depends(messages_only)):
    contact = await wa_contact(contact_id)
    await db.wa_contacts.update_one({"id": contact["id"]}, {"$set": {"unread": 0}})
    last = await db.wa_messages.find_one({"contact_id": contact["id"], "direction": "in"}, sort=[("at", DESCENDING)])
    if last:
        await run_in_threadpool(whatsapp.mark_read, last["id"])
    return {"ok": True}


@api_v1.post("/whatsapp/conversations/{contact_id}/messages", status_code=201)
@api_router.post(f"{WA}/conversations/{{contact_id}}/messages", status_code=201)
async def send_whatsapp_message(contact_id: str, body: WhatsappTextIn, admin: dict = Depends(messages_only)):
    contact, text = await wa_contact(contact_id), body.text.strip()
    if not text:
        raise HTTPException(status_code=400, detail="Message vide")
    if not wa_inbox.open_until(contact):
        raise HTTPException(status_code=409, detail=whatsapp.ERRORS[131047])
    message_id, error = await run_in_threadpool(whatsapp.send_text, contact, text)
    await wa_inbox.note_health(db, error)
    if error:
        raise HTTPException(status_code=502, detail=error)
    return await wa_inbox.record_sent(db, contact, message_id, text, _by(admin))


@api_router.post(f"{WA}/conversations/{{contact_id}}/question", status_code=201)
async def ask_whatsapp_question(contact_id: str, body: WhatsappQuestionIn, admin: dict = Depends(messages_only)):
    """After 24 hours: the approved template that invites the client to answer about one of their orders."""
    contact = await wa_contact(contact_id)
    order = next((o for o in await wa_inbox.client_orders(db, contact.get("phone", "")) if o["id"] == body.order_id), None)
    if not order:
        raise HTTPException(status_code=404, detail="Commande introuvable pour ce client")
    if not notify.whatsapp_accepted(order):
        raise HTTPException(status_code=409, detail="Ce client n'a pas accepté les messages WhatsApp : appelle-le")
    r = await run_in_threadpool(notify.send_logged, contact["phone"], whatsapp.QUESTION_TEMPLATE, [order["client"], order["number"]])
    await wa_inbox.note_health(db, r.get("error", ""))
    if not r["ok"]:
        raise HTTPException(status_code=502, detail=r["error"])
    if not r.get("message_id"):
        raise HTTPException(status_code=502, detail="Réponse inattendue de WhatsApp")
    return await wa_inbox.record_sent(db, contact, r["message_id"], r["log"]["text"], _by(admin), order["client"],
                                      order_id=order["id"], order_number=order["number"])


@api_v1.post("/whatsapp/send", status_code=201)
async def send_whatsapp(body: WhatsappSendIn, admin: dict = Depends(messages_only)):
    """A free message to a phone number, under the same 24-hour rule as an answer."""
    return await send_whatsapp_message(body.phone, body, admin)


@api_v1.get("/whatsapp/messages")
async def whatsapp_history(direction: Literal["", "in", "out"] = "", status: Literal["", "pending", "sent", "delivered", "read", "failed"] = "",
                           q: str = Query(default="", max_length=80), order: str = Query(default="", max_length=20),
                           date_from: str = Query(default="", pattern=r"^(|\d{4}-\d{2}-\d{2})$"),
                           date_to: str = Query(default="", pattern=r"^(|\d{4}-\d{2}-\d{2})$"),
                           page: int = Query(default=1, ge=1, le=10000), _: dict = Depends(messages_only)):
    return await wa_inbox.history(db, direction=direction, status=status, q=q, order=order, date_from=date_from, date_to=date_to, page=page)


@api_v1.get("/whatsapp/stats")
async def whatsapp_stats(days: int = Query(default=30, ge=1, le=365), _: dict = Depends(messages_only)):
    return await wa_inbox.stats(db, days)


@api_v1.get("/whatsapp/templates")
async def whatsapp_templates(_: dict = Depends(messages_only)):
    statuses, error = await run_in_threadpool(whatsapp.template_statuses)
    return {"error": error, "items": [{"name": n, "language": whatsapp.LANGUAGE, "category": whatsapp.CATEGORY, "text": t["text"],
                                       "status": statuses.get(n)} for n, t in whatsapp.TEMPLATES.items()]}


@api_v1.get("/whatsapp/status")
async def whatsapp_status(_: dict = Depends(messages_only)):
    """State of the connection. `health` is what the shop should act on."""
    number, error = await run_in_threadpool(whatsapp.connection)
    if whatsapp.enabled():
        await wa_inbox.note_health(db, error)
    return {"enabled": whatsapp.enabled(), "reception": bool(whatsapp.enabled() and whatsapp.verify_token()), "number": number, "error": error,
            "coexistence": bool(number.get("is_on_biz_app")), "alert_phones": whatsapp.alert_phones(),
            "settings": await wa_inbox.settings(db), "health": await wa_inbox.health(db)}


@api_v1.get("/whatsapp/health")
async def whatsapp_health(_: dict = Depends(messages_only)):
    """The same warnings, without asking Meta (read often by the back-office)."""
    return await wa_inbox.health(db)


@api_v1.put("/whatsapp/settings")
async def update_whatsapp_settings(body: WhatsappSettingsIn, admin: dict = Depends(require_permission("settings.manage"))):
    phones = [whatsapp.phone_e164(p) for p in body.command_phones]
    if not all(phones):
        raise HTTPException(status_code=400, detail="Numéro de téléphone invalide")
    values = {"command_phones": list(dict.fromkeys(phones)), "retention_days": body.retention_days}
    await db.settings.update_one({"_id": "whatsapp"}, {"$set": values}, upsert=True)
    await users_admin.log(db, admin, "settings.update", details={"fields": ["whatsapp.command_phones", "whatsapp.retention_days"], **values})
    return values


@api_v1.post("/whatsapp/sync")
async def sync_whatsapp_phone(admin: dict = Depends(require_permission("settings.manage"))):
    """Coexistence: imports the contacts and past chats of the phone (once, within 24 hours of the connection)."""
    error = await run_in_threadpool(whatsapp.sync_app_data)
    if error:
        raise HTTPException(status_code=400, detail=error)
    await users_admin.log(db, admin, "settings.update", details={"fields": ["whatsapp.sync"]})
    return {"ok": True}


@api_v1.delete("/whatsapp/conversations/{contact_id}", dependencies=SENSITIVE)
async def delete_whatsapp_conversation(contact_id: str, admin: dict = Depends(require_permission("settings.manage"))):
    contact = await wa_contact(contact_id)
    deleted = await wa_inbox.forget(db, contact["id"])
    await users_admin.log(db, admin, "whatsapp.delete", details={"label": f"{deleted} message(s)"})
    return {"deleted": deleted}


@api_router.get("/cron/whatsapp")
async def cron_whatsapp(authorization: str = Header(default="")):
    """Vercel Cron: last chance for the messages still waiting, and the retention period."""
    check_cron(authorization)
    out = {"sent": await wa_inbox.retry_due(db, limit=50), "purged": await wa_inbox.purge(db)}
    try:
        out["credits"] = await send_credit_reminders()
    except Exception as exc:
        logger.error("credit reminders failed: %s", exc)
        out["credits"] = {"error": type(exc).__name__}
    return out


@api_router.get(f"{WA}/media")
async def whatsapp_media(id: str = Query(max_length=300), _: dict = Depends(messages_only)):
    """A photo, voice message or document received from a client, read from Meta."""
    m = await db.wa_messages.find_one({"id": id, "direction": "in"}, {"_id": 0, "media": 1})
    if not (m or {}).get("media"):
        raise HTTPException(status_code=404, detail="Fichier introuvable")
    data, error = await run_in_threadpool(whatsapp.fetch_media, m["media"]["id"])
    if error:
        raise HTTPException(status_code=404, detail=error)
    mime = m["media"]["mime"]
    # The type comes from the sender: anything a browser could run is served as a plain download
    safe = mime in ("image/jpeg", "image/png", "image/webp", "application/pdf") or re.fullmatch(r"(audio|video)/[a-z0-9.+-]+", mime)
    return Response(data, media_type=mime if safe else "application/octet-stream",
                    headers={"X-Content-Type-Options": "nosniff", "Content-Disposition": "attachment", "Cache-Control": "private, max-age=3600"})


REVIEW_PAGE = 12


async def ask_for_review(order: dict) -> None:
    """The order is delivered: ask its client for a review, once per order (site notification + e-mail)."""
    if not order.get("user_id"):  # entered by the shop for a client without an account: nobody to review it
        return
    try:
        o = await reviews.request_review(db, order)
        if not o:
            return
        await notifications.add_review_request(db, o)
        if not o.get("email") or not notify.email_enabled():
            return
        sent = await run_notifications(notify.notify_review_request, o)
        await db.orders.update_one({"id": o["id"]}, {"$push": {"notifications": {"$each": sent}}})
    except Exception as exc:  # a review request must never fail the status change
        logger.error("review request failed for order %s: %s", order.get("number"), exc)


@api_v1.post("/reviews", status_code=201)
async def post_review(body: ReviewIn, member: dict = Depends(current_member)):
    """US-06.1: the client reviews one of their delivered orders, once. The review waits for moderation."""
    review = await reviews.create_review(db, member["user_id"], body.order_id, body.rating, body.comment)
    await notifications.close_review_request(db, member["user_id"], body.order_id)
    return review


@api_v1.get("/notifications")
async def my_notifications(member: dict = Depends(current_member)):
    """The client's site notifications (latest first) and how many are unread."""
    await notifications.prune_review_requests(db, member["user_id"])
    await notifications.backfill_review_requests(db, member["user_id"])
    await notifications.prune_product_announcements(db, member["user_id"])
    return await notifications.inbox(db, member["user_id"])


@api_v1.post("/notifications/read")
async def read_all_notifications(member: dict = Depends(current_member)):
    await notifications.mark_read(db, member["user_id"])
    return await notifications.inbox(db, member["user_id"])


@api_v1.post("/notifications/{notification_id}/read")
async def read_notification(notification_id: str, member: dict = Depends(current_member)):
    await notifications.mark_read(db, member["user_id"], notification_id)
    return await notifications.inbox(db, member["user_id"])


@api_v1.get("/reviews")
async def public_reviews(rating: Optional[int] = Query(default=None, ge=1, le=5), page: int = Query(default=1, ge=1, le=1000),
                         limit: int = Query(default=REVIEW_PAGE, ge=1, le=50)):
    """US-06.3: approved reviews only (never pending or rejected), newest first, with the statistics."""
    flt = reviews.public_filter(rating)
    total = await db.order_reviews.count_documents(flt)
    items = await db.order_reviews.find(flt, reviews.PUBLIC_FIELDS).sort("created_at", -1) \
        .skip((page - 1) * limit).limit(limit).to_list(limit)
    return {"items": items, "total": total, "page": page, "pages": max(1, -(-total // limit)), "rating": rating,
            "stats": await reviews.stats(db)}


@api_v1.get("/reviews/stats")
async def public_review_stats():
    return await reviews.stats(db)


@api_v1.get("/reviews/me")
async def my_reviews(member: dict = Depends(current_member)):
    """The client's own reviews, with their moderation status (but not the moderators' notes)."""
    return await db.order_reviews.find({"user_id": member["user_id"]}, reviews.OWNER_FIELDS) \
        .sort("created_at", -1).to_list(500)


@api_v1.get("/admin/reviews")
async def admin_reviews(status: Optional[str] = None, rating: Optional[int] = Query(default=None, ge=1, le=5),
                        page: int = Query(default=1, ge=1), limit: int = Query(default=20, ge=1, le=100),
                        _: dict = Depends(reviews_only)):
    """US-06.2: moderation queue (pending first by default), with counts per status and the average of the rating shown."""
    if status and status not in reviews.STATUSES:
        raise HTTPException(status_code=400, detail="Statut invalide")
    rated = {"rating": rating} if rating else {}
    flt = {**({"status": status} if status else {}), **rated}
    total = await db.order_reviews.count_documents(flt)
    items = await db.order_reviews.find(flt, reviews.ADMIN_FIELDS).sort("created_at", 1 if status == "pending" else -1) \
        .skip((page - 1) * limit).limit(limit).to_list(limit)
    counts = {d["_id"]: d["n"] async for d in db.order_reviews.aggregate([{"$match": rated}, {"$group": {"_id": "$status", "n": {"$sum": 1}}}])}
    return {"items": items, "total": total, "page": page, "pages": max(1, -(-total // limit)),
            "counts": {s: counts.get(s, 0) for s in reviews.STATUSES}, "stats": await reviews.stats(db, {**reviews.APPROVED, **rated})}


@api_v1.patch("/admin/reviews/{review_id}/moderation")
async def moderate_review(review_id: str, body: ModerationIn, admin: dict = Depends(reviews_only)):
    """US-06.2: approve or reject; every decision is added to the review's moderation history."""
    return await reviews.moderate(db, review_id, body.decision, admin.get("email") or "admin", body.reason)


U = "https://images.unsplash.com/photo-{}?crop=entropy&cs=srgb&fm=jpg&w=900&q=80"
SEED = [
    ("Casque Studio Pro", "SoundLab", "electronique", 189, 239, "1612858249937-1cc0852093dd", ["Noir/Bleu"], True),
    ("Casque Sans Fil ANC", "SoundLab", "electronique", 149, None, "1711397996179-bd4bd28c78e6", ["Noir"], True),
    ("Montre Connectée Série X", "Tempo", "electronique", 299, 359, "1546868871-7041f2a55e12", ["41 mm", "45 mm"], True),
    ("Montre Sport Active", "Tempo", "electronique", 179, None, "1624096104992-9b4fa3a279dd", ["Noir"], False),
    ("Montre Connectée Blanche", "Tempo", "electronique", 159, 189, "1660844817855-3ecc7ef21f12", ["Blanc"], False),
    ("Eau de Parfum Bleu Intense", "Maison Néroli", "beaute", 220, None, "1523293182086-7651a899d37f", ["50 ml", "100 ml"], True),
    ("Eau de Parfum Rose Poudrée", "Maison Néroli", "beaute", 145, 175, "1458538977777-0549b2370168", ["50 ml"], False),
    ("Coffret Soin Éclat", "Jasmin", "beaute", 89, None, "1622618991746-fe6004db3a47", [], False),
    ("Cafetière Filtre Classic", "Casa", "maison", 129, None, "1565452344518-47faca79dc69", [], True),
    ("Blender Pro 1200W", "Casa", "maison", 199, 249, "1570222094114-d054a817e56b", [], False),
    ("Sac à Dos Urbain", "Médina", "mode", 119, None, "1553062407-98eeb64c6a62", ["Bleu nuit"], True),
    ("Sac à Dos Cuir Vintage", "Médina", "mode", 169, 210, "1547949003-9792a18a2601", ["Gris/Camel"], False),
    ("Lunettes Cat-Eye", "Sidi", "mode", 79, None, "1764740120242-77f9f5e3b63f", ["Noir"], False),
    ("Lunettes Écaille Duo", "Sidi", "mode", 95, 120, "1788500657788-ddd329542124", ["Écaille"], False),
    ("Kit Haltères + Élastique", "Fit TN", "sport", 99, None, "1584735935682-2f2b69dff9d2", ["2 x 3 kg", "2 x 5 kg"], True),
    ("Coffret Jouets d'Éveil", "Petit Monde", "enfants", 69, 85, "1545558014-8692077e9b5c", [], True),
]


SHOES = [
    ("Air Runner 90", "Nike", 320, None, "1600185365483-26d7a4cc7519", ["40", "41", "42"], "neuf"),
    ("Continental Low", "Adidas", 280, 340, "flagged/photo-1556637640-2c80d3201be8", ["38", "39"], "neuf"),
    ("Air Force Classic", "Nike", 350, None, "1695073621086-aa692bc32a3d", ["42", "43", "44"], "neuf"),
    ("Court Leather", "Lacoste", 260, None, "1587563871167-1ee9c731aefb", ["41"], "occasion"),
    ("Free Run Red", "Nike", 290, 360, "1542291026-7eec264c27ff", ["43"], "neuf"),
    ("Gel Kayano Silver", "Asics", 380, None, "1709258228137-19a8c193be39", ["40.5", "42.5"], "neuf"),
    ("Air Max Sunset", "Nike", 310, None, "1600185365926-3a2ce3cdb9eb", ["39", "40"], "occasion"),
    ("Zoom Shadow", "Nike", 330, None, "1491553895911-0055eca6402d", ["44", "45"], "neuf"),
]


def _img(ref: str) -> str:
    if ref.startswith("flagged/"):
        return f"https://images.unsplash.com/{ref}?crop=entropy&cs=srgb&fm=jpg&w=900&q=80"
    return U.format(ref)


async def seed_shoes():
    if await db.products.count_documents({"category": "chaussures"}) > 0:
        return
    docs = [{"id": str(uuid.uuid4()), "name": n, "brand": b, "category": "chaussures", "price": float(pr),
             "old_price": float(old) if old else None, "images": [_img(img)], "condition": cond,
             "description": f"{b} {n}. {'Paire jamais portée, vérifiée avant envoi.' if cond == 'neuf' else 'Occasion en bon état, contrôlée une à une.'} Livraison partout en Tunisie, paiement à la livraison.",
             "stock": 3, "options": sizes, "featured": False, "gender": guess_gender(n),
             "created_at": datetime.fromtimestamp(1790100000 + i * 60, timezone.utc).isoformat()}
            for i, (n, b, pr, old, img, sizes, cond) in enumerate(SHOES)]
    await db.products.insert_many(docs)


GENDER_CATEGORIES = ("chaussures", "mode")
_GENDER_WORDS = [
    ("unisexe", re.compile(r"\b(unisexe?|mixte)\b", re.I)),
    ("enfant", re.compile(r"\b(enfants?|kids?|junior|b[ée]b[ée]|filles?|gar[çc]ons?)\b", re.I)),
    ("femme", re.compile(r"\b(femmes?|women|woman|wmns|dames?)\b", re.I)),
    ("homme", re.compile(r"\b(hommes?|men|man)\b", re.I)),
]


def guess_gender(name: str) -> str:
    return next((g for g, rx in _GENDER_WORDS if rx.search(name or "")), "")


async def migrate_product_gender() -> int:
    """Adds the `gender` field to products that predate it (guessed from the name for
    shoes/fashion, '' otherwise). Only touches documents without the field: safe to rerun."""
    n = 0
    async for p in db.products.find({"gender": {"$exists": False}}, {"_id": 0, "id": 1, "name": 1, "category": 1}):
        g = guess_gender(p.get("name", "")) if p.get("category") in GENDER_CATEGORIES else ""
        await db.products.update_one({"id": p["id"]}, {"$set": {"gender": g}})
        n += 1
    return n


async def migrate_product_catalog() -> int:
    """Brings products created before the catalogue fields up to date: status (archived when soft-deleted),
    SKU, Arabic texts, sub-category, stock alert threshold, promotion (from the old crossed-out price) and
    updated_at. Only touches documents missing a field: safe to rerun."""
    n = 0
    missing = [{"status": {"$exists": False}}, {"sku": {"$exists": False}}, {"old_price": {"$exists": True}},
               {"updated_at": {"$exists": False}}, {"low_stock_threshold": {"$exists": False}}]
    async for p in db.products.find({"$or": missing}, {"_id": 0}):
        s: dict = {}
        if "status" not in p:
            s["status"] = "archived" if p.get("is_deleted") else "active"
        if not p.get("sku"):
            s["sku"] = product_ref(p["id"])
        old = p.get("old_price")
        if old and p.get("promo_price") is None and old > p.get("price", 0):
            s["price"], s["promo_price"] = float(old), p["price"]
        for k in ("name_ar", "description_ar", "subcategory", "low_stock_threshold", "promo_price", "promo_start", "promo_end"):
            if k not in p and k not in s:
                s[k] = PRODUCT_DEFAULTS[k]
        if "updated_at" not in p:
            s["updated_at"] = p.get("created_at") or now_iso()
        await db.products.update_one({"id": p["id"]}, {"$set": s, **({"$unset": {"old_price": ""}} if "old_price" in p else {})})
        n += 1
    return n


async def seed_products():
    """Demo products of an empty shop. Never once it has products: emptying a category must not bring them back."""
    if await db.products.find_one({}, {"_id": 1}):
        return
    await seed_shoes()
    if await db.products.count_documents({"category": {"$ne": "chaussures"}}) > 0:
        return
    docs = []
    for i, (name, brand, cat, price, old, img, opts, feat) in enumerate(SEED):
        docs.append({"id": str(uuid.uuid4()), "name": name, "brand": brand, "category": cat, "price": float(price),
                     "old_price": float(old) if old else None, "images": [U.format(img)],
                     "description": f"{name} signé {brand}. Produit neuf, garanti et livré partout en Tunisie. Paiement à la livraison.",
                     "stock": 15, "options": opts, "featured": feat,
                     "gender": guess_gender(name) if cat in GENDER_CATEGORIES else "",
                     "created_at": datetime.fromtimestamp(1790000000 + i * 60, timezone.utc).isoformat()})
    await db.products.insert_many(docs)


@app.exception_handler(loyalty.LoyaltyError)
async def loyalty_error(_, exc: loyalty.LoyaltyError):
    return JSONResponse(status_code=exc.status, content={"detail": exc.detail})


@app.exception_handler(fd.CarrierError)
async def carrier_error(_, exc: fd.CarrierError):
    headers = {"Retry-After": str(exc.retry_after)} if exc.retry_after else None
    return JSONResponse(status_code=exc.status, content={"detail": exc.detail, "retryable": exc.retryable}, headers=headers)


@app.exception_handler(closings.ClosingError)
@app.exception_handler(order_edit.EditError)
@app.exception_handler(settlements.SettlementError)
@app.exception_handler(promos.PromoError)
@app.exception_handler(discounts.DiscountError)
@app.exception_handler(credits.CreditError)
@app.exception_handler(shop_categories.CategoryError)
async def rule_error(_, exc):
    return JSONResponse(status_code=exc.status, content={"detail": exc.detail})


@app.exception_handler(reviews.ReviewError)
async def review_error(_, exc: reviews.ReviewError):
    return JSONResponse(status_code=exc.status, content={"detail": exc.detail})


app.include_router(api_router)
app.include_router(api_v1)
app.include_router(clerk_router)

app.add_middleware(
    CORSMiddleware,
    # The API reads its session from the Authorization header only: no cookie, so no credentials needed.
    # Production: CORS_ORIGINS=https://www.wmarket.tn (the site and the API share that domain anyway).
    allow_credentials=False,
    allow_origins=[o.strip() for o in os.environ.get('CORS_ORIGINS', '*').split(',') if o.strip()],
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')


@app.on_event("startup")
async def startup():
    app.state.index_task = asyncio.create_task(ensure_indexes())
    # A database outage must not stop the app from booting: requests will report the
    # error themselves, and the next cold start retries. (init_db.py does the full setup.)
    try:
        for old, new in RETIRED_ROLES.items():
            await db.users.update_many({"role": old}, {"$set": {"role": new}})
        await shop_categories.seed(db)
        await seed_products()
        if migrated := await migrate_product_gender():
            logger.info("Added the gender field to %d products", migrated)
        if migrated := await migrate_product_catalog():
            logger.info("Added the catalogue fields to %d products", migrated)
        if migrated := await risk.backfill(db):
            logger.info("Added the phone key to %d orders", migrated)
    except Exception as exc:
        logger.error("Startup database tasks skipped (database unreachable?): %s", exc)


@app.on_event("shutdown")
async def shutdown_db_client():
    app.state.index_task.cancel()
    with suppress(asyncio.CancelledError):
        await app.state.index_task
    client.close()
