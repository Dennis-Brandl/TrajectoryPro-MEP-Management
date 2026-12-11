"""Bring the database to the schema of this version when the application starts.

The schema is generated from the catalogue, so the migration compares the two: it creates the
tables that are missing, adds the columns and indexes that are missing from the tables that
exist, seeds the enumerations that are new and gives the Viewer and Editor roles the model areas
that are new. It only ever adds. A column or table that the catalogue no longer has is left
alone, and so is the data in it.
"""

from __future__ import annotations

import logging

from sqlalchemy import CheckConstraint, Table, insert, inspect, select, text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import DBAPIError
from sqlalchemy.schema import AddConstraint, CreateColumn, CreateIndex

from . import auth, repo
from .catalogue import AREAS, COLLECTIONS, ENUMERATIONS
from .schema import ENUM_TABLES, app_meta, metadata

log = logging.getLogger("mission95.migrate")


def _add_column(conn: Connection, table: Table, name: str) -> None:
    col = table.c[name]
    spec = str(CreateColumn(col).compile(dialect=conn.dialect))
    if not col.nullable and col.server_default is None:
        # The rows that are already there have no value for it.
        spec = spec.replace(" NOT NULL", "")
        log.warning("%s.%s is required, but was added as optional because the table may hold rows", table.name, name)
    quote = conn.dialect.identifier_preparer.quote
    conn.execute(text(f"ALTER TABLE {quote(table.name)} ADD COLUMN {spec}"))
    for fk in col.foreign_keys:
        conn.execute(AddConstraint(fk.constraint))
    for ck in table.constraints:
        if isinstance(ck, CheckConstraint) and str(ck.sqltext).startswith(f'"{name}" '):
            conn.execute(AddConstraint(ck))
    log.info("added column %s.%s", table.name, name)


def migrate(engine: Engine) -> list[str]:
    """Returns what was changed in a database that already existed, for the log and the tests."""
    existing = set(inspect(engine).get_table_names())
    metadata.create_all(engine)
    changes: list[str] = []
    with engine.begin() as conn:
        seeded = conn.execute(select(app_meta.c.key).where(app_meta.c.key == "seeded")).first() is not None
        if not seeded:
            repo.seed_enumerations(conn)
            auth.seed_roles(conn)
            conn.execute(insert(app_meta).values(key="seeded", value="1"))
        changes += [f"table {t.name}" for t in metadata.sorted_tables if existing and t.name not in existing]

        inspector = inspect(conn)
        for table in metadata.sorted_tables:
            if table.name not in existing:
                continue
            have = {c["name"] for c in inspector.get_columns(table.name)}
            for col in table.columns:
                if col.name not in have:
                    _add_column(conn, table, col.name)
                    changes.append(f"column {table.name}.{col.name}")
            names = {i["name"] for i in inspector.get_indexes(table.name)}
            for index in table.indexes:
                # A long name is shortened by PostgreSQL, so let it decide whether the index is there.
                if index.name in names:
                    continue
                try:
                    with conn.begin_nested():
                        conn.execute(CreateIndex(index, if_not_exists=True))
                except DBAPIError as e:
                    # A unique index that the data already breaks: the application still runs without it.
                    log.warning("could not create index %s: %s", index.name, getattr(e, "orig", e))

        if seeded:
            new_enums = [n for n in ENUMERATIONS if ENUM_TABLES[n].name not in existing]
            repo.seed_enumerations(conn, new_enums)
            changes += [f"enumeration {n}" for n in new_enums]
            new_areas = [a for a in AREAS if a != "enumerations" and not any(
                c.table in existing for c in COLLECTIONS.values() if c.area == a)]
            auth.grant_new_areas(conn, new_areas)
            changes += [f"area {a}" for a in new_areas]
    for change in changes:
        log.info("migrated: %s", change)
    return changes
