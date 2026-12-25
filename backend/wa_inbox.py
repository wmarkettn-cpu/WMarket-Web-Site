"""WhatsApp conversations: what the clients write to the shop's number, and the shop's answers (Admin > Messages).

Meta calls POST /api/whatsapp/webhook for each incoming message and each delivery status. It retries for days when the
answer is not a 200 and may send the same event twice, so every write here can safely run again.

Collections:
    wa_contacts   one per client. `id` is the phone number, or Meta's user id (BSUID) when a client with a WhatsApp
                  username hides the number; `unread`, `last_inbound_at` (opens the 24-hour reply window)…
    wa_messages   one per message, `id` is Meta's message id. A status that arrives before its message is stored
                  leaves a stub without `contact_id`, removed after a week (TTL) if the message never comes.
"""
import re
from datetime import datetime, timedelta, timezone
from typing import Optional

from pymongo import DESCENDING, ReturnDocument
from pymongo.errors import DuplicateKeyError

try:
    from backend import whatsapp
except ModuleNotFoundError:
    import whatsapp

WINDOW = timedelta(hours=24)  # Meta: free text only within 24 hours of the client's last message
STATUS_RANK = {"sent": 1, "delivered": 2, "read": 3, "played": 4, "failed": 5}
MEDIA = {"image": "Photo", "video": "Vidéo", "audio": "Message vocal", "document": "Document", "sticker": "Autocollant"}
THREAD_MAX = 200
LIST_MAX = 200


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
    return {"type": "unknown", "text": "Message d'un type non pris en charge : ouvre-le avec le client"}


def summary(message: dict) -> str:
    """One line for the conversation list and the e-mail alert."""
    label = MEDIA.get(message["type"], "")
    return " : ".join(p for p in (label, " ".join(message.get("text", "").split())) if p)[:140]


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


async def _touch(db, phone: str, user_id: str, fields: dict, at: str, line: str, direction: str, unread: int = 0) -> dict:
    """Creates or updates the client's conversation with its newest message."""
    for attempt in range(2):
        known = await _resolve(db, phone, user_id)
        cid = known["id"] if known else phone or user_id
        values = {k: v for k, v in {"phone": phone, "user_id": user_id, **fields}.items() if v}
        update = {"$set": values, "$setOnInsert": {"created_at": _now().isoformat()}, "$inc": {"unread": unread}}
        if direction == "in":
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
async def _receive(db, m: dict, profiles: dict) -> Optional[dict]:
    """Stores one incoming message. Returns the contact when the shop should be alerted (first unread message)."""
    mid, phone, user_id = m.get("id"), whatsapp.phone_e164(m.get("from")), str(m.get("from_user_id") or "")
    if not mid or not (phone or user_id):
        return None
    message, at = parse_message(m), _at(m.get("timestamp"))
    known = await _resolve(db, phone, user_id)
    new = True
    try:
        await db.wa_messages.insert_one({"id": mid, "contact_id": known["id"] if known else phone or user_id,
                                         "direction": "in", "at": at, **message})
    except DuplicateKeyError:  # sent again by Meta: only make sure the contact exists
        new = False
    contact = await _touch(db, phone, user_id, {"profile": profiles.get(user_id) or profiles.get(phone) or ""}, at,
                           summary(message), "in", unread=int(new))
    return {**contact, "last_text": summary(message)} if new and contact.get("unread") == 1 else None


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


async def handle(db, payload: dict) -> list[dict]:
    """Stores the events of one webhook call. Returns the contacts whose first unread message just arrived."""
    alerts = []
    for entry in payload.get("entry") or []:
        for change in entry.get("changes") or []:
            value = change.get("value") or {}
            if change.get("field") != "messages" or not whatsapp.is_our_number((value.get("metadata") or {}).get("phone_number_id")):
                continue
            profiles = {}
            for c in value.get("contacts") or []:
                name = str((c.get("profile") or {}).get("name") or "")[:100]
                profiles.update({k: name for k in (c.get("user_id"), whatsapp.phone_e164(c.get("wa_id"))) if k})
            for m in value.get("messages") or []:
                if alert := await _receive(db, m, profiles):
                    alerts.append(alert)
            for s in value.get("statuses") or []:
                await _status(db, s)
    return alerts


# ---------- Sending ----------
async def record_sent(db, contact: dict, message_id: str, text: str, by: str, name: str = "") -> dict:
    """Keeps a message the shop sent (an answer, or an order update sent by notify.py)."""
    at = _now().isoformat()
    touched = await _touch(db, contact.get("phone", ""), contact.get("user_id", ""), {"name": name[:100]}, at, summary({"type": "text", "text": text}), "out")
    message = {"contact_id": touched["id"], "direction": "out", "at": at, "type": "text", "text": text, "by": by}
    await db.wa_messages.update_one({"id": message_id}, {"$set": message, "$unset": {"expires_at": ""}}, upsert=True)
    return await db.wa_messages.find_one({"id": message_id}, {"_id": 0, "status_rank": 0})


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
    fields = {"_id": 0, "id": 1, "number": 1, "status": 1, "total": 1, "created_at": 1, "customer.full_name": 1}
    found = await db.orders.find({"customer.phone": {"$regex": r"\D*".join(local) + r"\D*$"}}, fields).sort([("created_at", DESCENDING)]).to_list(5)
    return [{**{k: v for k, v in o.items() if k != "customer"}, "client": (o.get("customer") or {}).get("full_name", "")} for o in found]
