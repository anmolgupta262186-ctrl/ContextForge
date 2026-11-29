import asyncio
import threading

import httpx

import benchmarks.run
from backend.main import app


def test_benchmark_isolation_and_concurrency(tmp_path, monkeypatch):
    monkeypatch.setenv("CONTEXTFORGE_DATA", str(tmp_path))
    monkeypatch.setenv("CONTEXTFORGE_TOKEN", "alice,bob")
    release = threading.Event()

    def fixture_run(suite, model):
        assert release.wait(5)
        return {"suite": suite, "rows": []}

    monkeypatch.setattr(benchmarks.run, "run", fixture_run)

    async def exercise():
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://localhost/api/v1/"
            ) as client:
                client.headers["Authorization"] = "Bearer alice"
                run = await client.post("benchmarks/run", json={"suite": "heldout"})
                assert run.status_code == 202
                try:
                    assert (
                        await client.post("benchmarks/run", json={})
                    ).status_code == 409
                    client.headers["Authorization"] = "Bearer bob"
                    assert (await client.get("benchmarks/results")).json() == []
                finally:
                    release.set()
                client.headers["Authorization"] = "Bearer alice"
                for _ in range(50):
                    result = (await client.get("benchmarks/results")).json()[0]
                    if result["status"] == "complete":
                        break
                    await asyncio.sleep(0.01)
                assert result["result"]["suite"] == "heldout"
                large = await client.post("memories", json={"content": "x" * 35000})
                assert large.status_code == 413

    asyncio.run(exercise())
