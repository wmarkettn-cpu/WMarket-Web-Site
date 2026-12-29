"""WhatsApp messages through Meta's official WhatsApp Cloud API: order alerts to the shop, order updates to the clients,
and the conversations with the clients (stored by wa_inbox.py).

Environment variables (secrets: Vercel env vars / .env.local, never committed):
    WHATSAPP_TOKEN            access token of a Meta system user (whatsapp_business_messaging + whatsapp_business_management)
    WHATSAPP_PHONE_NUMBER_ID  id of the sending number (not the number itself)
    WHATSAPP_BUSINESS_ID      WhatsApp Business account id: only to create the message templates and read their status
    WHATSAPP_ALERT_PHONES     numbers that receive the shop's order alerts (comma list); must differ from the sending number
    WHATSAPP_APP_SECRET       secret of the Meta app: proves that an incoming message really comes from Meta (reception)
    WHATSAPP_API_VERSION      Graph API version (default below)

A business can only start a conversation with a template approved by Meta: TEMPLATES holds them all, and
Admin > Paramètres du site > Notifications submits them.
"""
import hashlib
import hmac
import logging
import os
import re

import requests

logger = logging.getLogger(__name__)

GRAPH_URL = "https://graph.facebook.com"
DEFAULT_VERSION = "v26.0"
LANGUAGE = "fr"
PARAM_MAX = 350  # the whole message must stay under 1024 characters

_CLIENT_SAMPLE = ["Hela Trabelsi", "WM-123456", "127 DT"]


def _client(text: str) -> dict:
    return {"text": text, "sample": _CLIENT_SAMPLE}


# Parameters are positional; a body can neither start nor end with one
TEMPLATES: dict[str, dict] = {
    # To the client: name, order number, total
    "wmarket_commande_en_attente": _client(
        "Bonjour {{1}}, nous avons bien reçu ta commande WMARKET {{2}}.\nTotal à payer à la livraison : {{3}}.\n"
        "Nous t'appelons très vite pour la confirmer."),
    "wmarket_commande_confirmee": _client(
        "Bonjour {{1}}, ta commande WMARKET {{2}} est confirmée.\nTotal à payer à la livraison : {{3}}.\n"
        "Nous la préparons pour l'expédition."),
    "wmarket_commande_en_preparation": _client(
        "Bonjour {{1}}, ta commande WMARKET {{2}} est en cours de préparation.\nTotal à payer à la livraison : {{3}}.\n"
        "Nous te prévenons dès qu'elle part."),
    "wmarket_commande_expediee": _client(
        "Bonjour {{1}}, ta commande WMARKET {{2}} est en route.\nMontant à préparer : {{3}}.\n"
        "Le livreur t'appellera avant de passer."),
    "wmarket_commande_livree": _client(
        "Bonjour {{1}}, ta commande WMARKET {{2}} d'un total de {{3}} a été livrée. Merci pour ta confiance !"),
    "wmarket_commande_annulee": _client(
        "Bonjour {{1}}, ta commande WMARKET {{2}} d'un total de {{3}} a été annulée.\n"
        "Pour toute question, contacte notre boutique."),
    "wmarket_commande_modifiee": _client(
        "Bonjour {{1}}, ta commande WMARKET {{2}} a bien été modifiée.\nNouveau total à payer à la livraison : {{3}}.\n"
        "Nous t'appelons très vite pour la confirmer."),
    # Client credit (credits.py): name first, then what credits.message gives
    "wmarket_credit_acceptation": {
        "text": "Bonjour {{1}}, ton crédit WMARKET de {{2}} (n° {{3}}) est accepté.\nProchain paiement : {{4}}.\nMerci pour ta confiance !",
        "sample": ["Hela Trabelsi", "300 DT", "CR-00012", "100 DT le 05/02/2027"]},
    "wmarket_credit_refus": {
        "text": "Bonjour {{1}}, ta demande de crédit WMARKET n° {{2}} pour la commande {{3}} n'a pas pu être acceptée.\n"
                "Pour toute question, contacte notre boutique.",
        "sample": ["Hela Trabelsi", "CR-00012", "WM-123456"]},
    "wmarket_credit_paiement": {
        "text": "Bonjour {{1}}, nous avons bien reçu ton paiement de {{2}} pour le crédit WMARKET n° {{3}}.\nReste à payer : {{4}}.\nMerci !",
        "sample": ["Hela Trabelsi", "100 DT", "CR-00012", "200 DT"]},
    "wmarket_credit_echeancier": {
        "text": "Bonjour {{1}}, les dates de paiement de ton crédit WMARKET n° {{2}} ont changé.\nReste à payer : {{3}}.\nProchain paiement : {{4}}.\n"
                "Pour toute question, contacte notre boutique.",
        "sample": ["Hela Trabelsi", "CR-00012", "200 DT", "50 DT le 05/03/2027"]},
    "wmarket_credit_rappel": {
        "text": "Bonjour {{1}}, petit rappel pour ton crédit WMARKET n° {{2}} : {{3}} à régler au plus tard le {{4}}.\n"
                "Pour toute question, contacte notre boutique.",
        "sample": ["Hela Trabelsi", "CR-00012", "100 DT", "05/02/2027"]},
    "wmarket_credit_retard": {
        "text": "Bonjour {{1}}, un paiement de ton crédit WMARKET n° {{2}} est en attente : {{3}}, prévu le {{4}}.\n"
                "Contacte notre boutique si tu as une difficulté.",
        "sample": ["Hela Trabelsi", "CR-00012", "100 DT", "05/02/2027"]},
    "wmarket_credit_bilan": {  # all the credits of a client together
        "text": "Bonjour {{1}}, voici le point sur tes crédits WMARKET ({{2}} en cours).\nReste à payer au total : {{3}}.\nÀ retenir : {{4}}.\n"
                "Pour toute question, contacte notre boutique.",
        "sample": ["Hela Trabelsi", "2 crédits", "300 DT", "prochain paiement de 100 DT au plus tard le 05/02/2027"]},
    # To the shop: order number, what happened, client, phone, address, items, total
    "wmarket_alerte_boutique": {
        "text": "Alerte boutique WMARKET : commande {{1}} {{2}}.\nClient : {{3}}\nTéléphone : {{4}}\nAdresse : {{5}}\n"
                "Articles : {{6}}\nTotal : {{7}}\nOuvre l'administration du site pour traiter la commande.",
        "sample": ["WM-123456", "nouvelle", "Hela Trabelsi", "22 333 444", "5 rue de Marseille, Tunis",
                   "Sneakers · 42 x1", "127 DT"]},
    # To the shop: a client wrote on WhatsApp (name, phone, message)
    "wmarket_message_client": {
        "text": "Alerte boutique WMARKET : nouveau message WhatsApp de {{1}}.\nTéléphone : {{2}}\nMessage : {{3}}\n"
                "Réponds depuis l'administration du site.",
        "sample": ["Hela Trabelsi", "+21622333444", "Bonjour, avez-vous la taille 42 ?"]},
    # To a client the shop wants to talk to again after the 24-hour reply window: name, order number
    "wmarket_question_commande": {
        "text": "Bonjour {{1}}, nous avons une question au sujet de ta commande WMARKET {{2}}.\n"
                "Réponds à ce message pour en parler avec la boutique.",
        "sample": ["Hela Trabelsi", "WM-123456"]},
}
QUESTION_TEMPLATE = "wmarket_question_commande"
SHOP_TEMPLATE = "wmarket_alerte_boutique"
MESSAGE_TEMPLATE = "wmarket_message_client"
CATEGORY = "UTILITY"

# Meta error codes the shop can act on
ERRORS = {
    190: "Jeton WhatsApp invalide ou expiré (WHATSAPP_TOKEN)",
    100: "Paramètre refusé par Meta : vérifie WHATSAPP_PHONE_NUMBER_ID et les droits du jeton",
    131026: "Message non distribuable : ce numéro n'a peut-être pas WhatsApp",
    131047: "Plus de 24 h depuis le dernier message du client : seul un modèle approuvé peut partir",
    131030: "Numéro absent de la liste autorisée (le compte Meta est encore en mode test)",
    131042: "Problème de paiement sur le compte WhatsApp Business (moyen de paiement à ajouter chez Meta)",
    132001: "Modèle de message inexistant ou pas encore approuvé par Meta",
    133010: "Le numéro d'envoi n'est pas enregistré sur l'API WhatsApp",
}

# Meta is busy or down: the same message may pass a little later
TEMPORARY = {1, 2, 4, 80007, 130429, 131000, 131016, 131056, 131057, 133004}


def _env(name: str) -> str:
    return os.environ.get(name, "").strip()


def client_template(key: str) -> str:
    return f"wmarket_commande_{key}"


def enabled() -> bool:
    return bool(_env("WHATSAPP_TOKEN") and _env("WHATSAPP_PHONE_NUMBER_ID"))


def alert_phones() -> list[str]:
    return [p for p in (phone_e164(x) for x in _env("WHATSAPP_ALERT_PHONES").split(",")) if p]


def missing_settings() -> list[str]:
    return [n for n in ("WHATSAPP_TOKEN", "WHATSAPP_PHONE_NUMBER_ID", "WHATSAPP_BUSINESS_ID", "WHATSAPP_ALERT_PHONES")
            if not _env(n)]


def phone_e164(phone) -> str:
    """Digits with the country code (Tunisian 8-digit numbers get 216); empty when the number is unusable."""
    d = re.sub(r"\D", "", str(phone or ""))
    if d.startswith("00"):
        d = d[2:]
    if len(d) == 8:
        d = f"216{d}"
    return d if 10 <= len(d) <= 15 else ""


def clean_param(value) -> str:
    """Meta refuses empty parameters, line breaks, tabs and runs of spaces."""
    text = " ".join(str(value or "").split()) or "-"
    return text if len(text) <= PARAM_MAX else text[:PARAM_MAX - 1] + "…"


def error_text(err: dict) -> str:
    """An error object of Meta (answer to a call, or failed delivery) in words the shop can act on."""
    code = err.get("code")
    return ERRORS.get(code) or f"WhatsApp ({code}) : {str(err.get('message') or err.get('title') or '')[:160]}"


def _error(data, status: int) -> str:
    err = data.get("error") if isinstance(data, dict) else None
    return error_text(err) if isinstance(err, dict) else f"WhatsApp : HTTP {status}"


def _temporary(data, status: int) -> bool:
    err = data.get("error") if isinstance(data, dict) else None
    code = err.get("code") if isinstance(err, dict) else None
    return code in TEMPORARY or status == 429 or (status >= 500 and code is None)


def _call(method: str, path: str, token: str = "", **kwargs) -> tuple[bool, dict, str]:
    """(ok, data, error): never raises, and never puts the token in an error. A refusal that may pass later sets
    data["temporary"]; an answer that never came does not, because Meta may have sent the message."""
    try:
        r = requests.request(method, f"{GRAPH_URL}/{_env('WHATSAPP_API_VERSION') or DEFAULT_VERSION}/{path}", timeout=10,
                             headers={"Authorization": f"Bearer {token or _env('WHATSAPP_TOKEN')}"}, **kwargs)
        try:
            data = r.json()
        except ValueError:
            data = {}
    except Exception as exc:
        logger.error("WhatsApp call failed: %s", type(exc).__name__)
        return False, {"temporary": isinstance(exc, requests.ConnectionError)}, "WhatsApp injoignable"
    if r.status_code >= 400:
        error = _error(data, r.status_code)
        logger.error("WhatsApp refused the call: %s", error)
        return False, {"temporary": _temporary(data, r.status_code)}, error
    return True, data, ""


def send_template(to: str, name: str, params: list) -> dict:
    phone = phone_e164(to)
    result = {"channel": "whatsapp", "to": phone or str(to or ""), "ok": False}
    if not enabled():
        return {**result, "error": "WhatsApp non configuré"}
    if not phone:
        return {**result, "error": "Numéro de téléphone invalide"}
    ok, data, error = _call("POST", f"{_env('WHATSAPP_PHONE_NUMBER_ID')}/messages", json={
        "messaging_product": "whatsapp", "recipient_type": "individual", "to": phone, "type": "template",
        "template": {"name": name, "language": {"code": LANGUAGE},
                     "components": [{"type": "body", "parameters": [{"type": "text", "text": clean_param(p)} for p in params]}]}})
    if not ok:
        return {**result, "error": error, **({"retry": True} if data.get("temporary") else {})}
    message_id = _message_id(data)
    return {**result, "ok": True, **({"message_id": message_id} if message_id else {})}


def _message_id(data: dict):
    return next((m.get("id") for m in data.get("messages") or []), None)


def render(name: str, params: list) -> str:
    """The text the client reads for a template."""
    return re.sub(r"\{\{(\d+)\}\}", lambda m: clean_param(params[int(m[1]) - 1]), TEMPLATES[name]["text"])


# ---------- Conversations ----------
def send_text(contact: dict, text: str) -> tuple[str, str]:
    """(message id, error). A free message: Meta accepts it within 24 hours of the client's last message."""
    if not enabled():
        return "", "WhatsApp non configuré"
    # A client with a WhatsApp username may hide the phone number: Meta then identifies them by a user id
    who = {"to": contact["phone"]} if contact.get("phone") else {"recipient": contact.get("user_id", "")}
    ok, data, error = _call("POST", f"{_env('WHATSAPP_PHONE_NUMBER_ID')}/messages", json={
        "messaging_product": "whatsapp", "recipient_type": "individual", **who, "type": "text",
        "text": {"body": text, "preview_url": True}})
    if not ok:
        return "", error
    message_id = _message_id(data)
    return (message_id, "") if message_id else ("", "Réponse inattendue de WhatsApp")


def mark_read(message_id: str) -> None:
    """Blue ticks on the client's phone."""
    if enabled():
        _call("POST", f"{_env('WHATSAPP_PHONE_NUMBER_ID')}/messages",
              json={"messaging_product": "whatsapp", "status": "read", "message_id": message_id})


MEDIA_MAX = 4_000_000  # Vercel refuses answers above 4.5 MB


def fetch_media(media_id: str) -> tuple[bytes, str]:
    """(content, error). Meta keeps a received file for 7 days."""
    if not re.fullmatch(r"[\w-]+", media_id or ""):
        return b"", "Fichier introuvable"
    ok, data, error = _call("GET", media_id)
    if not ok:
        return b"", "Fichier indisponible : Meta ne garde les fichiers reçus que 7 jours"
    if int(data.get("file_size") or 0) > MEDIA_MAX:
        return b"", "Fichier trop lourd pour être ouvert ici (4 Mo maximum)"
    url = str(data.get("url") or "")
    if not url.startswith("https://"):
        return b"", "Fichier introuvable"
    try:
        r = requests.request("GET", url, timeout=20, headers={"Authorization": f"Bearer {_env('WHATSAPP_TOKEN')}"})
    except Exception as exc:
        logger.error("WhatsApp media failed: %s", type(exc).__name__)
        return b"", "WhatsApp injoignable"
    if r.status_code >= 400:
        return b"", f"Fichier indisponible (HTTP {r.status_code})"
    return (r.content, "") if len(r.content) <= MEDIA_MAX else (b"", "Fichier trop lourd pour être ouvert ici (4 Mo maximum)")


# ---------- Reception (webhook) ----------
def signature_ok(body: bytes, header: str) -> bool:
    """X-Hub-Signature-256: only Meta and this server know the app secret. No secret set = nothing is accepted."""
    secret = _env("WHATSAPP_APP_SECRET")
    expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return bool(secret) and hmac.compare_digest(expected.encode(), (header or "").encode())


def verify_token() -> str:
    """The word Meta repeats when it checks the webhook address. Derived from the app secret: one setting less."""
    secret = _env("WHATSAPP_APP_SECRET")
    return hmac.new(secret.encode(), b"wmarket-webhook", hashlib.sha256).hexdigest()[:32] if secret else ""


def is_our_number(phone_number_id) -> bool:
    return bool(phone_number_id) and str(phone_number_id) == _env("WHATSAPP_PHONE_NUMBER_ID")


# Coexistence (the number stays in the WhatsApp Business app): messages sent from the phone, past chats, contacts
COEXISTENCE_FIELDS = ["smb_message_echoes", "history", "smb_app_state_sync"]


def connection() -> tuple[dict, str]:
    """What Meta says of the sending number. `is_on_biz_app`: it also works in the phone's app (Coexistence)."""
    if not enabled():
        return {}, "WhatsApp non configuré"
    ok, data, error = _call("GET", _env("WHATSAPP_PHONE_NUMBER_ID"), params={
        "fields": "display_phone_number,verified_name,quality_rating,platform_type,is_on_biz_app"})
    return (data, "") if ok else ({}, error)


def sync_app_data() -> str:
    """Coexistence: asks for the phone's contacts and past chats, which then come through the webhook. Meta accepts it
    once, within 24 hours of the connection. Returns the error, if any."""
    if not enabled():
        return "WhatsApp non configuré"
    for kind in ("smb_app_state_sync", "history"):
        ok, _, error = _call("POST", f"{_env('WHATSAPP_PHONE_NUMBER_ID')}/smb_app_data",
                             json={"messaging_product": "whatsapp", "sync_type": kind})
        if not ok:
            return error
    return ""


def connect_webhook(callback_url: str) -> str:
    """Tells Meta to send the incoming messages to this site (safe to run again). Returns the error, if any.

    Meta calls the address during these requests: it must be the published site, with the same WHATSAPP_APP_SECRET.
    """
    if not (_env("WHATSAPP_TOKEN") and _env("WHATSAPP_BUSINESS_ID") and verify_token()):
        return "Renseigne WHATSAPP_TOKEN, WHATSAPP_BUSINESS_ID et WHATSAPP_APP_SECRET"
    ok, app, error = _call("GET", "app", params={"fields": "id"})
    if not ok:
        return error
    for fields in (["messages", *COEXISTENCE_FIELDS], ["messages"]):  # an app without Coexistence may refuse the first list
        ok, _, error = _call("POST", f"{app.get('id')}/subscriptions", token=f"{app.get('id')}|{_env('WHATSAPP_APP_SECRET')}", json={
            "object": "whatsapp_business_account", "callback_url": callback_url, "verify_token": verify_token(), "fields": fields})
        if ok:
            break
    if not ok:
        return error
    ok, _, error = _call("POST", f"{_env('WHATSAPP_BUSINESS_ID')}/subscribed_apps")
    return "" if ok else error


# ---------- Templates ----------
def template_statuses() -> tuple[dict, str]:
    """({template name: Meta status, or None when it was never submitted}, error)."""
    if not (_env("WHATSAPP_TOKEN") and _env("WHATSAPP_BUSINESS_ID")):
        return {}, "Renseigne WHATSAPP_TOKEN et WHATSAPP_BUSINESS_ID"
    ok, data, error = _call("GET", f"{_env('WHATSAPP_BUSINESS_ID')}/message_templates",
                            params={"fields": "name,status,language", "limit": 250})
    if not ok:
        return {}, error
    found = {t.get("name"): t.get("status") for t in data.get("data") or [] if t.get("language") == LANGUAGE}
    return {name: found.get(name) for name in TEMPLATES}, ""


def submit_templates() -> tuple[list[dict], str]:
    """Sends Meta the templates it does not have yet (safe to run again)."""
    statuses, error = template_statuses()
    if error:
        return [], error
    results = []
    for name in (n for n, status in statuses.items() if status is None):
        t = TEMPLATES[name]
        ok, data, err = _call("POST", f"{_env('WHATSAPP_BUSINESS_ID')}/message_templates", json={
            "name": name, "language": LANGUAGE, "category": CATEGORY, "parameter_format": "POSITIONAL",
            "components": [{"type": "BODY", "text": t["text"], "example": {"body_text": [t["sample"]]}}]})
        results.append({"name": name, "ok": ok, **({"status": data.get("status")} if ok else {"error": err})})
    return results, ""
