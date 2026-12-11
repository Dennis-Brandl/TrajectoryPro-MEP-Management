"""The schedule, performance, capability, resource network and work models."""

from mission95.catalogue import COLLECTIONS, GROUPS
from mission95.schema import metadata


def ok(r, status=200):
    assert r.status_code == status, r.text
    return r.json() if r.content else None


def post(client, collection, doc, status=201):
    return ok(client.post(f"/v1/{collection}", json=doc), status)


def test_every_model_is_in_one_group_and_no_table_name_is_truncated():
    grouped = [m for models in GROUPS.values() for m in models]
    assert len(grouped) == len(set(grouped))
    assert {c.model for c in COLLECTIONS.values()} == set(grouped)
    assert max(len(name) for name in metadata.tables) <= 63
    assert len([c for c in COLLECTIONS.values() if c.part == "4" or c.clause in ("6.2", "6.3", "6.4")]) == 22
    assert not [t.name for t in metadata.tables.values() for c in t.c if "hierarchy_scope" in c.name]


def test_catalogue_reports_groups_and_parts(admin):
    models = ok(admin.get("/v1/models"))
    assert [g["name"] for g in models["groups"]] == [
        "Operations Information", "Resource Information", "Work Information"]
    by_name = {c["collection"]: c for c in models["collections"]}
    assert by_name["job-orders"]["group"] == "Work Information" and by_name["job-orders"]["part"] == "4"
    assert by_name["segment-responses"]["group"] == "Operations Information"
    assert by_name["segment-responses"]["part"] == "2"
    assert by_name["resource-relationship-networks"]["group"] == "Resource Information"
    assert "work-calendar" not in models["b2mml_areas"] and "work-schedule" in models["b2mml_areas"]


def test_who_made_it_on_which_equipment_from_which_lot(admin):
    post(admin, "personnel-classes", {"id": "W-COOK"})
    post(admin, "persons", {"id": "W-ANNA", "personnel_classes": ["W-COOK"]})
    post(admin, "equipment", {"id": "W-OVEN"})
    post(admin, "equipment", {"id": "W-OVEN-RACK-1", "parent": "W-OVEN"})
    post(admin, "material-definitions", {"id": "W-SAUCE"})
    post(admin, "material-lots", {"id": "W-SAUCE-LOT-1", "material_definition": "W-SAUCE"})
    post(admin, "material-sublots", {"id": "W-SAUCE-TUB-A", "material_lot": "W-SAUCE-LOT-1"})

    post(admin, "work-masters", {
        "id": "W-MAKE-PIZZA", "work_type": "Production", "definition_type": "instance",
        "personnel_specifications": [{"id": "COOK", "personnel_class": "W-COOK", "quantity": 1}],
        "material_specifications": [
            {"id": "SAUCE", "material_definition": "W-SAUCE", "material_use": "material consumed"}],
    })
    post(admin, "work-schedules", {"id": "W-FRIDAY", "schedule_state": "released"})
    post(admin, "work-requests", {"id": "W-ORDER-1", "work_schedule": "W-FRIDAY"})
    order = post(admin, "job-orders", {
        "id": "W-ORDER-1-PIZZA-1", "work_request": "W-ORDER-1", "work_master": "W-MAKE-PIZZA",
        "dispatch_status": "dispatched", "command": "Start",
        "job_order_parameters": [{"id": "SIZE", "value": 12, "value_unit_of_measure": "in"}],
        "equipment_requirements": [{"id": "OVEN", "equipment": ["W-OVEN"], "quantity": 1}],
        "material_requirements": [{
            "id": "SAUCE", "material_definitions": ["W-SAUCE"], "material_use": "material consumed",
            "quantity": 0.1, "quantity_unit_of_measure": "kg",
            "properties": [{"id": "MAX-AGE", "value": 3, "value_unit_of_measure": "d"}]}],
    })
    assert order["job_order_parameters"][0]["value"] == 12
    assert order["material_requirements"][0]["properties"][0]["id"] == "MAX-AGE"

    post(admin, "work-performances", {"id": "W-FRIDAY-DONE", "work_schedule": "W-FRIDAY"})
    post(admin, "work-responses", {"id": "W-ORDER-1-DONE", "work_performance": "W-FRIDAY-DONE",
                                   "work_request": "W-ORDER-1"})
    post(admin, "job-responses", {
        "id": "W-ORDER-1-PIZZA-1-DONE", "work_response": "W-ORDER-1-DONE", "job_order": "W-ORDER-1-PIZZA-1",
        "work_master": "W-MAKE-PIZZA", "job_state": "completed",
        "start_time": "2026-12-04T18:02:00Z", "end_time": "2026-12-04T18:16:00Z",
        "personnel_actuals": [{"id": "MADE-BY", "persons": ["W-ANNA"], "personnel_use": "pizza maker"}],
        "equipment_actuals": [{"id": "BAKED-ON", "equipment": ["W-OVEN-RACK-1"]}],
        "material_actuals": [{
            "id": "SAUCE", "material_sublots": ["W-SAUCE-TUB-A"], "material_use": "material consumed",
            "quantity": 0.11, "quantity_unit_of_measure": "kg"}],
        "job_response_data": [{"id": "BAKE-TEMPERATURE", "value": 285, "value_unit_of_measure": "Cel"}],
    })

    # Containers list their members without storing them.
    assert ok(admin.get("/v1/work-schedules/W-FRIDAY"))["work_requests"] == ["W-ORDER-1"]
    assert ok(admin.get("/v1/work-requests/W-ORDER-1"))["job_orders"] == ["W-ORDER-1-PIZZA-1"]
    assert ok(admin.get("/v1/job-orders/W-ORDER-1-PIZZA-1"))["job_responses"] == ["W-ORDER-1-PIZZA-1-DONE"]
    assert ok(admin.get("/v1/work-responses/W-ORDER-1-DONE"))["job_responses"] == ["W-ORDER-1-PIZZA-1-DONE"]
    assert [o["id"] for o in ok(admin.get("/v1/job-responses?job_order=W-ORDER-1-PIZZA-1"))["items"]] == [
        "W-ORDER-1-PIZZA-1-DONE"]

    # The actuals are checked references: the person, the rack and the tub must exist ...
    done = ok(admin.get("/v1/job-responses/W-ORDER-1-PIZZA-1-DONE"))
    assert done["personnel_actuals"][0]["persons"] == ["W-ANNA"]
    assert done["equipment_actuals"][0]["equipment"] == ["W-OVEN-RACK-1"]
    assert done["material_actuals"][0]["material_sublots"] == ["W-SAUCE-TUB-A"]
    bad = {**done, "personnel_actuals": [{"id": "MADE-BY", "persons": ["NOBODY"]}]}
    assert ok(admin.put("/v1/job-responses/W-ORDER-1-PIZZA-1-DONE", json=bad), 422)["error"] == "unknown_reference"
    # ... and cannot be deleted while a response refers to them.
    assert ok(admin.delete("/v1/material-sublots/W-SAUCE-TUB-A"), 409)["error"] == "in_use"
    assert ok(admin.delete("/v1/job-orders/W-ORDER-1-PIZZA-1"), 409)["error"] == "in_use"

    # A derived list sent back with the document is ignored, and a round trip changes nothing.
    again = ok(admin.put("/v1/job-orders/W-ORDER-1-PIZZA-1", json={**order, "job_responses": ["X"]}))
    assert again["job_responses"] == ["W-ORDER-1-PIZZA-1-DONE"]
    assert ok(admin.get("/v1/job-orders?job_responses=X"), 400)["error"] == "invalid"


def test_operations_schedule_performance_and_capability(admin):
    post(admin, "equipment-classes", {"id": "O-MIXER"})
    post(admin, "operations-schedules", {"id": "O-WEEK-49", "operations_type": "production"})
    post(admin, "operations-requests", {"id": "O-DOUGH", "operations_schedule": "O-WEEK-49",
                                        "request_state": "Released", "priority": "High"})
    post(admin, "segment-requirements", {
        "id": "O-DOUGH-MIX", "operations_request": "O-DOUGH", "duration": 20, "duration_unit_of_measure": "min",
        "segment_parameters": [{"id": "SPEED", "value": 2, "children": [{"id": "RAMP", "value": "slow"}]}],
        "equipment_requirements": [{"id": "MIXER", "equipment_classes": ["O-MIXER"], "equipment_level": "work unit"}],
    })
    post(admin, "segment-requirements", {"id": "O-DOUGH-REST", "operations_request": "O-DOUGH",
                                         "parent": "O-DOUGH-MIX"})
    post(admin, "operations-performances", {"id": "O-WEEK-49-P", "operations_schedules": ["O-WEEK-49"]})
    post(admin, "operations-responses", {"id": "O-DOUGH-R", "operations_performance": "O-WEEK-49-P",
                                         "operations_requests": ["O-DOUGH"]})
    post(admin, "segment-responses", {
        "id": "O-DOUGH-MIX-R", "operations_response": "O-DOUGH-R", "segment_requirements": ["O-DOUGH-MIX"],
        "segment_state": "completed", "segment_data": [{"id": "DOUGH-TEMPERATURE", "value": 24.5}],
        "equipment_actuals": [{"id": "MIXER", "equipment_classes": ["O-MIXER"]}],
    })
    assert ok(admin.get("/v1/operations-schedules/O-WEEK-49"))["operations_requests"] == ["O-DOUGH"]
    request = ok(admin.get("/v1/operations-requests/O-DOUGH"))
    assert request["segment_requirements"] == ["O-DOUGH-MIX", "O-DOUGH-REST"]
    assert request["request_state"] == "released"
    mix = ok(admin.get("/v1/segment-requirements/O-DOUGH-MIX"))
    assert mix["children"] == ["O-DOUGH-REST"]
    assert mix["segment_parameters"][0]["children"][0]["value"] == "slow"
    assert ok(admin.get("/v1/operations-responses/O-DOUGH-R"))["segment_responses"] == ["O-DOUGH-MIX-R"]
    assert ok(admin.get("/v1/segment-responses?segment_requirements=O-DOUGH-MIX"))["total"] == 1
    assert ok(admin.post("/v1/operations-requests", json={"id": "O-X", "request_state": "paused"}), 400)

    capability = post(admin, "operations-capabilities", {
        "id": "O-CAP", "capability_type": "available", "confidence_factor": "90 %",
        "equipment_capabilities": [{
            "id": "MIXERS", "capability_type": "committed", "equipment_classes": ["O-MIXER"], "quantity": 2,
            "start_time": "2026-12-07T06:00:00Z"}],
    })
    assert capability["equipment_capabilities"][0]["capability_type"] == "committed"


def test_resource_relationship_network_checks_stored_resource_types(admin):
    post(admin, "equipment", {"id": "N-OVEN"})
    post(admin, "material-definitions", {"id": "N-DOUGH"})
    post(admin, "resource-network-connection-types", {
        "id": "N-APPROVED-FOR", "type": "approved for use", "properties": [{"id": "APPROVED-ON"}]})
    connection = {
        "id": "C1", "connection_type": "N-APPROVED-FOR",
        "from_resource_type": "Equipment", "from_resource_id": "N-OVEN",
        "to_resource_type": "material definition", "to_resource_id": "N-DOUGH",
        "to_properties": [{"id": "HYDRATION", "value": "60..70", "value_unit_of_measure": "%"}],
        "properties": [{"id": "APPROVED-ON", "value": "2026-11-01", "maps_to": "APPROVED-ON"}],
    }
    net = post(admin, "resource-relationship-networks", {
        "id": "N-APPROVALS", "relationship_type": "logical", "connections": [connection]})
    assert net["connections"][0]["from_resource_type"] == "equipment"
    assert net["connections"][0]["to_properties"][0]["id"] == "HYDRATION"

    missing = {**connection, "id": "C2", "to_resource_id": "NO-SUCH-MATERIAL"}
    r = ok(admin.put("/v1/resource-relationship-networks/N-APPROVALS",
                     json={**net, "connections": [connection, missing]}), 422)
    assert r["details"] == ["connections[1].to_resource_id: material definition 'NO-SUCH-MATERIAL' does not exist"]
    # Process segments are not stored here, so the ID of one is accepted as given.
    segment = {**connection, "id": "C3", "to_resource_type": "process segment", "to_resource_id": "PS-BAKE"}
    ok(admin.put("/v1/resource-relationship-networks/N-APPROVALS", json={**net, "connections": [segment]}))
    assert ok(admin.delete("/v1/resource-network-connection-types/N-APPROVED-FOR"), 409)["error"] == "in_use"


def test_work_definition_capability_and_calendar(admin):
    post(admin, "work-masters", {"id": "F-PATTERN", "definition_type": "pattern"})
    post(admin, "work-masters", {"id": "F-TOP", "defined_by": "F-PATTERN", "process_segments": ["PS-TOP"]})
    post(admin, "work-masters", {"id": "F-BAKE", "parent": "F-TOP",
                                 "material_specifications": [{"id": "DOUGH", "material_use": "material consumed"}]})
    assert ok(admin.get("/v1/work-masters/F-TOP"))["children"] == ["F-BAKE"]
    post(admin, "work-master-capabilities", {"id": "F-TOP-CAP", "work_masters": ["F-TOP"],
                                             "operations_type": "production", "capability_type": "available"})
    post(admin, "work-capabilities", {"id": "F-CAP", "work_master_capabilities": ["F-TOP-CAP"]})
    assert ok(admin.post("/v1/work-master-capabilities", json={"id": "F-X"}), 400)["details"] == [
        "operations_type: required"]

    post(admin, "work-calendar-definitions", {
        "id": "F-SHIFTS", "entries": [{"id": "EVENING", "start_rule": "2026-01-01T16:00:00", "duration_rule": "PT7H",
                                       "recurrence_time_interval_rule": "R/P1D", "entry_type": "shift"}]})
    calendar = post(admin, "work-calendars", {
        "id": "F-DECEMBER", "work_calendar_definition": "F-SHIFTS",
        "entries": [{"id": "DEC-04-EVENING", "definition_entry": "EVENING", "entry_type": "shift",
                     "start_date_time": "2026-12-04T16:00:00Z", "finish_date_time": "2026-12-04T23:00:00Z"}]})
    assert calendar["entries"][0]["finish_date_time"].startswith("2026-12-04T23:00")


def test_removed_models_are_gone():
    for name in ("work-directives", "workflow-specifications", "workflow-specification-node-types",
                 "workflow-specification-connection-types", "work-alerts", "work-alert-definitions"):
        assert name not in COLLECTIONS
        assert name.replace("-", "_") not in metadata.tables
    assert not [c.name for t in metadata.tables.values() for c in t.c
                if "work_directive" in c.name or "workflow_specification" in c.name]


WORKFLOW_IDS = ("operations-definitions", "operations-schedules", "operations-requests", "operations-performances",
                "operations-responses", "work-masters", "work-master-capabilities")
WORKFLOW_ID = ("work-schedules", "work-requests", "job-orders", "work-performances", "work-responses",
               "job-responses", "work-capabilities")


def test_trajectorypro_workflow_ids(admin):
    for name in WORKFLOW_IDS:
        assert "workflow_id" not in metadata.tables[name.replace("-", "_")].c
        extra = {"operations_type": "production"} if name in ("operations-definitions", "work-master-capabilities") else {}
        doc = post(admin, name, {"id": f"WF-{name}", "workflow_ids": ["Bake pizza", "Clean oven"], **extra})
        assert doc["workflow_ids"] == ["Bake pizza", "Clean oven"]
        # Filtering on a list attribute finds the objects that hold the value.
        assert [x["id"] for x in ok(admin.get(f"/v1/{name}?workflow_ids=Clean oven"))["items"]] == [f"WF-{name}"]
        assert post(admin, name, {"id": f"WF-NONE-{name}", **extra})["workflow_ids"] == []
    for name in WORKFLOW_ID:
        assert "workflow_ids" not in metadata.tables[name.replace("-", "_")].c
        # A TrajectoryPro workflow is not stored here, so any ID is accepted.
        doc = post(admin, name, {"id": f"WF-{name}", "workflow_id": "Bake pizza"})
        assert doc["workflow_id"] == "Bake pizza"
        assert ok(admin.patch(f"/v1/{name}/WF-{name}", json={"workflow_id": None}))["workflow_id"] is None
    assert ok(admin.post("/v1/job-orders", json={"id": "WF-BAD", "workflow_id": ["a", "b"]}), 400)


def test_workcenter_hierarchy(admin):
    post(admin, "workcenters", {"id": "WC-KITCHEN", "name": "Kitchen", "description": "Everything behind the counter"})
    post(admin, "workcenters", {"id": "WC-OVENS", "name": "Ovens", "parent": "WC-KITCHEN"})
    post(admin, "workcenters", {"id": "WC-PREP", "name": "Prep", "parent": "WC-KITCHEN"})
    kitchen = ok(admin.get("/v1/workcenters/WC-KITCHEN"))
    assert (kitchen["name"], kitchen["parent"], sorted(kitchen["children"])) == ("Kitchen", None, ["WC-OVENS", "WC-PREP"])
    assert [x["id"] for x in ok(admin.get("/v1/workcenters?parent=null&q=WC-"))["items"]] == ["WC-KITCHEN"]
    assert [x["id"] for x in ok(admin.get("/v1/workcenters?q=Oven"))["items"]] == ["WC-OVENS"]   # q searches names
    assert ok(admin.post("/v1/workcenters", json={"id": "WC-X", "parent": "WC-NOWHERE"}), 422)
    assert ok(admin.delete("/v1/workcenters/WC-KITCHEN"), 409)["error"] == "in_use"
    models = {c["collection"]: c for c in ok(admin.get("/v1/models"))["collections"]}
    assert (models["workcenters"]["group"], models["workcenters"]["part"]) == ("Resource Information", "")
