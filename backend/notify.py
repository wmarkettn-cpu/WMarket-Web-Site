"""Order notifications: e-mail (SMTP) and WhatsApp (admin alerts via CallMeBot).

Every channel is optional and is turned on by environment variables:

  E-mail (any SMTP server, e.g. Gmail with an app password, Brevo, Mailjet…)
    SMTP_HOST, SMTP_PORT (587 STARTTLS / 465 SSL), SMTP_USER, SMTP_PASSWORD,
    SMTP_FROM (defaults to SMTP_USER), ORDER_ALERT_EMAILS (comma list, defaults to ADMIN_EMAIL)

  WhatsApp alert to the shop owner (https://www.callmebot.com/blog/free-api-whatsapp-messages/)
    CALLMEBOT_PHONE (e.g. 21620000000), CALLMEBOT_APIKEY

  SITE_URL (e.g. https://wmarket.tn) is used for links in the messages.

Sending never raises: each call returns {"channel", "to", "ok", "error"?} so the caller can log it on the order.
"""
import html
import logging
import os
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr

import requests

logger = logging.getLogger(__name__)

STATUS_LABELS = {
    "en_attente": "En attente",
    "confirmee": "Confirmée",
    "expediee": "Expédiée",
    "livree": "Livrée",
    "annulee": "Annulée",
}

STATUS_MESSAGES = {
    "en_attente": "Nous avons bien reçu ta commande. Nous t'appelons très vite pour la confirmer.",
    "confirmee": "Ta commande est confirmée ! Nous la préparons pour l'expédition.",
    "expediee": "Ta commande est en route. Le livreur t'appellera avant de passer. Prépare le montant à payer à la livraison.",
    "livree": "Ta commande a été livrée. Merci pour ta confiance et à bientôt sur WMARKET !",
    "annulee": "Ta commande a été annulée. Pour toute question, réponds simplement à ce message.",
}


def _env(name: str) -> str:
    return os.environ.get(name, "").strip()


def site_url() -> str:
    return _env("SITE_URL").rstrip("/") or "https://wmarket.tn"


def email_enabled() -> bool:
    return bool(_env("SMTP_HOST") and _env("SMTP_USER") and _env("SMTP_PASSWORD"))


def whatsapp_enabled() -> bool:
    return bool(_env("CALLMEBOT_PHONE") and _env("CALLMEBOT_APIKEY"))


def admin_emails() -> list[str]:
    raw = _env("ORDER_ALERT_EMAILS") or _env("ADMIN_EMAIL")
    return [e.strip() for e in raw.split(",") if e.strip()]


def config() -> dict:
    return {"email": email_enabled(), "whatsapp_admin": whatsapp_enabled(), "admin_emails": admin_emails()}


def _fmt(n) -> str:
    return f"{float(n or 0):,.3f}".rstrip("0").rstrip(".").replace(",", " ") + " DT"


def _abs(url: str) -> str:
    return f"{site_url()}{url}" if url and url.startswith("/") else (url or "")


# ---------- Senders ----------
def send_email(to: str, subject: str, html_body: str, text_body: str) -> dict:
    result = {"channel": "email", "to": to, "ok": False}
    if not email_enabled():
        return {**result, "error": "E-mail non configuré"}
    if not to:
        return {**result, "error": "Adresse e-mail manquante"}
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = formataddr(("WMARKET", _env("SMTP_FROM") or _env("SMTP_USER")))
    msg["To"] = to
    msg.set_content(text_body)
    msg.add_alternative(html_body, subtype="html")
    host, port = _env("SMTP_HOST"), int(_env("SMTP_PORT") or 587)
    try:
        if port == 465:
            server = smtplib.SMTP_SSL(host, port, timeout=10, context=ssl.create_default_context())
        else:
            server = smtplib.SMTP(host, port, timeout=10)
            server.starttls(context=ssl.create_default_context())
        with server:
            server.login(_env("SMTP_USER"), _env("SMTP_PASSWORD"))
            server.send_message(msg)
        return {**result, "ok": True}
    except Exception as exc:  # network / auth errors must not break the order flow
        logger.error("send_email(%s) failed: %s", to, exc)
        return {**result, "error": str(exc)[:200]}


def send_whatsapp_admin(text: str) -> dict:
    phone = _env("CALLMEBOT_PHONE")
    result = {"channel": "whatsapp", "to": phone, "ok": False}
    if not whatsapp_enabled():
        return {**result, "error": "WhatsApp non configuré"}
    try:
        r = requests.get("https://api.callmebot.com/whatsapp.php", timeout=10,
                         params={"phone": phone, "text": text, "apikey": _env("CALLMEBOT_APIKEY")})
        if r.status_code >= 400:
            return {**result, "error": f"HTTP {r.status_code}"}
        return {**result, "ok": True}
    except Exception as exc:
        logger.error("send_whatsapp_admin failed: %s", exc)
        return {**result, "error": str(exc)[:200]}


# ---------- Message templates ----------
def _items_html(order: dict) -> str:
    rows = []
    for i in order["items"]:
        img = html.escape(_abs(i.get("image", "")))
        name = html.escape(i["name"]) + (f" · {html.escape(i['option'])}" if i.get("option") else "")
        ref = html.escape(i.get("ref", ""))
        rows.append(
            f'<tr><td style="padding:8px 0;width:64px"><img src="{img}" width="56" height="56" alt="" '
            f'style="object-fit:cover;border-radius:4px;background:#eee"></td>'
            f'<td style="padding:8px">{name}<br><span style="color:#888;font:12px monospace">{ref} × {i["qty"]}</span></td>'
            f'<td style="padding:8px 0;text-align:right;white-space:nowrap">{_fmt(i["price"] * i["qty"])}</td></tr>')
    return "".join(rows)


def _wrap(title: str, intro: str, order: dict, extra: str = "") -> str:
    c = order["customer"]
    discount = (f'<tr><td></td><td style="padding:8px;color:#666">Réduction fidélité</td>'
                f'<td style="text-align:right">−{_fmt(order["loyalty_discount"])}</td></tr>') if order.get("loyalty_discount") else ""
    return f"""<div style="font-family:Arial,sans-serif;max-width:560px;margin:auto;color:#111">
<div style="background:#0a0a0a;color:#FFD300;padding:18px 22px;font-weight:bold;font-size:20px">WMARKET</div>
<div style="padding:22px;border:1px solid #eee;border-top:0">
<h2 style="margin:0 0 6px">{html.escape(title)}</h2>
<p style="color:#444">{intro}</p>
<p style="font:bold 15px monospace">Commande {html.escape(order['number'])}</p>
<table style="width:100%;border-collapse:collapse;font-size:14px">{_items_html(order)}
<tr><td></td><td style="padding:8px;color:#666">Livraison</td><td style="text-align:right">{_fmt(order['delivery_fee'])}</td></tr>
{discount}
<tr><td></td><td style="padding:8px;font-weight:bold">Total à payer à la livraison</td><td style="text-align:right;font-weight:bold">{_fmt(order['total'])}</td></tr>
</table>
<p style="color:#444;font-size:14px;margin-top:16px"><b>Livraison :</b> {html.escape(c['full_name'])} · {html.escape(c['phone'])}<br>
{html.escape(address_line(c))}</p>
{extra}
</div></div>"""


def address_line(c: dict) -> str:
    """Full delivery address: street, ville, délégation, code postal and gouvernorat (empty parts skipped)."""
    town = " ".join(p for p in (c.get("postal_code", ""), c.get("locality", "")) if p)
    return ", ".join(p for p in (c.get("address", ""), town, c.get("delegation", ""), c.get("city", "")) if p)


def _items_text(order: dict) -> str:
    return "\n".join(f"- {i['name']}{' · ' + i['option'] if i.get('option') else ''} [{i.get('ref', '')}] x{i['qty']} = {_fmt(i['price'] * i['qty'])}"
                     for i in order["items"])


def notify_new_order(order: dict) -> list[dict]:
    """Alert the shop (e-mail + WhatsApp) and confirm to the client (e-mail)."""
    c = order["customer"]
    results = []
    alert_text = (f"🛒 Nouvelle commande {order['number']}\n{c['full_name']} · {c['phone']}\n{address_line(c)}\n"
                  f"{_items_text(order)}\nTotal : {_fmt(order['total'])}"
                  + (f"\nNote : {c['note']}" if c.get("note") else "") + f"\n{site_url()}/admin")
    if whatsapp_enabled():
        results.append(send_whatsapp_admin(alert_text))
    if email_enabled():
        for to in admin_emails():
            results.append(send_email(
                to, f"Nouvelle commande {order['number']} · {_fmt(order['total'])}",
                _wrap("Nouvelle commande", f"Client : {html.escape(order.get('email', ''))}"
                      + (f"<br>Note : {html.escape(c['note'])}" if c.get("note") else ""), order,
                      f'<p><a href="{site_url()}/admin" style="color:#111">Ouvrir l\'administration</a></p>'),
                alert_text))
        if order.get("email"):
            results.append(notify_client_status(order, order["status"]))
    return results


def notify_client_status(order: dict, status: str) -> dict:
    label = STATUS_LABELS.get(status, status)
    msg = STATUS_MESSAGES.get(status, "")
    text = f"Bonjour {order['customer']['full_name']},\n\n{msg}\n\nCommande {order['number']} : {label}\n{_items_text(order)}\nTotal : {_fmt(order['total'])}\n\nWMARKET"
    return send_email(
        order.get("email", ""), f"Commande {order['number']} · {label}",
        _wrap(f"Commande {label.lower()}", f"Bonjour {html.escape(order['customer']['full_name'])},<br>{html.escape(msg)}", order,
              # An order entered by the shop for a client without an account has no client space to link to
              f'<p><a href="{site_url()}/compte" style="color:#111">Suivre mes commandes</a></p>' if order.get("user_id") else ""),
        text)


CLIENT_ACTIONS = {"modifiee": "modifiée", "annulee": "annulée"}


def notify_client_change(order: dict, action: str) -> list[dict]:
    """The client changed or cancelled a pending order: alert the shop, confirm to the client."""
    c = order["customer"]
    word = CLIENT_ACTIONS.get(action, action)
    icon = "✏️" if action == "modifiee" else "❌"
    alert_text = (f"{icon} Commande {order['number']} {word} par le client\n{c['full_name']} · {c['phone']}\n"
                  + (f"{address_line(c)}\n{_items_text(order)}\nTotal : {_fmt(order['total'])}"
                     + (f"\nNote : {c['note']}" if c.get("note") else "") if action == "modifiee" else "")
                  + f"\n{site_url()}/admin")
    results = []
    if whatsapp_enabled():
        results.append(send_whatsapp_admin(alert_text))
    if email_enabled():
        for to in admin_emails():
            results.append(send_email(
                to, f"Commande {order['number']} {word} par le client",
                _wrap(f"Commande {word} par le client", f"Client : {html.escape(order.get('email', ''))}", order,
                      f'<p><a href="{site_url()}/admin" style="color:#111">Ouvrir l\'administration</a></p>'),
                alert_text))
        if order.get("email"):
            if action == "annulee":
                results.append(notify_client_status(order, "annulee"))
            else:
                results.append(send_email(
                    order["email"], f"Commande {order['number']} modifiée",
                    _wrap("Commande modifiée", f"Bonjour {html.escape(c['full_name'])},<br>Ta commande a bien été modifiée. "
                          "Nous t'appelons très vite pour la confirmer.", order,
                          f'<p><a href="{site_url()}/compte" style="color:#111">Suivre mes commandes</a></p>'),
                    f"Bonjour {c['full_name']},\n\nTa commande {order['number']} a bien été modifiée.\n{_items_text(order)}\nTotal : {_fmt(order['total'])}\n\nWMARKET"))
    return results


def notify_review_request(order: dict) -> list[dict]:
    """The order was delivered: ask the client to rate it (one request per order)."""
    name = order["customer"]["full_name"]
    link = f"{site_url()}/compte?avis={order['id']}"
    stars = "".join(f'<a href="{link}&note={n}" style="color:#FFD300;text-decoration:none;font-size:30px">★</a>' for n in range(1, 6))
    text = (f"Bonjour {name},\n\nTa commande {order['number']} a été livrée. Comment s'est-elle passée ?\n"
            f"Donne-nous ta note (1 à 5) et ton avis en une minute : {link}\n\nMerci !\nWMARKET")
    return [send_email(
        order.get("email", ""), f"Ton avis sur la commande {order['number']}",
        _wrap("Ton avis compte", f"Bonjour {html.escape(name)},<br>Ta commande a été livrée. "
              "Comment s'est-elle passée ? Ta note et ton commentaire aident les autres clients.", order,
              f'<p style="margin:18px 0 6px">{stars}</p>'
              f'<p><a href="{link}" style="background:#FFD300;color:#111;padding:10px 16px;text-decoration:none;'
              f'font-weight:bold;display:inline-block">Donner mon avis</a></p>'),
        text)]
