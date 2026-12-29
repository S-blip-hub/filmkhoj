from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from filmkhoj import plans
from filmkhoj.api import create_app
from filmkhoj.auth import check_password, hash_password, make_token, read_token
from filmkhoj.store import Store
from tests.conftest import make_engine


def subscribe(client, who, plan="max", period="month"):
    order = client.post("/api/orders", json={"plan": plan, "period": period}, headers=who).json()
    paid = client.post(f"/api/test-gateway/{order['order']}", headers=who).json()
    return order, paid, client.post("/api/orders/verify", json=paid, headers=who)


# Sign-in

def test_password_is_stored_scrambled():
    stored = hash_password("correct horse")
    assert "correct" not in stored and check_password("correct horse", stored) and not check_password("wrong", stored)


def test_tokens_expire_and_cannot_be_edited():
    assert read_token(make_token({"uid": 1}, "s", 1), "s")["uid"] == 1
    assert read_token(make_token({"uid": 1}, "s", -1), "s") is None
    assert read_token(make_token({"uid": 1}, "other", 1), "s") is None
    assert read_token("rubbish", "s") is None


def test_sign_up_then_sign_in(client, viewer):
    assert client.post("/api/signup", json={"name": "B", "email": "ASHA@example.com", "password": "correct horse"}).status_code == 409
    assert client.post("/api/signin", json={"email": "asha@example.com", "password": "nope"}).status_code == 401
    good = client.post("/api/signin", json={"email": "asha@example.com", "password": "correct horse"}).json()
    assert good["user"]["plan"] == "free" and "password" not in good["user"]
    assert client.get("/api/me").status_code == 401


# Search

def test_search_and_film_page(client):
    found = client.get("/api/search", params={"q": "godfahter"}).json()["results"]
    assert found[0]["title"] == "The Godfather" and found[0]["why"] == "typo"
    page = client.get(f"/api/films/{found[0]['id']}").json()
    assert "The Godfather Part II" in [s["title"] for s in page["similar"]]
    assert client.get("/api/films/12345").status_code == 404


# Lists and ratings

def test_lists_belong_to_one_person_and_respect_the_plan(client, viewer, admin, monkeypatch):
    assert client.put("/api/lists/later/3", headers=viewer).status_code == 204
    assert client.get("/api/me", headers=viewer).json()["later"] == [3]
    assert client.get("/api/me", headers=admin).json()["later"] == []
    monkeypatch.setitem(plans.PLANS, "free", plans.Plan("free", "Free", 0, 0, 360, 1))
    assert client.put("/api/lists/later/4", headers=viewer).status_code == 402
    client.delete("/api/lists/later/3", headers=viewer)
    assert client.put("/api/lists/later/4", headers=viewer).status_code == 204


def test_a_new_rating_replaces_the_old_one(client, viewer, admin):
    client.put("/api/ratings/3/2", headers=viewer)
    client.put("/api/ratings/3/5", headers=viewer)
    assert client.put("/api/ratings/3/4", headers=admin).json() == {"average": 4.5, "votes": 2}
    assert client.put("/api/ratings/3/9", headers=viewer).status_code == 422


# Plans

def test_paying_moves_up_a_plan_once(client, viewer):
    order, paid, done = subscribe(client, viewer)
    assert order["amount"] == 299 and order["test_mode"] and done.json()["plan"] == "max"
    assert client.post("/api/orders/verify", json=paid, headers=viewer).status_code == 409


def test_a_forged_payment_changes_nothing(client, viewer, admin):
    order = client.post("/api/orders", json={"plan": "max"}, headers=viewer).json()["order"]
    fake = {"order": order, "payment": "pay_test_1", "signature": "0" * 64}
    assert client.post("/api/orders/verify", json=fake, headers=viewer).status_code == 400
    assert client.get("/api/me", headers=viewer).json()["plan"] == "free"
    assert client.post(f"/api/test-gateway/{order}", headers=admin).status_code == 404


def test_cancelling_refunds_unused_days(client, viewer):
    subscribe(client, viewer)
    assert client.post("/api/plan/cancel", headers=viewer).json()["refund"] in (298, 299)
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    assert plans.refund(300, start, start + timedelta(days=30), start + timedelta(days=20)) == 100
    assert plans.refund(300, start, start + timedelta(days=30), start + timedelta(days=45)) == 0


def test_an_expired_plan_falls_back_to_free():
    db = Store()
    with TestClient(create_app(make_engine(), db, "s")) as c:
        token = c.post("/api/signup", json={"name": "A", "email": "a@b.co", "password": "correct horse"}).json()["token"]
        db.set_plan(1, "max", 299, "2020-01-01T00:00:00+00:00", "2020-02-01T00:00:00+00:00")
        assert c.get("/api/me", headers={"Authorization": f"Bearer {token}"}).json()["plan"] == "free"


# Playback

@pytest.mark.parametrize("plan,asked,given", [("free", None, 240), ("free", 1080, 240), ("plus", None, 480), ("max", None, 1080), ("max", 480, 480)])
def test_quality_follows_the_plan(plan, asked, given):
    assert plans.allowed_height(plan, asked) == given


def test_play_link(client, viewer):
    assert client.get("/api/play/6").status_code == 401
    assert client.get("/api/play/3", headers=viewer).status_code == 404
    link = client.get("/api/play/6", params={"height": 1080}, headers=viewer).json()
    assert link["height"] == 240
    go = client.get(link["url"], follow_redirects=False)
    assert go.status_code == 302 and go.headers["location"].endswith("Sintel_movie_4K.webm.240p.vp9.webm")
    assert client.get("/watch/" + link["url"][7:-2] + "xx", follow_redirects=False).status_code == 403
    assert client.get("/api/me", headers=viewer).json()["history"] == [6]


def test_a_session_token_is_not_a_play_link(client, viewer):
    assert client.get("/watch/" + viewer["Authorization"][7:], follow_redirects=False).status_code == 403


# Catalogue

def test_only_admins_change_films(client, viewer, admin):
    film = {"title": "Lagaan", "year": 2001, "genres": ["Sports"], "cast": ["Aamir Khan"], "plot": "Villagers must beat their colonial rulers at cricket to escape a cruel land tax."}
    assert client.post("/api/films", json=film, headers=viewer).status_code == 403
    made = client.post("/api/films", json=film, headers=admin).json()
    assert client.get("/api/search", params={"q": "lagan"}).json()["results"][0]["id"] == made["id"]
    client.put(f"/api/films/{made['id']}", json={**film, "year": 2002}, headers=admin)
    assert client.get(f"/api/films/{made['id']}").json()["year"] == 2002
    assert client.delete(f"/api/films/{made['id']}", headers=admin).status_code == 204
    assert client.get(f"/api/films/{made['id']}").status_code == 404


def test_too_many_requests():
    with TestClient(create_app(make_engine(), Store(), "s", per_minute=3)) as c:
        assert [c.get("/api/health").status_code for _ in range(4)] == [200, 200, 200, 429]
