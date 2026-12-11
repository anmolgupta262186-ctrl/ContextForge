import asyncio
import logging
import sqlite3

from starlette.responses import JSONResponse


from backend.events import event

BODY_SECONDS = 10


class PrivateResponses:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope["path"].startswith("/api/v1/"):
            return await self.app(scope, receive, send)

        started = False

        async def no_store(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                headers = [(key, value) for key, value in message["headers"] if key != b"cache-control"]
                message = dict(message, headers=[*headers, (b"cache-control", b"no-store")])
            await send(message)

        try:
            await self.app(scope, receive, no_store)
        except Exception as exc:
            event(logging.ERROR, "api_request_failed", error_type=type(exc).__name__)
            if started:
                raise
            if isinstance(exc, sqlite3.OperationalError):
                response = JSONResponse({"detail": "Storage temporarily unavailable"}, 503)
            else:
                response = JSONResponse({"detail": "Internal server error"}, 500)
            await response(scope, receive, no_store)


class BodyLimit:
    """Buffer at most 32 KiB before parsing JSON, including chunked requests."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] not in {"POST", "PATCH", "PUT"}:
            return await self.app(scope, receive, send)
        data = bytearray()
        try:
            async with asyncio.timeout(BODY_SECONDS):
                while True:
                    event = await receive()
                    if event["type"] == "http.disconnect":
                        return
                    chunk = event.get("body", b"")
                    if len(data) + len(chunk) > 32768:
                        return await JSONResponse({"detail": "Request too large"}, 413)(
                            scope, receive, send
                        )
                    data.extend(chunk)
                    if not event.get("more_body"):
                        break
        except TimeoutError:
            return await JSONResponse({"detail": "Request body timed out"}, 408)(scope, receive, send)
        consumed = False

        async def replay():
            nonlocal consumed
            if consumed:
                return await receive()
            consumed = True
            return {"type": "http.request", "body": bytes(data), "more_body": False}

        return await self.app(scope, replay, send)
