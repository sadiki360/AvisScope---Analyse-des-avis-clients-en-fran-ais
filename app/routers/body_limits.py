from starlette.datastructures import Headers
from starlette.responses import JSONResponse, PlainTextResponse

from app.schemas.reviews import MAX_CSV_BYTES

CSV_PATH = "/organization/reviews/import"
API_PATHS = {"/api/v1/reviews", "/api/v1/reviews/batch"}


class ImportBodyLimit:
    """Borne le corps total avant la lecture du formulaire ou du JSON."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] != "POST":
            await self.app(scope, receive, send)
            return
        path = scope["path"]
        if path == CSV_PATH:
            limit = MAX_CSV_BYTES + 16_384
            too_large = PlainTextResponse("Le formulaire d’import dépasse la taille autorisée.", 413)
        elif path in API_PATHS:
            limit = 2 * MAX_CSV_BYTES
            too_large = JSONResponse({"detail": "Le corps JSON dépasse 2 Mio."}, 413)
        else:
            await self.app(scope, receive, send)
            return

        length = Headers(scope=scope).get("content-length", "")
        if length.isdecimal() and (len(length) > 12 or int(length) > limit):
            await too_large(scope, receive, send)
            return
        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            if len(body) + len(chunk) > limit:
                await too_large(scope, receive, send)
                return
            body.extend(chunk)
            if not message.get("more_body"):
                break

        async def replay():
            nonlocal body
            if body is None:
                return await receive()
            chunk, body = bytes(body), None
            return {"type": "http.request", "body": chunk, "more_body": False}

        await self.app(scope, replay, send)
