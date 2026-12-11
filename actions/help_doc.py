"""Write the help file for the actions (HELP.pdf) as HTML.

    python actions/help_doc.py OUT.html

Print the HTML to PDF with a browser, e.g.
    chrome --headless --no-pdf-header-footer --print-to-pdf=HELP.pdf OUT.html

The help file is arranged by the object an action works on. Each object is explained with the text of
IEC 62264-2 (quoted below, in STANDARD), then with what Mission 95 holds for it, then with its actions.
The actions, their inputs and outputs, and the Value Types come from mission95.json.
"""

from __future__ import annotations

import sys
from pathlib import Path

import build
from action_doc import action, code, environment_table, esc

SOURCE = "IEC 62264-2, Edition 3 (committee draft)"

# Text of the standard, by clause title. A plain string is a paragraph, a tuple is a lettered list.
STANDARD: dict[str, tuple] = {
    "Material lot": (
        "A uniquely identified specific amount of material, either countable or weighable shall be presented as a "
        "material lot. A material lot describes the planned or actual total quantity or amount of material "
        "available, its current state, and its specific property values.",
        "A material lot shall include",
        ("the unique identification of the lot;", "the amount of material;", "the unit of measure of the material;",
         "the storage location for the material; and", "any status of the lot."),
        "A material lot may be made up of material sublots. Material lots and material sublots may be used for "
        "traceability when they contain unique identifications.",
        "A material lot may be tested by the evaluation of a test specification.",
    ),
    "Material sublot": (
        "Each separately identifiable quantity of the same material lot shall be presented as a material sublot. "
        "A material lot may be stored in separately identifiable quantities. All material sublots are part of the "
        "same material lot, so they have the material lot’s property values. A material sublot may be just a "
        "single item.",
        "Material sublots may have sublot specific properties.",
        "Each material sublot shall contain the location of the material sublot and the quantity or amount of "
        "material available in the material sublot.",
        "Material sublots may contain other material sublots.",
        "EXAMPLE A material sublot can be a pallet, each box on the pallet can also be a sublot, and each material "
        "blister pack in the box can also be a material sublot.",
    ),
    "Assemblies": (
        "Assemblies are collections or sets of related elements. Assemblies are represented as relationships "
        "between elements and attributes of the elements. Each assembly element has its own identity and "
        "properties, such as a material lot which has its own identity and properties. An object with an assembly "
        "(material lot, material sublot, material class, and material definition) shall contain the list of other "
        "elements that make up the assembly.",
        "NOTE Many assembly type industries, such as automobile manufacturing, airplane assembly, and furniture "
        "manufacturing can use the concept of assemblies. A produced material with a unique identification and "
        "properties can be made up of other materials with their own unique identification and properties.",
        "EXAMPLE An “automobile” is a material lot, with specific properties (color, VIN #, make, model …) while "
        "it also contains other chassis parts (engine, transmission, axles …) that also have their own unique "
        "identification and properties.",
    ),
    "Material definition": (
        "A representation of a material with similar characteristics for the purpose of manufacturing operations "
        "definition, scheduling, capability and performance shall be presented as a material definition.",
        "EXAMPLE Material definitions can include city water, hydrochloric acid from Vendor A, and grade B "
        "aluminum.",
        "Any material lot shall be associated with one material definition.",
    ),
    "Material class": (
        "A representation of groupings of material definitions for a definite purpose such as manufacturing "
        "operations definition, scheduling, capability, and performance shall be presented as a material class. "
        "A material definition shall belong to zero or more material classes.",
        "A material class may be defined as a derived class specialization of zero or more base material classes. "
        "A material class may be made up of zero or more material classes.",
        "EXAMPLE A material class can be sweetener with members of fructose, corn syrup, and sugar cane syrup.",
    ),
    "Equipment": (
        "A representation of the elements of the equipment hierarchy model shown in ISA 95.00.01 shall be "
        "presented as equipment. Equipment may be a listing of any of the following: enterprise, site, area, work "
        "center, work unit, process cell, unit, production line, production unit, work cell, storage zone, and "
        "storage unit.",
        "Equipment may be made up of other equipment, as presented in the equipment hierarchy model.",
        "EXAMPLE 1 A production line can be made up of work cells.",
        "EXAMPLE 2 A reactor can be made up of sensors, valves, an agitator, and level switches.",
    ),
    "Equipment class": (
        "A representation of a grouping of equipment with similar characteristics for a definite purpose such as "
        "manufacturing operations definition, scheduling, capability and performance shall be presented as an "
        "equipment class. Any piece of equipment may be a member of zero or more equipment classes. An equipment "
        "class may be defined as a derived class specialization of zero or more base equipment classes. An "
        "equipment class may be made up of zero or more equipment classes.",
        "EXAMPLE Equipment classes can be a reactor unit, bottling line, and horizontal drill press.",
    ),
    "Physical asset": (
        "The physical asset model contains information about the physical piece of equipment, usually managed as "
        "a physical asset within the enterprise often utilizing a specific serial number. An object in the "
        "equipment model defines a role for the equipment, and object in the physical asset model defines the "
        "physical asset ID and properties of a piece of equipment.",
        "EXAMPLE Equipment IDs can be represented as tag, which define a role such as TC184 for a temperature "
        "controller, while the temperature controller is an asset and has a serial number (TC_WED_9982002922).",
        "NOTE The physical asset can be replaced and in that case the tag will not change, but a new physical "
        "asset with a unique serial number will take the place of the old physical asset. Therefore, two separate "
        "IDs would be used one for the role (equipment ID) and one for the physical asset (physical asset ID).",
        "A physical piece of equipment shall be presented as a physical asset.",
        "Physical assets may be made up of other physical assets.",
    ),
    "Physical asset class": (
        "A representation of a grouping of physical assets with similar characteristics for purposes of repair and "
        "replacement shall be presented as a physical asset class. Any physical asset shall be a member of one "
        "physical asset class. A physical asset class may be defined as a derived class specialization of zero or "
        "more base physical asset classes. A physical asset class may be made up of zero or more physical asset "
        "classes.",
    ),
    "Person": (
        "A representation of a specifically identified individual shall be presented as a person. A person may be "
        "a member of zero or more personnel classes.",
        "Person shall include a unique identification of the individual.",
    ),
    "Personnel class": (
        "A representation of a grouping of persons with similar characteristics for a definite purpose such as "
        "manufacturing operations definition, scheduling, capability and performance shall be presented as a "
        "personnel class. Any person may be a member of zero or more personnel classes. A personnel class may be "
        "defined as a derived class specialization of zero or more base personnel classes.",
        "EXAMPLE Personnel classes are cook machine mechanics, slicing machine operators, cat-cracker operator, "
        "and zipper line inspectors.",
    ),
    "Operational location": (
        "A logical or physical location where a material lot, material sublot, equipment, physical asset or "
        "person is located or expected to be located shall be presented as an operational location. Operational "
        "locations may be made up of other operational locations.",
        "EXAMPLE Operational locations can include bin 28, hatch 3 and stockpile footprint A1.",
        "An operational location may belong to one or more operational location classes.",
        "A material lot or material sublot may specify an equipment or physical asset as its location instead of "
        "an operational location.",
        "EXAMPLE 1 A material lot or sublot can be stored in a wagon, represented as a physical asset.",
        "EXAMPLE 2 A material lot or sublot can be stored in a tank, represented as an element of equipment.",
        "EXAMPLE 3 A material lot or sublot can be stored in a sample pickup location, represented as an "
        "operational location.",
    ),
    "Properties": (
        "Properties of a material lot shall be presented as material lot properties. Each material can have unique "
        "values for zero or more material lot properties, such as a specific pH value for the specific material "
        "lot, or a specific density for the material lot.",
        "A material lot property is associated with either a material lot or a material sublot. When associated "
        "with a material lot it specifies a property value for all material sublots, when associated with a "
        "material sublot it specifies a property value for a single material sublot.",
        "Properties of equipment shall be presented as equipment properties. An equipment shall have zero or more "
        "equipment properties. These specify the current property values of the equipment for the associated "
        "equipment class property. Equipment properties may include a unit of measure.",
        "EXAMPLE An equipment class property can be volume with a value of {10 000 – 50 000} with a unit of "
        "measure of liters, an equipment property can be volume with a value of 30 000 and a unit of measure of "
        "liters.",
        "Properties of a person shall be presented as person properties. Each person shall have zero or more "
        "person properties. These specify the current property values of the person for the associated personnel "
        "class property.",
        "EXAMPLE A person property can be night shift and its value would be available, and a person property can "
        "be exposure hours available and its value would be 4.",
        "Properties of physical assets shall be presented as physical asset properties, and properties of "
        "operational locations as operational location properties. Properties may contain nested properties.",
    ),
    "Test specification": (
        "The test specification details the test specification criteria and the tested evaluated property(s) "
        "required for a testable object to match the quality or performance requirements of the business or "
        "particular customers.",
        "NOTE The test specification communicates the test tolerances and related target values for a specific "
        "testable object referencing a set of operations test requirements for context of the test.",
        "A test specification may contain other test specifications to form a hierarchy of test specifications. "
        "When a hierarchy of test specifications are used, the result of the parent object in the hierarchy shall "
        "be the worst-case result of all the respective child object results.",
        "The test specification property object defines properties of the test specification. These properties "
        "are not the characteristics to be tested.",
    ),
    "Test specification criteria": (
        "The test specification criteria object defines the set of criterion to evaluate and the test result to be "
        "reported when a testable object satisfies those criteria.",
    ),
    "Evaluated property": (
        "The evaluated property object identifies the set of testable object / testable object property pairs to "
        "be measured and the applicable test method to obtain a property measurement.",
    ),
    "Test result": (
        "The results from the test evaluation of property measurement of the testable object property of the "
        "testable object per the test specifications shall be presented as test results. A test result reports the "
        "measured results and evaluation of test specification criteria from a test for a specific person, piece "
        "of equipment, physical asset, material lot or material sublot.",
    ),
    "Property measurement": (
        "The measurement obtained during execution of work master (defined in IEC 62264-4 of this standard) shall "
        "be presented as a property measurement. A property measurement reports the measurement obtained for a "
        "single testable object property corresponding to an evaluated property of a test specification for a "
        "specific person, equipment, physical asset, material lot or material sublot.",
    ),
}

# Chapters: (title, introduction, topics). A topic: (title, clause in STANDARD or None, what Mission 95 holds,
# Value Types, actions).
CHAPTERS = (
    ("Material", "Material is described at four levels: classes group definitions, a definition describes one kind "
     "of material, a lot is a specific amount of it, and a sublot is a separately identified part of a lot.", (
        ("Material lot", "Material lot",
         "A lot has an ID, a material definition, a quantity with a unit of measure, a status from Mission 95's "
         "status list, a storage location and properties. Producing adds to the quantity of an existing "
         "lot; consuming subtracts from it and fails when the lot holds less.",
         ("Material",),
         ("GetLotInformation", "ProduceLot", "ConsumeLot", "SetMaterialStatus", "SetLotProperty", "SetLotLocation")),
        ("Material sublot", "Material sublot",
         "A sublot belongs to one lot and has its own quantity, status, storage location and properties. "
         "SetMaterialStatus, described with the lot, also sets the status of a sublot.",
         ("Material",),
         ("GetSublotInformation", "ProduceSublot", "ConsumeSublot", "SetSublotProperty", "SetSublotLocation")),
        ("Material assembly", "Assemblies",
         "A material assembly is a lot or sublot that records the lots and sublots it is assembled from, in "
         "assembly_ids. Creating an assembly records those links, and creates the assembled material as a lot when "
         "it does not exist. Deleting an assembly only clears the links; the lots and sublots remain.",
         ("Material",),
         ("GetAssemblyInformation", "CreateAssembly", "DeleteAssembly", "SetAssemblyProperty",
          "SetAssemblyLocation")),
        ("Material definition", "Material definition",
         "Workflows read material definitions; they are maintained in the Mission 95 web application.",
         ("MaterialDefinition",), ("GetMaterialDefinition", "GetListOfMaterialDefinitions")),
        ("Material class", "Material class",
         "Workflows read material classes; they are maintained in the Mission 95 web application.",
         ("MaterialClass",), ("GetMaterialClass", "GetListOfMaterialClasses")),
    )),
    ("Equipment", "Role-based equipment is equipment named by the role it plays in the plant, such as a line, a "
     "work center or an oven position, whatever physical machine currently fills that role.", (
        ("Equipment", "Equipment",
         "A piece of equipment has an ID, an equipment level, a status, a location, equipment classes and "
         "properties. Its children_ids are the equipment it is made up of, so equipment with children is an "
         "equipment assembly.",
         ("Equipment",),
         ("GetEquipmentInformation", "SetEquipmentStatus", "SetEquipmentProperty", "SetEquipmentLocation")),
        ("Equipment class", "Equipment class",
         "Workflows read equipment classes; they are maintained in the Mission 95 web application.",
         ("EquipmentClass",), ("GetEquipmentClass", "GetListOfEquipmentClasses")),
    )),
    ("Physical assets", "A physical asset is the actual machine or device, usually with a serial number, as "
     "distinct from the role it fills.", (
        ("Physical asset", "Physical asset",
         "A physical asset has an ID, a status, a physical location, physical asset classes and properties. Its "
         "children_ids are the physical assets it is made up of.",
         ("PhysicalAsset",),
         ("GetPhysicalAssetInformation", "SetPhysicalAssetProperty", "SetPhysicalAssetLocation")),
        ("Physical asset class", "Physical asset class",
         "Workflows read physical asset classes; they are maintained in the Mission 95 web application.",
         ("PhysicalAssetClass",), ("GetPhysicalAssetClass", "GetListOfPhysicalAssetClasses")),
    )),
    ("Personnel", "Personnel information describes the people who take part in operations and the classes that "
     "group them, for example by qualification.", (
        ("Person", "Person",
         "A person has an ID, a name, a status, a location, personnel classes and properties.",
         ("Person",), ("GetPersonInformation", "SetPersonStatus", "SetPersonProperty", "SetPersonLocation")),
        ("Personnel class", "Personnel class",
         "Workflows read personnel classes; they are maintained in the Mission 95 web application.",
         ("PersonnelClass",), ("GetPersonnelClass", "GetListOfPersonnelClasses")),
    )),
    ("Locations and properties", "Locations and properties are shared by all the objects above: every lot, sublot, "
     "piece of equipment, physical asset and person can be at a location and can have properties.", (
        ("Operational location", "Operational location",
         "The Set...Location actions, described with each object, put that object at an operational location. "
         "GetLocation reads the location itself: its classes, the location it is part of, the locations it is made "
         "up of, and its properties.",
         ("Location",), ("GetLocation", "SetLocationProperty")),
        ("Property", "Properties",
         "A property belongs to one object, so a property is always named together with its object: the kind of "
         "object, the object's ID and the property's ID. The Set...Property actions, described with each object, "
         "set the value of a property the object already has; they do not add a property. A nested property is "
         "found by its own ID.",
         ("Property",), ("GetProperty",)),
    )),
    ("Tests", "Operations test information says how an object is to be tested and records what a test found. A "
     "test specification holds the properties to measure and the criteria to judge them by; a test result holds "
     "the measurements taken and the outcome. The objects that can be tested are material classes, definitions, "
     "lots and sublots, equipment and equipment classes, physical assets and their classes, and persons and "
     "personnel classes.", (
        ("Test specification", "Test specification",
         "Workflows read test specifications and can set the value of one of their properties; the "
         "specifications themselves are written in the Mission 95 web application. The objects a specification "
         "applies to are listed in testable_objects, each as type:ID, such as equipment:Oven.",
         ("TestSpecification",),
         ("GetTestSpecification", "GetListOfTestSpecifications", "GetListOfTestSpecificationsFor",
          "SetTestSpecificationProperty")),
        ("Test criterion", "Test specification criteria",
         "A criterion has a sequence, an expression and the result to report when the expression holds, such as "
         "pass or fail. A criterion with an empty expression is the else branch. The workflow evaluates the "
         "criteria; Mission 95 stores them.",
         ("TestCriterion",), ("GetTestCriterion",)),
        ("Evaluated property", "Evaluated property",
         "An evaluated property names the property of the tested object that is to be measured.",
         ("EvaluatedProperty",), ("GetEvaluatedProperty",)),
        ("Test result", "Test result",
         "A workflow records a test in three steps: create the test result for a test specification and the "
         "objects tested, record each measurement, then set the evaluation, which is the result of the criterion "
         "that was met.",
         ("TestResult",),
         ("GetTestResult", "GetListOfTestResults", "GetListOfTestResultsFor", "CreateTestResult",
          "SetTestResultEvaluation")),
        ("Property measurement", "Property measurement",
         "A measurement belongs to one test result. Recording a measurement adds it, or updates it when the test "
         "result already has a measurement with that ID.",
         ("PropertyMeasurement",), ("GetPropertyMeasurement", "RecordPropertyMeasurement")),
    )),
    ("Workflow lists", "", (
        ("Queues", None,
         "These two actions work on a list held in the workflow, for example a list of IDs returned by a "
         "GetListOf... action, so that a workflow can take the items one at a time. They do not use Mission 95 "
         "and are not part of the standard.",
         (), ("PushToQueue", "RemoveFromQueue")),
    )),
)

STYLE = """
@page { size: letter landscape; margin: 0.55in 0.6in; }
body { font: 10.5pt/1.4 "Segoe UI", Inter, Arial, sans-serif; color: #1d2733; margin: 0; }
h1.title { font-size: 24pt; color: #1f4e79; margin: 0 0 6pt; padding-bottom: 6pt; border-bottom: 2pt solid #1f4e79; }
h1.group { font-size: 19pt; color: #fff; background: #1f4e79; padding: 6pt 10pt; margin: 0 0 10pt;
           break-before: page; }
h2 { font-size: 15pt; color: #1f4e79; border-bottom: 1pt solid #c5d3e0; padding-bottom: 3pt; margin: 20pt 0 8pt;
     break-after: avoid; }
h3 { font-size: 11.5pt; margin: 14pt 0 3pt; break-after: avoid; }
h4 { font-size: 9pt; text-transform: uppercase; letter-spacing: 0.5pt; color: #5b6b7c; margin: 10pt 0 3pt;
     break-after: avoid; }
code { font: 8.6pt Consolas, "Cascadia Mono", monospace; background: #eef1f5; padding: 0.5pt 3pt; border-radius: 2pt; }
h3 code { font-size: 10.5pt; }
p { margin: 4pt 0; }
.std { border-left: 3pt solid #1f4e79; background: #f4f7fa; padding: 5pt 10pt; margin: 4pt 0 8pt; max-width: 9.2in; }
.std p.eg { font-size: 9.5pt; color: #3d4b5a; }
.std ol { margin: 2pt 0; padding-left: 22pt; list-style: lower-alpha; }
.std cite { display: block; font-size: 8.5pt; color: #5b6b7c; margin-top: 4pt; }
table { width: 100%; border-collapse: collapse; font-size: 9.5pt; margin-bottom: 6pt; table-layout: fixed; }
thead { display: table-header-group; }
th { background: #1f4e79; color: #fff; text-align: left; font-weight: 600; padding: 4pt 7pt; }
table.out th { background: #4a6f93; }
td { padding: 3pt 7pt; border-bottom: 0.75pt solid #dde3ea; vertical-align: top; }
tr, .action { break-inside: avoid; }
table.in th:nth-child(1), table.out th:nth-child(1) { width: 16%; }
table.in th:nth-child(2), table.out th:nth-child(2) { width: 12%; }
table.in th:nth-child(3) { width: 8%; }
table.vt th:nth-child(1) { width: 14%; } table.vt th:nth-child(2) { width: 30%; }
ul { margin: 2pt 0; padding-left: 16pt; } li { margin: 1pt 0; }
a { color: #1f4e79; text-decoration: none; }
.intro, .note { max-width: 9.2in; }
table.env th:nth-child(1) { width: 17%; } table.env th:nth-child(2) { width: 38%; }
table.env th:nth-child(3) { width: 13%; }
p.envs { color: #4a5a6b; font-size: 9.5pt; }
"""


def _standard(clause: str) -> str:
    parts = []
    for item in STANDARD[clause]:
        if isinstance(item, tuple):
            parts.append("<ol>" + "".join(f"<li>{esc(i)}</li>" for i in item) + "</ol>")
        else:
            css = ' class="eg"' if item.startswith(("EXAMPLE", "NOTE")) else ""
            parts.append(f"<p{css}>{esc(item)}</p>")
    return (f'<h4>What the standard says</h4><div class="std">{"".join(parts)}'
            f"<cite>{esc(SOURCE)}, “{esc(clause)}”</cite></div>")


def _value_types(spec: dict, names: tuple) -> str:
    if not names:
        return ""
    rows = "".join(f'<tr id="vt-{n}"><td>{code(n)}</td><td>{esc(spec["value_types"][n]["description"])}</td>'
                   f'<td>{", ".join(code(e) for e in spec["value_types"][n]["entries"])}</td></tr>' for n in names)
    return ('<table class="vt"><thead><tr><th>Value Type</th><th>Stands for</th><th>Entries</th></tr></thead>'
            f"<tbody>{rows}</tbody></table>")


def document() -> str:
    spec = build.load()
    actions = {a["name"]: a for a in spec["actions"]}
    listed = [n for _, _, topics in CHAPTERS for t in topics for n in t[4]]
    if sorted(listed) != sorted(actions):
        raise build.BuildError("help_doc.CHAPTERS does not list exactly the actions of mission95.json")
    shown: set[str] = set()   # a Value Type's table carries its anchor once, where it is first explained
    toc, body = [], []
    for chapter, intro, topics in CHAPTERS:
        toc.append(f"<li><b>{esc(chapter)}</b>: " + "; ".join(
            f"{esc(t[0])} (" + ", ".join(f'<a href="#{n}">{esc(n)}</a>' for n in t[4]) + ")" for t in topics)
            + "</li>")
        body.append(f'<h1 class="group">{esc(chapter)}</h1>' + (f'<p class="note">{esc(intro)}</p>' if intro else ""))
        for title, clause, held, value_types, names in topics:
            new = tuple(v for v in value_types if v not in shown)
            shown.update(new)
            again = [v for v in value_types if v not in new]
            body.append(
                f"<h2>{esc(title)}</h2>" + (_standard(clause) if clause else "")
                + f'<h4>In Mission 95</h4><p class="note">{esc(held)}</p>' + _value_types(spec, new)
                + "".join(f'<p class="note">The Value Type {code(v)} is described '
                          f'<a href="#vt-{v}">earlier</a>.</p>' for v in again)
                + "<h4>Actions</h4>" + "".join(action(spec, actions[n]) for n in names))
    missing = set(spec["value_types"]) - shown
    if missing:
        raise build.BuildError(f"help_doc.CHAPTERS does not explain the Value Types {sorted(missing)}")
    env = {k: code(e["name"]) for k, e in spec["environments"].items()}
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Mission 95 actions: help</title>
<style>{STYLE}</style></head><body>
<h1 class="title">Mission 95 actions: help</h1>
<div class="intro">
<p>This help explains the {len(actions)} Mission 95 actions, version {esc(spec["version"])}, by the object each
one works on. The actions come in {len(env)} environments, and each action says which environment it is in. Mission 95 holds its information in the object models of
IEC 62264 (ISA-95), so each object is first explained in the words of the standard, then by what Mission 95 holds
for it, then by the actions a workflow can use on it.</p>
<p>The passages marked “What the standard says” are quoted from {esc(SOURCE)}. References to tables and figures of
the standard are left out. {code("ACTIONS.pdf")} lists the same actions without the explanations, and
{code("MODELS.pdf")} lists every attribute of every object.</p>
<h2>Which environment do I need?</h2>
<p>A workflow brings in only the environments whose actions it uses, and it can use more than one. The actions for
properties, locations and queues are in every environment.</p>
<p><b>The actions need Mission Autopilot 4.0.0 or later.</b> Earlier versions cannot hold one action in more than
one environment.</p>
{environment_table(spec)}
<ul>
<li>A maintenance workflow works on physical assets and their tests: {env["physical-assets"]} and
{env["tests"]}.</li>
<li>A quality workflow records test results, often against material lots: {env["tests"]} and
{env["material"]}.</li>
<li>A warehouse workflow moves material between locations: {env["material"]} alone, because the location actions
are in every environment.</li>
</ul>
<h2>Using an action</h2>
<ul>
<li>Every input and output is text.</li>
<li>An object is named by its ID, exactly as it appears in Mission 95.</li>
<li>{code("Success")} is {code("true")} when the action did what it was asked. When it could not, because an object
it refers to was not found, the result depends on the input {code("ErrorOnFail")}. With {code("false")} (the
default) the action completes with {code("Success")} = {code("false")} and the reason in {code("Message")}, and the
workflow can branch on it. With {code("true")} the action fails with that message, so that the workflow can handle
it with TRY and CATCH.</li>
<li>Other problems fail the action whatever {code("ErrorOnFail")} says: a missing input, a status that is not in
Mission 95's status list, consuming more than a lot holds, or Mission 95 being unreachable.</li>
<li>An action that reads an object returns it as a Value Type, which fills a Value Property entry by entry. Entries
ending in {code("_ids")} hold a JSON array of IDs, such as {code('["A","B"]')}; read one of those objects with the
matching Get action.</li>
<li>A {code("GetListOf...")} action returns a JSON array of IDs and a count. {code("MatchString")} keeps the IDs
that contain the text, in any case; leave it blank for all of them.</li>
<li>A list input is comma-separated text ({code("extracheese, mushrooms")}) or a JSON array
({code('["extracheese", "mushrooms"]')}).</li>
</ul>
<h2>Contents</h2>
<ul>{"".join(toc)}</ul>
</div>
{"".join(body)}
</body></html>
"""


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    Path(sys.argv[1]).write_text(document(), encoding="utf-8")
    print(f"wrote {sys.argv[1]}")


if __name__ == "__main__":
    main()
