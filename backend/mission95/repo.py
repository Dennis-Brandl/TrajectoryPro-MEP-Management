"""Document <-> relational rows: read, list, create, update, delete, history."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import delete, exists, func, insert, or_, select, update
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DataError, IntegrityError

from .catalogue import (
    COLLECTIONS, ENUMERATIONS, LOCATION_TYPE_COLLECTIONS, PRODUCED_USES, RESOURCE_TYPE_COLLECTIONS,
    TESTABLE_OBJECT_TYPES, Collection, F,
)
from .schema import ENUM_TABLES, NODES, SCALAR_KINDS, Node, history
from .validation import Check, normalize


class ApiError(Exception):
    def __init__(self, status: int, error: str, message: str, details: list[str] | None = None):
        super().__init__(message)
        self.status, self.error, self.message, self.details = status, error, message, details


def translate(e: IntegrityError) -> ApiError:
    """Turn a PostgreSQL constraint violation into a client error."""
    orig = e.orig
    state = getattr(orig, "sqlstate", None)
    diag = getattr(orig, "diag", None)
    detail = (getattr(diag, "message_detail", None) or str(orig)).strip()
    if state == "23503":
        m = re.search(r'Key \((.+?)\)=\((.*?)\) is (not present in|still referenced from) table "(.+?)"', detail)
        if m and m.group(3).startswith("still"):
            return ApiError(409, "in_use", f"'{m.group(2)}' is still referenced from {m.group(4)}")
        if m:
            name = "reference" if m.group(1) == "target" else m.group(1)
            return ApiError(422, "unknown_reference", f"{name}: '{m.group(2)}' does not exist")
        return ApiError(422, "unknown_reference", detail)
    if state == "23505":
        return ApiError(409, "conflict", detail)
    return ApiError(400, "invalid", detail)


def _reason(e: DataError) -> str:
    diag = getattr(e.orig, "diag", None)
    return (getattr(diag, "message_primary", None) or str(e.orig)).strip()


def _out(v: Any) -> Any:
    if isinstance(v, Decimal):
        return int(v) if v == v.to_integral_value() else float(v)
    if isinstance(v, datetime):
        return v.isoformat()
    return v


# ---- read --------------------------------------------------------------------

def _row_doc(node: Node, row) -> dict:
    doc: dict[str, Any] = {}
    for f in node.fields:
        if f.kind in SCALAR_KINDS:
            doc[f.name] = _out(row[f.name])
            if f.kind == "ids":
                doc[f.name] = doc[f.name] or []
        elif f.kind == "object":
            sub = {s.name: row[f"{f.name}__{s.name}"] for s in f.fields}
            doc[f.name] = sub if any(v is not None for v in sub.values()) else None
        else:
            doc[f.name] = []
    if node.top:
        doc.update(revision=row["revision"], created_at=_out(row["created_at"]), updated_at=_out(row["updated_at"]))
    return doc


def _hydrate(conn: Connection, node: Node, rows: list) -> dict[Any, dict]:
    """Build documents for `rows` of `node.table`, keyed by primary key, in order."""
    pkname = node.pk.name
    docs = {r[pkname]: _row_doc(node, r) for r in rows}
    if not docs:
        return docs
    pks = list(docs)
    for name, t in node.refs.items():
        for r in conn.execute(select(t.c["_owner"], t.c.target).where(t.c["_owner"].in_(pks))
                              .order_by(t.c["_owner"], t.c["_pos"])):
            docs[r[0]][name].append(r[1])
    for name, t in node.testables.items():
        for r in conn.execute(select(t.c["_owner"], t.c.object_type, t.c.object_id)
                              .where(t.c["_owner"].in_(pks)).order_by(t.c["_owner"], t.c["_pos"])):
            docs[r[0]][name].append({"object_type": r[1], "object_id": r[2]})
    for name, child in node.lists.items():
        ct = child.table
        crows = conn.execute(select(ct).where(ct.c["_owner"].in_(pks))
                             .order_by(ct.c["_owner"], ct.c["_pos"])).mappings().all()
        cdocs = _hydrate(conn, child, crows)
        for r in crows:
            if r["_parent"] is None:
                docs[r["_owner"]][name].append(cdocs[r["_pk"]])
            else:
                cdocs[r["_parent"]][child.recursive].append(cdocs[r["_pk"]])
    for f in node.fields:
        if f.kind == "children":
            t = node.table
            for r in conn.execute(select(t.c.parent, t.c.id).where(t.c.parent.in_(pks)).order_by(t.c.id)):
                docs[r[0]][f.name].append(r[1])
        elif f.kind == "members":
            t = NODES[f.ref].table
            for r in conn.execute(select(t.c[f.via], t.c.id).where(t.c[f.via].in_(pks)).order_by(t.c.id)):
                docs[r[0]][f.name].append(r[1])
    return docs


def get(conn: Connection, coll: Collection, oid: str) -> dict:
    node = NODES[coll.name]
    rows = conn.execute(select(node.table).where(node.table.c.id == oid)).mappings().all()
    if not rows:
        raise ApiError(404, "not_found", f"{coll.object_name} '{oid}' not found")
    return _hydrate(conn, node, rows)[oid]


def list_objects(conn: Connection, coll: Collection, params: dict[str, str]) -> dict:
    node, t = NODES[coll.name], NODES[coll.name].table
    by_name = {f.name: f for f in coll.fields}
    conds = []
    try:
        limit = min(max(int(params.pop("limit", 100)), 1), 1000)
        offset = max(int(params.pop("offset", 0)), 0)
    except ValueError:
        raise ApiError(400, "invalid", "limit and offset must be integers") from None
    q = params.pop("q", "").strip()
    if q:
        like = f"%{q}%"
        conds.append(or_(*[t.c[c].ilike(like) for c in ("id", "description", "name") if c in t.c]))
    for key, value in params.items():
        f = by_name.get(key)
        if f is None or f.kind in ("list", "object", "testables", "any", "children", "members"):
            raise ApiError(400, "invalid", f"'{key}' is not a filter of {coll.name}")
        if f.kind == "refs":
            a = node.refs[key]
            conds.append(exists().where(a.c["_owner"] == t.c.id, a.c.target == value))
        elif f.kind == "ids":
            conds.append(t.c[key].contains([value]))
        elif value == "null":
            conds.append(t.c[key].is_(None))
        else:
            conds.append(t.c[key] == _filter_value(f, value))
    try:
        total = conn.execute(select(func.count()).select_from(t).where(*conds)).scalar_one()
        rows = conn.execute(select(t).where(*conds).order_by(t.c.id).limit(limit).offset(offset)).mappings().all()
    except DataError as e:  # a value the column's type cannot hold, such as a number out of range
        raise ApiError(400, "invalid", f"bad filter value: {_reason(e)}") from None
    return {"items": list(_hydrate(conn, node, rows).values()), "total": total, "limit": limit, "offset": offset}


def _filter_value(f: F, value: str) -> Any:
    """A filter value as the type of its column; a value of the wrong type is the client's error."""
    try:
        if f.kind in ("number", "integer"):
            n = Decimal(value.strip())
            if not n.is_finite() or (f.kind == "integer" and n != n.to_integral_value()):
                raise InvalidOperation
            return int(n) if f.kind == "integer" else n
        if f.kind == "datetime":
            d = datetime.fromisoformat(value.strip())
            return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (InvalidOperation, ValueError):
        what = {"number": "a number", "integer": "an integer", "datetime": "an ISO 8601 date-time"}[f.kind]
        raise ApiError(400, "invalid", f"bad filter value: {f.name} must be {what}") from None
    return value


def get_history(conn: Connection, coll: Collection, oid: str) -> list[dict]:
    rows = conn.execute(select(history).where(history.c.collection == coll.name, history.c.object_id == oid)
                        .order_by(history.c.seq.desc())).mappings().all()
    return [{**r, "at": _out(r["at"])} for r in rows]


# ---- write -------------------------------------------------------------------

def _values(node: Node, doc: dict) -> dict:
    vals: dict[str, Any] = {}
    for f in node.fields:
        if f.kind in SCALAR_KINDS:
            vals[f.name] = doc.get(f.name)
        elif f.kind == "object":
            sub = doc.get(f.name) or {}
            for s in f.fields:
                vals[f"{f.name}__{s.name}"] = sub.get(s.name)
    return vals


def _write_parts(conn: Connection, node: Node, doc: dict, pk: Any) -> None:
    for name, t in node.refs.items():
        if doc.get(name):
            conn.execute(insert(t), [{"_owner": pk, "_pos": i, "target": v} for i, v in enumerate(doc[name])])
    for name, t in node.testables.items():
        if doc.get(name):
            conn.execute(insert(t), [{"_owner": pk, "_pos": i, **v} for i, v in enumerate(doc[name])])
    for name, child in node.lists.items():
        for i, item in enumerate(doc.get(name) or []):
            _insert_child(conn, child, item, pk, None, i)


def _insert_child(conn: Connection, node: Node, item: dict, owner: Any, parent: Any, pos: int) -> None:
    vals = {**_values(node, item), "_owner": owner, "_parent": parent, "_pos": pos}
    pk = conn.execute(insert(node.table).values(**vals).returning(node.table.c["_pk"])).scalar_one()
    _write_parts(conn, node, item, pk)
    if node.recursive:
        for j, sub in enumerate(item.get(node.recursive) or []):
            _insert_child(conn, node, sub, owner, pk, j)


def _clean(conn: Connection, coll: Collection, body: Any) -> dict:
    errors: list[str] = []
    checks: list[Check] = []
    doc = normalize(coll.fields, body, "", errors, checks)
    if errors:
        raise ApiError(400, "invalid", "The document is not valid", errors)
    for target, oid, path in checks:
        t = NODES[target].table
        if not conn.execute(select(t.c.id).where(t.c.id == oid)).first():
            errors.append(f"{path}: {COLLECTIONS[target].object_name.lower()} '{oid}' does not exist")
    if errors:
        raise ApiError(422, "unknown_reference", "The document refers to objects that do not exist", errors)
    if coll.name == "operations-definitions":
        produced: list[str] = []
        for seg in doc["segments"]:
            for spec in seg["material_specifications"]:
                d = spec.get("material_definition")
                if d and spec.get("material_use") in PRODUCED_USES and d not in produced:
                    produced.append(d)
        doc["produces"] = produced
    return doc


def _record(conn: Connection, coll: Collection, oid: str, op: str, actor: str, doc: dict | None) -> None:
    conn.execute(insert(history).values(actor=actor, collection=coll.name, object_id=oid, operation=op,
                                        revision=doc["revision"] if doc else None, doc=doc))


def _check_no_cycle(conn: Connection, coll: Collection, oid: str) -> None:
    t, seen, cur = NODES[coll.name].table, {oid}, oid
    while True:
        cur = conn.execute(select(t.c.parent).where(t.c.id == cur)).scalar()
        if cur is None:
            return
        if cur in seen:
            raise ApiError(422, "cycle", f"'{oid}' cannot be its own ancestor")
        seen.add(cur)


def _set_children(conn: Connection, coll: Collection, oid: str, children: list[str], actor: str) -> None:
    """Make `children` exactly the objects whose parent is `oid`."""
    t = NODES[coll.name].table
    current = set(conn.execute(select(t.c.id).where(t.c.parent == oid)).scalars())
    changed = [(c, None) for c in current - set(children)] + [(c, oid) for c in children if c not in current]
    for cid, parent in changed:
        res = conn.execute(update(t).where(t.c.id == cid)
                           .values(parent=parent, revision=t.c.revision + 1, updated_at=func.now()))
        if res.rowcount == 0:
            raise ApiError(422, "unknown_reference", f"children: '{cid}' does not exist")
    for cid, _ in changed:
        _record(conn, coll, cid, "update", actor, get(conn, coll, cid))


def save(conn: Connection, coll: Collection, body: Any, actor: str, *, oid: str | None = None,
         if_match: str | None = None, merge: bool = False) -> dict:
    """Create (oid is None) or replace/merge an object. Returns the stored document."""
    node, t = NODES[coll.name], NODES[coll.name].table
    try:
        if oid is None:
            doc = _clean(conn, coll, body)
            if conn.execute(select(t.c.id).where(t.c.id == doc["id"])).first():
                raise ApiError(409, "conflict", f"{coll.object_name} '{doc['id']}' already exists")
            conn.execute(insert(t).values(**_values(node, doc)))
            op = "create"
        else:
            row = conn.execute(select(t.c.revision).where(t.c.id == oid).with_for_update()).first()
            if row is None:
                raise ApiError(404, "not_found", f"{coll.object_name} '{oid}' not found")
            if if_match is not None and if_match.strip('" ') != str(row[0]):
                raise ApiError(409, "stale", f"'{oid}' was changed by someone else (now revision {row[0]})")
            if not isinstance(body, dict):
                raise ApiError(400, "invalid", "expected an object")
            if merge:
                body = {**get(conn, coll, oid), **body}
            if body.get("id", oid) != oid:
                raise ApiError(400, "invalid", "id cannot be changed")
            doc = _clean(conn, coll, {**body, "id": oid})
            conn.execute(update(t).where(t.c.id == oid)
                         .values(**_values(node, doc), revision=t.c.revision + 1, updated_at=func.now()))
            for part in [*node.refs.values(), *node.testables.values(), *(c.table for c in node.lists.values())]:
                conn.execute(delete(part).where(part.c["_owner"] == oid))
            op = "update"
        _write_parts(conn, node, doc, doc["id"])
        if doc.get("children") is not None:
            _set_children(conn, coll, doc["id"], doc["children"], actor)
        if "parent" in t.c:
            _check_no_cycle(conn, coll, doc["id"])
        stored = get(conn, coll, doc["id"])
        _record(conn, coll, doc["id"], op, actor, stored)
        return stored
    except IntegrityError as e:
        raise translate(e) from None
    except DataError as e:  # a value the column's type cannot hold, such as a number out of range
        raise ApiError(400, "invalid", f"The document is not valid: {_reason(e)}") from None


def _text_references() -> dict[str, list[tuple[Node, Any, str]]]:
    """Where an object can be named by plain text rather than by a foreign key: a location whose
    type names a collection, a testable object, and a resource reference.
    target collection -> [(node, condition on the ID being referenced, what refers)]"""
    found: dict[str, list[tuple[Node, Any, str]]] = {}

    def types_of(mapping: dict, target: str) -> list[str]:
        return [k for k, v in mapping.items() if v == target]

    def walk(node: Node, top: Collection) -> None:
        names = {f.name for f in node.fields}
        c = node.table.c
        for f in node.fields:
            if f.kind == "lookup" and f.name.endswith("_type") and f.name[:-5] in names:
                for target in set(LOCATION_TYPE_COLLECTIONS.values()):
                    found.setdefault(target, []).append(
                        (node, lambda oid, a=c[f.name[:-5]], b=c[f.name], ts=types_of(LOCATION_TYPE_COLLECTIONS, target):
                         (a == oid) & b.in_(ts), top.object_name.lower()))
            elif f.kind == "enum" and f.name.endswith("_resource_type"):
                for target in {v for v in RESOURCE_TYPE_COLLECTIONS.values() if v}:
                    found.setdefault(target, []).append(
                        (node, lambda oid, a=c[f.name[:-4] + "id"], b=c[f.name],
                         ts=types_of(RESOURCE_TYPE_COLLECTIONS, target): (a == oid) & b.in_(ts), top.object_name.lower()))
        for part in node.testables.values():
            for target in set(TESTABLE_OBJECT_TYPES.values()):
                found.setdefault(target, []).append(
                    (Node(part, (), False), lambda oid, p=part, ts=types_of(TESTABLE_OBJECT_TYPES, target):
                     (p.c.object_id == oid) & p.c.object_type.in_(ts), top.object_name.lower()))
        for child in node.lists.values():
            walk(child, top)

    for coll in COLLECTIONS.values():
        walk(NODES[coll.name], coll)
    return found


TEXT_REFERENCES = _text_references()


def _check_not_referenced(conn: Connection, coll: Collection, oid: str) -> None:
    """Foreign keys stop the delete of an object that is referenced by ID. These references are
    text, so they are checked here: without it the objects that refer to the deleted one could
    no longer be saved."""
    for node, cond, what in TEXT_REFERENCES.get(coll.name, ()):
        t = node.table
        owner = t.c.id if node.top else t.c["_owner"]
        stmt = select(owner).where(cond(oid))
        if node.top and coll.name in NODES and t is NODES[coll.name].table:
            stmt = stmt.where(t.c.id != oid)          # its own reference to itself goes with it
        ref = conn.execute(stmt.limit(1)).scalar()
        if ref is not None:
            by = f"{what} '{ref}'" if isinstance(ref, str) else f"a {what}"
            raise ApiError(409, "in_use", f"'{oid}' is still referenced from {by}")


def remove(conn: Connection, coll: Collection, oid: str, actor: str) -> None:
    t = NODES[coll.name].table
    try:
        _check_not_referenced(conn, coll, oid)
        if conn.execute(delete(t).where(t.c.id == oid)).rowcount == 0:
            raise ApiError(404, "not_found", f"{coll.object_name} '{oid}' not found")
        _record(conn, coll, oid, "delete", actor, None)
    except IntegrityError as e:
        raise translate(e) from None


# ---- enumerations ------------------------------------------------------------

def _enum(name: str):
    if name not in ENUM_TABLES:
        raise ApiError(404, "not_found", f"No enumeration '{name}'")
    return ENUM_TABLES[name]


def enum_list(conn: Connection, name: str) -> list[dict]:
    t = _enum(name)
    return [dict(r) for r in conn.execute(select(t).order_by(t.c.sort_order, t.c.value)).mappings()]


def _enum_body(body: Any) -> dict:
    value = str((body or {}).get("value") or "").strip() if isinstance(body, dict) else ""
    if not value:
        raise ApiError(400, "invalid", "value: required")
    try:
        order = int(body.get("sort_order") or 0)
    except (TypeError, ValueError):
        raise ApiError(400, "invalid", "sort_order: expected an integer") from None
    return {"value": value, "description": (str(body.get("description") or "").strip() or None),
            "sort_order": order, "is_active": bool(body.get("is_active", True))}


def _protected(name: str, value: str) -> bool:
    """A location type that names a collection: the location is then checked against that
    collection, and the actions set it by this name, so it cannot be renamed or deleted."""
    return name.endswith("-location-types") and value in LOCATION_TYPE_COLLECTIONS and value in ENUMERATIONS[name][1]


def enum_save(conn: Connection, name: str, body: Any, actor: str, current: str | None = None) -> dict:
    t = _enum(name)
    vals = _enum_body(body)
    if current is not None and _protected(name, current) and vals["value"] != current:
        raise ApiError(409, "protected", f"'{current}' is a location type Mission 95 depends on: it cannot be renamed")
    try:
        if current is None:
            conn.execute(insert(t).values(**vals))
        elif conn.execute(update(t).where(t.c.value == current).values(**vals)).rowcount == 0:
            raise ApiError(404, "not_found", f"'{current}' is not a value of {name}")
    except IntegrityError as e:
        raise translate(e) from None
    conn.execute(insert(history).values(actor=actor, collection=f"enumerations/{name}", object_id=vals["value"],
                                        operation="create" if current is None else "update", doc=vals))
    return vals


def enum_remove(conn: Connection, name: str, value: str, actor: str) -> None:
    t = _enum(name)
    if _protected(name, value):
        raise ApiError(409, "protected", f"'{value}' is a location type Mission 95 depends on: it cannot be deleted")
    try:
        if conn.execute(delete(t).where(t.c.value == value)).rowcount == 0:
            raise ApiError(404, "not_found", f"'{value}' is not a value of {name}")
    except IntegrityError as e:
        raise translate(e) from None
    conn.execute(insert(history).values(actor=actor, collection=f"enumerations/{name}", object_id=value,
                                        operation="delete"))


def seed_enumerations(conn: Connection, names: Any = None) -> None:
    for name in ENUMERATIONS if names is None else names:
        conn.execute(insert(ENUM_TABLES[name]),
                     [{"value": v, "sort_order": i * 10} for i, v in enumerate(ENUMERATIONS[name][1], 1)])
