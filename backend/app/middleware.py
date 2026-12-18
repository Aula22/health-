"""Small ASGI middleware that belong to no single route: a request size limit and compression that skips private answers."""
import json

from starlette.middleware.gzip import GZipMiddleware

from .errors import ERRORS

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


class _TooLarge(Exception):
    pass


class BodyLimit:
    """Refuses API requests whose body is bigger than the limit, before the application reads it.

    The Content-Length header is checked first. A body sent in chunks, or one that lies about its length, is counted as it arrives
    and stopped at the limit, so a client cannot make the server hold an unbounded amount of memory. Only /api/ writes are limited;
    nothing on this site needs to receive a large upload.
    """

    def __init__(self, app, max_bytes: int):
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] not in UNSAFE_METHODS or not scope["path"].startswith("/api/"):
            return await self.app(scope, receive, send)
        declared = dict(scope["headers"]).get(b"content-length", b"")
        if declared.isdigit() and int(declared) > self.max_bytes:
            return await self._refuse(send)

        seen = 0
        refused = False

        async def limited_receive():
            nonlocal seen, refused
            message = await receive()
            if message["type"] == "http.request":
                seen += len(message.get("body", b""))
                if seen > self.max_bytes:
                    refused = True
                    raise _TooLarge()
            return message

        started = False

        async def watching_send(message):
            nonlocal started
            if refused:
                return  # whatever the application now tries to answer (FastAPI turns a failed read into "400") is dropped
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, watching_send)
        except _TooLarge:
            pass
        if refused and not started:
            await self._refuse(send)

    @staticmethod
    async def _refuse(send):
        status, message = ERRORS["payload_too_large"]
        body = json.dumps({"detail": {"code": "payload_too_large", "message": message}}).encode()
        await send({"type": "http.response.start", "status": status,
                    "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()), (b"connection", b"close")]})
        await send({"type": "http.response.body", "body": body})


class SelectiveGZip(GZipMiddleware):
    """Compresses text for people on slow connections, except answers that depend on who is signed in.

    Compressing a page that holds a secret (a CSRF token) next to text an attacker can influence is the BREACH attack.
    Private answers are small, so leaving them uncompressed costs almost nothing.
    """

    def __init__(self, app, private_prefixes: tuple[str, ...], minimum_size: int = 500):
        super().__init__(app, minimum_size=minimum_size)
        self.private_prefixes = private_prefixes

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["path"].startswith(self.private_prefixes):
            return await self.app(scope, receive, send)
        await super().__call__(scope, receive, send)
