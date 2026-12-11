"""
Declarative ISA-95 object models: IEC 62264-2 Ed3 (resources and operations)
and IEC 62264-4 Ed2 (resource relationship network and work information).

This catalogue is the single source of truth: the relational schema
(`schema.py`), request validation (`validation.py`), the REST API and the
management UI's forms are all generated from it.

Differences from the plain standard models, by design:

* No `hierarchy_scope` attribute. It scopes exchanged information in
  transactions and has no meaning for data at rest.
* Objects with a `children` relationship also carry `parent` (the ID of the
  object whose child list they are in, or null). `parent` is what is stored;
  `children` is derived from it.
* Location types and statuses are editable enumerations (kind "lookup"),
  each backed by its own table.
* Workflows are TrajectoryPro workflows, not IEC 62264-4 workflow
  specifications: schedule, performance, definition and capability objects
  hold TrajectoryPro workflow IDs (`workflow_ids`, or one `workflow_id`).
  Work directives, workflow specifications and work alerts are left out.
* Workcenters are not an IEC 62264 model: a plain hierarchy of named
  workcenters (part and clause empty).

Field kinds:
  text, number, integer, datetime, any (JSON value)
  enum      - one of the fixed `values`
  lookup    - a value of the editable enumeration `enum`
  ref       - ID of an object in collection `ref`
  refs      - list of IDs in collection `ref`
  parent    - ID of the parent object in the same collection
  children  - derived list of IDs whose `parent` is this object
  members   - derived, read-only list of IDs in collection `ref` whose `via`
              attribute is this object (e.g. the job orders of a work request)
  object    - embedded object with sub-fields
  list      - list of embedded objects; with no sub-fields the list is
              self-recursive (items have the same fields as their container)
  testables - list of {object_type, object_id}
  ids       - list of IDs local to the owning document
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

PROPERTY_TYPES = ("class type", "instance type", "default type")
ASSEMBLY_TYPES = ("physical", "logical")
ASSEMBLY_RELATIONSHIPS = ("permanent", "transient")
DISPOSITIONS = ("planned", "in process", "restricted", "unrestricted", "closed")
YES_NO = ("yes", "no")
OPERATIONS_TYPES = ("production", "maintenance", "quality", "inventory", "mixed")
DEFINITION_TYPES = ("pattern", "instance")
SPATIAL_FORMATS = ("WKT", "GPX", "KML", "GML", "GeoJSON")
EQUIPMENT_LEVELS = (
    "enterprise", "site", "area", "work center", "work unit", "process cell", "unit",
    "production line", "production unit", "work cell", "storage zone", "storage unit", "other",
)
MATERIAL_USES = (
    "by-product produced", "co-product produced", "consumable", "destructive sample",
    "inventoried", "material consumed", "material produced", "retained sample",
    "returned sample", "yield produced",
)
PRODUCED_USES = ("material produced", "by-product produced", "co-product produced", "yield produced")
DEPENDENCY_TYPES = (
    "at start", "after start", "after end", "not follow", "possible parallel", "not in parallel",
    "no later after start", "no earlier after start", "no later after end", "no earlier after end",
)
SCHEDULE_STATES = (
    "forecast", "released", "cancelled", "waiting", "ready", "running", "completed", "aborted", "held",
    "suspended", "closed",
)
WORK_REQUEST_STATES = SCHEDULE_STATES[3:4] + SCHEDULE_STATES[1:3] + SCHEDULE_STATES[4:]
PERFORMANCE_STATES = SCHEDULE_STATES[3:]
DISPATCH_STATUSES = (
    "waiting", "pending", "cancelled", "dispatched", "ready", "running", "completed", "aborted", "held",
    "suspended", "closed",
)
CAPABILITY_TYPES = ("committed", "unattainable", "available", "used", "unused", "total")
RELATIONSHIP_TYPES = ("physical", "logical")
RELATIONSHIP_FORMS = ("permanent", "transient")

# Resource types of a resource reference (IEC 62264-4, 5.6) -> the collection the
# resource ID must exist in. None: the type is allowed, but this database has no
# such objects (or they are not objects of their own), so the ID is not checked.
RESOURCE_TYPE_COLLECTIONS: dict[str, str | None] = {
    "personnel class": "personnel-classes",
    "person": "persons",
    "equipment class": "equipment-classes",
    "equipment": "equipment",
    "physical asset class": "physical-asset-classes",
    "physical asset": "physical-assets",
    "material class": "material-classes",
    "material definition": "material-definitions",
    "material lot": "material-lots",
    "material sublot": "material-sublots",
    "work master": "work-masters",
    "process segment": None,
    "operations definition": "operations-definitions",
    "operational location": "operational-locations",
    "operations segment": None,
    "test specification": "test-specifications",
    "test result": "test-results",
}

# Top level of the navigation: group -> models, in display order.
GROUPS: dict[str, tuple[str, ...]] = {
    "Operations Information": (
        "Operations definition", "Operations schedule", "Operations performance", "Operations capability",
        "Operations test",
    ),
    "Resource Information": (
        "Operational location", "Personnel", "Role-based equipment", "Physical asset", "Material",
        "Resource relationship network", "Workcenter",
    ),
    "Work Information": (
        "Work definition", "Work schedule", "Work performance", "Work capability", "Work master capability",
        "Work calendar",
    ),
}

TESTABLE_OBJECT_TYPES = {
    "material class": "material-classes",
    "material definition": "material-definitions",
    "material lot": "material-lots",
    "material sublot": "material-sublots",
    "personnel class": "personnel-classes",
    "person": "persons",
    "equipment class": "equipment-classes",
    "equipment": "equipment",
    "physical asset class": "physical-asset-classes",
    "physical asset": "physical-assets",
}

# Editable enumerations: name -> (title, values seeded into a new database).
# The location-type seeds are the standard's defined values; the status seeds
# are only a starting point.
ENUMERATIONS: dict[str, tuple[str, tuple[str, ...]]] = {
    "operational-location-types": ("Operational location type", ("operational location", "description")),
    "physical-location-types": ("Physical location type", ("operational location", "description")),
    "storage-location-types": (
        "Storage location type", ("operational location", "equipment", "physical asset", "description")),
    "material-lot-statuses": ("Material lot status", ("available", "quarantined", "on hold", "expired")),
    "physical-asset-statuses": ("Physical asset status", ("in service", "spare", "under repair", "retired")),
    "equipment-statuses": ("Equipment status", ("available", "in use", "under maintenance", "out of service")),
    "person-statuses": ("Person status", ("active", "on leave", "inactive")),
}

# When a location type has one of these values, the location attribute must be
# the ID of an existing object in the named collection.
LOCATION_TYPE_COLLECTIONS = {
    "operational location": "operational-locations",
    "equipment": "equipment",
    "physical asset": "physical-assets",
}


@dataclass(frozen=True)
class F:
    name: str
    kind: str = "text"
    required: bool = False
    values: tuple[str, ...] = ()
    ref: str = ""
    fields: tuple["F", ...] = ()
    doc: str = ""
    enum: str = ""    # lookup: enumeration name
    table: str = ""   # list: table name override
    via: str = ""     # members: the ref attribute in the other collection


@dataclass(frozen=True)
class Collection:
    name: str
    object_name: str
    clause: str
    model: str
    fields: tuple[F, ...]
    part: str = "2"   # part of IEC 62264 that defines the model; empty for a model of this database's own

    @property
    def group(self) -> str:
        return next(g for g, models in GROUPS.items() if self.model in models)

    @property
    def source(self) -> str:
        """Where the model comes from, for documents: "Part 4, 7", or that it is not from the standard."""
        return f"Part {self.part}, {self.clause}" if self.part else "not in IEC 62264"

    @property
    def table(self) -> str:
        return self.name.replace("-", "_")

    @property
    def area(self) -> str:
        return self.model.lower().replace(" ", "-")


def _spatial() -> F:
    return F("spatial_definition", "object", fields=(
        F("value", required=True),
        F("format", "enum", values=SPATIAL_FORMATS),
        F("srid"),
        F("srid_authority"),
    ), doc="0D point or 1D/2D/3D boundary of the object (5.2)")


def _class_props() -> F:
    return F("properties", "list", fields=(
        F("id", required=True), F("description"),
        F("property_type", "enum", values=PROPERTY_TYPES),
        F("value", "any"), F("value_unit_of_measure"),
        F("children", "list", doc="Nested class properties (Contains)"),
    ))


def _instance_props() -> F:
    return F("properties", "list", fields=(
        F("id", required=True), F("description"),
        F("value", "any"), F("value_unit_of_measure"),
        F("maps_to", doc="ID of the class property this property maps to"),
        F("children", "list", doc="Nested properties (Contains)"),
    ))


def _spec_props() -> F:
    return F("properties", "list", fields=(
        F("id", required=True), F("description"),
        F("value", "any"), F("value_unit_of_measure"),
        F("quantity", "number"), F("quantity_unit_of_measure"),
        F("maps_to", doc="ID of the class/instance property this property maps to"),
        F("children", "list"),
    ))


def _head() -> tuple[F, ...]:
    return (F("id", required=True), F("description"))


def _tree(collection: str) -> tuple[F, ...]:
    return (
        F("parent", "parent", ref=collection, doc="ID of the object this one is a child of, or null"),
        F("children", "children", ref=collection, doc="Objects whose parent is this object (Is made up of)"),
    )


def _workflows() -> F:
    return F("workflow_ids", "ids", doc="IDs of TrajectoryPro workflows")


def _workflow() -> F:
    return F("workflow_id", doc="ID of a TrajectoryPro workflow")


def _assembly() -> tuple[F, ...]:
    return (
        F("assembly_type", "enum", values=ASSEMBLY_TYPES),
        F("assembly_relationship", "enum", values=ASSEMBLY_RELATIONSHIPS),
    )


def _tests() -> F:
    return F("test_specifications", "refs", ref="test-specifications",
             doc="Test specification(s) used to evaluate this object (Specifies)")


def _op_location() -> tuple[F, ...]:
    return (F("operational_location"), F("operational_location_type", "lookup", enum="operational-location-types"))


def _phys_location() -> tuple[F, ...]:
    return (F("physical_location"), F("physical_location_type", "lookup", enum="physical-location-types"))


def _storage_location() -> tuple[F, ...]:
    return (F("storage_location"), F("storage_location_type", "lookup", enum="storage-location-types"))


COLLECTIONS: dict[str, Collection] = {}


def _add(c: Collection) -> None:
    COLLECTIONS[c.name] = c


# ---- 5.3 Operational location ------------------------------------------------
_add(Collection(
    "operational-location-classes", "Operational location class", "5.3", "Operational location",
    _head() + (F("base_classes", "refs", ref="operational-location-classes"),)
    + _tree("operational-location-classes") + (_class_props(),),
))
_add(Collection(
    "operational-locations", "Operational location", "5.3", "Operational location",
    _head() + (
        _spatial(),
        F("operational_location_classes", "refs", ref="operational-location-classes"),
    ) + _tree("operational-locations") + (_instance_props(),),
))

# ---- 5.4 Personnel -----------------------------------------------------------
_add(Collection(
    "personnel-classes", "Personnel class", "5.4", "Personnel",
    _head() + (F("base_classes", "refs", ref="personnel-classes"), _class_props(), _tests()),
))
_add(Collection(
    "persons", "Person", "5.4", "Personnel",
    _head() + (
        F("name"),
        F("status", "lookup", enum="person-statuses"),
        _spatial(),
    ) + _op_location() + (
        F("personnel_classes", "refs", ref="personnel-classes"),
        _instance_props(), _tests(),
    ),
))

# ---- 5.5 Role-based equipment ------------------------------------------------
_add(Collection(
    "equipment-classes", "Equipment class", "5.5", "Role-based equipment",
    _head() + (
        F("equipment_level", "enum", values=EQUIPMENT_LEVELS),
        F("base_classes", "refs", ref="equipment-classes"),
    ) + _tree("equipment-classes") + (_class_props(), _tests()),
))
_add(Collection(
    "equipment", "Equipment", "5.5", "Role-based equipment",
    _head() + (
        F("equipment_level", "enum", values=EQUIPMENT_LEVELS),
        F("status", "lookup", enum="equipment-statuses"),
        _spatial(),
    ) + _op_location() + (
        F("equipment_classes", "refs", ref="equipment-classes"),
    ) + _tree("equipment") + (
        F("physical_asset", "ref", ref="physical-assets", doc="Implemented by (0..1)"),
        _instance_props(), _tests(),
    ),
))

# ---- 5.6 Physical asset ------------------------------------------------------
_add(Collection(
    "physical-asset-classes", "Physical asset class", "5.6", "Physical asset",
    _head() + (
        F("manufacturer"),
        F("base_classes", "refs", ref="physical-asset-classes"),
    ) + _tree("physical-asset-classes") + (_class_props(), _tests()),
))
_add(Collection(
    "physical-assets", "Physical asset", "5.6", "Physical asset",
    _head() + (
        F("fixed_asset_id"), F("vendor_id"),
        F("status", "lookup", enum="physical-asset-statuses"),
        _spatial(),
    ) + _phys_location() + (
        F("physical_asset_classes", "refs", ref="physical-asset-classes"),
    ) + _tree("physical-assets") + (_instance_props(), _tests()),
))
_add(Collection(
    "equipment-asset-mappings", "Equipment asset mapping", "5.6", "Physical asset",
    _head() + (
        F("equipment", "ref", required=True, ref="equipment"),
        F("physical_asset", "ref", required=True, ref="physical-assets"),
        F("start_time", "datetime"), F("end_time", "datetime"),
    ),
))

# ---- 5.7 Material ------------------------------------------------------------
_add(Collection(
    "material-classes", "Material class", "5.7", "Material",
    _head() + _assembly() + (
        F("base_classes", "refs", ref="material-classes"),
        F("assembled_from", "refs", ref="material-classes"),
        _class_props(), _tests(),
    ),
))
_add(Collection(
    "material-definitions", "Material definition", "5.7", "Material",
    _head() + (_spatial(),) + _assembly() + (
        F("material_classes", "refs", ref="material-classes", doc="Is a member of"),
        F("assembled_from", "refs", ref="material-definitions"),
        _class_props(), _tests(),
    ),
))

_LOT_COMMON = (_spatial(),) + _storage_location() + _assembly() + (
    F("status", "lookup", enum="material-lot-statuses"),
    F("disposition", "enum", values=DISPOSITIONS),
    F("quantity", "number"), F("quantity_unit_of_measure"),
    F("assembled_from_lots", "refs", ref="material-lots"),
    F("assembled_from_sublots", "refs", ref="material-sublots"),
    _instance_props(), _tests(),
)
_add(Collection(
    "material-lots", "Material lot", "5.7", "Material",
    _head() + (F("material_definition", "ref", ref="material-definitions", doc="Defined by"),) + _LOT_COMMON,
))
_add(Collection(
    "material-sublots", "Material sublot", "5.7", "Material",
    _head() + (
        F("material_lot", "ref", required=True, ref="material-lots", doc="Lot this sublot is part of"),
        F("parent_sublot", "ref", ref="material-sublots", doc="Sublot this sublot is part of"),
    ) + _LOT_COMMON,
))

# ---- 5.9 Operations test -----------------------------------------------------
_add(Collection(
    "test-specifications", "Test specification", "5.9", "Operations test",
    _head() + (
        F("version"),
        F("effective_start_date", "datetime"), F("effective_end_date", "datetime"),
        F("published_date", "datetime"),
        F("test_sample_size", "number"), F("test_sample_size_unit_of_measure"),
        F("physical_sample_required", "enum", values=YES_NO),
        F("recurrence_quantity", "number"), F("recurrence_quantity_unit_of_measure"),
        F("recurrence_time_interval", doc="ISO 8601 duration, e.g. PT8H"),
    ) + _tree("test-specifications") + (
        F("testable_objects", "testables", doc="Specifies test for"),
        F("properties", "list", fields=(
            F("id", required=True), F("description"), F("value", "any"),
            F("value_unit_of_measure"), F("children", "list"),
        )),
        F("criteria", "list", fields=(
            F("id", required=True), F("description"), F("sequence", "integer"),
            F("expression", doc="Empty expression = else branch"),
            F("result", required=True),
        )),
        F("evaluated_properties", "list", fields=(
            F("id", required=True), F("description"),
            F("property_id", doc="ID of the testable object property this corresponds to"),
            F("test_specification_property", doc="ID of a test specification property (References)"),
            F("work_definition", doc="Measured with method of (IEC 62264-4 work definition ID)"),
        )),
    ),
))
_add(Collection(
    "test-results", "Test result", "5.9", "Operations test",
    _head() + (
        F("test_specification", "ref", ref="test-specifications"),
        F("evaluation_date", "datetime"),
        F("evaluated_criterion_result"),
        F("expiration", "datetime"),
        F("testable_objects", "testables", doc="Records test results for"),
    ) + _tree("test-results") + (
        F("operations_test_requirement", doc="Generated in context of (requirement/specification ID)"),
        F("property_measurements", "list", fields=(
            F("id", required=True), F("description"),
            F("measurement_date", "datetime"),
            F("value", "any"), F("value_unit_of_measure"),
            F("expiration", "datetime"),
            F("evaluated_property", doc="ID of the evaluated property measured"),
            F("property_id", doc="ID of the testable object property measured"),
            F("work_definition"),
        )),
    ),
))

# ---- 6.1 Operations definition ----------------------------------------------
_add(Collection(
    "operations-material-bills", "Operations material bill", "6.1", "Operations definition",
    _head() + (
        F("use_type"),
        F("bill_of_material", doc="External bill of material ID (References)"),
        F("items", "list", fields=(
            F("id", required=True), F("description"),
            F("material_classes", "refs", ref="material-classes"),
            F("material_definitions", "refs", ref="material-definitions"),
            F("use_type"),
        ) + _assembly() + (
            F("quantity", "number"), F("quantity_unit_of_measure"),
            F("material_specification", doc="Is a use of: material specification ID within a segment"),
            F("assembled_from", "list", doc="Nested bill items (Is assembled from)"),
        )),
    ),
))


def _spec(location: tuple[F, ...]) -> tuple[F, ...]:
    return (F("id", required=True), F("description"), _spatial()) + location


_QTY = (F("quantity", "number"), F("quantity_unit_of_measure"))

_SEGMENT = (
    F("id", required=True), F("description"),
    F("duration", "number"), F("duration_unit_of_measure"),
    F("operations_type", "enum", values=OPERATIONS_TYPES),
    F("definition_type", "enum", values=DEFINITION_TYPES),
    F("defined_by", doc="Pattern operations segment ID"),
    F("process_segment", doc="Corresponding process segment ID"),
    F("bill_of_material", doc="External bill of material ID"),
    F("bill_of_resources", doc="External bill of resources ID"),
    F("operations_material_bills", "refs", ref="operations-material-bills"),
    F("children", "ids", doc="Child segment IDs within this definition (Is made up of)"),
    F("parameter_specifications", "list", table="op_parameter_specs", fields=(
        F("id", required=True), F("description"),
        F("value", "any"), F("value_unit_of_measure"), F("children", "list"),
    )),
    F("personnel_specifications", "list", table="op_personnel_specs", fields=_spec(_op_location()) + (
        F("personnel_class", "ref", ref="personnel-classes"),
        F("person", "ref", ref="persons"),
        F("personnel_use"),
    ) + _QTY + (_spec_props(), _tests())),
    F("equipment_specifications", "list", table="op_equipment_specs", fields=_spec(_op_location()) + (
        F("equipment_class", "ref", ref="equipment-classes"),
        F("equipment", "ref", ref="equipment"),
        F("equipment_use"),
    ) + _QTY + (_spec_props(), _tests())),
    F("physical_asset_specifications", "list", table="op_physical_asset_specs", fields=_spec(_phys_location()) + (
        F("physical_asset_class", "ref", ref="physical-asset-classes"),
        F("physical_asset", "ref", ref="physical-assets"),
        F("physical_asset_use"),
    ) + _QTY + (_spec_props(), _tests())),
    F("material_specifications", "list", table="op_material_specs", fields=_spec(_storage_location()) + (
        F("material_class", "ref", ref="material-classes"),
        F("material_definition", "ref", ref="material-definitions"),
        F("material_lot", "ref", ref="material-lots"),
        F("material_sublot", "ref", ref="material-sublots"),
        F("material_use", "enum", values=MATERIAL_USES),
    ) + _QTY + _assembly() + (
        F("assembled_from", "ids", doc="IDs of material specifications in this segment it is assembled from"),
        _spec_props(), _tests(),
    )),
)

_add(Collection(
    "operations-definitions", "Operations definition", "6.1", "Operations definition",
    _head() + (
        F("version"),
        F("operations_type", "enum", required=True, values=OPERATIONS_TYPES),
        F("definition_type", "enum", values=DEFINITION_TYPES),
        F("defined_by", "ref", ref="operations-definitions", doc="Pattern operations definition"),
        F("published_date", "datetime"),
        F("effective_start_date", "datetime"), F("effective_end_date", "datetime"),
        F("bill_of_material", doc="External bill of material ID (References)"),
        F("bill_of_resources", doc="External bill of resources ID (References)"),
        F("operations_material_bills", "refs", ref="operations-material-bills"),
        _workflows(),
        F("produces", "refs", ref="material-definitions",
          doc="Derived on save: material definitions of specifications with a 'produced' material use"),
        F("segments", "list", table="op_segments", fields=_SEGMENT),
        F("segment_dependencies", "list", table="op_segment_dependencies", fields=(
            F("id", required=True), F("description"),
            F("from_segment", required=True, doc="Segment A"),
            F("to_segment", required=True, doc="Segment B"),
            F("dependency_type", "enum", required=True, values=DEPENDENCY_TYPES),
            F("dependency_factor", "number"), F("dependency_factor_unit_of_measure"),
        )),
    ),
))

# ==== Shared parts of the schedule, performance and capability models ==========

def _plain_props(maps_to: str = "") -> F:
    fields = (F("id", required=True), F("description"), F("value", "any"), F("value_unit_of_measure"))
    if maps_to:
        fields += (F("maps_to", doc=f"ID of the {maps_to} this property maps to"),)
    return F("properties", "list", fields=fields + (F("children", "list", doc="Nested properties (Contains)"),))


def _values_list(name: str, table: str, doc: str) -> F:
    """Segment parameters, job order parameters, segment data, job response data."""
    return F(name, "list", table=table, doc=doc, fields=(
        F("id", required=True), F("description"),
        F("value", "any"), F("value_unit_of_measure"), F("children", "list"),
    ))


# resource -> (table abbreviation, location attributes, (attribute, collection)..., use attribute)
_RESOURCES = {
    "personnel": ("pers", _op_location, (
        ("personnel_classes", "personnel-classes"), ("persons", "persons")), "personnel_use"),
    "equipment": ("equip", _op_location, (
        ("equipment_classes", "equipment-classes"), ("equipment", "equipment")), "equipment_use"),
    "physical_asset": ("asset", _phys_location, (
        ("physical_asset_classes", "physical-asset-classes"), ("physical_assets", "physical-assets")),
        "physical_asset_use"),
    "material": ("mat", _storage_location, (
        ("material_classes", "material-classes"), ("material_definitions", "material-definitions"),
        ("material_lots", "material-lots"), ("material_sublots", "material-sublots")), "material_use"),
}
_ROLES = {"requirement": ("requirements", "reqs"), "actual": ("actuals", "actuals"),
          "capability": ("capabilities", "caps")}


def _resources(prefix: str, role: str) -> tuple[F, ...]:
    """The personnel, equipment, physical asset and material requirements / actuals /
    capabilities of an owning object (IEC 62264-2, 6.2 to 6.4; reused by IEC 62264-4)."""
    plural, abbrev = _ROLES[role]
    out = []
    for res, (short, location, refs, use) in _RESOURCES.items():
        fields: tuple[F, ...] = (F("id", required=True), F("description"))
        if role == "capability":
            fields += (F("capability_type", "enum", values=CAPABILITY_TYPES), F("reason"), F("confidence_factor"))
        fields += (_spatial(),) + location()
        fields += tuple(F(n, "refs", ref=c, doc="Corresponds to") for n, c in refs)
        fields += (F(use, "enum", values=MATERIAL_USES) if res == "material" else F(use),)
        if role == "capability":
            fields += (F("start_time", "datetime"), F("end_time", "datetime"))
        fields += _QTY
        if res == "material":
            fields += _assembly()
        elif res != "personnel" and role == "requirement":
            fields += (F("equipment_level", "enum", values=EQUIPMENT_LEVELS),)
        fields += (F("assembled_from", "ids", doc=f"IDs of the {plural} in this object it is assembled from")
                   if res == "material" else
                   F("children", "ids", doc=f"IDs of the {plural} in this object it is made up of"),)
        fields += (_spec_props(),)
        if role == "requirement":
            fields += (_tests(),)
        elif role == "actual":
            fields += (F("test_results", "refs", ref="test-results", doc="Reports"),)
        out.append(F(f"{res}_{plural}", "list", table=f"{prefix}_{short}_{abbrev}", fields=fields))
    return tuple(out)


def _specs(prefix: str) -> tuple[F, ...]:
    """The parameter and resource specifications of an operations segment, for a work definition."""
    return tuple(replace(f, table=f.table.replace("op_", prefix + "_", 1))
                 for f in _SEGMENT if f.name.endswith("_specifications"))


def _period() -> tuple[F, ...]:
    return (F("start_time", "datetime"), F("end_time", "datetime"))


def _capability_head(required_type: bool = False) -> tuple[F, ...]:
    return (
        F("operations_type", "enum", required=required_type, values=OPERATIONS_TYPES),
        F("capability_type", "enum", values=CAPABILITY_TYPES),
        F("reason"), F("confidence_factor"),
    ) + _period() + (F("published_date", "datetime"),)


# ---- 6.2 Operations schedule -------------------------------------------------
_add(Collection(
    "operations-schedules", "Operations schedule", "6.2", "Operations schedule",
    _head() + (F("operations_type", "enum", values=OPERATIONS_TYPES),) + _period() + (
        F("published_date", "datetime"),
        F("schedule_state", "enum", values=SCHEDULE_STATES),
        _workflows(),
        F("operations_requests", "members", ref="operations-requests", via="operations_schedule",
          doc="Derived: operations requests of this schedule (Is made up of)"),
    ),
))
_add(Collection(
    "operations-requests", "Operations request", "6.2", "Operations schedule",
    _head() + (
        F("operations_schedule", "ref", ref="operations-schedules", doc="Schedule this request is part of"),
        F("operations_type", "enum", values=OPERATIONS_TYPES),
    ) + _period() + (
        F("priority"),
        F("request_state", "enum", values=SCHEDULE_STATES),
        F("operations_definitions", "refs", ref="operations-definitions", doc="Corresponds to"),
        F("operations_segments", "ids", doc="Operations segment IDs (Corresponds to)"),
        _workflows(),
        F("segment_requirements", "members", ref="segment-requirements", via="operations_request",
          doc="Derived: segment requirements of this request (Is made up of)"),
    ),
))
_add(Collection(
    "segment-requirements", "Segment requirement", "6.2", "Operations schedule",
    _head() + (
        F("operations_request", "ref", ref="operations-requests", doc="Request this requirement is part of"),
        F("operations_type", "enum", values=OPERATIONS_TYPES),
        F("earliest_start_time", "datetime"), F("latest_end_time", "datetime"),
        F("duration", "number"), F("duration_unit_of_measure"),
        F("segment_state", "enum", values=SCHEDULE_STATES),
    ) + _tree("segment-requirements") + (
        F("operations_definitions", "refs", ref="operations-definitions", doc="Corresponds to"),
        F("operations_segments", "ids", doc="Operations segment IDs (Corresponds to)"),
        F("process_segment", doc="Process segment ID (Corresponds to)"),
        _values_list("segment_parameters", "sreq_parameters", "Segment parameters (Contains)"),
    ) + _resources("sreq", "requirement"),
))

# ---- 6.3 Operations performance ----------------------------------------------
_add(Collection(
    "operations-performances", "Operations performance", "6.3", "Operations performance",
    _head() + (F("operations_type", "enum", values=OPERATIONS_TYPES),) + _period() + (
        F("performance_state", "enum", values=PERFORMANCE_STATES),
        F("published_date", "datetime"),
        F("operations_schedules", "refs", ref="operations-schedules", doc="References"),
        _workflows(),
        F("operations_responses", "members", ref="operations-responses", via="operations_performance",
          doc="Derived: operations responses of this performance (Is made up of)"),
    ),
))
_add(Collection(
    "operations-responses", "Operations response", "6.3", "Operations performance",
    _head() + (
        F("operations_performance", "ref", ref="operations-performances",
          doc="Performance this response is part of"),
        F("operations_type", "enum", values=OPERATIONS_TYPES),
    ) + _period() + (
        F("response_state", "enum", values=PERFORMANCE_STATES),
        F("operations_requests", "refs", ref="operations-requests", doc="Corresponds to"),
        F("operations_definitions", "refs", ref="operations-definitions", doc="Corresponds to"),
        F("operations_segments", "ids", doc="Operations segment IDs (Corresponds to)"),
        F("segment_requirements", "refs", ref="segment-requirements", doc="Corresponds to"),
        _workflows(),
        F("segment_responses", "members", ref="segment-responses", via="operations_response",
          doc="Derived: segment responses of this response (Is made up of)"),
    ),
))
_add(Collection(
    "segment-responses", "Segment response", "6.3", "Operations performance",
    _head() + (
        F("operations_response", "ref", ref="operations-responses", doc="Response this segment response is part of"),
        F("operations_type", "enum", values=OPERATIONS_TYPES),
        F("actual_start_time", "datetime"), F("actual_end_time", "datetime"),
        F("posting_date", "datetime"),
        F("segment_state", "enum", values=PERFORMANCE_STATES),
    ) + _tree("segment-responses") + (
        F("operations_definitions", "refs", ref="operations-definitions", doc="Corresponds to"),
        F("operations_segments", "ids", doc="Operations segment IDs (Corresponds to)"),
        F("process_segment", doc="Process segment ID (Corresponds to)"),
        F("operations_requests", "refs", ref="operations-requests", doc="Corresponds to"),
        F("segment_requirements", "refs", ref="segment-requirements", doc="Corresponds to"),
        F("work_responses", "refs", ref="work-responses", doc="Corresponds to (IEC 62264-4)"),
        F("job_responses", "refs", ref="job-responses", doc="Corresponds to (IEC 62264-4)"),
        _values_list("segment_data", "sresp_data", "Segment data (Contains)"),
    ) + _resources("sresp", "actual"),
))

# ---- 6.4 Operations capability -----------------------------------------------
_add(Collection(
    "operations-capabilities", "Operations capability", "6.4", "Operations capability",
    _head() + _capability_head() + _resources("opcap", "capability"),
))

# ==== IEC 62264-4 ==============================================================

def _reference(side: str) -> tuple[F, ...]:
    return (
        F(f"{side}_reference_id", doc=f"ID of the {side} resource reference"),
        F(f"{side}_resource_type", "enum", required=True, values=tuple(RESOURCE_TYPE_COLLECTIONS)),
        F(f"{side}_resource_id", required=True,
          doc="ID of the resource. Checked against the stored objects of that type, where there are any"),
        F(f"{side}_properties", "list", table=f"rrn_{side}_properties", fields=(
            F("id", required=True), F("value", "any"), F("value_unit_of_measure"), F("children", "list"),
        ), doc=f"Property values that select a subset of the {side} resource"),
    )


# ---- Part 4, 5 Resource relationship network ---------------------------------
_add(Collection(
    "resource-network-connection-types", "Resource network connection type", "5", "Resource relationship network",
    _head() + (F("published_date", "datetime"), F("type", doc="The connection type"), _plain_props()),
    part="4",
))
_add(Collection(
    "resource-relationship-networks", "Resource relationship network", "5", "Resource relationship network",
    _head() + (
        F("published_date", "datetime"),
        F("relationship_type", "enum", values=RELATIONSHIP_TYPES),
        F("relationship_form", "enum", values=RELATIONSHIP_FORMS),
        _plain_props(),
        F("connections", "list", table="rrn_connections", fields=_head() + (
            F("connection_type", "ref", required=True, ref="resource-network-connection-types", doc="Defined by"),
        ) + _reference("from") + _reference("to") + (_plain_props("connection type property"),),
          doc="Resource network connections: directed, from one resource to another"),
    ),
    part="4",
))

# ---- Workcenter (not an IEC 62264 model) -----------------------------------
_add(Collection(
    "workcenters", "Workcenter", "", "Workcenter",
    (F("id", required=True), F("name"), F("description")) + _tree("workcenters"),
    part="",
))

# ---- Part 4, 6 Work definition -----------------------------------------------
_WORK_DEFINITION = (
    F("version"),
    F("work_type", "enum", values=OPERATIONS_TYPES),
    F("duration", "number"), F("duration_unit_of_measure"),
    F("published_date", "datetime"),
)
_add(Collection(
    "work-masters", "Work master", "6", "Work definition",
    _head() + _WORK_DEFINITION + (
        F("definition_type", "enum", values=DEFINITION_TYPES),
        F("defined_by", "ref", ref="work-masters", doc="Pattern work master"),
    ) + _tree("work-masters") + (
        F("operations_definitions", "refs", ref="operations-definitions", doc="Corresponds to"),
        F("operations_segments", "ids", doc="Operations segment IDs (Corresponds to)"),
        F("process_segments", "ids", doc="Process segment IDs (Corresponds to)"),
        _workflows(),
    ) + _specs("wm"),
    part="4",
))

# ---- Part 4, 7 Work schedule -------------------------------------------------
_add(Collection(
    "work-schedules", "Work schedule", "7", "Work schedule",
    _head() + (F("work_type", "enum", values=OPERATIONS_TYPES),) + _period() + (
        F("published_date", "datetime"),
        F("schedule_state", "enum", values=SCHEDULE_STATES),
        _workflow(),
    ) + _tree("work-schedules") + (
        F("work_requests", "members", ref="work-requests", via="work_schedule",
          doc="Derived: work requests of this schedule (Is made up of)"),
    ),
    part="4",
))
_add(Collection(
    "work-requests", "Work request", "7", "Work schedule",
    _head() + (
        F("work_schedule", "ref", ref="work-schedules", doc="Schedule this request is part of"),
        F("work_type", "enum", values=OPERATIONS_TYPES),
    ) + _period() + (
        F("priority"),
        F("request_state", "enum", values=WORK_REQUEST_STATES),
        _workflow(),
    ) + _tree("work-requests") + (
        F("operations_requests", "refs", ref="operations-requests", doc="Corresponds to (IEC 62264-2)"),
        F("segment_requirements", "refs", ref="segment-requirements", doc="Corresponds to (IEC 62264-2)"),
        F("job_orders", "members", ref="job-orders", via="work_request",
          doc="Derived: job orders of this request (Is made up of)"),
    ),
    part="4",
))
_add(Collection(
    "job-orders", "Job order", "7", "Work schedule",
    _head() + (
        F("work_request", "ref", ref="work-requests", doc="Request this job order is part of"),
        F("published_date", "datetime"),
        F("work_type", "enum", values=OPERATIONS_TYPES),
        F("work_master", "ref", ref="work-masters", doc="Corresponds to"),
        F("work_master_version"),
        _workflow(),
    ) + _period() + (
        F("priority"),
        F("command", doc="Action for execution management, e.g. Start, Hold, Cancel, Abort, Stop"),
        F("command_rule", doc="Conditions under which to execute the command"),
        F("dispatch_status", "enum", values=DISPATCH_STATUSES),
        F("segment_requirements", "refs", ref="segment-requirements", doc="Corresponds to (IEC 62264-2)"),
        _values_list("job_order_parameters", "jo_parameters", "Job order parameters (Contains)"),
    ) + _resources("jo", "requirement") + (
        F("job_responses", "members", ref="job-responses", via="job_order",
          doc="Derived: job responses that report on this job order"),
    ),
    part="4",
))
_add(Collection(
    "job-lists", "Job list", "7", "Work schedule",
    _head() + (F("work_type", "enum", values=OPERATIONS_TYPES),) + _period() + (
        F("published_date", "datetime"),
        F("job_orders", "refs", ref="job-orders", doc="Is made up of"),
    ),
    part="4",
))

# ---- Part 4, 8 Work performance ----------------------------------------------
_add(Collection(
    "work-performances", "Work performance", "8", "Work performance",
    _head() + (F("work_type", "enum", values=OPERATIONS_TYPES),) + _period() + (
        F("published_date", "datetime"),
        F("work_state", "enum", values=PERFORMANCE_STATES),
        F("work_schedule", "ref", ref="work-schedules", doc="Corresponds to"),
        _workflow(),
    ) + _tree("work-performances") + (
        F("work_responses", "members", ref="work-responses", via="work_performance",
          doc="Derived: work responses of this performance (Is made up of)"),
    ),
    part="4",
))
_add(Collection(
    "work-responses", "Work response", "8", "Work performance",
    _head() + (
        F("work_performance", "ref", ref="work-performances", doc="Performance this response is part of"),
        F("work_type", "enum", values=OPERATIONS_TYPES),
    ) + _period() + (
        F("response_state", "enum", values=PERFORMANCE_STATES),
        F("work_request", "ref", ref="work-requests", doc="Corresponds to"),
        _workflow(),
    ) + _tree("work-responses") + (
        F("job_responses", "members", ref="job-responses", via="work_response",
          doc="Derived: job responses of this response (Is made up of)"),
    ),
    part="4",
))
_add(Collection(
    "job-responses", "Job response", "8", "Work performance",
    _head() + (
        F("work_response", "ref", ref="work-responses", doc="Response this job response is part of"),
        F("job_order", "ref", ref="job-orders", doc="Corresponds to"),
        F("published_date", "datetime"),
        F("work_type", "enum", values=OPERATIONS_TYPES),
    ) + _period() + (
        F("job_state", "enum", values=PERFORMANCE_STATES),
        F("work_master", "ref", ref="work-masters", doc="Corresponds to"),
        _workflow(),
        _values_list("job_response_data", "jr_data", "Job response data (Contains)"),
    ) + _resources("jr", "actual"),
    part="4",
))
_add(Collection(
    "job-response-lists", "Job response list", "8", "Work performance",
    _head() + (F("version"), F("work_type", "enum", values=OPERATIONS_TYPES)) + _period() + (
        F("job_responses", "refs", ref="job-responses", doc="Is made up of"),
    ),
    part="4",
))

# ---- Part 4, 9 and 10 Work capability, work master capability -----------------
_add(Collection(
    "work-capabilities", "Work capability", "9", "Work capability",
    _head() + _capability_head() + (
        F("work_master_capabilities", "refs", ref="work-master-capabilities", doc="Is a collection of"),
        _workflow(),
    ) + _resources("wcap", "capability"),
    part="4",
))
_add(Collection(
    "work-master-capabilities", "Work master capability", "10", "Work master capability",
    _head() + (
        F("work_masters", "refs", ref="work-masters", doc="Corresponds to"),
        _workflows(),
    ) + _capability_head(required_type=True) + _tree("work-master-capabilities")
    + _resources("wmcap", "capability"),
    part="4",
))

# ---- Part 4, 13 Work calendar ------------------------------------------------
_add(Collection(
    "work-calendar-definitions", "Work calendar definition", "13", "Work calendar",
    _head() + (
        _plain_props(),
        F("entries", "list", table="wcal_definition_entries", fields=_head() + (
            F("start_rule", doc="ISO 8601 date and time"),
            F("recurrence_time_interval_rule", doc="ISO 8601 recurrence, e.g. R/P1D"),
            F("duration_rule", doc="ISO 8601 duration, e.g. PT8H"),
            F("entry_type"),
            F("children", "ids", doc="IDs of the entries in this definition it is made up of"),
            _plain_props(),
        ), doc="Work calendar definition entries (at least one)"),
    ),
    part="4",
))
_add(Collection(
    "work-calendars", "Work calendar", "13", "Work calendar",
    _head() + (
        F("work_calendar_definition", "ref", required=True, ref="work-calendar-definitions", doc="Defined by"),
        _plain_props("work calendar definition property"),
        F("entries", "list", table="wcal_entries", fields=_head() + (
            F("start_date_time", "datetime"), F("finish_date_time", "datetime"),
            F("entry_type"),
            F("definition_entry", doc="ID of the work calendar definition entry this entry maps to"),
            F("children", "ids", doc="IDs of the entries in this calendar it is made up of"),
            _plain_props("work calendar definition entry property"),
        ), doc="Work calendar entries (at least one)"),
    ),
    part="4",
))

AREAS: tuple[str, ...] = tuple(dict.fromkeys(c.area for c in COLLECTIONS.values())) + ("enumerations",)
ACTIONS = ("read", "create", "update", "delete")


def describe() -> dict[str, Any]:
    """Machine-readable catalogue served at GET /v1/models."""

    def fdesc(f: F) -> dict[str, Any]:
        d: dict[str, Any] = {"name": f.name, "kind": f.kind}
        if f.required:
            d["required"] = True
        if f.values:
            d["values"] = list(f.values)
        if f.ref:
            d["ref"] = f.ref
        if f.enum:
            d["enumeration"] = f.enum
        if f.via:
            d["via"] = f.via
        if f.kind == "testables":
            d["object_types"] = TESTABLE_OBJECT_TYPES
        if f.fields:
            d["fields"] = [fdesc(x) for x in f.fields]
        if f.doc:
            d["doc"] = f.doc
        return d

    return {
        "collections": [
            {"collection": c.name, "object": c.object_name, "model": c.model, "area": c.area,
             "group": c.group, "part": c.part, "clause": c.clause, "fields": [fdesc(f) for f in c.fields]}
            for c in COLLECTIONS.values()
        ],
        "enumerations": [{"name": n, "title": t} for n, (t, _) in ENUMERATIONS.items()],
        "groups": [{"name": g, "models": list(m)} for g, m in GROUPS.items()],
        "areas": list(AREAS),
        "actions": list(ACTIONS),
    }
