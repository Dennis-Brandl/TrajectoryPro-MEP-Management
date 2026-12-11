from fastapi.testclient import TestClient

from mission95.catalogue import COLLECTIONS
from mission95.schema import NODES, metadata


def ok(r, status=200):
    assert r.status_code == status, r.text
    return r.json() if r.content else None


# ---- schema ------------------------------------------------------------------

def test_no_hierarchy_scope_anywhere():
    for table in metadata.tables.values():
        assert not [c for c in table.c if "hierarchy_scope" in c.name], table.name


def test_parent_on_every_collection_with_children():
    with_parent = {name for name, n in NODES.items() if "parent" in n.table.c}
    assert with_parent == {
        "operational-location-classes", "operational-locations", "equipment-classes", "equipment",
        "physical-asset-classes", "physical-assets", "test-specifications", "test-results",
        # IEC 62264-2 6.2/6.3 and IEC 62264-4
        "segment-requirements", "segment-responses", "work-masters", "work-schedules",
        "work-requests", "work-performances", "work-responses", "work-master-capabilities",
        # not in the standard
        "workcenters",
    }


def test_statuses_and_location_types_are_enumeration_foreign_keys():
    def target(collection, column):
        (fk,) = NODES[collection].table.c[column].foreign_keys
        return fk.column.table.name

    assert target("persons", "status") == "enum_person_statuses"
    assert target("equipment", "status") == "enum_equipment_statuses"
    assert target("physical-assets", "status") == "enum_physical_asset_statuses"
    assert target("material-lots", "status") == "enum_material_lot_statuses"
    assert target("material-sublots", "status") == "enum_material_lot_statuses"
    assert target("persons", "operational_location_type") == "enum_operational_location_types"
    assert target("physical-assets", "physical_location_type") == "enum_physical_location_types"
    assert target("material-lots", "storage_location_type") == "enum_storage_location_types"


# ---- accounts ----------------------------------------------------------------

def test_requires_sign_in(anon):
    assert anon.get("/v1/equipment").status_code == 401
    assert anon.get("/v1/models").status_code == 401
    assert anon.get("/health").status_code == 200


def test_setup_refused_once_an_admin_exists(admin, anon):
    r = anon.post("/api/auth/setup", json={"username": "x", "password": "another-long-password"})
    assert r.status_code == 409


def test_wrong_password(admin, anon):
    assert anon.post("/api/auth/login", json={"username": "admin", "password": "nope"}).status_code == 401


def test_roles_limit_what_a_user_can_do(app, admin):
    role = ok(admin.post("/api/admin/roles", json={
        "name": "Material clerk", "permissions": {"material": ["read", "create"]}}), 201)
    ok(admin.post("/api/admin/users", json={
        "username": "clerk", "password": "clerk-password-1", "roles": [role["id"]]}), 201)
    clerk = TestClient(app)
    ok(clerk.post("/api/auth/login", json={"username": "clerk", "password": "clerk-password-1"}))

    ok(clerk.post("/v1/material-classes", json={"id": "RBAC-MC"}), 201)
    assert clerk.put("/v1/material-classes/RBAC-MC", json={"description": "x"}).status_code == 403
    assert clerk.delete("/v1/material-classes/RBAC-MC").status_code == 403
    assert clerk.get("/v1/equipment").status_code == 403
    assert clerk.get("/api/admin/users").status_code == 403
    assert clerk.post("/v1/enumerations/person-statuses", json={"value": "x"}).status_code == 403
    assert ok(clerk.get("/api/auth/status"))["user"]["permissions"] == {"material": ["create", "read"]}

    # Deactivating the account ends its session.
    user = next(u for u in ok(admin.get("/api/admin/users")) if u["username"] == "clerk")
    ok(admin.put(f"/api/admin/users/{user['id']}", json={**user, "is_active": False}))
    assert clerk.get("/v1/material-classes").status_code == 401


def test_last_admin_cannot_be_removed(admin):
    me = next(u for u in ok(admin.get("/api/admin/users")) if u["username"] == "admin")
    assert admin.put(f"/api/admin/users/{me['id']}", json={**me, "is_admin": False}).status_code == 409
    assert admin.delete(f"/api/admin/users/{me['id']}").status_code == 409
    assert ok(admin.get("/api/auth/status"))["user"]["is_admin"] is True


def test_api_key_carries_its_role(app, admin):
    viewer = next(r for r in ok(admin.get("/api/admin/roles")) if r["name"] == "Viewer")
    created = ok(admin.post("/api/admin/api-keys", json={"name": "autopilot", "role_id": viewer["id"]}), 201)
    assert "key" not in ok(admin.get("/api/admin/api-keys"))[0]
    service = TestClient(app, headers={"Authorization": f"Bearer {created['key']}"})
    ok(service.get("/v1/equipment"))
    assert service.post("/v1/equipment", json={"id": "KEY-EQ"}).status_code == 403
    assert service.get("/api/admin/users").status_code == 403
    assert TestClient(app, headers={"Authorization": "Bearer m95_wrong"}).get("/v1/equipment").status_code == 401
    ok(admin.delete(f"/api/admin/api-keys/{created['id']}"), 204)
    assert service.get("/v1/equipment").status_code == 401


# ---- CRUD --------------------------------------------------------------------

def test_every_collection_round_trips_a_minimal_object(admin):
    ok(admin.post("/v1/material-lots", json={"id": "MIN-LOT"}), 201)
    ok(admin.post("/v1/equipment", json={"id": "MIN-EQ"}), 201)
    ok(admin.post("/v1/physical-assets", json={"id": "MIN-PA"}), 201)
    extra = {
        "equipment-asset-mappings": {"equipment": "MIN-EQ", "physical_asset": "MIN-PA"},
        "material-sublots": {"material_lot": "MIN-LOT"},
        "operations-definitions": {"operations_type": "production"},
        "work-master-capabilities": {"operations_type": "production"},
        "work-calendars": {"work_calendar_definition": "MIN-work-calendar-definitions"},
    }
    for name in COLLECTIONS:
        body = {"id": f"MIN-{name}", "description": "minimal", **extra.get(name, {})}
        created = ok(admin.post(f"/v1/{name}", json=body), 201)
        assert created["revision"] == 1
        assert ok(admin.get(f"/v1/{name}/MIN-{name}")) == created
        # What GET returns can be PUT straight back.
        assert ok(admin.put(f"/v1/{name}/MIN-{name}", json=created))["revision"] == 2
        assert ok(admin.get(f"/v1/{name}?q=MIN-{name}"))["total"] == 1


def test_nested_properties_references_and_filters(admin):
    ok(admin.post("/v1/equipment-classes", json={
        "id": "Filler", "equipment_level": "Work Unit",
        "properties": [{"id": "Speed", "property_type": "class type", "value": 120, "value_unit_of_measure": "bpm",
                        "children": [{"id": "Min", "value": 60}, {"id": "Max", "value": 180,
                                                                  "children": [{"id": "Alarm", "value": 190}]}]}],
    }), 201)
    eq = ok(admin.post("/v1/equipment", json={
        "id": "FILL-01", "equipment_level": "work unit", "status": "available",
        "equipment_classes": ["Filler"],
        "spatial_definition": {"value": "POINT(1 2)", "format": "wkt"},
        "properties": [{"id": "Speed", "value": "118", "maps_to": "Speed"}],
    }), 201)
    assert eq["spatial_definition"]["format"] == "WKT"
    cls = ok(admin.get("/v1/equipment-classes/Filler"))
    assert cls["equipment_level"] == "work unit"
    assert cls["properties"][0]["children"][1]["children"][0] == {
        "id": "Alarm", "description": None, "property_type": None, "value": 190,
        "value_unit_of_measure": None, "children": []}

    assert [e["id"] for e in ok(admin.get("/v1/equipment?equipment_classes=Filler"))["items"]] == ["FILL-01"]
    assert ok(admin.get("/v1/equipment?status=available&equipment_level=work unit"))["total"] == 1
    assert admin.get("/v1/equipment?nonsense=1").status_code == 400

    # Replacing drops the parts that are no longer in the document.
    eq["properties"] = []
    assert ok(admin.put("/v1/equipment/FILL-01", json=eq))["properties"] == []
    # PATCH merges top-level attributes.
    patched = ok(admin.patch("/v1/equipment/FILL-01", json={"status": "in use"}))
    assert patched["status"] == "in use" and patched["equipment_classes"] == ["Filler"]


def test_validation_and_reference_errors(admin):
    r = admin.post("/v1/equipment", json={"id": "BAD", "equipment_level": "planet", "bogus": 1,
                                          "hierarchy_scope": {"equipment_id": "X"}})
    assert r.status_code == 400
    assert len(r.json()["details"]) == 3
    assert admin.post("/v1/equipment", json={"description": "no id"}).status_code == 400
    assert admin.post("/v1/equipment", json={"id": "BAD", "status": "exploded"}).status_code == 422
    assert admin.post("/v1/equipment", json={"id": "BAD", "equipment_classes": ["Nope"]}).status_code == 422
    assert admin.post("/v1/equipment", json={"id": "BAD", "physical_asset": "Nope"}).status_code == 422
    assert admin.post("/v1/equipment", json={"id": "FILL-01"}).status_code == 409
    assert admin.get("/v1/equipment/BAD").status_code == 404
    assert admin.get("/v1/nonsense").status_code == 404
    # An object that is still referenced cannot be deleted.
    r = admin.delete("/v1/equipment-classes/Filler")
    assert r.status_code == 409 and r.json()["error"] == "in_use"


def test_stale_update_is_refused(admin):
    ok(admin.post("/v1/persons", json={"id": "E1", "name": "Ada", "status": "active"}), 201)
    ok(admin.put("/v1/persons/E1", json={"name": "Ada L."}, headers={"If-Match": "1"}))
    r = admin.put("/v1/persons/E1", json={"name": "Old"}, headers={"If-Match": "1"})
    assert r.status_code == 409 and r.json()["error"] == "stale"


def test_parent_and_children(admin):
    for i in ("SITE", "AREA-A", "AREA-B", "LINE-1"):
        ok(admin.post("/v1/operational-locations", json={"id": i}), 201)
    ok(admin.patch("/v1/operational-locations/AREA-A", json={"parent": "SITE"}))
    # Children can also be set from the parent's side.
    site = ok(admin.patch("/v1/operational-locations/SITE", json={"children": ["AREA-A", "AREA-B"]}))
    assert site["children"] == ["AREA-A", "AREA-B"] and site["parent"] is None
    assert ok(admin.get("/v1/operational-locations/AREA-B"))["parent"] == "SITE"
    ok(admin.patch("/v1/operational-locations/LINE-1", json={"parent": "AREA-A"}))

    roots = ok(admin.get("/v1/operational-locations?parent=null"))["items"]
    assert "SITE" in [r["id"] for r in roots] and "AREA-A" not in [r["id"] for r in roots]
    assert [r["id"] for r in ok(admin.get("/v1/operational-locations?parent=SITE"))["items"]] == ["AREA-A", "AREA-B"]

    # Dropping a child from the list clears its parent.
    ok(admin.patch("/v1/operational-locations/SITE", json={"children": ["AREA-A"]}))
    assert ok(admin.get("/v1/operational-locations/AREA-B"))["parent"] is None

    assert admin.patch("/v1/operational-locations/SITE", json={"parent": "LINE-1"}).status_code == 422
    assert admin.patch("/v1/operational-locations/SITE", json={"children": ["SITE"]}).status_code == 422
    assert admin.patch("/v1/operational-locations/SITE", json={"parent": "Nope"}).status_code == 422
    assert admin.delete("/v1/operational-locations/SITE").status_code == 409  # still has a child
    assert ok(admin.get("/v1/operational-locations/SITE"))["parent"] is None


def test_location_must_exist_when_its_type_says_so(admin):
    lot = {"id": "LOT-LOC", "storage_location": "Shelf 9", "storage_location_type": "operational location"}
    r = admin.post("/v1/material-lots", json=lot)
    assert r.status_code == 422 and "Shelf 9" in r.json()["details"][0]
    ok(admin.post("/v1/material-lots", json={**lot, "storage_location_type": "description"}), 201)
    ok(admin.put("/v1/material-lots/LOT-LOC", json={**lot, "storage_location": "SITE"}))
    ok(admin.put("/v1/material-lots/LOT-LOC", json={
        **lot, "storage_location": "FILL-01", "storage_location_type": "equipment"}))


def test_test_specification_and_result(admin):
    ok(admin.post("/v1/material-definitions", json={"id": "SYRUP"}), 201)
    spec = ok(admin.post("/v1/test-specifications", json={
        "id": "TS-BRIX", "version": "1", "physical_sample_required": "yes", "test_sample_size": 0.25,
        "effective_start_date": "2026-01-01T00:00:00Z",
        "testable_objects": [{"object_type": "material definition", "object_id": "SYRUP"}],
        "properties": [{"id": "BrixMin", "value": 10.5}],
        "criteria": [{"id": "pass", "sequence": 1, "expression": "Brix >= BrixMin", "result": "pass"},
                     {"id": "fail", "sequence": 2, "result": "fail"}],
        "evaluated_properties": [{"id": "Brix", "property_id": "Brix"}],
    }), 201)
    assert spec["test_sample_size"] == 0.25
    assert spec["effective_start_date"].startswith("2026-01-01T00:00:00")
    assert [c["id"] for c in spec["criteria"]] == ["pass", "fail"]
    r = admin.post("/v1/test-specifications", json={
        "id": "TS-X", "testable_objects": [{"object_type": "person", "object_id": "ghost"}]})
    assert r.status_code == 422
    ok(admin.put("/v1/material-definitions/SYRUP", json={"test_specifications": ["TS-BRIX"]}))
    result = ok(admin.post("/v1/test-results", json={
        "id": "TR-1", "test_specification": "TS-BRIX", "evaluated_criterion_result": "pass",
        "testable_objects": [{"object_type": "material definition", "object_id": "SYRUP"}],
        "property_measurements": [{"id": "M1", "value": 11.2, "evaluated_property": "Brix"}],
    }), 201)
    assert result["property_measurements"][0]["value"] == 11.2
    assert ok(admin.get("/v1/test-results?test_specification=TS-BRIX"))["total"] == 1


def test_operations_definition_with_segments(admin):
    ok(admin.post("/v1/material-definitions", json={"id": "FG-LEMON"}), 201)
    ok(admin.post("/v1/personnel-classes", json={"id": "Operator"}), 201)
    ok(admin.post("/v1/operations-material-bills", json={
        "id": "BOM-LEMON",
        "items": [{"id": "1", "material_definitions": ["SYRUP"], "quantity": 2, "quantity_unit_of_measure": "L",
                   "assembled_from": [{"id": "1.1", "material_definitions": ["SYRUP"]}]}],
    }), 201)
    body = {
        "id": "PD-LEMON", "operations_type": "production", "version": "A",
        "operations_material_bills": ["BOM-LEMON"],
        "segments": [{
            "id": "Fill", "duration": 30, "duration_unit_of_measure": "min", "children": ["Cap"],
            "parameter_specifications": [{"id": "Temp", "value": 4, "children": [{"id": "Tol", "value": 1}]}],
            "personnel_specifications": [{
                "id": "Op", "personnel_class": "Operator", "quantity": 1,
                "properties": [{"id": "Shift", "value": "day", "children": [{"id": "Hours", "value": 8}]}]}],
            "equipment_specifications": [{"id": "Filler", "equipment": "FILL-01", "test_specifications": ["TS-BRIX"],
                                          "operational_location": "SITE",
                                          "operational_location_type": "operational location"}],
            "material_specifications": [
                {"id": "In", "material_definition": "SYRUP", "material_use": "material consumed", "quantity": 2},
                {"id": "Out", "material_definition": "FG-LEMON", "material_use": "Material Produced",
                 "assembled_from": ["In"]}],
        }, {"id": "Cap"}],
        "segment_dependencies": [{"id": "D1", "from_segment": "Fill", "to_segment": "Cap",
                                  "dependency_type": "after end"}],
    }
    d = ok(admin.post("/v1/operations-definitions", json=body), 201)
    assert d["produces"] == ["FG-LEMON"]
    fill = d["segments"][0]
    assert fill["children"] == ["Cap"]
    assert fill["parameter_specifications"][0]["children"][0]["id"] == "Tol"
    assert fill["personnel_specifications"][0]["properties"][0]["children"][0]["value"] == 8
    assert fill["equipment_specifications"][0]["test_specifications"] == ["TS-BRIX"]
    assert fill["material_specifications"][1]["assembled_from"] == ["In"]
    assert "hierarchy_scope" not in fill
    assert ok(admin.get("/v1/operations-definitions?produces=FG-LEMON"))["total"] == 1
    bill = ok(admin.get("/v1/operations-material-bills/BOM-LEMON"))
    assert bill["items"][0]["assembled_from"][0]["material_definitions"] == ["SYRUP"]

    body["segments"][0]["material_specifications"][0]["material_definition"] = "ghost"
    assert admin.put("/v1/operations-definitions/PD-LEMON", json=body).status_code == 422
    assert ok(admin.get("/v1/operations-definitions/PD-LEMON"))["revision"] == 1   # rolled back
    ok(admin.delete("/v1/operations-definitions/PD-LEMON"), 204)
    ok(admin.delete("/v1/operations-material-bills/BOM-LEMON"), 204)


def test_history(admin):
    ok(admin.post("/v1/persons", json={"id": "H1", "name": "A"}), 201)
    ok(admin.patch("/v1/persons/H1", json={"name": "B"}))
    ok(admin.delete("/v1/persons/H1"), 204)
    h = ok(admin.get("/v1/persons/H1/history"))
    assert [(e["operation"], e["actor"], e["revision"]) for e in h] == [
        ("delete", "admin", None), ("update", "admin", 2), ("create", "admin", 1)]
    assert h[1]["doc"]["name"] == "B"


# ---- enumerations ------------------------------------------------------------

def test_enumerations_are_editable(admin):
    all_ = ok(admin.get("/v1/enumerations"))
    assert set(all_) == {
        "operational-location-types", "physical-location-types", "storage-location-types",
        "material-lot-statuses", "physical-asset-statuses", "equipment-statuses", "person-statuses"}
    ok(admin.post("/v1/enumerations/person-statuses", json={"value": "suspended", "sort_order": 99}), 201)
    assert admin.post("/v1/enumerations/person-statuses", json={"value": "suspended"}).status_code == 409
    ok(admin.post("/v1/persons", json={"id": "E2", "status": "suspended"}), 201)

    r = admin.delete("/v1/enumerations/person-statuses/suspended")
    assert r.status_code == 409 and r.json()["error"] == "in_use"
    # Renaming a value carries through to the objects that use it.
    ok(admin.put("/v1/enumerations/person-statuses/suspended", json={"value": "on suspension"}))
    assert ok(admin.get("/v1/persons/E2"))["status"] == "on suspension"
    ok(admin.patch("/v1/persons/E2", json={"status": None}))
    ok(admin.delete("/v1/enumerations/person-statuses/on suspension"), 204)
    assert "on suspension" not in [v["value"] for v in ok(admin.get("/v1/enumerations/person-statuses"))]
    assert admin.get("/v1/enumerations/nonsense").status_code == 404
