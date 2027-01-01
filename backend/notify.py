"""Order notifications by e-mail (SMTP) and WhatsApp, to the shop and to the client.

Every channel is optional and is turned on by environment variables:

  E-mail (any SMTP server, e.g. Gmail with an app password, Brevo, Mailjet…)
    SMTP_HOST, SMTP_PORT (587 STARTTLS / 465 SSL), SMTP_USER, SMTP_PASSWORD,
    SMTP_FROM (defaults to SMTP_USER), ORDER_ALERT_EMAILS (comma list, defaults to ADMIN_EMAIL)

  WhatsApp to the clients and to the shop: Meta's official API, see whatsapp.py (WHATSAPP_*)

  WhatsApp alert to the shop only, used when WHATSAPP_ALERT_PHONES is not set
  (https://www.callmebot.com/blog/free-api-whatsapp-messages/, personal use only)
    CALLMEBOT_PHONE (e.g. 21620000000), CALLMEBOT_APIKEY

  SITE_URL (e.g. https://www.wmarket.tn) is used for links in the messages.

Sending never raises: each call returns {"channel", "to", "ok", "error"?} so the caller can log it on the order.
"""
import html
import logging
import os
import smtplib
import ssl
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from email.message import EmailMessage
from email.utils import formataddr

import requests

try:
    from backend import whatsapp
    from backend.settlements import cash_due
except ModuleNotFoundError:
    import whatsapp
    from settlements import cash_due

logger = logging.getLogger(__name__)

STATUS_LABELS = {
    "en_attente": "En attente",
    "confirmee": "Confirmée",
    "en_preparation": "En préparation",
    "expediee": "Expédiée",
    "livree": "Livrée",
    "annulee": "Annulée",
}

STATUS_MESSAGES = {
    "en_attente": "Nous avons bien reçu ta commande. Nous t'appelons très vite pour la confirmer.",
    "confirmee": "Ta commande est confirmée ! Nous la préparons pour l'expédition.",
    "en_preparation": "Ta commande est en cours de préparation. Nous te prévenons dès qu'elle part.",
    "expediee": "Ta commande est en route. Le livreur t'appellera avant de passer. Prépare le montant à payer à la livraison.",
    "livree": "Ta commande a été livrée. Merci pour ta confiance et à bientôt sur WMARKET !",
    "annulee": "Ta commande a été annulée. Pour toute question, réponds simplement à ce message.",
}

# The client collects the order (pickup_points.py): {place} is the shop or the relay point
PICKUP_MESSAGES = {
    "confirmee": "Ta commande est confirmée ! Nous la préparons. Tu la retireras ici : {place}.",
    "en_preparation": "Ta commande est en cours de préparation. Tu la retireras ici : {place}.",
    "expediee": {"boutique": "Ta commande est prête ! Tu peux venir la retirer : {place}. Prépare le montant à payer au retrait.",
                 "relais": "Ta commande part vers ton point relais : {place}. Prépare le montant à payer au retrait."},
    "livree": "Ta commande t'a été remise. Merci pour ta confiance et à bientôt sur WMARKET !",
}


def status_message(order: dict, status: str) -> str:
    point, text = order.get("pickup_point"), None
    if point:
        text = PICKUP_MESSAGES.get(status)
        text = text[point["type"]] if isinstance(text, dict) else text
    if not text:
        return STATUS_MESSAGES.get(status, "")
    place = ", ".join(filter(None, (point["name"], point["address"], point["city"], point.get("hours"), point.get("phone") and f"tél. {point['phone']}")))
    return text.format(place=place)


def _env(name: str) -> str:
    return os.environ.get(name, "").strip()


def site_url() -> str:
    return _env("SITE_URL").rstrip("/") or "https://www.wmarket.tn"  # without www the site has no HTTPS certificate


def email_enabled() -> bool:
    return bool(_env("SMTP_HOST") and _env("SMTP_USER") and _env("SMTP_PASSWORD"))


def callmebot_enabled() -> bool:
    return bool(_env("CALLMEBOT_PHONE") and _env("CALLMEBOT_APIKEY"))


def whatsapp_enabled() -> bool:
    """WhatsApp alerts to the shop."""
    return bool(whatsapp.enabled() and whatsapp.alert_phones()) or callmebot_enabled()


def whatsapp_accepted(order: dict) -> bool:
    """Orders from before the consent box went through the notice shown at checkout."""
    return (order.get("whatsapp_consent") or {}).get("accepted", True)


def client_channels(order: dict) -> list[str]:
    """How this order's client can be reached."""
    return ([*(["email"] if email_enabled() and order.get("email") else []),
             *(["whatsapp"] if whatsapp.enabled() and order["customer"].get("phone") and whatsapp_accepted(order) else [])])


def admin_emails() -> list[str]:
    raw = _env("ORDER_ALERT_EMAILS") or _env("ADMIN_EMAIL")
    return [e.strip() for e in raw.split(",") if e.strip()]


def config() -> dict:
    return {"email": email_enabled(), "whatsapp_admin": whatsapp_enabled(), "whatsapp_client": whatsapp.enabled(),
            "admin_emails": admin_emails()}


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
    try:
        host, port = _env("SMTP_HOST"), int(_env("SMTP_PORT") or 587)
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


def send_callmebot(text: str) -> dict:
    phone = _env("CALLMEBOT_PHONE")
    result = {"channel": "whatsapp", "to": phone, "ok": False}
    if not callmebot_enabled():
        return {**result, "error": "WhatsApp non configuré"}
    try:
        r = requests.get("https://api.callmebot.com/whatsapp.php", timeout=10,
                         params={"phone": phone, "text": text, "apikey": _env("CALLMEBOT_APIKEY")})
        if r.status_code >= 400:
            return {**result, "error": f"HTTP {r.status_code}"}
        if "apikey is invalid" in r.text.lower():  # may be answered with a 2xx
            return {**result, "error": "Clé CallMeBot invalide (CALLMEBOT_APIKEY)"}
        return {**result, "ok": True}
    except Exception as exc:
        # The exception text holds the full URL, with the API key: it is neither logged nor saved on the order
        logger.error("send_callmebot failed: %s", type(exc).__name__)
        return {**result, "error": "CallMeBot injoignable"}


def _send_all(jobs: list) -> list[dict]:
    """Runs the sends side by side, so a slow channel does not add up with the others. Order is kept."""
    if not jobs:
        return []
    with ThreadPoolExecutor(max_workers=min(len(jobs), 8)) as pool:
        return list(pool.map(lambda job: job(), jobs))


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
    if order.get("promo_discount"):
        discount += (f'<tr><td></td><td style="padding:8px;color:#666">Code promo {html.escape((order.get("promo") or {}).get("code", ""))}</td>'
                     f'<td style="text-align:right">−{_fmt(order["promo_discount"])}</td></tr>')
    if order.get("admin_discount"):
        discount += (f'<tr><td></td><td style="padding:8px;color:#666">Remise WMARKET</td>'
                     f'<td style="text-align:right">−{_fmt(order["admin_discount"])}</td></tr>')
    if order.get("credit"):
        discount += (f'<tr><td></td><td style="padding:8px;color:#666">Payé à crédit ({html.escape(order["credit"]["number"])})</td>'
                     f'<td style="text-align:right">−{_fmt(order["credit"]["amount"])}</td></tr>')
    return f"""<div style="font-family:Arial,sans-serif;max-width:560px;margin:auto;color:#111">
<div style="background:#0a0a0a;color:#FFD300;padding:18px 22px;font-weight:bold;font-size:20px">WMARKET</div>
<div style="padding:22px;border:1px solid #eee;border-top:0">
<h2 style="margin:0 0 6px">{html.escape(title)}</h2>
<p style="color:#444">{intro}</p>
<p style="font:bold 15px monospace">Commande {html.escape(order['number'])}</p>
<table style="width:100%;border-collapse:collapse;font-size:14px">{_items_html(order)}
<tr><td></td><td style="padding:8px;color:#666">Livraison</td><td style="text-align:right">{_fmt(order['delivery_fee'])}</td></tr>
{discount}
<tr><td></td><td style="padding:8px;font-weight:bold">Total à payer {"au retrait" if order.get("pickup_point") else "à la livraison"}</td><td style="text-align:right;font-weight:bold">{_fmt(cash_due(order))}</td></tr>
</table>
<p style="color:#444;font-size:14px;margin-top:16px"><b>{"Retrait" if order.get("pickup_point") else "Livraison"} :</b> {html.escape(c['full_name'])} · {html.escape(c['phone'])}<br>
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


def _shop_jobs(order: dict, what: str, alert_text: str, subject: str, html_body: str) -> list:
    """Alert the shop on every channel turned on. `what` completes « commande WM-… » (nouvelle, modifiée…)."""
    c, jobs = order["customer"], []
    phones = whatsapp.alert_phones() if whatsapp.enabled() else []
    if phones:
        items = ", ".join(f"{i['name']}{' · ' + i['option'] if i.get('option') else ''} x{i['qty']} à {_fmt(i['price'])}" for i in order["items"])
        total = f"{_fmt(cash_due(order))} dont livraison {_fmt(order['delivery_fee'])}, paiement {'au retrait' if order.get('pickup_point') else 'à la livraison'}"
        # The whole message must stay under 1024 characters
        params = [order["number"], what, c["full_name"][:80], c["phone"], address_line(c)[:200], items, total]
        jobs += [lambda to=to: send_logged(to, whatsapp.SHOP_TEMPLATE, params, order=order, shop=True, about=whatsapp.phone_e164(c["phone"])) for to in phones]
    elif callmebot_enabled():
        jobs.append(lambda: send_callmebot(alert_text))
    if email_enabled():
        jobs += [lambda to=to: send_email(to, subject, html_body, alert_text) for to in admin_emails()]
    return jobs


def _client_whatsapp(order: dict, key: str) -> dict:
    """`key`: an order status, or « modifiee »."""
    c = order["customer"]
    # These two say what the order is worth, the others what to pay at the door
    amount = order["total"] if key in ("livree", "annulee") else cash_due(order)
    return send_logged(c.get("phone", ""), whatsapp.client_template(key),
                       [c["full_name"], order["number"], _fmt(amount)], order=order, order_status=key)


def send_logged(phone: str, name: str, params: list, order: dict = None, shop: bool = False, order_status: str = "",
                about: str = "") -> dict:
    """`log`: what the server keeps of the message (Admin > WhatsApp), then removes from the result. `shop`: an alert
    to the shop's own phone, `about` a client: it is deleted with their conversation. `order_status`: a late retry is pointless once the order has moved on."""
    result = whatsapp.send_template(phone, name, params)
    return {**result, "log": {
        "text": whatsapp.render(name, params), "name": "" if shop else params[0], "shop": shop, "template": name,
        "params": [whatsapp.clean_param(p) for p in params], "order_id": (order or {}).get("id"),
        "order_number": (order or {}).get("number"), "order_status": order_status, "about": about}}


def _when(order: dict) -> str:
    """Date of the order in Tunisia (UTC+1 all year)."""
    try:
        return (datetime.fromisoformat(order["created_at"]) + timedelta(hours=1)).strftime(" (%d/%m/%Y %H:%M)")
    except (KeyError, TypeError, ValueError):
        return ""


def _client_jobs(order: dict, status: str) -> list:
    send = {"email": lambda: notify_client_status(order, status), "whatsapp": lambda: _client_whatsapp(order, status)}
    # The WhatsApp template of a shipped order, approved by Meta, says that a driver will call
    skip = "whatsapp" if order.get("pickup_point") and status == "expediee" else ""
    return [send[channel] for channel in client_channels(order) if channel != skip]


def notify_client(order: dict, status: str) -> list[dict]:
    """Tell the client about their order's status, by e-mail and WhatsApp."""
    return _send_all(_client_jobs(order, status))


def notify_new_order(order: dict) -> list[dict]:
    """Alert the shop and confirm to the client."""
    c = order["customer"]
    alert_text = (f"🛒 Nouvelle commande {order['number']}\n{c['full_name']} · {c['phone']}\n{address_line(c)}\n"
                  f"{_items_text(order)}\nTotal : {_fmt(order['total'])}"
                  + (f"\nNote : {c['note']}" if c.get("note") else "") + f"\n{site_url()}/admin")
    return _send_all([
        *_shop_jobs(order, f"nouvelle{_when(order)}", alert_text, f"Nouvelle commande {order['number']} · {_fmt(order['total'])}",
                    _wrap("Nouvelle commande", f"Client : {html.escape(order.get('email', ''))}"
                          + (f"<br>Note : {html.escape(c['note'])}" if c.get("note") else ""), order,
                          f'<p><a href="{site_url()}/admin" style="color:#111">Ouvrir l\'administration</a></p>')),
        *_client_jobs(order, order["status"])])


def notify_client_status(order: dict, status: str) -> dict:
    label = STATUS_LABELS.get(status, status)
    msg = status_message(order, status)
    text = f"Bonjour {order['customer']['full_name']},\n\n{msg}\n\nCommande {order['number']} : {label}\n{_items_text(order)}\nTotal : {_fmt(order['total'])}\n\nWMARKET"
    return send_email(
        order.get("email", ""), f"Commande {order['number']} · {label}",
        _wrap(f"Commande {label.lower()}", f"Bonjour {html.escape(order['customer']['full_name'])},<br>{html.escape(msg)}", order,
              # An order entered by the shop for a client without an account has no client space to link to
              f'<p><a href="{site_url()}/compte?tab=commandes" style="color:#111">Suivre mes commandes</a></p>' if order.get("user_id") else ""),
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
    jobs = _shop_jobs(order, f"{word} par le client", alert_text, f"Commande {order['number']} {word} par le client",
                      _wrap(f"Commande {word} par le client", f"Client : {html.escape(order.get('email', ''))}", order,
                            f'<p><a href="{site_url()}/admin" style="color:#111">Ouvrir l\'administration</a></p>'))
    if action == "annulee":
        return _send_all(jobs + _client_jobs(order, "annulee"))
    channels = client_channels(order)
    if "email" in channels:
        jobs.append(lambda: send_email(
            order["email"], f"Commande {order['number']} modifiée",
            _wrap("Commande modifiée", f"Bonjour {html.escape(c['full_name'])},<br>Ta commande a bien été modifiée. "
                  "Nous t'appelons très vite pour la confirmer.", order,
                  f'<p><a href="{site_url()}/compte?tab=commandes" style="color:#111">Suivre mes commandes</a></p>'),
            f"Bonjour {c['full_name']},\n\nTa commande {order['number']} a bien été modifiée.\n{_items_text(order)}\nTotal : {_fmt(order['total'])}\n\nWMARKET"))
    if "whatsapp" in channels:
        jobs.append(lambda: _client_whatsapp(order, "modifiee"))
    return _send_all(jobs)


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


# ---------- Client credit (credits.py) ----------
def _page(title: str, body: str, link: str, label: str) -> str:
    return (f'<div style="font-family:Arial,sans-serif;max-width:560px;margin:auto;color:#111">'
            f'<div style="background:#0a0a0a;color:#FFD300;padding:18px 22px;font-weight:bold;font-size:20px">WMARKET</div>'
            f'<div style="padding:22px;border:1px solid #eee;border-top:0"><h2 style="margin:0 0 6px">{html.escape(title)}</h2>{body}'
            + (f'<p><a href="{html.escape(link)}" style="color:#111">{html.escape(label)}</a></p>' if link else "") + "</div></div>")


def notify_credit(contact: dict, news: dict, order: dict) -> list[dict]:
    """`contact`: name, phone, email, account. `news`: credits.message. Without a template (free text), WhatsApp is left
    to the shop: Meta only lets a business write first with an approved one."""
    jobs, hello = [], f"Bonjour {contact['name']},"
    if email_enabled() and contact["email"]:
        text = html.escape(news["text"]).replace("\n", "<br>")
        link = f"{site_url()}/compte?tab=credits" if contact["account"] else ""
        body = _page(news["title"], f'<p style="color:#444">{html.escape(hello)}<br>{text}</p>', link, "Voir mes crédits")
        jobs.append(lambda: send_email(contact["email"], news["title"], body, f"{hello}\n\n{news['text']}\n\nWMARKET"))
    if whatsapp.enabled() and contact["phone"] and news["template"] and whatsapp_accepted(order):
        jobs.append(lambda: send_logged(contact["phone"], news["template"], news["params"], order=order))
    return _send_all(jobs)


def notify_credit_request(credit: dict) -> list[dict]:
    """E-mail to the shop: a client asks to pay an order later."""
    title, link = f"Demande de crédit {credit['number']} · {credit['order_number']}", f"{site_url()}/admin?tab=credits"
    text = f"{credit['client_name']} · {credit['client_phone']}\nCommande {credit['order_number']} : {_fmt(credit['order_total'])}\n{'En ' + str(credit['split']) + ' fois. ' if credit.get('split') else ''}{credit['message']}"
    body = _page(title, f"<p>{html.escape(text)}</p>".replace("\n", "<br>"), link, "Répondre à la demande")
    return _send_all([lambda to=to: send_email(to, title, body, f"{text}\n\n{link}") for to in admin_emails()] if email_enabled() else [])


def notify_credits_due(due: list) -> list[dict]:
    """Daily e-mail to the shop. `due`: [(credits.view, « rappel » or « retard »)]."""
    late, link = sum(1 for _, kind in due if kind == "retard"), f"{site_url()}/admin?tab=credits"
    day = lambda d: "/".join(reversed(d.split("-")))  # noqa: E731
    lines = [f"{v['number']} · {v['client_name']} · {v['client_phone']} : " + (
        f"{_fmt(v['late_amount'])} en retard depuis le {day(v['late_since'])}" if kind == "retard" else f"{_fmt(v['next_due']['amount'])} avant le {day(v['next_due']['due'])}")
        for v, kind in sorted(due, key=lambda x: -x[0]["late_amount"])]
    title = f"Crédits clients : {late} en retard, {len(due) - late} échéance(s) proche(s)"
    body = _page(title, "<ul>" + "".join(f"<li>{html.escape(x)}</li>" for x in lines) + "</ul>", link, "Ouvrir les crédits")
    return _send_all([lambda to=to: send_email(to, title, body, "\n".join(lines) + f"\n\n{link}") for to in admin_emails()] if email_enabled() else [])


def _preorder_lines(p: dict) -> list[str]:
    return [f"{i['name']}{' · ' + i['option'] if i.get('option') else ''} x{i['qty']}" for i in p["items"]]


def notify_preorder(p: dict, what: str) -> list[dict]:
    """E-mail to the shop: a pre-order arrived, or the client answered the offer."""
    if not email_enabled():
        return []
    c, lines, link = p["customer"], _preorder_lines(p), f"{site_url()}/admin?tab=preorders"
    who = f"{c['full_name']} · {c['phone']} · {c['city']}"
    if p.get("cart_url"):
        lines = [f"Panier {p['site'].capitalize()} : {p['cart_url']}", *lines]
    if (p.get("estimate") or {}).get("total"):
        lines.append(f"Estimation : {_fmt(p['estimate']['total'])}")
    note = f"\nNote : {p['note']}" if p.get("note") else ""
    body = (f'<div style="font-family:Arial,sans-serif;max-width:560px;margin:auto;color:#111"><h2>{html.escape(what)} {p["number"]}</h2>'
            f'<p>{html.escape(who)}</p><ul>{"".join(f"<li>{html.escape(x)}</li>" for x in lines)}</ul><p>{html.escape(note.strip())}</p>'
            f'<p><a href="{html.escape(link)}" style="color:#111">Ouvrir les précommandes</a></p></div>')
    text = f"{what} {p['number']}\n{who}\n" + "\n".join(f"- {x}" for x in lines) + f"{note}\n\n{link}"
    return _send_all([lambda to=to: send_email(to, f"{what} {p['number']}", body, text) for to in admin_emails()])


def notify_offer(p: dict) -> list[dict]:
    """E-mail to the client: the shop's offer on their quote request."""
    if not email_enabled() or not p.get("email"):
        return []
    o, name, link = p["offer"], p["customer"]["full_name"], f"{site_url()}/compte?tab=precommandes"
    prices = ["indisponible" if price is None else _fmt(price * i["qty"]) for price, i in zip(o["prices"], p["items"])]
    eta = "/".join(reversed(o["eta"].split("-")))
    answer = "" if p.get("user_id") else "Pour accepter ou refuser cette offre, contacte-nous par téléphone ou WhatsApp."  # no client space
    lines = list(zip(_preorder_lines(p), prices)) + [("Livraison", _fmt(o["delivery_fee"]) if o["delivery_fee"] else "Gratuite"), ("Total", _fmt(o["total"]))]
    rows = "".join(f'<tr><td style="padding:6px 0">{html.escape(a)}</td><td style="text-align:right;white-space:nowrap">{b}</td></tr>' for a, b in lines)
    body = (f'<div style="font-family:Arial,sans-serif;max-width:560px;margin:auto;color:#111">'
            f'<div style="background:#0a0a0a;color:#FFD300;padding:18px 22px;font-weight:bold;font-size:20px">WMARKET</div>'
            f'<div style="padding:22px;border:1px solid #eee;border-top:0"><h2 style="margin:0 0 6px">Notre offre pour ta demande {p["number"]}</h2>'
            f'<p>Bonjour {html.escape(name)},<br>Voici notre offre. Rien n\'est commandé tant que tu ne l\'as pas acceptée.</p>'
            f'<table style="width:100%;border-collapse:collapse;font-size:14px">{rows}</table><p><b>Réception estimée :</b> {eta}</p>'
            + (f'<p style="white-space:pre-line">{html.escape(o["message"])}</p>' if o["message"] else "")
            + (f"<p><b>{answer}</b></p>" if answer else
               f'<p><a href="{link}" style="background:#FFD300;color:#111;padding:10px 16px;text-decoration:none;font-weight:bold;'
               f'display:inline-block">Accepter ou refuser</a></p>') + "</div></div>")
    text = (f"Bonjour {name},\n\nVoici notre offre pour ta demande {p['number']} :\n" + "\n".join(f"- {a} : {b}" for a, b in lines)
            + f"\nRéception estimée : {eta}\n" + (f"\n{o['message']}\n" if o["message"] else "") + f"\n{answer or 'Accepter ou refuser : ' + link}\n\nWMARKET")
    return [send_email(p["email"], f"Offre pour ta demande {p['number']} · {_fmt(o['total'])}", body, text)]


def notify_low_stock(products: list) -> list[dict]:
    """Daily e-mail to the shop: the products that just went under their alert threshold."""
    n = len(products)
    label = [f"{p.get('name', '')} ({p.get('sku', '')}) : " + (f"{p['stock']} en stock" if (p.get("stock") or 0) > 0 else "épuisé") for p in products]
    link = f"{site_url()}/admin?tab=products"
    rows = "".join(f"<li>{html.escape(x)}</li>" for x in label[:100]) + (f"<li>… et {n - 100} autre(s)</li>" if n > 100 else "")
    body = (f'<div style="font-family:Arial,sans-serif;max-width:560px;margin:auto;color:#111"><h2>{n} produit(s) à réapprovisionner</h2>'
            f'<ul>{rows}</ul><p><a href="{html.escape(link)}">Voir les quantités conseillées</a> (Produits &gt; Stock &gt; À commander)</p></div>')
    text = f"{n} produit(s) à réapprovisionner :\n" + "\n".join(f"- {x}" for x in label) + f"\n\n{link}"
    return _send_all([lambda to=to: send_email(to, f"Stock faible : {n} produit(s)", body, text) for to in admin_emails()])


def notify_new_message(contact: dict) -> list[dict]:
    """A client wrote on WhatsApp: alert the shop by WhatsApp and e-mail (first unread message of the conversation only)."""
    who = contact.get("name") or contact.get("profile") or "Client"
    phone = f"+{contact['phone']}" if contact.get("phone") else "numéro masqué"
    link, text = f"{site_url()}/admin?tab=messages", contact.get("last_text", "")
    subject = " ".join(f"Message WhatsApp de {who}".split())
    body = (f'<div style="font-family:Arial,sans-serif;color:#111"><p><b>{html.escape(who)}</b> · {html.escape(phone)}</p>'
            f'<p>{html.escape(text)}</p><p><a href="{link}" style="color:#111">Répondre dans l\'administration</a></p></div>')
    jobs = [lambda to=to: send_email(to, subject, body, f"{who} · {phone}\n\n{text}\n\n{link}") for to in admin_emails()] if email_enabled() else []
    if whatsapp.enabled():
        jobs += [lambda to=to: send_logged(to, whatsapp.MESSAGE_TEMPLATE, [who, phone, text], shop=True, about=contact["id"])
                 for to in whatsapp.alert_phones() if to != contact.get("phone")]
    return _send_all(jobs)


# ---------- Settings page ----------
def sample_order() -> dict:
    return {"id": "test", "number": "WM-TEST", "user_id": None, "email": "", "status": "confirmee",
            "items": [{"name": "Article de test", "qty": 1, "price": 120, "ref": "P-TEST"}],
            "customer": {"full_name": "Client Test", "phone": "20 000 000", "address": "Adresse de test", "city": "Tunis"},
            "delivery_fee": 7, "total": 127}


def send_test(channel: str) -> list[dict]:
    """A sample message to the shop's own addresses and numbers, never to a client."""
    order = sample_order()
    if channel == "email":
        body = _wrap("Test des notifications", "Les e-mails de WMARKET fonctionnent.", order)
        return _send_all([lambda to=to: send_email(to, "Test des notifications WMARKET", body,
                                                   "Les e-mails de WMARKET fonctionnent.") for to in admin_emails()])
    if channel == "whatsapp_client":
        return _send_all([lambda to=to: _client_whatsapp({**order, "customer": {**order["customer"], "phone": to}}, "confirmee")
                          for to in whatsapp.alert_phones()])
    if whatsapp.enabled() and whatsapp.alert_phones():
        c = order["customer"]
        params = [order["number"], "de test", c["full_name"], c["phone"], address_line(c), "Article de test x1", _fmt(order["total"])]
        return _send_all([lambda to=to: whatsapp.send_template(to, whatsapp.SHOP_TEMPLATE, params) for to in whatsapp.alert_phones()])
    return [send_callmebot("Test des alertes WMARKET : WhatsApp fonctionne.")]


def webhook_url() -> str:
    return f"{site_url()}/api/v1/whatsapp/webhook"


def settings_view() -> dict:
    """State of each channel for the settings page: names of the missing variables, never a secret."""
    statuses, error = whatsapp.template_statuses() if whatsapp.enabled() else ({}, "")
    return {**config(), "email_missing": [n for n in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD") if not _env(n)],
            "whatsapp_missing": whatsapp.missing_settings(), "whatsapp_reception": bool(whatsapp.enabled() and whatsapp.verify_token()),
            "webhook_url": webhook_url(), "webhook_verify_token": whatsapp.verify_token(), "alert_phones": whatsapp.alert_phones(),
            "callmebot": callmebot_enabled(), "templates": [{"name": n, "status": s} for n, s in statuses.items()],
            "templates_error": error}
