"""Digital card of the shop (/links): the public links page, and its statistics.

- The buttons live in settings `digital_links` (Admin > Liens & QR Code). Until they are saved once, DEFAULTS are shown;
  the page carries the same list (frontend/src/links/defaults.json) for when the API does not answer.
- The QR code is a fixed file (frontend/public/links): it only holds the address of the page, so it never changes with the links.
- Statistics are counters per day, source and device (collection links_stats). No cookie, and no address is kept: a visitor is
  a hash made with a random key of the day. Key and hashes are deleted after that day (TTL index), so nobody can be
  followed from one day to the next: « unique visitors » are unique per day.
"""
import hashlib
import hmac
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import List, Optional
from urllib.parse import urlsplit

from fastapi import HTTPException
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

SETTINGS_ID = "digital_links"
SHOP_ID = "boutique"  # the main button: always the shop, not editable
SHOP_TITLE = "Découvrir notre boutique"
APP_ID = "application"  # the phone app (wmarket.tn/application): fixed too, written in LinksPage.jsx
APP_TITLE = "Application mobile"
MAX_LINKS = 20
MAX_SOURCES = 40  # distinct sources kept per day: anyone can write one in the address
EVENTS_PER_MINUTE = 300  # per IP: mobile operators put many phones behind one address
DEVICES = ("mobile", "tablette", "desktop")
TN_TZ = timezone(timedelta(hours=1))

# Addresses accepted for each platform (and their subdomains); empty = any site
PLATFORMS = {
    "instagram": ("instagram.com", "instagr.am"), "facebook": ("facebook.com", "fb.com", "fb.me"), "tiktok": ("tiktok.com",),
    "whatsapp": ("wa.me", "whatsapp.com"), "youtube": ("youtube.com", "youtu.be"), "snapchat": ("snapchat.com",),
    "telegram": ("t.me", "telegram.me"), "messenger": ("m.me", "messenger.com"), "threads": ("threads.net", "threads.com"),
    "x": ("x.com", "twitter.com"), "pinterest": ("pinterest.com", "pinterest.fr", "pin.it"), "linkedin": ("linkedin.com", "lnkd.in"),
    "site": (), "autre": (),
}

DEFAULTS = [
    {"id": "instagram", "platform": "instagram", "title": "Instagram", "description": "Suivez nos nouveautés et nos produits.",
     "url": "https://www.instagram.com/w_market.tn?knvt=MTNpdG15bzU1Z2xkaQ==", "active": True},
    {"id": "facebook", "platform": "facebook", "title": "Facebook", "description": "Retrouvez nos actualités et promotions.",
     "url": "https://www.facebook.com/share/1AJZAUrBNV/", "active": True},
    {"id": "tiktok", "platform": "tiktok", "title": "TikTok", "description": "Découvrez nos vidéos et nouveautés.",
     "url": "https://www.tiktok.com/@wwwmarket0?_r=1&_t=ZS-9Cjdoh4QIm9", "active": True},
    {"id": "whatsapp", "platform": "whatsapp", "title": "WhatsApp", "description": "Contactez directement notre équipe.",
     "url": "https://wa.me/21626500936", "active": True},
    {"id": "site", "platform": "site", "title": "Site Web", "description": "Découvrez notre boutique en ligne.",
     "url": "https://www.wmarket.tn", "active": True},
]
FIELDS = ("id", "platform", "title", "description", "url", "active")
CHANGED = "Les liens ont été modifiés entre-temps : recharge la page"

BOT = re.compile(r"bot|crawl|spider|slurp|preview|facebookexternalhit|headless|lighthouse|curl|python-|wget", re.I)


# ---------- Pure rules ----------
def clean_url(platform: str, url: str) -> str:
    """The address as it is kept. Refuses what a phone could not open, or what does not belong to the platform."""
    url = (url or "").strip()
    if re.search(r"[\s\x00-\x1f<>\"'\\]", url):
        raise ValueError("l'adresse contient un espace ou un caractère interdit")
    if platform == "autre" and re.fullmatch(r"tel:\+?\d{6,15}|mailto:[^@]+@[^@]+\.[a-z]{2,}", url, re.I):
        return url
    try:
        parts = urlsplit(url)
        host, _ = (parts.hostname or "").lower(), parts.port
    except ValueError:
        raise ValueError("l'adresse n'est pas valide") from None
    if parts.scheme.lower() != "https":
        raise ValueError("l'adresse doit commencer par https://")
    if parts.username or not re.fullmatch(r"([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}", host):
        raise ValueError("l'adresse n'est pas valide")
    allowed = PLATFORMS[platform]
    if allowed and not any(host == d or host.endswith(f".{d}") for d in allowed):
        raise ValueError(f"l'adresse doit être sur {' ou '.join(allowed)}")
    return url


def device_of(agent: str, touch: bool = False) -> str:
    """`touch`: an iPad presents itself as a Mac, only its touch screen tells them apart."""
    if re.search(r"ipad|tablet|silk|playbook", agent, re.I) or (re.search("android", agent, re.I) and not re.search("mobi", agent, re.I)):
        return "tablette"
    if re.search(r"mobi|iphone|ipod|android", agent, re.I):
        return "mobile"
    return "tablette" if touch and "Macintosh" in agent else "desktop"


def clean_source(source: Optional[str]) -> str:
    return re.sub(r"[^a-z0-9_-]+", "-", (source or "").strip().lower())[:40].strip("-_") or "direct"


def today() -> str:
    return datetime.now(TN_TZ).strftime("%Y-%m-%d")


# ---------- Links ----------
async def load(db) -> dict:
    doc = await db.settings.find_one({"_id": SETTINGS_ID}) or {}
    return {"items": doc.get("items", DEFAULTS), "version": doc.get("version", 0), "names": doc.get("names", {})}


async def overview(db) -> dict:
    s = await load(db)
    return {"items": s["items"], "version": s["version"], "platforms": list(PLATFORMS), "max": MAX_LINKS}


async def public(db) -> dict:
    return {"items": [{k: i[k] for k in FIELDS if k != "active"} for i in (await load(db))["items"] if i["active"]]}


async def save(db, items: List[dict], version: int) -> dict:
    """Replaces the whole list, in the order given. A link keeps its id, so its clicks follow it."""
    current = await load(db)
    known, kept = {i["id"] for i in current["items"]}, []
    for n, item in enumerate(items, 1):
        title = " ".join(item["title"].split())
        if item["platform"] not in PLATFORMS or not title:
            raise HTTPException(status_code=400, detail=f"Lien {n} : choisis une plateforme et un titre")
        try:
            url = clean_url(item["platform"], item["url"])
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=f"{title} : {exc}")
        link_id = item.get("id") if item.get("id") in known else uuid.uuid4().hex
        known.discard(link_id)  # the same id twice: the second one is a new link
        kept.append({"id": link_id, "platform": item["platform"], "title": title, "description": " ".join(item["description"].split()),
                     "url": url, "active": item["active"]})
    # The titles outlive the links: past clicks of a deleted link can still be named
    names = {**current["names"], **{i["id"]: i["title"] for i in current["items"] + kept}}
    try:
        doc = await db.settings.find_one_and_update(
            {"_id": SETTINGS_ID, "version": version}, {"$set": {"items": kept, "names": names}, "$inc": {"version": 1}} if version else
            {"$set": {"items": kept, "names": names, "version": 1}}, upsert=version == 0)
    except DuplicateKeyError:
        raise HTTPException(status_code=409, detail=CHANGED)
    if version and not doc:
        raise HTTPException(status_code=409, detail=CHANGED)
    return await overview(db)


# ---------- Statistics ----------
async def _new_visitor(db, day: str, ip: str, agent: str) -> bool:
    """True the first time this visitor comes that day."""
    expires = datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=TN_TZ) + timedelta(days=1, hours=1)
    key = {"_id": f"key:{day}"}
    fresh = {"$setOnInsert": {"key": secrets.token_hex(32), "expires_at": expires}}
    try:
        doc = await db.links_visitors.find_one_and_update(key, fresh, upsert=True, return_document=ReturnDocument.AFTER)
    except DuplicateKeyError:  # two first visitors at once
        doc = await db.links_visitors.find_one(key)
    digest = hmac.new(doc["key"].encode(), f"{ip}|{agent}".encode(), hashlib.sha256).hexdigest()
    try:
        await db.links_visitors.insert_one({"_id": f"{day}:{digest}", "expires_at": expires})
        return True
    except DuplicateKeyError:
        return False


async def record(db, kind: str, link: Optional[str], source: Optional[str], agent: str, ip: str, touch: bool = False) -> bool:
    """Counts a page opened or a button pressed. False when nothing is counted (robot, unknown link)."""
    if not agent or BOT.search(agent):
        return False
    if kind == "click" and link not in (SHOP_ID, APP_ID) and link not in {i["id"] for i in (await load(db))["items"]}:
        return False
    day, source, device = today(), clean_source(source), device_of(agent, touch)
    if source not in ("qr", "direct") and not await db.links_stats.find_one({"day": day, "source": source}, {"_id": 1}) \
            and len(await db.links_stats.distinct("source", {"day": day})) >= MAX_SOURCES:
        source = "autre"
    if kind == "click":
        counts = {f"clicks.{link}": 1}
    else:
        counts = {"views": 1, "visitors": int(await _new_visitor(db, day, ip, agent))}
    update = {"$inc": counts, "$setOnInsert": {"day": day, "source": source, "device": device}}
    row = {"_id": f"{day}|{source}|{device}"}
    try:
        await db.links_stats.update_one(row, update, upsert=True)
    except DuplicateKeyError:  # created by another request meanwhile
        await db.links_stats.update_one(row, update)
    return True


def _steps(start: str, end: str) -> List[str]:
    """The days of the period, or its months when it is longer than three months."""
    first, last = (datetime.strptime(d, "%Y-%m-%d") for d in (start, end))
    days = [(first + timedelta(days=n)).strftime("%Y-%m-%d") for n in range((last - first).days + 1)]
    return days if len(days) <= 92 else sorted({d[:7] for d in days})


async def stats(db, start: str, end: str) -> dict:
    rows = await db.links_stats.find({"day": {"$gte": start, "$lte": end}}, {"_id": 0}).to_list(None)
    s = await load(db)
    steps = _steps(start, end)
    series = {d: {"date": d, "views": 0, "clicks": 0} for d in steps}
    sources, devices, clicks = {}, {d: 0 for d in DEVICES}, {}
    views = visitors = 0
    for r in rows:
        n, pressed = r.get("views", 0), sum(r.get("clicks", {}).values())
        views, visitors = views + n, visitors + r.get("visitors", 0)
        devices[r["device"]] += n
        src = sources.setdefault(r["source"], {"source": r["source"], "views": 0, "clicks": 0})
        src["views"] += n
        src["clicks"] += pressed
        point = series[r["day"][:len(steps[0])]]
        point["views"] += n
        point["clicks"] += pressed
        for k, v in r.get("clicks", {}).items():
            clicks[k] = clicks.get(k, 0) + v
    links = [{"id": SHOP_ID, "title": SHOP_TITLE, "platform": "site", "state": "main", "clicks": clicks.pop(SHOP_ID, 0)},
             {"id": APP_ID, "title": APP_TITLE, "platform": "application", "state": "active", "clicks": clicks.pop(APP_ID, 0)}]
    links += [{"id": i["id"], "title": i["title"], "platform": i["platform"], "state": "active" if i["active"] else "hidden",
               "clicks": clicks.pop(i["id"], 0)} for i in s["items"]]
    links += [{"id": k, "title": s["names"].get(k, "Lien"), "platform": "autre", "state": "deleted", "clicks": v} for k, v in clicks.items()]
    return {"start": start, "end": end, "views": views, "visitors": visitors, "clicks": sum(x["clicks"] for x in links),
            "shop_clicks": sum(x["clicks"] for x in links if x["platform"] == "site"),
            "qr": sources.get("qr", {}).get("views", 0), "links": links,
            "sources": sorted(sources.values(), key=lambda x: (-x["views"], x["source"])),
            "devices": [{"device": k, "views": v} for k, v in devices.items()], "series": list(series.values())}
