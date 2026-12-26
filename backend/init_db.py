"""Create the WMARKET database on MongoDB (Atlas or local).

Creates the collections, builds the indexes and inserts the starter products
(only if the products collection is empty). Safe to run several times.

Usage (from the backend/ folder):
    python init_db.py

Connection settings come from MONGO_URL and DB_NAME
(backend/.env.local first, then backend/.env, then the environment).
"""
import asyncio

from server import ACTIVE, shop_categories, INDEXES, client, db, ensure_indexes, migrate_product_catalog, migrate_product_gender, seed_products

COLLECTIONS = ["products", "orders", "users", "files", "addresses", "wishlist", "loyalty_accounts", "loyalty_transactions", "order_reviews", "notifications", "admin_audit", "purchase_orders", "wa_contacts", "wa_messages"]


async def main() -> None:
    await client.admin.command("ping")
    print(f"Connected. Database: {db.name}")

    existing = set(await db.list_collection_names())
    for name in COLLECTIONS:
        if name not in existing:
            await db.create_collection(name)
            print(f"  created collection {name}")

    await ensure_indexes()
    for name in INDEXES:
        names = [ix["name"] async for ix in db[name].list_indexes()]
        print(f"  indexes on {name}: {', '.join(names)}")

    await shop_categories.seed(db)
    await seed_products()
    print(f"  gender field added to {await migrate_product_gender()} products")
    print(f"  catalogue fields (status, SKU, promotion…) added to {await migrate_product_catalog()} products")
    print(f"  products (not archived): {await db.products.count_documents(ACTIVE)}")
    for c in await shop_categories.load(db):
        n = await db.products.count_documents({"category": c["slug"], **ACTIVE})
        print(f"    {c['slug']}: {n}")
    for name in ("orders", "users", "files", "addresses", "wishlist", "loyalty_accounts", "loyalty_transactions", "order_reviews", "notifications", "admin_audit", "purchase_orders", "wa_contacts", "wa_messages"):
        print(f"  {name}: {await db[name].count_documents({})}")
    print("Done.")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    finally:
        client.close()
