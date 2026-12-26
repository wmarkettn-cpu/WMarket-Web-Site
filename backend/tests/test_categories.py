# Categories managed in the back-office
import io

import pytest

try:
    from backend import categories, server
    from backend.tests.mongo_api import ADMIN, CLIENT, PREP, api, ok  # noqa: F401
except ModuleNotFoundError:
    import categories
    import server
    from mongo_api import ADMIN, CLIENT, PREP, api, ok  # noqa: F401

URL = "/api/admin/categories"
SEED_PRODUCTS = server.seed_products  # the fixture replaces it


def slugs(api):
    return [c["slug"] for c in ok(api.get("/api/categories"))]


def test_images_are_safe_in_css():
    assert categories.check_image("/api/files/a/b.webp") and categories.check_image("https://x.tn/a.jpg?w=1") and categories.check_image("") == ""
    for bad in ('/a.jpg") red', "javascript:alert(1)", "http://x.tn/a.jpg", "/a b"):
        with pytest.raises(categories.CategoryError):
            categories.check_image(bad)


def test_the_original_ones_are_kept_and_editable(api):
    assert slugs(api) == ["chaussures", "electronique", "mode", "beaute", "sport"]
    first = ok(api.get(URL))[0]
    ok(api.put(f"{URL}/chaussures", json={**first, "name": "Baskets & Sneakers", "on_home": False}))
    shown = ok(api.get("/api/categories"))[0]
    assert (shown["slug"], shown["name"], shown["on_home"], shown["image"]) == ("chaussures", "Baskets & Sneakers", False, "/chaussures-bg.jpg")
    assert "created_at" not in shown


def test_new_category_used_everywhere(api):
    body = {"name": "Maison & Cuisine", "ar": "دار", "icon": "Sofa", "gendered": True}
    c = ok(api.post(URL, json=body), 201)
    assert c["slug"] == "maisoncuisine" and slugs(api)[-1] == "maisoncuisine"
    p = api.product("Blender", category="maisoncuisine", subcategory="Robots")
    assert ok(api.get("/api/categories"))[-1]["count"] == 1
    assert api.post("/api/admin/products", json={"name": "X", "category": "rien", "price": 1}).status_code == 400
    csv = io.BytesIO("Nom;Prix;Catégorie;Genre\nTasse;12;Maison & Cuisine;femme\n".encode())
    r = ok(api.post("/api/admin/products/import", params={"dry_run": True}, files={"file": ("p.csv", csv)}))
    assert r["rows"][0]["product"]["category"] == "maisoncuisine" and r["rows"][0]["product"]["gender"] == "femme"
    assert api.post(URL, json={"name": "maison  cuisine"}).status_code == 409 and api.post(URL, json={"name": "!!"}).status_code == 400
    assert api.put(f"{URL}/mode", json={"name": "Maison Cuisine"}).status_code == 409
    # the finance report shows its name
    o = api.order((p["id"], 1))
    api.status(o, "livree")
    today = server.today_tn()
    assert ok(api.get("/api/admin/finance/report", params={"start": today, "end": today}))["categories"][0]["name"] == "Maison & Cuisine"


def test_order(api):
    now = slugs(api)
    ok(api.put(f"{URL}/order", json={"slugs": now[::-1]}))
    assert slugs(api) == now[::-1]
    assert api.put(f"{URL}/order", json={"slugs": now[1:]}).status_code == 409


def test_delete_moves_the_products_archived_included(api):
    a, b = api.product("A", category="sport"), api.product("B", category="sport")
    api.set("products", {"id": b["id"]}, {"status": "archived", "is_deleted": True})
    sport = next(c for c in ok(api.get(URL)) if c["slug"] == "sport")
    assert (sport["products"], sport["archived"]) == (1, 1)
    r = api.delete(f"{URL}/sport")
    assert r.status_code == 409 and "2 produit" in r.json()["detail"]
    assert api.delete(f"{URL}/sport", params={"move_to": "sport"}).status_code == 400
    assert api.delete(f"{URL}/sport", params={"move_to": "nope"}).status_code == 404
    assert ok(api.delete(f"{URL}/sport", params={"move_to": "mode"}))["moved"] == 2
    assert "sport" not in slugs(api) and ok(api.get(f"/api/admin/products/{a['id']}"))["category"] == "mode"
    api.run(categories.seed, server.db)  # next start: it does not come back
    assert "sport" not in slugs(api) and api.delete(f"{URL}/sport").status_code == 404
    for s in ("chaussures", "electronique", "beaute"):
        ok(api.delete(f"{URL}/{s}"))
    assert api.delete(f"{URL}/mode").status_code == 409  # the last one


def test_subcategories_renamed_merged_and_removed(api):
    ids = [api.product(n, category="mode", subcategory=s)["id"] for n, s in (("A", "Sac"), ("B", "Sacs"), ("C", "Montres"))]
    other = api.product("D", category="sport", subcategory="Sac")
    sub = f"{URL}/mode/subcategories"
    assert ok(api.patch(sub, json={"old": "Sac", "new": " Sacs "}))["products"] == 1
    ok(api.patch(sub, json={"old": "Montres"}))
    mode = next(c for c in ok(api.get(URL)) if c["slug"] == "mode")
    assert mode["subcategories"] == [{"name": "Sacs", "products": 2}] and mode["products"] == 3 and ids
    assert ok(api.get(f"/api/admin/products/{other['id']}"))["subcategory"] == "Sac"
    assert api.patch(sub, json={"old": "Rien", "new": "X"}).status_code == 404


def test_only_who_manages_products(api):
    for who in (PREP, CLIENT):
        assert api.as_(who).get(URL).status_code == 403 and api.post(URL, json={"name": "Xyz"}).status_code == 403


def test_an_emptied_category_does_not_bring_demo_products(api):
    api.product("Sac")  # no shoes left
    api.run(SEED_PRODUCTS)
    assert ok(api.get("/api/admin/products"))["total"] == 1
