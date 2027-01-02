"""WMARKET mobile API: what the Android and iPhone app talks to.

It holds no database and no secret. Products, stock, orders, points and credits stay in the site's own API
(WMARKET_API): this service only
- prepares the catalogue for a phone (one card per model, filters, pages): /home, /catalog, /products/{id};
- hands the client's own requests (orders, addresses, favourites...) to the site, with the client's own session.
Only the routes listed in RELAYED exist: nothing of the administration can be reached from here.
"""
import asyncio
import base64
import io
import json
import logging
import os
import re
import time
from typing import Annotated, List, Literal, Optional

import httpx
from fastapi import APIRouter, FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from PIL import Image, ImageOps
from starlette.concurrency import run_in_threadpool

import catalogue

logger = logging.getLogger("wmarket.mobile")
SITE_API = os.environ.get("WMARKET_API", "https://www.wmarket.tn/api").rstrip("/")
SITE = os.environ.get("WMARKET_SITE", "https://www.wmarket.tn").rstrip("/")  # where the pictures are
CATALOGUE_TTL = 30  # seconds: the stock is checked again by the site when the order is placed
SITE_LIMIT = 200  # the most products the site gives in one answer
MAX_BODY = 64 * 1024
DOWN = "WMARKET est momentanément indisponible. Réessaie dans un instant."
UNSURE = "La réponse tarde à arriver. Vérifie dans ton compte si ta demande est bien passée avant de recommencer."
SIGN_IN = "Connecte-toi pour continuer"

app = FastAPI(title="WMARKET mobile", docs_url=None, redoc_url=None, openapi_url=None)
api = APIRouter(prefix="/mobile")  # https://www.wmarket.tn/mobile (vercel.json)
_client: Optional[httpx.AsyncClient] = None
_cache: dict = {}
_lock = asyncio.Lock()


def http() -> httpx.AsyncClient:
    global _client
    if _client is None:
        _client = httpx.AsyncClient(timeout=httpx.Timeout(25, connect=8), headers={"User-Agent": "wmarket-mobile"})
    return _client


# ---------- The site's API ----------
async def call(method: str, path: str, root: str = SITE_API, **kw) -> httpx.Response:
    try:
        return await http().request(method, f"{root}{path}", **kw)
    except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
        logger.error("site unreachable: %s %s: %r", method, path, exc)
        raise HTTPException(502, DOWN)
    except httpx.HTTPError as exc:  # sent, but no answer: the site may have done the work
        logger.error("no answer: %s %s: %r", method, path, exc)
        raise HTTPException(504, DOWN if method == "GET" else UNSURE)


async def fetch(path: str, **params):
    res = await call("GET", path, params=params)
    if res.status_code == 404:
        raise HTTPException(404, "Introuvable")
    if res.status_code != 200:
        logger.error("GET %s answered %s", path, res.status_code)
        raise HTTPException(502, DOWN)
    return res.json()


async def load_shop() -> dict:
    products, categories, settings, reviews = await asyncio.gather(
        fetch("/products", limit=SITE_LIMIT), fetch("/categories"), fetch("/settings"), fetch("/v1/reviews", limit=6), return_exceptions=True)
    for needed in (products, categories):
        if isinstance(needed, BaseException):
            raise needed
    if len(products) >= SITE_LIMIT:  # more products than one answer holds: category by category
        parts = await asyncio.gather(*(fetch("/products", limit=SITE_LIMIT, category=c["slug"]) for c in categories))
        for c, part in zip(categories, parts):
            if len(part) >= SITE_LIMIT:
                logger.warning("category %s has more than %s products: the oldest are not in the app", c["slug"], SITE_LIMIT)
        products = sorted({p["id"]: p for part in [products, *parts] for p in part}.values(), key=lambda p: p.get("created_at") or "", reverse=True)
    return {"products": products, "categories": categories,
            "settings": {} if isinstance(settings, BaseException) else settings,
            "reviews": {} if isinstance(reviews, BaseException) else reviews}


async def shop() -> dict:
    """Products, categories and theme, kept for a few seconds. An old copy is better than an error."""
    if _cache and time.monotonic() - _cache["at"] < CATALOGUE_TTL:
        return _cache["data"]
    async with _lock:
        if _cache and time.monotonic() - _cache["at"] < CATALOGUE_TTL:
            return _cache["data"]
        try:
            data = await load_shop()
        except HTTPException:
            if not _cache:
                raise
            data = _cache["data"]
        _cache.update(at=time.monotonic(), data=data)
        return data


# ---------- Catalogue ----------
@api.get("/health")
async def health():
    return {"ok": True}


@api.get("/config")
async def config():
    """Read when the app starts: the shop's colours (Admin > Paramètres du site)."""
    s = (await shop())["settings"]
    return {"theme": s.get("theme"), "custom": s.get("custom")}


@api.get("/home")
async def home():
    s = await shop()
    groups = catalogue.group(s["products"])
    cards = [catalogue.card(g) for g in groups]
    ready = [c for c in cards if not c["sold_out"]]
    rows = [("new", "Nouveautés", ready), ("promo", "Promotions", [c for c in ready if c["old_price"]]),
            ("featured", "Notre sélection", [c for c in ready if c["featured"]])]
    return {"categories": [c for c in s["categories"] if c.get("on_home") is not False and c.get("count")],
            "rows": [{"key": k, "title": t, "items": items[:10]} for k, t, items in rows if items],
            "reviews": {"items": s["reviews"].get("items", []), "stats": s["reviews"].get("stats")}}


@api.get("/categories")
async def categories():
    return [c for c in (await shop())["categories"] if c.get("count")]


Values = Annotated[List[str], Query(max_length=60)]


@api.get("/catalog")
async def catalog(q: str = Query("", max_length=100), category: Values = [], subcategory: Values = [], gender: Values = [], size: Values = [],
                  brand: Values = [], price: Values = [], condition: Values = [], promo: Values = [], stock: Values = [],
                  sort: Literal["new", "price_asc", "price_desc"] = "new", page: int = Query(1, ge=1, le=1000), limit: int = Query(20, ge=1, le=50)):
    filters = {"category": category, "subcategory": subcategory, "gender": gender, "size": size, "brand": brand, "price": price,
               "condition": condition, "promo": promo, "stock": stock}
    return catalogue.search((await shop())["products"], q, filters, sort, page, limit)


ID = r"[A-Za-z0-9_-]{1,64}"


@api.get("/products/{product_id}")
async def product(product_id: str):
    if not re.fullmatch(ID, product_id):
        raise HTTPException(404, "Produit introuvable")
    p, s = await asyncio.gather(fetch(f"/products/{product_id}"), shop())
    key = catalogue.group_key(p)
    same = [v for v in s["products"] if catalogue.group_key(v) == key and v["id"] != p["id"]]
    others = [c for c in map(catalogue.card, catalogue.group([v for v in s["products"] if v["category"] == p["category"] and catalogue.group_key(v) != key]))
              if not c["sold_out"]]
    brand = catalogue.brand_key(p.get("brand"))
    others.sort(key=lambda c: catalogue.brand_key(c["brand"]) != brand)
    variants = [p, *same]
    return {"product": p, "variants": variants, "sizes": catalogue.sizes_of(variants), "similar": others[:10]}


@api.get("/cart")
async def cart(id: Annotated[List[str], Query(max_length=60)] = []):
    """Today's price and stock of the products of a cart. One that is not listed is no longer on sale."""
    wanted = set(id)
    return {p["id"]: {"price": p["price"], "stock": p["stock"] if p.get("available") else 0} for p in (await shop())["products"] if p["id"] in wanted}


# ---------- Pictures ----------
WIDTHS = (200, 500, 1100)  # thumbnail, card, full screen
PICTURE = re.compile(r"(api/files/wmarket/[\w./-]+|[\w-]+)\.(jpe?g|png|webp|avif|gif)", re.I)
MAX_PICTURE = 15 * 1024 * 1024
Image.MAX_IMAGE_PIXELS = 60_000_000


def shrink(data: bytes, width: int) -> bytes:
    with Image.open(io.BytesIO(data)) as source:
        source.draft("RGB", (width, width))  # much faster on large JPEG files
        picture = ImageOps.exif_transpose(source)
        picture = picture.convert("RGBA" if "A" in picture.getbands() or "transparency" in picture.info else "RGB")
        picture.thumbnail((width, width * 2))
        out = io.BytesIO()
        picture.save(out, "WEBP", quality=80)
        return out.getvalue()


@api.get("/img/{width}/{path:path}")
async def picture(width: int, path: str):
    """A picture of the site at the size of a phone: about ten times lighter, and kept by the host's cache."""
    if width not in WIDTHS or ".." in path or not PICTURE.fullmatch(path):
        raise HTTPException(404, "Image introuvable")
    res = await call("GET", f"/{path}", root=SITE)
    if res.status_code != 200 or len(res.content) > MAX_PICTURE:
        raise HTTPException(404, "Image introuvable")
    try:
        data = await run_in_threadpool(shrink, res.content, width)
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        logger.warning("picture %s not resized: %r", path, exc)
        raise HTTPException(404, "Image introuvable")
    # An uploaded picture never changes: a new one gets a new name
    age = 31536000 if path.startswith("api/") else 86400
    return Response(data, media_type="image/webp", headers={"Cache-Control": f"public, max-age={age}, s-maxage={age}", "X-Content-Type-Options": "nosniff"})


# ---------- The client's own requests, handed to the site ----------
PUBLIC = [("GET", "/localities"), ("GET", "/pickup-points"), ("GET", "/loyalty/program"), ("GET", "/v1/reviews")]
RELAYED = [
    ("GET", "/me/summary"), ("PUT", "/me/phone"),
    ("POST", "/promos/check"), ("POST", "/orders"), ("GET", "/orders/me"), ("GET", "/orders/me/{id}"), ("POST", "/orders/{id}/cancel"), ("POST", "/orders/{id}/credit"),
    ("GET", "/addresses"), ("POST", "/addresses"), ("PUT", "/addresses/{id}"), ("DELETE", "/addresses/{id}"), ("POST", "/addresses/{id}/default"),
    ("GET", "/wishlist"), ("POST", "/wishlist/{id}"), ("DELETE", "/wishlist/{id}"),
    ("GET", "/loyalty/me"), ("GET", "/credits/me"), ("POST", "/credits/{id}/withdraw"),
    ("POST", "/preorders"), ("GET", "/preorders/me"), ("POST", "/preorders/{id}/answer"), ("POST", "/preorders/{id}/cancel"),
    ("GET", "/v1/notifications"), ("POST", "/v1/notifications/read"), ("POST", "/v1/notifications/{id}/read"),
    ("POST", "/v1/reviews"), ("GET", "/v1/reviews/me"),
]


def session_of(request: Request) -> str:
    """The client's session header. The site checks the signature; one that is missing or over is refused here,
    so that it does not count as a failed sign-in of this server's address (rate_limit.py on the site)."""
    header = request.headers.get("authorization", "")
    try:
        scheme, token = header.split(" ", 1)
        payload = token.strip().split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        if scheme.lower() == "bearer" and claims["sub"] and float(claims["exp"]) > time.time() - 5:
            return header
    except (ValueError, IndexError, KeyError, TypeError):
        pass
    raise HTTPException(401, SIGN_IN)


async def hand_over(request: Request, path: str, signed_in: bool) -> httpx.Response:
    headers = {"Authorization": session_of(request)} if signed_in else {}
    body = b""
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_BODY:
            raise HTTPException(413, "Demande trop longue")
    if body:
        headers["Content-Type"] = "application/json"
    return await call(request.method, path, params=request.query_params, content=body or None, headers=headers)


def relay(method: str, path: str, signed_in: bool) -> None:
    async def handler(request: Request) -> Response:
        item = request.path_params.get("id")
        if item is not None and not re.fullmatch(ID, item):
            raise HTTPException(404, "Introuvable")
        res = await hand_over(request, path.replace("{id}", item or ""), signed_in)
        keep = {k: res.headers[k] for k in ("retry-after",) if k in res.headers}
        return Response(res.content, res.status_code, headers=keep, media_type=res.headers.get("content-type", "application/json"))
    api.add_api_route(path, handler, methods=[method], name=f"{method} {path}")


@api.get("/me")
async def me(request: Request):
    """The client's profile, without their role on the site."""
    res = await hand_over(request, "/me", True)
    if res.status_code != 200:
        return Response(res.content, res.status_code, media_type="application/json")
    data = res.json()
    return {k: data.get(k) for k in ("user_id", "email", "name", "phone", "blocked", "blocked_reason")}


for _method, _path in PUBLIC:
    relay(_method, _path, False)
for _method, _path in RELAYED:
    relay(_method, _path, True)

app.include_router(api)
# A phone app needs no CORS. Only for the browser preview while developing: CORS_ORIGINS=http://localhost:8081
if origins := [o.strip() for o in os.environ.get("CORS_ORIGINS", "").split(",") if o.strip()]:
    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["*"], allow_headers=["Authorization", "Content-Type"])
