import asyncio

import httpx
from conftest import FixtureEncoder

from backend.main import app
from contextforge.index import Index


def test_scoped_routes(tmp_path, monkeypatch):
    monkeypatch.setenv("CONTEXTFORGE_DATA", str(tmp_path))
    monkeypatch.setenv("CONTEXTFORGE_TOKEN", "first,second")
    monkeypatch.setattr(
        Index, "embed", lambda self, texts: FixtureEncoder().encode(texts).tolist()
    )

    async def exercise():
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://localhost/api/v1/"
            ) as client:
                assert (await client.get("memories")).status_code == 401
                client.headers["authorization"] = "Bearer first"
                item = (
                    await client.post("memories", json={"content": "Unique tea"})
                ).json()
                key = item["id"]
                trace = (
                    await client.post("context/retrieve", json={"query": "tea"})
                ).json()
                assert trace["selected"] == [key]
                assert (await client.get("memories")).json()[0]["frequency"] == 0
                client.headers["authorization"] = "Bearer second"
                assert (await client.get("memories")).json() == []
                assert (await client.get("benchmarks/results")).json() == []
                assert (
                    await client.post("context/retrieve", json={"query": "tea"})
                ).json()["candidates"] == []
                for method in ("GET", "DELETE", "PATCH"):
                    response = await client.request(
                        method,
                        "memories/" + key,
                        json={"content": "x"} if method == "PATCH" else None,
                    )
                    assert response.status_code == 404
                assert (
                    await client.post(
                        "chat", json={"conversation_id": "foreign", "message": "test"}
                    )
                ).status_code == 404

    asyncio.run(exercise())


def test_settings_and_partial_edit(tmp_path, monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setenv("CONTEXTFORGE_DATA", str(tmp_path))
    monkeypatch.setenv("CONTEXTFORGE_TOKEN", "first,second")
    monkeypatch.setattr(
        Index, "embed", lambda self, texts: FixtureEncoder().encode(texts).tolist()
    )
    listing = SimpleNamespace(
        raise_for_status=lambda: None,
        json=lambda: {"models": [{"name": "local:other"}]},
    )
    monkeypatch.setattr(httpx, "get", lambda *a, **k: listing)

    async def exercise():
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://localhost/api/v1/"
            ) as client:
                client.headers["Authorization"] = "Bearer first"
                assert (
                    await client.put("settings", json={"model": "local:other"})
                ).status_code == 200
                item = (
                    await client.post(
                        "memories", json={"content": "Isolated data", "kind": "project"}
                    )
                ).json()
                route = "memories/" + item["id"]
                changed = await client.patch(
                    route, json={"importance": 0.8, "expected_version": 1}
                )
                assert (
                    changed.json()["kind"] == "project"
                    and changed.json()["content"] == item["content"]
                )
                assert (
                    await client.patch(
                        route, json={"content": "stale", "expected_version": 1}
                    )
                ).status_code == 409
                client.headers["Authorization"] = "Bearer second"
                assert (await client.get("settings")).json()["model"] != "local:other"

    asyncio.run(exercise())


def test_compression_tracks_memory_edits_deletes_and_scope(tmp_path, monkeypatch):
    monkeypatch.setenv("CONTEXTFORGE_DATA", str(tmp_path))
    monkeypatch.setenv("CONTEXTFORGE_TOKEN", "first,second")
    monkeypatch.setenv("CONTEXTFORGE_COMPRESSION", "1")
    monkeypatch.setattr(
        Index, "embed", lambda self, texts: FixtureEncoder().encode(texts).tolist()
    )
    passage = (
        "The archive capacity is 210 crates, except during the winter inventory period. "
        "The coordinator is Edda."
    )

    async def exercise():
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://localhost/api/v1/",
                headers={"Authorization": "Bearer first"},
            ) as client:
                async def inspect(token="first"):
                    response = await client.post(
                        "context/retrieve",
                        headers={"Authorization": f"Bearer {token}"},
                        json={"query": "What is the archive capacity and who is coordinator?"},
                    )
                    response.raise_for_status()
                    return response.json()

                original = f"{passage}\n\n{passage}"
                item = (await client.post("memories", json={"content": original})).json()
                route = "memories/" + item["id"]
                before = await inspect()
                assert before["selected"] == [item["id"]]
                assert before["candidates"][0]["content"] == passage
                assert (await client.get(route)).json()["content"] == original
                assert (await inspect("second"))["candidates"] == []

                revised = passage.replace("210", "185")
                response = await client.patch(route, json={"content": f"{revised}\n\n{revised}"})
                assert response.status_code == 200
                after = await inspect()
                assert after["candidates"][0]["content"] == revised
                assert after["candidates"][0]["version"] == 2
                assert (await client.delete(route)).status_code == 200
                assert (await inspect())["candidates"] == []

    asyncio.run(exercise())
