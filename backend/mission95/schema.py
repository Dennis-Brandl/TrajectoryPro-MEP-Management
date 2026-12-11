"""Relational schema generated from the catalogue, plus the fixed system tables."""

from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import (
    BigInteger, Boolean, CheckConstraint, Column, DateTime, ForeignKey, Identity, Index, Integer,
    MetaData, Numeric, Table, Text, UniqueConstraint, func, text,
)
from sqlalchemy.dialects.postgresql import JSONB

from .catalogue import COLLECTIONS, ENUMERATIONS, F

metadata = MetaData()

SCALAR_KINDS = {"text", "number", "integer", "datetime", "enum", "lookup", "ref", "parent", "any", "ids"}


def enum_table_name(name: str) -> str:
    return "enum_" + name.replace("-", "_")


ENUM_TABLES: dict[str, Table] = {
    name: Table(
        enum_table_name(name), metadata,
        Column("value", Text, primary_key=True),
        Column("description", Text),
        Column("sort_order", Integer, nullable=False, server_default="0"),
        Column("is_active", Boolean, nullable=False, server_default=text("true")),
    )
    for name in ENUMERATIONS
}


@dataclass
class Node:
    """One table of a collection's composition tree."""

    table: Table
    fields: tuple[F, ...]
    top: bool
    recursive: str | None = None              # name of the self-recursive list field
    lists: dict[str, "Node"] = field(default_factory=dict)
    refs: dict[str, Table] = field(default_factory=dict)
    testables: dict[str, Table] = field(default_factory=dict)

    @property
    def pk(self):
        return self.table.c.id if self.top else self.table.c._pk


def _fk(target: str, **kw) -> ForeignKey:
    return ForeignKey(target, onupdate="CASCADE", ondelete=kw.get("ondelete", "RESTRICT"))


def _columns(fields: tuple[F, ...], table_name: str, top: bool) -> list:
    cols: list = []
    for f in fields:
        k = f.kind
        if f.name == "id":
            cols.append(Column("id", Text, primary_key=True) if top else Column("id", Text, nullable=False))
        elif k == "text":
            cols.append(Column(f.name, Text))
        elif k == "number":
            cols.append(Column(f.name, Numeric))
        elif k == "integer":
            cols.append(Column(f.name, Integer))
        elif k == "datetime":
            cols.append(Column(f.name, DateTime(timezone=True)))
        elif k == "enum":
            allowed = ", ".join("'" + v.replace("'", "''") + "'" for v in f.values)
            cols.append(Column(f.name, Text, nullable=not f.required))
            cols.append(CheckConstraint(f'"{f.name}" IN ({allowed})'))
        elif k == "lookup":
            cols.append(Column(f.name, Text, _fk(f"{enum_table_name(f.enum)}.value"), index=True))
        elif k == "ref":
            cols.append(Column(f.name, Text, _fk(f"{COLLECTIONS[f.ref].table}.id"),
                               nullable=not f.required, index=True))
        elif k == "parent":
            cols.append(Column(f.name, Text, _fk(f"{table_name}.id"), index=True))
        elif k in ("any", "ids"):
            cols.append(Column(f.name, JSONB))
        elif k == "object":
            cols.extend(Column(f"{f.name}__{s.name}", Text) for s in f.fields)
    return cols


def _build(table_name: str, fields: tuple[F, ...], owner: Node | None) -> Node:
    top = owner is None
    cols = _columns(fields, table_name, top)
    recursive = next((f.name for f in fields if f.kind == "list" and not f.fields), None)
    if top:
        cols += [
            Column("revision", Integer, nullable=False, server_default="1"),
            Column("created_at", DateTime(timezone=True), nullable=False, server_default=text("now()")),
            Column("updated_at", DateTime(timezone=True), nullable=False, server_default=text("now()")),
        ]
    else:
        cols = [
            Column("_pk", BigInteger, Identity(), primary_key=True),
            Column("_owner", owner.pk.type, _fk(f"{owner.table.name}.{owner.pk.name}", ondelete="CASCADE"),
                   nullable=False, index=True),
            Column("_parent", BigInteger, _fk(f"{table_name}._pk", ondelete="CASCADE"), index=True),
            Column("_pos", Integer, nullable=False),
        ] + cols
    node = Node(Table(table_name, metadata, *cols), fields, top, recursive)

    def part(name: str, *extra) -> Table:
        return Table(
            f"{table_name}_{name}", metadata,
            Column("_owner", node.pk.type, _fk(f"{table_name}.{node.pk.name}", ondelete="CASCADE"),
                   primary_key=True),
            Column("_pos", Integer, primary_key=True),
            *extra,
        )

    for f in fields:
        if f.kind == "refs":
            node.refs[f.name] = part(
                f.name, Column("target", Text, _fk(f"{COLLECTIONS[f.ref].table}.id"), nullable=False, index=True))
        elif f.kind == "testables":
            node.testables[f.name] = part(
                f.name, Column("object_type", Text, nullable=False), Column("object_id", Text, nullable=False))
        elif f.kind == "list" and f.fields:
            node.lists[f.name] = _build(f.table or f"{table_name}_{f.name}", f.fields, node)
    return node


NODES: dict[str, Node] = {c.name: _build(c.table, c.fields, None) for c in COLLECTIONS.values()}

# PostgreSQL silently truncates longer names, which would make two tables collide.
_too_long = [name for name in metadata.tables if len(name) > 63]
assert not _too_long, f"table names over 63 characters: {_too_long}"

# ---- system tables -----------------------------------------------------------

history = Table(
    "history", metadata,
    Column("seq", BigInteger, Identity(), primary_key=True),
    Column("at", DateTime(timezone=True), nullable=False, server_default=text("now()")),
    Column("actor", Text, nullable=False),
    Column("collection", Text, nullable=False, index=True),
    Column("object_id", Text, nullable=False, index=True),
    Column("operation", Text, nullable=False),
    Column("revision", Integer),
    Column("doc", JSONB),
)

app_meta = Table("app_meta", metadata, Column("key", Text, primary_key=True), Column("value", Text))

users = Table(
    "app_user", metadata,
    Column("id", Integer, Identity(), primary_key=True),
    Column("username", Text, nullable=False, unique=True),
    Column("display_name", Text),
    Column("password_hash", Text, nullable=False),
    Column("is_admin", Boolean, nullable=False, server_default=text("false")),
    Column("is_active", Boolean, nullable=False, server_default=text("true")),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=text("now()")),
)
# Sign-in ignores the case of the username.
Index("app_user_username_lower", func.lower(users.c.username), unique=True)
roles = Table(
    "app_role", metadata,
    Column("id", Integer, Identity(), primary_key=True),
    Column("name", Text, nullable=False, unique=True),
    Column("description", Text),
)
role_permissions = Table(
    "app_role_permission", metadata,
    Column("role_id", Integer, ForeignKey("app_role.id", ondelete="CASCADE"), primary_key=True),
    Column("area", Text, primary_key=True),
    Column("action", Text, primary_key=True),
)
user_roles = Table(
    "app_user_role", metadata,
    Column("user_id", Integer, ForeignKey("app_user.id", ondelete="CASCADE"), primary_key=True),
    Column("role_id", Integer, ForeignKey("app_role.id", ondelete="RESTRICT"), primary_key=True),
)
sessions = Table(
    "app_session", metadata,
    Column("token_hash", Text, primary_key=True),
    Column("user_id", Integer, ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=False),
)
api_keys = Table(
    "app_api_key", metadata,
    Column("id", Integer, Identity(), primary_key=True),
    Column("name", Text, nullable=False),
    Column("prefix", Text, nullable=False),
    Column("key_hash", Text, nullable=False, unique=True),
    Column("role_id", Integer, ForeignKey("app_role.id", ondelete="RESTRICT"), nullable=False),
    Column("is_active", Boolean, nullable=False, server_default=text("true")),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=text("now()")),
    Column("last_used_at", DateTime(timezone=True)),
    UniqueConstraint("name"),
)
