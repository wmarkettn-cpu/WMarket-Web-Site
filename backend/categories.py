"""Shop categories (collection categories), managed in Admin > Produits > Catégories.

- `slug` is what products, filters and links keep: it is chosen at creation and never changes, only the name does.
- While the collection is empty (first start, database unreachable at start-up) the original categories below are used.
- Sub-categories are the free text of the products: renaming or removing one rewrites its products.
- A category is deleted with its products moved to another one: a product never points to a missing category.
"""
import re
from datetime import datetime, timezone
from typing import Dict, List, Optional

from pymongo import UpdateOne
from pymongo.errors import DuplicateKeyError

try:
    from backend.product_import import norm
except ModuleNotFoundError:
    from product_import import norm

NEW = {"ar": "", "icon": "Tag", "description": "", "image": "", "image_y": 50, "wide": False, "gendered": False, "on_home": True}
DEFAULTS = [{**NEW, **c, "position": i} for i, c in enumerate([
    {"slug": "chaussures", "name": "Chaussures", "ar": "أحذية", "icon": "Footprints", "image": "/chaussures-bg.jpg", "image_y": 60, "wide": True,
     "gendered": True, "description": "Sneakers de grandes marques, jamais portées ou en occasion contrôlée."},
    {"slug": "electronique", "name": "Électronique", "ar": "إلكترونيك", "icon": "Headphones", "image": "/cat-electronique.webp",
     "description": "Casques, montres connectées et gadgets du quotidien, garantis."},
    {"slug": "mode", "name": "Mode & Accessoires", "ar": "موضة", "icon": "Shirt", "image": "/cat-mode.webp", "gendered": True,
     "description": "Sacs, lunettes et accessoires pour compléter chaque look."},
    {"slug": "beaute", "name": "Beauté & Parfums", "ar": "جمال", "icon": "Sparkles", "image": "/cat-beaute.webp", "image_y": 40,
     "description": "Parfums et coffrets soin pour elle et pour lui."},
    {"slug": "sport", "name": "Sport & Loisirs", "ar": "رياضة", "icon": "Dumbbell", "image": "/cat-sport.webp", "image_y": 70,
     "description": "Équipement pour s'entraîner à la maison ou en salle."},
])]


class CategoryError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status, self.detail = status, detail


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


async def load(db) -> List[dict]:
    """The categories, in the order of the shop."""
    found = await db.categories.find({}, {"_id": 0, "updated_at": 0, "created_at": 0}).sort([("position", 1), ("name", 1)]).to_list(200)
    return [{**NEW, **c} for c in found] or [dict(c) for c in DEFAULTS]


async def seed(db) -> int:
    """Stores the original categories once, so that they can be edited. A deleted one never comes back."""
    if await db.categories.count_documents({}):
        return 0
    # upsert: two instances starting together store them once
    await db.categories.bulk_write([UpdateOne({"slug": c["slug"]}, {"$setOnInsert": {**c, "created_at": now_iso()}}, upsert=True) for c in DEFAULTS])
    return len(DEFAULTS)


async def listing(db) -> List[dict]:
    """The categories with their products (archived ones apart) and their sub-categories."""
    subs: Dict[str, List[dict]] = {}
    totals: Dict[str, dict] = {}
    async for d in db.products.aggregate([{"$group": {
            "_id": {"c": "$category", "s": {"$ifNull": ["$subcategory", ""]}}, "all": {"$sum": 1},
            "n": {"$sum": {"$cond": [{"$or": [{"$eq": ["$status", "archived"]}, {"$eq": ["$is_deleted", True]}]}, 0, 1]}}}}]):
        c, s = d["_id"].get("c"), d["_id"]["s"]
        t = totals.setdefault(c, {"products": 0, "archived": 0})
        t["products"] += d["n"]
        t["archived"] += d["all"] - d["n"]
        if s and d["n"]:
            subs.setdefault(c, []).append({"name": s, "products": d["n"]})
    return [{**c, **totals.get(c["slug"], {"products": 0, "archived": 0}),
             "subcategories": sorted(subs.get(c["slug"], []), key=lambda s: s["name"].lower())} for c in await load(db)]


async def find(db, slug: str) -> dict:
    c = await db.categories.find_one({"slug": slug}, {"_id": 0})
    if not c:
        raise CategoryError(404, "Catégorie introuvable")
    return c


async def check_name(db, name: str, exclude: Optional[str] = None) -> str:
    key = norm(name)
    if not key:
        raise CategoryError(400, "Le nom doit contenir des lettres ou des chiffres")
    # The Excel import finds a category by its name or its slug: two of them must not look the same
    if any(key in (norm(c["name"]), norm(c["slug"])) for c in await load(db) if c["slug"] != exclude):
        raise CategoryError(409, f"Une catégorie « {name} » existe déjà")
    return key


async def create(db, fields: dict) -> dict:
    await seed(db)
    slug = (await check_name(db, fields["name"]))[:40]
    last = await db.categories.find_one({}, {"_id": 0, "position": 1}, sort=[("position", -1)])
    doc = {**fields, "slug": slug, "position": (last or {}).get("position", -1) + 1, "created_at": now_iso()}
    try:
        await db.categories.insert_one(dict(doc))
    except DuplicateKeyError:
        raise CategoryError(409, f"Une catégorie « {fields['name']} » existe déjà")
    return doc


async def update(db, slug: str, fields: dict) -> dict:
    await seed(db)
    await find(db, slug)
    await check_name(db, fields["name"], exclude=slug)
    await db.categories.update_one({"slug": slug}, {"$set": {**fields, "updated_at": now_iso()}})
    return await find(db, slug)


async def reorder(db, slugs: List[str]) -> None:
    await seed(db)
    if sorted(slugs) != sorted(c["slug"] for c in await load(db)):
        raise CategoryError(409, "La liste des catégories a changé : recharge la page")
    await db.categories.bulk_write([UpdateOne({"slug": s}, {"$set": {"position": i}}) for i, s in enumerate(slugs)])


async def delete(db, slug: str, move_to: Optional[str]) -> dict:
    """Returns the deleted category and how many products were moved."""
    await seed(db)
    c = await find(db, slug)
    if await db.categories.count_documents({}) == 1:
        raise CategoryError(409, "Le site doit garder au moins une catégorie")
    if move_to == slug:
        raise CategoryError(400, "Choisis une autre catégorie pour recevoir les produits")
    if move_to:
        await find(db, move_to)
    elif n := await db.products.count_documents({"category": slug}):
        raise CategoryError(409, f"Cette catégorie contient {n} produit(s), archivés compris : choisis où les déplacer")
    await db.categories.delete_one({"slug": slug})  # first: no new product can enter it while the others move
    moved = 0
    if move_to:
        moved = (await db.products.update_many({"category": slug}, {"$set": {"category": move_to, "updated_at": now_iso()}})).modified_count
    return {"name": c["name"], "moved": moved}


async def rename_sub(db, slug: str, old: str, new: str) -> int:
    """`new` may be another sub-category (they are merged) or empty (the products keep none)."""
    await find(db, slug)
    res = await db.products.update_many({"category": slug, "subcategory": old}, {"$set": {"subcategory": new, "updated_at": now_iso()}})
    if not res.matched_count:
        raise CategoryError(404, "Sous-catégorie introuvable")
    return res.matched_count


def check_image(url: str) -> str:
    """A file of the site or an https address, safe inside a CSS url()."""
    if url and not re.fullmatch(r"(/|https://)[^\s\"'()<>\\]+", url):
        raise CategoryError(400, "Adresse d'image invalide")
    return url
