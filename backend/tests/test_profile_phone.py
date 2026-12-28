# The phone number a client saves in their profile
try:
    from backend import server
    from backend.tests.mongo_api import ADMIN, CLIENT, CLIENT2, api, ok  # noqa: F401
except ModuleNotFoundError:
    import server
    from mongo_api import ADMIN, CLIENT, CLIENT2, api, ok  # noqa: F401


def test_phone_is_saved_shown_to_the_shop_and_removable(api):
    async def seed():
        await server.db.users.insert_many([{**CLIENT, "env": server.ENV}, {**CLIENT2, "env": server.ENV}])
    api.run(seed)
    api.as_(CLIENT)
    for bad in ("123", "abcdefgh", "22 333 44x", "+ + + + + 1", "2" * 21):
        assert api.put("/api/me/phone", json={"phone": bad}).status_code in (400, 422), bad
    assert ok(api.put("/api/me/phone", json={"phone": " +216 22 333 444 "})) == {"phone": "+216 22 333 444"}

    async def stored():
        return await server.db.users.find({}, {"_id": 0, "user_id": 1, "phone": 1}).sort("user_id", 1).to_list(5)
    assert api.run(stored) == [{"user_id": "u1", "phone": "+216 22 333 444"}, {"user_id": "u2"}]  # nobody else's
    api.as_(ADMIN)
    found = ok(api.get("/api/users", params={"q": "22 333"}))["users"]
    assert [u["user_id"] for u in found] == ["u1"] and ok(api.get("/api/users/u1"))["phone"] == "+216 22 333 444"
    member = {**CLIENT, "phone": "22333444"}
    server.app.dependency_overrides[server.load_member] = lambda: member
    assert ok(api.get("/api/me"))["phone"] == "22333444"
    assert ok(api.as_(CLIENT).put("/api/me/phone", json={"phone": ""})) == {"phone": ""}
