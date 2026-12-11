"""FastAPI application: ISA-95 REST API, account administration and the web UI."""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path
from typing import Any

from fastapi import Body, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from sqlalchemy import create_engine, select

from . import auth, b2mml, repo
from .catalogue import COLLECTIONS, ENUMERATIONS, describe
from .migrate import migrate
from .repo import ApiError


def _url(url: str) -> str:
    for prefix in ("postgresql://", "postgres://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


MAX_JSON_BYTES = 10 * 1024 * 1024


class _TooLarge(HTTPException):
    """An HTTPException, so that it passes through the parsing of the request body unchanged."""

    def __init__(self, message: str):
        super().__init__(413, message)


class _BodyLimit:
    """Refuse a request body that is too large, by its Content-Length where there is one and
    otherwise as it arrives, so that the server never holds more than the limit in memory."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] not in ("POST", "PUT", "PATCH"):
            return await self.app(scope, receive, send)
        b2 = scope["path"].rstrip("/") == "/v1/b2mml"
        limit = b2mml.MAX_BYTES if b2 else MAX_JSON_BYTES
        message = f"The request is larger than {limit // (1024 * 1024)} MB"
        declared = dict(scope["headers"]).get(b"content-length", b"")
        if declared.isdigit() and int(declared) > limit:
            response = JSONResponse({"error": "too_large", "message": message}, status_code=413)
            return await response(scope, receive, send)
        seen = 0

        async def limited():
            nonlocal seen
            msg = await receive()
            if msg["type"] == "http.request":
                seen += len(msg.get("body", b""))
                if seen > limit:
                    raise _TooLarge(message)
            return msg

        await self.app(scope, limited, send)


def create_app(database_url: str | None = None, static_dir: str | None = None) -> FastAPI:
    database_url = database_url or os.environ.get("MISSION95_DATABASE_URL")
    if not database_url:
        raise RuntimeError("Set MISSION95_DATABASE_URL, e.g. postgresql://user:password@localhost:5432/mission95")
    session_hours = int(os.environ.get("MISSION95_SESSION_HOURS", "12"))
    cookie_secure = os.environ.get("MISSION95_COOKIE_SECURE", "false").lower() == "true"
    static = Path(static_dir or os.environ.get("MISSION95_STATIC_DIR")
                  or Path(__file__).resolve().parents[2] / "frontend" / "dist")

    engine = create_engine(_url(database_url), pool_pre_ping=True)
    migrate(engine)

    app = FastAPI(title="TrajectoryPro Mission 95", version="0.1.0",
                  description="ISA-95 material, equipment and personnel data for TrajectoryPro.")
    app.state.engine = engine
    app.add_middleware(_BodyLimit)

    @app.exception_handler(ApiError)
    def _api_error(_: Request, e: ApiError):
        body: dict[str, Any] = {"error": e.error, "message": e.message}
        if e.details:
            body["details"] = e.details
        return JSONResponse(body, status_code=e.status)

    @app.exception_handler(_TooLarge)
    def _too_large(_: Request, e: _TooLarge):
        return JSONResponse({"error": "too_large", "message": e.detail}, status_code=413)

    def who(request: Request) -> auth.Principal:
        header = request.headers.get("authorization", "")
        with engine.begin() as conn:
            if header.lower().startswith("bearer "):
                p = auth.principal_from_key(conn, header[7:].strip())
            else:
                p = auth.principal_from_session(conn, request.cookies.get(auth.COOKIE))
        if p is None:
            raise ApiError(401, "unauthorized", "Sign in, or send a valid API key as a Bearer token")
        return p

    def coll(name: str):
        if name not in COLLECTIONS:
            raise ApiError(404, "not_found", f"No collection '{name}'")
        return COLLECTIONS[name]

    def obj(body: Any) -> dict:
        if not isinstance(body, dict):
            raise ApiError(400, "invalid", "expected a JSON object")
        return body

    @app.get("/health")
    def health():
        with engine.connect() as conn:
            conn.execute(select(1))
        return {"status": "ok"}

    # ---- sign-in -------------------------------------------------------------

    def set_cookie(response: Response, token: str) -> None:
        response.set_cookie(auth.COOKIE, token, max_age=session_hours * 3600, httponly=True,
                            samesite="strict", secure=cookie_secure, path="/")

    @app.get("/api/auth/status")
    def auth_status(request: Request):
        with engine.begin() as conn:
            p = auth.principal_from_session(conn, request.cookies.get(auth.COOKIE))
            return {"has_admin": auth.has_admin(conn), "user": p.public() if p else None}

    @app.post("/api/auth/setup")
    def auth_setup(response: Response, body: Any = Body(...)):
        """Create the first administrator. Refused once an administrator exists."""
        body = obj(body)
        with engine.begin() as conn:
            if auth.has_admin(conn):
                raise ApiError(409, "conflict", "An administrator already exists")
            auth.save_user(conn, {**body, "is_admin": True, "is_active": True, "roles": []})
            set_cookie(response, auth.login(conn, body["username"], body["password"], session_hours))
        return {"ok": True}

    @app.post("/api/auth/login")
    def auth_login(response: Response, body: Any = Body(...)):
        body = obj(body)
        with engine.begin() as conn:
            token = auth.login(conn, str(body.get("username") or ""), str(body.get("password") or ""),
                               session_hours)
        set_cookie(response, token)
        return {"ok": True}

    @app.post("/api/auth/logout")
    def auth_logout(request: Request, response: Response):
        with engine.begin() as conn:
            auth.logout(conn, request.cookies.get(auth.COOKIE))
        response.delete_cookie(auth.COOKIE, path="/")
        return {"ok": True}

    @app.post("/api/auth/password")
    def auth_password(request: Request, body: Any = Body(...)):
        p, body = who(request), obj(body)
        if p.user_id is None:
            raise ApiError(403, "forbidden", "API keys have no password")
        with engine.begin() as conn:
            auth.change_password(conn, p.user_id, body.get("current"), body.get("new"),
                                 request.cookies.get(auth.COOKIE))
        return {"ok": True}

    # ---- administration ------------------------------------------------------

    def admin(request: Request) -> auth.Principal:
        p = who(request)
        p.require_admin()
        return p

    @app.get("/api/admin/users")
    def users_list(request: Request):
        admin(request)
        with engine.begin() as conn:
            return auth.list_users(conn)

    @app.post("/api/admin/users", status_code=201)
    def users_create(request: Request, body: Any = Body(...)):
        admin(request)
        with engine.begin() as conn:
            return auth.save_user(conn, obj(body))

    @app.put("/api/admin/users/{user_id}")
    def users_update(user_id: int, request: Request, body: Any = Body(...)):
        admin(request)
        with engine.begin() as conn:
            return auth.save_user(conn, obj(body), user_id)

    @app.delete("/api/admin/users/{user_id}", status_code=204)
    def users_delete(user_id: int, request: Request):
        p = admin(request)
        with engine.begin() as conn:
            auth.delete_user(conn, user_id, p.user_id)

    @app.get("/api/admin/roles")
    def roles_list(request: Request):
        admin(request)
        with engine.begin() as conn:
            return auth.list_roles(conn)

    @app.post("/api/admin/roles", status_code=201)
    def roles_create(request: Request, body: Any = Body(...)):
        admin(request)
        with engine.begin() as conn:
            return auth.save_role(conn, obj(body))

    @app.put("/api/admin/roles/{role_id}")
    def roles_update(role_id: int, request: Request, body: Any = Body(...)):
        admin(request)
        with engine.begin() as conn:
            return auth.save_role(conn, obj(body), role_id)

    @app.delete("/api/admin/roles/{role_id}", status_code=204)
    def roles_delete(role_id: int, request: Request):
        admin(request)
        with engine.begin() as conn:
            auth.delete_role(conn, role_id)

    @app.get("/api/admin/api-keys")
    def keys_list(request: Request):
        admin(request)
        with engine.begin() as conn:
            return auth.list_keys(conn)

    @app.post("/api/admin/api-keys", status_code=201)
    def keys_create(request: Request, body: Any = Body(...)):
        """The key itself is returned only here, once."""
        admin(request)
        with engine.begin() as conn:
            return auth.create_key(conn, obj(body))

    @app.delete("/api/admin/api-keys/{key_id}", status_code=204)
    def keys_delete(key_id: int, request: Request):
        admin(request)
        with engine.begin() as conn:
            auth.delete_key(conn, key_id)

    # ---- ISA-95 data ---------------------------------------------------------

    @app.get("/v1/models")
    def models(request: Request):
        who(request)
        return {**describe(), "b2mml_areas": list(b2mml.DOCUMENTS)}

    @app.get("/v1/enumerations")
    def enums(request: Request):
        who(request)
        with engine.begin() as conn:
            return {name: {"title": title, "values": repo.enum_list(conn, name)}
                    for name, (title, _) in ENUMERATIONS.items()}

    @app.get("/v1/enumerations/{name}")
    def enum_get(name: str, request: Request):
        who(request)
        with engine.begin() as conn:
            return repo.enum_list(conn, name)

    @app.post("/v1/enumerations/{name}", status_code=201)
    def enum_create(name: str, request: Request, body: Any = Body(...)):
        p = who(request)
        p.require("enumerations", "create")
        with engine.begin() as conn:
            return repo.enum_save(conn, name, body, p.name)

    @app.put("/v1/enumerations/{name}/{value:path}")
    def enum_update(name: str, value: str, request: Request, body: Any = Body(...)):
        """Renaming a value updates every object that uses it."""
        p = who(request)
        p.require("enumerations", "update")
        with engine.begin() as conn:
            return repo.enum_save(conn, name, body, p.name, value)

    @app.delete("/v1/enumerations/{name}/{value:path}", status_code=204)
    def enum_delete(name: str, value: str, request: Request):
        p = who(request)
        p.require("enumerations", "delete")
        with engine.begin() as conn:
            repo.enum_remove(conn, name, value, p.name)

    # ---- B2MML ---------------------------------------------------------------

    def xml_file(data: bytes, name: str, media: str = "application/xml") -> Response:
        return Response(data, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"'})

    @app.get("/v1/b2mml")
    def b2mml_export_all(request: Request):
        """A zip archive with one B2MML V7.0 document per model area the caller may read."""
        p = who(request)
        areas = [a for a in b2mml.DOCUMENTS if p.can(a, "read")]
        if not areas:
            raise ApiError(403, "forbidden", "You do not have 'read' permission for any model area")
        with engine.begin() as conn:
            return xml_file(b2mml.export_zip(conn, areas), "mission95-b2mml.zip", "application/zip")

    @app.get("/v1/b2mml/{area}")
    def b2mml_export(area: str, request: Request):
        """Every object of a model area as B2MML V7.0: one document, or a zip archive of documents
        for the areas B2MML has no information document for (work schedule, work performance)."""
        p = who(request)
        if area in b2mml.DOCUMENTS:
            p.require(area, "read")
        with engine.begin() as conn:
            if b2mml.DOCUMENTS.get(area, ("",))[0] is None:
                return xml_file(b2mml.export_zip(conn, [area]), f"mission95-{area}.zip", "application/zip")
            return xml_file(b2mml.export_area(conn, area), f"mission95-{area}.xml")

    @app.post("/v1/b2mml")
    async def b2mml_import(request: Request, dry_run: bool = False):
        """Import B2MML V7.0. The body is one XML document, a zip archive of XML documents, or JSON
        {"files": [{"name": ..., "content_base64": ...}]} (or "content" for text). Everything is imported together or not at all.
        With ?dry_run=true the import is checked and reported but nothing is stored."""
        p = await run_in_threadpool(who, request)      # before the body is read
        data = await request.body()                    # no larger than the limit: see _BodyLimit
        is_json = request.headers.get("content-type", "").split(";")[0].strip() == "application/json"

        def work() -> dict:
            docs = [("document", data)]
            if is_json:
                try:
                    # content_base64 carries the file's own bytes, whatever its encoding; content is text.
                    docs = [(str(f["name"]), base64.b64decode(f["content_base64"], validate=True)
                             if "content_base64" in f else str(f["content"]).encode("utf-8"))
                            for f in json.loads(data)["files"]]
                except (ValueError, KeyError, TypeError):
                    raise ApiError(400, "invalid", 'expected {"files": [{"name": ..., "content_base64": ...}]} '
                                   'or {"files": [{"name": ..., "content": ...}]}') from None
            with engine.connect() as conn:
                tx = conn.begin()
                try:
                    report = b2mml.import_documents(conn, docs, p.name, p)
                except BaseException:
                    tx.rollback()
                    raise
                tx.rollback() if dry_run else tx.commit()
            return {**report, "dry_run": dry_run}

        return await run_in_threadpool(work)

    @app.get("/v1/{collection}")
    def list_(collection: str, request: Request):
        c, p = coll(collection), who(request)
        p.require(c.area, "read")
        with engine.begin() as conn:
            return repo.list_objects(conn, c, dict(request.query_params))

    @app.post("/v1/{collection}", status_code=201)
    def create(collection: str, request: Request, body: Any = Body(...)):
        c, p = coll(collection), who(request)
        p.require(c.area, "create")
        with engine.begin() as conn:
            return repo.save(conn, c, body, p.name)

    @app.get("/v1/{collection}/{oid:path}/history")
    def history_(collection: str, oid: str, request: Request):
        c, p = coll(collection), who(request)
        p.require(c.area, "read")
        with engine.begin() as conn:
            return repo.get_history(conn, c, oid)

    @app.get("/v1/{collection}/{oid:path}")
    def read(collection: str, oid: str, request: Request):
        c, p = coll(collection), who(request)
        p.require(c.area, "read")
        with engine.begin() as conn:
            return repo.get(conn, c, oid)

    @app.put("/v1/{collection}/{oid:path}")
    def replace(collection: str, oid: str, request: Request, body: Any = Body(...)):
        c, p = coll(collection), who(request)
        p.require(c.area, "update")
        with engine.begin() as conn:
            return repo.save(conn, c, body, p.name, oid=oid, if_match=request.headers.get("if-match"))

    @app.patch("/v1/{collection}/{oid:path}")
    def merge(collection: str, oid: str, request: Request, body: Any = Body(...)):
        c, p = coll(collection), who(request)
        p.require(c.area, "update")
        with engine.begin() as conn:
            return repo.save(conn, c, body, p.name, oid=oid, if_match=request.headers.get("if-match"),
                             merge=True)

    @app.delete("/v1/{collection}/{oid:path}", status_code=204)
    def delete(collection: str, oid: str, request: Request):
        c, p = coll(collection), who(request)
        p.require(c.area, "delete")
        with engine.begin() as conn:
            repo.remove(conn, c, oid, p.name)

    # ---- web UI --------------------------------------------------------------

    if (static / "index.html").is_file():
        app.mount("/assets", StaticFiles(directory=static / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            if path.startswith(("v1/", "api/")):
                raise ApiError(404, "not_found", "Not found")
            return FileResponse(static / "index.html", headers={"Cache-Control": "no-cache"})

    return app
