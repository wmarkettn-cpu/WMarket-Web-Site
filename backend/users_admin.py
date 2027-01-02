"""Back-office user management: roles and permissions, account suspension, internal notes,
per-client figures and the audit log of administrative actions (collection admin_audit).

Roles, from the most to the least powerful:
- superadmin: everything an admin does, plus staff management (grant or take back the admin and
  super admin roles, suspend an admin), the site / loyalty / carrier configuration and the audit log.
- admin: the daily back-office (catalogue, orders, shipping, reviews, loyalty accounts, finances) and the
  client accounts (suspend, internal note), but not the roles.
- preparateur: orders, shipping, returns and stock moves.
- service_client: orders, WhatsApp and reviews; loyalty accounts read only.
  Neither of these two ever receives purchase prices, margins or finances (finance.view).
- member: a client.
"""
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import HTTPException

ROLES = ["superadmin", "admin", "preparateur", "service_client", "member"]
DEFAULT_ROLE = "member"
STAFF = ("superadmin", "admin", "preparateur", "service_client")
RANK = {r: len(ROLES) - i for i, r in enumerate(ROLES)}

# What each permission allows, in the words of the back-office (shown in Admin > Utilisateurs)
PERMISSION_LABELS = {
    "admin.access": "Ouvrir l'administration et consulter la liste des produits",
    "orders.manage": "Commandes et précommandes : saisie, statut, note, adresse, suivi, offres",
    "orders.discount": "Remise sur une commande, avec ses documents",
    "shipping.manage": "Livraisons : expéditions et enlèvements First Delivery",
    "stock.manage": "Stock : retours, réceptions, inventaire, pertes, réapprovisionnement",
    "messages.manage": "Conversations WhatsApp",
    "reviews.manage": "Modération des avis",
    "loyalty.view": "Voir les comptes fidélité",
    "loyalty.manage": "Créer un compte fidélité, corriger des points",
    "products.manage": "Créer, modifier, importer et supprimer des produits",
    "promos.manage": "Codes promo",
    "credits.manage": "Crédits clients : fiches, accords, paiements, relances, plafonds",
    "finance.view": "Prix d'achat, bons de commande, encaissements, dépenses et bénéfices",
    "expenses.approve": "Dépenses : valider ou refuser, régler le circuit de validation",
    "users.view": "Voir les utilisateurs, leurs commandes et leur historique",
    "users.manage_members": "Suspendre / réactiver un client, note interne",
    "users.manage_staff": "Nommer ou retirer un admin / super admin, suspendre un admin",
    "users.audit": "Journal d'activité de l'administration",
    "settings.manage": "Paramètres du site (thème, apparence)",
    "loyalty.settings": "Règles du programme de fidélité (paliers, seuil)",
    "carrier.config": "Configuration du transporteur (token, options)",
    "orders.delete": "Supprimer définitivement une commande et ses dépendances, ou une précommande",
    "credits.delete": "Supprimer définitivement un crédit et ses paiements",
}
PERMISSIONS = {
    "superadmin": list(PERMISSION_LABELS),
    "admin": ["admin.access", "orders.manage", "orders.discount", "shipping.manage", "stock.manage", "messages.manage", "reviews.manage",
              "loyalty.view", "loyalty.manage", "products.manage", "promos.manage", "credits.manage", "finance.view",
              "users.view", "users.manage_members"],
    "preparateur": ["admin.access", "orders.manage", "shipping.manage", "stock.manage"],
    "service_client": ["admin.access", "orders.manage", "messages.manage", "reviews.manage", "loyalty.view"],
    "member": [],
}

AUDIT_ACTIONS = ("user.role", "user.block", "user.unblock", "user.note", "user.sync", "user.superadmin_bootstrap",
                 "settings.update", "loyalty.settings", "carrier.config", "order.delete",
                 "loyalty.adjust", "loyalty.account_create",
                 "product.create", "product.update", "product.status", "product.delete", "product.import", "product.announce", "product.analyze", "file.upload",
                 "purchase.create", "purchase.update", "purchase.products", "purchase.delete",
                 "order.create", "order.items", "order.status", "order.note", "order.delivery", "order.returns", "auth.mfa_denied",
                 "stock.receive", "stock.adjust", "stock.inventory", "settlement.settings", "settlement.create", "settlement.delete",
                 "closing.create", "closing.delete", "closing.correction", "closing.paid", "closing.unpaid", "order.collected", "order.discount", "expense.create", "expense.update", "expense.decision", "expense.settings", "expense.delete", "promo.create", "promo.update", "promo.delete",
                 "category.create", "category.update", "category.delete",
                 "credit.client_message", "credit.campaign", "credit.create", "credit.attach", "credit.detach", "credit.accept", "credit.refuse", "credit.plan", "credit.payment", "credit.payment_cancel", "credit.waive", "credit.cancel", "credit.delete",
                 "credit.file_delete", "credit.client", "credit.settings", "credit.import",
                 "preorder.create", "preorder.status", "preorder.note", "preorder.offer", "preorder.items", "preorder.pricing", "preorder.delete",
                 "whatsapp.command_denied", "whatsapp.delete")
SEEN_EVERY = timedelta(minutes=10)
SORTS = ("new", "old", "name", "orders", "spent", "active")
PAGE_MAX = 100


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def effective_role(role, retired: Optional[dict] = None) -> str:
    role = (retired or {}).get(role, role)
    return role if role in ROLES else DEFAULT_ROLE


def permissions_for(role) -> list:
    return list(PERMISSIONS.get(effective_role(role), []))


def has(member: dict, permission: str) -> bool:
    return permission in permissions_for(member.get("role"))


def is_staff(member: dict) -> bool:
    return effective_role(member.get("role")) in STAFF


def assignable_roles(actor: dict) -> list:
    """Roles the actor may give: only a super admin changes roles (staff management)."""
    return list(ROLES) if has(actor, "users.manage_staff") else []


def due(last: Optional[str], every: timedelta, now: Optional[datetime] = None) -> bool:
    """Whether an ISO date is missing, unreadable or older than `every`."""
    if not last:
        return True
    try:
        return (now or datetime.now(timezone.utc)) - datetime.fromisoformat(last) >= every
    except (TypeError, ValueError):
        return True


def seen_due(member: dict, now: Optional[datetime] = None) -> bool:
    """last_seen_at is refreshed at most every 10 minutes, not on every request."""
    return due(member.get("last_seen_at"), SEEN_EVERY, now)


# ---------- Rules ----------
def check_can_act(actor: dict, target: dict) -> None:
    """Nobody acts on their own account; staff accounts need users.manage_staff, client ones users.manage_members."""
    if actor["user_id"] == target["user_id"]:
        raise HTTPException(status_code=400, detail="Action impossible sur ton propre compte")
    needed = "users.manage_staff" if is_staff(target) else "users.manage_members"
    if not has(actor, needed):
        raise HTTPException(status_code=403, detail="Réservé au super admin" if needed == "users.manage_staff" else "Not allowed")


def check_role_change(actor: dict, target: dict, role: str, active_superadmins: int) -> None:
    if role not in ROLES:
        raise HTTPException(status_code=400, detail="Rôle inconnu")
    check_can_act(actor, target)
    if role not in assignable_roles(actor):
        raise HTTPException(status_code=403, detail="Réservé au super admin")
    if effective_role(target.get("role")) == "superadmin" and role != "superadmin" and active_superadmins <= 1:
        raise HTTPException(status_code=409, detail="Il faut garder au moins un super admin actif")


def check_block(actor: dict, target: dict, blocked: bool, active_superadmins: int) -> None:
    check_can_act(actor, target)
    if (blocked and effective_role(target.get("role")) == "superadmin" and not target.get("blocked")
            and active_superadmins <= 1):
        raise HTTPException(status_code=409, detail="Il faut garder au moins un super admin actif")


# ---------- Listing ----------
def user_filter(env_filter: dict, q: Optional[str] = None, role: Optional[str] = None,
                status: Optional[str] = None) -> dict:
    parts = [env_filter]
    if role == "member":  # unknown or missing roles count as clients
        parts.append({"role": {"$nin": list(STAFF)}})
    elif role == "staff":
        parts.append({"role": {"$in": list(STAFF)}})
    elif role in ROLES:
        parts.append({"role": role})
    if status == "blocked":
        parts.append({"blocked": True})
    elif status == "active":
        parts.append({"blocked": {"$ne": True}})
    if q and q.strip():
        rx = {"$regex": re.escape(q.strip()[:80]), "$options": "i"}
        parts.append({"$or": [{"email": rx}, {"name": rx}, {"phone": rx}, {"user_id": rx}]})
    return parts[0] if len(parts) == 1 else {"$and": parts}


async def order_stats(db, user_ids: Optional[list] = None) -> dict:
    """Per client: number of orders, cancelled ones, amount spent (cancelled orders excluded), last order."""
    match = {"user_id": {"$in": user_ids}} if user_ids is not None else {}
    pipeline = [
        {"$match": match},
        {"$group": {
            "_id": "$user_id",
            "orders": {"$sum": 1},
            "cancelled": {"$sum": {"$cond": [{"$eq": ["$status", "annulee"]}, 1, 0]}},
            "delivered": {"$sum": {"$cond": [{"$eq": ["$status", "livree"]}, 1, 0]}},
            "spent": {"$sum": {"$cond": [{"$ne": ["$status", "annulee"]}, "$total", 0]}},
            "last_order_at": {"$max": "$created_at"},
        }},
    ]
    return {s["_id"]: s async for s in db.orders.aggregate(pipeline)}


async def balances(db, user_ids: list) -> dict:
    docs = await db.loyalty_accounts.find({"user_id": {"$in": user_ids}}, {"_id": 0, "user_id": 1, "balance": 1}).to_list(len(user_ids) or 1)
    return {d["user_id"]: d.get("balance", 0) for d in docs}


def row(u: dict, stats: Optional[dict] = None, balance: Optional[int] = None) -> dict:
    s = stats or {}
    return {
        "user_id": u["user_id"], "email": u.get("email", ""), "name": u.get("name", ""), "phone": u.get("phone", ""),
        "role": effective_role(u.get("role")), "blocked": bool(u.get("blocked")),
        "blocked_reason": u.get("blocked_reason", ""), "blocked_at": u.get("blocked_at"),
        "created_at": u.get("created_at"), "last_seen_at": u.get("last_seen_at"),
        "has_note": bool((u.get("admin_note") or "").strip()),
        "orders": s.get("orders", 0), "cancelled": s.get("cancelled", 0), "delivered": s.get("delivered", 0),
        "spent": round(s.get("spent", 0) or 0, 3), "last_order_at": s.get("last_order_at"),
        "loyalty_balance": balance,
    }


def sort_rows(rows: list, sort: str) -> list:
    key = {
        "new": lambda r: r["created_at"] or "",
        "old": lambda r: r["created_at"] or "",
        "name": lambda r: (r["name"] or r["email"] or "").lower(),
        "orders": lambda r: (r["orders"], r["spent"]),
        "spent": lambda r: (r["spent"], r["orders"]),
        "active": lambda r: r["last_seen_at"] or "",
    }[sort if sort in SORTS else "new"]
    return sorted(rows, key=key, reverse=sort not in ("old", "name"))


async def list_users(db, env_filter: dict, q=None, role=None, status=None, sort="new", page=1, limit=25) -> dict:
    people = await db.users.find(user_filter(env_filter, q, role, status), {"_id": 0}).to_list(10000)
    stats = await order_stats(db, [p["user_id"] for p in people])
    rows = sort_rows([row(p, stats.get(p["user_id"])) for p in people], sort)
    limit = max(1, min(limit, PAGE_MAX))
    pages = max(1, -(-len(rows) // limit))
    page = max(1, min(page, pages))
    items = rows[(page - 1) * limit: page * limit]
    bal = await balances(db, [r["user_id"] for r in items])
    for r in items:
        r["loyalty_balance"] = bal.get(r["user_id"])
    return {"users": items, "total": len(rows), "page": page, "pages": pages, "limit": limit}


async def export_users(db, env_filter: dict, q=None, role=None, status=None, sort="new") -> list:
    people = await db.users.find(user_filter(env_filter, q, role, status), {"_id": 0}).to_list(10000)
    stats = await order_stats(db, [p["user_id"] for p in people])
    rows = sort_rows([row(p, stats.get(p["user_id"])) for p in people], sort)
    bal = await balances(db, [r["user_id"] for r in rows])
    for r in rows:
        r["loyalty_balance"] = bal.get(r["user_id"])
    return rows


async def summary(db, flt: dict) -> dict:
    """The figures of the accounts of this filter (user_filter)."""
    since = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
    by_role = {r: 0 for r in ROLES}
    async for g in db.users.aggregate([{"$match": flt}, {"$group": {"_id": "$role", "n": {"$sum": 1}}}]):
        by_role[effective_role(g["_id"])] += g["n"]
    return {
        "total": sum(by_role.values()), "by_role": by_role,
        "blocked": await db.users.count_documents({"$and": [flt, {"blocked": True}]}),
        "new_30d": await db.users.count_documents({"$and": [flt, {"created_at": {"$gte": since}}]}),
        "active_30d": await db.users.count_documents({"$and": [flt, {"last_seen_at": {"$gte": since}}]}),
    }


async def active_superadmins(db, env_filter: dict) -> int:
    return await db.users.count_documents({**env_filter, "role": "superadmin", "blocked": {"$ne": True}})


# ---------- Audit log ----------
def _actor(actor: Optional[dict]) -> dict:
    if not actor:
        return {"actor_id": "system", "actor_email": "system", "actor_role": "system"}
    return {"actor_id": actor.get("user_id", ""), "actor_email": actor.get("email") or "admin",
            "actor_role": effective_role(actor.get("role"))}


async def log(db, actor: Optional[dict], action: str, target: Optional[dict] = None, details: Optional[dict] = None) -> dict:
    doc = {"id": str(uuid.uuid4()), "at": now_iso(), "action": action, **_actor(actor),
           "target_id": (target or {}).get("user_id"), "target_email": (target or {}).get("email", ""),
           "details": details or {}}
    await db.admin_audit.insert_one(dict(doc))
    return doc


async def audit_list(db, target_id: Optional[str] = None, action: Optional[str] = None, actor_id: Optional[str] = None,
                     page: int = 1, limit: int = 50) -> dict:
    f = {}
    if target_id:
        f["target_id"] = target_id
    if action:
        f["action"] = action
    if actor_id:
        f["actor_id"] = actor_id
    limit = max(1, min(limit, PAGE_MAX))
    total = await db.admin_audit.count_documents(f)
    pages = max(1, -(-total // limit))
    page = max(1, min(page, pages))
    items = await db.admin_audit.find(f, {"_id": 0}).sort("at", -1).skip((page - 1) * limit).limit(limit).to_list(limit)
    return {"items": items, "total": total, "page": page, "pages": pages}
