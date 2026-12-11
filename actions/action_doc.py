"""Write the action catalogue (ACTIONS.pdf) as HTML, generated from mission95.json.

    python actions/action_doc.py OUT.html

Print the HTML to PDF with a browser, e.g.
    chrome --headless --no-pdf-header-footer --print-to-pdf=ACTIONS.pdf OUT.html
"""

from __future__ import annotations

import html
import sys
from pathlib import Path

import build


def esc(s: str) -> str:
    return html.escape(s or "", quote=False)


def code(s: str) -> str:
    return f"<code>{esc(s)}</code>"


def _rows(spec: dict, params: list[dict], direction: str) -> str:
    out = []
    for p in params:
        kind = f'<a href="#vt-{p["type"]}">{esc(p["type"])}</a>' if p.get("type") else "text"
        default = f"<td>{code(p['default']) if p.get('default') else ''}</td>" if direction == "in" else ""
        out.append(f"<tr><td>{code(p['id'])}</td><td>{kind}</td>{default}<td>{esc(p.get('description'))}</td></tr>")
    return "".join(out)


def _in(spec: dict, a: dict) -> list[str]:
    """The keys of the environments an action is in."""
    return [k for k in spec["environments"] if a in build.environment_actions(spec, k)]


def environments_of(spec: dict, a: dict) -> str:
    keys = _in(spec, a)
    if len(keys) == len(spec["environments"]):
        return "every environment"
    return ", ".join(code(spec["environments"][k]["name"]) for k in keys)


def environment_table(spec: dict) -> str:
    """The environments, with what each one holds."""
    shared = sum(len(_in(spec, a)) == len(spec["environments"]) for a in spec["actions"])
    rows = "".join(
        f'<tr><td>{code(e["name"])}</td><td>{esc(e["description"])}</td>'
        f"<td>{len(build.environment_actions(spec, k))}, of which {shared} are in every environment</td>"
        f'<td>{", ".join(code(v) for v in build.environment_value_types(spec, k))}</td></tr>'
        for k, e in spec["environments"].items())
    return ('<table class="env"><thead><tr><th>Environment</th><th>Holds</th><th>Actions</th><th>Value Types</th>'
            f"</tr></thead><tbody>{rows}</tbody></table>")


def action(spec: dict, a: dict) -> str:
    inputs = a["inputs"] + list(build.STANDARD_INPUTS)
    outputs = a["outputs"] + [o for o in build.STANDARD_OUTPUTS if o["id"] not in {x["id"] for x in a["outputs"]}]
    return f"""<div class="action"><h3 id="{a['name']}">{code(a['name'])}</h3>
<p>{esc(a['description'])}</p>
<p class="envs">In {environments_of(spec, a)}.</p>
<table class="in"><thead><tr><th>Input</th><th>Type</th><th>Default</th><th>Meaning</th></tr></thead>
<tbody>{_rows(spec, inputs, "in")}</tbody></table>
<table class="out"><thead><tr><th>Output</th><th>Type</th><th>Meaning</th></tr></thead>
<tbody>{_rows(spec, outputs, "out")}</tbody></table></div>"""


GROUPS = (
    ("Read", ("GetLotInformation", "GetSublotInformation", "GetAssemblyInformation", "GetEquipmentInformation",
              "GetPhysicalAssetInformation", "GetPersonInformation")),
    ("Read a class or definition", ("GetMaterialClass", "GetMaterialDefinition", "GetEquipmentClass",
                                    "GetPhysicalAssetClass", "GetPersonnelClass")),
    ("List classes and definitions", ("GetListOfMaterialClasses", "GetListOfMaterialDefinitions",
                                      "GetListOfEquipmentClasses", "GetListOfPhysicalAssetClasses",
                                      "GetListOfPersonnelClasses")),
    ("Properties and locations", ("GetProperty", "GetLocation")),
    ("Set a property", ("SetLotProperty", "SetSublotProperty", "SetAssemblyProperty", "SetEquipmentProperty",
                        "SetPhysicalAssetProperty", "SetPersonProperty", "SetLocationProperty")),
    ("Set a location", ("SetLotLocation", "SetSublotLocation", "SetAssemblyLocation", "SetEquipmentLocation",
                        "SetPhysicalAssetLocation", "SetPersonLocation")),
    ("Read tests", ("GetTestSpecification", "GetTestCriterion", "GetEvaluatedProperty", "GetTestResult",
                    "GetPropertyMeasurement")),
    ("List tests", ("GetListOfTestSpecifications", "GetListOfTestSpecificationsFor", "GetListOfTestResults",
                    "GetListOfTestResultsFor")),
    ("Record test results", ("CreateTestResult", "RecordPropertyMeasurement", "SetTestResultEvaluation",
                             "SetTestSpecificationProperty")),
    ("Set a status", ("SetMaterialStatus", "SetEquipmentStatus", "SetPersonStatus")),
    ("Produce and consume", ("ProduceLot", "ProduceSublot", "ConsumeLot", "ConsumeSublot")),
    ("Assemblies", ("CreateAssembly", "DeleteAssembly")),
    ("Queues", ("RemoveFromQueue", "PushToQueue")),
)


def document() -> str:
    spec = build.load()
    actions = {a["name"]: a for a in spec["actions"]}
    grouped = [n for _, names in GROUPS for n in names]
    if sorted(grouped) != sorted(actions):
        raise build.BuildError("action_doc.GROUPS does not list exactly the actions of mission95.json")
    # A part for each environment with the actions only it has, then the actions of every environment.
    parts = [(e["name"], e["description"], {n for n, a in actions.items() if _in(spec, a) == [k]})
             for k, e in spec["environments"].items()]
    several = {n for n, a in actions.items() if 1 < len(_in(spec, a)) < len(spec["environments"])}
    if several:
        parts.append(("In several environments", "These actions are in more than one environment, named with each "
                      "action, and work the same in each.", several))
    parts.append(("In every environment", "These actions are in every environment, and work the same in each.",
                  {n for n, a in actions.items() if len(_in(spec, a)) == len(spec["environments"])}))
    toc, body = [], []
    for title, description, own in parts:
        groups = [(g, [n for n in names if n in own]) for g, names in GROUPS]
        groups = [(g, names) for g, names in groups if names]
        toc.append(f"<li><b>{esc(title)}</b>: " + ", ".join(f'<a href="#{n}">{esc(n)}</a>'
                                                           for _, names in groups for n in names) + "</li>")
        body.append(f'<h1 class="group">{esc(title)}</h1><p>{esc(description)}</p>' + "".join(
            f"<h2>{esc(g)}</h2>" + "".join(action(spec, actions[n]) for n in names) for g, names in groups))
    toc, body = "".join(toc), "".join(body)
    names = [e["name"] for e in spec["environments"].values()]
    value_types = "".join(
        f'<tr id="vt-{name}"><td>{code(name)}</td><td>{esc(vt["description"])}</td>'
        f'<td>{", ".join(code(e) for e in vt["entries"])}</td></tr>' for name, vt in spec["value_types"].items())
    prop = build.connection_property(build.DEFAULT_BASE_URL)["entries"]
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Action catalogue</title>
<style>
@page {{ size: letter landscape; margin: 0.55in 0.6in; }}
body {{ font: 10.5pt/1.4 "Segoe UI", Inter, Arial, sans-serif; color: #1d2733; margin: 0; }}
h1.title {{ font-size: 24pt; color: #1f4e79; margin: 0 0 6pt; padding-bottom: 6pt; border-bottom: 2pt solid #1f4e79; }}
h1.group {{ font-size: 19pt; color: #fff; background: #1f4e79; padding: 6pt 10pt; margin: 0 0 10pt;
            break-before: page; }}
h2 {{ font-size: 15pt; color: #1f4e79; border-bottom: 1pt solid #c5d3e0; padding-bottom: 3pt; margin: 18pt 0 8pt;
      break-after: avoid; }}
h3 {{ font-size: 11.5pt; margin: 14pt 0 3pt; break-after: avoid; }}
code {{ font: 8.6pt Consolas, "Cascadia Mono", monospace; background: #eef1f5; padding: 0.5pt 3pt;
        border-radius: 2pt; }}
h3 code {{ font-size: 10.5pt; }}
p {{ margin: 4pt 0; }}
table {{ width: 100%; border-collapse: collapse; font-size: 9.5pt; margin-bottom: 6pt; table-layout: fixed; }}
thead {{ display: table-header-group; }}
th {{ background: #1f4e79; color: #fff; text-align: left; font-weight: 600; padding: 4pt 7pt; }}
table.out th {{ background: #4a6f93; }}
td {{ padding: 3pt 7pt; border-bottom: 0.75pt solid #dde3ea; vertical-align: top; }}
tr, .action {{ break-inside: avoid; }}
table.in th:nth-child(1), table.out th:nth-child(1) {{ width: 16%; }}
table.in th:nth-child(2), table.out th:nth-child(2) {{ width: 12%; }}
table.in th:nth-child(3) {{ width: 8%; }}
table.vt th:nth-child(1) {{ width: 14%; }} table.vt th:nth-child(2) {{ width: 30%; }}
table.env th:nth-child(1) {{ width: 17%; }} table.env th:nth-child(2) {{ width: 38%; }}
table.env th:nth-child(3) {{ width: 13%; }}
p.envs {{ color: #4a5a6b; font-size: 9.5pt; }}
table.cfg th:nth-child(1) {{ width: 14%; }} table.cfg th:nth-child(2) {{ width: 26%; }}
ul {{ margin: 2pt 0; padding-left: 16pt; }} li {{ margin: 1pt 0; }}
a {{ color: #1f4e79; text-decoration: none; }}
.intro {{ max-width: 9.2in; }}
</style></head><body>
<h1 class="title">Action catalogue</h1>
<div class="intro">
<p>The {len(actions)} actions and {len(spec["value_types"])} Value Types of the action library
{code(spec["action_library"])}, version {esc(spec["version"])}. {esc(spec["description"])}</p>
<p>The actions are offered to a workflow through {len(names)} environments, so that a workflow brings in only the
parts it uses. An action is written once; an environment refers to the actions it needs.</p>
<p><b>The action library needs Mission Autopilot 4.0.0 or later.</b> Earlier versions cannot hold one action in more
than one environment.</p>
{environment_table(spec)}
<p>Generated by {code("python actions/action_doc.py")} from {code("actions/mission95.json")}, which the Mission
Designer package ({code(f"{spec['library']}({spec['version']}).WFenvirLibX")}) and the Mission Autopilot bundles
(one for each environment, such as {code(f"{names[0]}.WFenvirBundleX")}) are also built from. Do not edit by
hand.</p>
<p>Conventions that apply to every action:</p>
<ul>
<li>Every input and output is text. Every action is opaque and runs in one step.</li>
<li>{code("Success")} is {code("true")} when the action did what it was asked. When it could not, because an object
it refers to was not found, the result depends on the input {code("ErrorOnFail")}. With {code("false")} (the
default) the action completes with {code("Success")} = {code("false")} and the reason in {code("Message")}, and the
workflow can branch on it. With {code("true")} the action fails with that message, so that the workflow can handle
it with TRY and CATCH.</li>
<li>Other problems fail the action whatever {code("ErrorOnFail")} says: a missing input, a status that is not in
Mission 95's status list, consuming more than a lot holds, or Mission 95 being unreachable.</li>
<li>A Value Type output fills a Value Property entry by entry. Entries ending in {code("_ids")} hold a JSON array of
IDs, such as {code('["A","B"]')}.</li>
<li>A list input is comma-separated text ({code("extracheese, mushrooms")}) or a JSON array
({code('["extracheese", "mushrooms"]')}).</li>
</ul>
</div>
<h2>Contents</h2>
<ul>{toc}<li><b><a href="#value-types">Value Types</a></b></li><li><b><a href="#connection">Connection to
Mission 95</a></b></li></ul>
{body}
<h1 class="group" id="value-types">Value Types</h1>
<p>{code("Material")} stands for a lot, a sublot or a material assembly, and {code("Equipment")} for a piece of
equipment or an equipment assembly.</p>
<table class="vt"><thead><tr><th>Value Type</th><th>Stands for</th><th>Entries</th></tr></thead>
<tbody>{value_types}</tbody></table>
<h2 id="connection">Connection to Mission 95</h2>
<p>The action code calls the Mission 95 REST interface, using the action property {code("Mission95")} of the
environment the action is run through. Each environment has its own {code("Mission95")} property; the same API key
can be stored in all of them. Uploading an environment's bundle to Mission Autopilot again resets the entries of
that environment.</p>
<table class="cfg"><thead><tr><th>Entry</th><th>Packaged value</th><th>Meaning</th></tr></thead><tbody>
<tr><td>{code("BaseURL")}</td><td>{code(prop[0]["value"])}</td><td>Where Mission Autopilot reaches Mission 95</td></tr>
<tr><td>{code("ApiKey")}</td><td>(blank)</td><td>A Mission 95 API key (Administration &gt; API keys). Its role
needs read, create and update on Material and Operations test, and read and update on Role-based equipment,
Personnel, Physical asset and Operational location. Blank uses the {code("MISSION95_API_KEY")} variable of the Mission Autopilot container.</td></tr>
<tr><td>{code("TimeoutSeconds")}</td><td>{code(prop[2]["value"])}</td><td>Time allowed for one request</td></tr>
</tbody></table>
</body></html>
"""


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    Path(sys.argv[1]).write_text(document(), encoding="utf-8")
    print(f"wrote {sys.argv[1]}")


if __name__ == "__main__":
    main()
