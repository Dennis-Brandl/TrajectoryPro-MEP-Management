"""
B2MML V7.0 (XML) import and export.

The Business To Manufacturing Markup Language (B2MML) is used courtesy of
MESA International.

How the catalogue maps to B2MML is declared in the rule tables below. The
element order and code lists of each B2MML type come from `b2mml_v7.json`,
which was extracted from the V7.0 schemas, so exports follow the schema's
element sequence.

Attributes that B2MML V7.0 has no element for (for example `status` on a
person) are written as elements in the B2MML extension namespace, after the
standard elements. Other tools can ignore them; this importer reads them back.

Mapping conventions:

* Objects with `parent`/`children` are exported nested (EquipmentChild, ...)
  and flattened again on import.
* Sublots are nested in their lot, and child sublots in their parent sublot.
* Equipment asset mappings are nested in their physical asset.
* Work requests are nested in their work schedule and job orders in their work
  request; work responses in their work performance and job responses in their
  work response. B2MML has no information document for these two models, so
  each work schedule, work performance, job list and job response list (and
  each request, order or response that belongs to none) is a document of its own.
* Import merges: an attribute that is absent from the file is left unchanged
  on an object that already exists.
"""

from __future__ import annotations

import io
import json
import math
import re
import zipfile
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.engine import Connection

from . import repo
from .catalogue import COLLECTIONS, TESTABLE_OBJECT_TYPES, Collection, F
from .repo import ApiError
from .schema import ENUM_TABLES, NODES
from .validation import normalize

NS = "http://www.mesa.org/xml/B2MML"
EXT = "http://www.mesa.org/xml/B2MML-AllExtensions"
ET.register_namespace("", NS)
ET.register_namespace("Extended", EXT)

_SCHEMA = json.loads(Path(__file__).with_name("b2mml_v7.json").read_text(encoding="utf-8"))
ELTYPE: dict[str, dict[str, str]] = {t: dict(els) for t, els in _SCHEMA["types"].items()}
ORDER: dict[str, dict[str, int]] = {t: {n: i for i, (n, _) in enumerate(els)}
                                    for t, els in _SCHEMA["types"].items()}
CODES: dict[str, list[str]] = _SCHEMA["enums"]

MAX_BYTES = 50 * 1024 * 1024

# ---- mapping rules -----------------------------------------------------------
# A rule is an element name (same as ("e", name)) or a tuple:
#   ("e", name, *alternates)  scalar, code or ID(s), by the field's kind
#   ("ext", name)             the same, in the extension namespace
#   ("first", name)           list whose element may occur once: the rest go to the extension namespace
#   ("val", name)             Value element; the unit is the field `<name>_unit_of_measure`
#   ("qty", name)             QuantityValue element; same unit convention
#   ("loc", name)             ResourceLocation; the type is the field `<name>_type`
#   ("spatial",)              SpatialDefinition
#   ("stub", name)            references written as nested objects holding only an ID
#   ("bool", name)            yes/no as an xsd:boolean
#   ("numext", name)          text the schema types as a number: other text goes to the extension namespace
#   ("dur", name)             number + unit as an xsd:duration
#   ("testable", name)        testable objects
#   ("list", name, rules[, fields])   contained items; rules None = same as the container
#   ("idnest", name)          IDs of sibling items, written as nested items
#   SKIP                      handled elsewhere (units, location types, nesting)

SKIP = ("skip",)
Rules = dict[str, Any]

HEAD: Rules = {"id": "ID", "description": "Description"}
SPATIAL: Rules = {"spatial_definition": ("spatial",)}
ASSEMBLY: Rules = {"assembly_type": "AssemblyType", "assembly_relationship": "AssemblyRelationship"}
TESTS: Rules = {"test_specifications": "TestSpecificationID"}
TREE: Rules = {"parent": SKIP, "children": SKIP}
QTY: Rules = {"quantity": ("qty", "Quantity"), "quantity_unit_of_measure": SKIP}


def _loc(field: str, name: str) -> Rules:
    return {field: ("loc", name), f"{field}_type": SKIP}


def _props(name: str, child: str, *maps: str, cls: bool = False, qty: bool = False) -> Rules:
    rules: Rules = {**HEAD, "value": ("val", "Value"), "value_unit_of_measure": SKIP,
                    "children": ("list", child, None)}
    if cls:
        rules["property_type"] = "PropertyType"
    if maps:
        rules["maps_to"] = ("e", *maps)
    if qty:
        rules.update(QTY)
    return {"properties": ("list", name, rules)}


_LOT: Rules = {
    **HEAD, **SPATIAL, **_loc("storage_location", "StorageLocation"), **ASSEMBLY, **QTY, **TESTS,
    "status": "Status", "disposition": "Disposition",
    "assembled_from_lots": ("stub", "AssemblyLot"), "assembled_from_sublots": ("stub", "AssemblySubLot"),
    **_props("MaterialLotProperty", "MaterialLotPropertyChild", "MaterialDefinitionPropertyID"),
}


def _spec(kind: str, loc_field: str, loc_name: str, *refs: tuple[str, str], use: str, maps: tuple[str, ...]) -> Rules:
    return {
        **HEAD, **SPATIAL, **_loc(loc_field, loc_name), **QTY, **TESTS,
        **{field: name for field, name in refs},
        **_props(f"{kind}SpecificationProperty", f"{kind}SpecificationPropertyChild", *maps, qty=True),
        **use_rule(use),
    }


def use_rule(pair: str) -> Rules:
    field, name = pair.split(":")
    return {field: name}


_SEG_FIELDS: tuple[F, ...] = next(f for f in COLLECTIONS["operations-definitions"].fields
                                  if f.name == "segments").fields
_DEP_FIELDS: tuple[F, ...] = next(f for f in COLLECTIONS["operations-definitions"].fields
                                  if f.name == "segment_dependencies").fields
# A segment carries the dependencies that start from it while it is being mapped.
SEG_FIELDS = _SEG_FIELDS + (F("_deps", "list", fields=_DEP_FIELDS),)

SEG_RULES: Rules = {
    **HEAD,
    "duration": ("dur", "Duration"), "duration_unit_of_measure": SKIP,
    "operations_type": "OperationsType", "definition_type": "DefinitionType",
    "defined_by": "OperationsSegmentPatternID", "process_segment": "ProcessSegmentID",
    "bill_of_material": "BillOfMaterialsID", "bill_of_resources": "BillOfResourcesID",
    "operations_material_bills": "OperationsMaterialBillID",
    "children": ("idnest", "OperationsSegmentChild"),
    "parameter_specifications": ("list", "ParameterSpecification", {
        **HEAD, "value": ("val", "Value"), "value_unit_of_measure": SKIP,
        "children": ("list", "ParameterChild", None)}),
    "personnel_specifications": ("list", "PersonnelSpecification", _spec(
        "Personnel", "operational_location", "OperationalLocation",
        ("personnel_class", "PersonnelClassID"), ("person", "PersonID"),
        use="personnel_use:PersonnelUse", maps=("PersonnelClassPropertyID", "PersonPropertyID"))),
    "equipment_specifications": ("list", "EquipmentSpecification", _spec(
        "Equipment", "operational_location", "OperationalLocation",
        ("equipment_class", "EquipmentClassID"), ("equipment", "EquipmentID"),
        use="equipment_use:EquipmentUse", maps=("EquipmentClassPropertyID", "EquipmentPropertyID"))),
    "physical_asset_specifications": ("list", "PhysicalAssetSpecification", _spec(
        "PhysicalAsset", "physical_location", "PhysicalLocation",
        ("physical_asset_class", "PhysicalAssetClassID"), ("physical_asset", "PhysicalAssetID"),
        use="physical_asset_use:PhysicalAssetUse", maps=("PhysicalAssetClassPropertyID", "PhysicalAssetPropertyID"))),
    "material_specifications": ("list", "MaterialSpecification", {
        **_spec("Material", "storage_location", "StorageLocation",
                ("material_class", "MaterialClassID"), ("material_definition", "MaterialDefinitionID"),
                ("material_lot", "MaterialLotID"), ("material_sublot", "MaterialSubLotID"),
                use="material_use:MaterialUse",
                maps=("MaterialDefinitionPropertyID", "MaterialClassPropertyID", "MaterialLotPropertyID")),
        **ASSEMBLY, "assembled_from": ("idnest", "AssemblySpecification")}),
    "_deps": ("list", "SegmentDependency", {
        **HEAD, "from_segment": SKIP, "to_segment": "SegmentID", "dependency_type": "Dependency",
        "dependency_factor": ("val", "DependencyFactor"), "dependency_factor_unit_of_measure": SKIP}),
}

def _values(child: str) -> Rules:
    return {**HEAD, "value": ("val", "Value"), "value_unit_of_measure": SKIP, "children": ("list", child, None)}


def _resource_rules(role: str) -> Rules:
    """Personnel, equipment, physical asset and material requirements (role "Requirement") or actuals ("Actual")."""
    out: Rules = {}
    for res, kind, loc, refs, maps in (
        ("personnel", "Personnel", ("operational_location", "OperationalLocation"),
         {"personnel_classes": "PersonnelClassID", "persons": "PersonID"},
         ("PersonnelClassPropertyID", "PersonPropertyID")),
        ("equipment", "Equipment", ("operational_location", "OperationalLocation"),
         {"equipment_classes": "EquipmentClassID", "equipment": "EquipmentID"},
         ("EquipmentClassPropertyID", "EquipmentPropertyID")),
        ("physical_asset", "PhysicalAsset", ("physical_location", "PhysicalLocation"),
         {"physical_asset_classes": "PhysicalAssetClassID", "physical_assets": "PhysicalAssetID"},
         ("PhysicalAssetClassPropertyID", "PhysicalAssetPropertyID")),
        ("material", "Material", ("storage_location", "StorageLocation"),
         {"material_classes": "MaterialClassID", "material_definitions": "MaterialDefinitionID",
          "material_lots": "MaterialLotID", "material_sublots": "MaterialSubLotID"},
         ("MaterialDefinitionPropertyID", "MaterialClassPropertyID", "MaterialLotPropertyID")),
    ):
        rules: Rules = {
            **HEAD, **SPATIAL, **_loc(*loc), **QTY, **refs, f"{res}_use": f"{kind}Use",
            **_props(f"{kind}{role}Property", f"{kind}{role}PropertyChild", *maps, qty=True),
        }
        if res == "material":
            rules.update(ASSEMBLY, assembled_from=("idnest", f"Assembly{role}"))
        else:
            rules["children"] = ("idnest", f"{kind}{role}Child")
        if role == "Requirement":
            rules.update(TESTS)
            if res in ("equipment", "physical_asset"):
                rules["equipment_level"] = "EquipmentLevel"
        else:
            rules["test_results"] = ("stub", "TestResult")
        out[f"{res}_{role.lower()}s"] = ("list", f"{kind}{role}", rules)
    return out


_WORK_TIMES: Rules = {"work_type": "WorkType", "start_time": "StartTime", "end_time": "EndTime"}

# collection -> (element name, rules, element that nests child objects, field set on a nested child)
TOP: dict[str, tuple[str, Rules, str | None, str | None]] = {
    "operational-location-classes": ("OperationalLocationClass", {
        **HEAD, **TREE, "base_classes": "OperationalLocationClassBaseID",
        **_props("OperationalLocationClassProperty", "OperationalLocationClassPropertyChild", cls=True),
    }, "OperationalLocationClassChild", "parent"),
    "operational-locations": ("OperationalLocation", {
        **HEAD, **TREE, **SPATIAL, "operational_location_classes": ("first", "OperationalClassID"),
        **_props("OperationalLocationProperty", "OperationalLocationPropertyChild", "OperationalClassPropertyID"),
    }, "OperationalLocationChild", "parent"),
    "personnel-classes": ("PersonnelClass", {
        **HEAD, **TESTS, "base_classes": "PersonnelClassBaseID",
        **_props("PersonnelClassProperty", "PersonnelClassPropertyChild", cls=True),
    }, None, None),
    "persons": ("Person", {
        **HEAD, **SPATIAL, **TESTS, **_loc("operational_location", "OperationalLocation"),
        "name": "PersonName", "status": ("ext", "Status"), "personnel_classes": "PersonnelClassID",
        **_props("PersonProperty", "PersonPropertyChild", "PersonnelClassPropertyID"),
    }, None, None),
    "equipment-classes": ("EquipmentClass", {
        **HEAD, **TREE, **TESTS, "equipment_level": "EquipmentLevel", "base_classes": "EquipmentClassBaseID",
        **_props("EquipmentClassProperty", "EquipmentClassPropertyChild", cls=True),
    }, "EquipmentClassChild", "parent"),
    "equipment": ("Equipment", {
        **HEAD, **TREE, **SPATIAL, **TESTS, **_loc("operational_location", "OperationalLocation"),
        "equipment_level": "EquipmentLevel", "status": ("ext", "Status"),
        "equipment_classes": "EquipmentClassID", "physical_asset": "PhysicalAssetID",
        **_props("EquipmentProperty", "EquipmentPropertyChild", "EquipmentClassPropertyID"),
    }, "EquipmentChild", "parent"),
    "physical-asset-classes": ("PhysicalAssetClass", {
        **HEAD, **TREE, **TESTS, "manufacturer": "Manufacturer", "base_classes": "PhysicalAssetClassBaseID",
        **_props("PhysicalAssetClassProperty", "PhysicalAssetClassPropertyChild", cls=True),
    }, "PhysicalAssetClassChild", "parent"),
    "physical-assets": ("PhysicalAsset", {
        **HEAD, **TREE, **SPATIAL, **TESTS, **_loc("physical_location", "PhysicalLocation"),
        "fixed_asset_id": "FixedAssetID", "vendor_id": "VendorID", "status": ("ext", "Status"),
        "physical_asset_classes": "PhysicalAssetClassID",
        **_props("PhysicalAssetProperty", "PhysicalAssetPropertyChild", "PhysicalAssetClassPropertyID"),
    }, "PhysicalAssetChild", "parent"),
    "material-classes": ("MaterialClass", {
        **HEAD, **ASSEMBLY, **TESTS, "base_classes": "MaterialClassBaseID",
        "assembled_from": ("stub", "AssemblyClass"),
        **_props("MaterialClassProperty", "MaterialClassPropertyChild", cls=True),
    }, None, None),
    "material-definitions": ("MaterialDefinition", {
        **HEAD, **SPATIAL, **ASSEMBLY, **TESTS, "material_classes": "MaterialClassID",
        "assembled_from": ("stub", "AssemblyDefinition"),
        **_props("MaterialDefinitionProperty", "MaterialDefinitionPropertyChild", cls=True),
    }, None, None),
    "material-lots": ("MaterialLot", {**_LOT, "material_definition": "MaterialDefinitionID"}, None, None),
    "material-sublots": ("MaterialSubLot", {**_LOT, "material_lot": "MaterialLotID", "parent_sublot": SKIP},
                         "MaterialSubLotChild", "parent_sublot"),
    "test-specifications": ("TestSpecification", {
        **HEAD, **TREE, "version": "Version",
        "effective_start_date": "EffectiveStartDate", "effective_end_date": "EffectiveEndDate",
        "published_date": "PublishedEndDate",          # the V7.0 schema's name for this element
        "test_sample_size": ("val", "TestSampleSize"), "test_sample_size_unit_of_measure": SKIP,
        "physical_sample_required": ("bool", "PhysicalSampleRequired"),
        "recurrence_quantity": ("val", "RecurrenceQuantity"), "recurrence_quantity_unit_of_measure": SKIP,
        "recurrence_time_interval": "RecurrenceTimeInterval",
        "testable_objects": ("testable", "TestableObjectID"),
        "properties": ("list", "TestSpecificationProperty", {
            **HEAD, "value": ("val", "Value"), "value_unit_of_measure": SKIP,
            "children": ("list", "TestSpecificationPropertyChild", None)}),
        "criteria": ("list", "TestSpecificationCriteria", {
            **HEAD, "sequence": "Sequence", "expression": "Expression", "result": "Result"}),
        "evaluated_properties": ("list", "EvaluatedProperty", {
            **HEAD, "property_id": "TestableObjectPropertyID", "work_definition": "WorkDefinitionID",
            "test_specification_property": ("ext", "TestSpecificationPropertyID")}),
    }, "TestSpecificationChild", "parent"),
    "test-results": ("TestResult", {
        **HEAD, **TREE, "test_specification": ("ext", "TestSpecificationID"),
        "evaluation_date": "EvaluationDate", "evaluated_criterion_result": "EvaluatedCriterionResult",
        "expiration": "Expiration", "testable_objects": ("testable", "TestableObjectID"),
        "operations_test_requirement": "OperationsTestRequirementID",
        "property_measurements": ("list", "PropertyMeasurement", {
            **HEAD, "measurement_date": "MeasurementDate", "value": ("val", "Value"),
            "value_unit_of_measure": SKIP, "expiration": "Expiration",
            "evaluated_property": ("ext", "EvaluatedPropertyID"),
            "property_id": "TestableObjectPropertyID", "work_definition": "WorkDefinitionID"}),
    }, "TestResultChild", "parent"),
    "operations-material-bills": ("OperationsMaterialBill", {
        **HEAD, "use_type": "UseType", "bill_of_material": "BillOfMaterialsID",
        "items": ("list", "OperationsMaterialBillItem", {
            **HEAD, **ASSEMBLY, **QTY, "use_type": "UseType",
            "material_classes": ("ext", "MaterialClassID"),
            "material_definitions": ("ext", "MaterialDefinitionID"),
            "material_specification": "MaterialSpecificationID",
            "assembled_from": ("list", "AssemblyBillOfMaterialItem", None)}),
    }, None, None),
    "operations-definitions": ("OperationsDefinition", {
        **HEAD, "version": "Version", "operations_type": "OperationsType", "definition_type": "DefinitionType",
        "defined_by": "OperationsDefinitionPatternID", "published_date": "PublishedDate",
        "effective_start_date": "EffectiveStartDate", "effective_end_date": "EffectiveEndDate",
        "bill_of_material": "BillOfMaterialsID", "bill_of_resources": "BillOfResourcesID",
        "operations_material_bills": "OperationsMaterialBillID", "workflow_ids": ("ext", "WorkflowID"),
        "produces": SKIP,
        "segments": ("list", "OperationsSegment", SEG_RULES, SEG_FIELDS), "segment_dependencies": SKIP,
    }, None, None),
    "work-schedules": ("WorkSchedule", {
        **HEAD, **TREE, **_WORK_TIMES, "published_date": "PublishedDate", "schedule_state": "ScheduleState",
        "workflow_id": ("ext", "WorkflowID"), "work_requests": SKIP,
    }, "WorkScheduleChild", "parent"),
    "work-requests": ("WorkRequest", {
        **HEAD, **TREE, **_WORK_TIMES, "work_schedule": SKIP, "priority": ("numext", "Priority"),
        "request_state": "RequestState", "workflow_id": ("ext", "WorkflowID"),
        "operations_requests": ("first", "OperationsRequestID"),
        "segment_requirements": ("first", "SegmentRequirementID"), "job_orders": SKIP,
    }, "WorkRequestChild", "parent"),
    "job-orders": ("JobOrder", {
        **HEAD, **_WORK_TIMES, "work_request": SKIP, "published_date": "PublishedDate",
        "work_master": "WorkMasterID", "work_master_version": "WorkMasterVersion",
        "workflow_id": ("ext", "WorkflowID"), "priority": ("numext", "Priority"),
        "command": "Command", "command_rule": "CommandRule", "dispatch_status": "DispatchStatus",
        "segment_requirements": "SegmentRequirementID",
        "job_order_parameters": ("list", "JobOrderParameter", _values("ParameterChild")),
        **_resource_rules("Requirement"), "job_responses": SKIP,
    }, None, None),
    "job-lists": ("JobList", {
        **HEAD, **_WORK_TIMES, "published_date": "PublishedDate", "job_orders": ("stub", "JobOrder"),
    }, None, None),
    "work-performances": ("WorkPerformance", {
        **HEAD, **TREE, **_WORK_TIMES, "published_date": "PublishedDate", "work_state": "WorkState",
        "work_schedule": "WorkScheduleID", "workflow_id": ("ext", "WorkflowID"), "work_responses": SKIP,
    }, "WorkPerformanceChild", "parent"),
    "work-responses": ("WorkResponse", {
        **HEAD, **TREE, **_WORK_TIMES, "work_performance": SKIP, "response_state": "ResponseState",
        "work_request": "WorkRequestID", "workflow_id": ("ext", "WorkflowID"), "job_responses": SKIP,
    }, "WorkResponseChild", "parent"),
    "job-responses": ("JobResponse", {
        **HEAD, **_WORK_TIMES, "work_response": SKIP, "job_order": "JobOrderID",
        "published_date": "PublishedDate", "job_state": "JobState", "work_master": "WorkMasterID",
        "workflow_id": ("ext", "WorkflowID"),
        "job_response_data": ("list", "JobResponseData", _values("SegmentDataChild")),
        **_resource_rules("Actual"),
    }, None, None),
    "job-response-lists": ("JobResponseList", {
        **HEAD, **_WORK_TIMES, "version": "Version", "job_responses": ("stub", "JobResponse"),
    }, None, None),
}

# Objects of another collection written inside an object: collection -> ((element, collection, field), ...).
# The field is the attribute of the nested object that names the object it is in.
NEST: dict[str, tuple[tuple[str, str, str], ...]] = {
    "work-schedules": (("WorkRequest", "work-requests", "work_schedule"),),
    "work-requests": (("JobOrder", "job-orders", "work_request"),),
    "work-performances": (("WorkResponse", "work-responses", "work_performance"),),
    "work-responses": (("JobResponse", "job-responses", "work_response"),),
}
CONTAINER_FIELD = {cname: field for nests in NEST.values() for _, cname, field in nests}

MAPPING_RULES: Rules = {
    "id": ("ext", "ID"), "description": ("ext", "Description"), "equipment": "EquipmentID",
    "physical_asset": "PhysicalAssetID", "start_time": "StartTime", "end_time": "EndTime",
}
MAPPINGS = COLLECTIONS["equipment-asset-mappings"]

# model area -> (information element, collections written at its top level).
# No information element: B2MML has none, and each top-level object is a document of its own.
DOCUMENTS: dict[str, tuple[str | None, tuple[str, ...]]] = {
    "operational-location": ("OperationalLocationInformation",
                             ("operational-location-classes", "operational-locations")),
    "personnel": ("PersonnelInformation", ("personnel-classes", "persons")),
    "role-based-equipment": ("EquipmentInformation", ("equipment-classes", "equipment")),
    "physical-asset": ("PhysicalAssetInformation", ("physical-asset-classes", "physical-assets")),
    "material": ("MaterialInformation", ("material-classes", "material-definitions", "material-lots")),
    "operations-test": ("OperationsTestInformation", ("test-specifications", "test-results")),
    "operations-definition": ("OperationsDefinitionInformation",
                              ("operations-material-bills", "operations-definitions")),
    "work-schedule": (None, ("work-schedules", "work-requests", "job-orders", "job-lists")),
    "work-performance": (None, ("work-performances", "work-responses", "job-responses", "job-response-lists")),
}
TAGS = {tag: name for name, (tag, *_rest) in TOP.items()}
LOCATION_FIELDS = {"operational_location", "physical_location", "storage_location"}
ALIASES = {"consumed": "material consumed", "produced": "material produced",
           "operationallocationid": "operational location"}
DURATION_UNITS = {"s": "S", "sec": "S", "second": "S", "seconds": "S", "min": "M", "minute": "M", "minutes": "M",
                  "h": "H", "hr": "H", "hour": "H", "hours": "H", "d": "D", "day": "D", "days": "D"}


def _rule(rules: Rules, name: str) -> tuple:
    rule = rules[name]
    return ("e", rule) if isinstance(rule, str) else rule


def _check_rules(btype: str, fields: tuple[F, ...], rules: Rules) -> None:
    """Fail at import time if a field has no rule or a rule names an element the schema lacks."""
    for f in fields:
        if f.name not in rules:
            raise RuntimeError(f"b2mml: no rule for {btype}.{f.name}")
        rule = _rule(rules, f.name)
        if rule[0] in ("skip", "ext", "spatial"):
            continue
        for name in rule[1:2] if rule[0] != "e" else rule[1:]:
            if name not in ELTYPE[btype]:
                raise RuntimeError(f"b2mml: {btype} has no element {name}")
        if rule[0] == "list" and rule[2] is not None:
            _check_rules(ELTYPE[btype][rule[1]], rule[3] if len(rule) > 3 else f.fields, rule[2])


for _name, (_tag, _rules, _child, _pf) in TOP.items():
    _check_rules(_tag + "Type", COLLECTIONS[_name].fields, _rules)
_check_rules("EquipmentAssetMappingType", MAPPINGS.fields, MAPPING_RULES)


# ---- helpers -----------------------------------------------------------------

def _norm(s: Any) -> str:
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


def _text(v: Any) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def _el(tag: str, text: Any = None, ns: str = NS, **attrib: str) -> ET.Element:
    e = ET.Element(f"{{{ns}}}{tag}", attrib)
    if text is not None:
        e.text = _text(text)
    return e


def _local(el: ET.Element) -> str:
    return el.tag.rsplit("}", 1)[-1]


def _is_ext(el: ET.Element) -> bool:
    return el.tag.startswith("{" + EXT + "}")


def _kids(el: ET.Element, name: str, ext: bool = False) -> list[ET.Element]:
    return [c for c in el if _local(c) == name and _is_ext(c) == ext]


def _txt(el: ET.Element | None) -> str | None:
    return ((el.text or "").strip() or None) if el is not None else None


def _child_txt(el: ET.Element, name: str) -> str | None:
    found = _kids(el, name)
    return _txt(found[0]) if found else None


def _code(tag: str, etype: str | None, value: Any, ns: str = NS) -> ET.Element:
    """A code element: the schema's spelling of the value, or Other with the value as OtherValue."""
    codes = CODES.get(etype or "")
    if not codes:
        return _el(tag, value, ns)
    hit = next((c for c in codes if _norm(c) == _norm(value)), None)
    return _el(tag, hit, ns) if hit else _el(tag, "Other", ns, OtherValue=str(value))


def _uncode(el: ET.Element | None) -> str | None:
    text = _txt(el)
    if el is not None and text == "Other":
        return el.get("OtherValue") or "other"
    return text


def _enum_value(f: F, raw: str | None) -> str | None:
    if raw is None:
        return None
    key = _norm(ALIASES.get(_norm(raw), raw))
    hit = next((v for v in f.values if _norm(v) == key), None)
    if hit is None and raw == "other":
        return None
    return hit or raw          # an unknown value is reported by validation


def _iso_duration(value: Any, unit: Any) -> str | None:
    """The duration as an xsd:duration, which allows a fraction on the seconds only and takes
    its sign in front: 1.5 h is PT1H30M and -2 min is -PT2M."""
    letter = DURATION_UNITS.get(str(unit or "").strip().lower())
    if letter is None or value is None or isinstance(value, bool):
        return None
    try:
        n = Decimal(str(value))
    except ArithmeticError:
        return None
    if not n.is_finite():
        return None
    sign, n = ("-" if n < 0 else ""), abs(n)
    if n == n.to_integral_value():
        whole = format(n.to_integral_value(), "f")
        return f"{sign}P{whole}D" if letter == "D" else f"{sign}PT{whole}{letter}"
    seconds = n * {"D": 86400, "H": 3600, "M": 60, "S": 1}[letter]
    days, seconds = (divmod(seconds, 86400) if letter == "D" else (Decimal(0), seconds))
    hours, seconds = divmod(seconds, 3600)
    minutes, seconds = divmod(seconds, 60)
    secs = format(seconds.normalize(), "f")
    time = "".join(f"{format(v, 'f')}{u}" for v, u in ((hours, "H"), (minutes, "M")) if v) + (f"{secs}S" if seconds else "")
    return f"{sign}P" + (f"{format(days, 'f')}D" if days else "") + (f"T{time}" if time else "")


def _parse_duration(text: str) -> tuple[Any, str | None]:
    m = re.fullmatch(r"P(?:(\d+(?:\.\d+)?)D)?(?:T(?:(\d+(?:\.\d+)?)H)?(?:(\d+(?:\.\d+)?)M)?(?:(\d+(?:\.\d+)?)S)?)?",
                     text.strip())
    if not m or not any(m.groups()):
        return None, None
    parts = [(float(g), u, k) for g, u, k in zip(m.groups(), ("d", "h", "min", "s"), (86400, 3600, 60, 1)) if g]
    if len(parts) == 1:
        return parts[0][0], parts[0][1]
    return sum(n * k for n, _, k in parts), "s"


# ---- export ------------------------------------------------------------------

def _value(tag: str, v: Any, unit: Any, qty: bool = False) -> ET.Element | None:
    if v is None and not unit:
        return None
    e, dtype = _el(tag), None
    if isinstance(v, bool):
        dtype = _el("DataType", "boolean")
    elif isinstance(v, int):
        dtype = _el("DataType", "integer")
    elif isinstance(v, (float, Decimal)):
        dtype = _el("DataType", "double")
    elif isinstance(v, str):
        dtype = _el("DataType", "string")
    elif v is not None:
        v, dtype = json.dumps(v), _el("DataType", "Other", OtherValue="json")
    e.append(_el("QuantityString" if qty else "ValueString", "" if v is None else v))
    if dtype is not None and not qty:
        e.append(dtype)
    if unit:
        e.append(_el("UnitOfMeasure", unit))
    return e


def _build(tag: str, btype: str, fields: tuple[F, ...], rules: Rules, doc: dict, extra: list[ET.Element] = (),
           sibs: dict[str, dict] | None = None, path: frozenset = frozenset()) -> ET.Element:
    std: list[ET.Element] = list(extra)
    exts: list[ET.Element] = []
    types = ELTYPE[btype]
    for f in fields:
        rule = _rule(rules, f.name)
        kind, v = rule[0], doc.get(f.name)
        name = rule[1] if len(rule) > 1 else ""
        if kind in ("e", "ext", "first"):
            vals = v if isinstance(v, list) else [] if v is None else [v]
            ns = EXT if kind == "ext" else NS
            made = [_code(name, types.get(name) if ns == NS else None, x, ns) if f.kind in ("enum", "lookup")
                    else _el(name, x, ns) for x in vals]
            if kind == "ext":
                exts += made
            elif kind == "first":
                std += made[:1]
                exts += [_el(name, x, EXT) for x in vals[1:]]
            else:
                std += made
        elif kind == "numext":
            if v is not None:
                numeric = re.fullmatch(r"[+-]?(\d+\.?\d*|\.\d+)", str(v).strip()) is not None
                (std if numeric else exts).append(_el(name, v, NS if numeric else EXT))
        elif kind == "testable":
            # B2MML holds one untyped ID; the full typed list goes in the extension namespace.
            if v:
                std.append(_el(name, v[0]["object_id"]))
            for t in v or []:
                e = _el("TestableObject", ns=EXT)
                e.append(_el("ObjectType", t["object_type"], EXT))
                e.append(_el("ObjectID", t["object_id"], EXT))
                exts.append(e)
        elif kind in ("val", "qty"):
            e = _value(name, v, doc.get(f"{f.name}_unit_of_measure"), kind == "qty")
            if e is not None:
                std.append(e)
        elif kind == "loc":
            ltype = doc.get(f"{f.name}_type")
            if v or ltype:
                e = _el(name)
                e.append(_el("Location", v or ""))
                e.append(_code("LocationType", "ResourceLocationTypeType", ltype) if ltype
                         else _el("LocationType", "Other"))
                std.append(e)
        elif kind == "spatial":
            if v:
                e = _el("SpatialDefinition")
                e.append(_el("Value", v.get("value") or ""))
                e.append(_code("Format", "SpatialDefinitionFormatType", v["format"]) if v.get("format")
                         else _el("Format", "Other"))
                if v.get("srid"):
                    e.append(_el("SRID", v["srid"]))
                if v.get("srid_authority"):
                    e.append(_el("SRIDAuthority", v["srid_authority"]))
                std.append(e)
        elif kind == "stub":
            for x in v or []:
                e = _el(name)
                e.append(_el("ID", x))
                std.append(e)
        elif kind == "bool":
            if v:
                std.append(_el(name, "true" if v == "yes" else "false"))
        elif kind == "dur":
            unit = doc.get(f"{f.name}_unit_of_measure")
            iso = _iso_duration(v, unit)
            if iso:
                std.append(_el(name, iso))
            if v is not None:
                exts.append(_el(name, v, EXT))
            if unit:
                exts.append(_el(f"{name}UnitOfMeasure", unit, EXT))
        elif kind == "list":
            irules = rule[2] or rules
            ifields = rule[3] if len(rule) > 3 else (f.fields or fields)
            items = v or []
            nest = next((n for n in irules if _rule(irules, n)[0] == "idnest"), None)
            by = {i["id"]: i for i in items} if nest else None
            nested = {c for i in items for c in i.get(nest) or [] if c in by and c != i["id"]} if nest else set()
            tops = [i for i in items if i["id"] not in nested]
            if nest:
                # Items whose nesting forms a cycle are nested in each other and reached from no
                # top item: write the first of each cycle at the top, so that none is left out.
                reached: set = set()

                def reach(i: dict) -> None:
                    if i["id"] not in reached:
                        reached.add(i["id"])
                        for c in i.get(nest) or []:
                            if c in by:
                                reach(by[c])

                for i in tops:
                    reach(i)
                for i in items:
                    if i["id"] not in reached:
                        tops.append(i)
                        reach(i)
            std += [_build(name, types[name], ifields, irules, i, sibs=by) for i in tops]
        elif kind == "idnest":
            here = path | {doc.get("id")}
            std += [_build(name, btype, fields, rules, sibs[c], sibs=sibs, path=here)
                    for c in v or [] if sibs and c in sibs and c not in here]
    order = ORDER[btype]
    std.sort(key=lambda e: order[_local(e)])
    el = _el(tag)
    el.extend(std)
    el.extend(exts)
    return el


def _all(conn: Connection, name: str) -> list[dict]:
    coll, out = COLLECTIONS[name], []
    while True:
        page = repo.list_objects(conn, coll, {"limit": "1000", "offset": str(len(out))})
        out += page["items"]
        if len(out) >= page["total"] or not page["items"]:
            return out


def _export_collection(conn: Connection, name: str) -> list[ET.Element]:
    tag, rules, child, parent_field = TOP[name]
    cache: dict[str, dict[str, dict]] = {}

    def docs_of(n: str) -> dict[str, dict]:
        if n not in cache:
            cache[n] = {d["id"]: d for d in _all(conn, n)}
        return cache[n]

    by = docs_of(name)
    docs = list(by.values())

    sublots: dict[str, list[dict]] = {}
    mappings: dict[str, list[dict]] = {}
    if name == "material-lots":
        for s in _all(conn, "material-sublots"):
            sublots.setdefault(s["material_lot"], []).append(s)
    if name == "physical-assets":
        for m in _all(conn, MAPPINGS.name):
            mappings.setdefault(m["physical_asset"], []).append(m)
    if name == "operations-definitions":
        for d in docs:
            d["segments"] = [{**s, "_deps": [x for x in d["segment_dependencies"] if x["from_segment"] == s["id"]]}
                             for s in d["segments"]]

    def sublot(s: dict, tag_: str, siblings: list[dict]) -> ET.Element:
        srules = TOP["material-sublots"][1]
        kids = [sublot(c, "MaterialSubLotChild", siblings) for c in siblings if c["parent_sublot"] == s["id"]]
        return _build(tag_, "MaterialSubLotType", COLLECTIONS["material-sublots"].fields, srules, s, kids)

    def one(n: str, d: dict, tag_: str) -> ET.Element:
        ntag, nrules, nchild, nparent = TOP[n]
        extra: list[ET.Element] = []
        if nparent == "parent":
            extra += [one(n, docs_of(n)[c], nchild) for c in d.get("children") or [] if c in docs_of(n)]
        own = sublots.get(d["id"], []) if n == "material-lots" else []
        ids = {s["id"] for s in own}
        extra += [sublot(s, "MaterialSubLot", own) for s in own if s["parent_sublot"] not in ids]
        if n == "physical-assets":
            extra += [_build("EquipmentAssetMapping", "EquipmentAssetMappingType", MAPPINGS.fields, MAPPING_RULES, m)
                      for m in mappings.get(d["id"], [])]
        for el_name, cname, field in NEST.get(n, ()):
            inside = {m["id"]: m for m in docs_of(cname).values() if m.get(field) == d["id"]}
            # A member whose parent is also a member is written inside that parent.
            extra += [one(cname, m, el_name) for m in inside.values()
                      if TOP[cname][3] != "parent" or m.get("parent") not in inside]
        return _build(tag_, ntag + "Type", COLLECTIONS[n].fields, nrules, d, extra)

    held = CONTAINER_FIELD.get(name)          # written inside the object this attribute names
    roots = [d for d in docs
             if (parent_field != "parent" or d.get("parent") not in by) and not (held and d.get(held))]
    return [one(name, d, tag) for d in roots]


def _xml(root: ET.Element) -> bytes:
    ET.indent(root)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def export_files(conn: Connection, area: str) -> list[tuple[str, bytes]]:
    """The B2MML documents of a model area as (file name, XML). An area with an information
    document is one file, `<area>.xml`; otherwise one file per top-level object, in a folder."""
    if area not in DOCUMENTS:
        raise ApiError(404, "not_found", f"No B2MML document '{area}'; use one of {', '.join(DOCUMENTS)}")
    info, names = DOCUMENTS[area]
    if info is not None:
        return [(f"{area}.xml", export_area(conn, area))]
    files: list[tuple[str, bytes]] = []
    for name in names:
        for el in _export_collection(conn, name):
            oid = re.sub(r"[^A-Za-z0-9._-]", "_", _child_txt(el, "ID") or "")
            files.append((f"{area}/{_local(el)}-{oid}-{len(files) + 1}.xml", _xml(el)))
    return files


def export_area(conn: Connection, area: str) -> bytes:
    """One B2MML document holding every object of a model area that has an information document."""
    info, names = DOCUMENTS.get(area, (None, ()))
    if info is None:
        raise ApiError(404, "not_found", f"No single B2MML document for '{area}'")
    now = datetime.now(timezone.utc).replace(microsecond=0)
    kids = [_el("ID", f"Mission95-{area}-{now:%Y%m%dT%H%M%SZ}"), _el("PublishedDate", now.isoformat())]
    for name in names:
        kids += _export_collection(conn, name)
    order = ORDER[info + "Type"]
    kids.sort(key=lambda e: order[_local(e)])
    root = _el(info)
    root.extend(kids)
    return _xml(root)


def export_zip(conn: Connection, areas: list[str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for area in areas:
            for name, data in export_files(conn, area):
                z.writestr(name, data)
    return buf.getvalue()


# ---- import: XML -> documents ------------------------------------------------

class _Ctx:
    def __init__(self) -> None:
        self.objects: list[tuple[str, dict]] = []
        self.mappings: list[dict] = []
        self.warnings: Counter[str] = Counter()

    def warn(self, message: str) -> None:
        self.warnings[message] += 1


def _unvalue(el: ET.Element, qty: bool) -> tuple[Any, str | None]:
    s = _child_txt(el, "QuantityString" if qty else "ValueString")
    unit = _child_txt(el, "UnitOfMeasure")
    dtypes = _kids(el, "DataType")
    dtype = (_txt(dtypes[0]) or "") if dtypes else ""
    if qty or s is None:
        return s, unit
    try:
        if dtype == "Other" and dtypes[0].get("OtherValue") == "json":
            return json.loads(s), unit
        if dtype.lower() == "boolean":
            return s.lower() in ("true", "1"), unit
        if dtype.lower() in ("integer", "int", "long", "short", "byte", "positiveinteger", "negativeinteger",
                             "nonnegativeinteger", "nonpositiveinteger", "unsignedint", "unsignedlong",
                             "unsignedshort", "unsignedbyte"):
            return int(s), unit
        if dtype.lower() in ("decimal", "float", "double", "numeric", "amount", "measure", "quantity"):
            n = float(s)
            if not math.isfinite(n):          # NaN, INF or out of range: keep the text
                return s, unit
            return (int(n) if n.is_integer() and "." not in s and "e" not in s.lower() else n), unit
    except ValueError:
        pass
    return s, unit


def _scalar(f: F, el: ET.Element) -> Any:
    if f.kind == "enum":
        return _enum_value(f, _uncode(el))
    if f.kind == "lookup":
        return _uncode(el)
    return _txt(el)


def _parse(ctx: _Ctx, el: ET.Element, btype: str, fields: tuple[F, ...], rules: Rules, where: str,
           also_used: tuple[str, ...] = ()) -> dict:
    d: dict[str, Any] = {}
    used: set[tuple[str, bool]] = {(n, False) for n in also_used}
    types = ELTYPE[btype]
    for f in fields:
        rule = _rule(rules, f.name)
        kind = rule[0]
        name = rule[1] if len(rule) > 1 else ""
        if kind == "skip":
            continue
        if kind in ("e", "ext", "first"):
            is_ext = kind == "ext"
            found: list[ET.Element] = []
            for n in rule[1:]:
                found += _kids(el, n, is_ext)
                used.add((n, is_ext))
            if kind == "first":
                found += _kids(el, name, True)
                used.add((name, True))
            if not found:
                continue
            vals = [_scalar(f, c) for c in found]
            if f.kind in ("refs", "ids"):
                d[f.name] = [v for v in vals if v]
            else:
                d[f.name] = vals[0]
                if len(vals) > 1:
                    ctx.warn(f"{where}/{name}: more than one value; only the first is kept")
        elif kind == "numext":
            used.update({(name, False), (name, True)})
            found = _kids(el, name) + _kids(el, name, True)
            if found:
                d[f.name] = _txt(found[0])
        elif kind == "testable":
            used.update({(name, False), ("TestableObject", True)})
            typed = _kids(el, "TestableObject", True)
            if typed:
                d[f.name] = [{"object_type": _txt(next(iter(_kids(t, "ObjectType", True)), None)),
                              "object_id": _txt(next(iter(_kids(t, "ObjectID", True)), None))} for t in typed]
            elif _kids(el, name):
                d[f.name] = [{"object_type": None, "object_id": _txt(c)} for c in _kids(el, name) if _txt(c)]
        elif kind in ("val", "qty"):
            used.add((name, False))
            found = _kids(el, name)
            if found:
                d[f.name], d[f"{f.name}_unit_of_measure"] = _unvalue(found[0], kind == "qty")
                if len(found) > 1:
                    ctx.warn(f"{where}/{name}: more than one value; only the first is kept")
        elif kind == "loc":
            used.add((name, False))
            found = _kids(el, name)
            if found:
                d[f.name] = _child_txt(found[0], "Location")
                ltype = _uncode(next(iter(_kids(found[0], "LocationType")), None))
                d[f"{f.name}_type"] = None if ltype == "other" else ltype
                if _kids(found[0], "LocationChild"):
                    ctx.warn(f"{where}/{name}/LocationChild: ignored")
        elif kind == "spatial":
            used.add(("SpatialDefinition", False))
            found = _kids(el, "SpatialDefinition")
            if found:
                fmt = next(s for s in f.fields if s.name == "format")
                d[f.name] = {"value": _child_txt(found[0], "Value"),
                             "format": _enum_value(fmt, _uncode(next(iter(_kids(found[0], "Format")), None))),
                             "srid": _child_txt(found[0], "SRID"),
                             "srid_authority": _child_txt(found[0], "SRIDAuthority")}
        elif kind == "stub":
            used.add((name, False))
            found = _kids(el, name)
            if found:
                d[f.name] = [i for i in (_child_txt(c, "ID") for c in found) if i]
                for c in found:
                    if len(c) > 1:              # a full object, not only a reference
                        _object(ctx, c, COLLECTIONS[f.ref])
        elif kind == "bool":
            used.add((name, False))
            found = _kids(el, name)
            if found:
                d[f.name] = "yes" if (_txt(found[0]) or "").lower() in ("true", "1") else "no"
        elif kind == "dur":
            used.update({(name, False), (name, True), (f"{name}UnitOfMeasure", True)})
            exact, std = _kids(el, name, True), _kids(el, name)
            if exact:
                units = _kids(el, f"{name}UnitOfMeasure", True)
                d[f.name], d[f"{f.name}_unit_of_measure"] = _txt(exact[0]), _txt(units[0]) if units else None
            elif std:
                value, unit = _parse_duration(_txt(std[0]) or "")
                if unit is None:
                    ctx.warn(f"{where}/{name}: '{_txt(std[0])}' is not a duration this importer understands")
                else:
                    d[f.name], d[f"{f.name}_unit_of_measure"] = value, unit
        elif kind == "list":
            used.add((name, False))
            found = _kids(el, name)
            if found:
                irules = rule[2] or rules
                ifields = rule[3] if len(rule) > 3 else (f.fields or fields)
                items: list[dict] = []
                for c in found:
                    for item in _item(ctx, c, types[name], ifields, irules, f"{where}/{name}"):
                        if not any(i.get("id") == item.get("id") for i in items):
                            items.append(item)
                d[f.name] = items
        elif kind == "idnest":
            used.add((name, False))
    for c in el:
        if (_local(c), _is_ext(c)) not in used:
            ctx.warn(f"{where}/{'Extended:' if _is_ext(c) else ''}{_local(c)}: not stored, ignored")
    return d


def _item(ctx: _Ctx, el: ET.Element, btype: str, fields: tuple[F, ...], rules: Rules, where: str) -> list[dict]:
    """A contained item, followed by any sibling items that were nested inside it."""
    d = _parse(ctx, el, btype, fields, rules, where)
    out = [d]
    for fname in rules:
        rule = _rule(rules, fname)
        if rule[0] == "idnest" and _kids(el, rule[1]):
            d[fname] = []
            for sub in _kids(el, rule[1]):
                got = _item(ctx, sub, btype, fields, rules, where)
                d[fname].append(got[0].get("id"))
                out += got
    return out


def _object(ctx: _Ctx, el: ET.Element, coll: Collection, extra: dict | None = None) -> None:
    tag, rules, child, parent_field = TOP[coll.name]
    nested = [n for n in (child,) if n]
    if coll.name == "material-lots":
        nested.append("MaterialSubLot")
    if coll.name in ("equipment", "physical-assets"):
        nested.append("EquipmentAssetMapping")
    nested += [el_name for el_name, _, _ in NEST.get(coll.name, ())]
    d = {**(extra or {}), **_parse(ctx, el, tag + "Type", coll.fields, rules, tag, tuple(nested))}
    oid = d.get("id")
    if coll.name == "operations-definitions" and "segments" in d:
        d["segment_dependencies"] = [{**dep, "from_segment": s.get("id")}
                                     for s in d["segments"] for dep in s.get("_deps") or []]
        for s in d["segments"]:
            s.pop("_deps", None)
    ctx.objects.append((coll.name, d))
    if child:
        for c in _kids(el, child):
            more = {parent_field: oid}
            if coll.name == "material-sublots":
                more["material_lot"] = d.get("material_lot")
            held = CONTAINER_FIELD.get(coll.name)      # a child request is in its parent's schedule
            if held and d.get(held):
                more[held] = d[held]
            _object(ctx, c, coll, more)
    for el_name, cname, field in NEST.get(coll.name, ()):
        for c in _kids(el, el_name):
            _object(ctx, c, COLLECTIONS[cname], {field: oid})
    for c in _kids(el, "MaterialSubLot") if coll.name == "material-lots" else []:
        _object(ctx, c, COLLECTIONS["material-sublots"], {"material_lot": oid})
    for c in _kids(el, "EquipmentAssetMapping") if "EquipmentAssetMapping" in nested else []:
        ctx.mappings.append(_parse(ctx, c, "EquipmentAssetMappingType", MAPPINGS.fields, MAPPING_RULES,
                                   f"{tag}/EquipmentAssetMapping"))


def _read(ctx: _Ctx, name: str, data: bytes) -> None:
    for enc in ("utf-8", "utf-16-le", "utf-16-be"):
        if "<!DOCTYPE".encode(enc) in data or "<!ENTITY".encode(enc) in data:
            raise ApiError(400, "invalid", f"{name}: documents with a DOCTYPE or entity declarations are refused")
    try:
        root = ET.fromstring(data)
    except ET.ParseError as e:
        raise ApiError(400, "invalid", f"{name}: not well-formed XML ({e})") from None

    def container(el: ET.Element) -> bool:
        tag = _local(el)
        if tag in TAGS:
            _object(ctx, el, COLLECTIONS[TAGS[tag]])
            return True
        if tag.endswith("Information") and tag + "Type" in ELTYPE:
            for c in el:
                if _local(c) in TAGS:
                    _object(ctx, c, COLLECTIONS[TAGS[_local(c)]])
                elif _local(c) not in ("ID", "Description", "PublishedDate"):
                    ctx.warn(f"{tag}/{_local(c)}: not stored, ignored")
            return True
        return False

    if container(root):
        return
    # A transaction message: <SyncX><ApplicationArea/><DataArea><Sync/><X>...</X></DataArea></SyncX>
    found = [container(c) for area in _kids(root, "DataArea") for c in area]
    if not any(found):
        raise ApiError(400, "invalid", f"{name}: <{_local(root)}> is not a B2MML document this importer reads. "
                       f"Expected one of {', '.join(i for i, _ in DOCUMENTS.values() if i)} or a single object")


def _files(docs: list[tuple[str, bytes]]) -> list[tuple[str, bytes]]:
    """Expand zip archives into the XML files they hold."""
    out: list[tuple[str, bytes]] = []
    for name, data in docs:
        if data[:4] == b"PK\x03\x04":
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                # Not the resource forks the macOS Finder adds (__MACOSX/._name.xml), which are not XML.
                infos = [i for i in z.infolist() if i.filename.lower().endswith(".xml")
                         and not i.filename.startswith("__MACOSX/") and "/__MACOSX/" not in i.filename
                         and not i.filename.rsplit("/", 1)[-1].startswith("._")]
                if sum(i.file_size for i in infos) > 4 * MAX_BYTES:
                    raise ApiError(413, "too_large", f"{name}: the archive is too large")
                out += [(i.filename, z.read(i)) for i in infos]
        else:
            out.append((name, data))
    if not out:
        raise ApiError(400, "invalid", "No XML document was sent")
    return out


# ---- import: documents -> database -------------------------------------------

def _exists(conn: Connection, name: str, oid: str) -> bool:
    t = NODES[name].table
    return conn.execute(select(t.c.id).where(t.c.id == oid)).first() is not None


def _fix_lookups(fields: tuple[F, ...], doc: dict, values: dict[str, dict[str, str]]) -> None:
    """Match enumeration values without regard to case."""
    for f in fields:
        v = doc.get(f.name)
        if f.kind == "lookup" and isinstance(v, str):
            # The value as it is in the enumeration; an alias only when it is not there under its own name.
            hit = values[f.enum].get(v.casefold())
            if hit is None and _norm(v) in ALIASES:
                hit = values[f.enum].get(ALIASES[_norm(v)].casefold())
            doc[f.name] = hit or v
        elif f.kind == "list" and isinstance(v, list):
            for item in v:
                _fix_lookups(f.fields or fields, item, values)


def _instant(value: Any) -> Any:
    """A date-time, given as text or as stored, in a form that compares equal for the same instant."""
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.strip())
        except ValueError:
            return value
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return value


def _same(coll: Collection, current: dict, merged: dict) -> bool:
    a = normalize(coll.fields, current, "", [], [])
    errors: list[str] = []
    b = normalize(coll.fields, merged, "", errors, [])
    return not errors and a == b


def import_documents(conn: Connection, docs: list[tuple[str, bytes]], actor: str, principal: Any = None) -> dict:
    """Create or update every object in the documents. Raises ApiError, having changed nothing
    that the caller's transaction will keep, if any object cannot be stored."""
    ctx = _Ctx()
    for name, data in _files(docs):
        _read(ctx, name, data)

    # Equipment asset mappings have no ID in B2MML: reuse the existing mapping of the pair, or name a new one.
    # A pair can be mapped for more than one period: those are told apart by their start time.
    mt = NODES[MAPPINGS.name].table
    used = {m["id"] for m in ctx.mappings if m.get("id")}
    for m in ctx.mappings:
        if not m.get("id") and m.get("equipment") and m.get("physical_asset"):
            have = conn.execute(select(mt.c.id, mt.c.start_time).where(
                mt.c.equipment == m["equipment"], mt.c.physical_asset == m["physical_asset"]).order_by(mt.c.id)).all()
            start = _instant(m.get("start_time"))
            free = [r for r in have if r.id not in used]
            match = next((r.id for r in free if _instant(r.start_time) == start), None)
            if match is None and len(have) == 1 and free and not any(
                    o is not m and not o.get("id") and (o.get("equipment"), o.get("physical_asset")) ==
                    (m["equipment"], m["physical_asset"]) for o in ctx.mappings):
                match = free[0].id                    # the only mapping of the pair, there and here
            if match is None:
                base, n, taken = f"{m['equipment']}--{m['physical_asset']}", 1, used | {r.id for r in have}
                match = base
                while match in taken:
                    n += 1
                    match = f"{base}--{n}"
            m["id"] = match
            used.add(match)
        ctx.objects.append((MAPPINGS.name, m))

    errors: list[str] = []
    objects: dict[tuple[str, str], dict] = {}
    for name, d in ctx.objects:
        if not d.get("id"):
            errors.append(f"{COLLECTIONS[name].object_name} without an ID")
        else:
            objects.setdefault((name, d["id"]), {}).update(d)
    if errors:
        raise ApiError(400, "invalid", "Nothing was imported", errors)

    values = {n: {v.casefold(): v for v in conn.execute(select(t.c.value)).scalars()} for n, t in ENUM_TABLES.items()}
    for (name, oid), d in objects.items():
        _fix_lookups(COLLECTIONS[name].fields, d, values)
        if "testable_objects" in d:           # an untyped TestableObjectID: find what it names
            kept = []
            for t in d["testable_objects"]:
                if t["object_type"] is None:
                    t["object_type"] = next((ot for ot, cn in TESTABLE_OBJECT_TYPES.items()
                                             if (cn, t["object_id"]) in objects or _exists(conn, cn, t["object_id"])),
                                            None)
                if t["object_type"] is None:
                    ctx.warn(f"{COLLECTIONS[name].object_name} '{oid}': testable object "
                             f"'{t['object_id']}' matches no object, ignored")
                else:
                    kept.append(t)
            d["testable_objects"] = kept

    order = list(COLLECTIONS)
    todo = sorted(objects.items(), key=lambda kv: order.index(kv[0][0]))
    counts = {k: Counter() for k in ("created", "updated", "unchanged")}
    deferred: list[tuple[Collection, dict, str]] = []

    def fail(coll: Collection, d: dict, e: ApiError) -> None:
        errors.append(f"{coll.object_name} '{d['id']}': {e.message}" + (f" ({'; '.join(e.details)})" if e.details else ""))

    def store(coll: Collection, d: dict, exists: bool) -> str:
        with conn.begin_nested():
            if not exists:
                repo.save(conn, coll, d, actor)
                return "created"
            current = repo.get(conn, coll, d["id"])
            if _same(coll, current, {**current, **d}):
                return "unchanged"
            repo.save(conn, coll, d, actor, oid=d["id"], merge=True)
            return "updated"

    for (name, oid), d in todo:
        coll = COLLECTIONS[name]
        exists = _exists(conn, name, oid)
        if principal is not None:
            principal.require(coll.area, "update" if exists else "create")
        try:
            counts[store(coll, d, exists)][name] += 1
        except ApiError as e:
            if e.error != "unknown_reference":
                fail(coll, d, e)
                continue
            # It refers to something later in the import (or to itself in a cycle).
            # Store it without its references for now and complete it afterwards.
            outcome = "updated"
            if not exists:
                by_name = {f.name: f for f in coll.fields}
                stub = {k: v for k, v in d.items()
                        if by_name[k].required or (by_name[k].kind in ("text", "number", "integer", "datetime",
                                                                       "any", "enum", "object")
                                                   and k not in LOCATION_FIELDS)}
                try:
                    store(coll, stub, False)
                    outcome = "created"
                except ApiError as e2:
                    fail(coll, d, e2)
                    continue
            deferred.append((coll, d, outcome))
    for coll, d, outcome in deferred:
        try:
            store(coll, d, True)
            counts[outcome][coll.name] += 1
        except ApiError as e:
            fail(coll, d, e)
    if errors:
        raise ApiError(422, "import_failed", "Nothing was imported", errors)
    return {
        "objects": len(objects),
        **{k: dict(v) for k, v in counts.items()},
        "warnings": [m if n == 1 else f"{m} ({n} times)" for m, n in sorted(ctx.warnings.items())],
    }
