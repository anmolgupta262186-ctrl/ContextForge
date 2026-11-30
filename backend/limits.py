import asyncio

from starlette.responses import JSONResponse


BODY_SECONDS = 10


class PrivateResponses:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope["path"].startswith("/api/v1/"):
            return await self.app(scope, receive, send)

        async def no_store(event):
            if event["type"] == "http.response.start":
                headers = [(key, value) for key, value in event["headers"] if key != b"cache-control"]
                event = dict(event, headers=[*headers, (b"cache-control", b"no-store")])
            await send(event)

        await self.app(scope, receive, no_store)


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
