"""The Part 3 actions: the built packages, and every action's code run against the REST API.

The code is run by Mission Autopilot's own sandbox_runner when a TrajectoryPro checkout is
found (or MISSION_AUTOPILOT_SIDECAR names it), otherwise by an emulation of its contract.
"""

import importlib.util
import json
import os
import socket
import sys
import threading
import time
import zipfile
from pathlib import Path

import pytest
import uvicorn

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "actions"))
import build  # noqa: E402

ACTIONS = [
    "GetLotInformation", "GetSublotInformation", "GetAssemblyInformation", "GetEquipmentInformation",
    "GetPhysicalAssetInformation", "GetPersonInformation", "SetMaterialStatus", "SetEquipmentStatus",
    "SetPersonStatus", "ProduceLot", "ProduceSublot", "ConsumeLot", "ConsumeSublot", "CreateAssembly",
    "DeleteAssembly", "RemoveFromQueue", "PushToQueue",
    "GetListOfMaterialClasses", "GetListOfMaterialDefinitions", "GetListOfEquipmentClasses",
    "GetListOfPhysicalAssetClasses", "GetListOfPersonnelClasses", "GetPersonnelClass", "GetEquipmentClass",
    "GetPhysicalAssetClass", "GetMaterialClass", "GetMaterialDefinition",
    "GetProperty", "GetLocation", "SetLotProperty", "SetLotLocation", "SetSublotProperty", "SetSublotLocation",
    "SetAssemblyProperty", "SetAssemblyLocation", "SetEquipmentProperty", "SetEquipmentLocation",
    "SetPhysicalAssetProperty", "SetPhysicalAssetLocation", "SetPersonProperty", "SetPersonLocation",
    "SetLocationProperty",
    "GetTestSpecification", "GetTestResult", "GetTestCriterion", "GetEvaluatedProperty", "GetPropertyMeasurement",
    "GetListOfTestSpecifications", "GetListOfTestResults", "GetListOfTestSpecificationsFor", "GetListOfTestResultsFor",
    "CreateTestResult", "SetTestResultEvaluation", "RecordPropertyMeasurement", "SetTestSpecificationProperty",
]
VALUE_TYPES = ["MaterialClass", "MaterialDefinition", "Material", "EquipmentClass", "Equipment",
               "PhysicalAssetClass", "PhysicalAsset", "PersonnelClass", "Person", "Property", "Location",
               "TestSpecification", "TestCriterion", "EvaluatedProperty", "TestResult", "PropertyMeasurement"]
SHARED = ["RemoveFromQueue", "PushToQueue", "GetProperty", "GetLocation", "SetLocationProperty"]
# key: (name, number of actions, Value Types)
ENVIRONMENTS = {
    "material": ("Mission 95 Material", 25, ["MaterialClass", "MaterialDefinition", "Material", "Property", "Location"]),
    "equipment": ("Mission 95 Equipment", 11, ["EquipmentClass", "Equipment", "Property", "Location"]),
    "physical-assets": ("Mission 95 Physical Assets", 10, ["PhysicalAssetClass", "PhysicalAsset", "Property", "Location"]),
    "personnel": ("Mission 95 Personnel", 11, ["PersonnelClass", "Person", "Property", "Location"]),
    "tests": ("Mission 95 Tests", 18, ["Property", "Location", "TestSpecification", "TestCriterion",
                                       "EvaluatedProperty", "TestResult", "PropertyMeasurement"]),
}


def _sidecar():
    candidates = [os.environ.get("MISSION_AUTOPILOT_SIDECAR", ""),
                  "C:/TrajectoryPro/MissionAutopilot/packages/python-sidecar/sandbox_runner.py",
                  str(ROOT.parent / "TrajectoryPro" / "MissionAutopilot" / "packages" / "python-sidecar"
                      / "sandbox_runner.py")]
    for c in candidates:
        if c and Path(c).is_file():
            spec = importlib.util.spec_from_file_location("mission_autopilot_sandbox_runner", c)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod
    return None


SIDECAR = _sidecar()


def run_code(source, inputs, props):
    outputs = {}
    if SIDECAR is not None:
        rv = SIDECAR.run_user_code_with_mutations(source, dict(inputs), outputs, json.loads(json.dumps(props)), {})[0]
    else:
        ns = {"__builtins__": __builtins__}
        exec(compile(source, "<action_code>", "exec"), ns)  # noqa: S102
        rv = ns["execute"](dict(inputs), outputs, props, {})
    assert rv is True
    assert all(isinstance(v, str) for v in outputs.values()), outputs
    return outputs


@pytest.fixture(scope="module")
def packages(tmp_path_factory):
    """The Designer package, and the Autopilot bundles by environment key."""
    lib, bundles = build.build(tmp_path_factory.mktemp("dist"))
    return zipfile.ZipFile(lib), {key: zipfile.ZipFile(path) for key, path in bundles.items()}


@pytest.fixture(scope="module")
def run(app, admin, packages):
    """run(action, **inputs) -> outputs, against the app served on a local port."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    role = admin.post("/api/admin/roles", json={
        "name": "Part 3 actions", "permissions": {"material": ["read", "create", "update"], "role-based-equipment": ["read", "update"],
                                               "physical-asset": ["read", "update"], "personnel": ["read", "update"],
                                               "operational-location": ["read", "update"],
                                               "operations-test": ["read", "create", "update"]}}).json()
    key = admin.post("/api/admin/api-keys", json={"name": "part3-actions", "role_id": role["id"]}).json()["key"]
    props = {"Mission95": {"BaseURL": f"http://127.0.0.1:{port}", "ApiKey": key, "TimeoutSeconds": "10"}}

    code = {}
    for key, bundle in packages[1].items():
        env = json.loads(bundle.read(f"{ENVIRONMENTS[key][0]}.WFenvir"))["environment_specifications"][0]
        code.update({a["local_id"]: bundle.read(f"code/{a['oid']}/IN_PROGRESS.py").decode()
                     for a in env["included_actions"]})
    assert sorted(code) == sorted(ACTIONS)

    def run_action(action, _props=props, **inputs):
        return run_code(code[action], inputs, _props)

    run_action.props = props
    yield run_action
    server.should_exit = True
    thread.join(5)


def value(text):
    """A Value Type output as a dict, lists decoded."""
    out = {e["name"]: e["value"] for e in json.loads(text)}
    return {k: json.loads(v) if k.endswith("_ids") else v for k, v in out.items()}


def material(**entries):
    """A Material as Mission Engine sends a whole Value Property."""
    return json.dumps([{"name": k, "value": v} for k, v in entries.items()])


@pytest.fixture(scope="module")
def data(admin):
    def post(collection, **doc):
        r = admin.post(f"/v1/{collection}", json=doc)
        assert r.status_code == 201, r.text
    post("test-specifications", id="A3-TS")
    post("material-classes", id="A3-INGREDIENTS", description="Ingredients")
    post("material-classes", id="A3-FLOURS", base_classes=["A3-INGREDIENTS"], test_specifications=["A3-TS"],
         properties=[{"id": "Protein"}])
    post("material-definitions", id="A3-DOUGH", description="Dough", material_classes=["A3-INGREDIENTS"])
    post("material-definitions", id="A3-FLOUR", description="Not a3-dough")
    post("material-lots", id="A3-LOT", description="Dough", material_definition="A3-DOUGH", status="available",
         quantity=10, quantity_unit_of_measure="kg", test_specifications=["A3-TS"],
         properties=[{"id": "Hydration", "value": "65"}])
    post("material-sublots", id="A3-SUB", material_lot="A3-LOT", quantity=2.5, quantity_unit_of_measure="kg")
    post("material-sublots", id="A3-SUB-1", material_lot="A3-LOT", parent_sublot="A3-SUB")
    post("material-lots", id="A3-CHEESE", quantity=4)
    post("equipment-classes", id="A3-OVENS", description="Ovens")
    post("equipment-classes", id="A3-OVEN-SLOTS", parent="A3-OVENS", base_classes=["A3-OVENS"])
    post("equipment", id="A3-OVEN", description="Deck oven", equipment_level="work unit", status="available",
         equipment_classes=["A3-OVENS"], operational_location="A3-KITCHEN",
         spatial_definition={"value": "POINT (1 2)", "format": "WKT"})
    post("equipment", id="A3-OVEN-SLOT", parent="A3-OVEN")
    post("physical-asset-classes", id="A3-OVEN-MODEL")
    post("physical-assets", id="A3-OVEN-SN1", physical_asset_classes=["A3-OVEN-MODEL"], physical_location="A3-KITCHEN")
    post("personnel-classes", id="A3-COOKS", description="Cooks")
    post("persons", id="A3-JANE", name="Jane", status="active", personnel_classes=["A3-COOKS"])
    # Properties and locations.
    post("operational-location-classes", id="A3-ROOMS")
    post("operational-locations", id="A3-SITE", description="The shop")
    post("operational-locations", id="A3-STORE", description="Store room", parent="A3-SITE",
         operational_location_classes=["A3-ROOMS"],
         properties=[{"id": "Temperature", "value": 4, "value_unit_of_measure": "°C"}])
    post("operational-locations", id="A3-PREP", parent="A3-SITE")
    post("equipment-classes", id="A3-MIXERS", properties=[
        {"id": "Bowl", "description": "Bowl size", "property_type": "class type", "value": 20,
         "value_unit_of_measure": "L", "children": [{"id": "Material", "value": "steel"}]}])
    post("material-lots", id="A3-P-LOT", properties=[{"id": "Grade", "value": "A"}, {"id": "Weight", "value": 1.5}])
    post("material-sublots", id="A3-P-SUB", material_lot="A3-P-LOT", properties=[{"id": "Grade", "value": "A"}])
    post("equipment", id="A3-MIXER", properties=[
        {"id": "Speed", "value": 2, "children": [{"id": "Max", "value": 5}]}, {"id": "Note"}])
    post("physical-assets", id="A3-MIXER-SN1", properties=[{"id": "Hours", "value": 100}])
    post("persons", id="A3-JOE", properties=[{"id": "Shift", "value": "day"}])
    # Tests.
    post("test-specifications", id="A3-BAKE-TEST", description="Bake check", version="2", test_sample_size=1,
         test_sample_size_unit_of_measure="each", physical_sample_required="yes", recurrence_time_interval="PT8H",
         testable_objects=[{"object_type": "material definition", "object_id": "A3-DOUGH"},
                           {"object_type": "equipment", "object_id": "A3-OVEN"}],
         properties=[{"id": "Target", "value": 290, "value_unit_of_measure": "Cel"}],
         criteria=[{"id": "HOT", "sequence": 1, "expression": "Temperature >= 280", "result": "pass"},
                   {"id": "ELSE", "sequence": 2, "result": "fail"}],
         evaluated_properties=[{"id": "Temperature", "description": "Oven temperature", "property_id": "Speed",
                                "test_specification_property": "Target", "work_definition": "A3-METHOD"}])
    post("test-specifications", id="A3-BAKE-TEST-B", parent="A3-BAKE-TEST")
    post("test-results", id="A3-RESULT", description="First bake", test_specification="A3-BAKE-TEST",
         evaluated_criterion_result="pass", operations_test_requirement="A3-REQ",
         testable_objects=[{"object_type": "equipment", "object_id": "A3-OVEN"}],
         property_measurements=[{"id": "M1", "value": 285, "value_unit_of_measure": "Cel",
                                 "evaluated_property": "Temperature", "property_id": "Speed"}])
    return admin


def library_description():
    return json.loads((ROOT / "actions" / "mission95.json").read_text(encoding="utf-8"))["description"]


def test_an_action_in_some_environments_is_not_documented_as_in_all(monkeypatch):
    import action_doc
    spec = build.load()
    next(a for a in spec["actions"] if a["name"] == "GetLocation")["environments"] = ["material", "equipment"]
    monkeypatch.setattr(build, "load", lambda: spec)
    doc = action_doc.document()
    every = doc.index('<h1 class="group">In every environment</h1>')
    several = doc.index('<h1 class="group">In several environments</h1>')
    entry = doc.index('<h3 id="GetLocation">')
    assert several < entry and (every > entry or every < several)
    monkeypatch.undo()
    assert "In several environments" not in action_doc.document()


def test_packages(packages):
    lib, bundles = packages
    manifest = json.loads(lib.read("manifest.json"))
    assert manifest["packageType"] == "environment-library"
    assert sorted(lib.namelist()) == sorted(["manifest.json"] + [f["path"] for f in manifest["files"]])
    envs = json.loads(lib.read("Mission 95.WFenvir"))["environment_specifications"]
    assert [e["local_id"] for e in envs] == [name for name, _, _ in ENVIRONMENTS.values()]
    assert [e["oid"] for e in envs] == [build.oid("environment", key) for key in ENVIRONMENTS]
    assert "test" in library_description()
    assert build.oid("environment") not in lib.read("Mission 95.WFenvir").decode()
    library = json.loads(lib.read("actions/Mission 95 Actions.WFaction"))
    assert [a["local_id"] for a in library["action_specifications"]] == ACTIONS
    assert [a["oid"] for a in library["action_specifications"]] == [build.oid("action", n) for n in ACTIONS]
    by_name = {a["local_id"]: a for a in library["action_specifications"]}

    included = {}
    for env, (key, (name, count, value_types)) in zip(envs, ENVIRONMENTS.items()):
        names = [a["local_id"] for a in env["included_actions"]]
        included[key] = names
        assert len(names) == count, key
        assert names == [n for n in ACTIONS if n in names], "declaration order"
        assert set(SHARED) <= set(names), key
        assert {a["action_library"] for a in env["included_actions"]} == {"Mission 95 Actions"}
        assert [v["name"] for v in env["value_type_specifications"]] == value_types, key
        used = {e["value"].rsplit("Value Type ", 1)[1].rstrip(")") for n in names
                for p in by_name[n]["input_parameter_specifications"] + by_name[n]["output_parameter_specifications"]
                for e in p["entries"] if e["name"] == "Description" and "(Value Type " in e["value"]}
        assert used == set(value_types), key
        assert [p["name"] for p in env["action_property_specifications"]] == ["Mission95"]
        assert (env["library_name"], env["library_oid"]) == ("Mission 95", build.oid("library"))
    assert sorted(set(sum(included.values(), []))) == sorted(ACTIONS)
    assert [n for n in ACTIONS if sum(n in names for names in included.values()) > 1] == SHARED
    for only_tests in ("GetListOfTestSpecificationsFor", "GetListOfTestResultsFor"):
        assert [k for k, names in included.items() if only_tests in names] == ["tests"]

    get_lot = library["action_specifications"][0]
    assert [(p["id"], p["default_value"]) for p in get_lot["input_parameter_specifications"]] == [
        ("LotID", ""), ("ErrorOnFail", "false")]
    assert all(a["input_parameter_specifications"][-1]["id"] == "ErrorOnFail" for a in library["action_specifications"])
    out = {p["id"]: p for p in get_lot["output_parameter_specifications"]}
    assert list(out) == ["Material", "Success", "Message"]
    material_type = next(v for v in envs[0]["value_type_specifications"] if v["name"] == "Material")
    assert [e["name"] for e in out["Material"]["entries"]] == [e["name"] for e in material_type["entries"]] + ["Description"]

    assert list(bundles) == list(ENVIRONMENTS)
    code = {}
    for env, (key, (name, count, _)) in zip(envs, ENVIRONMENTS.items()):
        bundle = bundles[key]
        assert Path(bundle.filename).name == f"{name}.WFenvirBundleX"
        manifest = json.loads(bundle.read("manifest.json"))
        assert (manifest["format"], manifest["action_count"], manifest["code_file_count"]) == ("WFenvirBundleX", count, count)
        assert manifest["environment_local_id"] == name
        inner = json.loads(bundle.read(f"{name}.WFenvir"))
        assert (inner["local_id"], inner["oid"]) == (name, env["oid"])
        assert all(k in inner for k in ("version", "last_modified_date"))
        benv, = inner["environment_specifications"]
        assert benv["oid"] == env["oid"] == manifest["environment_oid"]
        assert benv["local_id"] == name and benv["description"] == env["description"]
        assert [a["oid"] for a in benv["included_actions"]] == [a["oid"] for a in env["included_actions"]]
        assert {a["action_library"] for a in benv["included_actions"]} == {name}
        assert all(a["timeout_seconds"] == build.TIMEOUT_SECONDS for a in benv["included_actions"])
        assert benv["action_property_specifications"][0]["name"] == "Mission95"
        assert sorted(n for n in bundle.namelist() if n.startswith("code/")) == sorted(
            f"code/{a['oid']}/IN_PROGRESS.py" for a in benv["included_actions"])
        for a in benv["included_actions"]:
            source = bundle.read(f"code/{a['oid']}/IN_PROGRESS.py")
            assert b"{{mission95_client}}" not in source and b"def execute(" in source
            # A shared action has the same code in every bundle that holds it.
            assert code.setdefault(a["oid"], source) == source, a["local_id"]
    assert len(code) == len(ACTIONS)


@pytest.mark.parametrize("change, named", [
    (lambda spec: spec["actions"][0].update(environments=[]), "GetLotInformation"),
    (lambda spec: spec["actions"][0].update(environments=["materials"]), "GetLotInformation"),
    (lambda spec: spec["actions"][0].update(environments="material"), "GetLotInformation"),
    (lambda spec: spec["actions"][0].pop("environments"), "GetLotInformation"),
    (lambda spec: spec["actions"][0].update(environments=[["material"]]), "GetLotInformation"),
    (lambda spec: spec["actions"][0].update(environments=["material", "material"]), "GetLotInformation"),
    (lambda spec: spec.pop("environments"), "environments"),
    (lambda spec: spec.update(environments={}), "environments"),
    (lambda spec: spec.update(environments=["material"]), "environments"),
    (lambda spec: spec["environments"]["tests"].pop("name"), "tests"),
    (lambda spec: spec["environments"]["tests"].update(description=""), "tests"),
    (lambda spec: spec["value_types"].update(Spare={"description": "", "entries": ["id"]}), "Spare"),
])
def test_declaration_errors(change, named):
    spec = json.loads((ROOT / "actions" / "mission95.json").read_text(encoding="utf-8"))
    build.check(spec)
    change(spec)
    with pytest.raises(build.BuildError, match=named):
        build.check(spec)


def test_packages_are_committed_and_reproducible(packages):
    """actions/dist holds what build.py writes now, and nothing else."""
    built = [packages[0], *packages[1].values()]
    dist = ROOT / "actions" / "dist"
    assert sorted(p.name for p in dist.iterdir()) == sorted(Path(b.filename).name for b in built)
    for b in built:
        committed = dist / Path(b.filename).name
        assert committed.read_bytes() == Path(b.filename).read_bytes(), f"rebuild {committed.name}"


def test_get_information(run, data):
    out = run("GetLotInformation", LotID="A3-LOT")
    assert out["Success"] == "true"
    assert value(out["Material"]) == {
        "id": "A3-LOT", "description": "Dough", "status": "available", "quantity": "10",
        "quantity_unit_of_measure": "kg", "material_definition_ids": ["A3-DOUGH"], "property_ids": ["Hydration"],
        "sublot_ids": ["A3-SUB", "A3-SUB-1"], "test_specification_ids": ["A3-TS"], "assembly_ids": []}

    sub = value(run("GetSublotInformation", SublotID="A3-SUB")["Material"])
    assert (sub["quantity"], sub["material_definition_ids"], sub["sublot_ids"]) == ("2.5", ["A3-DOUGH"], ["A3-SUB-1"])

    eq = value(run("GetEquipmentInformation", EquipmentID="A3-OVEN")["Equipment"])
    assert eq == {"id": "A3-OVEN", "description": "Deck oven", "equipment_level": "work unit", "status": "available",
                  "spatial_definition": "POINT (1 2)", "operational_location": "A3-KITCHEN",
                  "operational_location_type": "", "equipment_class_ids": ["A3-OVENS"], "parent_id": "",
                  "children_ids": ["A3-OVEN-SLOT"], "property_ids": [], "test_specification_ids": []}
    assert value(run("GetEquipmentInformation", EquipmentID="A3-OVEN-SLOT")["Equipment"])["parent_id"] == "A3-OVEN"

    asset = value(run("GetPhysicalAssetInformation", PhysicalAssetID="A3-OVEN-SN1")["PhysicalAsset"])
    assert (asset["physical_asset_class_ids"], asset["physical_location"]) == (["A3-OVEN-MODEL"], "A3-KITCHEN")

    person = value(run("GetPersonInformation", PersonID="A3-JANE")["Person"])
    assert (person["name"], person["status"], person["personnel_class_ids"]) == ("Jane", "active", ["A3-COOKS"])


def test_get_class(run, data):
    out = run("GetMaterialClass", ID="A3-FLOURS")
    assert (out["Success"], out["Message"]) == ("true", "Read material class 'A3-FLOURS'")
    assert value(out["MaterialClass"]) == {
        "id": "A3-FLOURS", "description": "", "base_class_ids": ["A3-INGREDIENTS"], "property_ids": ["Protein"],
        "test_specification_ids": ["A3-TS"], "assembly_ids": []}
    assert value(run("GetMaterialDefinition", ID="A3-DOUGH")["MaterialDefinition"]) == {
        "id": "A3-DOUGH", "description": "Dough", "material_class_ids": ["A3-INGREDIENTS"], "property_ids": [],
        "test_specification_ids": [], "assembly_ids": []}
    assert value(run("GetEquipmentClass", ID="A3-OVENS")["EquipmentClass"]) == {
        "id": "A3-OVENS", "description": "Ovens", "base_class_ids": [], "parent_id": "",
        "children_ids": ["A3-OVEN-SLOTS"], "property_ids": [], "test_specification_ids": []}
    slots = value(run("GetEquipmentClass", ID="A3-OVEN-SLOTS")["EquipmentClass"])
    assert (slots["parent_id"], slots["base_class_ids"]) == ("A3-OVENS", ["A3-OVENS"])
    assert value(run("GetPhysicalAssetClass", ID="A3-OVEN-MODEL")["PhysicalAssetClass"]) == {
        "id": "A3-OVEN-MODEL", "description": "", "base_class_ids": [], "parent_id": "", "children_ids": [],
        "property_ids": [], "test_specification_ids": []}
    assert value(run("GetPersonnelClass", ID="A3-COOKS")["PersonnelClass"]) == {
        "id": "A3-COOKS", "description": "Cooks", "base_class_ids": [], "property_ids": [],
        "test_specification_ids": []}
    # Every entry of the Value Type is filled, in its order.
    for action, output in (("GetMaterialClass", "MaterialClass"), ("GetMaterialDefinition", "MaterialDefinition"),
                           ("GetEquipmentClass", "EquipmentClass"), ("GetPhysicalAssetClass", "PhysicalAssetClass"),
                           ("GetPersonnelClass", "PersonnelClass")):
        entries = build.load()["value_types"][output]["entries"]
        some = {"MaterialClass": "A3-FLOURS", "MaterialDefinition": "A3-DOUGH", "EquipmentClass": "A3-OVENS",
                "PhysicalAssetClass": "A3-OVEN-MODEL", "PersonnelClass": "A3-COOKS"}[output]
        assert [e["name"] for e in json.loads(run(action, ID=some)[output])] == entries


def test_get_list(run, data):
    out = run("GetListOfMaterialClasses", MatchString="A3-")
    assert (out["Success"], out["Count"]) == ("true", "2")
    assert out["Message"] == "Found 2 material classes with an ID containing 'A3-'"
    assert out["MaterialClasses"] == '["A3-FLOURS","A3-INGREDIENTS"]'

    ids = lambda action, output, match: json.loads(run(action, MatchString=match)[output])  # noqa: E731
    # The ID contains the string, in any case; a description that contains it does not count.
    assert ids("GetListOfMaterialClasses", "MaterialClasses", "flour") == ["A3-FLOURS"]
    assert ids("GetListOfMaterialDefinitions", "MaterialDefinitions", "a3-dough") == ["A3-DOUGH"]
    assert ids("GetListOfMaterialDefinitions", "MaterialDefinitions", "A3-") == ["A3-DOUGH", "A3-FLOUR"]
    assert ids("GetListOfEquipmentClasses", "EquipmentClasses", "A3-OVEN") == ["A3-OVEN-SLOTS", "A3-OVENS"]
    assert ids("GetListOfPhysicalAssetClasses", "PhysicalAssetClasses", "MODEL") == ["A3-OVEN-MODEL"]
    assert ids("GetListOfPersonnelClasses", "PersonnelClasses", "A3-") == ["A3-COOKS"]
    # The list works with the queue actions.
    queue = run("GetListOfEquipmentClasses", MatchString="A3-OVEN")["EquipmentClasses"]
    assert run("RemoveFromQueue", List=queue)["Item"] == "A3-OVEN-SLOTS"
    # A blank MatchString lists them all.
    assert "A3-COOKS" in ids("GetListOfPersonnelClasses", "PersonnelClasses", "")

    none = run("GetListOfEquipmentClasses", MatchString="A3-NONE")
    assert (none["Success"], none["EquipmentClasses"], none["Count"]) == ("false", "[]", "0")
    assert none["Message"] == "No equipment classes with an ID containing 'A3-NONE'"


def test_get_property_and_location(run, data):
    out = run("GetProperty", ObjectType="equipment class", ObjectID="A3-MIXERS", PropertyID="Bowl")
    assert (out["Success"], out["Message"]) == ("true", "Read property 'Bowl' of equipment class 'A3-MIXERS'")
    assert value(out["Property"]) == {"id": "Bowl", "description": "Bowl size", "property_type": "class type",
                                      "value": "20", "value_unit_of_measure": "L", "children_ids": ["Material"]}
    nested = value(run("GetProperty", ObjectType="Equipment-Class", ObjectID="A3-MIXERS", PropertyID="Material")["Property"])
    assert (nested["value"], nested["property_type"], nested["children_ids"]) == ("steel", "", [])
    for object_type, oid, pid, expected in [
            ("material lot", "A3-P-LOT", "Weight", "1.5"), ("lot", "A3-P-LOT", "Grade", "A"),
            ("material-sublots", "A3-P-SUB", "Grade", "A"), ("Equipment", "A3-MIXER", "Max", "5"),
            ("physical asset", "A3-MIXER-SN1", "Hours", "100"), ("person", "A3-JOE", "Shift", "day"),
            ("location", "A3-STORE", "Temperature", "4"), ("material class", "A3-FLOURS", "Protein", "")]:
        assert value(run("GetProperty", ObjectType=object_type, ObjectID=oid, PropertyID=pid)["Property"])["value"] == expected

    out = run("GetProperty", ObjectType="person", ObjectID="A3-JOE", PropertyID="Speed")
    assert (out["Success"], out["Property"], out["Message"]) == ("false", "", "No property 'Speed' on person 'A3-JOE'")
    out = run("GetProperty", ObjectType="person", ObjectID="A3-NONE", PropertyID="Shift")
    assert (out["Success"], out["Message"]) == ("false", "No person 'A3-NONE'")
    with pytest.raises(Exception, match="ObjectType"):
        run("GetProperty", ObjectType="pizza", ObjectID="A3-JOE", PropertyID="Shift")

    out = run("GetLocation", ID="A3-STORE")
    assert (out["Success"], out["Message"]) == ("true", "Read location 'A3-STORE'")
    assert value(out["Location"]) == {"id": "A3-STORE", "description": "Store room", "base_class_ids": ["A3-ROOMS"],
                                      "parent_id": "A3-SITE", "children_ids": [], "property_ids": ["Temperature"]}
    assert value(run("GetLocation", ID="A3-SITE")["Location"])["children_ids"] == ["A3-PREP", "A3-STORE"]
    out = run("GetLocation", ID="A3-NONE")
    assert (out["Success"], out["Location"]) == ("false", "")


def test_read_tests(run, data):
    out = run("GetTestSpecification", ID="A3-BAKE-TEST")
    assert (out["Success"], out["Message"]) == ("true", "Read test specification 'A3-BAKE-TEST'")
    spec = value(out["TestSpecification"])
    assert spec == {
        "id": "A3-BAKE-TEST", "description": "Bake check", "version": "2", "effective_start_date": "",
        "effective_end_date": "", "published_date": "", "test_sample_size": "1",
        "test_sample_size_unit_of_measure": "each", "physical_sample_required": "yes", "recurrence_quantity": "",
        "recurrence_quantity_unit_of_measure": "", "recurrence_time_interval": "PT8H", "parent_id": "",
        "children_ids": ["A3-BAKE-TEST-B"], "testable_objects": '["material definition:A3-DOUGH","equipment:A3-OVEN"]',
        "property_ids": ["Target"], "criterion_ids": ["HOT", "ELSE"], "evaluated_property_ids": ["Temperature"]}
    assert list(spec) == build.load()["value_types"]["TestSpecification"]["entries"]

    result = value(run("GetTestResult", ID="A3-RESULT")["TestResult"])
    assert result == {
        "id": "A3-RESULT", "description": "First bake", "test_specification_id": "A3-BAKE-TEST", "evaluation_date": "",
        "evaluated_criterion_result": "pass", "expiration": "", "operations_test_requirement": "A3-REQ",
        "parent_id": "", "children_ids": [], "testable_objects": '["equipment:A3-OVEN"]', "measurement_ids": ["M1"]}

    out = run("GetTestCriterion", TestSpecificationID="A3-BAKE-TEST", CriterionID="HOT")
    assert out["Message"] == "Read criterion 'HOT' of test specification 'A3-BAKE-TEST'"
    assert value(out["TestCriterion"]) == {"id": "HOT", "description": "", "sequence": "1",
                                           "expression": "Temperature >= 280", "result": "pass"}
    assert value(run("GetTestCriterion", TestSpecificationID="A3-BAKE-TEST", CriterionID="ELSE")["TestCriterion"])["expression"] == ""
    assert value(run("GetEvaluatedProperty", TestSpecificationID="A3-BAKE-TEST", EvaluatedPropertyID="Temperature")
                 ["EvaluatedProperty"]) == {"id": "Temperature", "description": "Oven temperature", "property_id": "Speed",
                                            "test_specification_property": "Target", "work_definition": "A3-METHOD"}
    m = value(run("GetPropertyMeasurement", TestResultID="A3-RESULT", MeasurementID="M1")["PropertyMeasurement"])
    assert (m["value"], m["value_unit_of_measure"], m["evaluated_property"], m["property_id"]) == ("285", "Cel", "Temperature", "Speed")
    assert list(m) == build.load()["value_types"]["PropertyMeasurement"]["entries"]

    out = run("GetTestCriterion", TestSpecificationID="A3-BAKE-TEST", CriterionID="COLD")
    assert (out["Success"], out["TestCriterion"], out["Message"]) == (
        "false", "", "No criterion 'COLD' in test specification 'A3-BAKE-TEST'")
    out = run("GetPropertyMeasurement", TestResultID="A3-NONE", MeasurementID="M1")
    assert (out["Success"], out["Message"]) == ("false", "No test result 'A3-NONE'")

    # A property of a test specification, through GetProperty and SetTestSpecificationProperty.
    prop = value(run("GetProperty", ObjectType="test specification", ObjectID="A3-BAKE-TEST", PropertyID="Target")["Property"])
    assert (prop["value"], prop["value_unit_of_measure"]) == ("290", "Cel")


def test_list_tests(run, data):
    def ids(action, output, **inputs):
        out = run(action, **inputs)
        assert out["Count"] == str(len(json.loads(out[output])))
        return json.loads(out[output])

    assert ids("GetListOfTestSpecifications", "TestSpecifications", MatchString="bake-test") == ["A3-BAKE-TEST", "A3-BAKE-TEST-B"]
    assert ids("GetListOfTestResults", "TestResults", MatchString="A3-RES") == ["A3-RESULT"]
    out = run("GetListOfTestSpecificationsFor", ObjectType="equipment", ObjectID="A3-OVEN")
    assert (out["Success"], out["TestSpecifications"], out["Count"]) == ("true", '["A3-BAKE-TEST"]', "1")
    assert out["Message"] == "Found 1 test specifications for equipment 'A3-OVEN'"
    assert ids("GetListOfTestSpecificationsFor", "TestSpecifications", ObjectType="Material Definition", ObjectID="A3-DOUGH") == ["A3-BAKE-TEST"]
    assert ids("GetListOfTestResultsFor", "TestResults", ObjectType="equipment", ObjectID="A3-OVEN") == ["A3-RESULT"]
    # The same ID as another kind of object is another object.
    out = run("GetListOfTestResultsFor", ObjectType="physical asset", ObjectID="A3-OVEN")
    assert (out["Success"], out["TestResults"], out["Count"]) == ("false", "[]", "0")
    assert out["Message"] == "No test results for physical asset 'A3-OVEN'"
    with pytest.raises(ValueError, match="cannot be tested"):
        run("GetListOfTestResultsFor", ObjectType="location", ObjectID="A3-STORE")


def test_record_test_results(run, data, admin):
    def stored(oid):
        return admin.get(f"/v1/test-results/{oid}").json()

    new = material(id="A3-RESULT-2", description="Second bake", test_specification_id="A3-BAKE-TEST",
                   testable_objects="equipment:A3-OVEN, material lot:A3-LOT", operations_test_requirement="A3-REQ",
                   children_ids="[]", measurement_ids='["ignored"]')
    out = run("CreateTestResult", TestResult=new)
    assert (out["Success"], out["Message"]) == ("true", "Created test result 'A3-RESULT-2'")
    doc = stored("A3-RESULT-2")
    assert (doc["description"], doc["test_specification"], doc["property_measurements"], doc["evaluation_date"]) == (
        "Second bake", "A3-BAKE-TEST", [], None)
    assert doc["testable_objects"] == [{"object_type": "equipment", "object_id": "A3-OVEN"},
                                       {"object_type": "material lot", "object_id": "A3-LOT"}]
    # What GetTestResult returns can be given back, with another ID.
    again = {**value(run("GetTestResult", ID="A3-RESULT-2")["TestResult"]), "id": "A3-RESULT-3", "parent_id": "A3-RESULT-2"}
    again = {k: json.dumps(v) if isinstance(v, list) else v for k, v in again.items()}
    assert run("CreateTestResult", TestResult=material(**again))["Success"] == "true"
    assert (stored("A3-RESULT-3")["parent"], stored("A3-RESULT-3")["testable_objects"]) == (
        "A3-RESULT-2", doc["testable_objects"])

    out = run("CreateTestResult", TestResult=new)
    assert (out["Success"], out["Message"]) == ("false", "Test result 'A3-RESULT-2' already exists")
    for entries, message in [
            ({"test_specification_id": "A3-NONE"}, "No test specification 'A3-NONE'"),
            ({"parent_id": "A3-NONE"}, "No test result 'A3-NONE' to be the parent of 'A3-RESULT-9'"),
            ({"testable_objects": "equipment:A3-NONE"}, "No equipment 'A3-NONE' to record 'A3-RESULT-9' for")]:
        out = run("CreateTestResult", TestResult=material(id="A3-RESULT-9", **entries))
        assert (out["Success"], out["Message"]) == ("false", message)
    assert admin.get("/v1/test-results/A3-RESULT-9").status_code == 404
    with pytest.raises(ValueError, match="type:ID"):
        run("CreateTestResult", TestResult=material(id="A3-RESULT-9", testable_objects="A3-OVEN"))
    with pytest.raises(ValueError, match="has no id"):
        run("CreateTestResult", TestResult=material(description="x"))

    out = run("RecordPropertyMeasurement", TestResultID="A3-RESULT-2", MeasurementID="Temperature-1", Value="287.5",
              UnitOfMeasure="Cel", EvaluatedPropertyID="Temperature", PropertyID="Speed")
    assert (out["Success"], out["Message"]) == ("true", "Recorded measurement 'Temperature-1' of test result 'A3-RESULT-2': 287.5")
    assert run("RecordPropertyMeasurement", TestResultID="A3-RESULT-2", MeasurementID="Crust", Value="golden")["Success"] == "true"
    first, second = stored("A3-RESULT-2")["property_measurements"]
    assert (first["value"], first["value_unit_of_measure"], first["evaluated_property"], first["property_id"]) == (
        287.5, "Cel", "Temperature", "Speed")
    assert first["measurement_date"] and (second["id"], second["value"], second["value_unit_of_measure"]) == ("Crust", "golden", None)
    # The same ID again updates it, and a blank input leaves what is there.
    out = run("RecordPropertyMeasurement", TestResultID="A3-RESULT-2", MeasurementID="Temperature-1", Value="291")
    assert out["Message"] == "Updated measurement 'Temperature-1' of test result 'A3-RESULT-2': 291"
    measurements = stored("A3-RESULT-2")["property_measurements"]
    assert [m["id"] for m in measurements] == ["Temperature-1", "Crust"]
    assert (measurements[0]["value"], measurements[0]["value_unit_of_measure"], measurements[0]["evaluated_property"]) == (
        291, "Cel", "Temperature")
    out = run("RecordPropertyMeasurement", TestResultID="A3-NONE", MeasurementID="M", Value="1")
    assert (out["Success"], out["Message"]) == ("false", "No test result 'A3-NONE'")

    out = run("SetTestResultEvaluation", TestResultID="A3-RESULT-2", Result="pass")
    assert (out["Success"], out["Message"]) == ("true", "Test result 'A3-RESULT-2' evaluated as 'pass'")
    doc = stored("A3-RESULT-2")
    assert doc["evaluated_criterion_result"] == "pass" and doc["evaluation_date"] and len(doc["property_measurements"]) == 2
    assert run("SetTestResultEvaluation", TestResultID="A3-NONE", Result="pass")["Success"] == "false"

    out = run("SetTestSpecificationProperty", TestSpecificationID="A3-BAKE-TEST", PropertyID="Target", Value="295")
    assert (out["Success"], out["Message"]) == ("true", "Property 'Target' of test specification 'A3-BAKE-TEST' set to '295'")
    spec = admin.get("/v1/test-specifications/A3-BAKE-TEST").json()
    assert spec["properties"][0]["value"] == 295 and len(spec["criteria"]) == 2 and len(spec["evaluated_properties"]) == 1
    out = run("SetTestSpecificationProperty", TestSpecificationID="A3-BAKE-TEST", PropertyID="Nope", Value="1")
    assert out["Message"] == "No property 'Nope' on test specification 'A3-BAKE-TEST'"


def test_set_property(run, data, admin):
    def stored(collection, oid):
        return {p["id"]: p for p in admin.get(f"/v1/{collection}/{oid}").json()["properties"]}

    out = run("SetLotProperty", LotID="A3-P-LOT", PropertyID="Grade", Value="B")
    assert (out["Success"], out["Message"]) == ("true", "Property 'Grade' of lot 'A3-P-LOT' set to 'B'")
    assert run("SetLotProperty", LotID="A3-P-LOT", PropertyID="Weight", Value="2.25")["Success"] == "true"
    lot = stored("material-lots", "A3-P-LOT")
    assert (lot["Grade"]["value"], lot["Weight"]["value"]) == ("B", 2.25)      # a number stays a number
    assert run("SetLotProperty", LotID="A3-P-LOT", PropertyID="Weight", Value="heavy")["Success"] == "true"
    assert stored("material-lots", "A3-P-LOT")["Weight"]["value"] == "heavy"
    assert run("SetLotProperty", LotID="A3-P-SUB", PropertyID="Grade", Value="B")["Success"] == "false"  # not a lot

    assert run("SetSublotProperty", SublotID="A3-P-SUB", PropertyID="Grade", Value="C")["Success"] == "true"
    assert stored("material-sublots", "A3-P-SUB")["Grade"]["value"] == "C"
    assert run("SetAssemblyProperty", AssemblyID="A3-P-SUB", PropertyID="Grade", Value="D")["Success"] == "true"
    assert run("SetAssemblyProperty", AssemblyID="A3-P-LOT", PropertyID="Grade", Value="D")["Success"] == "true"
    assert (stored("material-sublots", "A3-P-SUB")["Grade"]["value"],
            stored("material-lots", "A3-P-LOT")["Grade"]["value"]) == ("D", "D")

    # A nested property; the rest of the properties are left as they were.
    assert run("SetEquipmentProperty", EquipmentID="A3-MIXER", PropertyID="Max", Value="6")["Success"] == "true"
    assert run("SetEquipmentProperty", EquipmentID="A3-MIXER", PropertyID="Note", Value="clean")["Success"] == "true"
    mixer = stored("equipment", "A3-MIXER")
    assert (mixer["Speed"]["value"], mixer["Speed"]["children"][0]["value"], mixer["Note"]["value"]) == (2, 6, "clean")
    out = run("SetEquipmentProperty", EquipmentID="A3-MIXER", PropertyID="Note", Value="")
    assert out["Message"] == "Property 'Note' of equipment 'A3-MIXER' cleared"
    assert stored("equipment", "A3-MIXER")["Note"]["value"] is None

    assert run("SetPhysicalAssetProperty", PhysicalAssetID="A3-MIXER-SN1", PropertyID="Hours", Value="101")["Success"] == "true"
    assert stored("physical-assets", "A3-MIXER-SN1")["Hours"]["value"] == 101
    assert run("SetPersonProperty", PersonID="A3-JOE", PropertyID="Shift", Value="night")["Success"] == "true"
    assert stored("persons", "A3-JOE")["Shift"]["value"] == "night"
    assert run("SetLocationProperty", LocationID="A3-STORE", PropertyID="Temperature", Value="5")["Success"] == "true"
    assert stored("operational-locations", "A3-STORE")["Temperature"]["value"] == 5

    out = run("SetPersonProperty", PersonID="A3-JOE", PropertyID="Height", Value="2")
    assert (out["Success"], out["Message"]) == ("false", "No property 'Height' on person 'A3-JOE'")
    assert list(stored("persons", "A3-JOE")) == ["Shift"]


def test_set_location(run, data, admin):
    def at(collection, oid, attribute):
        doc = admin.get(f"/v1/{collection}/{oid}").json()
        return doc[attribute], doc[attribute + "_type"]

    out = run("SetLotLocation", LotID="A3-P-LOT", LocationID="A3-STORE")
    assert (out["Success"], out["Message"]) == ("true", "Location of lot 'A3-P-LOT' set to 'A3-STORE'")
    assert at("material-lots", "A3-P-LOT", "storage_location") == ("A3-STORE", "operational location")
    assert run("SetSublotLocation", SublotID="A3-P-SUB", LocationID="A3-PREP")["Success"] == "true"
    assert at("material-sublots", "A3-P-SUB", "storage_location") == ("A3-PREP", "operational location")
    assert run("SetAssemblyLocation", AssemblyID="A3-P-SUB", LocationID="A3-STORE")["Success"] == "true"
    assert at("material-sublots", "A3-P-SUB", "storage_location")[0] == "A3-STORE"
    assert run("SetEquipmentLocation", EquipmentID="A3-MIXER", LocationID="A3-PREP")["Success"] == "true"
    assert at("equipment", "A3-MIXER", "operational_location") == ("A3-PREP", "operational location")
    assert run("SetPhysicalAssetLocation", PhysicalAssetID="A3-MIXER-SN1", LocationID="A3-PREP")["Success"] == "true"
    assert at("physical-assets", "A3-MIXER-SN1", "physical_location") == ("A3-PREP", "operational location")
    assert run("SetPersonLocation", PersonID="A3-JOE", LocationID="A3-PREP")["Success"] == "true"
    assert at("persons", "A3-JOE", "operational_location") == ("A3-PREP", "operational location")

    out = run("SetPersonLocation", PersonID="A3-JOE", LocationID="A3-NONE")
    assert (out["Success"], out["Message"]) == ("false", "No location 'A3-NONE'")
    assert at("persons", "A3-JOE", "operational_location")[0] == "A3-PREP"
    with pytest.raises(Exception, match="No equipment 'A3-NONE'"):
        run("SetEquipmentLocation", EquipmentID="A3-NONE", LocationID="A3-PREP", ErrorOnFail="true")


@pytest.mark.parametrize("action, inputs, output", [
    ("GetLotInformation", {"LotID": "A3-NONE"}, "Material"),
    ("GetSublotInformation", {"SublotID": "A3-LOT"}, "Material"),       # a lot is not a sublot
    ("GetAssemblyInformation", {"AssemblyID": "A3-NONE"}, "Material"),
    ("GetEquipmentInformation", {"EquipmentID": "A3-NONE"}, "Equipment"),
    ("GetPhysicalAssetInformation", {"PhysicalAssetID": "A3-NONE"}, "PhysicalAsset"),
    ("GetPersonInformation", {"PersonID": "A3-NONE"}, "Person"),
    ("GetPersonnelClass", {"ID": "A3-NONE"}, "PersonnelClass"),
    ("GetEquipmentClass", {"ID": "A3-NONE"}, "EquipmentClass"),
    ("GetPhysicalAssetClass", {"ID": "A3-NONE"}, "PhysicalAssetClass"),
    ("GetMaterialClass", {"ID": "A3-NONE"}, "MaterialClass"),
    ("GetMaterialDefinition", {"ID": "A3-DOUGH-NONE"}, "MaterialDefinition"),
    ("SetMaterialStatus", {"LotID": "A3-NONE", "Status": "x"}, None),
    ("SetEquipmentStatus", {"EquipmentID": "A3-NONE", "Status": "x"}, None),
    ("SetPersonStatus", {"PersonID": "A3-NONE", "Status": "x"}, None),
    ("ProduceLot", {"LotID": "A3-NONE", "Quantity": "1"}, "NewQuantity"),
    ("ProduceSublot", {"SublotID": "A3-NONE", "Quantity": "1"}, "NewQuantity"),
    ("ConsumeLot", {"LotID": "A3-NONE", "Quantity": "1"}, "NewQuantity"),
    ("ConsumeSublot", {"SublotID": "A3-NONE", "Quantity": "1"}, "NewQuantity"),
    ("DeleteAssembly", {"Material": '[{"name": "id", "value": "A3-NONE"}]'}, None),
])
def test_not_found_is_success_false(run, data, action, inputs, output):
    out = run(action, **inputs)
    assert out["Success"] == "false" and "A3-" in out["Message"]
    if output:
        assert out[output] == ""


@pytest.mark.parametrize("action, inputs", [
    ("GetLotInformation", {"LotID": "A3-NONE"}),
    ("SetPersonStatus", {"PersonID": "A3-NONE", "Status": "active"}),
    ("ConsumeSublot", {"SublotID": "A3-NONE", "Quantity": "1"}),
    ("CreateAssembly", {"Material": '{"id": "A3-X", "assembly_ids": "A3-NONE"}'}),
    ("DeleteAssembly", {"Material": '{"id": "A3-NONE"}'}),
    ("RemoveFromQueue", {"List": ""}),
    ("GetMaterialClass", {"ID": "A3-NONE"}),
    ("GetListOfPersonnelClasses", {"MatchString": "A3-NONE"}),
])
def test_error_on_fail(run, data, action, inputs):
    """With ErrorOnFail the action fails instead of returning Success = false."""
    message = run(action, **inputs)["Message"]
    assert run(action, ErrorOnFail="false", **inputs)["Success"] == "false"
    with pytest.raises(RuntimeError) as e:
        run(action, ErrorOnFail="true", **inputs)
    assert type(e.value).__name__ == "ActionFailed" and str(e.value) == message
    # A success is not affected.
    assert run("GetLotInformation", LotID="A3-LOT", ErrorOnFail="true")["Success"] == "true"
    assert run("PushToQueue", List="a", Item="b", ErrorOnFail="true")["Success"] == "true"


def test_set_status(run, data):
    assert run("SetMaterialStatus", LotID="A3-LOT", Status="on hold")["Success"] == "true"
    assert run("SetMaterialStatus", LotID="A3-SUB", Status="on hold")["Success"] == "true"   # a sublot ID works too
    assert run("SetEquipmentStatus", EquipmentID="A3-OVEN", Status="in use")["Success"] == "true"
    assert run("SetPersonStatus", PersonID="A3-JANE", Status="on leave")["Success"] == "true"
    get = lambda path: data.get(f"/v1/{path}").json()  # noqa: E731
    assert [get(p)["status"] for p in ("material-lots/A3-LOT", "material-sublots/A3-SUB", "equipment/A3-OVEN",
                                       "persons/A3-JANE")] == ["on hold", "on hold", "in use", "on leave"]
    assert get("material-lots/A3-LOT")["quantity"] == 10          # nothing else changed
    assert get("equipment/A3-OVEN")["equipment_classes"] == ["A3-OVENS"]


def test_produce_and_consume(run, data):
    assert run("ProduceLot", LotID="A3-CHEESE", Quantity="1.5")["NewQuantity"] == "5.5"
    assert run("ConsumeLot", LotID="A3-CHEESE", Quantity="5.5")["NewQuantity"] == "0"
    with pytest.raises(ValueError, match="cannot consume 1 from lot 'A3-CHEESE': it has 0"):
        run("ConsumeLot", LotID="A3-CHEESE", Quantity="1")
    assert run("ProduceSublot", SublotID="A3-SUB-1", Quantity="3")["NewQuantity"] == "3"    # no quantity counts as 0
    assert run("ConsumeSublot", SublotID="A3-SUB-1", Quantity="1")["NewQuantity"] == "2"
    assert data.get("/v1/material-sublots/A3-SUB-1").json()["quantity"] == 2
    for bad in ("0", "-1", "lots", ""):
        with pytest.raises(ValueError):
            run("ProduceLot", LotID="A3-CHEESE", Quantity=bad)


def test_assemblies(run, data):
    pizza = material(id="A3-PIZZA", description="Pizza", status="available", quantity="1", quantity_unit_of_measure="each",
                     material_definition_ids='["A3-DOUGH"]', assembly_ids="A3-LOT, A3-CHEESE, A3-SUB")
    out = run("CreateAssembly", Material=pizza)
    assert out["Success"] == "true", out
    lot = data.get("/v1/material-lots/A3-PIZZA").json()
    assert (lot["assembled_from_lots"], lot["assembled_from_sublots"]) == (["A3-LOT", "A3-CHEESE"], ["A3-SUB"])
    assert (lot["material_definition"], lot["quantity"], lot["status"]) == ("A3-DOUGH", 1, "available")

    got = run("GetAssemblyInformation", AssemblyID="A3-PIZZA")["Material"]
    assert value(got)["assembly_ids"] == ["A3-LOT", "A3-CHEESE", "A3-SUB"]

    # What a Get action returns can be given straight back; an existing lot only gets new links.
    changed = json.loads(got)
    next(e for e in changed if e["name"] == "assembly_ids")["value"] = '["A3-CHEESE"]'
    next(e for e in changed if e["name"] == "quantity")["value"] = "99"
    assert run("CreateAssembly", Material=json.dumps(changed))["Success"] == "true"
    lot = data.get("/v1/material-lots/A3-PIZZA").json()
    assert (lot["assembled_from_lots"], lot["assembled_from_sublots"], lot["quantity"]) == (["A3-CHEESE"], [], 1)

    out = run("CreateAssembly", Material=material(id="A3-PIZZA-2", assembly_ids='["A3-LOT", "A3-NONE"]'))
    assert out["Success"] == "false" and "A3-NONE" in out["Message"]
    out = run("CreateAssembly", Material=material(id="A3-PIZZA-2", material_definition_ids="A3-NONE"))
    assert out["Success"] == "false"
    assert data.get("/v1/material-lots/A3-PIZZA-2").status_code == 404

    assert run("DeleteAssembly", Material=json.dumps({"id": "A3-PIZZA"}))["Success"] == "true"
    lot = data.get("/v1/material-lots/A3-PIZZA").json()
    assert (lot["assembled_from_lots"], lot["assembled_from_sublots"], lot["status"]) == ([], [], "available")
    assert data.get("/v1/material-lots/A3-CHEESE").status_code == 200


def test_queues(run):
    out = run("RemoveFromQueue", List="extracheese, mushrooms")
    assert (out["Item"], out["Remaining"], out["List"], out["Success"]) == ("extracheese", "1", "mushrooms", "true")
    out = run("RemoveFromQueue", List='["extracheese", "mushrooms", "onions"]')
    assert (out["Item"], out["Remaining"], out["List"]) == ("extracheese", "2", '["mushrooms","onions"]')
    out = run("RemoveFromQueue", List="mushrooms")
    assert (out["Item"], out["Remaining"], out["List"]) == ("mushrooms", "0", "")
    for empty in ("", "[]", " "):
        out = run("RemoveFromQueue", List=empty)
        assert (out["Item"], out["Remaining"], out["Success"]) == ("", "0", "false")

    out = run("PushToQueue", List="extracheese, mushrooms", Item="onions")
    assert (out["List"], out["Count"]) == ("extracheese, mushrooms, onions", "3")
    out = run("PushToQueue", List='["extracheese"]', Item="onions")
    assert (out["List"], out["Count"]) == ('["extracheese","onions"]', "2")
    assert run("PushToQueue", List="", Item="onions")["List"] == '["onions"]'
    assert run("PushToQueue", List="a, b", Item="c, d")["List"] == '["a","b","c, d"]'
    with pytest.raises(ValueError, match="missing required input: Item"):
        run("PushToQueue", List="a")
    # Queue actions need no Mission 95.
    assert run("PushToQueue", _props={}, List="a", Item="b")["Count"] == "2"


def test_errors_fail_the_action(run, data):
    with pytest.raises(ValueError, match="missing required input: LotID"):
        run("GetLotInformation")
    with pytest.raises(ValueError, match="not configured"):
        run("GetLotInformation", _props={}, LotID="A3-LOT")
    bad_key = {"Mission95": {**run.props["Mission95"], "ApiKey": "wrong"}}
    with pytest.raises(RuntimeError, match="Mission 95 401"):
        run("GetLotInformation", _props=bad_key, LotID="A3-LOT")
    with pytest.raises(RuntimeError, match="Mission 95 422 .*'baking' does not exist"):   # not in the status list
        run("SetEquipmentStatus", EquipmentID="A3-OVEN", Status="baking")
    with pytest.raises(ValueError, match="not a Material value"):
        run("CreateAssembly", Material="A3-LOT")


def test_action_test_workflow(tmp_path):
    """samples/action-test holds what its generator writes, and the workflow uses every action."""
    sys.path.insert(0, str(ROOT / "samples" / "action-test"))
    import generate

    built = generate.write(tmp_path)
    committed = ROOT / "samples" / "action-test" / built.name
    assert committed.read_bytes() == built.read_bytes(), "run samples/action-test/generate.py"

    z = zipfile.ZipFile(built)
    manifest = json.loads(z.read("manifest.json"))
    assert sorted(z.namelist()) == sorted(["manifest.json"] + [f["path"] for f in manifest["files"]])
    wf = json.loads(z.read("Mission_95_Action_Test.WFmaster"))
    envs = wf["environment_specifications"]
    assert [e["local_id"] for e in envs] == [name for name, _, _ in ENVIRONMENTS.values()]
    assert [e["oid"] for e in envs] == [build.oid("environment", key) for key in ENVIRONMENTS]
    included = {e["oid"]: {a["oid"]: a["local_id"] for a in e["included_actions"]} for e in envs}
    names = {e["oid"]: e["local_id"] for e in envs}
    proxies = [s for s in wf["steps"] if s["step_type"] == "ACTION PROXY"]
    used = {}  # action -> the environments its steps run it through
    for s in proxies:
        config = s["action_proxy_config"]
        # A step names an environment that has its action.
        assert included[config["environment_oid"]][config["action_oid"]] == config["action_name"], s["local_id"]
        assert config["environment_name"] == names[config["environment_oid"]]
        used.setdefault(config["action_name"], set()).add(config["environment_oid"])
    assert set(used) == set(ACTIONS)
    # An action of every environment is run through each of them; any other through its own.
    assert all(len(used[a]) == (len(envs) if a in SHARED else 1) for a in ACTIONS)
    assert len(proxies) == 77
    assert len({s["local_id"] for s in wf["steps"]}) == len(wf["steps"]) == len({s["oid"] for s in wf["steps"]})

    # A Designer import rebuilds the environments from environments/, so that file has the Value Types.
    library = json.loads(z.read("environments/Mission 95.WFenvir"))
    assert [[v["name"] for v in e["value_type_specifications"]] for e in library["environment_specifications"]] == [
        value_types for _, _, value_types in ENVIRONMENTS.values()]
    assert [e["oid"] for e in library["environment_specifications"]] == [e["oid"] for e in envs]
    assert all("value_type_specifications" not in e for e in envs)

    # Every property a step reads or writes is declared, with that entry.
    declared = {p["name"]: {e["name"] for e in p["entries"]} for p in wf["value_property_specifications"]}
    keys = [p["default_value"] for s in proxies for p in s["input_parameter_specifications"]
            if p.get("value_type") == "property"]
    keys += [p["target"] for s in wf["steps"] for p in s.get("output_parameter_specifications", [])]
    for key in keys:
        name, _, entry = key.partition(".")
        assert name in declared and (not entry or entry in declared[name]), key

    # One main line from START to END, and the CATCH the last step's TRY names.
    step_ids = {s["oid"] for s in wf["steps"]}
    assert all(c["from_step_id"] in step_ids and c["to_step_id"] in step_ids for c in wf["connections"])
    tries = [s for s in proxies if s.get("try_specifications")]
    catch = next(s for s in wf["steps"] if s["step_type"] == "CATCH")
    assert [s["local_id"] for s in tries] == ["Missing Lot"]
    assert {t["catch_id"] for t in tries[0]["try_specifications"]} == {catch["catch_id"]}
    assert next(p for p in tries[0]["input_parameter_specifications"] if p["id"] == "ErrorOnFail")["default_value"] == "true"


def test_quantities_are_exact_and_a_lot_can_be_emptied(run, data, admin):
    admin.post("/v1/material-lots", json={"id": "A3-EXACT", "quantity": 0})
    assert run("ProduceLot", LotID="A3-EXACT", Quantity="0.1")["NewQuantity"] == "0.1"
    assert run("ProduceLot", LotID="A3-EXACT", Quantity="0.7")["NewQuantity"] == "0.8"
    assert admin.get("/v1/material-lots/A3-EXACT").json()["quantity"] == 0.8
    out = run("ConsumeLot", LotID="A3-EXACT", Quantity="0.8")
    assert (out["Success"], out["NewQuantity"], out["Message"]) == ("true", "0", "Consumed 0.8 of lot 'A3-EXACT': now 0")
    with pytest.raises(ValueError, match="cannot consume 0.1 from lot 'A3-EXACT': it has 0"):
        run("ConsumeLot", LotID="A3-EXACT", Quantity="0.1")


def test_an_assembly_given_as_a_json_object_with_real_lists(run, data, admin):
    for lot in ("A3-PART-1", "A3-PART-2"):
        admin.post("/v1/material-lots", json={"id": lot})
    out = run("CreateAssembly", Material=json.dumps({"id": "A3-WHOLE", "assembly_ids": ["A3-PART-1", "A3-PART-2"]}))
    assert out["Success"] == "true", out["Message"]
    assert admin.get("/v1/material-lots/A3-WHOLE").json()["assembled_from_lots"] == ["A3-PART-1", "A3-PART-2"]
