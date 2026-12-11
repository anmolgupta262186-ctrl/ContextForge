import logging
import sqlite3

import httpx
from fastapi.testclient import TestClient

from backend.main import app
from contextforge import provider
from contextforge.index import MODEL_REVISION


def test_health_and_readiness_report_dependencies_without_loading_models(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CONTEXTFORGE_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("CONTEXTFORGE_MODEL", "local:test")
    monkeypatch.setenv("CONTEXTFORGE_OLLAMA_URL", "http://ollama:11434")
    models = []

    def get(url, **kwargs):
        assert url == "http://ollama:11434/api/tags"
        assert kwargs == {"timeout": 2, "trust_env": False, "follow_redirects": False}
        return httpx.Response(200, json={"models": models}, request=httpx.Request("GET", url))

    monkeypatch.setattr(provider.httpx, "get", get)
    with TestClient(app, base_url="http://localhost") as client:
        health = client.get("/api/v1/health")
        assert health.status_code == 200
        assert health.json()["configured_model"] == "local:test"
        response = client.get("/api/v1/ready")
        assert response.status_code == 503
        assert response.json() == {
            "storage": "ready", "embedding": "missing", "provider": "model_missing",
        }
        assert response.headers["cache-control"] == "no-store"
        model_path = tmp_path / ".local" / "models" / "minilm" / MODEL_REVISION
        model_path.mkdir(parents=True)
        (model_path / "model.safetensors").touch()
        models.append({"name": "local:test"})
        assert client.get("/api/v1/ready").status_code == 200
        models.append({"unexpected": True})
        response = client.get("/api/v1/ready")
        assert response.status_code == 503
        assert response.json()["provider"] == "unavailable"


def test_api_errors_are_sanitized_and_distinguish_storage_failure(tmp_path, monkeypatch, caplog):
    monkeypatch.setenv("CONTEXTFORGE_DATA", str(tmp_path))
    monkeypatch.setenv("CONTEXTFORGE_TOKEN", "local-token")

    with TestClient(app, base_url="http://localhost") as client:
        response = client.get("/api/v1/memories")
        assert response.status_code == 401
        assert response.headers["www-authenticate"] == "Bearer"
        headers = {"Authorization": "Bearer local-token"}
        response = client.put("/api/v1/settings", json={"model": "local:test", "workspace": "other"},
                              headers=headers)
        assert response.status_code == 422

        def failed_connect():
            raise sqlite3.OperationalError("private storage path")

        monkeypatch.setattr(app.state.db, "connect", failed_connect)
        response = client.get("/api/v1/memories", headers=headers)
        assert response.status_code == 503
        assert response.json() == {"detail": "Storage temporarily unavailable"}
        assert response.headers["cache-control"] == "no-store"
        assert client.get("/api/v1/health").status_code == 503
        assert "private storage path" not in caplog.text
        assert any(
            record.levelno == logging.ERROR and "api_request_failed" in record.message
            for record in caplog.records
        )
