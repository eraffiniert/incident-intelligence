import re
import sqlite3
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from time import perf_counter
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from starlette.datastructures import Headers, MutableHeaders
from starlette.exceptions import HTTPException
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.staticfiles import StaticFiles
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .api import build_router
from .runs import LOGGER, Worker
from .scenarios import load_checkout
from .settings import MAX_BODY_BYTES, Settings
from .store import Database, Problem, canonical, new_id

LOCAL_HOST = re.compile(r"(?:localhost|127\.0\.0\.1)(?::[0-9]{1,5})?")
READ_METHODS = {"GET", "HEAD", "OPTIONS"}


def error_response(
    request_id: str,
    status: int,
    code: str,
    message: str,
    details: list[dict[str, Any]] | None = None,
) -> JSONResponse:
    return JSONResponse(
        {"code": code, "message": message, "request_id": request_id, "details": details or []},
        status_code=status,
    )


class LocalBoundary:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = new_id()
        scope.setdefault("state", {})["request_id"] = request_id
        headers = Headers(scope=scope)
        host = headers.get("host", "")
        started = perf_counter()

        async def send_with_metadata(message: Message) -> None:
            if message["type"] == "http.response.start":
                response_headers = MutableHeaders(scope=message)
                response_headers["X-Request-ID"] = request_id
                response_headers["X-Content-Type-Options"] = "nosniff"
                response_headers["X-Frame-Options"] = "DENY"
                response_headers["Referrer-Policy"] = "no-referrer"
                if scope["path"].startswith("/api/"):
                    response_headers["Cache-Control"] = "no-store"
                    LOGGER.info(
                        canonical(
                            {
                                "event": "request",
                                "request_id": request_id,
                                "method": scope["method"],
                                "route": getattr(scope.get("route"), "path", "unmatched"),
                                "status": message["status"],
                                "mode": "mock",
                                "duration_ms": int((perf_counter() - started) * 1000),
                            }
                        )
                    )
            await send(message)

        async def reject(status: int, code: str, message: str) -> None:
            await error_response(request_id, status, code, message)(
                scope, receive, send_with_metadata
            )

        if LOCAL_HOST.fullmatch(host) is None:
            await reject(400, "invalid_host", "Open the workspace on localhost or 127.0.0.1.")
            return
        if scope["method"] in READ_METHODS:
            await self.app(scope, receive, send_with_metadata)
            return

        origin = headers.get("origin")
        if (origin is not None and origin != f"http://{host}") or headers.get(
            "sec-fetch-site"
        ) == "cross-site":
            await reject(403, "invalid_origin", "Send changes from the local workspace origin.")
            return

        content = bytearray()
        while True:
            chunk = await receive()
            if chunk["type"] == "http.disconnect":
                return
            body = chunk.get("body", b"")
            if len(content) + len(body) > MAX_BODY_BYTES:
                await reject(413, "body_too_large", "Requests must fit in 1 MiB.")
                return
            content.extend(body)
            if not chunk.get("more_body", False):
                break

        media_type = headers.get("content-type", "").split(";", 1)[0].strip().lower()
        if content and media_type != "application/json":
            await reject(415, "json_required", "Send a JSON request body.")
            return
        delivered = False

        async def replay() -> Message:
            nonlocal delivered
            if delivered:
                return await receive()
            delivered = True
            return {"type": "http.request", "body": bytes(content), "more_body": False}

        await self.app(scope, replay, send_with_metadata)


def create_app(settings: Settings | None = None, *, start_worker: bool = True) -> FastAPI:
    config = settings or Settings.from_env()
    db = Database(config.database)
    worker = Worker(db, config)
    scenario = load_checkout()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        db.migrate()
        if start_worker:
            worker.start()
        try:
            yield
        finally:
            worker.stop()

    app = FastAPI(title="Incident Intelligence", version="0.1.0", lifespan=lifespan)
    app.state.worker = worker
    app.add_middleware(LocalBoundary)
    app.include_router(build_router(db, scenario, worker, config))

    @app.exception_handler(Problem)
    async def domain_error(request: Request, error: Problem) -> Response:
        return error_response(request.state.request_id, error.status, error.code, error.message)

    @app.exception_handler(RequestValidationError)
    async def invalid_input(request: Request, error: RequestValidationError) -> Response:
        details = [
            {"field": ".".join(str(part) for part in item["loc"]), "message": item["msg"]}
            for item in error.errors()[:10]
            if item["type"] != "extra_forbidden"
        ]
        return error_response(
            request.state.request_id, 422, "invalid_input", "Check the submitted fields.", details
        )

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, error: HTTPException) -> Response:
        message = (
            "Resource not found." if error.status_code == 404 else "The request is unavailable."
        )
        return error_response(request.state.request_id, error.status_code, "http_error", message)

    @app.exception_handler(sqlite3.Error)
    async def database_error(request: Request, _: sqlite3.Error) -> Response:
        return error_response(
            request.state.request_id, 503, "database_unavailable", "Local storage is unavailable."
        )

    index = config.web / "index.html"
    if (config.web / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=config.web / "assets"), name="web-assets")

    @app.get("/", include_in_schema=False)
    @app.get("/incidents/{path:path}", include_in_schema=False)
    @app.get("/settings", include_in_schema=False)
    @app.get("/about", include_in_schema=False)
    def web(path: str = "") -> Response:
        if not index.is_file():
            return JSONResponse(
                {"message": "Build the web console or start the Vite development server."},
                status_code=503,
            )
        return FileResponse(
            index,
            headers={
                "Cache-Control": "no-cache",
                "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'",
            },
        )

    return app


app = create_app()
