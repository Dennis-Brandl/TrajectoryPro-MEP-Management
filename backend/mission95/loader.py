"""Load objects from JSON documents: {"collection": [object, ...], ...}.

Collections are loaded in the order they appear, so an object can refer to any
object listed before it. A document can also be a list of such objects, loaded
one after the other, for when a collection has to be loaded in two steps. An object that already exists is replaced, so loading
the same file again changes nothing but the revisions.
"""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.engine import Connection

from . import repo
from .catalogue import COLLECTIONS
from .repo import ApiError
from .schema import NODES


def load_documents(conn: Connection, documents: list[tuple[str, bytes]], actor: str) -> dict[str, Any]:
    """Load every document; raise ApiError naming the file and object at the first problem."""
    created: dict[str, int] = {}
    replaced: dict[str, int] = {}
    for name, data in documents:
        try:
            doc = json.loads(data)
        except ValueError as e:
            raise ApiError(400, "invalid", f"{name}: not JSON ({e})") from None
        steps = doc if isinstance(doc, list) else [doc]
        if not all(isinstance(step, dict) for step in steps):
            raise ApiError(400, "invalid", f"{name}: expected an object of collections, or a list of them")
        for cname, objects in ((c, o) for step in steps for c, o in step.items()):
            coll = COLLECTIONS.get(cname)
            if coll is None:
                raise ApiError(400, "invalid", f"{name}: unknown collection '{cname}'")
            if not isinstance(objects, list):
                raise ApiError(400, "invalid", f"{name}: {cname} must be a list of objects")
            t = NODES[cname].table
            for obj in objects:
                oid = obj.get("id") if isinstance(obj, dict) else None
                exists = oid is not None and conn.execute(select(t.c.id).where(t.c.id == oid)).first()
                try:
                    repo.save(conn, coll, obj, actor, oid=oid if exists else None)
                except ApiError as e:
                    raise ApiError(e.status, e.error, f"{name}: {cname} '{oid}': {e.message}", e.details) from None
                counts = replaced if exists else created
                counts[cname] = counts.get(cname, 0) + 1
    return {"created": created, "replaced": replaced,
            "objects": sum(created.values()) + sum(replaced.values())}
