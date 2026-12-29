"""Transporteur First Delivery Group (API v2) — https://www.firstdeliverygroup.com/api/v2/documentation

FD-01 Configuration   settings doc `carrier_first_delivery`: enabled, api_url, token (never sent to the browser).
                      The token comes from the env var FIRST_DELIVERY_TOKEN, or is saved from the admin page,
                      encrypted (Fernet) with SECRETS_ENCRYPTION_KEY. Without that key the token cannot be saved in DB.
FD-02 Localités       GET /localities -> collection `carrier_localities` (upserted, missing ones made inactive).
                      Addresses and orders keep the carrier's `locality_id`.
FD-03/04 Expéditions  POST /create and /bulk-create (100 max, 1 request / 10 s). One shipment per order:
                      unique index on `active_order_id` (removed when the shipment is cancelled), and a shipment
                      whose result is unknown (timeout after sending) is looked up at the carrier before any resend.
FD-05/06 Suivi        POST /etat (1 / s) for one shipment, POST /filter (2 / 10 s, 100 per page) to sync them all.
                      The carrier state (code + label + history) is kept apart from the WMARKET order status.
FD-07 Annulation      PUT /bulk-cancellation: only shipments in state 0 « En attente », 100 max.
FD-08 Enlèvements     POST /pickup, POST /request-print/{pickupId}.
FD-09 Supervision     every call is logged in `carrier_logs` (token never logged), failures are kept on the
                      shipment with a retry date; a carrier error never changes or cancels the WMARKET order.

Shipment `status` (WMARKET side): sending -> sent | failed | unknown; sent -> cancelled.
"""
import asyncio
import base64
import hashlib
import json
import logging
import math
import os
import re
import time
import unicodedata
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Iterable, Optional
from urllib.parse import urlparse

import requests
from pymongo import ReturnDocument, UpdateOne
from pymongo.errors import DuplicateKeyError

try:
    from backend.settlements import cash_due
except ModuleNotFoundError:
    from settlements import cash_due

logger = logging.getLogger(__name__)

CARRIER = "first_delivery"
CARRIER_NAME = "First Delivery"
SETTINGS_ID = "carrier_first_delivery"
DEFAULT_API_URL = "https://www.firstdeliverygroup.com/api/v2"
ALLOWED_HOSTS = {"www.firstdeliverygroup.com", "firstdeliverygroup.com"}
MAX_BATCH = 100
MAX_PRICE = 999  # DT, total including delivery (carrier rule)
TIMEOUT = (5, 25)  # connect, read (seconds)
STALE_SENDING_S = 120  # a "sending" shipment older than this was interrupted: its result is unknown
MAX_ATTEMPTS = 5
LOG_DAYS = 90
LOG_MAX_CHARS = 4000
BARCODE_RX = re.compile(r"^\d{12}$")
PICKUP_ID_RX = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
DATE_RX = re.compile(r"^\d{4}-\d{2}-\d{2}$")
TN_TZ = timezone(timedelta(hours=1))

# Minimum seconds between two calls, per operation (carrier limits, shared by all server instances)
RATE_LIMITS = {"bulk-create": 10.0, "filter": 5.0, "etat": 1.0}

STATES = {
    0: "En attente", 1: "En cours", 2: "Livré", 3: "Echange", 5: "Retour Expéditeur", 6: "Supprimé",
    7: "Rtn client/agence", 8: "Au magasin", 11: "Rtn dépôt", 20: "A vérifier", 30: "Retour reçu",
    31: "Rtn définitif", 100: "Demande d'enlèvement", 101: "Demande d'enlèvement assignée",
    102: "En cours d'enlèvement", 103: "Enlevé", 104: "Demande d'enlèvement annulé", 201: "Retour assigné",
    202: "Retour en cours d'expédition", 203: "Retour enlevé", 204: "Retour Annulé",
}
PENDING_STATE = 0
DELETED_STATE = 6
FINAL_STATES = [2, 6, 30, 31]  # no more sync needed
SEND_STATUSES = ["sending", "sent", "failed", "unknown", "cancelled"]
RETRYABLE_STATUSES = ["failed", "unknown"]


class CarrierError(Exception):
    """An error to show to the admin. `ambiguous`: the request may have reached the carrier."""

    def __init__(self, status: int, detail: str, *, retryable: bool = False, ambiguous: bool = False,
                 http_status: Optional[int] = None, retry_after: Optional[int] = None):
        super().__init__(detail)
        self.status, self.detail = status, detail
        self.retryable, self.ambiguous = retryable, ambiguous
        self.http_status, self.retry_after = http_status, retry_after


class NotSentError(Exception):
    """Transport failure before the request left (DNS, connect timeout): safe to resend."""


class AmbiguousError(Exception):
    """Transport failure after the request may have been received (read timeout, reset)."""


def now_dt() -> datetime:
    return datetime.now(timezone.utc)


def now_iso() -> str:
    return now_dt().isoformat()


def today_tn() -> str:
    return datetime.now(TN_TZ).strftime("%Y-%m-%d")


# ---------- Pure rules ----------
def norm(text: Any) -> str:
    """Lowercase, accents removed, single spaces: used to compare names."""
    s = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def gov_key(name: Any) -> str:
    """Gouvernorat key: « Le Kef » = « Kef », « La Manouba » = « Manouba », « Gabès » = « Gabes »."""
    s = re.sub(r"^(gouvernorat( de| du)? )?(le |la |l )?", "", norm(name))
    return s.replace(" ", "")


def state_of(value: Any) -> tuple:
    """(code, label) from a carrier state given as a code (0, "2") or as a label (« En attente »)."""
    if isinstance(value, bool) or value is None:
        return None, ""
    if isinstance(value, (int, float)) or (isinstance(value, str) and value.strip().isdigit()):
        code = int(value)
        return code, STATES.get(code, f"État {code}")
    label = str(value).strip()
    key = norm(label)
    code = next((c for c, l in STATES.items() if norm(l) == key), None)
    return code, (STATES[code] if code is not None else label)


def phone_digits(phone: Any) -> str:
    """Tunisian 8-digit number, without +216 / 00216."""
    d = re.sub(r"\D", "", str(phone or ""))
    for prefix in ("00216", "216"):
        if d.startswith(prefix) and len(d) == 8 + len(prefix):
            d = d[len(prefix):]
    return d


def order_problems(order: dict, locality: Optional[dict]) -> list:
    """Why this order cannot be shipped yet (empty list = it can)."""
    c = order.get("customer") or {}
    if (order.get("pickup_point") or {}).get("type") == "boutique":
        return ["Le client vient chercher cette commande à la boutique"]
    problems = []
    if order.get("status") not in ("confirmee", "en_preparation"):
        problems.append("La commande doit être confirmée")
    if not c.get("locality_id"):
        problems.append("Localité First Delivery manquante dans l'adresse")
    elif not locality or not locality.get("active", True):
        problems.append("Localité First Delivery inconnue ou retirée : choisis-en une autre")
    elif gov_key(locality.get("governorate_name")) != gov_key(c.get("city")):
        problems.append(f"La localité ({locality.get('governorate_name')}) ne correspond pas au gouvernorat {c.get('city')}")
    if len((c.get("full_name") or "").strip()) < 2:
        problems.append("Nom du client manquant")
    if len((c.get("address") or "").strip()) < 4:
        problems.append("Adresse incomplète")
    if len(phone_digits(c.get("phone"))) != 8:
        problems.append("Téléphone invalide (8 chiffres attendus)")
    total = cash_due(order)
    if total < 0 or total > MAX_PRICE:
        problems.append(f"Montant {total} DT hors limite First Delivery (0 à {MAX_PRICE} DT)")
    return problems


def designation_of(order: dict) -> str:
    """Starts with the order number: it is how a shipment is found again at the carrier."""
    items = ", ".join(f"{i.get('name', '')}{' ' + i['option'] if i.get('option') else ''} x{i.get('qty', 1)}"
                      for i in order.get("items") or [])
    return f"{order['number']} | {items}"[:250]


def yes_no(flag: Any) -> str:
    return "oui" if flag else "non"


def build_payload(order: dict, locality: dict, options: Optional[dict] = None, config: Optional[dict] = None) -> dict:
    """The /create body, prefilled from the order (client, address, articles, amount to collect)."""
    o, cfg, c = options or {}, config or {}, order.get("customer") or {}
    street = ", ".join(x for x in [(c.get("address") or "").strip(), (c.get("postal_code") or "").strip()] if x)
    note = o.get("commentaire")
    note = (c.get("note") or "") if note is None else note
    items = order.get("items") or []
    fragile = o.get("fragile")
    open_parcel = o.get("open_parcel")
    return {
        "Client": {
            "nom": c["full_name"].strip()[:120],
            "locality_id": int(locality["locality_id"]),
            "gouvernerat": locality["governorate_name"],
            "ville": locality["locality_name"],
            "adresse": street[:300],
            "telephone": phone_digits(c.get("phone")),
            "telephone2": "",
        },
        "Produit": {
            "prix": cash_due(order),
            "designation": designation_of(order),
            "nombreArticle": max(1, sum(int(i.get("qty") or 1) for i in items)),
            "commentaire": str(note).strip()[:250],
            "article": (items[0].get("name", "") if len(items) == 1 else f"{len(items)} articles")[:120],
            "nombreEchange": int(o.get("exchanges") or 0),
            "estFragile": yes_no(cfg.get("fragile_default", False) if fragile is None else fragile),
            "ouvrirColis": yes_no(cfg.get("open_parcel_default", False) if open_parcel is None else open_parcel),
        },
    }


def backoff_s(attempts: int) -> int:
    """Wait before an automatic retry: 2, 4, 8, 16 … minutes."""
    return 60 * 2 ** max(1, min(attempts, 8))


def check_api_url(url: str) -> str:
    url = (url or "").strip().rstrip("/") or DEFAULT_API_URL
    p = urlparse(url)
    extra = {h.strip().lower() for h in os.environ.get("FIRST_DELIVERY_ALLOWED_HOSTS", "").split(",") if h.strip()}
    if p.scheme != "https" or (p.hostname or "").lower() not in ALLOWED_HOSTS | extra:
        raise CarrierError(400, "URL de l'API refusée : https://www.firstdeliverygroup.com/… attendu")
    return url


def _clip(value: Any) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    return text if len(text) <= LOG_MAX_CHARS else text[:LOG_MAX_CHARS] + "…"


# ---------- Token (FD-01) ----------
def _fernet():
    key = os.environ.get("SECRETS_ENCRYPTION_KEY", "").strip()
    if not key:
        return None
    from cryptography.fernet import Fernet
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(key.encode()).digest()))


def encryption_available() -> bool:
    return _fernet() is not None


def env_token() -> str:
    return os.environ.get("FIRST_DELIVERY_TOKEN", "").strip()


def token_of(config: dict) -> str:
    if env_token():
        return env_token()
    enc, f = config.get("token_enc"), _fernet()
    if not enc or not f:
        return ""
    try:
        return f.decrypt(enc.encode()).decode()
    except Exception:  # key changed: the saved token is unusable
        logger.error("First Delivery token cannot be decrypted (SECRETS_ENCRYPTION_KEY changed?)")
        return ""


def _hint(token: str) -> str:
    return f"…{token[-4:]}" if len(token) >= 8 else "…"


async def load_config(db) -> dict:
    doc = await db.settings.find_one({"_id": SETTINGS_ID}) or {}
    return {"enabled": False, "api_url": DEFAULT_API_URL, "fragile_default": False, "open_parcel_default": False,
            "auto_sync": True, **{k: v for k, v in doc.items() if k != "_id"}}


def public_config(config: dict) -> dict:
    """What the admin page sees: never the token itself."""
    token = token_of(config)
    source = "env" if env_token() else ("db" if config.get("token_enc") else None)
    keys = ["enabled", "api_url", "fragile_default", "open_parcel_default", "auto_sync", "last_test",
            "localities_synced_at", "localities_count", "status_synced_at", "updated_at", "updated_by"]
    return {**{k: config.get(k) for k in keys}, "carrier": CARRIER, "name": CARRIER_NAME,
            "token_set": bool(token), "token_source": source, "token_hint": _hint(token) if token else "",
            "token_unreadable": bool(config.get("token_enc")) and not env_token() and not token,
            "encryption_available": encryption_available(), "cron_configured": bool(os.environ.get("CRON_SECRET"))}


async def save_config(db, changes: dict, by: str) -> dict:
    s: dict = {k: v for k, v in changes.items() if k in ("enabled", "fragile_default", "open_parcel_default", "auto_sync")
               and v is not None}
    unset = {}
    if changes.get("api_url") is not None:
        s["api_url"] = check_api_url(changes["api_url"])
    token = changes.get("token")
    if token is not None:
        token = token.strip()
        if token:
            f = _fernet()
            if not f:
                raise CarrierError(400, "Enregistrement du token impossible : définis SECRETS_ENCRYPTION_KEY côté serveur "
                                        "(ou mets le token dans FIRST_DELIVERY_TOKEN)")
            s["token_enc"] = f.encrypt(token.encode()).decode()
            s["token_saved_at"] = now_iso()
        else:
            unset["token_enc"] = ""
    current = await load_config(db)
    if s.get("enabled") and not (token or (token is None and token_of(current))):
        raise CarrierError(400, "Configure d'abord le token First Delivery")
    s.update({"updated_at": now_iso(), "updated_by": by})
    await db.settings.update_one({"_id": SETTINGS_ID}, {"$set": s, **({"$unset": unset} if unset else {})}, upsert=True)
    return public_config(await load_config(db))


# ---------- Transport, rate limits and logs (FD-09) ----------
def requests_transport(method: str, url: str, headers: dict, body: Any, timeout) -> tuple:
    try:
        r = requests.request(method, url, headers=headers, json=body, timeout=timeout)
    except (requests.ConnectTimeout, requests.exceptions.InvalidURL) as exc:
        raise NotSentError(str(exc)) from exc
    except requests.ConnectionError as exc:
        text = str(exc)
        if any(k in text for k in ("NewConnectionError", "NameResolution", "Failed to resolve", "getaddrinfo")):
            raise NotSentError(text) from exc
        raise AmbiguousError(text) from exc
    except requests.Timeout as exc:  # read timeout: the carrier may have done it
        raise AmbiguousError(str(exc)) from exc
    try:
        data = r.json()
    except ValueError:
        data = {"raw": r.text[:2000]}
    return r.status_code, data


async def acquire_slot(db, op: str, max_wait: float = 0.0) -> None:
    """One call per RATE_LIMITS[op] seconds across all instances (compare-and-set on carrier_rate)."""
    interval = RATE_LIMITS.get(op)
    if not interval:
        return
    key, deadline = f"{CARRIER}:{op}", time.time() + max_wait
    while True:
        now = time.time()
        try:
            await db.carrier_rate.find_one_and_update({"_id": key, "next_at": {"$lte": now}},
                                                      {"$set": {"next_at": now + interval}}, upsert=True)
            return
        except DuplicateKeyError:  # someone else holds the slot
            pass
        cur = await db.carrier_rate.find_one({"_id": key})
        wait = max(0.05, (cur or {}).get("next_at", now) - now)
        if now + wait > deadline:
            secs = math.ceil(wait)
            raise CarrierError(429, f"Limite First Delivery : réessaie dans {secs} s", retryable=True, retry_after=secs)
        await asyncio.sleep(wait)


async def slot_wait(db, op: str) -> float:
    """Seconds before the next call of `op` is allowed (0 = now)."""
    if op not in RATE_LIMITS:
        return 0.0
    cur = await db.carrier_rate.find_one({"_id": f"{CARRIER}:{op}"})
    return max(0.0, (cur or {}).get("next_at", 0) - time.time())


async def write_log(db, entry: dict) -> None:
    try:
        await db.carrier_logs.insert_one({"id": str(uuid.uuid4()), "carrier": CARRIER, "at": now_iso(),
                                          "expires_at": now_dt() + timedelta(days=LOG_DAYS), **entry})
    except Exception as exc:  # logging must never break the operation
        logger.error("carrier log failed: %s", exc)


def _message(data: Any) -> str:
    if isinstance(data, dict):
        for k in ("message", "error", "raw"):
            if data.get(k):
                return str(data[k])[:300]
        errs = data.get("errors")
        if isinstance(errs, list) and errs:
            return _clip(errs[0])[:300]
    return ""


class Client:
    """Calls the carrier: token header, rate limit, log of every call, errors made readable."""

    def __init__(self, db, config: dict, transport: Optional[Callable] = None, require_enabled: bool = True):
        self.db, self.config = db, config
        self.transport = transport or requests_transport
        self.base = check_api_url(config.get("api_url") or DEFAULT_API_URL)
        self.token = token_of(config)
        if not self.token:
            raise CarrierError(503, "Token First Delivery non configuré")
        if require_enabled and not config.get("enabled"):
            raise CarrierError(503, "Le transporteur First Delivery est désactivé : coche « Activé » dans Livraisons → Configuration")

    async def call(self, op: str, method: str, path: str, body: Any = None, *, max_wait: float = 0.0,
                   order_ids: Iterable = (), shipment_ids: Iterable = ()) -> dict:
        await acquire_slot(self.db, op, max_wait)
        headers = {"Authorization": f"Bearer {self.token}", "Content-Type": "application/json", "Accept": "application/json"}
        log = {"operation": op, "method": method, "path": path, "request": _clip(body) if body is not None else None,
               "order_ids": list(order_ids), "shipment_ids": list(shipment_ids)}
        started = time.monotonic()
        status, data, err = None, None, None
        try:
            status, data = await asyncio.to_thread(self.transport, method, self.base + path, headers, body, TIMEOUT)
        except NotSentError as exc:
            err = CarrierError(502, f"First Delivery injoignable : {str(exc)[:200]}", retryable=True)
        except AmbiguousError as exc:
            err = CarrierError(504, f"Pas de réponse de First Delivery : {str(exc)[:200]}", retryable=True, ambiguous=True)
        if err is None:
            msg = _message(data)
            if status == 429:
                err = CarrierError(429, "Limite de requêtes First Delivery atteinte, réessaie plus tard", retryable=True,
                                   http_status=status, retry_after=int(RATE_LIMITS.get(op, 10)))
            elif status in (401, 403):
                err = CarrierError(502, f"Token First Delivery refusé ({status})", http_status=status)
            elif status >= 500:
                err = CarrierError(502, f"Erreur First Delivery ({status}){' : ' + msg if msg else ''}", retryable=True,
                                   ambiguous=True, http_status=status)
            elif status >= 400 or not isinstance(data, dict) or data.get("isError"):
                err = CarrierError(422, f"Refusé par First Delivery : {msg or status}", http_status=status)
        await write_log(self.db, {**log, "http_status": status, "ok": err is None,
                                  "duration_ms": int((time.monotonic() - started) * 1000),
                                  "response": _clip(data) if data is not None else None,
                                  "error": err.detail if err else None})
        if err:
            raise err
        return data


async def make_client(db, transport=None, require_enabled=True) -> Client:
    return Client(db, await load_config(db), transport, require_enabled)


async def test_connection(db, transport=None) -> dict:
    """FD-01: a real authenticated read (GET /localities) with the saved token, even if disabled."""
    config = await load_config(db)
    started = time.monotonic()
    try:
        client = Client(db, config, transport, require_enabled=False)
        body = await client.call("localities", "GET", "/localities")
        n = len(body.get("result") or [])
        result = {"ok": True, "message": f"Connexion réussie · {n} localités disponibles"}
    except CarrierError as exc:
        result = {"ok": False, "message": exc.detail}
    result.update({"at": now_iso(), "duration_ms": int((time.monotonic() - started) * 1000)})
    await db.settings.update_one({"_id": SETTINGS_ID}, {"$set": {"last_test": result}}, upsert=True)
    return result


# ---------- Localities (FD-02) ----------
def locality_view(doc: dict) -> dict:
    return {"locality_id": doc["locality_id"], "locality": doc["locality_name"], "delegation": doc["delegation_name"],
            "gouvernorat": doc["governorate_name"], "active": doc.get("active", True)}


async def sync_localities(db, client: Client) -> dict:
    body = await client.call("localities", "GET", "/localities")
    rows, stamp, ops = body.get("result") or [], now_iso(), []
    for r in rows:
        try:
            lid = int(r["locality_id"])
        except (KeyError, TypeError, ValueError):
            continue
        fields = {"locality_name": str(r.get("locality_name") or "").strip(),
                  "delegation_name": str(r.get("delegation_name") or "").strip(),
                  "governorate_name": str(r.get("governorate_name") or "").strip()}
        fields.update({"gov_key": gov_key(fields["governorate_name"]), "active": True, "synced_at": stamp,
                       "search": norm(" ".join(fields.values()))})
        ops.append(UpdateOne({"carrier": CARRIER, "locality_id": lid}, {"$set": fields}, upsert=True))
    if not ops:
        raise CarrierError(502, "First Delivery n'a renvoyé aucune localité : synchronisation annulée")
    res = await db.carrier_localities.bulk_write(ops, ordered=False)
    gone = await db.carrier_localities.update_many({"carrier": CARRIER, "synced_at": {"$ne": stamp}, "active": True},
                                                   {"$set": {"active": False}})
    count = len(ops)
    await db.settings.update_one({"_id": SETTINGS_ID}, {"$set": {"localities_synced_at": stamp, "localities_count": count}},
                                 upsert=True)
    return {"count": count, "added": res.upserted_count, "removed": gone.modified_count, "synced_at": stamp}


async def get_locality(db, locality_id: Any) -> Optional[dict]:
    if not locality_id:
        return None
    try:
        lid = int(locality_id)
    except (TypeError, ValueError):
        return None
    return await db.carrier_localities.find_one({"carrier": CARRIER, "locality_id": lid}, {"_id": 0})


async def check_locality(db, locality_id: Optional[int], gouvernorat: str) -> Optional[int]:
    """Validates the locality chosen for an address (FD-US-006): known, active, in this gouvernorat."""
    if not locality_id:
        return None
    loc = await get_locality(db, locality_id)
    if not loc or not loc.get("active", True):
        raise CarrierError(400, "Localité inconnue : choisis-la dans la liste")
    if loc.get("gov_key") != gov_key(gouvernorat):
        raise CarrierError(400, f"La localité {loc['locality_name']} n'est pas dans le gouvernorat {gouvernorat}")
    return int(loc["locality_id"])


async def list_localities(db, gouvernorat: Optional[str] = None, q: Optional[str] = None, include_inactive=False,
                          limit: int = 3000) -> list:
    flt: dict = {"carrier": CARRIER}
    if not include_inactive:
        flt["active"] = True
    if gouvernorat:
        flt["gov_key"] = gov_key(gouvernorat)
    if q and norm(q):
        flt["search"] = {"$regex": re.escape(norm(q))}
    docs = await db.carrier_localities.find(flt, {"_id": 0}).sort(
        [("governorate_name", 1), ("delegation_name", 1), ("locality_name", 1)]).to_list(limit)
    return [locality_view(d) for d in docs]


# ---------- Shipments (FD-03, FD-04) ----------
SHIPMENT_SUMMARY = ("id", "carrier", "barcode", "status", "state_code", "state_label", "print_link", "updated_at")


async def _sync_order(db, shipment: dict) -> None:
    """Keeps a short copy of the shipment on the order (lists, client tracking): never touches its status."""
    summary = {k: shipment.get(k) for k in SHIPMENT_SUMMARY}
    s: dict = {"shipment": summary}
    order = await db.orders.find_one({"id": shipment["order_id"]}, {"_id": 0, "delivery": 1})
    delivery = (order or {}).get("delivery")
    if shipment.get("barcode") and shipment["status"] == "sent" and not delivery:
        s["delivery"] = {"carrier": CARRIER_NAME, "tracking_number": shipment["barcode"], "tracking_url": "",
                         "expected_date": None, "note": "", "updated_at": now_iso()}
    elif shipment["status"] == "cancelled" and delivery and delivery.get("tracking_number") == shipment.get("barcode"):
        s["delivery"] = None
    await db.orders.update_one({"id": shipment["order_id"]}, {"$set": s})


def _event(code, label, source: str, by: str = "system", at: Optional[str] = None) -> dict:
    return {"code": code, "label": label, "at": at or now_iso(), "source": source, "by": by}


async def _claim(db, order: dict, by: str, allow_unknown: bool = True) -> tuple:
    """Takes the order's shipment slot. Returns (shipment, previous status: None = new, 'sent' = already done)."""
    now = now_iso()
    doc = {"id": str(uuid.uuid4()), "carrier": CARRIER, "order_id": order["id"], "order_number": order["number"],
           "active_order_id": order["id"], "status": "sending", "attempts": 1, "sending_since": now,
           "created_at": now, "updated_at": now, "created_by": by, "barcode": None, "state_code": None,
           "state_label": "", "history": [], "errors": [], "cancellations": []}
    try:
        await db.shipments.insert_one(dict(doc))
        return doc, None
    except DuplicateKeyError:
        pass
    cur = await db.shipments.find_one({"active_order_id": order["id"]}, {"_id": 0})
    if not cur:
        raise CarrierError(409, "Expédition en cours de modification, réessaie")
    status = cur["status"]
    if status == "sent":
        return cur, "sent"
    stale = status == "sending" and (cur.get("sending_since") or "") < (now_dt() - timedelta(seconds=STALE_SENDING_S)).isoformat()
    if status == "sending" and not stale:
        raise CarrierError(409, f"Création de l'expédition déjà en cours pour {order['number']}")
    previous = "unknown" if stale else status
    if previous == "unknown" and not allow_unknown:
        raise CarrierError(409, f"{order['number']} : résultat de l'envoi précédent inconnu, relance-la individuellement")
    claimed = await db.shipments.find_one_and_update(
        {"id": cur["id"], "status": status, "updated_at": cur["updated_at"]},
        {"$set": {"status": "sending", "sending_since": now, "updated_at": now}, "$inc": {"attempts": 1}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not claimed:
        raise CarrierError(409, f"Création de l'expédition déjà en cours pour {order['number']}")
    return claimed, previous


async def _mark_sent(db, shipment: dict, barcode: str, link: str, by: str, payload: Optional[dict] = None,
                     source: str = "create", state: tuple = (PENDING_STATE, STATES[PENDING_STATE]),
                     extra: Optional[dict] = None) -> dict:
    now = now_iso()
    code, label = state
    s = {"status": "sent", "barcode": str(barcode), "print_link": link or shipment.get("print_link"), "sent_at": now,
         "updated_at": now, "state_code": code, "state_label": label, "state_at": now,
         "synced_at": now, "last_error": None, "next_retry_at": None, "retryable": False, **(extra or {})}
    if payload is not None:
        s["payload"] = payload
    try:
        out = await db.shipments.find_one_and_update(
            {"id": shipment["id"]}, {"$set": s, "$push": {"history": _event(code, label, source, by)}},
            projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    except DuplicateKeyError:  # barcode already recorded on another shipment
        raise CarrierError(409, f"Code-barres {barcode} déjà associé à une autre expédition")
    await _sync_order(db, out)
    return out


async def _mark_failed(db, shipment: dict, exc: CarrierError, payload: Optional[dict] = None) -> dict:
    now = now_iso()
    attempts = shipment.get("attempts", 1)
    retry = exc.retryable and attempts < MAX_ATTEMPTS
    s = {"status": "unknown" if exc.ambiguous else "failed", "updated_at": now, "retryable": retry,
         "last_error": {"message": exc.detail, "at": now, "http_status": exc.http_status, "ambiguous": exc.ambiguous},
         "next_retry_at": (now_dt() + timedelta(seconds=backoff_s(attempts))).isoformat() if retry else None}
    if payload is not None:
        s["payload"] = payload
    out = await db.shipments.find_one_and_update(
        {"id": shipment["id"]},
        {"$set": s, "$push": {"errors": {"$each": [{"message": exc.detail, "at": now, "attempt": attempts}], "$slice": -20}}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    await _sync_order(db, out)
    return out


async def find_remote(client: Client, order_number: str, since_iso: str, shipment_ids=()) -> Optional[dict]:
    """Looks for a shipment already created at the carrier for this order (designation starts with its number)."""
    since = (datetime.fromisoformat(since_iso) - timedelta(days=1)).strftime("%Y-%m-%d")
    for page in range(1, 11):
        body = await client.call("filter", "POST", "/filter",
                                 {"createdAtFrom": since, "createdAtTo": today_tn(),
                                  "pagination": {"pageNumber": page, "limit": 100}},
                                 max_wait=6, shipment_ids=shipment_ids)
        result = body.get("result") or {}
        for item in result.get("Items") or []:
            designation = str((item.get("Product") or {}).get("designation") or "")
            if designation.startswith(f"{order_number} ") or designation == order_number:
                return item
        if page >= int(result.get("TotalPages") or 1):
            return None
    return None


async def _load_order(db, order_id: str) -> dict:
    order = await db.orders.find_one({"id": order_id}, {"_id": 0})
    if not order:
        raise CarrierError(404, "Commande introuvable")
    return order


async def preview(db, order_id: str, options: Optional[dict] = None) -> dict:
    order = await _load_order(db, order_id)
    locality = await get_locality(db, (order.get("customer") or {}).get("locality_id"))
    problems = order_problems(order, locality)
    payload = build_payload(order, locality, options, await load_config(db)) if not problems else None
    return {"problems": problems, "payload": payload, "locality": locality_view(locality) if locality else None}


async def create_shipment(db, client: Client, order_id: str, by: str, options: Optional[dict] = None,
                          force: bool = False) -> dict:
    """FD-03: one shipment for a confirmed order; a double click or a retry never creates a second one."""
    order = await _load_order(db, order_id)
    locality = await get_locality(db, (order.get("customer") or {}).get("locality_id"))
    problems = order_problems(order, locality)
    if problems:
        raise CarrierError(400, " · ".join(problems))
    shipment, previous = await _claim(db, order, by)
    if previous == "sent":
        return {**shipment, "already": True}
    payload = build_payload(order, locality, options, client.config)
    if previous == "unknown" and not force:
        try:
            found = await find_remote(client, order["number"], shipment["created_at"], [shipment["id"]])
        except CarrierError as exc:
            await _mark_failed(db, shipment, CarrierError(exc.status, f"Vérification impossible avant renvoi : {exc.detail}",
                                                          retryable=exc.retryable, ambiguous=True))
            raise CarrierError(exc.status, f"Envoi précédent incertain et vérification impossible : {exc.detail}",
                               retry_after=exc.retry_after)
        if found and found.get("barCode"):
            out = await _mark_sent(db, shipment, found["barCode"], "", by, payload, source="reconcile")
            code, label = state_of(found.get("state"))
            if code is not None and code != PENDING_STATE:
                out = await apply_state(db, out, code, label, "reconcile")
            return {**out, "reconciled": True}
    try:
        body = await client.call("create", "POST", "/create", payload, order_ids=[order_id], shipment_ids=[shipment["id"]])
    except CarrierError as exc:
        await _mark_failed(db, shipment, exc, payload)
        raise
    result = body.get("result") or {}
    if not result.get("barCode"):
        exc = CarrierError(502, "First Delivery n'a pas renvoyé de code-barres", retryable=True, ambiguous=True)
        await _mark_failed(db, shipment, exc, payload)
        raise exc
    return await _mark_sent(db, shipment, result["barCode"], result.get("link", ""), by, payload)


async def bulk_create(db, client: Client, order_ids: list, by: str, options: Optional[dict] = None) -> dict:
    """FD-04: up to 100 orders in one /bulk-create call; the result of each order is returned."""
    ids = list(dict.fromkeys(order_ids))
    if not ids:
        raise CarrierError(400, "Aucune commande sélectionnée")
    if len(ids) > MAX_BATCH:
        raise CarrierError(400, f"{MAX_BATCH} commandes maximum par lot")
    wait = await slot_wait(db, "bulk-create")
    if wait > 0:  # checked before taking the orders, so nothing is left half-claimed
        secs = math.ceil(wait)
        raise CarrierError(429, f"Limite First Delivery : une création en masse toutes les 10 s, réessaie dans {secs} s",
                           retryable=True, retry_after=secs)
    results: dict = {}
    batch = []  # (order, shipment, payload)
    for oid in ids:
        order = await db.orders.find_one({"id": oid}, {"_id": 0})
        if not order:
            results[oid] = {"order_id": oid, "ok": False, "error": "Commande introuvable"}
            continue
        base = {"order_id": oid, "number": order["number"]}
        locality = await get_locality(db, (order.get("customer") or {}).get("locality_id"))
        problems = order_problems(order, locality)
        if problems:
            results[oid] = {**base, "ok": False, "error": " · ".join(problems)}
            continue
        try:
            shipment, previous = await _claim(db, order, by, allow_unknown=False)
        except CarrierError as exc:
            results[oid] = {**base, "ok": False, "error": exc.detail}
            continue
        if previous == "sent":
            results[oid] = {**base, "ok": True, "already": True, "barcode": shipment.get("barcode"), "shipment_id": shipment["id"]}
            continue
        batch.append((order, shipment, build_payload(order, locality, options, client.config)))
    link = None
    if batch:
        try:
            body = await client.call("bulk-create", "POST", "/bulk-create", [p for _, _, p in batch], max_wait=12,
                                     order_ids=[o["id"] for o, _, _ in batch], shipment_ids=[s["id"] for _, s, _ in batch])
        except CarrierError as exc:
            for order, shipment, payload in batch:
                await _mark_failed(db, shipment, exc, payload)
                results[order["id"]] = {"order_id": order["id"], "number": order["number"], "ok": False, "error": exc.detail,
                                        "shipment_id": shipment["id"]}
            body = None
        if body is not None:
            result = body.get("result") or {}
            link = result.get("link")
            done = {}
            for bc in result.get("barCodes") or []:
                try:
                    done[int(bc["index"])] = str(bc["barCode"])
                except (KeyError, TypeError, ValueError):
                    continue
            errors = list(body.get("errors") or [])
            for index, (order, shipment, payload) in enumerate(batch):
                base = {"order_id": order["id"], "number": order["number"], "shipment_id": shipment["id"]}
                if index in done:
                    try:
                        await _mark_sent(db, shipment, done[index], link or "", by, payload, source="bulk-create")
                        results[order["id"]] = {**base, "ok": True, "barcode": done[index]}
                    except CarrierError as exc:
                        results[order["id"]] = {**base, "ok": False, "error": exc.detail}
                    continue
                err = next((e for e in errors if str(((e or {}).get("Produit") or {}).get("designation") or "")
                            == payload["Produit"]["designation"]), None)
                if err is None and errors:
                    err = errors.pop(0)
                elif err is not None:
                    errors.remove(err)
                msg = str(((err or {}).get("errors") or {}).get("message") or "Refusé par First Delivery")
                await _mark_failed(db, shipment, CarrierError(422, f"Refusé par First Delivery : {msg}"), payload)
                results[order["id"]] = {**base, "ok": False, "error": msg}
    ordered = [results[oid] for oid in ids if oid in results]
    return {"results": ordered, "ok": sum(1 for r in ordered if r["ok"]), "failed": sum(1 for r in ordered if not r["ok"]),
            "link": link}


async def link_barcode(db, client: Client, barcode: str, by: str, order_id: str = "", order_number: str = "") -> dict:
    """Attaches a parcel already created at the carrier (on its site, or after a failed / uncertain send) to an order.
    The barcode is checked with /etat first and gets its real state; it can belong to one order only."""
    barcode = (barcode or "").strip()
    if not BARCODE_RX.match(barcode):
        raise CarrierError(400, "Le code-barres doit contenir exactement 12 chiffres")
    flt = {"id": order_id} if order_id else {"number": (order_number or "").strip().upper()}
    order = await db.orders.find_one(flt, {"_id": 0}) if (order_id or order_number) else None
    if not order:
        raise CarrierError(404, "Commande introuvable")
    if order.get("status") == "annulee":
        raise CarrierError(409, "Commande annulée : réactive-la avant d'y associer un colis")
    taken = await db.shipments.find_one({"barcode": barcode}, {"_id": 0, "order_number": 1})
    if taken:
        raise CarrierError(409, f"Code-barres {barcode} déjà associé à la commande {taken.get('order_number')}")
    active = await db.shipments.find_one({"active_order_id": order["id"]}, {"_id": 0, "status": 1, "barcode": 1})
    if active and active["status"] == "sent":
        raise CarrierError(409, f"{order['number']} a déjà l'expédition {active['barcode']} : annule-la d'abord")
    body = await client.call("etat", "POST", "/etat", {"barCode": barcode}, max_wait=3, order_ids=[order["id"]])
    code, label = state_of((body.get("result") or {}).get("state"))
    if not label:
        raise CarrierError(404, f"Code-barres {barcode} inconnu chez First Delivery")
    shipment, previous = await _claim(db, order, by)
    if previous == "sent":  # linked concurrently
        raise CarrierError(409, f"{order['number']} a déjà l'expédition {shipment.get('barcode')}")
    try:
        out = await _mark_sent(db, shipment, barcode, "", by, source="link", state=(code, label),
                               extra={"linked": True, "linked_by": by})
    except CarrierError:
        if previous is None:
            await db.shipments.delete_one({"id": shipment["id"], "status": "sending"})
        else:
            await db.shipments.update_one({"id": shipment["id"], "status": "sending"}, {"$set": {"status": previous}})
        raise
    if code == DELETED_STATE:  # deleted at the carrier: kept for the record but frees the order
        out = await db.shipments.find_one_and_update({"id": out["id"]}, {"$set": {"status": "cancelled"}, "$unset": {"active_order_id": ""}},
                                                     projection={"_id": 0}, return_document=ReturnDocument.AFTER)
        await _sync_order(db, out)
    return out


async def retry_due(db, client: Client, limit: int = 10, budget_s: float = 40) -> dict:
    """FD-US-032: automatic retries, only for errors marked retryable, with growing delays."""
    started, done, failed = time.monotonic(), 0, 0
    due = await db.shipments.find({"status": {"$in": RETRYABLE_STATUSES}, "retryable": True,
                                   "next_retry_at": {"$lte": now_iso()}}, {"_id": 0}).sort("next_retry_at", 1).to_list(limit)
    for s in due:
        if time.monotonic() - started > budget_s:
            break
        try:
            await create_shipment(db, client, s["order_id"], "system")
            done += 1
        except CarrierError as exc:
            failed += 1
            if exc.status == 400:  # the order is no longer shippable (cancelled, address changed…)
                await db.shipments.update_one({"id": s["id"]}, {"$set": {"retryable": False, "next_retry_at": None}})
    return {"due": len(due), "sent": done, "failed": failed}


# ---------- Tracking (FD-05, FD-06) ----------
async def apply_state(db, shipment: dict, code, label: str, source: str, extra: Optional[dict] = None) -> dict:
    """Stores the carrier state; the history only gets a line when it changes."""
    now = now_iso()
    changed = (code, label) != (shipment.get("state_code"), shipment.get("state_label"))
    s = {"synced_at": now, **(extra or {})}
    update: dict = {"$set": s}
    if changed:
        s.update({"state_code": code, "state_label": label, "state_at": now, "updated_at": now})
        update["$push"] = {"history": _event(code, label, source)}
        if code == DELETED_STATE and shipment.get("status") == "sent":
            s["status"] = "cancelled"
            update["$unset"] = {"active_order_id": ""}
    flt = {"id": shipment["id"], "state_code": shipment.get("state_code"), "state_label": shipment.get("state_label")}
    out = await db.shipments.find_one_and_update(flt, update, projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if out is None:  # changed concurrently: keep the other writer's state
        return await db.shipments.find_one({"id": shipment["id"]}, {"_id": 0})
    if changed:
        await _sync_order(db, out)
    return out


async def _shipment(db, shipment_id: str) -> dict:
    s = await db.shipments.find_one({"id": shipment_id}, {"_id": 0})
    if not s:
        raise CarrierError(404, "Expédition introuvable")
    return s


async def refresh_one(db, client: Client, shipment_id: str) -> dict:
    s = await _shipment(db, shipment_id)
    if not s.get("barcode"):
        raise CarrierError(409, "Cette expédition n'a pas encore de code-barres")
    body = await client.call("etat", "POST", "/etat", {"barCode": s["barcode"]}, max_wait=3, shipment_ids=[s["id"]])
    code, label = state_of((body.get("result") or {}).get("state"))
    if not label:
        raise CarrierError(502, "État non renvoyé par First Delivery")
    return await apply_state(db, s, code, label, "etat")


def _dates(item: dict) -> dict:
    return {k: item.get(src) for k, src in (("carrier_created_at", "createdAt"), ("pickup_at", "pickupAt"),
                                            ("delivered_at", "deliveredAt")) if item.get(src)}


async def sync_statuses(db, client: Client, budget_s: float = 40, days: int = 90) -> dict:
    """FD-US-016: every open shipment through /filter (100 per page, 2 calls / 10 s)."""
    started = time.monotonic()
    since = (now_dt() - timedelta(days=days)).isoformat()
    open_ = await db.shipments.find({"status": "sent", "state_code": {"$nin": FINAL_STATES}, "created_at": {"$gte": since}},
                                    {"_id": 0}).to_list(5000)
    stats = {"open": len(open_), "seen": 0, "changed": 0, "pages": 0, "complete": True}
    if open_:
        by_barcode = {s["barcode"]: s for s in open_ if s.get("barcode")}
        date_from = (datetime.fromisoformat(min(s["created_at"] for s in open_)) - timedelta(days=1)).strftime("%Y-%m-%d")
        page = 1
        while True:
            body = await client.call("filter", "POST", "/filter", {"createdAtFrom": date_from, "createdAtTo": today_tn(),
                                                                   "pagination": {"pageNumber": page, "limit": 100}}, max_wait=6)
            stats["pages"] += 1
            result = body.get("result") or {}
            for item in result.get("Items") or []:
                s = by_barcode.get(str(item.get("barCode")))
                if not s:
                    continue
                stats["seen"] += 1
                code, label = state_of(item.get("state"))
                if label:
                    out = await apply_state(db, s, code, label, "filter", _dates(item))
                    stats["changed"] += int(out.get("state_code") != s.get("state_code") or out.get("state_label") != s.get("state_label"))
            if page >= int(result.get("TotalPages") or 1):
                break
            if time.monotonic() - started > budget_s:
                stats["complete"] = False
                break
            page += 1
    await db.settings.update_one({"_id": SETTINGS_ID}, {"$set": {"status_synced_at": now_iso(), "status_sync": stats}}, upsert=True)
    return stats


async def search_remote(db, client: Client, barcode: str = "", date_from: str = "", date_to: str = "",
                        state: Optional[int] = None, page: int = 1, limit: int = 20) -> dict:
    """FD-06: the carrier's own list (POST /filter); shipments known here are updated on the way."""
    body: dict = {"pagination": {"pageNumber": max(1, int(page)), "limit": max(1, min(100, int(limit)))}}
    if barcode:
        if not BARCODE_RX.match(barcode.strip()):
            raise CarrierError(400, "Le code-barres doit contenir exactement 12 chiffres")
        body["barCode"] = barcode.strip()
    for key, value in (("createdAtFrom", date_from), ("createdAtTo", date_to)):
        if value:
            if not DATE_RX.match(value):
                raise CarrierError(400, "Date invalide (AAAA-MM-JJ)")
            body[key] = value
    if state is not None:
        if state not in STATES:
            raise CarrierError(400, "Statut First Delivery inconnu")
        body["state"] = state
    data = await client.call("filter", "POST", "/filter", body, max_wait=6)
    result = data.get("result") or {}
    items = []
    for item in result.get("Items") or []:
        bc = str(item.get("barCode") or "")
        code, label = state_of(item.get("state"))
        local = await db.shipments.find_one({"barcode": bc}, {"_id": 0}) if bc else None
        if local and label:
            local = await apply_state(db, local, code, label, "filter", _dates(item))
        items.append({"barcode": bc, "state_code": code, "state_label": label, "created_at": item.get("createdAt"),
                      "pickup_at": item.get("pickupAt"), "delivered_at": item.get("deliveredAt"),
                      "client": item.get("Client") or {}, "product": item.get("Product") or {}, "exchange": item.get("exchange"),
                      "shipment_id": (local or {}).get("id"), "order_id": (local or {}).get("order_id"),
                      "order_number": (local or {}).get("order_number")})
    return {"items": items, "page": result.get("CurrentPage", page), "pages": result.get("TotalPages", 1),
            "total": result.get("TotalCount", len(items)), "limit": result.get("PageSize", limit)}


# ---------- Cancellation (FD-07) ----------
async def _shipments(db, ids: list) -> list:
    ids = list(dict.fromkeys(ids))
    if not ids:
        raise CarrierError(400, "Aucune expédition sélectionnée")
    if len(ids) > MAX_BATCH:
        raise CarrierError(400, f"{MAX_BATCH} expéditions maximum par demande")
    found = {s["id"]: s for s in await db.shipments.find({"id": {"$in": ids}}, {"_id": 0}).to_list(MAX_BATCH)}
    return [found.get(i) or {"id": i, "missing": True} for i in ids]


async def cancel_shipments(db, client: Client, shipment_ids: list, by: str, reason: str = "") -> dict:
    """Only shipments still « En attente » at the carrier; the WMARKET order itself is never changed."""
    results, eligible = [], []
    for s in await _shipments(db, shipment_ids):
        base = {"shipment_id": s["id"], "number": s.get("order_number"), "barcode": s.get("barcode")}
        if s.get("missing"):
            results.append({**base, "ok": False, "error": "Expédition introuvable"})
        elif s.get("status") != "sent" or not s.get("barcode"):
            results.append({**base, "ok": False, "error": "Expédition non envoyée ou déjà annulée"})
        elif s.get("state_code") != PENDING_STATE:
            results.append({**base, "ok": False, "error": f"Annulation refusée : statut « {s.get('state_label') or 'inconnu'} » "
                                                          f"(seules les expéditions « En attente » peuvent être annulées)"})
        else:
            eligible.append(s)
    if eligible:
        body = await client.call("cancel", "PUT", "/bulk-cancellation", {"barCodes": [s["barcode"] for s in eligible]},
                                 shipment_ids=[s["id"] for s in eligible])
        processed = {str(b) for b in (body.get("result") or [])}
        for s in eligible:
            now = now_iso()
            entry = {"at": now, "by": by, "reason": reason.strip()[:300]}
            base = {"shipment_id": s["id"], "number": s.get("order_number"), "barcode": s["barcode"]}
            if s["barcode"] in processed:
                out = await db.shipments.find_one_and_update(
                    {"id": s["id"], "status": "sent"},
                    {"$set": {"status": "cancelled", "cancelled_at": now, "updated_at": now, "state_code": DELETED_STATE,
                              "state_label": STATES[DELETED_STATE], "state_at": now},
                     "$unset": {"active_order_id": ""},
                     "$push": {"history": _event(DELETED_STATE, STATES[DELETED_STATE], "cancel", by),
                               "cancellations": {**entry, "ok": True}}},
                    projection={"_id": 0}, return_document=ReturnDocument.AFTER)
                if out:
                    await _sync_order(db, out)
                results.append({**base, "ok": True})
            else:
                await db.shipments.update_one({"id": s["id"]}, {"$push": {"cancellations": {**entry, "ok": False,
                                                                                             "message": "Non traitée par First Delivery"}}})
                results.append({**base, "ok": False, "error": "Non annulée par First Delivery (statut changé ?)"})
    rank = {sid: i for i, sid in enumerate(dict.fromkeys(shipment_ids))}
    results.sort(key=lambda r: rank.get(r["shipment_id"], 0))  # same order as the selection
    return {"results": results, "ok": sum(1 for r in results if r["ok"]), "failed": sum(1 for r in results if not r["ok"])}


# ---------- Pickups (FD-08) ----------
async def create_pickup(db, client: Client, shipment_ids: list, by: str) -> dict:
    shipments = await _shipments(db, shipment_ids)
    problems = []
    for s in shipments:
        name = s.get("order_number") or s["id"]
        if s.get("missing"):
            problems.append(f"{name} : introuvable")
        elif s.get("status") != "sent" or not BARCODE_RX.match(str(s.get("barcode") or "")):
            problems.append(f"{name} : pas de code-barres valide")
        elif s.get("pickup_id") or s.get("pickup_claim"):
            problems.append(f"{name} : déjà dans un enlèvement")
        elif s.get("state_code") != PENDING_STATE:
            problems.append(f"{name} : statut « {s.get('state_label')} », seules les expéditions « En attente » sont enlevées")
    if problems:
        raise CarrierError(400, " · ".join(problems))
    claim, claimed = str(uuid.uuid4()), []
    for s in shipments:  # compare-and-set: a double click cannot put a parcel in two pickups
        ok = await db.shipments.find_one_and_update({"id": s["id"], "pickup_claim": None, "pickup_id": None},
                                                    {"$set": {"pickup_claim": claim}}, projection={"_id": 0, "id": 1})
        if not ok:
            for sid in claimed:
                await db.shipments.update_one({"id": sid, "pickup_claim": claim}, {"$set": {"pickup_claim": None}})
            raise CarrierError(409, f"{s.get('order_number')} est déjà en cours d'enlèvement")
        claimed.append(s["id"])
    try:
        body = await client.call("pickup", "POST", "/pickup", {"barCodes": [s["barcode"] for s in shipments]},
                                 shipment_ids=claimed)
        result = body.get("result") or {}
        pickup_id = str(result.get("pickup") or "")
        if not pickup_id:
            raise CarrierError(502, "First Delivery n'a pas renvoyé de numéro d'enlèvement", retryable=True)
    except CarrierError:
        for sid in claimed:
            await db.shipments.update_one({"id": sid, "pickup_claim": claim}, {"$set": {"pickup_claim": None}})
        raise
    now = now_iso()
    pickup = {"id": claim, "carrier": CARRIER, "pickup_id": pickup_id, "link": result.get("link") or "",
              "barcodes": [s["barcode"] for s in shipments], "shipment_ids": claimed,
              "order_numbers": [s.get("order_number") for s in shipments], "count": len(shipments),
              "created_at": now, "created_by": by, "prints": []}
    await db.pickups.insert_one(dict(pickup))
    for sid in claimed:
        await db.shipments.update_one({"id": sid}, {"$set": {"pickup_id": pickup_id, "pickup_requested_at": now, "updated_at": now}})
    return pickup


async def print_pickup(db, client: Client, pickup_id: str, by: str) -> dict:
    if not PICKUP_ID_RX.match(pickup_id or ""):
        raise CarrierError(400, "Numéro d'enlèvement invalide")
    pickup = await db.pickups.find_one({"pickup_id": pickup_id}, {"_id": 0})
    if not pickup:
        raise CarrierError(404, "Enlèvement introuvable")
    body = await client.call("print", "POST", f"/request-print/{pickup_id}", None, shipment_ids=pickup["shipment_ids"])
    link = str((body.get("result") or {}).get("link") or "")
    if not link.startswith("http"):
        raise CarrierError(502, "First Delivery n'a pas renvoyé de lien d'impression")
    await db.pickups.update_one({"pickup_id": pickup_id}, {"$set": {"link": link},
                                                            "$push": {"prints": {"at": now_iso(), "by": by}}})
    return {"pickup_id": pickup_id, "link": link}


# ---------- Scheduled job ----------
async def run_scheduled(db, transport=None, budget_s: float = 50) -> dict:
    """Cron: localities once a week, carrier states, then the retries that are due."""
    config = await load_config(db)
    if not config.get("enabled") or not token_of(config):
        return {"skipped": "First Delivery désactivé ou sans token"}
    client = Client(db, config, transport)
    started, out = time.monotonic(), {}
    week_ago = (now_dt() - timedelta(days=7)).isoformat()
    for name, needed, job in (
        ("localities", (config.get("localities_synced_at") or "") < week_ago, lambda: sync_localities(db, client)),
        ("statuses", config.get("auto_sync", True), lambda: sync_statuses(db, client, budget_s=budget_s * 0.6)),
        ("retries", True, lambda: retry_due(db, client, budget_s=max(5.0, budget_s - (time.monotonic() - started)))),
    ):
        if not needed:
            continue
        try:
            out[name] = await job()
        except CarrierError as exc:
            out[name] = {"error": exc.detail}
    return out
