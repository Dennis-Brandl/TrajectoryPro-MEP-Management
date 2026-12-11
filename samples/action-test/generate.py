"""Write the test workflow for the Mission 95 actions as a Mission Designer package.

    python samples/action-test/generate.py

Writes "Mission 95 Action Test(1.0.0).WFmasterX" next to this file. The workflow uses all the
Mission 95 environments. It calls every action on the data of samples/mama-janes (mama-janes.json
and test-lots.json), and leaves that data as it found it, so it can be run again. An action that
is in every environment is called once through each of them. Its last step looks for a lot that
does not exist with ErrorOnFail = true, and a TRY and CATCH handle the failure.

The actions, their oids and the environments come from actions/build.py, so the package matches
the Mission Designer library and the Mission Autopilot bundles in actions/dist.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "actions"))
import build  # noqa: E402

NAME = "Mission 95 Action Test"
DESCRIPTION = ("Calls every Mission 95 action on the Mama Jane's sample data and test lots, the actions of every "
               "environment once through each environment, then shows a failed action handled with TRY and CATCH.")
CATCH_ID = "NotFound"
ASSEMBLY = {"id": "PIZZA-LOT-TEST", "description": "Pizza made by the action test", "status": "available",
            "quantity": "1", "quantity_unit_of_measure": "each", "material_definition_ids": '["PIZZA-SMALL"]',
            "assembly_ids": "LOT-CRUST-THIN-001-A, LOT-PEPPERONI-001-A"}


def prop(name: str) -> dict:
    """An input read from a property, or an output written to one."""
    return {"property": name}


# (step label, action, inputs, outputs). An input is a literal or prop(); an output is a property key.
# Success and Message of every step go to Result.Success and Result.Message.
# A step whose action is in every environment becomes one step for each environment; see expand().
STEPS = [
    ("Get Lot", "GetLotInformation", {"LotID": "LOT-CRUST-THIN-001"}, {"Material": "Lot"}),
    ("Get Sublot", "GetSublotInformation", {"SublotID": "LOT-CRUST-THIN-001-A"}, {"Material": "Sublot"}),
    ("Get Assembly", "GetAssemblyInformation", {"AssemblyID": "PIZZA-LOT-001"}, {"Material": "Assembly"}),
    ("Get Equipment", "GetEquipmentInformation", {"EquipmentID": "Oven"}, {"Equipment": "Oven"}),
    ("Get Person", "GetPersonInformation", {"PersonID": "jane"}, {"Person": "Cook"}),
    # There are no physical assets in the sample: completes with Success = false.
    ("Get Physical Asset", "GetPhysicalAssetInformation", {"PhysicalAssetID": "NO-SUCH-ASSET"},
     {"PhysicalAsset": "Asset"}),
    ("Oven In Use", "SetEquipmentStatus", {"EquipmentID": "Oven", "Status": "in use"}, {}),
    ("Cook Active", "SetPersonStatus", {"PersonID": "jane", "Status": "active"}, {}),
    ("Hold Sausage", "SetMaterialStatus", {"LotID": "LOT-SAUSAGE-001", "Status": "on hold"}, {}),
    ("Consume Crust", "ConsumeSublot", {"SublotID": "LOT-CRUST-THIN-001-A", "Quantity": "1"},
     {"NewQuantity": "Quantity.Value"}),
    ("Return Crust", "ProduceSublot", {"SublotID": "LOT-CRUST-THIN-001-A", "Quantity": "1"},
     {"NewQuantity": "Quantity.Value"}),
    ("Consume Box", "ConsumeLot", {"LotID": "LOT-BOX-001", "Quantity": "1"}, {"NewQuantity": "Quantity.Value"}),
    ("Return Box", "ProduceLot", {"LotID": "LOT-BOX-001", "Quantity": "1"}, {"NewQuantity": "Quantity.Value"}),
    ("Create Assembly", "CreateAssembly", {"Material": json.dumps(ASSEMBLY)}, {}),
    ("Delete Assembly", "DeleteAssembly", {"Material": json.dumps({"id": ASSEMBLY["id"]})}, {}),
    ("Add Topping", "PushToQueue", {"List": prop("Toppings.Value"), "Item": "onions"},
     {"List": "Toppings.Value", "Count": "Remaining.Value"}),
    ("Next Topping", "RemoveFromQueue", {"List": prop("Toppings.Value")},
     {"Item": "NextTopping.Value", "List": "Toppings.Value", "Remaining": "Remaining.Value"}),
    ("Oven Available", "SetEquipmentStatus", {"EquipmentID": "Oven", "Status": "available"}, {}),
    ("Get Material Class", "GetMaterialClass", {"ID": "CRUST"}, {"MaterialClass": "MaterialClass"}),
    ("Get Definition", "GetMaterialDefinition", {"ID": "CRUST-THIN"}, {"MaterialDefinition": "MaterialDefinition"}),
    ("Get Equipment Class", "GetEquipmentClass", {"ID": "PIZZA-OVEN"}, {"EquipmentClass": "EquipmentClass"}),
    ("Get Personnel Class", "GetPersonnelClass", {"ID": "Order Taker"}, {"PersonnelClass": "PersonnelClass"}),
    # There are no physical asset classes in the sample: these two complete with Success = false.
    ("Get Asset Class", "GetPhysicalAssetClass", {"ID": "NO-SUCH-CLASS"}, {"PhysicalAssetClass": "AssetClass"}),
    ("List Asset Classes", "GetListOfPhysicalAssetClasses", {"MatchString": ""},
     {"PhysicalAssetClasses": "List.Value", "Count": "Count.Value"}),
    ("List Material Classes", "GetListOfMaterialClasses", {"MatchString": ""},
     {"MaterialClasses": "List.Value", "Count": "Count.Value"}),
    ("List Crusts", "GetListOfMaterialDefinitions", {"MatchString": "CRUST"},
     {"MaterialDefinitions": "List.Value", "Count": "Count.Value"}),
    ("List Stations", "GetListOfEquipmentClasses", {"MatchString": "station"},
     {"EquipmentClasses": "List.Value", "Count": "Count.Value"}),
    ("List Former", "GetListOfPersonnelClasses", {"MatchString": "Former"},
     {"PersonnelClasses": "List.Value", "Count": "Count.Value"}),
    ("Get Property", "GetProperty", {"ObjectType": "equipment", "ObjectID": "Oven", "PropertyID": "Capacity"},
     {"Property": "Property"}),
    ("Get Location", "GetLocation", {"ID": "FIRST-SHOP-KITCHEN"}, {"Location": "Location"}),
    # The value and the locations set are the ones the sample already has, so nothing changes.
    ("Set Oven Capacity", "SetEquipmentProperty", {"EquipmentID": "Oven", "PropertyID": "Capacity", "Value": "4"}, {}),
    ("Oven In Kitchen", "SetEquipmentLocation", {"EquipmentID": "Oven", "LocationID": "FIRST-SHOP-KITCHEN"}, {}),
    ("Lot In Kitchen", "SetLotLocation", {"LotID": "LOT-BOX-001", "LocationID": "FIRST-SHOP-KITCHEN"}, {}),
    ("Sublot In Kitchen", "SetSublotLocation",
     {"SublotID": "LOT-CRUST-THIN-001-A", "LocationID": "FIRST-SHOP-KITCHEN"}, {}),
    ("Assembly In Kitchen", "SetAssemblyLocation", {"AssemblyID": "PIZZA-LOT-001", "LocationID": "FIRST-SHOP-KITCHEN"}, {}),
    ("Cook At Counter", "SetPersonLocation", {"PersonID": "jane", "LocationID": "FIRST-SHOP-COUNTER"}, {}),
    # Only the equipment of the sample has properties, and there are no physical assets: the rest
    # complete with Success = false.
    ("Set Lot Property", "SetLotProperty", {"LotID": "LOT-BOX-001", "PropertyID": "NoSuchProperty", "Value": "1"}, {}),
    ("Set Sublot Property", "SetSublotProperty",
     {"SublotID": "LOT-CRUST-THIN-001-A", "PropertyID": "NoSuchProperty", "Value": "1"}, {}),
    ("Set Assembly Property", "SetAssemblyProperty",
     {"AssemblyID": "PIZZA-LOT-001", "PropertyID": "NoSuchProperty", "Value": "1"}, {}),
    ("Set Person Property", "SetPersonProperty", {"PersonID": "jane", "PropertyID": "NoSuchProperty", "Value": "1"}, {}),
    ("Set Location Property", "SetLocationProperty",
     {"LocationID": "FIRST-SHOP-KITCHEN", "PropertyID": "NoSuchProperty", "Value": "1"}, {}),
    ("Set Asset Property", "SetPhysicalAssetProperty",
     {"PhysicalAssetID": "NO-SUCH-ASSET", "PropertyID": "NoSuchProperty", "Value": "1"}, {}),
    ("Asset In Kitchen", "SetPhysicalAssetLocation",
     {"PhysicalAssetID": "NO-SUCH-ASSET", "LocationID": "FIRST-SHOP-KITCHEN"}, {}),
    # The sample has no test specifications or test results: these complete with Success = false,
    # and Create Test Result creates nothing, because its test specification does not exist.
    ("Get Test Spec", "GetTestSpecification", {"ID": "NO-SUCH-TEST"}, {"TestSpecification": "TestSpecification"}),
    ("Get Criterion", "GetTestCriterion", {"TestSpecificationID": "NO-SUCH-TEST", "CriterionID": "PASS"},
     {"TestCriterion": "TestCriterion"}),
    ("Get Evaluated Property", "GetEvaluatedProperty",
     {"TestSpecificationID": "NO-SUCH-TEST", "EvaluatedPropertyID": "Temperature"}, {"EvaluatedProperty": "EvaluatedProperty"}),
    ("Set Test Property", "SetTestSpecificationProperty",
     {"TestSpecificationID": "NO-SUCH-TEST", "PropertyID": "Target", "Value": "1"}, {}),
    ("List Test Specs", "GetListOfTestSpecifications", {"MatchString": ""},
     {"TestSpecifications": "List.Value", "Count": "Count.Value"}),
    ("Tests For Oven", "GetListOfTestSpecificationsFor", {"ObjectType": "equipment", "ObjectID": "Oven"},
     {"TestSpecifications": "List.Value", "Count": "Count.Value"}),
    ("Create Test Result", "CreateTestResult",
     {"TestResult": json.dumps({"id": "TEST-RESULT-TEST", "test_specification_id": "NO-SUCH-TEST",
                                "testable_objects": "equipment:Oven"})}, {}),
    ("Record Measurement", "RecordPropertyMeasurement",
     {"TestResultID": "NO-SUCH-RESULT", "MeasurementID": "Temperature", "Value": "290", "UnitOfMeasure": "Cel"}, {}),
    ("Evaluate Result", "SetTestResultEvaluation", {"TestResultID": "NO-SUCH-RESULT", "Result": "pass"}, {}),
    ("Get Test Result", "GetTestResult", {"ID": "NO-SUCH-RESULT"}, {"TestResult": "TestResult"}),
    ("Get Measurement", "GetPropertyMeasurement", {"TestResultID": "NO-SUCH-RESULT", "MeasurementID": "Temperature"},
     {"PropertyMeasurement": "PropertyMeasurement"}),
    ("List Test Results", "GetListOfTestResults", {"MatchString": ""},
     {"TestResults": "List.Value", "Count": "Count.Value"}),
    ("Results For Oven", "GetListOfTestResultsFor", {"ObjectType": "equipment", "ObjectID": "Oven"},
     {"TestResults": "List.Value", "Count": "Count.Value"}),
    # Fails, because ErrorOnFail is true; the TRY sends it to the CATCH, whose RETURN completes the step.
    ("Missing Lot", "GetLotInformation", {"LotID": "NO-SUCH-LOT", "ErrorOnFail": "true"}, {"Material": "Lot"}),
]
TRY_STEP = "Missing Lot"

# Value Properties: name -> Value Type, or a starting value for a plain one.
PROPERTIES = {
    "Lot": "Material", "Sublot": "Material", "Assembly": "Material", "Oven": "Equipment", "Cook": "Person",
    "Asset": "PhysicalAsset",
    "MaterialClass": "MaterialClass", "MaterialDefinition": "MaterialDefinition", "EquipmentClass": "EquipmentClass",
    "PersonnelClass": "PersonnelClass", "AssetClass": "PhysicalAssetClass", "List": "", "Count": "",
    "Property": "Property", "Location": "Location",
    "TestSpecification": "TestSpecification", "TestCriterion": "TestCriterion",
    "EvaluatedProperty": "EvaluatedProperty", "TestResult": "TestResult", "PropertyMeasurement": "PropertyMeasurement",
    "Toppings": "extracheese, mushrooms", "NextTopping": "", "Remaining": "", "Quantity": "",
}


def _oid(*parts: str) -> str:
    return build.number_oid("action-test", *parts)


def _managed(label: str, step_type: str, n: int) -> dict:
    # Columns of seven, top to bottom.
    return {"local_id": label, "oid": _oid("step", label), "version": "1.0.0",
            "last_modified_date": build.TIMESTAMP, "step_type": step_type,
            "position": {"x": 25 + 240 * (n // 7), "y": 55 + 90 * (n % 7)}}


def expand(spec: dict) -> list[tuple]:
    """STEPS as (label, action, inputs, outputs, environment key).

    A run of steps whose actions are in several environments is repeated for each of them, with
    the environment's name added to the labels, so a push to a queue stays next to its remove.
    """
    keys = {a["name"]: [k for k in spec["environments"] if a in build.environment_actions(spec, k)]
            for a in spec["actions"]}
    out, run = [], []

    def flush():
        for key in (keys[run[0][1]] if run else ()):
            short = spec["environments"][key]["name"].removeprefix(spec["library"] + " ")
            out.extend((f"{label} - {short}", action, i, o, key) for label, action, i, o in run)
        run.clear()

    for step in STEPS:
        if len(keys[step[1]]) == 1:
            flush()
            out.append((*step, keys[step[1]][0]))
        else:
            if run and keys[run[0][1]] != keys[step[1]]:
                flush()
            run.append(step)
    flush()
    return out


def workflow(spec: dict, actions: list[dict], environments: dict[str, dict]) -> dict:
    """`environments` are the environments by key, as build._environment makes them."""
    by_name = {a["local_id"]: a for a in actions}
    expanded = expand(spec)
    steps = [_managed("START", "START", 0)]
    for n, (label, action, inputs, outputs, key) in enumerate(expanded, start=1):
        a = by_name[action]
        environment = environments[key]
        unknown = (set(inputs) - {p["id"] for p in a["input_parameter_specifications"]}) | \
                  (set(outputs) - {p["id"] for p in a["output_parameter_specifications"]})
        if unknown:
            raise build.BuildError(f"{label}: {action} has no parameter {sorted(unknown)}")
        ins = []
        for p in a["input_parameter_specifications"]:
            given = inputs.get(p["id"], p["default_value"])
            if isinstance(given, dict):
                ins.append({**p, "default_value": given["property"], "value_type": "property"})
            else:
                entries = [{**e, "value": given} if e["name"] == "Value" else e for e in p["entries"]]
                ins.append({**p, "default_value": given, "entries": entries})
        outs = [{**p, "target": outputs.get(p["id"], f"Result.{p['id']}")} for p in a["output_parameter_specifications"]]
        step = _managed(label, "ACTION PROXY", n)
        position = step.pop("position")
        step.update(
            description=a["description"],
            input_parameter_specifications=ins, output_parameter_specifications=outs,
            action_visibility="opaque",
            action_proxy_config={"action_oid": a["oid"], "environment_oid": environment["oid"],
                                 "action_name": a["local_id"], "environment_name": environment["local_id"]})
        if label == TRY_STEP:
            step["try_specifications"] = [{"mode": mode, "catch_id": CATCH_ID, "release_on_catch": True}
                                          for mode in ("ERROR", "TIMEOUT", "ABORT")]
        step["position"] = position
        steps.append(step)
    steps.append(_managed("END", "END", len(expanded) + 1))

    catch = _managed("CATCH", "CATCH", len(expanded) + 3)
    position = catch.pop("position")
    catch.update(catch_id=CATCH_ID, output_parameter_specifications=[
        {"id": i, "oid": _oid("catch", i), "description": d, "target": f"Caught.{i}"} for i, d in (
            ("Message", "Error message from the failed action (empty if none)"),
            ("Reason", "Failure mode that fired: ERROR, ABORT, or TIMEOUT"),
            ("Step", "Label of the step whose TRY fired"),
            ("StepID", "OID of the step whose TRY fired"))], position=position)
    ret = _managed("RETURN", "RETURN", len(expanded) + 4)
    position = ret.pop("position")
    ret.update(return_config={"command": "COMPLETE"}, position=position)

    main = [s["oid"] for s in steps]
    connections = [{"from_step_id": a, "to_step_id": b} for a, b in zip(main, main[1:])]
    connections.append({"from_step_id": catch["oid"], "to_step_id": ret["oid"]})

    def entries(names, values=None):
        return [{"name": n, "value": (values or {}).get(n, "")} for n in names] + [{"name": "Description", "value": ""}]

    properties = [{"name": name, "oid": _oid("property", name),
                   "entries": entries(spec["value_types"][kind]["entries"]) if kind in spec["value_types"]
                   else entries(["Value"], {"Value": kind})}
                  for name, kind in PROPERTIES.items()]
    properties.append({"name": "Result", "oid": _oid("property", "Result"), "entries": entries(["Success", "Message"])})
    properties.append({"name": "Caught", "oid": _oid("property", "Caught"),
                       "entries": entries(["Message", "Reason", "Step", "StepID"])})
    return {
        "schemaVersion": "5.0", "local_id": NAME, "oid": build.oid("workflow", NAME), "description": DESCRIPTION,
        "version": "1.0.0", "last_modified_date": build.TIMESTAMP, "type_name": "Procedure", "state": "Draft",
        "library_name": spec["library"], "library_oid": build.oid("workflow-library"),
        "steps": steps + [catch, ret], "connections": connections,
        "starting_parameter_specifications": [], "value_property_specifications": properties,
        "viewport": {"x": 0, "y": 0, "zoom": 1}, "environment_specifications": list(environments.values()),
    }


def documents(base_url: str = build.DEFAULT_BASE_URL) -> dict[str, str]:
    """The files of the package, by path."""
    spec = build.load()
    actions = build.action_specifications(spec)
    environments = {}
    for key in spec["environments"]:
        environments[key] = build._environment(spec, key, base_url, actions, spec["action_library"])
        environments[key].update(library_name=spec["library"], library_oid=build.oid("library"))
    # Mission Designer rebuilds the environments from the environments/ file, so the Value Types go there.
    library_environments = [{**e, "value_type_specifications": build.value_type_specifications(spec, key)}
                            for key, e in environments.items()]
    library = {"local_id": spec["library"], "oid": build.oid("library"), "version": spec["version"],
               "last_modified_date": build.TIMESTAMP, "environment_specifications": library_environments}
    action_library = {"local_id": spec["action_library"], "oid": build.oid("action-library"),
                      "version": spec["version"], "last_modified_date": build.TIMESTAMP,
                      "action_specifications": actions}
    master = NAME.replace(" ", "_") + ".WFmaster"
    env_file, act_file = f"environments/{spec['library']}.WFenvir", f"actions/{spec['action_library']}.WFaction"
    return {
        master: build._json(workflow(spec, actions, environments)),
        env_file: build._json(library),
        act_file: build._json(action_library),
        "manifest.json": build._json({
            "packageVersion": "1.0", "workflowName": NAME, "environmentLibraries": [spec["library"]],
            "actionLibraries": [spec["action_library"]], "createdAt": build.TIMESTAMP,
            "files": [{"path": master, "type": "workflow"}, {"path": env_file, "type": "environment"},
                      {"path": act_file, "type": "action"}]}),
    }


def write(out_dir: Path = HERE) -> Path:
    path = out_dir / f"{NAME}(1.0.0).WFmasterX"
    build._zip(path, documents())
    return path


if __name__ == "__main__":
    print(write())
