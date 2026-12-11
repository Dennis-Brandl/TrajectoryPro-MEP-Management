"""Accounts, roles, sessions and API keys. Separate from TrajectoryPro accounts."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.engine import Connection
from sqlalchemy.exc import IntegrityError

from .catalogue import ACTIONS, AREAS
from .repo import ApiError
from .schema import api_keys, role_permissions, roles, sessions, user_roles, users

COOKIE = "mission95_session"
MIN_PASSWORD = 10


@dataclass
class Principal:
    name: str
    kind: str                       # "user" or "api-key"
    is_admin: bool = False
    user_id: int | None = None
    display_name: str | None = None
    permissions: dict[str, set[str]] = field(default_factory=dict)

    def can(self, area: str, action: str) -> bool:
        return self.is_admin or action in self.permissions.get(area, ())

    def require(self, area: str, action: str) -> None:
        if not self.can(area, action):
            raise ApiError(403, "forbidden", f"You do not have '{action}' permission for {area}")

    def require_admin(self) -> None:
        if not self.is_admin:
            raise ApiError(403, "forbidden", "Administrator access is required")

    def public(self) -> dict:
        perms = {a: list(ACTIONS) for a in AREAS} if self.is_admin else \
            {a: sorted(v) for a, v in self.permissions.items()}
        return {"username": self.name, "display_name": self.display_name, "kind": self.kind,
                "is_admin": self.is_admin, "permissions": perms}


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2 ** 14, r=8, p=1)
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, salt, digest = stored.split("$")
        got = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2 ** 14, r=8, p=1)
        return hmac.compare_digest(got.hex(), digest)
    except (ValueError, TypeError):
        return False


def _sha(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _check_password(password: Any) -> str:
    if not isinstance(password, str) or len(password) < MIN_PASSWORD:
        raise ApiError(400, "invalid", f"password: at least {MIN_PASSWORD} characters")
    return password


def _permissions(conn: Connection, role_ids: list[int]) -> dict[str, set[str]]:
    perms: dict[str, set[str]] = {}
    if role_ids:
        for r in conn.execute(select(role_permissions.c.area, role_permissions.c.action)
                              .where(role_permissions.c.role_id.in_(role_ids))):
            perms.setdefault(r[0], set()).add(r[1])
    return perms


def has_admin(conn: Connection) -> bool:
    return conn.execute(select(users.c.id).where(users.c.is_admin, users.c.is_active)).first() is not None


def principal_from_session(conn: Connection, token: str | None) -> Principal | None:
    if not token:
        return None
    row = conn.execute(
        select(users).join(sessions, sessions.c.user_id == users.c.id)
        .where(sessions.c.token_hash == _sha(token), sessions.c.expires_at > func.now(), users.c.is_active)
    ).mappings().first()
    if row is None:
        return None
    rids = list(conn.execute(select(user_roles.c.role_id).where(user_roles.c.user_id == row["id"])).scalars())
    return Principal(row["username"], "user", row["is_admin"], row["id"], row["display_name"],
                     _permissions(conn, rids))


def principal_from_key(conn: Connection, key: str) -> Principal | None:
    row = conn.execute(select(api_keys).where(api_keys.c.key_hash == _sha(key), api_keys.c.is_active)
                       ).mappings().first()
    if row is None:
        return None
    conn.execute(update(api_keys).where(api_keys.c.id == row["id"]).values(last_used_at=func.now()))
    return Principal(f"api-key:{row['name']}", "api-key", permissions=_permissions(conn, [row["role_id"]]))


def login(conn: Connection, username: str, password: str, hours: int) -> str:
    name = username.strip()
    # Names that differ only in case can be left from an earlier version: the exact one wins.
    row = conn.execute(select(users).where(func.lower(users.c.username) == name.lower())
                       .order_by((users.c.username != name), users.c.id)).mappings().first()
    # Hash even when the user is unknown so timing does not reveal which usernames exist.
    stored = row["password_hash"] if row else "scrypt$00$00"
    if not verify_password(password, stored) or row is None or not row["is_active"]:
        raise ApiError(401, "unauthorized", "Wrong username or password")
    token = secrets.token_urlsafe(32)
    conn.execute(delete(sessions).where(sessions.c.expires_at < func.now()))
    conn.execute(insert(sessions).values(token_hash=_sha(token), user_id=row["id"],
                                         expires_at=datetime.now(timezone.utc) + timedelta(hours=hours)))
    return token


def logout(conn: Connection, token: str | None) -> None:
    if token:
        conn.execute(delete(sessions).where(sessions.c.token_hash == _sha(token)))


def change_password(conn: Connection, user_id: int, current: str, new: str, keep_token: str | None) -> None:
    stored = conn.execute(select(users.c.password_hash).where(users.c.id == user_id)).scalar_one()
    if not verify_password(current or "", stored):
        raise ApiError(403, "forbidden", "The current password is wrong")
    conn.execute(update(users).where(users.c.id == user_id).values(password_hash=hash_password(_check_password(new))))
    conn.execute(delete(sessions).where(sessions.c.user_id == user_id,
                                        sessions.c.token_hash != _sha(keep_token or "")))


# ---- administration ----------------------------------------------------------

def _wrap(fn):
    def inner(*a, **kw):
        try:
            return fn(*a, **kw)
        except IntegrityError as e:
            state = getattr(e.orig, "sqlstate", "")
            if state == "23505":
                raise ApiError(409, "conflict", "That name is already in use") from None
            if state == "23503":
                raise ApiError(409, "in_use", "It is still in use, or refers to something that does not exist") from None
            raise
    return inner


def list_users(conn: Connection) -> list[dict]:
    out = []
    for u in conn.execute(select(users).order_by(users.c.username)).mappings():
        d = {k: u[k] for k in ("id", "username", "display_name", "is_admin", "is_active")}
        d["roles"] = list(conn.execute(select(user_roles.c.role_id).where(user_roles.c.user_id == u["id"])).scalars())
        out.append(d)
    return out


@_wrap
def save_user(conn: Connection, body: dict, user_id: int | None = None, acting: int | None = None) -> dict:
    username = str(body.get("username") or "").strip()
    if not username:
        raise ApiError(400, "invalid", "username: required")
    vals: dict[str, Any] = {
        "username": username,
        "display_name": (str(body.get("display_name") or "").strip() or None),
        "is_admin": bool(body.get("is_admin", False)),
        "is_active": bool(body.get("is_active", True)),
    }
    # Sign-in ignores the case of the username, so two names that differ only in case would clash.
    clash = select(users.c.username).where(func.lower(users.c.username) == username.lower())
    if user_id is not None:
        clash = clash.where(users.c.id != user_id)
    taken = conn.execute(clash).scalar()
    if taken is not None:
        raise ApiError(409, "conflict", f"The username '{taken}' is already in use")
    if body.get("password") or user_id is None:
        vals["password_hash"] = hash_password(_check_password(body.get("password")))
    if user_id is None:
        user_id = conn.execute(insert(users).values(**vals).returning(users.c.id)).scalar_one()
    else:
        if conn.execute(update(users).where(users.c.id == user_id).values(**vals)).rowcount == 0:
            raise ApiError(404, "not_found", "No such user")
        if "password_hash" in vals or not vals["is_active"]:
            conn.execute(delete(sessions).where(sessions.c.user_id == user_id))
    if not has_admin(conn):
        raise ApiError(409, "conflict", "There must be at least one active administrator")
    conn.execute(delete(user_roles).where(user_roles.c.user_id == user_id))
    role_ids = sorted({int(r) for r in body.get("roles") or []})
    if role_ids:
        conn.execute(insert(user_roles), [{"user_id": user_id, "role_id": r} for r in role_ids])
    return next(u for u in list_users(conn) if u["id"] == user_id)


def delete_user(conn: Connection, user_id: int, acting: int | None) -> None:
    if user_id == acting:
        raise ApiError(409, "conflict", "You cannot delete your own account")
    if conn.execute(delete(users).where(users.c.id == user_id)).rowcount == 0:
        raise ApiError(404, "not_found", "No such user")
    if not has_admin(conn):
        raise ApiError(409, "conflict", "There must be at least one active administrator")


def list_roles(conn: Connection) -> list[dict]:
    out = []
    for r in conn.execute(select(roles).order_by(roles.c.name)).mappings():
        d = dict(r)
        d["permissions"] = {a: sorted(v) for a, v in _permissions(conn, [r["id"]]).items()}
        out.append(d)
    return out


@_wrap
def save_role(conn: Connection, body: dict, role_id: int | None = None) -> dict:
    name = str(body.get("name") or "").strip()
    if not name:
        raise ApiError(400, "invalid", "name: required")
    vals = {"name": name, "description": (str(body.get("description") or "").strip() or None)}
    perms = body.get("permissions") or {}
    rows = []
    for area, actions in perms.items() if isinstance(perms, dict) else ():
        for action in actions or []:
            if area not in AREAS or action not in ACTIONS:
                raise ApiError(400, "invalid", f"permissions: unknown permission {area}:{action}")
            rows.append({"area": area, "action": action})
    if role_id is None:
        role_id = conn.execute(insert(roles).values(**vals).returning(roles.c.id)).scalar_one()
    elif conn.execute(update(roles).where(roles.c.id == role_id).values(**vals)).rowcount == 0:
        raise ApiError(404, "not_found", "No such role")
    conn.execute(delete(role_permissions).where(role_permissions.c.role_id == role_id))
    if rows:
        conn.execute(insert(role_permissions), [{**r, "role_id": role_id} for r in rows])
    return next(r for r in list_roles(conn) if r["id"] == role_id)


@_wrap
def delete_role(conn: Connection, role_id: int) -> None:
    if conn.execute(delete(roles).where(roles.c.id == role_id)).rowcount == 0:
        raise ApiError(404, "not_found", "No such role")


def list_keys(conn: Connection) -> list[dict]:
    cols = [api_keys.c[k] for k in ("id", "name", "prefix", "role_id", "is_active", "created_at", "last_used_at")]
    return [{**r, "created_at": r["created_at"].isoformat(),
             "last_used_at": r["last_used_at"].isoformat() if r["last_used_at"] else None}
            for r in conn.execute(select(*cols).order_by(api_keys.c.name)).mappings()]


@_wrap
def create_key(conn: Connection, body: dict) -> dict:
    name = str(body.get("name") or "").strip()
    if not name or not body.get("role_id"):
        raise ApiError(400, "invalid", "name and role_id are required")
    key = "m95_" + secrets.token_urlsafe(32)
    kid = conn.execute(insert(api_keys).values(name=name, prefix=key[:8], key_hash=_sha(key),
                                               role_id=int(body["role_id"])).returning(api_keys.c.id)).scalar_one()
    return {**next(k for k in list_keys(conn) if k["id"] == kid), "key": key}


def delete_key(conn: Connection, key_id: int) -> None:
    if conn.execute(delete(api_keys).where(api_keys.c.id == key_id)).rowcount == 0:
        raise ApiError(404, "not_found", "No such API key")


def grant_new_areas(conn: Connection, areas: list[str]) -> None:
    """Give the seeded Viewer and Editor roles, where they still exist, a model area added by an upgrade."""
    for role, actions in (("Viewer", ["read"]), ("Editor", list(ACTIONS))):
        rid = conn.execute(select(roles.c.id).where(roles.c.name == role)).scalar()
        if rid is None:
            continue
        have = {(r.area, r.action) for r in conn.execute(
            select(role_permissions.c.area, role_permissions.c.action).where(role_permissions.c.role_id == rid))}
        rows = [{"role_id": rid, "area": a, "action": x} for a in areas for x in actions if (a, x) not in have]
        if rows:
            conn.execute(insert(role_permissions), rows)


def seed_roles(conn: Connection) -> None:
    data_areas = [a for a in AREAS if a != "enumerations"]
    save_role(conn, {"name": "Viewer", "description": "Read everything",
                     "permissions": {a: ["read"] for a in data_areas}})
    save_role(conn, {"name": "Editor", "description": "Create, change and delete all ISA-95 data",
                     "permissions": {a: list(ACTIONS) for a in data_areas}})
