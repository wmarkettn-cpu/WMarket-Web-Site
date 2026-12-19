import asyncio
import os
import logging
import random
import re
import uuid
from contextlib import suppress
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

import gridfs
import requests
from dotenv import load_dotenv
from fastapi import FastAPI, APIRouter, Query, Depends, HTTPException, UploadFile, File, Response
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorGridFSBucket
from pydantic import BaseModel, Field
from pymongo import ASCENDING, DESCENDING, IndexModel, ReturnDocument
from starlette.concurrency import run_in_threadpool
from starlette.middleware.cors import CORSMiddleware

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')
# Git-ignored local secrets (e.g. the MongoDB Atlas URL) take priority over the defaults in .env
load_dotenv(ROOT_DIR / '.env.local', override=True)
load_dotenv(ROOT_DIR / '.env.development.local', override=True)

try:
    from backend.clerk_auth import clerk_router, require_user
    from backend.storage import get_object, APP_NAME
    from backend import product_import, notify
except ModuleNotFoundError:
    from clerk_auth import clerk_router, require_user
    from storage import get_object, APP_NAME
    import product_import
    import notify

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
    ],
    "orders": [
        IndexModel([("id", ASCENDING)], name="id", unique=True),
        IndexModel([("user_id", ASCENDING), ("created_at", DESCENDING)], name="user_created"),
        IndexModel([("created_at", DESCENDING)], name="created_desc"),
        IndexModel([("number", ASCENDING)], name="number"),
        IndexModel([("status", ASCENDING), ("created_at", DESCENDING)], name="status_created"),
    ],
    "users": [IndexModel([("user_id", ASCENDING)], name="user_id", unique=True)],
    "files": [IndexModel([("storage_path", ASCENDING)], name="storage_path")],
}


async def ensure_indexes() -> None:
    for collection, models in INDEXES.items():
        for model in models:
            try:
                await db[collection].create_indexes([model])
            except Exception as exc:
                logging.getLogger(__name__).error("ensure_indexes(%s.%s): %s", collection, model.document["name"], exc)

app = FastAPI()
api_router = APIRouter(prefix="/api")
logger = logging.getLogger(__name__)

DELIVERY_FEE = 8.0
FREE_DELIVERY_FROM = 500.0
ORDER_STATUSES = ["en_attente", "confirmee", "expediee", "livree", "annulee"]
CATEGORIES = [
    {"slug": "chaussures", "name": "Chaussures", "ar": "أحذية", "icon": "Footprints"},
    {"slug": "electronique", "name": "Électronique", "ar": "إلكترونيك", "icon": "Headphones"},
    {"slug": "mode", "name": "Mode & Accessoires", "ar": "موضة", "icon": "Shirt"},
    # {"slug": "maison", "name": "Maison & Cuisine", "ar": "دار", "icon": "Sofa"},
    {"slug": "beaute", "name": "Beauté & Parfums", "ar": "جمال", "icon": "Sparkles"},
    {"slug": "sport", "name": "Sport & Loisirs", "ar": "رياضة", "icon": "Dumbbell"},
     # {"slug": "enfants", "name": "Enfants & Jouets", "ar": "صغار", "icon": "Baby"},
]
CATEGORY_SLUGS = {c["slug"] for c in CATEGORIES}
ACTIVE = {"is_deleted": {"$ne": True}}

# ---------- Roles ----------
ROLES = ["admin", "member"]
DEFAULT_ROLE = "member"
RETIRED_ROLES = {}
RANK = {r: len(ROLES) - i for i, r in enumerate(ROLES)}
ENV = "live" if os.environ.get("CLERK_SECRET_KEY", "").startswith("sk_live_") else "preview"
IN_ENV = {"env": {"$in": [ENV, None]}}


def effective_role(role) -> str:
    role = RETIRED_ROLES.get(role, role)
    return role if role in ROLES else DEFAULT_ROLE


def _clerk_user(user_id: str) -> dict:
    r = requests.get(f"https://api.clerk.com/v1/users/{user_id}", timeout=10,
                     headers={"Authorization": f"Bearer {os.environ['CLERK_SECRET_KEY']}", "User-Agent": "wmarket-api"})
    r.raise_for_status()
    return r.json()


def _is_admin_email(data: dict) -> bool:
    admins = {e.strip().lower() for e in os.environ.get("ADMIN_EMAIL", "").split(",") if e.strip()}
    return any(e["email_address"].lower() in admins and (e.get("verification") or {}).get("status") == "verified"
               for e in data["email_addresses"])


async def current_member(user: dict = Depends(require_user)) -> dict:
    uid = user["user_id"]
    member = await db.users.find_one({"user_id": uid}, {"_id": 0})
    if member is None or not member.get("role"):
        data = await run_in_threadpool(_clerk_user, uid)
        role = "admin" if _is_admin_email(data) else DEFAULT_ROLE
        email = (data.get("email_addresses") or [{}])[0].get("email_address", "")
        name = " ".join(filter(None, [data.get("first_name"), data.get("last_name")]))
        await db.users.update_one({"user_id": uid, "role": {"$in": [None, ""]}}, {"$set": {"role": role}})
        member = await db.users.find_one_and_update(
            {"user_id": uid},
            {"$setOnInsert": {"user_id": uid, "role": role, "email": email, "name": name,
                              "created_at": datetime.now(timezone.utc).isoformat()}},
            upsert=True, projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if member.get("env") != ENV:
        await db.users.update_one({"user_id": uid}, {"$set": {"env": ENV}})
    return {**member, "env": ENV, "role": effective_role(member["role"])}


def require_role(*roles: str):
    async def check(member: dict = Depends(current_member)) -> dict:
        if member["role"] not in roles:
            raise HTTPException(status_code=403, detail="Not allowed")
        return member
    return check


admin_only = require_role("admin")

# ---------- Models ----------
class ProductIn(BaseModel):
    name: str = Field(min_length=1)
    brand: str = ""
    category: str
    price: float = Field(gt=0)
    old_price: Optional[float] = None
    images: List[str] = []
    description: str = ""
    stock: int = Field(ge=0, default=10)
    options: List[str] = []
    featured: bool = False
    condition: str = Field(default="neuf", pattern="^(neuf|occasion)$")
    gender: str = Field(default="", pattern="^(|homme|femme|enfant)$")


class Product(ProductIn):
    id: str
    created_at: str


class OrderItemIn(BaseModel):
    product_id: str
    qty: int = Field(ge=1, le=50)
    option: str = ""


class CustomerIn(BaseModel):
    full_name: str = Field(min_length=2)
    phone: str = Field(min_length=8)
    city: str = Field(min_length=2)
    address: str = Field(min_length=4)
    note: str = ""


class OrderIn(BaseModel):
    items: List[OrderItemIn] = Field(min_length=1)
    customer: CustomerIn


class StatusIn(BaseModel):
    status: str
    notify: bool = True


class AdminNoteIn(BaseModel):
    note: str = Field(default="", max_length=2000)


def product_ref(product_id: str) -> str:
    """Short, stable, human-readable product reference derived from the product's unique id."""
    return "P-" + (product_id or "").replace("-", "")[:8].upper()


def with_refs(order: dict) -> dict:
    # Orders placed before refs existed: derive them from product_id
    for i in order.get("items", []):
        i.setdefault("ref", product_ref(i.get("product_id", "")))
    return order


async def run_notifications(fn, *args) -> list:
    """Send notifications without ever failing the request (bounded wait, serverless-safe)."""
    try:
        res = await asyncio.wait_for(run_in_threadpool(fn, *args), timeout=25)
    except Exception as exc:
        logger.error("notifications failed: %s", exc)
        return [{"channel": "system", "to": "", "ok": False, "error": str(exc)[:200] or "timeout", "at": now_iso()}]
    res = res if isinstance(res, list) else [res]
    return [{**r, "at": now_iso()} for r in res]


class RoleIn(BaseModel):
    role: str


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def delivery_for(subtotal: float) -> float:
    return 0.0 if subtotal >= FREE_DELIVERY_FROM else DELIVERY_FEE

# ---------- Public ----------
@api_router.get("/")
async def root():
    return {"message": "WMARKET API"}


@api_router.get("/categories")
async def categories():
    counts = {d["_id"]: d["n"] async for d in db.products.aggregate([{"$match": ACTIVE}, {"$group": {"_id": "$category", "n": {"$sum": 1}}}])}
    return [{**c, "count": counts.get(c["slug"], 0)} for c in CATEGORIES]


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
async def update_settings(body: SettingsIn, _: dict = Depends(admin_only)):
    changes = body.model_dump(exclude_none=True)
    if "theme" in changes and changes["theme"] not in THEMES:
        raise HTTPException(status_code=400, detail="Thème inconnu")
    if "custom" in changes and changes["custom"]["style"] not in THEME_STYLES:
        raise HTTPException(status_code=400, detail="Style inconnu")
    if changes:
        await db.settings.update_one({"_id": "site"}, {"$set": {**changes, "updated_at": now_iso()}}, upsert=True)
    return await load_settings()


@api_router.get("/products", response_model=List[Product])
async def list_products(category: Optional[str] = None, q: Optional[str] = None, sort: str = "new",
                        featured: Optional[bool] = None, condition: Optional[str] = None,
                        size: Optional[str] = None, brand: Optional[str] = None,
                        gender: Optional[str] = None, limit: int = Query(100, ge=1, le=200)):
    query: dict = dict(ACTIVE)
    if category:
        query["category"] = category
    if featured is not None:
        query["featured"] = featured
    if condition:
        query["condition"] = "occasion" if condition == "occasion" else {"$ne": "occasion"}
    if size:
        query["options"] = size
    if gender:
        query["gender"] = gender
    if brand:
        query["brand"] = {"$regex": f"^{re.escape(brand.strip())}$", "$options": "i"}
    if q:
        rx = re.escape(q)
        query["$or"] = [{"name": {"$regex": rx, "$options": "i"}}, {"brand": {"$regex": rx, "$options": "i"}}]
    order = {"new": [("created_at", -1)], "price_asc": [("price", 1)], "price_desc": [("price", -1)]}.get(sort, [("created_at", -1)])
    return await db.products.find(query, {"_id": 0}).sort(order).limit(limit).to_list(limit)


@api_router.get("/products/{product_id}", response_model=Product)
async def get_product(product_id: str):
    p = await db.products.find_one({"id": product_id, **ACTIVE}, {"_id": 0})
    if not p:
        raise HTTPException(status_code=404, detail="Produit introuvable")
    return p


@api_router.get("/files/{path:path}")
async def download(path: str):
    record = await db.files.find_one({"storage_path": path, "is_deleted": False}, {"_id": 0})
    if not record:
        raise HTTPException(status_code=404, detail="File not found")
    headers = {"Cache-Control": "public, max-age=86400"}
    if record.get("gridfs_id") is not None:
        try:
            stream = await images_fs().open_download_stream(record["gridfs_id"])
        except gridfs.NoFile:
            raise HTTPException(status_code=404, detail="File not found")
        return Response(content=await stream.read(), headers=headers,
                        media_type=record.get("content_type") or "application/octet-stream")
    if not record.get("blob_url"):
        raise HTTPException(status_code=404, detail="File not found")
    # Legacy: images uploaded to Vercel Blob before the switch to GridFS
    try:
        data, ctype = await run_in_threadpool(get_object, record["blob_url"])
    except requests.HTTPError as e:
        status = e.response.status_code if e.response is not None else 502
        raise HTTPException(status_code=404 if status == 404 else 502, detail="File unavailable")
    return Response(content=data, media_type=record.get("content_type") or ctype,
                    headers={"Cache-Control": "public, max-age=86400"})

# ---------- Customer ----------
@api_router.get("/me")
async def me(member: dict = Depends(current_member)):
    return {"user_id": member["user_id"], "role": member["role"], "email": member.get("email", "")}


async def priced_items(lines: List[OrderItemIn]):
    """Order lines at server prices, after checking there is enough stock. Returns (items, subtotal)."""
    items, subtotal, totals = [], 0.0, {}
    for it in lines:
        p = await db.products.find_one({"id": it.product_id, **ACTIVE}, {"_id": 0})
        if not p:
            raise HTTPException(status_code=400, detail="Produit introuvable")
        totals[p["id"]] = (totals.get(p["id"], (0, p["name"]))[0] + it.qty, p["name"])
        items.append({"product_id": p["id"], "ref": product_ref(p["id"]), "name": p["name"], "brand": p.get("brand", ""), "price": p["price"],
                      "qty": it.qty, "option": it.option, "image": (p.get("images") or [""])[0]})
        subtotal += p["price"] * it.qty
    # Stock is only checked here; it is taken when the admin confirms the order.
    for pid, (qty, name) in totals.items():
        if not await db.products.find_one({"id": pid, "stock": {"$gte": qty}}, {"_id": 1}):
            raise HTTPException(status_code=400, detail=f"Stock insuffisant pour {name}")
    return items, subtotal


CLIENT_HIDDEN = {"_id": 0, "admin_note": 0, "notifications": 0, "stock_taken": 0}


@api_router.post("/orders")
async def create_order(body: OrderIn, member: dict = Depends(current_member)):
    items, subtotal = await priced_items(body.items)
    delivery = delivery_for(subtotal)
    number = f"WM-{random.randint(100000, 999999)}"
    for _ in range(10):
        if not await db.orders.find_one({"number": number}, {"_id": 1}):
            break
        number = f"WM-{random.randint(100000, 999999)}"
    created = now_iso()
    order = {
        "id": str(uuid.uuid4()), "number": number, "user_id": member["user_id"],
        "email": member.get("email", ""), "items": items, "customer": body.customer.model_dump(),
        "subtotal": round(subtotal, 3), "delivery_fee": delivery, "total": round(subtotal + delivery, 3),
        "payment": "cash_on_delivery", "status": "en_attente", "created_at": created,
        "history": [{"status": "en_attente", "at": created, "by": "client"}],
        "admin_note": "", "notifications": [], "stock_taken": False,
    }
    await db.orders.insert_one(dict(order))
    sent = await run_notifications(notify.notify_new_order, order)
    if sent:
        await db.orders.update_one({"id": order["id"]}, {"$push": {"notifications": {"$each": sent}}})
    order.pop("admin_note", None)
    order.pop("notifications", None)
    order.pop("stock_taken", None)
    return order


@api_router.get("/orders/me")
async def my_orders(member: dict = Depends(current_member)):
    orders = await db.orders.find({"user_id": member["user_id"]}, CLIENT_HIDDEN).sort("created_at", -1).to_list(200)
    return [with_refs(o) for o in orders]


async def _pending_order(order_id: str, member: dict) -> dict:
    """The client's own order, only while it is still pending (not yet confirmed by the shop)."""
    o = await db.orders.find_one({"id": order_id, "user_id": member["user_id"]}, {"_id": 0})
    if not o:
        raise HTTPException(status_code=404, detail="Commande introuvable")
    if o["status"] != "en_attente":
        raise HTTPException(status_code=409, detail="Cette commande est déjà prise en charge : contacte-nous pour la modifier")
    return o


async def _client_change(current: dict, changes: dict, action: str) -> dict:
    """Applies a client change only if the order is still pending, then alerts the shop."""
    entry = {"status": changes.get("status", "en_attente"), "at": now_iso(), "by": "client", "action": action}
    o = await db.orders.find_one_and_update(
        {"id": current["id"], "user_id": current["user_id"], "status": "en_attente"},
        {"$set": {**changes, "stock_taken": False, "client_action": action}, "$push": {"history": entry}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not o:  # confirmed by the shop in the meantime
        raise HTTPException(status_code=409, detail="Cette commande vient d'être confirmée : contacte-nous pour la modifier")
    if _holds_stock(current):  # orders from before stock was taken on confirmation
        await _restock(current, +1)
    sent = await run_notifications(notify.notify_client_change, o, action)
    if sent:
        await db.orders.update_one({"id": o["id"]}, {"$push": {"notifications": {"$each": sent}}})
    return with_refs({k: v for k, v in o.items() if k not in CLIENT_HIDDEN})


@api_router.put("/orders/{order_id}")
async def update_my_order(order_id: str, body: OrderIn, member: dict = Depends(current_member)):
    current = await _pending_order(order_id, member)
    items, subtotal = await priced_items(body.items)
    delivery = delivery_for(subtotal)
    return await _client_change(current, {
        "items": items, "customer": body.customer.model_dump(), "subtotal": round(subtotal, 3),
        "delivery_fee": delivery, "total": round(subtotal + delivery, 3)}, "modifiee")


@api_router.post("/orders/{order_id}/cancel")
async def cancel_my_order(order_id: str, member: dict = Depends(current_member)):
    current = await _pending_order(order_id, member)
    return await _client_change(current, {"status": "annulee"}, "annulee")

# ---------- Admin ----------
@api_router.post("/admin/products", response_model=Product)
async def create_product(body: ProductIn, _: dict = Depends(admin_only)):
    if body.category not in CATEGORY_SLUGS:
        raise HTTPException(status_code=400, detail="Catégorie invalide")
    doc = {**body.model_dump(), "id": str(uuid.uuid4()), "created_at": now_iso()}
    await db.products.insert_one(dict(doc))
    return doc


@api_router.post("/admin/products/import")
async def import_products(file: UploadFile = File(...), dry_run: bool = True, sheet: Optional[str] = None,
                          default_category: Optional[str] = None, _: dict = Depends(admin_only)):
    """Excel/CSV product list. dry_run=true only returns the preview; false creates the valid rows."""
    data = await file.read()
    if len(data) > 10 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Fichier trop lourd (max 10 Mo)")
    if default_category and default_category not in CATEGORY_SLUGS:
        raise HTTPException(status_code=400, detail="Catégorie invalide")
    try:
        sheets = await run_in_threadpool(product_import.read_file, file.filename, data)
        sheets = [(n, rows) for n, rows in sheets if any(any(c for c in r) for r in rows)]
        if not sheets:
            raise ValueError("Le fichier est vide")
        chosen = next((s for s in sheets if s[0] == sheet), None)
        if not chosen:  # first sheet that has the needed columns
            chosen = next((s for s in sheets if {"name", "price"} <= set(product_import.find_header(s[1])[1].values())), sheets[0])
        columns, rows = product_import.rows_to_products(chosen[1], CATEGORIES, default_category)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Product import failed to read {file.filename}: {e}")
        raise HTTPException(status_code=400, detail="Impossible de lire ce fichier")
    created = 0
    if not dry_run:
        docs = [{**ProductIn(**r["product"]).model_dump(), "id": str(uuid.uuid4()), "created_at": now_iso()}
                for r in rows if not r["errors"]]
        if docs:
            await db.products.insert_many(docs)
        created = len(docs)
    return {"sheets": [name for name, _rows in sheets], "sheet": chosen[0], "columns": columns, "rows": rows, "created": created}


@api_router.put("/admin/products/{product_id}", response_model=Product)
async def update_product(product_id: str, body: ProductIn, _: dict = Depends(admin_only)):
    if body.category not in CATEGORY_SLUGS:
        raise HTTPException(status_code=400, detail="Catégorie invalide")
    p = await db.products.find_one_and_update({"id": product_id, **ACTIVE}, {"$set": body.model_dump()},
                                              projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not p:
        raise HTTPException(status_code=404, detail="Produit introuvable")
    return p


@api_router.delete("/admin/products/{product_id}")
async def delete_product(product_id: str, _: dict = Depends(admin_only)):
    if (await db.products.update_one({"id": product_id, **ACTIVE}, {"$set": {"is_deleted": True}})).matched_count == 0:
        raise HTTPException(status_code=404, detail="Produit introuvable")
    return {"ok": True}


@api_router.post("/admin/upload")
async def upload(file: UploadFile = File(...), admin: dict = Depends(admin_only)):
    if not (file.content_type or "").startswith("image/"):
        raise HTTPException(status_code=400, detail="Image uniquement")
    data = await file.read()
    if len(data) > 8 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Image trop lourde (max 8 Mo)")
    ext = file.filename.rsplit(".", 1)[-1].lower() if file.filename and "." in file.filename else "jpg"
    if not re.fullmatch(r"[a-z0-9]{1,5}", ext):
        ext = "jpg"
    path = f"{APP_NAME}/products/{uuid.uuid4()}.{ext}"
    try:
        gridfs_id = await images_fs().upload_from_stream(path, data, metadata={"content_type": file.content_type})
    except Exception as e:
        logger.error(f"GridFS upload failed: {e}")
        raise HTTPException(status_code=502, detail="Échec de l'envoi de l'image")
    await db.files.insert_one({"id": str(uuid.uuid4()), "storage_path": path, "gridfs_id": gridfs_id,
                               "original_filename": file.filename,
                               "content_type": file.content_type, "size": len(data), "is_deleted": False,
                               "uploaded_by": admin["user_id"], "created_at": now_iso()})
    return {"url": f"/api/files/{path}"}


ORDER_SORTS = {"new": [("created_at", -1)], "old": [("created_at", 1)],
               "total_desc": [("total", -1)], "total_asc": [("total", 1)]}


@api_router.get("/admin/orders")
async def admin_orders(status: Optional[str] = None, q: Optional[str] = None, sort: str = "new",
                       date_from: Optional[str] = None, date_to: Optional[str] = None,
                       _: dict = Depends(admin_only)):
    query: dict = {"status": status} if status else {}
    if q and q.strip():
        rx = {"$regex": re.escape(q.strip()), "$options": "i"}
        query["$or"] = [{"number": rx}, {"email": rx}, {"customer.full_name": rx}, {"customer.phone": rx},
                        {"customer.city": rx}, {"items.name": rx}, {"items.ref": rx}, {"items.brand": rx}]
    if date_from or date_to:
        query["created_at"] = {**({"$gte": date_from} if date_from else {}),
                               **({"$lte": date_to + "T23:59:59.999999+00:00"} if date_to else {})}
    orders = await db.orders.find(query, {"_id": 0}).sort(ORDER_SORTS.get(sort, ORDER_SORTS["new"])).to_list(500)
    return [with_refs(o) for o in orders]


@api_router.get("/admin/orders/summary")
async def admin_orders_summary(_: dict = Depends(admin_only)):
    counts = {d["_id"]: d["n"] async for d in db.orders.aggregate([{"$group": {"_id": "$status", "n": {"$sum": 1}}}])}
    return {"counts": {s: counts.get(s, 0) for s in ORDER_STATUSES}, "total": sum(counts.values()),
            "notifications": notify.config()}


STOCK_HOLDING_STATUSES = {"confirmee", "expediee", "livree"}


def _holds_stock(order: dict) -> bool:
    # Orders created before this rule took their stock at creation: they hold it unless cancelled.
    return order.get("stock_taken", order["status"] != "annulee")


async def _restock(order: dict, sign: int) -> None:
    """sign=+1 puts stock back (cancel / back to pending); sign=-1 takes it (confirm), atomically with rollback."""
    totals: dict = {}
    for i in order["items"]:
        totals[i["product_id"]] = totals.get(i["product_id"], 0) + i["qty"]
    if sign > 0:
        for pid, qty in totals.items():
            await db.products.update_one({"id": pid}, {"$inc": {"stock": qty}})
        return
    taken = []
    for pid, qty in totals.items():
        res = await db.products.update_one({"id": pid, "stock": {"$gte": qty}}, {"$inc": {"stock": -qty}})
        if res.matched_count == 0:
            for tpid, tqty in taken:
                await db.products.update_one({"id": tpid}, {"$inc": {"stock": tqty}})
            name = next((i["name"] for i in order["items"] if i["product_id"] == pid), pid)
            raise HTTPException(status_code=400, detail=f"Stock insuffisant pour confirmer : {name}")
        taken.append((pid, qty))


@api_router.patch("/admin/orders/{order_id}/status")
async def set_order_status(order_id: str, body: StatusIn, admin: dict = Depends(admin_only)):
    if body.status not in ORDER_STATUSES:
        raise HTTPException(status_code=400, detail="Statut invalide")
    current = await db.orders.find_one({"id": order_id}, {"_id": 0})
    if not current:
        raise HTTPException(status_code=404, detail="Commande introuvable")
    if current["status"] == body.status:
        return with_refs(current)
    had, want = _holds_stock(current), body.status in STOCK_HOLDING_STATUSES
    move = -1 if want and not had else (+1 if had and not want else 0)
    if move:
        await _restock(current, move)
    entry = {"status": body.status, "at": now_iso(), "by": admin.get("email") or "admin"}
    o = await db.orders.find_one_and_update(
        {"id": order_id, "status": current["status"]},
        {"$set": {"status": body.status, "stock_taken": want}, "$push": {"history": entry},
         **({"$unset": {"client_action": ""}} if current.get("client_action") == "annulee" else {})},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not o:  # changed concurrently: undo our stock move
        if move:
            await _restock(current, -move)
        raise HTTPException(status_code=409, detail="La commande a été modifiée entre-temps, recharge la page")
    if body.notify and o.get("email") and notify.email_enabled():
        sent = await run_notifications(notify.notify_client_status, o, body.status)
        o = await db.orders.find_one_and_update({"id": order_id}, {"$push": {"notifications": {"$each": sent}}},
                                                projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    return with_refs(o)


@api_router.patch("/admin/orders/{order_id}/note")
async def set_order_note(order_id: str, body: AdminNoteIn, _: dict = Depends(admin_only)):
    o = await db.orders.find_one_and_update({"id": order_id}, {"$set": {"admin_note": body.note}},
                                            projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not o:
        raise HTTPException(status_code=404, detail="Commande introuvable")
    return with_refs(o)


@api_router.post("/admin/orders/{order_id}/notify")
async def resend_order_notification(order_id: str, _: dict = Depends(admin_only)):
    o = await db.orders.find_one({"id": order_id}, {"_id": 0})
    if not o:
        raise HTTPException(status_code=404, detail="Commande introuvable")
    if not notify.email_enabled():
        raise HTTPException(status_code=400, detail="E-mail non configuré (SMTP_HOST, SMTP_USER, SMTP_PASSWORD)")
    if not o.get("email"):
        raise HTTPException(status_code=400, detail="Le client n'a pas d'adresse e-mail")
    sent = await run_notifications(notify.notify_client_status, o, o["status"])
    o = await db.orders.find_one_and_update({"id": order_id}, {"$push": {"notifications": {"$each": sent}}},
                                            projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    return with_refs(o)


@api_router.get("/admin/stats")
async def admin_stats(_: dict = Depends(admin_only)):
    orders = await db.orders.find({"status": {"$ne": "annulee"}}, {"_id": 0, "total": 1, "status": 1}).to_list(5000)
    return {"products": await db.products.count_documents(ACTIVE), "orders": len(orders),
            "pending": sum(1 for o in orders if o["status"] == "en_attente"),
            "revenue": round(sum(o["total"] for o in orders), 3)}


@api_router.get("/users")
async def list_users(admin: dict = Depends(admin_only)):
    people = await db.users.find(IN_ENV, {"_id": 0}).to_list(1000)
    return {"roles": [r for r in ROLES if RANK[r] <= RANK[admin["role"]]],
            "users": [{**p, "role": effective_role(p.get("role"))} for p in people]}


@api_router.patch("/users/{user_id}/role")
async def set_role(user_id: str, body: RoleIn, admin: dict = Depends(admin_only)):
    if body.role not in ROLES or RANK[body.role] > RANK[admin["role"]]:
        raise HTTPException(status_code=403, detail="Not allowed")
    target = await db.users.find_one({"user_id": user_id, **IN_ENV}, {"_id": 0})
    if target is None:
        raise HTTPException(status_code=404, detail="Not found")
    if (effective_role(target.get("role")) == "admin" and body.role != "admin"
            and await db.users.count_documents({"role": "admin", **IN_ENV}) <= 1):
        raise HTTPException(status_code=409, detail="Keep at least one admin")
    await db.users.update_one({"user_id": user_id}, {"$set": {"role": body.role}})
    return {"user_id": user_id, "role": body.role}

# ---------- Seed ----------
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


async def seed_products():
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


app.include_router(api_router)
app.include_router(clerk_router)

app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=os.environ.get('CORS_ORIGINS', '*').split(','),
    allow_methods=["*"],
    allow_headers=["*"],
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
        await seed_products()
        if migrated := await migrate_product_gender():
            logger.info("Added the gender field to %d products", migrated)
    except Exception as exc:
        logger.error("Startup database tasks skipped (database unreachable?): %s", exc)


@app.on_event("shutdown")
async def shutdown_db_client():
    app.state.index_task.cancel()
    with suppress(asyncio.CancelledError):
        await app.state.index_task
    client.close()
