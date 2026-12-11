"""Normalise and validate an incoming document against the catalogue."""

from __future__ import annotations

import math

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

from .catalogue import LOCATION_TYPE_COLLECTIONS, RESOURCE_TYPE_COLLECTIONS, TESTABLE_OBJECT_TYPES, F

META_FIELDS = {"revision", "created_at", "updated_at"}
LIST_KINDS = {"refs", "list", "testables", "ids"}

# An existence check to run inside the transaction: (collection, id, path)
Check = tuple[str, str, str]


def _text(v: Any) -> str | None:
    if isinstance(v, bool) or not isinstance(v, (str, int, float)):
        return None
    return str(v).strip()


def _id_list(v: Any, path: str, errors: list[str]) -> list[str]:
    if not isinstance(v, list):
        errors.append(f"{path}: expected a list of IDs")
        return []
    out: list[str] = []
    for item in v:
        s = _text(item)
        if not s:
            errors.append(f"{path}: every entry must be a non-empty ID")
        elif s not in out:
            out.append(s)
    return out


def _finite(v: Any) -> bool:
    """False when a float that JSON cannot hold is anywhere in the value."""
    if isinstance(v, float):
        return math.isfinite(v)
    if isinstance(v, dict):
        return all(_finite(x) for x in v.values())
    if isinstance(v, list):
        return all(_finite(x) for x in v)
    return True


def normalize(fields: tuple[F, ...], doc: Any, path: str, errors: list[str], checks: list[Check]) -> dict:
    if not isinstance(doc, dict):
        errors.append(f"{path.rstrip('.') or 'document'}: expected an object")
        return {}
    known = {f.name for f in fields}
    for key in doc:
        if key not in known and not (path == "" and key in META_FIELDS):
            errors.append(f"{path}{key}: unknown attribute")
    out: dict[str, Any] = {}
    for f in fields:
        v, p, k = doc.get(f.name), f"{path}{f.name}", f.kind
        if k == "members":            # derived from the other collection; never written
            continue
        if k == "children":
            # None means "leave the current children alone".
            out[f.name] = _id_list(v, p, errors) if v is not None else None
            continue
        if k == "object" and isinstance(v, dict) and all(x in (None, "") for x in v.values()):
            v = None
        if v is None or v == "" or (v == [] and k in LIST_KINDS):
            if f.required:
                errors.append(f"{p}: required")
            out[f.name] = [] if k in LIST_KINDS else None
            continue
        if k in ("text", "lookup", "ref", "parent"):
            s = _text(v)
            if s is None:
                errors.append(f"{p}: expected text")
            elif not s and f.required:
                errors.append(f"{p}: required")
            out[f.name] = s or None
        elif k in ("number", "integer"):
            try:
                if isinstance(v, bool):
                    raise InvalidOperation
                n = Decimal(str(v).strip())
                if not n.is_finite() or (k == "integer" and n != n.to_integral_value()):
                    raise InvalidOperation
                out[f.name] = int(n) if k == "integer" else n
            except (InvalidOperation, ValueError):
                errors.append(f"{p}: expected {'an integer' if k == 'integer' else 'a number'}")
                out[f.name] = None
        elif k == "datetime":
            try:
                d = datetime.fromisoformat(str(v).strip())
                out[f.name] = d if d.tzinfo else d.replace(tzinfo=timezone.utc)
            except ValueError:
                errors.append(f"{p}: expected an ISO 8601 date-time")
                out[f.name] = None
        elif k == "enum":
            match = next((x for x in f.values if x.casefold() == str(v).strip().casefold()), None)
            if match is None:
                errors.append(f"{p}: must be one of {', '.join(f.values)}")
            out[f.name] = match
        elif k == "any":
            if not _finite(v):
                errors.append(f"{p}: NaN and Infinity are not values that can be stored")
                v = None
            out[f.name] = v
        elif k in ("refs", "ids"):
            out[f.name] = _id_list(v, p, errors)
        elif k == "object":
            out[f.name] = normalize(f.fields, v, p + ".", errors, checks)
        elif k == "testables":
            items = []
            for i, t in enumerate(v if isinstance(v, list) else [None]):
                otype = str((t or {}).get("object_type", "")).strip().lower() if isinstance(t, dict) else ""
                oid = _text(t.get("object_id")) if isinstance(t, dict) else None
                if otype not in TESTABLE_OBJECT_TYPES or not oid:
                    errors.append(f"{p}[{i}]: needs object_type (one of {', '.join(TESTABLE_OBJECT_TYPES)}) "
                                  "and object_id")
                    continue
                items.append({"object_type": otype, "object_id": oid})
                checks.append((TESTABLE_OBJECT_TYPES[otype], oid, f"{p}[{i}].object_id"))
            out[f.name] = items
        elif k == "list":
            sub = f.fields or fields          # no sub-fields: same shape as the container
            if not isinstance(v, list):
                errors.append(f"{p}: expected a list")
                v = []
            items = [normalize(sub, item, f"{p}[{i}].", errors, checks) for i, item in enumerate(v)]
            seen: set[str] = set()
            for item in items:
                iid = item.get("id")
                if iid is None:              # not an object, or without an ID: reported above
                    continue
                if iid in seen:
                    errors.append(f"{p}: duplicate id '{iid}'")
                seen.add(iid)
            out[f.name] = items
    # A location whose type names a collection must be the ID of an object in it.
    for f in fields:
        if f.kind == "lookup" and f.name.endswith("_type") and f.name[:-5] in known:
            target = LOCATION_TYPE_COLLECTIONS.get(out.get(f.name) or "")
            if target and out.get(f.name[:-5]):
                checks.append((target, out[f.name[:-5]], f"{path}{f.name[:-5]}"))
        # A resource reference to a type of object stored here must be the ID of one.
        if f.kind == "enum" and f.name.endswith("_resource_type"):
            target, rid = RESOURCE_TYPE_COLLECTIONS.get(out.get(f.name) or ""), f.name[:-4] + "id"
            if target and out.get(rid):
                checks.append((target, out[rid], f"{path}{rid}"))
    return out
