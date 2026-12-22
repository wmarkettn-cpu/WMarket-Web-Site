# Transporteur First Delivery (FD-01 … FD-09): rules, then the flows on an in-memory MongoDB and a fake carrier
import asyncio
import copy
import re

import pytest
from pymongo.errors import DuplicateKeyError

try:
    from backend import first_delivery as fd
except ModuleNotFoundError:
    import first_delivery as fd

MISSING = object()


# ---------- In-memory MongoDB stand-in ----------
def _get(doc, path):
    for part in path.split("."):
        if isinstance(doc, dict) and part in doc:
            doc = doc[part]
        else:
            return MISSING
    return doc


def _set(doc, path, value):
    *parents, last = path.split(".")
    for part in parents:
        doc = doc.setdefault(part, {})
    doc[last] = value


def _eq(v, cond):
    return (v is MISSING and cond is None) or v == cond


def _match(doc, flt):
    for path, cond in flt.items():
        if path == "$or":
            if not any(_match(doc, c) for c in cond):
                return False
            continue
        v = _get(doc, path)
        if isinstance(cond, dict) and any(k.startswith("$") for k in cond):
            for op, arg in cond.items():
                if op == "$in" and not any(_eq(v, a) for a in arg):
                    return False
                if op == "$nin" and any(_eq(v, a) for a in arg):
                    return False
                if op == "$gte" and (v is MISSING or v is None or v < arg):
                    return False
                if op == "$lte" and (v is MISSING or v is None or v > arg):
                    return False
                if op == "$ne" and _eq(v, arg):
                    return False
                if op == "$exists" and (v is not MISSING) != arg:
                    return False
                if op == "$type" and not isinstance(v, str):
                    return False
                if op == "$regex" and (not isinstance(v, str) or not re.search(arg, v)):
                    return False
        elif not _eq(v, cond):
            return False
    return True


class Res:
    def __init__(self, matched=0, modified=0, upserted=0):
        self.matched_count, self.modified_count, self.upserted_count = matched, modified, upserted


class Cursor:
    def __init__(self, docs):
        self.docs = docs

    def sort(self, key, direction=1):
        keys = key if isinstance(key, list) else [(key, direction)]
        for k, d in reversed(keys):
            self.docs.sort(key=lambda doc: str(doc.get(k)), reverse=d < 0)
        return self

    def skip(self, n):
        self.docs = self.docs[n:]
        return self

    async def to_list(self, n):
        return self.docs[:n]


class Collection:
    def __init__(self, unique=()):
        self.docs, self.unique = [], unique

    def _check(self, doc, ignore=None):
        for f in self.unique:
            v = doc.get(f)
            if v is not None and any(d is not ignore and d.get(f) == v for d in self.docs):
                raise DuplicateKeyError(f"dup {f}")

    def _apply(self, doc, update, inserting=False):
        new = copy.deepcopy(doc)
        for path, v in update.get("$set", {}).items():
            _set(new, path, copy.deepcopy(v))
        for path in update.get("$unset", {}):
            new.pop(path, None)
        for path, v in update.get("$inc", {}).items():
            cur = _get(new, path)
            _set(new, path, (0 if cur is MISSING else cur) + v)
        for path, v in update.get("$push", {}).items():
            cur = _get(new, path)
            cur = [] if cur is MISSING else cur
            if isinstance(v, dict) and "$each" in v:
                cur = cur + v["$each"]
                if "$slice" in v:
                    cur = cur[v["$slice"]:]
            else:
                cur = cur + [v]
            _set(new, path, cur)
        self._check(new, ignore=None if inserting else doc)
        if not inserting:
            doc.clear()
            doc.update(new)
        return new

    async def find_one(self, flt, projection=None, sort=None):
        d = next((d for d in self.docs if _match(d, flt)), None)
        return copy.deepcopy(d) if d else None

    def find(self, flt=None, projection=None):
        return Cursor([copy.deepcopy(d) for d in self.docs if _match(d, flt or {})])

    async def count_documents(self, flt):
        return sum(1 for d in self.docs if _match(d, flt))

    async def insert_one(self, doc):
        self._check(doc)
        self.docs.append(copy.deepcopy(doc))

    def _upsert(self, flt, update):
        base = {k: v for k, v in flt.items() if not isinstance(v, dict) and not k.startswith("$")}
        new = self._apply(base, update, inserting=True)
        self.docs.append(new)
        return new

    async def update_one(self, flt, update, upsert=False):
        d = next((d for d in self.docs if _match(d, flt)), None)
        if d is None:
            if upsert:
                self._upsert(flt, update)
                return Res(upserted=1)
            return Res()
        self._apply(d, update)
        return Res(1, 1)

    async def update_many(self, flt, update):
        hits = [d for d in self.docs if _match(d, flt)]
        for d in hits:
            self._apply(d, update)
        return Res(len(hits), len(hits))

    async def find_one_and_update(self, flt, update, projection=None, return_document=None, upsert=False):
        d = next((d for d in self.docs if _match(d, flt)), None)
        if d is None:
            if upsert:
                self._upsert(flt, update)
            return None
        self._apply(d, update)
        return copy.deepcopy(d)

    async def delete_one(self, flt):
        d = next((d for d in self.docs if _match(d, flt)), None)
        if d is not None:
            self.docs.remove(d)

    async def bulk_write(self, ops, ordered=True):
        added = 0
        for op in ops:
            res = await self.update_one(op._filter, op._doc, upsert=op._upsert)
            added += res.upserted_count
        return Res(upserted=added)


class FakeDB:
    def __init__(self):
        self.settings = Collection()
        self.carrier_rate = Collection(unique=("_id",))
        self.carrier_logs = Collection()
        self.carrier_localities = Collection()
        self.shipments = Collection(unique=("id", "active_order_id", "barcode"))
        self.orders = Collection(unique=("id",))
        self.pickups = Collection(unique=("pickup_id",))


class Carrier:
    """Fake First Delivery: `routes[(method, path)] = fn(body) -> (status, data)` or raises."""

    def __init__(self):
        self.calls, self.routes, self.next_barcode = [], {}, 683375045000
        self.routes[("POST", "/create")] = self._create
        self.routes[("GET", "/localities")] = lambda body: (200, {"status": 200, "isError": False, "result": LOCALITIES})

    def _create(self, body):
        self.next_barcode += 1
        return 201, {"status": 201, "isError": False, "result": {"barCode": str(self.next_barcode), "link": "https://x/print?q=1"}}

    def __call__(self, method, url, headers, body, timeout):
        path = url.replace(fd.DEFAULT_API_URL, "")
        self.calls.append({"method": method, "path": path, "headers": headers, "body": copy.deepcopy(body)})
        return self.routes[(method, path)](body)

    def paths(self):
        return [c["path"] for c in self.calls]


TOKEN = "secret-token-1234567890"
LOCALITIES = [
    {"locality_id": 1, "locality_name": "Ain Drahem", "delegation_name": "Ain Drahem", "governorate_name": "Jendouba"},
    {"locality_id": 2, "locality_name": "Sousse Medina", "delegation_name": "Sousse", "governorate_name": "Sousse"},
    {"locality_id": 3, "locality_name": "Le Kef Ville", "delegation_name": "Kef Est", "governorate_name": "Kef"},
]


def run(coro):
    return asyncio.run(coro)


def order(oid="o1", status="confirmee", locality_id=2, city="Sousse", total=58.0, number=None):
    return {"id": oid, "number": number or f"WM-{oid}", "status": status, "total": total,
            "customer": {"full_name": "Sami Ben Salah", "phone": "+216 20 123 456", "city": city, "address": "Rue 1, Imm. B",
                         "postal_code": "4000", "delegation": "", "locality": "", "locality_id": locality_id, "note": "Appeler avant"},
            "items": [{"name": "Nike Air", "option": "42", "qty": 2, "price": 25}], "delivery": None}


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("FIRST_DELIVERY_TOKEN", TOKEN)
    monkeypatch.delenv("SECRETS_ENCRYPTION_KEY", raising=False)
    db, carrier = FakeDB(), Carrier()
    db.settings.docs.append({"_id": fd.SETTINGS_ID, "enabled": True})
    db.carrier_localities.docs = [{"carrier": fd.CARRIER, "locality_id": l["locality_id"], "locality_name": l["locality_name"],
                                   "delegation_name": l["delegation_name"], "governorate_name": l["governorate_name"],
                                   "gov_key": fd.gov_key(l["governorate_name"]), "active": True} for l in LOCALITIES]
    return db, carrier


def client(db, carrier):
    return run(fd.make_client(db, carrier))


# ---------- Pure rules ----------
def test_gouvernorat_names_match_whatever_the_spelling():
    assert fd.gov_key("Le Kef") == fd.gov_key("Kef") == fd.gov_key("KEF")
    assert fd.gov_key("La Manouba") == fd.gov_key("Manouba")
    assert fd.gov_key("Gabès") == fd.gov_key("Gabes") and fd.gov_key("Médenine") == fd.gov_key("Medenine")
    assert fd.gov_key("Ben Arous") == fd.gov_key("ben-arous")
    assert fd.gov_key("Sousse") != fd.gov_key("Sfax")


def test_states_from_code_or_label():
    assert fd.state_of(0) == (0, "En attente") and fd.state_of("2") == (2, "Livré")
    assert fd.state_of("en attente") == (0, "En attente") and fd.state_of("Livre") == (2, "Livré")
    assert fd.state_of("Nouvel état") == (None, "Nouvel état") and fd.state_of(None) == (None, "")


def test_phone_is_8_digits():
    assert fd.phone_digits("+216 20 123 456") == "20123456" == fd.phone_digits("0021620123456") == fd.phone_digits("20 123 456")


def test_only_confirmed_orders_with_a_valid_locality_can_ship():
    loc = {"locality_id": 2, "locality_name": "Sousse Medina", "governorate_name": "Sousse", "active": True}
    assert fd.order_problems(order(), loc) == []
    assert "La commande doit être confirmée" in fd.order_problems(order(status="en_attente"), loc)
    assert any("manquante" in p for p in fd.order_problems(order(locality_id=None), None))
    assert any("ne correspond pas" in p for p in fd.order_problems(order(city="Sfax"), loc))
    assert any("999" in p for p in fd.order_problems(order(total=1200), loc))
    bad = order()
    bad["customer"]["phone"] = "123"
    assert any("Téléphone" in p for p in fd.order_problems(bad, loc))


def test_payload_is_prefilled_from_the_order():
    loc = {"locality_id": 2, "locality_name": "Sousse Medina", "governorate_name": "Sousse"}
    p = fd.build_payload(order(), loc, {"fragile": True}, {"open_parcel_default": True})
    assert p["Client"] == {"nom": "Sami Ben Salah", "locality_id": 2, "gouvernerat": "Sousse", "ville": "Sousse Medina",
                           "adresse": "Rue 1, Imm. B, 4000", "telephone": "20123456", "telephone2": ""}
    prod = p["Produit"]
    assert prod["prix"] == 58.0 and prod["nombreArticle"] == 2 and prod["designation"].startswith("WM-o1 | Nike Air 42 x2")
    assert prod["commentaire"] == "Appeler avant" and prod["estFragile"] == "oui" and prod["ouvrirColis"] == "oui"


def test_api_url_must_be_the_carrier():
    assert fd.check_api_url("") == fd.DEFAULT_API_URL
    for bad in ("http://www.firstdeliverygroup.com/api/v2", "https://evil.example/api/v2"):
        with pytest.raises(fd.CarrierError):
            fd.check_api_url(bad)


# ---------- FD-01: configuration and token ----------
def test_token_saved_encrypted_and_never_returned(monkeypatch):
    monkeypatch.delenv("FIRST_DELIVERY_TOKEN", raising=False)
    monkeypatch.delenv("SECRETS_ENCRYPTION_KEY", raising=False)
    db = FakeDB()
    with pytest.raises(fd.CarrierError):  # no encryption key: refused rather than stored in clear
        run(fd.save_config(db, {"token": TOKEN}, "admin"))
    with pytest.raises(fd.CarrierError):  # cannot enable without a token
        run(fd.save_config(db, {"enabled": True}, "admin"))
    monkeypatch.setenv("SECRETS_ENCRYPTION_KEY", "k" * 32)
    out = run(fd.save_config(db, {"token": TOKEN, "enabled": True}, "admin"))
    stored = db.settings.docs[0]
    assert TOKEN not in str(stored) and TOKEN not in str(out)
    assert out["token_set"] and out["token_source"] == "db" and out["token_hint"] == "…7890" and out["enabled"]
    assert fd.token_of(run(fd.load_config(db))) == TOKEN
    monkeypatch.setenv("SECRETS_ENCRYPTION_KEY", "another-key")  # key rotated: the old token is flagged unreadable
    assert run(fd.load_config(db)) and fd.public_config(run(fd.load_config(db)))["token_unreadable"]


def test_disabled_carrier_refuses_calls(env):
    db, carrier = env
    db.settings.docs[0]["enabled"] = False
    with pytest.raises(fd.CarrierError) as e:
        client(db, carrier)
    assert e.value.status == 503
    assert run(fd.test_connection(db, carrier))["ok"]  # the connection test works while disabled


def test_calls_are_logged_without_the_token(env):
    db, carrier = env
    db.orders.docs.append(order())
    run(fd.create_shipment(db, client(db, carrier), "o1", "admin"))
    assert carrier.calls[0]["headers"]["Authorization"] == f"Bearer {TOKEN}"
    log = db.carrier_logs.docs[-1]
    assert log["operation"] == "create" and log["ok"] and log["http_status"] == 201 and TOKEN not in str(log)


# ---------- FD-02: localities ----------
def test_sync_localities_upserts_and_retires(env):
    db, carrier = env
    db.carrier_localities.docs.append({"carrier": fd.CARRIER, "locality_id": 99, "locality_name": "Old", "delegation_name": "",
                                       "governorate_name": "Tunis", "gov_key": "tunis", "active": True})
    out = run(fd.sync_localities(db, client(db, carrier)))
    assert out["count"] == 3
    old = next(d for d in db.carrier_localities.docs if d["locality_id"] == 99)
    assert old["active"] is False  # kept for the addresses that use it, but no longer offered
    assert [l["locality"] for l in run(fd.list_localities(db, "Le Kef"))] == ["Le Kef Ville"]


def test_address_locality_must_be_in_its_gouvernorat(env):
    db, _ = env
    assert run(fd.check_locality(db, 2, "Sousse")) == 2
    assert run(fd.check_locality(db, None, "Sousse")) is None
    for lid, gov in ((2, "Sfax"), (404, "Sousse")):
        with pytest.raises(fd.CarrierError) as e:
            run(fd.check_locality(db, lid, gov))
        assert e.value.status == 400


# ---------- FD-03: shipment creation, retries, no duplicates ----------
def test_create_saves_barcode_without_touching_order_status(env):
    db, carrier = env
    db.orders.docs.append(order())
    s = run(fd.create_shipment(db, client(db, carrier), "o1", "admin"))
    assert s["status"] == "sent" and s["barcode"] == "683375045001" and s["state_label"] == "En attente"
    assert s["print_link"] == "https://x/print?q=1" and s["history"][0]["source"] == "create"
    o = db.orders.docs[0]
    assert o["status"] == "confirmee" and o["shipment"]["barcode"] == "683375045001"
    assert o["delivery"]["carrier"] == "First Delivery" and o["delivery"]["tracking_number"] == "683375045001"


def test_double_click_never_creates_two_shipments(env):
    db, carrier = env
    db.orders.docs.append(order())
    c = client(db, carrier)
    first = run(fd.create_shipment(db, c, "o1", "admin"))
    again = run(fd.create_shipment(db, c, "o1", "admin"))
    assert again["already"] and again["barcode"] == first["barcode"]
    assert carrier.paths().count("/create") == 1 and len(db.shipments.docs) == 1


def test_create_while_another_is_sending_is_refused(env):
    db, carrier = env
    db.orders.docs.append(order())
    db.shipments.docs.append({"id": "s0", "order_id": "o1", "order_number": "WM-o1", "active_order_id": "o1", "status": "sending",
                              "sending_since": fd.now_iso(), "updated_at": fd.now_iso(), "created_at": fd.now_iso()})
    with pytest.raises(fd.CarrierError) as e:
        run(fd.create_shipment(db, client(db, carrier), "o1", "admin"))
    assert e.value.status == 409 and carrier.paths() == []


def test_unconfirmed_order_is_not_sent(env):
    db, carrier = env
    db.orders.docs.append(order(status="en_attente"))
    with pytest.raises(fd.CarrierError) as e:
        run(fd.create_shipment(db, client(db, carrier), "o1", "admin"))
    assert e.value.status == 400 and carrier.paths() == [] and db.shipments.docs == []


def test_carrier_refusal_is_kept_and_order_untouched_then_retry_works(env):
    db, carrier = env
    db.orders.docs.append(order())
    carrier.routes[("POST", "/create")] = lambda b: (400, {"status": 400, "isError": True, "message": "Le gouvernorat est invalide"})
    with pytest.raises(fd.CarrierError):
        run(fd.create_shipment(db, client(db, carrier), "o1", "admin"))
    s = db.shipments.docs[0]
    assert s["status"] == "failed" and "gouvernorat" in s["last_error"]["message"] and s["retryable"] is False
    assert db.orders.docs[0]["status"] == "confirmee" and db.orders.docs[0]["shipment"]["status"] == "failed"
    assert db.carrier_logs.docs[-1]["ok"] is False
    carrier.routes[("POST", "/create")] = carrier._create
    s = run(fd.create_shipment(db, client(db, carrier), "o1", "admin"))
    assert s["status"] == "sent" and s["attempts"] == 2 and len(db.shipments.docs) == 1


def test_timeout_after_sending_is_checked_at_carrier_before_resending(env):
    db, carrier = env
    db.orders.docs.append(order())

    def timeout(body):
        raise fd.AmbiguousError("read timeout")
    carrier.routes[("POST", "/create")] = timeout
    with pytest.raises(fd.CarrierError) as e:
        run(fd.create_shipment(db, client(db, carrier), "o1", "admin"))
    assert e.value.ambiguous and db.shipments.docs[0]["status"] == "unknown" and db.shipments.docs[0]["retryable"]
    # The carrier did create it: the retry finds it by the order number instead of creating a second one
    carrier.routes[("POST", "/filter")] = lambda b: (200, {"status": 200, "isError": False, "result": {
        "CurrentPage": 1, "TotalPages": 1, "TotalCount": 1,
        "Items": [{"barCode": "683300000777", "state": "En attente", "Product": {"designation": "WM-o1 | Nike Air 42 x2"}}]}})
    db.carrier_rate.docs.clear()
    s = run(fd.create_shipment(db, client(db, carrier), "o1", "system"))
    assert s["reconciled"] and s["barcode"] == "683300000777"
    assert carrier.paths().count("/create") == 1


def test_not_sent_error_is_retried_automatically_later(env):
    db, carrier = env
    db.orders.docs.append(order())

    def down(body):
        raise fd.NotSentError("connection refused")
    carrier.routes[("POST", "/create")] = down
    with pytest.raises(fd.CarrierError):
        run(fd.create_shipment(db, client(db, carrier), "o1", "admin"))
    s = db.shipments.docs[0]
    assert s["status"] == "failed" and s["retryable"] and s["next_retry_at"] > fd.now_iso()
    carrier.routes[("POST", "/create")] = carrier._create
    assert run(fd.retry_due(db, client(db, carrier)))["due"] == 0  # not yet due
    db.shipments.docs[0]["next_retry_at"] = "2000-01-01T00:00:00+00:00"
    assert run(fd.retry_due(db, client(db, carrier)))["sent"] == 1 and db.shipments.docs[0]["status"] == "sent"


# ---------- FD-04: bulk creation ----------
def test_bulk_limits_and_per_order_results(env):
    db, carrier = env
    with pytest.raises(fd.CarrierError):
        run(fd.bulk_create(db, client(db, carrier), [f"o{i}" for i in range(101)], "admin"))
    db.orders.docs += [order("o1"), order("o2"), order("o3"), order("o4", status="en_attente")]

    def bulk(body):
        assert len(body) == 3
        return 207, {"status": 207, "isError": False, "result": {"link": "https://x/bulk-print", "barCodes": [
            {"index": 0, "barCode": "111111111111"}, {"index": 2, "barCode": "333333333333"}]},
            "errors": [{"Client": body[1]["Client"], "Produit": body[1]["Produit"],
                        "errors": {"isError": True, "message": "Le gouvernorat 'x' est invalide"}}]}
    carrier.routes[("POST", "/bulk-create")] = bulk
    out = run(fd.bulk_create(db, client(db, carrier), ["o1", "o2", "o3", "o4", "o1"], "admin"))
    res = {r["order_id"]: r for r in out["results"]}
    assert len(out["results"]) == 4 and out["ok"] == 2 and out["failed"] == 2
    assert res["o1"]["barcode"] == "111111111111" and res["o3"]["barcode"] == "333333333333"
    assert "gouvernorat" in res["o2"]["error"] and "confirmée" in res["o4"]["error"]
    assert {s["order_id"]: s["status"] for s in db.shipments.docs} == {"o1": "sent", "o2": "failed", "o3": "sent"}
    # A second batch within 10 s is refused before any order is touched
    with pytest.raises(fd.CarrierError) as e:
        run(fd.bulk_create(db, client(db, carrier), ["o2"], "admin"))
    assert e.value.status == 429 and e.value.retry_after
    assert db.shipments.docs[1]["status"] == "failed"


def test_rate_limit_is_shared(env):
    db, _ = env
    run(fd.acquire_slot(db, "etat"))
    with pytest.raises(fd.CarrierError) as e:
        run(fd.acquire_slot(db, "etat", max_wait=0))
    assert e.value.status == 429
    run(fd.acquire_slot(db, "etat", max_wait=2))  # waits for the slot instead
    run(fd.acquire_slot(db, "create"))  # no documented limit
    run(fd.acquire_slot(db, "create"))


# ---------- FD-05/06: tracking ----------
def _sent(db, carrier, oid="o1"):
    db.orders.docs.append(order(oid))
    return run(fd.create_shipment(db, client(db, carrier), oid, "admin"))


def test_etat_updates_state_and_history_once(env):
    db, carrier = env
    s = _sent(db, carrier)
    carrier.routes[("POST", "/etat")] = lambda b: (200, {"status": 200, "isError": False, "result": {"state": "En cours", "barCode": b["barCode"]}})
    out = run(fd.refresh_one(db, client(db, carrier), s["id"]))
    assert out["state_code"] == 1 and out["state_label"] == "En cours" and out["synced_at"]
    db.carrier_rate.docs.clear()
    out = run(fd.refresh_one(db, client(db, carrier), s["id"]))
    assert [h["label"] for h in out["history"]] == ["En attente", "En cours"]
    assert db.orders.docs[0]["status"] == "confirmee" and db.orders.docs[0]["shipment"]["state_label"] == "En cours"


def test_sync_statuses_through_filter(env):
    db, carrier = env
    a, b = _sent(db, carrier, "o1"), _sent(db, carrier, "o2")
    carrier.routes[("POST", "/filter")] = lambda body: (200, {"status": 200, "isError": False, "result": {
        "CurrentPage": 1, "TotalPages": 1, "Items": [
            {"barCode": a["barcode"], "state": 2, "deliveredAt": "2026-12-20T10:00:00.000Z"},
            {"barCode": b["barcode"], "state": "0"}, {"barCode": "999999999999", "state": 1}]}})
    out = run(fd.sync_statuses(db, client(db, carrier)))
    assert out == {"open": 2, "seen": 2, "changed": 1, "pages": 1, "complete": True}
    sa = next(s for s in db.shipments.docs if s["id"] == a["id"])
    assert sa["state_label"] == "Livré" and sa["delivered_at"].startswith("2026-12-20")
    db.carrier_rate.docs.clear()
    assert run(fd.sync_statuses(db, client(db, carrier)))["open"] == 1  # delivered = final, no longer synced


def test_search_validates_filters(env):
    db, carrier = env
    for kwargs in ({"barcode": "123"}, {"date_from": "20-12-2026"}, {"state": 42}):
        with pytest.raises(fd.CarrierError):
            run(fd.search_remote(db, client(db, carrier), **kwargs))
    s = _sent(db, carrier)
    carrier.routes[("POST", "/filter")] = lambda body: (200, {"status": 200, "isError": False, "result": {
        "CurrentPage": 1, "TotalPages": 1, "TotalCount": 1, "PageSize": 20, "Items": [{"barCode": s["barcode"], "state": 1}]}})
    out = run(fd.search_remote(db, client(db, carrier), barcode=s["barcode"], state=1))
    assert carrier.calls[-1]["body"] == {"pagination": {"pageNumber": 1, "limit": 20}, "barCode": s["barcode"], "state": 1}
    assert out["items"][0]["order_number"] == "WM-o1" and db.shipments.docs[0]["state_code"] == 1


# ---------- FD-07: cancellation ----------
def test_cancel_only_pending_and_frees_the_order(env):
    db, carrier = env
    a, b = _sent(db, carrier, "o1"), _sent(db, carrier, "o2")
    db.shipments.docs[1]["state_code"], db.shipments.docs[1]["state_label"] = 1, "En cours"
    carrier.routes[("PUT", "/bulk-cancellation")] = lambda body: (200, {"status": 200, "isError": False, "result": body["barCodes"]})
    out = run(fd.cancel_shipments(db, client(db, carrier), [a["id"], b["id"]], "admin", "Client injoignable"))
    assert out["ok"] == 1 and out["failed"] == 1 and "En cours" in out["results"][1]["error"]
    assert carrier.calls[-1]["body"] == {"barCodes": [a["barcode"]]}
    sa = db.shipments.docs[0]
    assert sa["status"] == "cancelled" and "active_order_id" not in sa and sa["cancellations"][0]["reason"] == "Client injoignable"
    assert db.orders.docs[0]["status"] == "confirmee" and db.orders.docs[0]["delivery"] is None
    s = run(fd.create_shipment(db, client(db, carrier), "o1", "admin"))  # a new shipment can now be created
    assert s["status"] == "sent" and s["id"] != a["id"]


# ---------- FD-08: pickups ----------
def test_pickup_records_batch_and_refuses_twice(env):
    db, carrier = env
    a = _sent(db, carrier)
    carrier.routes[("POST", "/pickup")] = lambda body: (201, {"status": 201, "isError": False, "result": {"pickup": "P-77", "link": "https://x/pp"}})
    carrier.routes[("POST", "/request-print/P-77")] = lambda body: (200, {"status": 200, "isError": False, "result": {"pickup": "P-77", "link": "https://x/pp2"}})
    p = run(fd.create_pickup(db, client(db, carrier), [a["id"]], "admin"))
    assert p["pickup_id"] == "P-77" and p["barcodes"] == [a["barcode"]] and db.shipments.docs[0]["pickup_id"] == "P-77"
    with pytest.raises(fd.CarrierError):
        run(fd.create_pickup(db, client(db, carrier), [a["id"]], "admin"))
    assert run(fd.print_pickup(db, client(db, carrier), "P-77", "admin"))["link"] == "https://x/pp2"
    with pytest.raises(fd.CarrierError):
        run(fd.print_pickup(db, client(db, carrier), "../etc", "admin"))


def test_failed_pickup_releases_the_parcels(env):
    db, carrier = env
    a = _sent(db, carrier)
    carrier.routes[("POST", "/pickup")] = lambda body: (500, {"message": "boom"})
    with pytest.raises(fd.CarrierError):
        run(fd.create_pickup(db, client(db, carrier), [a["id"]], "admin"))
    assert db.shipments.docs[0].get("pickup_claim") is None and db.pickups.docs == []


# ---------- Linking a barcode created outside WMARKET ----------
def _etat(carrier, states):
    carrier.routes[("POST", "/etat")] = lambda b: (200, {"status": 200, "isError": False, "result": {"state": states[b["barCode"]], "barCode": b["barCode"]}}) \
        if b["barCode"] in states else (404, {"status": 404, "isError": True, "message": "Produit introuvable"})


def test_link_existing_barcode_with_its_real_state(env):
    db, carrier = env
    db.orders.docs.append(order(status="expediee", number="WM-123456"))
    _etat(carrier, {"683300000111": "En cours"})
    s = run(fd.link_barcode(db, client(db, carrier), "683300000111", "admin", order_number=" wm-123456 "))
    assert s["status"] == "sent" and s["linked"] and s["state_code"] == 1 and [h["source"] for h in s["history"]] == ["link"]
    assert db.orders.docs[0]["shipment"]["barcode"] == "683300000111" and db.orders.docs[0]["status"] == "expediee"
    assert carrier.paths() == ["/etat"]


def test_link_refuses_unknown_taken_or_already_shipped(env):
    db, carrier = env
    db.orders.docs += [order("o1"), order("o2"), order("o3", status="annulee")]
    _etat(carrier, {"683300000111": "En attente", "683300000222": "En attente"})
    c = client(db, carrier)
    for bad, oid in (("123", "o1"), ("683300000999", "o1"), ("683300000111", "o3"), ("683300000111", "nope")):
        db.carrier_rate.docs.clear()
        with pytest.raises(fd.CarrierError):
            run(fd.link_barcode(db, c, bad, "admin", order_id=oid))
    assert db.shipments.docs == []  # nothing left half-written
    run(fd.link_barcode(db, c, "683300000111", "admin", order_id="o1"))
    for bc, oid in (("683300000111", "o2"), ("683300000222", "o1")):  # barcode already used / order already shipped
        db.carrier_rate.docs.clear()
        with pytest.raises(fd.CarrierError) as e:
            run(fd.link_barcode(db, c, bc, "admin", order_id=oid))
        assert e.value.status == 409


def test_link_repairs_a_failed_send_without_duplicate(env):
    db, carrier = env
    db.orders.docs.append(order())

    def timeout(body):
        raise fd.AmbiguousError("read timeout")
    carrier.routes[("POST", "/create")] = timeout
    with pytest.raises(fd.CarrierError):
        run(fd.create_shipment(db, client(db, carrier), "o1", "admin"))
    _etat(carrier, {"683300000333": "En attente"})
    s = run(fd.link_barcode(db, client(db, carrier), "683300000333", "admin", order_id="o1"))
    assert s["status"] == "sent" and len(db.shipments.docs) == 1 and s["id"] == db.shipments.docs[0]["id"]
