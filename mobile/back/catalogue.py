"""The catalogue as the app shows it: one card per model, its sizes together, filters and pages.

On the site every size is a product of its own, with its own stock. The grouping rule is the one of the site
(frontend/src/lib/variants.js and filters.js): change both together.
"""
import re
import unicodedata

LETTERS = ["XXS", "XS", "S", "M", "L", "XL", "XXL", "2XL", "XXXL", "3XL", "4XL"]
PRICES = [(0, 100), (100, 200), (200, 300), (300, 500), (500, float("inf"))]
GENDERS = [("homme", "Homme"), ("femme", "Femme"), ("enfant", "Enfant"), ("unisexe", "Unisexe")]
SORTS = ("new", "price_asc", "price_desc")
# What a card needs: the descriptions stay on the product page
CARD_FIELDS = ("id", "name", "brand", "category", "price", "old_price", "stock", "condition", "gender", "featured", "created_at")


def norm(s) -> str:
    s = "".join(c for c in unicodedata.normalize("NFKD", str(s or "")) if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s.lower()).strip()


def brand_key(s) -> str:
    """« U.S. Polo Assn » and « U.S. Polo Assn. » are one brand."""
    return re.sub(r"[^\w]|_", "", norm(s))


def group_key(p: dict) -> str:
    return "|".join([p.get("category") or "", norm(p.get("brand")), norm(p.get("name")), p.get("condition") or "neuf", p.get("gender") or ""])


def size_rank(size: str) -> tuple:
    if re.fullmatch(r"\d+([.,]\d+)?", size):
        return 0, float(size.replace(",", ".")), ""
    return (1, LETTERS.index(size.upper()), "") if size.upper() in LETTERS else (2, 0, norm(size))


def sizes_of(variants: list) -> list:
    """[{size, product_id, available}]; a size offered by several variants points to one in stock."""
    found = {}
    for p in variants:
        for size in p.get("options") or []:
            available = (p.get("stock") or 0) > 0
            if size not in found or (available and not found[size]["available"]):
                found[size] = {"size": size, "product_id": p["id"], "available": available}
    return sorted(found.values(), key=lambda s: size_rank(s["size"]))


def group(products: list) -> list:
    """Lists of variants, in the order in which each model first appears."""
    groups = {}
    for p in products:
        groups.setdefault(group_key(p), []).append(p)
    return list(groups.values())


def price_key(p: dict) -> str:
    return next(str(low) for low, high in PRICES if low <= p["price"] < high)


def price_label(low, high) -> str:
    return f"Moins de {high} DT" if low == 0 else f"{low} DT et plus" if high == float("inf") else f"{low} – {high} DT"


def _gender(p, wanted):
    g = p.get("gender")
    return bool(wanted & {g}) or (g == "unisexe" and bool(wanted & {"homme", "femme"}))


# criterion -> does this product pass, given the set of ticked values?
TESTS = {
    "category": lambda p, v: p.get("category") in v,
    "subcategory": lambda p, v: (p.get("subcategory") or "").strip() in v,
    "gender": _gender,
    "size": lambda p, v: (p.get("stock") or 0) > 0 and bool(v & set(p.get("options") or [])),
    "brand": lambda p, v: brand_key(p.get("brand")) in v,
    "price": lambda p, v: price_key(p) in v,
    "condition": lambda p, v: ("occasion" if p.get("condition") == "occasion" else "neuf") in v,
    "promo": lambda p, v: bool(p.get("old_price")),
    "stock": lambda p, v: (p.get("stock") or 0) > 0,
}


def passes(p: dict, filters: dict, skip: str = "") -> bool:
    return all(TESTS[k](p, v) for k, v in filters.items() if v and k != skip)


def matches(p: dict, q: str) -> bool:
    """Every word typed is found somewhere, whatever the accents and the order."""
    text = norm(" ".join(str(p.get(k) or "") for k in ("name", "name_ar", "brand", "sku", "subcategory")))
    return all(w in text for w in norm(q).split())


def card(variants: list, hits: list = None) -> dict:
    """`hits`: the variants that answer the filters; the card shows one of them, in stock if possible."""
    hits = hits or variants
    p = next((v for v in hits if (v.get("stock") or 0) > 0), hits[0])
    return {**{k: p.get(k) for k in CARD_FIELDS}, "image": (p.get("images") or [""])[0], "sizes": sizes_of(variants),
            "ids": [v["id"] for v in variants], "sold_out": all((v.get("stock") or 0) <= 0 for v in variants)}


def facets(groups: list, filters: dict) -> list:
    """The criteria worth showing, with the number of models behind each choice (the other criteria kept)."""
    everything = [p for g in groups for p in g]

    def spelling(field, key):
        out = {}
        for p in everything:
            label = str(p.get(field) or "").strip()
            if label:
                out.setdefault(key(label), label)
        return sorted(out.items(), key=lambda o: norm(o[1]))

    sizes = sorted({o for p in everything if (p.get("stock") or 0) > 0 for o in p.get("options") or []}, key=size_rank)
    choices = [
        ("subcategory", "Type", spelling("subcategory", str)),
        ("gender", "Genre", GENDERS),
        ("size", "Taille / Pointure", [(s, s) for s in sizes]),
        ("brand", "Marque", spelling("brand", brand_key)),
        ("price", "Prix", [(str(a), price_label(a, b)) for a, b in PRICES]),
        ("condition", "État", [("neuf", "Neuf"), ("occasion", "Occasion")]),
        ("promo", "Promotions", [("1", "En promotion")]),
        ("stock", "Disponibilité", [("1", "En stock")]),
    ]
    out = []
    for key, label, options in choices:
        ticked = filters.get(key) or set()
        rows = [{"value": v, "label": name, "count": sum(any(TESTS[key](p, {v}) and passes(p, filters, key) for p in g) for g in groups)}
                for v, name in options]
        rows = [r for r in rows if r["count"] or r["value"] in ticked]
        if rows and (key != "condition" or len(rows) > 1 or ticked):
            out.append({"key": key, "label": label, "options": rows})
    return out


def search(products: list, q: str = "", filters: dict = None, sort: str = "new", page: int = 1, limit: int = 20) -> dict:
    """`products`: newest first. Sold-out models come last in the default order, as they can only be pre-ordered."""
    filters = {k: set(v) for k, v in (filters or {}).items() if v}
    found = [p for p in products if matches(p, q)] if q.strip() else products
    scope = [p for p in found if passes(p, {"category": filters.get("category")})]
    cards = []
    for variants in group(found):
        hits = [p for p in variants if passes(p, filters)]
        if hits:
            cards.append(card(variants, hits))
    if sort == "new":
        cards.sort(key=lambda c: c["sold_out"])
    else:
        cards.sort(key=lambda c: c["price"], reverse=sort == "price_desc")
    start = (page - 1) * limit
    return {"items": cards[start:start + limit], "total": len(cards), "page": page, "pages": max(1, -(-len(cards) // limit)),
            "facets": facets(group(scope), {k: v for k, v in filters.items() if k != "category"}) if page == 1 else []}
