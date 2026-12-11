"""Write the table and key summary (SCHEMA.pdf) as HTML, generated from the database schema.

    python -m mission95.schema_doc OUT.html

Print the HTML to PDF with a browser, e.g.
    chrome --headless --no-pdf-header-footer --print-to-pdf=SCHEMA.pdf OUT.html
"""

from __future__ import annotations

import html
import sys
from pathlib import Path

from sqlalchemy import Table, UniqueConstraint

from .catalogue import COLLECTIONS, ENUMERATIONS, GROUPS
from .schema import ENUM_TABLES, NODES, Node, metadata

SYSTEM = ("app_meta", "app_user", "app_role", "app_role_permission", "app_user_role", "app_session",
          "app_api_key", "history")


def esc(s: str) -> str:
    return html.escape(s, quote=False)


def code(s: str) -> str:
    return f"<code>{esc(s)}</code>"


def owner_table() -> dict[str, str]:
    """Table name -> collection it belongs to."""
    out = {}

    def walk(n: Node, coll: str) -> None:
        out[n.table.name] = coll
        for t in (*n.refs.values(), *n.testables.values()):
            out[t.name] = coll
        for child in n.lists.values():
            walk(child, coll)

    for name, n in NODES.items():
        walk(n, name)
    return out


def keys(t: Table, owned: bool = False) -> tuple[str, str, str]:
    pk = ", ".join(c.name for c in t.primary_key.columns)
    uniques = [", ".join(c.name for c in u.columns) for u in t.constraints if isinstance(u, UniqueConstraint)]
    uniques += [c.name for c in t.columns if c.unique]
    fks = []
    for fk in sorted(t.foreign_keys, key=lambda f: list(t.columns).index(f.parent)):
        name = fk.parent.name
        if owned and name in ("_owner", "_parent"):
            continue        # shown by indentation and the "nested" mark; explained in the introduction
        target = fk.column.table.name
        col = fk.column.name
        dest = target if col in ("id", "_pk", "value") else f"{target}.{col}"
        mark = " <b>cascade</b>" if fk.ondelete == "CASCADE" else ""
        nn = "" if fk.parent.nullable or fk.parent.primary_key or name == "target" else " <b>required</b>"
        fks.append(f"{code(name)} → {code(dest)}{mark}{nn}")
    return pk, "; ".join(uniques), " &nbsp;·&nbsp; ".join(f"<span class=fk>{x}</span>" for x in fks)


def kind_of(n: Node, t: Table) -> str:
    if t is n.table:
        return "main" if n.top else "list"
    return "links" if t in n.refs.values() else "testables"


def table_rows(n: Node, depth: int = 0) -> list[str]:
    out = []
    for t in (n.table, *n.refs.values(), *n.testables.values()):
        d = depth if t is n.table else depth + 1
        pk, uq, fks = keys(t, owned=True)
        k = kind_of(n, t)
        if k == "list" and n.recursive:
            k = "list, nested"
        if uq:
            pk += f"<br><span class=u>unique: {esc(uq)}</span>"
        out.append(f'<tr class="{k.split(",")[0]}"><td style="padding-left:{6 + 12 * d}pt">{code(t.name)}</td>'
                   f"<td>{k}</td><td>{pk}</td><td>{fks}</td></tr>")
    for child in n.lists.values():
        out += table_rows(child, depth + 1)
    return out


def references() -> dict[str, set[str]]:
    """Collection -> other collections its tables point at (excluding its own tables)."""
    own = owner_table()
    out: dict[str, set[str]] = {c: set() for c in NODES}
    tables = {t.name: t for t in metadata.sorted_tables}
    by_table = {c.table: c.name for c in COLLECTIONS.values()}
    for tname, coll in own.items():
        for fk in tables[tname].foreign_keys:
            target = fk.column.table.name
            if target in by_table and by_table[target] != coll:
                out[coll].add(by_table[target])
    return out


def document() -> str:
    refs = references()
    referenced_by: dict[str, set[str]] = {c: set() for c in NODES}
    for c, targets in refs.items():
        for t in targets:
            referenced_by[t].add(c)
    models: dict[str, list[str]] = {}
    for c in COLLECTIONS.values():
        models.setdefault(c.model, []).append(c.name)

    head = "<thead><tr><th>Table</th><th>Kind</th><th>Primary key</th><th>Foreign keys</th></tr></thead>"
    overview, body = [], []
    for group, names in GROUPS.items():
        body.append(f'<h1 class="group">{esc(group)}</h1>')
        overview.append(f'<tr class="grp"><td colspan=3>{esc(group)}</td></tr>')
        for model in names:
            body.append(f"<h2>{esc(model)} model</h2>")
            for name in models[model]:
                c = COLLECTIONS[name]
                n = NODES[name]
                count = len(table_rows(n))
                body.append(f'<h3>{esc(c.object_name)} <span class=meta>{code("/v1/" + name)} · {esc(c.source)} · {count} table{"s" if count > 1 else ""}</span></h3>'
                            f"<table class=k>{head}<tbody>{''.join(table_rows(n))}</tbody></table>")
                overview.append(
                    f"<tr><td>{code(c.table)}</td>"
                    f"<td>{', '.join(code(COLLECTIONS[x].table) for x in sorted(refs[name])) or '—'}</td>"
                    f"<td>{', '.join(code(COLLECTIONS[x].table) for x in sorted(referenced_by[name])) or '—'}</td>"
                    "</tr>")

    enum_rows = "".join(
        f"<tr><td>{code(t.name)}</td><td>{code('value')}</td><td>{esc(ENUMERATIONS[n][0])}</td></tr>"
        for n, t in ENUM_TABLES.items())
    tables = {t.name: t for t in metadata.sorted_tables}
    sys_rows = []
    for name in SYSTEM:
        pk, uq, fks = keys(tables[name])
        if uq:
            pk += f"<br><span class=u>unique: {esc(uq)}</span>"
        sys_rows.append(f"<tr><td>{code(name)}</td><td>{pk}</td><td>{fks or '—'}</td></tr>")

    total = len(metadata.tables)
    n_fk = sum(len(t.foreign_keys) for t in metadata.tables.values())
    n_model = len(owner_table())
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>TrajectoryPro Mission 95 database: tables and keys</title>
<style>
@page {{ size: letter landscape; margin: 0.45in 0.5in; }}
body {{ font: 8.6pt/1.3 "Segoe UI", Arial, sans-serif; color: #1d2733; margin: 0; }}
h1.title {{ font-size: 20pt; color: #1f4e79; margin: 0 0 4pt; padding-bottom: 4pt; border-bottom: 2pt solid #1f4e79; }}
h1.group {{ font-size: 13pt; color: #fff; background: #1f4e79; padding: 3pt 8pt; margin: 12pt 0 4pt;
            break-after: avoid; }}
h1.page {{ break-before: page; }}
h2 {{ font-size: 11pt; color: #1f4e79; border-bottom: 1pt solid #c5d3e0; margin: 8pt 0 3pt; padding-bottom: 1pt;
      break-after: avoid; }}
h3 {{ font-size: 9pt; margin: 5pt 0 2pt; break-after: avoid; }}
h3 .meta {{ font-weight: 400; color: #55606c; }}
code {{ font: 7.8pt Consolas, "Cascadia Mono", monospace; }}
p {{ margin: 3pt 0; }} ul {{ margin: 2pt 0; padding-left: 14pt; }} li {{ margin: 1pt 0; }}
table {{ width: 100%; border-collapse: collapse; margin-bottom: 3pt; }}
thead {{ display: table-header-group; }}
th {{ background: #1f4e79; color: #fff; text-align: left; font-weight: 600; padding: 2pt 6pt; }}
td {{ padding: 1.5pt 6pt; border-bottom: 0.5pt solid #dde3ea; vertical-align: top; }}
tr {{ break-inside: avoid; }}
tr.main td {{ background: #eaf0f6; font-weight: 600; }} tr.main td code {{ font-weight: 700; }}
tr.links td, tr.testables td {{ color: #3b4652; }}
tr.grp td {{ background: #1f4e79; color: #fff; font-weight: 600; }}
table.k {{ table-layout: fixed; }}
table.k th:nth-child(1) {{ width: 37%; }} table.k th:nth-child(2) {{ width: 8%; }} table.k th:nth-child(3) {{ width: 10%; }}
.fk {{ white-space: nowrap; }}
table.o td:nth-child(1) {{ width: 22%; }} table.o td:nth-child(2) {{ width: 39%; }}
.u {{ color: #55606c; }}
.cols {{ columns: 2; column-gap: 22pt; }}
.cols > * {{ break-inside: avoid; }}
</style></head><body>
<h1 class="title">TrajectoryPro Mission 95 database: tables and keys</h1>
<p>Generated by {code("python -m mission95.schema_doc")} from {code("backend/mission95/schema.py")}, the same metadata that
creates the PostgreSQL tables. Do not edit by hand. {total} tables: {n_model} for the {len(COLLECTIONS)} object
types, {len(ENUM_TABLES)} editable enumerations, {len(SYSTEM)} system tables. {n_fk} foreign keys. The attributes
of each object are in {code("MODELS.pdf")}; this summary covers only tables and keys.</p>
<div class="cols">
<div><h2>How objects become tables</h2>
<ul>
<li><b>main</b>: one table per object type, named after the collection ({code("material-lots")} →
{code("material_lots")}). Primary key {code("id")}, the object's ID as text. It also holds
{code("revision")}, {code("created_at")} and {code("updated_at")}.</li>
<li><b>list</b>: a list of embedded items (properties, segments, requirements, actuals, ...) is a child table
named {code("<owner>_<attribute>")}, with a few names shortened to stay within PostgreSQL's 63 characters. Primary
key {code("_pk")}, a generated number; {code("_pos")} keeps the list order. Item IDs are unique within their list,
which the app checks. Every list table has two foreign keys not repeated in the tables below:
{code("_owner")} → the table it is indented under (<b>required</b>, <b>cascade</b>), and {code("_parent")} →
itself (<b>cascade</b>), the item an item is nested in. {code("_parent")} is used only by lists marked
<i>nested</i> (for example properties within properties).</li>
<li><b>links</b>: a list of references to other objects is a link table {code("<owner>_<attribute>")} with
primary key ({code("_owner")}, {code("_pos")}), {code("_owner")} → the table it is indented under
(<b>cascade</b>), and {code("target")} (required), the referenced object's {code("id")}.</li>
<li><b>testables</b>: the testable objects of a test specification or result ({code("object_type")},
{code("object_id")}); the app checks the ID against the type's table.</li>
</ul></div>
<div><h2>Foreign key rules</h2>
<ul>
<li>Every foreign key is {code("ON UPDATE CASCADE")}, so renaming an object's ID updates every reference.</li>
<li>Foreign keys marked <b>cascade</b> are {code("ON DELETE CASCADE")}: deleting an object deletes its lists and
link rows. These are always {code("_owner")} and {code("_parent")}.</li>
<li>All other foreign keys are {code("ON DELETE RESTRICT")}: an object cannot be deleted while anything refers to it
(the app answers 409 and names the table that still refers to it).</li>
<li><b>required</b> marks a foreign key column that cannot be null; the rest are optional.</li>
<li>Columns holding an enumeration from the standard (for example {code("disposition")}) have a CHECK constraint
instead of a foreign key. Columns holding an editable enumeration (location types, statuses) are foreign keys to
the {code("enum_*")} tables.</li>
<li>A parent object's {code("children")} are not stored; they are derived from the children's {code("parent")}
column, a foreign key to the same table. The same goes for derived lists such as a job order's job responses.</li>
<li>Some references are checked by the app rather than by a foreign key, because their target depends on another
column: location columns (the target depends on the location type), resource references in Part 4 (the target
depends on the resource type), and IDs local to the same object such as segment and node IDs.</li>
</ul></div>
</div>
<h1 class="group page">Overview: which object types refer to which</h1>
<p>From the foreign keys of every table belonging to the object type (main table, lists and links). Enumeration
tables are left out.</p>
<table class="o"><thead><tr><th>Main table</th><th>Refers to</th><th>Referred to by</th></tr></thead>
<tbody>{''.join(overview)}</tbody></table>
<h1 class="group page">Tables by object type</h1>
<p>Indented tables belong to the table above them (their {code("_owner")}). Main tables are shaded.</p>
{''.join(body)}
<h1 class="group page">Editable enumerations</h1>
<p>Primary key {code("value")}; other columns {code("description")}, {code("sort_order")}, {code("is_active")}.
No foreign keys.</p>
<table class="e"><thead><tr><th>Table</th><th>Primary key</th><th>Enumeration</th></tr></thead>
<tbody>{enum_rows}</tbody></table>
<h1 class="group">System tables</h1>
<p>Accounts, roles, sessions, API keys and the change history. {code("history")} records every write with the
collection and object ID as plain text, so history survives deleting the object.</p>
<table class="s"><thead><tr><th>Table</th><th>Primary key</th><th>Foreign keys</th></tr></thead>
<tbody>{''.join(sys_rows)}</tbody></table>
</body></html>
"""


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    Path(sys.argv[1]).write_text(document(), encoding="utf-8")
    print(f"wrote {sys.argv[1]}")


if __name__ == "__main__":
    main()
