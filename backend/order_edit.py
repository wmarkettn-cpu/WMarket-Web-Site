"""Articles of an order changed by the shop: a forgotten article, another quantity or size, a line taken off.

- A line already ordered keeps its price; an article added is sold at today's price. Everything else is worked out again by
  server.edit_order_items: delivery, promo code, the shop's discount, loyalty points, stock, what is left to collect.
- The shop can add a product no longer on sale. An article already sold (`sold`) had left the stock without an order: its units are
  written back in the stock then taken by the order, so the stock left does not move and a cancellation or a return works as usual.
- Refused when the money no longer depends on the order: cancelled, collected, or with a parcel whose amount would be wrong.
- `orders.edits`: every change (lines, totals, reason, who, when), internal. It is kept out of `history`, whose « livree » entries
  give the day of the sale.
"""
from typing import Callable, Dict, List

try:
    from backend.settlements import money, now_iso
except ModuleNotFoundError:
    from settlements import money, now_iso

MAX_LINES = 100


class EditError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status, self.detail = status, detail


def label(i: dict) -> str:
    return f"{i['name']} ({i['option']})" if i.get("option") else i["name"]


def check_open(o: dict) -> None:
    if o["status"] == "annulee":
        raise EditError(409, "Cette commande est annulée")
    if o.get("cash_collected"):
        raise EditError(409, "Cette commande est encaissée : annule d'abord l'encaissement")


def new_items(o: dict, lines: List[dict], make: Callable[[str, int, str], dict]) -> List[dict]:
    """The lines of the order after the change. `lines`: {index, qty, option} for a line of the order, {product_id, qty, option} for
    a new one. `make`: the order line of a product at today's price."""
    old, kept, out = o["items"], set(), []
    for x in lines:
        k = x.get("index")
        if k is None:
            out.append(make(x["product_id"], x["qty"], x["option"]))
            continue
        if k >= len(old) or k in kept:
            raise EditError(400, "Ligne de commande inconnue")
        kept.add(k)
        if x["qty"] < (old[k].get("returned_qty") or 0):
            raise EditError(409, f"{old[k]['name']} : {old[k]['returned_qty']} unité(s) déjà retournée(s), la quantité ne peut pas être plus basse")
        out.append({**old[k], "qty": x["qty"], "option": x["option"]})
    if o.get("returns") and len(kept) < len(old):  # the returns are written by line number
        raise EditError(409, "Des articles de cette commande ont été retournés : passe par « Retour d'articles » pour en retirer")
    return out


def changes(o: dict, lines: List[dict], items: List[dict]) -> List[str]:
    """What the change does, in words."""
    out, kept = [], {}
    for x, i in zip(lines, items):
        if x.get("index") is None:
            out.append(f"Ajouté : {i['qty']} × {label(i)}" + (" · déjà vendu, stock inchangé" if x.get("sold") else ""))
        else:
            kept[x["index"]] = i
    for k, was in enumerate(o["items"]):
        i = kept.get(k)
        if i is None:
            out.append(f"Retiré : {was['qty']} × {label(was)}")
            continue
        if i["qty"] != was["qty"]:
            out.append(f"{label(i)} : {was['qty']} → {i['qty']}")
        if i["option"] != (was.get("option") or ""):
            out.append(f"{was['name']} : {was.get('option') or 'sans option'} → {i['option'] or 'sans option'}")
    return out


def gone(lines: List[dict]) -> Dict[str, int]:
    """{product id: units} of the articles added that had already left the stock."""
    out: Dict[str, int] = {}
    for x in lines:
        if x.get("index") is None and x.get("sold"):
            out[x["product_id"]] = out.get(x["product_id"], 0) + x["qty"]
    return out


def moves(before: Dict[str, int], after: Dict[str, int]) -> Dict[str, int]:
    """{product id: units}: put back in stock (+) or taken from it (−), from what the order held and will hold."""
    return {p: n for p in {*before, *after} if (n := before.get(p, 0) - after.get(p, 0))}


def entry(o: dict, done: List[str], total: float, reason: str, by: str) -> dict:
    return {"at": now_iso(), "by": by, "changes": done, "total_before": o["total"], "total_after": money(total), "reason": reason}
