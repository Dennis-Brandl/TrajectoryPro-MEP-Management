"""Write the model reference (MODELS.pdf) as HTML, generated from the catalogue.

    python -m mission95.model_doc OUT.html

Print the HTML to PDF with a browser, e.g.
    chrome --headless --no-pdf-header-footer --print-to-pdf=MODELS.pdf OUT.html
"""

from __future__ import annotations

import html
import sys
from pathlib import Path

from .catalogue import COLLECTIONS, ENUMERATIONS, GROUPS, Collection, F

# Field kinds that cannot be used as a list filter (see repo.list_objects).
NOT_FILTERS = ("list", "object", "testables", "any", "children", "members")
KIND = {"text": "text", "number": "number", "integer": "integer", "datetime": "date-time", "any": "value",
        "enum": "enum", "object": "object", "ids": "ID list", "testables": "testable object list"}
STANDARD = {"2": "IEC 62264-2 Ed3 CD (65E-62264-2-Ed3-CD-IEC)", "4": "IEC 62264-4 Ed2 CD (65E-62264-4-Ed2-CD-IEC)"}


def esc(s: str) -> str:
    return html.escape(s, quote=False)


def code(s: str) -> str:
    return f"<code>{esc(s)}</code>"


def path(p: str) -> str:
    """Attribute path, breakable after each dot."""
    return "<code>" + ".<wbr>".join(esc(x) for x in p.split(".")) + "</code>"


def kind(f: F) -> str:
    if f.kind == "ref":
        return f"ref → {code(f.ref)}"
    if f.kind == "refs":
        return f"ref list → {code(f.ref)}"
    if f.kind == "parent":
        return f"ref → {code(f.ref)}"
    if f.kind in ("children", "members"):
        return f"derived ID list → {code(f.ref)}"
    if f.kind == "lookup":
        return "editable enum"
    if f.kind == "list":
        return "list" if f.fields else "list (same fields as parent)"
    return KIND[f.kind]


def notes(f: F) -> str:
    parts = []
    if f.values:
        parts.append(", ".join(code(v) for v in f.values))
    if f.kind == "lookup":
        title, seeds = ENUMERATIONS[f.enum]
        parts.append(f"Value of the {esc(title.lower())} enumeration {code('/v1/enumerations/' + f.enum)}"
                     f" (starts with {', '.join(code(v) for v in seeds)})")
    if f.kind == "members":
        parts.append(f"Read-only: the {code(f.ref)} whose {code(f.via)} is this object")
    if f.doc:
        parts.append(esc(f.doc))
    elif f.kind == "children":
        parts.append("Derived from the children's parent")
    return "<br>".join(parts)


def rows(fields: tuple[F, ...], prefix: str = "") -> list[str]:
    out = []
    for f in fields:
        p = prefix + f.name
        out.append(f"<tr><td>{path(p)}</td><td>{kind(f)}</td><td>{'yes' if f.required else ''}</td>"
                   f"<td>{notes(f)}</td></tr>")
        if f.kind == "list" and f.fields:
            out += rows(f.fields, p + "[].")
        elif f.kind == "testables":
            out.append(f"<tr><td>{path(p + '[].object_type')}</td><td>enum</td><td>yes</td><td>"
                       "material class, material definition, material lot, material sublot, personnel class, "
                       "person, equipment class, equipment, physical asset class, physical asset</td></tr>")
            out.append(f"<tr><td>{path(p + '[].object_id')}</td><td>text</td><td>yes</td>"
                       "<td>ID of an object of that type</td></tr>")
    return out


def collection(c: Collection) -> str:
    filters = [f.name for f in c.fields if f.kind not in NOT_FILTERS and f.name not in ("id", "description")]
    head = (f'<h3 id="{c.name}">{esc(c.object_name)} — {code("/v1/" + c.name)} '
            f'<span class="clause">({esc(c.source)})</span></h3>')
    flt = f'<p class="filters">List filters: {", ".join(code(x) for x in ["q"] + filters)}</p>'
    table = ("<table><thead><tr><th>Attribute</th><th>Kind</th><th>Required</th><th>Values / notes</th></tr>"
             "</thead><tbody>" + "".join(rows(c.fields)) + "</tbody></table>")
    return f'<section class="coll">{head}{flt}{table}</section>'


def by_model() -> dict[str, list[Collection]]:
    models: dict[str, list[Collection]] = {}
    for c in COLLECTIONS.values():
        models.setdefault(c.model, []).append(c)
    return models


def document() -> str:
    models = by_model()
    toc, body = [], []
    for group, names in GROUPS.items():
        toc.append(f"<li><b>{esc(group)}</b><ul>")
        body.append(f'<h1 class="group">{esc(group)}</h1>')
        for i, model in enumerate(names):
            colls = models.get(model, [])
            links = ", ".join(f'<a href="#{c.name}">{esc(c.object_name)}</a>' for c in colls)
            part = f"Part {colls[0].part}" if colls[0].part else colls[0].source
            toc.append(f"<li>{esc(model)} model ({part}): {links}</li>")
            body.append(f'<h2{" class=first" if i == 0 else ""}>{esc(model)} model</h2>')
            body += [collection(c) for c in colls]
        toc.append("</ul></li>")
    enums = "".join(f"<tr><td>{code('/v1/enumerations/' + n)}</td><td>{esc(t)}</td>"
                    f"<td>{', '.join(code(v) for v in seeds)}</td></tr>" for n, (t, seeds) in ENUMERATIONS.items())
    n_coll = len(COLLECTIONS)
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>ISA-95 model reference</title>
<style>
@page {{ size: letter landscape; margin: 0.55in 0.6in; }}
body {{ font: 10.5pt/1.4 "Segoe UI", Inter, Arial, sans-serif; color: #1d2733; margin: 0; }}
h1.title {{ font-size: 24pt; color: #1f4e79; margin: 0 0 6pt; padding-bottom: 6pt; border-bottom: 2pt solid #1f4e79; }}
h1.group {{ font-size: 19pt; color: #fff; background: #1f4e79; padding: 6pt 10pt; margin: 0 0 10pt;
            break-before: page; }}
h2 {{ font-size: 15pt; color: #1f4e79; border-bottom: 1pt solid #c5d3e0; padding-bottom: 3pt; margin: 18pt 0 8pt;
      break-after: avoid; }}
h2.first {{ margin-top: 4pt; }}
h3 {{ font-size: 11.5pt; margin: 14pt 0 3pt; break-after: avoid; }}
h3 .clause {{ font-weight: 600; }}
code {{ font: 8.6pt Consolas, "Cascadia Mono", monospace; background: #eef1f5; padding: 0.5pt 3pt;
        border-radius: 2pt; }}
th code, h3 code {{ background: none; padding: 0; }}
h3 code {{ font-size: 10.5pt; background: #eef1f5; padding: 0.5pt 3pt; }}
p {{ margin: 4pt 0; }}
p.filters {{ margin: 0 0 4pt; font-size: 9.5pt; break-after: avoid; }}
table {{ width: 100%; border-collapse: collapse; font-size: 9.5pt; margin-bottom: 6pt; }}
thead {{ display: table-header-group; }}
th {{ background: #1f4e79; color: #fff; text-align: left; font-weight: 600; padding: 4pt 7pt; }}
td {{ padding: 3pt 7pt; border-bottom: 0.75pt solid #dde3ea; vertical-align: top; }}
tr {{ break-inside: avoid; }}
tbody tr:nth-child(even) td {{ background: #f6f8fa; }}
td:nth-child(1) {{ width: 34%; }} td:nth-child(2) {{ width: 17%; }} td:nth-child(3) {{ width: 7%; }}
ul {{ margin: 2pt 0; padding-left: 16pt; }} li {{ margin: 1pt 0; }}
ul.toc {{ columns: 2; column-gap: 24pt; font-size: 9.5pt; }} ul.toc > li {{ break-inside: avoid; margin-bottom: 6pt; }}
a {{ color: #1f4e79; text-decoration: none; }}
.intro {{ max-width: 9.2in; }}
</style></head><body>
<h1 class="title">ISA-95 model reference</h1>
<div class="intro">
<p>Generated by {code("python -m mission95.model_doc")} from {code("backend/mission95/catalogue.py")}, the catalogue the
database tables, the REST interface ({code("/v1/...")}), request checks and the management app's forms are all
built from. Do not edit by hand. {n_coll} object types in {len(models)} models.</p>
<p>Clause numbers refer to the committee drafts {esc(STANDARD["2"])} (Part 2) and {esc(STANDARD["4"])} (Part 4).</p>
<p>Conventions that apply throughout:</p>
<ul>
<li>{code("spatial_definition")} is {code("{value, format, srid, srid_authority}")} (Part 2, 5.2), with
{code("format")} one of {code("WKT")}, {code("GPX")}, {code("KML")}, {code("GML")}, {code("GeoJSON")}.</li>
<li>There is no {code("hierarchy_scope")}: it scopes information exchanged in a transaction and has no meaning for
stored data.</li>
<li>Where the standard has a <i>children</i> relationship, each object stores its {code("parent")} and
{code("children")} is derived from the other objects' parents.</li>
<li><b>ref</b> and <b>ref list</b> attributes are checked: the target must exist, and it cannot be deleted while
anything refers to it. <b>derived</b> attributes are filled in by the database and ignored on writes.
<b>ID list</b> attributes hold IDs local to the same object (for example the IDs of other segments in the same
definition).</li>
<li>Every list accepts {code("q")} (text search on {code("id")}, {code("description")} and {code("name")}),
{code("limit")} and {code("offset")}, and filters on the attributes listed under each object; a filter value of
{code("null")} matches objects with no value.</li>
</ul>
</div>
<h2 class="first">Contents</h2>
<ul class="toc">{"".join(toc)}<li><b>Editable enumerations</b></li></ul>
{"".join(body)}
<h1 class="group">Editable enumerations</h1>
<p>Values an administrator can change. A new database starts with the values shown; the location types are the
standard's values.</p>
<table><thead><tr><th>Enumeration</th><th>Title</th><th>Starting values</th></tr></thead><tbody>{enums}</tbody>
</table>
</body></html>
"""


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    Path(sys.argv[1]).write_text(document(), encoding="utf-8")
    print(f"wrote {sys.argv[1]}")


if __name__ == "__main__":
    main()
