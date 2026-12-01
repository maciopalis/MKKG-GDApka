"""#9 Znajomi: zaproszenie kodem i „match”, gdy dwie osoby chcą iść na to samo wydarzenie."""


def _session(client, nickname=None):
    sid = client.post("/api/session", json={"interests": ["muzyka"]}).json()["session_id"]
    if nickname:
        client.put(f"/api/session/{sid}/nickname", json={"nickname": nickname})
    return sid


def _pair(client):
    kuba, maciek = _session(client, "Kuba"), _session(client, "Maciek")
    code = client.get(f"/api/session/{kuba}/invite").json()["code"]
    r = client.post(f"/api/session/{maciek}/friends", json={"code": code.lower()})
    assert r.status_code == 200 and r.json()["friend"] == "Kuba"
    return kuba, maciek


def test_invite_code_is_stable_and_not_the_session_id(api):
    client, _ = api
    sid = _session(client)
    a = client.get(f"/api/session/{sid}/invite").json()["code"]
    assert a == client.get(f"/api/session/{sid}/invite").json()["code"]
    assert len(a) == 6 and a != sid  # ID sesji działa jak hasło – nie może trafić do znajomego


def test_wrong_or_own_code_is_rejected(api):
    client, _ = api
    sid = _session(client)
    own = client.get(f"/api/session/{sid}/invite").json()["code"]
    assert client.post(f"/api/session/{sid}/friends", json={"code": own}).status_code == 400
    assert client.post(f"/api/session/{sid}/friends", json={"code": "ZZZZZZ"}).status_code == 404


def test_match_when_both_like_the_same_event(api):
    client, m = api
    kuba, maciek = _pair(client)
    eid = next(iter(m.EVENTS))
    first = client.post(f"/api/session/{kuba}/swipe", json={"event_id": eid, "liked": True}).json()
    assert first["matches"] == []  # Maciek jeszcze nie wybrał
    second = client.post(f"/api/session/{maciek}/swipe", json={"event_id": eid, "liked": True}).json()
    assert second["matches"] == [{"nickname": "Kuba"}]

    liked = client.get(f"/api/session/{kuba}/liked").json()["events"]
    assert next(e for e in liked if e["id"] == eid)["friends_too"] == ["Maciek"]
    fr = client.get(f"/api/session/{kuba}/friends").json()
    assert fr["friends"] == [{"nickname": "Maciek", "common": [{"id": eid, "title": m.EVENTS[eid]["title"]}]}]


def test_friend_sees_only_nickname_and_common_events(api):
    client, m = api
    kuba, maciek = _pair(client)
    eid = next(iter(m.EVENTS))
    client.post(f"/api/session/{maciek}/swipe", json={"event_id": eid, "liked": True})  # tylko Maciek
    fr = client.get(f"/api/session/{kuba}/friends").json()["friends"][0]
    assert set(fr) == {"nickname", "common"} and fr["common"] == []
    assert maciek not in str(client.get(f"/api/session/{kuba}/friends").json())
