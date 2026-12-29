"""Mon espace client > Tableau de bord: the figures of one account (GET /api/me/summary).

- Purchases: delivered orders, delivery included, less the returned articles. An order on its way is counted apart.
- Credit: the credits granted (credits.statistics). `None` when the client never had one.
"""
try:
    from backend import credits
    from backend.settlements import cash_due, money
except ModuleNotFoundError:
    import credits
    from settlements import cash_due, money

OPEN = ("en_attente", "confirmee", "en_preparation", "expediee")
FIELDS = {"_id": 0, "id": 1, "number": 1, "status": 1, "created_at": 1, "total": 1, "credit.amount": 1, "loyalty_discount": 1, "promo_discount": 1, "admin_discount": 1,
          "items.price": 1, "items.qty": 1, "items.returned_qty": 1}


def discount(order: dict) -> float:
    return (order.get("loyalty_discount") or 0) + (order.get("promo_discount") or 0) + (order.get("admin_discount") or 0)


def bought(order: dict) -> float:
    """The total of an order, less what was returned (the discount is spread over the articles)."""
    items = order.get("items") or []
    gross = sum(i["price"] * i["qty"] for i in items)
    back = sum(i["price"] * (i.get("returned_qty") or 0) for i in items)
    return money((order.get("total") or 0) - (back * (1 - min(1, discount(order) / gross)) if back else 0))


def purchases(orders: list) -> dict:
    """`orders`: newest first."""
    done = [o for o in orders if o["status"] == "livree"]
    coming = [o for o in orders if o["status"] in OPEN]
    return {"total": money(sum(bought(o) for o in done)), "delivered": len(done), "saved": money(sum(discount(o) for o in done)),
            "open": len(coming), "open_due": money(sum(cash_due(o) for o in coming)),
            "recent": [{k: o[k] for k in ("id", "number", "status", "created_at", "total")} for o in orders[:3]]}


def credit(found: list, today: str):
    views = [credits.view(c, today) for c in found]
    asked = sum(1 for v in views if v["status"] == "demande")
    s = credits.statistics(views, today)
    if not s["count"] and not asked:
        return None
    # The next date to pay, with what falls that day on every credit
    dues = [v["next_due"] for v in views if v["status"] == "active" and v["next_due"]]
    first = min((d["due"] for d in dues), default=None)
    return {**{k: s[k] for k in ("granted", "paid", "waived", "balance", "late", "active", "rate")}, "requests": asked,
            "next_due": {"due": first, "amount": money(sum(d["amount"] for d in dues if d["due"] == first))} if first else None}


async def summary(db, user_id: str, today: str) -> dict:
    orders = await db.orders.find({"user_id": user_id}, FIELDS).sort("created_at", -1).to_list(None)
    found = await db.credits.find({"user_id": user_id}, {"_id": 0, "history": 0}).to_list(None)
    return {"purchases": purchases(orders), "credit": credit(found, today)}
