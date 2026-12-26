"""WhatsApp conversations: what the clients write to the shop's number, and the shop's answers (Admin > WhatsApp).

Meta calls POST /api/whatsapp/webhook for each incoming message and each delivery status. It retries for days when the
answer is not a 200 and may send the same event twice, so every write here can safely run again.

Collections:
    wa_contacts   one per client. `id` is the phone number, or Meta's user id (BSUID) when a client with a WhatsApp
                  username hides the number; `unread`, `last_inbound_at` (opens the 24-hour reply window)…
    wa_messages   one per message, `id` is Meta's message id. A status that arrives before its message is stored
                  leaves a stub without `contact_id`, removed after a week (TTL) if the message never comes.
                  A template that could not leave has an id « local:… », and `retry` while another try is planned.
    wa_events     one per webhook call, kept 30 days; the content is only kept when its processing failed.

Coexistence (the number also works in the WhatsApp Business app): messages sent from the phone arrive as « echoes », and
the chats from before the connection as « history ».
"""
import asyncio
import hashlib
import json
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from pymongo import DESCENDING, ReturnDocument, UpdateOne
from pymongo.errors import DuplicateKeyError

try:
    from backend import wa_commands, whatsapp
except ModuleNotFoundError:
    import wa_commands
    import whatsapp

WINDOW = timedelta(hours=24)  # Meta: free text only within 24 hours of the client's last message
STATUS_RANK = {"sent": 1, "delivered": 2, "read": 3, "played": 4, "failed": 5}
MEDIA = {"image": "Photo", "video": "Vidéo", "audio": "Message vocal", "document": "Document", "sticker": "Autocollant"}
THREAD_MAX = 200
LIST_MAX = 200
PAGE = 50
RETRY_MINUTES = (1, 5, 30, 120)  # wait before each new try
RETRY_MAX_AGE = timedelta(hours=48)
EVENT_DAYS = 30
FROM_PHONE = "téléphone"  # `by` of a message sent from the WhatsApp Business app
SETTINGS = {"command_phones": [], "retention_days": None}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _at(timestamp) -> str:
    """Meta's unix seconds (a string) as an ISO date; never in the future."""
    try:
        at = datetime.fromtimestamp(int(timestamp), timezone.utc)
    except (TypeError, ValueError, OverflowError, OSError):
        return _now().isoformat()
    return min(at, _now()).isoformat()


# ---------- Reading Meta's events ----------
def _text(value) -> str:
    return str(value or "")[:4096]


def parse_message(m: dict) -> dict:
    """The part of an incoming message the shop needs: {type, text, media?}."""
    kind = str(m.get("type") or "unknown")
    body = m.get(kind) if isinstance(m.get(kind), dict) else {}
    if kind == "text":
        return {"type": "text", "text": _text(body.get("body"))}
    if kind in MEDIA:
        return {"type": kind, "text": _text(body.get("caption")),
                "media": {"id": str(body.get("id") or ""), "mime": str(body.get("mime_type") or "").split(";")[0].strip().lower(),
                          "name": str(body.get("filename") or "")[:200]}}
    if kind == "button":
        return {"type": "text", "text": _text(body.get("text"))}
    if kind == "interactive":
        reply = body.get(str(body.get("type"))) or {}
        return {"type": "text", "text": _text(reply.get("title") if isinstance(reply, dict) else "")}
    if kind == "reaction":
        return {"type": "text", "text": f"Réaction : {body.get('emoji')}" if body.get("emoji") else "Réaction retirée"}
    if kind == "location":
        place = " · ".join(str(body[k]) for k in ("name", "address") if body.get(k))
        link = f"https://www.google.com/maps?q={body.get('latitude')},{body.get('longitude')}"
        return {"type": "text", "text": _text(f"Position : {place + ' ' if place else ''}{link}")}
    if kind == "contacts":
        cards = m.get("contacts") if isinstance(m.get("contacts"), list) else []
        return {"type": "text", "text": _text("Contact : " + ", ".join(
            " ".join([str((c.get("name") or {}).get("formatted_name") or ""),
                      *(str(p.get("phone") or "") for p in c.get("phones") or [])]).strip() for c in cards))}
    if kind == "media_placeholder":
        return {"type": "text", "text": "Fichier échangé avant la connexion : à voir sur le téléphone"}
    return {"type": "unknown", "text": "Message d'un type non pris en charge : ouvre-le avec le client"}


def summary(message: dict) -> str:
    """One line for the conversation list and the e-mail alert."""
    label = MEDIA.get(message["type"], "")
    return " : ".join(p for p in (label, " ".join(message.get("text", "").split())) if p)[:140]


# ---------- Settings and health ----------
async def settings(db) -> dict:
    doc = await db.settings.find_one({"_id": "whatsapp"}) or {}
    return {**SETTINGS, **{k: doc[k] for k in SETTINGS if k in doc}}


async def note_health(db, error: str) -> None:
    """Remembers that Meta refuses the token, until a message goes through again."""
    if error == whatsapp.ERRORS[190]:
        await db.settings.update_one({"_id": "whatsapp"}, {"$set": {"token_error_at": _now().isoformat()}}, upsert=True)
    elif not error:
        await db.settings.update_one({"_id": "whatsapp", "token_error_at": {"$exists": True}}, {"$unset": {"token_error_at": ""}})


# ---------- Contacts ----------
async def _resolve(db, phone: str, user_id: str) -> Optional[dict]:
    """The client's contact. A client first seen without a phone number may turn out to be a number the shop already
    wrote to: the two conversations then become one."""
    by_user = await db.wa_contacts.find_one({"user_id": user_id}, {"_id": 0}) if user_id else None
    by_phone = await db.wa_contacts.find_one({"phone": phone}, {"_id": 0}) if phone else None
    if not (by_user and by_phone) or by_user["id"] == by_phone["id"]:
        return by_user or by_phone
    await db.wa_messages.update_many({"contact_id": by_user["id"]}, {"$set": {"contact_id": by_phone["id"]}})
    await db.wa_contacts.delete_one({"id": by_user["id"]})
    latest = {k: by_user[k] for k in ("last_inbound_at", "last_at") if by_user.get(k)}
    await db.wa_contacts.update_one({"id": by_phone["id"]}, {
        "$set": {"user_id": user_id}, "$inc": {"unread": by_user.get("unread", 0)}, **({"$max": latest} if latest else {})})
    return await db.wa_contacts.find_one({"id": by_phone["id"]}, {"_id": 0})


async def _touch(db, phone: str, user_id: str, fields: dict, at: str, line: str, direction: str, unread: int = 0,
                 opens_window: bool = True) -> dict:
    """Creates or updates the client's conversation with its newest message."""
    for attempt in range(2):
        known = await _resolve(db, phone, user_id)
        cid = known["id"] if known else phone or user_id
        values = {k: v for k, v in {"phone": phone, "user_id": user_id, **fields}.items() if v}
        update = {"$set": values, "$setOnInsert": {"created_at": _now().isoformat()}, "$inc": {"unread": unread}}
        if direction == "in" and opens_window:
            update["$max"] = {"last_inbound_at": at}
        try:
            contact = await db.wa_contacts.find_one_and_update({"id": cid}, update, upsert=True, projection={"_id": 0},
                                                               return_document=ReturnDocument.AFTER)
            break
        except DuplicateKeyError:  # two first messages at the same time: the other one created the contact
            if attempt:
                raise
    # A late event must not replace a newer line
    await db.wa_contacts.update_one({"id": cid, "last_at": {"$not": {"$gt": at}}},
                                    {"$set": {"last_at": at, "last_text": line, "last_direction": direction}})
    return contact


# ---------- Events ----------
async def _receive(db, m: dict, profiles: dict, staff: list) -> dict:
    """Stores one incoming message. Returns {} or what is left to do, once per message:
    alert: the contact, for a first unread message; command / denied: an order command, from a number allowed or not."""
    mid, phone, user_id = m.get("id"), whatsapp.phone_e164(m.get("from")), str(m.get("from_user_id") or "")
    if not mid or not (phone or user_id):
        return {}
    message, at = parse_message(m), _at(m.get("timestamp"))
    known = await _resolve(db, phone, user_id)
    parsed = wa_commands.parse(message["text"]) if message["type"] == "text" else None
    allowed = bool(parsed) and phone in staff
    if not allowed and (order := await _mentioned_order(db, phone, message["text"])):
        message.update(order_id=order["id"], order_number=order["number"])
    new = True
    try:
        await db.wa_messages.insert_one({"id": mid, "contact_id": known["id"] if known else phone or user_id,
                                         "direction": "in", "at": at, **message})
    except DuplicateKeyError:  # sent again by Meta: only make sure the contact exists
        new = False
    contact = await _touch(db, phone, user_id, {"profile": profiles.get(user_id) or profiles.get(phone) or ""}, at,
                           summary(message), "in", unread=int(new and not allowed))
    if not new:
        return {}
    todo = {}
    if parsed and (allowed or parsed[1]):
        todo["command" if allowed else "denied"] = {"id": mid, "phone": phone, "action": parsed[0], "number": parsed[1], "contact": contact}
    if not allowed and contact.get("unread") == 1:
        todo["alert"] = {**contact, "last_text": summary(message)}
    return todo


async def _mentioned_order(db, phone: str, text: str) -> Optional[dict]:
    """The order whose number the client wrote, if it is theirs."""
    numbers = {f"WM-{n}" for n in re.findall(r"\bWM[\s-]*(\d{3,10})\b", text, re.I)}
    return next((o for o in await client_orders(db, phone) if o["number"] in numbers), None) if numbers else None


async def _echo(db, m: dict) -> None:
    """A message the shop sent from its phone: it also means the conversation was read there."""
    mid, phone, user_id = m.get("id"), whatsapp.phone_e164(m.get("to")), str(m.get("to_user_id") or "")
    if not mid or not (phone or user_id):
        return
    message, at = parse_message(m), _at(m.get("timestamp"))
    contact = await _touch(db, phone, user_id, {}, at, summary(message), "out")
    try:
        await db.wa_messages.update_one({"id": mid, "contact_id": {"$exists": False}}, {
            "$set": {"contact_id": contact["id"], "direction": "out", "at": at, "by": FROM_PHONE, **message},
            "$unset": {"expires_at": ""}}, upsert=True)
    except DuplicateKeyError:  # sent again by Meta
        return
    await db.wa_contacts.update_one({"id": contact["id"], "last_inbound_at": {"$not": {"$gt": at}}}, {"$set": {"unread": 0}})


async def _history(db, value: dict) -> None:
    """The chats from before the connection: no alert, no command, and they do not open the 24-hour window."""
    ours = whatsapp.phone_e164((value.get("metadata") or {}).get("display_phone_number"))
    for chunk in value.get("history") or []:
        for t in chunk.get("threads") or []:
            who = t.get("context") or {}
            phone, user_id = whatsapp.phone_e164(who.get("wa_id") or t.get("id")), str(who.get("user_id") or "")
            found = []
            for m in t.get("messages") or []:
                if m.get("id"):
                    out = whatsapp.phone_e164(m.get("from")) == ours
                    state = str((m.get("history_context") or {}).get("status") or "").lower()
                    found.append({"id": m["id"], "direction": "out" if out else "in", "at": _at(m.get("timestamp")), "history": True,
                                  **parse_message(m), **({"by": FROM_PHONE} if out else {}),
                                  **({"status": state, "status_rank": STATUS_RANK[state]} if out and state in STATUS_RANK else {})})
            if not found or not (phone or user_id):
                continue
            last = max(found, key=lambda d: d["at"])
            contact = await _touch(db, phone, user_id, {}, last["at"], summary(last), last["direction"], opens_window=False)
            await db.wa_messages.bulk_write([UpdateOne({"id": d["id"]}, {"$setOnInsert": {**d, "contact_id": contact["id"]}}, upsert=True)
                                             for d in found], ordered=False)


async def _phone_contacts(db, value: dict) -> None:
    """Names of the phone's address book, only for people the shop already talks to (the others are not its clients)."""
    for entry in value.get("state_sync") or []:
        c = entry.get("contact") or {}
        phone, name = whatsapp.phone_e164(c.get("phone_number")), str(c.get("full_name") or "")[:100]
        if entry.get("action") == "add" and phone and name:
            await db.wa_contacts.update_one({"phone": phone, "name": {"$in": [None, ""]}}, {"$set": {"name": name}})


async def _status(db, s: dict) -> None:
    rank = STATUS_RANK.get(s.get("status"))
    if not rank or not s.get("id"):
        return
    values = {"status": s["status"], "status_rank": rank}
    if s["status"] == "failed":
        err = next((e for e in s.get("errors") or [] if isinstance(e, dict)), {})
        values["error"] = whatsapp.error_text(err)
    try:
        # Statuses come in any order: never go back. No match and the id exists = an older status, refused by the unique index
        await db.wa_messages.update_one({"id": s["id"], "status_rank": {"$not": {"$gte": rank}}},
                                        {"$set": values, "$setOnInsert": {"expires_at": _now() + timedelta(days=7)}}, upsert=True)
    except DuplicateKeyError:
        pass


async def handle(db, payload: dict) -> dict:
    """Stores the events of one webhook call. Returns what is left to do: {alert: [...], command: [...], denied: [...]}."""
    todo = {"alert": [], "command": [], "denied": []}
    staff = (await settings(db))["command_phones"]
    for entry in payload.get("entry") or []:
        for change in entry.get("changes") or []:
            value = change.get("value") or {}
            field = change.get("field")
            if not whatsapp.is_our_number((value.get("metadata") or {}).get("phone_number_id")):
                continue
            if field == "smb_message_echoes":
                for m in value.get("message_echoes") or []:
                    await _echo(db, m)
            elif field == "history":
                await _history(db, value)
            elif field == "smb_app_state_sync":
                await _phone_contacts(db, value)
            if field != "messages":
                continue
            profiles = {}
            for c in value.get("contacts") or []:
                name = str((c.get("profile") or {}).get("name") or "")[:100]
                profiles.update({k: name for k in (c.get("user_id"), whatsapp.phone_e164(c.get("wa_id"))) if k})
            for m in value.get("messages") or []:
                for kind, item in (await _receive(db, m, profiles, staff)).items():
                    todo[kind].append(item)
            for s in value.get("statuses") or []:
                await _status(db, s)
    return todo


async def begin_event(db, body: bytes, payload: dict) -> str:
    """Journal of the webhook calls. Returns its key, or "" when this very call was already processed."""
    key = hashlib.sha256(body).hexdigest()
    fields = sorted({str(c.get("field")) for e in payload.get("entry") or [] for c in e.get("changes") or []})
    doc = await db.wa_events.find_one_and_update(
        {"key": key}, {"$inc": {"received": 1}, "$setOnInsert": {
            "fields": fields, "received_at": _now().isoformat(), "processed": False, "expires_at": _now() + timedelta(days=EVENT_DAYS)}},
        upsert=True, return_document=ReturnDocument.AFTER)
    return "" if doc["processed"] else key


async def end_event(db, key: str, payload: dict, error: str = "") -> None:
    done = {"processed": not error, "processed_at": _now().isoformat()}
    await db.wa_events.update_one({"key": key}, {"$set": {**done, "error": error, "payload": json.dumps(payload)[:100_000]}} if error
                                  else {"$set": done, "$unset": {"error": "", "payload": ""}})


# ---------- Sending ----------
async def record_sent(db, contact: dict, message_id: str, text: str, by: str, name: str = "", shop: bool = False, **extra) -> dict:
    """Keeps a message the shop sent (an answer, or an order update sent by notify.py). `shop`: an alert to the shop's
    own phone, which is not a conversation. `extra`: order_id, order_number, or the state of a message that did not leave."""
    at, cid = _now().isoformat(), contact.get("phone", "")
    if not shop:
        cid = (await _touch(db, cid, contact.get("user_id", ""), {"name": name[:100]}, at, summary({"type": "text", "text": text}), "out"))["id"]
    message = {"contact_id": cid, "direction": "out", "at": at, "type": "text", "text": text, "by": by,
               **({"shop": True} if shop else {}), **{k: v for k, v in extra.items() if v}}
    await db.wa_messages.update_one({"id": message_id}, {"$set": message, "$unset": {"expires_at": ""}}, upsert=True)
    # Unless Meta already said more
    await db.wa_messages.update_one({"id": message_id, "status": {"$exists": False}}, {"$set": {"status": "sent", "status_rank": 1}})
    return await db.wa_messages.find_one({"id": message_id}, {"_id": 0, "status_rank": 0})


async def record_result(db, r: dict, log: dict) -> bool:
    """Keeps the outcome of a template sent by notify.py. Returns True when another try is planned."""
    phone = whatsapp.phone_e164(r.get("to"))
    order = {"order_id": log.get("order_id"), "order_number": log.get("order_number")}
    if r["ok"]:
        await record_sent(db, {"phone": phone}, r.get("message_id") or f"local:{uuid.uuid4()}", log["text"], "système", log["name"],
                          log["shop"], about=log["about"], **order)
    elif phone and whatsapp.enabled():
        again = bool(r.get("retry"))
        retry = {k: log[k] for k in ("template", "params", "name", "shop", "order_status")}
        await record_sent(db, {"phone": phone}, f"local:{uuid.uuid4()}", log["text"], "système", log["name"], log["shop"], about=log["about"], **order,
                          status="pending" if again else "failed", error=r["error"],
                          retry={**retry, "attempts": 1, "next_at": _in(RETRY_MINUTES[0])} if again else None)
        return again
    return False


def _in(minutes: int) -> str:
    return (_now() + timedelta(minutes=minutes)).isoformat()


async def retry_due(db, limit: int = 5) -> int:
    """Sends again the messages Meta could not take. There is no permanent worker on Vercel: this runs when a webhook
    arrives, when the back-office is open, and once a day (cron). Returns how many left."""
    sent = 0
    for _ in range(limit):
        now = _now()
        m = await db.wa_messages.find_one_and_update(  # taken for 5 minutes: two calls never send the same message
            {"status": "pending", "retry.next_at": {"$lte": now.isoformat()}},
            {"$inc": {"retry.attempts": 1}, "$set": {"retry.next_at": _in(5)}}, return_document=ReturnDocument.AFTER)
        if not m:
            break
        job, stop = m["retry"], ""
        if job["order_status"]:
            order = await db.orders.find_one({"id": m.get("order_id")}, {"_id": 0, "status": 1})
            if not order or (order["status"] != job["order_status"] and job["order_status"] != "modifiee"):
                stop = "Abandonné : la commande a changé entre-temps"
        if not stop and now - datetime.fromisoformat(m["at"]) > RETRY_MAX_AGE:
            stop = f"Abandonné après 48 h : {m['error']}"
        if not stop:
            r = await asyncio.to_thread(whatsapp.send_template, m["contact_id"], job["template"], job["params"])
            await note_health(db, r.get("error", ""))
            if r["ok"]:
                await record_sent(db, {"phone": m["contact_id"]}, r.get("message_id") or f"local:{uuid.uuid4()}", m["text"], "système",
                                  job["name"], job["shop"], about=m.get("about"), order_id=m.get("order_id"), order_number=m.get("order_number"))
                await db.wa_messages.delete_one({"id": m["id"]})
                if m.get("order_id"):
                    await db.orders.update_one({"id": m["order_id"]}, {"$push": {"notifications": {
                        "channel": "whatsapp", "to": m["contact_id"], "ok": True, "message_id": r.get("message_id"), "at": now.isoformat()}}})
                sent += 1
                continue
            if r.get("retry") and job["attempts"] <= len(RETRY_MINUTES):
                await db.wa_messages.update_one({"id": m["id"]}, {"$set": {"error": r["error"], "retry.next_at": _in(RETRY_MINUTES[job["attempts"] - 1])}})
                continue
            stop = r["error"]
        await db.wa_messages.update_one({"id": m["id"]}, {"$set": {"status": "failed", "error": stop}, "$unset": {"retry": ""}})
    return sent


def open_until(contact: Optional[dict]) -> Optional[str]:
    """End of the reply window, or None when only an approved template can be sent."""
    last = (contact or {}).get("last_inbound_at")
    end = datetime.fromisoformat(last) + WINDOW if last else None
    return end.isoformat() if end and end > _now() else None


# ---------- Back-office ----------
async def conversation(db, key: str) -> Optional[dict]:
    """The contact behind a conversation id or a phone number; a new, unsaved one for a phone never written to."""
    phone = whatsapp.phone_e164(key) if re.fullmatch(r"[\d\s+().-]+", key) else ""
    contact = await db.wa_contacts.find_one({"id": key}, {"_id": 0}) or await _resolve(db, phone, "")
    return contact or ({"id": phone, "phone": phone, "unread": 0} if phone else None)


async def conversations(db, q: str = "") -> list[dict]:
    query: dict = {}
    if q := q.strip():
        rx = {"$regex": re.escape(q), "$options": "i"}
        query["$or"] = [{"name": rx}, {"profile": rx}]
        if digits := re.sub(r"\D", "", q):
            query["$or"].append({"phone": {"$regex": digits}})
    return await db.wa_contacts.find(query, {"_id": 0}).sort([("last_at", DESCENDING)]).to_list(LIST_MAX)


async def thread(db, contact_id: str) -> list[dict]:
    """The latest messages, oldest first."""
    found = await db.wa_messages.find({"contact_id": contact_id}, {"_id": 0, "status_rank": 0}).sort(
        [("at", DESCENDING), ("_id", DESCENDING)]).to_list(THREAD_MAX)  # Meta dates messages to the second: then by arrival
    return found[::-1]


async def client_orders(db, phone: str) -> list[dict]:
    """The latest orders with this phone, however it was typed (spaces, +216…)."""
    if not phone:
        return []
    local = phone[3:] if phone.startswith("216") else phone
    fields = {"_id": 0, "id": 1, "number": 1, "status": 1, "total": 1, "created_at": 1, "customer.full_name": 1, "whatsapp_consent": 1}
    found = await db.orders.find({"customer.phone": {"$regex": r"\D*".join(local) + r"\D*$"}}, fields).sort([("created_at", DESCENDING)]).to_list(5)
    return [{**{k: v for k, v in o.items() if k != "customer"}, "client": (o.get("customer") or {}).get("full_name", "")} for o in found]


async def history(db, *, direction: str = "", status: str = "", q: str = "", order: str = "", date_from: str = "", date_to: str = "",
                  page: int = 1) -> dict:
    """Every message, newest first, with filters."""
    f: dict = {"contact_id": {"$exists": True}}
    if direction:
        f["direction"] = direction
    if status:
        f["status"] = status
    if order.strip():
        f["order_number"] = {"$regex": re.escape(order.strip()), "$options": "i"}
    if date_from or date_to:
        f["at"] = {**({"$gte": date_from} if date_from else {}), **({"$lte": date_to + "T23:59:59.999999+00:00"} if date_to else {})}
    if q := q.strip():
        rx = {"$regex": re.escape(q), "$options": "i"}
        people = await db.wa_contacts.find({"$or": [{"name": rx}, {"profile": rx}]}, {"_id": 0, "id": 1}).to_list(LIST_MAX)
        f["$or"] = [{"text": rx}, {"contact_id": {"$in": [c["id"] for c in people]}}]
        if len(digits := re.sub(r"\D", "", q)) >= 4:
            f["$or"].append({"contact_id": {"$regex": digits}})
    total = await db.wa_messages.count_documents(f)
    items = await db.wa_messages.find(f, {"_id": 0, "status_rank": 0, "retry": 0, "expires_at": 0}).sort(
        [("at", DESCENDING), ("_id", DESCENDING)]).skip((page - 1) * PAGE).to_list(PAGE)
    names = {c["id"]: c.get("name") or c.get("profile") or "" async for c in db.wa_contacts.find(
        {"id": {"$in": list({m["contact_id"] for m in items})}}, {"_id": 0, "id": 1, "name": 1, "profile": 1})}
    for m in items:
        m["contact_name"] = "Boutique" if m.get("shop") else names.get(m["contact_id"], "")
    return {"items": items, "total": total, "page": page, "pages": max(1, -(-total // PAGE))}


async def stats(db, days: int) -> dict:
    """Volumes of the period. The delivery rate leaves out what was sent from the phone: Meta may not report on it."""
    since = {"contact_id": {"$exists": True}, "history": {"$ne": True}, "at": {"$gte": (_now() - timedelta(days=days)).isoformat()}}
    n = {"in": 0, "phone": 0, **{s: 0 for s in ("pending", "sent", "delivered", "read", "failed")}}
    async for g in db.wa_messages.aggregate([{"$match": since}, {"$group": {
            "_id": {"d": "$direction", "s": "$status", "phone": {"$eq": ["$by", FROM_PHONE]}}, "n": {"$sum": 1}}}]):
        k = g["_id"]
        key = "in" if k["d"] == "in" else "phone" if k["phone"] else {"played": "read", None: "sent"}.get(k.get("s"), k.get("s"))
        n[key] += g["n"]
    reached, left = n["delivered"] + n["read"], n["sent"] + n["delivered"] + n["read"] + n["failed"]
    errors = [{"error": g["_id"], "count": g["n"]} async for g in db.wa_messages.aggregate([
        {"$match": {**since, "status": "failed"}}, {"$group": {"_id": "$error", "n": {"$sum": 1}}}, {"$sort": {"n": -1}}, {"$limit": 10}])]
    return {"days": days, "received": n["in"], "sent": left - n["failed"], "sent_from_phone": n["phone"], "delivered": reached, "read": n["read"],
            "failed": n["failed"], "pending": n["pending"], "delivery_rate": round(100 * reached / left, 1) if left else None,
            "active_conversations": len(await db.wa_messages.distinct("contact_id", {**since, "direction": "in"})), "errors": errors}


async def health(db) -> dict:
    doc = await db.settings.find_one({"_id": "whatsapp"}) or {}
    day = (_now() - timedelta(days=1)).isoformat()
    return {"webhook_last_at": doc.get("webhook_last_at"), "token_error_at": doc.get("token_error_at"),
            "webhook_errors_24h": await db.wa_events.count_documents({"processed": False, "received_at": {"$gte": day}}),
            "pending": await db.wa_messages.count_documents({"status": "pending"})}


async def forget(db, contact_id: str) -> int:
    """Deletes a conversation for good (a client may ask for it). The orders are not touched."""
    deleted = (await db.wa_messages.delete_many({"$or": [{"contact_id": contact_id}, {"about": contact_id}]})).deleted_count
    await db.wa_contacts.delete_one({"id": contact_id})
    return deleted


async def purge(db) -> int:
    """Applies the retention period chosen in the settings; none chosen = everything is kept."""
    days = (await settings(db))["retention_days"]
    if not days:
        return 0
    limit = {"$lt": (_now() - timedelta(days=days)).isoformat()}
    await db.wa_contacts.delete_many({"last_at": limit})
    return (await db.wa_messages.delete_many({"at": limit})).deleted_count
