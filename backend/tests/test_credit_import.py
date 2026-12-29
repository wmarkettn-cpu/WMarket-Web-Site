# Credits taken from the shop's former Excel file: preview, import, second import, refused lines
import io

try:
    from backend import server
    from backend.tests.mongo_api import ADMIN, CLIENT, PREP, api, ok  # noqa: F401
except ModuleNotFoundError:
    import server
    from mongo_api import ADMIN, CLIENT, PREP, api, ok  # noqa: F401

URL = "/api/admin/credits"
CREDITS = [["Ali Ben", "20 715 795", "Nike", "01/03/2026", 280, 190, 90, "Non payé"], ["Ali Ben", "20 715 795", "Polo", "02/03/2026", 270, 0, 270, "Non payé"],
           ["Mona", "", "Tommy", "05/02/2026", 60, 60, 0, "Payé"], ["TOTAL", "", "", "", 610, 250, 360, ""]]
ADVANCES = [["Ali Ben", "Nike", "01/03/2026", 100, "Avance initiale"], ["Ali Ben", "Nike", "04/03/2026", 90, "En espèces"],
            ["Mona", "Tommy", "06/02/2026", 60, ""], ["TOTAL", "", "", 250, ""]]
CLIENTS = [["Ali Ben", "20 715 795", 550, 190, 360], ["Mona", "", 60, 60, 0], ["Walid", "+216 23 942 433", 0, 0, 0], ["TOTAL", "", 610, 250, 360]]


def book(credits=CREDITS, advances=ADVANCES, clients=CLIENTS):
    import xlsxwriter

    buf = io.BytesIO()
    wb = xlsxwriter.Workbook(buf, {"in_memory": True})
    for name, head, lines in (("Crédits", ["Client", "Téléphone", "Article", "Date", "Prix", "Avance", "Reste", "Statut"], credits),
                              ("Avances", ["Client", "Article", "Date", "Montant", "Note"], advances),
                              ("Clients", ["Client", "Téléphone", "Total achats", "Total avancé", "Reste total"], clients)):
        ws = wb.add_worksheet(name)
        for r, line in enumerate([head, *lines]):
            ws.write_row(r, 0, line)
    wb.close()
    return buf.getvalue()


def send(api, data, dry=False, code=200):
    return ok(api.post(f"{URL}/import", params={"dry_run": dry}, files={"file": ("credits.xlsx", data)}), code)


def test_preview_then_import_then_again(api):
    p = send(api, book(), dry=True)
    assert (p["new"], p["payments"], p["amount"], p["paid"], p["balance"], p["new_clients"], p["errors"]) == (3, 3, 610, 250, 360, 3, 0)
    assert ok(api.get(URL))["total"] == 0 and ok(api.get(f"{URL}/clients")) == []
    assert send(api, book())["imported"] == 3
    r = ok(api.get(URL))
    assert (r["stats"]["granted"], r["stats"]["paid"], r["stats"]["balance"], r["counts"]["active"], r["counts"]["soldee"], r["counts"]["retard"]) == (610, 250, 360, 2, 1, 0)
    assert {m["month"]: (m["granted"], m["paid"]) for m in r["stats"]["by_month"] if m["granted"]} == {"2026-02": (60, 60), "2026-03": (550, 190)}
    assert {c["name"]: c["balance"] for c in ok(api.get(f"{URL}/clients"))} == {"Ali Ben": 360, "Mona": 0, "Walid": 0}
    again = send(api, book())
    assert (again["imported"], again["existing"], again["new_clients"]) == (0, 3, 0) and len(ok(api.get(f"{URL}/clients"))) == 3
    assert ok(api.get("/api/admin/orders")) == []


def test_an_imported_credit_lives_like_any_other(api):
    send(api, book())
    nike = ok(api.get(URL, params={"q": "nike"}))["items"][0]
    c = ok(api.get(f"{URL}/{nike['id']}"))
    assert (c["order"], c["article"], c["created_at"][:10], [(p["amount"], p["method"], p["balance_after"]) for p in c["payments"]]) == (
        None, "Nike", "2026-03-01", [(100, "autre", 180), (90, "especes", 90)])
    for path in ("pdf", f"payments/{c['payments'][0]['id']}/receipt"):
        assert api.get(f"{URL}/{c['id']}/{path}").content[:4] == b"%PDF"
    assert api.get(f"{URL}/clients/{c['client_id']}/statement").content[:4] == b"%PDF" and api.get(f"{URL}/export").status_code == 200
    ok(api.post(f"{URL}/{c['id']}/message", json={"rev": c["rev"], "kind": "libre", "text": "Bonjour"}))
    c = ok(api.post(f"{URL}/{c['id']}/payments", json={"rev": c["rev"], "amount": 90, "date": server.today_tn(), "method": "especes"}), 201)
    assert (c["status"], c["balance"]) == ("soldee", 0)
    assert send(api, book())["imported"] == 0  # paid since: still not taken again
    polo = ok(api.get(URL, params={"q": "polo"}))["items"][0]
    assert ok(api.post(f"{URL}/{polo['id']}/cancel", json={"rev": polo["rev"], "reason": "erreur"}))["status"] == "annulee"


def test_joins_the_file_of_the_same_phone(api):
    f = ok(api.post(f"{URL}/clients", json={"name": "Ali B.", "phone": "+216 20715795", "user_id": None}), 201)
    p = send(api, book(), dry=True)
    assert p["new_clients"] == 2 and p["rows"][0]["joins"] == "Ali B."
    send(api, book())
    assert {c["client_id"] for c in ok(api.get(URL, params={"q": "20715795"}))["items"]} == {f["id"]}


def test_lines_that_do_not_add_up_are_left_out(api):
    lines = [["A1", "", "Sac", "01/03/2026", 100, 20, 80, ""], ["B1", "", "Sac", "01/03/2026", 100, 0, 90, ""], ["C1", "", "Sac", "31/02/2026", 100, 0, 100, ""],
             ["D1", "", "Sac", "01/03/2090", 100, 0, 100, ""], ["E1", "", "Sac", "01/03/2026", 100, 0, 100, ""]]
    p = send(api, book(lines, [["Z", "Inconnu", "01/03/2026", 5, ""]], []))
    assert (p["imported"], p["errors"], len(p["warnings"])) == (1, 4, 1)
    assert "Avances" in send(api, book(lines), dry=True)["rows"][0]["error"]


def test_refused_files_and_people(api):
    send(api, b"nope", code=400)
    api.as_(PREP)
    send(api, book(), code=403)
    api.as_(CLIENT)
    send(api, book(), code=403)
