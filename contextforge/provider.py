"""Server-managed local Ollama endpoint shared by inference and model discovery."""

import os
from urllib.parse import urlsplit

import httpx


def ollama_url():
    value = os.getenv("CONTEXTFORGE_OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
    try:
        url = urlsplit(value)
        valid = (
            url.scheme == "http" and url.hostname and url.username is None
            and value == f"http://{url.netloc}" and (url.port or 80) > 0
        )
    except ValueError:
        valid = False
    if not valid:
        raise ValueError("CONTEXTFORGE_OLLAMA_URL must be a local HTTP origin")
    return value


def ollama_models(*, timeout=4):
    response = httpx.get(f"{ollama_url()}/api/tags", timeout=timeout, trust_env=False,
                         follow_redirects=False)
    response.raise_for_status()
    models = response.json()["models"]
    if not isinstance(models, list) or any(
        not isinstance(row, dict) or not isinstance(row.get("name"), str) for row in models
    ):
        raise ValueError("Invalid Ollama model listing")
    return models
