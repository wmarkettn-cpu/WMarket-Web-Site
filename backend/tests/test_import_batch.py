# Import in bulk: column mapping, duplicates, partial failures and reports
import json

try:
    from backend import product_import as pi
    from backend.tests.mongo_api import PREP, api, ok  # noqa: F401
except ModuleNotFoundError:
    import product_import as pi
    from mongo_api import PREP, api, ok  # noqa: F401

URL = "/api/admin/products/import"


def send(api, text, dry_run=False, mapping=None, code=200, number="", **params):
    data = {"mapping": json.dumps(mapping) if mapping is not None else "", "number": number}
    return ok(api.post(URL, params={"dry_run": dry_run, **params}, data=data, files={"file": ("f.csv", text.encode())}), code)


def get(api, pid):
    return ok(api.get(f"/api/admin/products/{pid}"))


def test_columns_of_unknown_and_known_files():
    h, cols = pi.columns_of([["Liste 2026"], ["Bezeichnung", "Preis", ""], ["Sac", "10", "x"]])
    assert h == 1 and [(c["title"], c["sample"], c["field"]) for c in cols] == [("Bezeichnung", "Sac", ""), ("Preis", "10", ""), ("", "x", "")]
    h, cols = pi.columns_of([["Nom", "Prix", "Tarif"], ["Sac", "10", "9"]])
    assert h == 0 and [c["field"] for c in cols] == ["name", "price", ""]


def test_mapping_by_hand_then_saved(api):
    text = "Bezeichnung;Preis;Gruppe\nSac;10;mode\nBad;;mode\n"
    r = send(api, text, dry_run=True)
    assert r["missing"] == ["name", "price"] and not r["rows"] and len(r["headers"]) == 3
    send(api, text, code=400)
    chosen = {"0": "name", "1": "price", "2": "category"}
    r = send(api, text, dry_run=True, mapping=chosen)
    assert [x["action"] for x in r["rows"]] == ["create", "error"] and r["report"] is None
    assert send(api, text, mapping=chosen)["created"] == 1
    for bad in ({"0": "name", "1": "name"}, {"0": "is_deleted"}, ["x"]):
        send(api, text, mapping=bad, code=400)

    body = {"name": " Grossiste  A ", "columns": [{"title": "Bezeichnung", "field": "name"}, {"title": "x", "field": ""}]}
    m = ok(api.post(f"{URL}/mappings", json=body))
    assert m["name"] == "Grossiste A" and len(m["columns"]) == 1
    ok(api.post(f"{URL}/mappings", json={**body, "columns": [{"title": "Preis", "field": "price"}]}))  # same name: replaced
    assert [(x["id"], x["columns"][0]["field"]) for x in ok(api.get(f"{URL}/mappings"))] == [(m["id"], "price")]
    assert api.post(f"{URL}/mappings", json={**body, "columns": [{"title": "x", "field": "zz"}]}).status_code == 400
    ok(api.delete(f"{URL}/mappings/{m['id']}"))
    assert api.delete(f"{URL}/mappings/{m['id']}").status_code == 404


def test_duplicates_skipped_updated_or_added_to_the_stock(api):
    p = api.product("Sac", sku="S-1", price=100, stock=5, purchase_price=60, brand="Nike", promo_price=80)
    old = api.product("Vieux", sku="S-9")
    ok(api.patch(f"/api/admin/products/{old['id']}/status", json={"status": "archived"}))
    text = "Reference;Nom;Prix;Marque;Stock;Prix achat;Categorie\ns-1;Sac neuf;120;;3;80;\nS-1;Encore;1;;1;1;mode\nS-9;Vieux;5;;1;1;mode\nN-1;Neuf;50;;2;20;mode\n"

    r = send(api, text, duplicates="skip")
    assert [x["result"] for x in r["report"]["rows"]] == ["skip", "error", "skip", "create"]
    assert get(api, p["id"])["name"] == "Sac" and r["report"]["counts"] == {"created": 1, "updated": 0, "restocked": 0, "skipped": 2, "failed": 1}
    names = {x["name"]: x["product_id"] for x in r["report"]["rows"] if x["result"] in ("create", "skip")}
    assert all(get(api, pid) for pid in names.values()) and [x["product_id"] for x in r["report"]["rows"] if x["result"] == "error"] == [None]

    r = send(api, text.replace("N-1", "N-2"), duplicates="update")
    assert [x["action"] for x in r["rows"]] == ["update", "error", "error", "create"]
    x = get(api, p["id"])
    assert (x["name"], x["price"], x["brand"], x["stock"], x["purchase_price"], x["promo_price"], x["category"]) == ("Sac neuf", 120, "Nike", 5, 80, 80, "mode")

    r = send(api, "Reference;Quantite;Prix achat\nS-1;5;100\nX-1;5;1\nN-1;;\n", duplicates="stock")
    assert [x["action"] for x in r["rows"]] == ["stock", "error", "error"] and r["purchase_order"] is None
    x = get(api, p["id"])
    assert (x["stock"], x["purchase_price"], x["price"]) == (10, 90, 120)  # weighted average of 5 at 80 and 5 at 100
    assert ok(api.get("/api/admin/stock/moves", params={"reason": "reception"}))["items"][0]["note"] == "Import f.csv"


def test_an_update_that_breaks_a_rule_is_reported(api):
    api.product("Sac", sku="S-1", price=100, promo_price=80)
    r = send(api, "Reference;Prix\nS-1;70\n", dry_run=True, duplicates="update")
    assert r["rows"][0]["action"] == "error" and "promotionnel" in r["rows"][0]["errors"][0]


def test_reports_are_kept_and_nothing_saved_leaves_no_order(api):
    r = send(api, "Nom;Prix;Categorie\nA;;mode\n")
    assert r["created"] == 0 and r["purchase_order"] is None and not ok(api.get("/api/admin/purchase-orders"))["items"]
    r = send(api, "Nom;Prix;Categorie\nA;5;mode\n" + "B" * 100 + ";5;mode\n", number="LOT")
    listed = ok(api.get(f"{URL}/reports"))
    assert len(listed) == 2 and "rows" not in listed[0] and listed[0]["purchase_order"]["reference"] == "LOT" and listed[0]["by"] == "admin@x.tn"
    assert len(ok(api.get(f"{URL}/reports/{r['report']['id']}"))["rows"]) == 2
    assert api.get(f"{URL}/reports/x").status_code == 404
    assert api.as_(PREP).get(f"{URL}/reports").status_code == 403
