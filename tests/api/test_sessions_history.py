import asyncio
import hashlib
from types import SimpleNamespace

import httpx
import pytest
from conftest import FixtureEncoder

from backend import auth
from backend.main import app
from contextforge.index import Index


ORIGIN = "http://localhost"
CSRF = {"Origin": ORIGIN, auth.CSRF_HEADER: "1"}


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    monkeypatch.setenv("CONTEXTFORGE_DATA", str(tmp_path))
    monkeypatch.setenv("CONTEXTFORGE_TOKEN", "first,second")
    monkeypatch.delenv("CONTEXTFORGE_ORIGIN", raising=False)
    monkeypatch.setattr(
        Index, "embed", lambda self, texts: FixtureEncoder().encode(texts).tolist()
    )


def client(**options):
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url=ORIGIN + "/api/v1/", **options
    )


def test_session_restart_expiration_logout_and_csrf(workspace, monkeypatch):
    stamp = 100
    monkeypatch.setattr(auth, "time", lambda: stamp)
    monkeypatch.setenv("CONTEXTFORGE_SESSION_SECONDS", "60")

    async def exercise():
        nonlocal stamp
        async with app.router.lifespan_context(app), client() as browser:
            assert (await browser.get("auth/session")).status_code == 401
            assert (await browser.get("conversations")).status_code == 401
            assert (await browser.post("auth/login", json={"token": "first"})).status_code == 403
            assert (await browser.post("auth/login", json={"token": "bad"}, headers=CSRF)).status_code == 401
            login = await browser.post("auth/login", json={"token": "first"}, headers=CSRF)
            assert login.status_code == 200
            assert login.json() == {"authenticated": True}
            cookie = login.headers["set-cookie"]
            assert all(flag in cookie for flag in ("HttpOnly", "Max-Age=60", "SameSite=strict", "Path=/api/v1"))
            assert "Secure" not in cookie
            secret = login.cookies[auth.COOKIE]
            with app.state.db.connect() as db:
                row = db.execute("SELECT digest,expires FROM auth_sessions").fetchone()
                assert tuple(row) == (hashlib.sha256(secret.encode()).hexdigest(), 160)
            assert (await browser.post("conversations", headers={"Origin": ORIGIN})).status_code == 403
            duplicate_origin = [*CSRF.items(), ("Origin", "http://other.test")]
            denied = await browser.post("conversations", headers=duplicate_origin)
            assert denied.status_code == 403 and denied.headers["cache-control"] == "no-store"
            duplicate_auth = [("Authorization", "Bearer first"), ("Authorization", "Bearer second")]
            denied = await browser.get("settings", headers=duplicate_auth)
            assert denied.status_code == 401 and denied.headers["cache-control"] == "no-store"
            assert (await browser.get("conversations?offset=9223372036854775808")).status_code == 422
            assert (await browser.post("conversations", headers={**CSRF, "Origin": ORIGIN + ":3000"})).status_code == 403
            assert (await browser.post("auth/logout", headers={**CSRF, "Origin": "null"})).status_code == 403
            assert (await browser.get("memories", headers={"Host": "example.test"})).status_code == 400
            assert (await browser.get("memories", headers={"Authorization": "Bearer bad"})).status_code == 401
            assert (await browser.post("conversations", headers=CSRF)).status_code == 201
            persisted = httpx.Cookies(browser.cookies)

        async with app.router.lifespan_context(app), client(cookies=persisted) as browser:
            assert (await browser.get("auth/session")).status_code == 200
            assert (await browser.get("conversations")).status_code == 200
            stamp = 160
            assert (await browser.get("auth/session")).status_code == 401
            assert (await browser.get("settings")).status_code == 401
            login = await browser.post("auth/login", json={"token": "first"}, headers=CSRF)
            fresh = login.cookies[auth.COOKIE]
            rotated = await browser.post("auth/login", json={"token": "first"}, headers=CSRF)
            async with client(cookies={auth.COOKIE: fresh}) as old:
                assert (await old.get("auth/session")).status_code == 401
            result = await browser.post("auth/logout", headers=CSRF)
            assert "Max-Age=0" in result.headers["set-cookie"]
            assert (await browser.get("settings")).status_code == 401
            async with client(cookies={auth.COOKIE: rotated.cookies[auth.COOKIE]}) as replay:
                assert (await replay.get("settings")).status_code == 401
            assert (await browser.get("settings", headers={"Authorization": "Bearer first"})).status_code == 200

    asyncio.run(exercise())


def test_https_origin_and_token_revocation(workspace, monkeypatch):
    monkeypatch.setenv("CONTEXTFORGE_ORIGIN", "https://dashboard.example")
    headers = {**CSRF, "Origin": "https://dashboard.example"}

    async def exercise():
        async with app.router.lifespan_context(app), client() as browser:
            assert (await browser.post("auth/login", json={"token": "first"}, headers=CSRF)).status_code == 403
            login = await browser.post("auth/login", json={"token": "first"}, headers=headers)
            assert login.status_code == 200
            cookie = login.headers["set-cookie"]
            assert cookie.startswith("__Host-contextforge_session=")
            assert all(flag in cookie for flag in ("Secure", "Path=/", "HttpOnly", "SameSite=strict"))
            secret = login.cookies[app.state.sessions.cookie]
            await browser.post("conversations", headers={**headers, "Cookie": f"{app.state.sessions.cookie}={secret}"})

        for tokens in ("second", "first,second"):
            monkeypatch.setenv("CONTEXTFORGE_TOKEN", tokens)
            async with app.router.lifespan_context(app), client() as browser:
                old = {"Cookie": f"{app.state.sessions.cookie}={secret}"}
                assert (await browser.get("auth/session", headers=old)).status_code == 401
        async with app.router.lifespan_context(app), client(headers={"Authorization": "Bearer first"}) as api:
            assert len((await api.get("conversations")).json()) == 1

    asyncio.run(exercise())


def test_conversation_restart_ownership_and_memory_retention(workspace):
    async def exercise():
        alice = {"Authorization": "Bearer first"}
        bob = {"Authorization": "Bearer second"}
        async with app.router.lifespan_context(app), client() as api:
            created = (await api.post("conversations", headers=alice)).json()
            assert created["title"] == "New conversation"
            route = "conversations/" + created["id"]
            assert (await api.get(route, headers=alice)).json()["messages"] == []
            app.state.workflow.llm = SimpleNamespace(
                invoke=lambda _: SimpleNamespace(content="Saved answer", usage_metadata={})
            )
            message = "What is   a memory index?"
            chat = await api.post("chat", headers=alice, json={
                "conversation_id": created["id"], "message": message,
            })
            assert chat.status_code == 200
            assert chat.json()["conversation_id"] == created["id"]
            detail = (await api.get(route, headers=alice)).json()
            assert detail["title"] == "What is a memory index?"
            user, answer = detail["messages"]
            assert (user["role"], user["content"]) == ("user", message)
            assert (answer["id"], answer["role"], answer["content"]) == (
                chat.json()["message_id"], "assistant", "Saved answer",
            )
            failed = SimpleNamespace(invoke=lambda _: (_ for _ in ()).throw(TimeoutError()))
            app.state.workflow.llm = failed
            assert (await api.post("chat", headers=alice, json={
                "conversation_id": created["id"], "message": "What is a failed turn?",
            })).status_code == 503
            assert (await api.patch(route, headers=alice, json={"title": "  "})).status_code == 422
            assert (await api.patch(route, headers=alice, json={"title": "Renamed"})).json()["title"] == "Renamed"
            memory = (await api.post("memories", headers=alice, json={"content": "Cedar notebook"})).json()["id"]
            with app.state.db.connect() as db:
                db.execute("UPDATE memories SET source=? WHERE id=?", (user["id"], memory))
            await api.patch("memories/" + memory, headers=alice, json={"importance": 0.9})

        async with app.router.lifespan_context(app), client() as api:
            restored = (await api.get("conversations?limit=1", headers=alice)).json()
            assert [(item["id"], item["title"]) for item in restored] == [(created["id"], "Renamed")]
            assert (await api.get("conversations", headers=bob)).json() == []
            detail = (await api.get(route + "?limit=2", headers=alice)).json()
            assert detail["messages"] == [user, answer]
            tail = (await api.get(route + "?offset=2", headers=alice)).json()["messages"]
            assert [(m["role"], m["content"]) for m in tail] == [("user", "What is a failed turn?")]
            assert "trace" not in detail
            for method in ("GET", "PATCH", "DELETE"):
                request = {"json": {"title": "Foreign"}} if method == "PATCH" else {}
                assert (await api.request(method, route, headers=bob, **request)).status_code == 404
            assert (await api.post("chat", headers=bob, json={
                "conversation_id": created["id"], "message": "What is foreign?",
            })).status_code == 404
            assert (await api.delete(route, headers=alice)).status_code == 200
            assert (await api.get(route, headers=alice)).status_code == 404
            with app.state.db.connect() as db:
                assert db.execute("SELECT count(*) FROM messages").fetchone()[0] == 0
                assert db.execute("PRAGMA foreign_key_check").fetchall() == []
            saved = (await api.get("memories/" + memory, headers=alice)).json()
            assert saved["source"] is None and len(saved["revisions"]) == 1
            retrieved = await api.post("context/retrieve", headers=alice, json={"query": "Cedar notebook"})
            assert retrieved.json()["selected"] == [memory]

    asyncio.run(exercise())
