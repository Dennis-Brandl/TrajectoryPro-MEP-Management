"""B2MML V7.0 import and export, exercised with the pizza-shop sample."""

import io
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient

from mission95 import b2mml

SAMPLE = Path(__file__).resolve().parents[2] / "samples" / "pizza-shop"
B = "{http://www.mesa.org/xml/B2MML}"
X = "{http://www.mesa.org/xml/B2MML-AllExtensions}"


def ok(r, status=200):
    assert r.status_code == status, r.text
    return r.json() if r.content else None


def files():
    return {"files": [{"name": f.name, "content": f.read_text(encoding="utf-8")} for f in sorted(SAMPLE.glob("*.xml"))]}


def test_dry_run_reports_but_stores_nothing(admin):
    report = ok(admin.post("/v1/b2mml?dry_run=true", json=files()))
    assert report["dry_run"] and report["created"]["material-lots"] == 10
    assert admin.get("/v1/persons/TONY-BELL").status_code == 404


def test_sample_imports_whatever_the_file_order(admin):
    # equipment.xml refers to physical assets and test specifications that come in later files
    report = ok(admin.post("/v1/b2mml", json=files()))
    assert report["warnings"] == []
    assert report["created"] == {
        "operational-location-classes": 2, "operational-locations": 5, "personnel-classes": 4, "persons": 4,
        "equipment-classes": 5, "equipment": 10, "physical-asset-classes": 2, "physical-assets": 4,
        "equipment-asset-mappings": 3, "material-classes": 7, "material-definitions": 9, "material-lots": 10,
        "material-sublots": 2, "test-specifications": 4, "test-results": 3, "operations-material-bills": 1,
        "operations-definitions": 1,
        "work-schedules": 1, "work-requests": 3, "job-orders": 4,
        "work-performances": 1, "work-responses": 3, "job-responses": 4,
    }
    assert report["updated"] == {} and report["unchanged"] == {}


def test_the_tracking_questions_can_be_answered(admin):
    # Which sublot of sauce is in the order, which rack was used, who made it: the job order of a pizza
    # has the pizza's ID, and its job response holds the answers as references to the stored objects.
    order = ok(admin.get("/v1/job-orders/ORDER-1042-PIZZA-1"))
    assert order["work_request"] == "ORDER-1042" and order["job_responses"] == ["ORDER-1042-PIZZA-1-DONE"]
    assert ok(admin.get("/v1/work-requests/ORDER-1042"))["job_orders"] == ["ORDER-1042-PIZZA-1", "ORDER-1042-PIZZA-2"]
    done = ok(admin.get("/v1/job-responses/ORDER-1042-PIZZA-1-DONE"))
    assert done["work_response"] == "ORDER-1042-DONE" and done["job_state"] == "completed"
    assert {a["id"]: a["persons"] for a in done["personnel_actuals"]} == {"MADE-BY": ["TONY-BELL"]}
    assert {a["id"]: a["equipment"] for a in done["equipment_actuals"]} == {
        "TABLE": ["PREP-TABLE-1"], "BAKED-ON": ["OVEN-1-RACK-2"]}
    used = {a["id"]: a for a in done["material_actuals"]}
    assert used["SAUCE"]["material_sublots"] == ["SAUCE-LOT-S5521-TUB-A"]
    assert (used["SAUCE"]["material_use"], used["SAUCE"]["quantity"]) == ("material consumed", 0.09)
    assert used["PIZZA"]["material_lots"] == ["ORDER-1042-PIZZA-1"] and used["PIZZA"]["material_use"] == "material produced"
    assert {d["id"]: d["value"] for d in done["job_response_data"]}["BAKE-TEMPERATURE"] == 290
    # A person, rack or tub named in a response cannot be deleted from under it.
    assert ok(admin.delete("/v1/persons/TONY-BELL"), 409)["error"] == "in_use"
    performance = ok(admin.get("/v1/work-performances/SHOP-2026-12-04-DONE"))
    assert performance["work_schedule"] == "SHOP-2026-12-04" and len(performance["work_responses"]) == 3
    dough = ok(admin.get("/v1/job-responses/MIX-DOUGH-20261203-DONE"))
    assert dough["equipment_actuals"][0]["equipment"] == ["MIXER-1"]
    # The pizza lot keeps its genealogy, and no longer carries the maker and rack as text.
    pizza = ok(admin.get("/v1/material-lots/ORDER-1042-PIZZA-1"))
    assert pizza["assembled_from_sublots"] == ["SAUCE-LOT-S5521-TUB-A"]
    assert [p["id"] for p in pizza["properties"]] == ["ORDER"]
    assert ok(admin.get("/v1/material-sublots/SAUCE-LOT-S5521-TUB-A"))["material_lot"] == "SAUCE-LOT-S5521"
    assert ok(admin.get("/v1/equipment/OVEN-1-RACK-2"))["parent"] == "OVEN-1"
    assert "OVEN-OPERATOR" in ok(admin.get("/v1/persons/TONY-BELL"))["personnel_classes"]
    # and the other way round: every pizza that used a given tub of sauce
    used = ok(admin.get("/v1/material-lots", params={"assembled_from_sublots": "SAUCE-LOT-S5521-TUB-B"}))
    assert [p["id"] for p in used["items"]] == ["ORDER-1043-PIZZA-1"]


def test_import_details(admin):
    person = ok(admin.get("/v1/persons/SAM-OKAFOR"))
    assert person["status"] == "on leave" and person["name"] == "Sam Okafor"
    oven = ok(admin.get("/v1/equipment/OVEN-1"))
    assert oven["children"] == ["OVEN-1-RACK-1", "OVEN-1-RACK-2", "OVEN-1-RACK-3"]
    assert oven["equipment_level"] == "work unit" and oven["physical_asset"] == "ASSET-OVEN-A"
    assert oven["operational_location_type"] == "operational location"
    assert oven["properties"][0]["value"] == 350 and oven["properties"][0]["maps_to"] == "MAX-TEMPERATURE"
    mapping = ok(admin.get("/v1/equipment-asset-mappings/OVEN-1--ASSET-OVEN-A"))
    assert mapping["start_time"].startswith("2024-03-01")
    # an untyped TestableObjectID is resolved to the kind of object it names
    spec = ok(admin.get("/v1/test-specifications/SAUCE-RECEIVING-CHECK"))
    assert spec["testable_objects"] == [{"object_type": "material definition", "object_id": "PIZZA-SAUCE-CLASSIC"}]
    assert spec["physical_sample_required"] == "no" and spec["test_sample_size"] == 1
    result = ok(admin.get("/v1/test-results/MUSH-LOT-U1182-RECEIVING"))
    assert result["test_specification"] == "CHILLED-RECEIVING-CHECK"
    assert result["testable_objects"] == [{"object_type": "material lot", "object_id": "MUSH-LOT-U1182"}]
    make = ok(admin.get("/v1/operations-definitions/MAKE-PIZZA-PEPPERONI-12IN"))
    assert make["produces"] == ["PIZZA-PEPPERONI-12IN"]
    bake = make["segments"][1]
    assert (bake["duration"], bake["duration_unit_of_measure"]) == (7, "min")
    assert bake["equipment_specifications"][0]["equipment_class"] == "OVEN-RACK"
    assert make["segment_dependencies"][0] == {
        "id": "BAKE-AFTER-TOP", "description": None, "from_segment": "BAKE", "to_segment": "TOP",
        "dependency_type": "after end", "dependency_factor": None, "dependency_factor_unit_of_measure": None}
    bill = ok(admin.get("/v1/operations-material-bills/BOM-PIZZA-PEPPERONI-12IN"))
    assert bill["items"][1]["material_definitions"] == ["PIZZA-SAUCE-CLASSIC"] and bill["items"][1]["quantity"] == 90


def test_importing_again_changes_nothing(admin):
    report = ok(admin.post("/v1/b2mml", json=files()))
    assert report["created"] == {} and report["updated"] == {}
    assert sum(report["unchanged"].values()) == report["objects"]
    assert ok(admin.get("/v1/persons/TONY-BELL"))["revision"] == 1


def test_export_follows_the_schema_and_nests(admin):
    r = admin.get("/v1/b2mml/role-based-equipment")
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/xml")
    root = ET.fromstring(r.content)
    assert root.tag == B + "EquipmentInformation"
    oven = next(e for e in root.findall(B + "Equipment") if e.findtext(B + "ID") == "OVEN-1")
    assert [c.findtext(B + "ID") for c in oven.findall(B + "EquipmentChild")] == [
        "OVEN-1-RACK-1", "OVEN-1-RACK-2", "OVEN-1-RACK-3"]
    assert oven.findtext(B + "EquipmentLevel") == "WorkUnit"
    assert oven.findtext(X + "Status") == "in use"
    assert oven.find(B + "OperationalLocation").findtext(B + "LocationType") == "Operational Location"
    # children are in the sequence the schema gives, extension elements last
    order = b2mml.ORDER["EquipmentType"]
    std = [c.tag[len(B):] for c in oven if c.tag.startswith(B)]
    assert std == sorted(std, key=order.__getitem__)
    assert list(oven)[-1].tag.startswith(X)

    lots = ET.fromstring(admin.get("/v1/b2mml/material").content)
    sauce = next(e for e in lots.findall(B + "MaterialLot") if e.findtext(B + "ID") == "SAUCE-LOT-S5521")
    assert len(sauce.findall(B + "MaterialSubLot")) == 2
    assets = ET.fromstring(admin.get("/v1/b2mml/physical-asset").content)
    assert len(assets.findall(f"{B}PhysicalAsset/{B}EquipmentAssetMapping")) >= 3
    assert admin.get("/v1/b2mml/no-such-area").status_code == 404


def test_everything_in_the_database_round_trips(admin):
    """Export all areas, import the export: nothing may differ, including what the other tests stored."""
    archive = admin.get("/v1/b2mml")
    assert archive.status_code == 200
    names = zipfile.ZipFile(io.BytesIO(archive.content)).namelist()
    assert [n for n in names if "/" not in n] == [f"{a}.xml" for a, (info, _) in b2mml.DOCUMENTS.items() if info]
    # Work schedule and work performance have no information document: one file per top-level object.
    folders = {n.rsplit("-", 1)[0] for n in names if "/" in n}
    assert {"work-schedule/WorkSchedule-SHOP-2026-12-04", "work-performance/WorkPerformance-SHOP-2026-12-04-DONE"} <= folders
    assert not [n for n in folders if "ORDER-1042" in n]      # requests and orders are inside their schedule
    report = ok(admin.post("/v1/b2mml", content=archive.content, headers={"Content-Type": "application/zip"}))
    assert report["warnings"] == []
    assert report["created"] == {} and report["updated"] == {}, report
    assert report["objects"] == sum(report["unchanged"].values()) > 80


def test_import_merges_and_leaves_absent_attributes_alone(admin):
    xml = f"""<Person xmlns="{B[1:-1]}"><ID>PRIYA-NAIR</ID><Description>Now signed off on the ovens</Description>
              <PersonnelClassID>PIZZA-MAKER</PersonnelClassID><PersonnelClassID>OVEN-OPERATOR</PersonnelClassID>
              <HierarchyScope><EquipmentID>X</EquipmentID></HierarchyScope></Person>"""
    report = ok(admin.post("/v1/b2mml", content=xml, headers={"Content-Type": "application/xml"}))
    assert report["updated"] == {"persons": 1}
    assert report["warnings"] == ["Person/HierarchyScope: not stored, ignored"]
    priya = ok(admin.get("/v1/persons/PRIYA-NAIR"))
    assert priya["personnel_classes"] == ["PIZZA-MAKER", "OVEN-OPERATOR"]
    assert priya["status"] == "active" and priya["name"] == "Priya Nair" and len(priya["properties"]) == 1


def test_transaction_messages_and_status_case(admin):
    xml = f"""<SyncMaterialInformation xmlns="{B[1:-1]}"><ApplicationArea><CreationDateTime>2026-12-04T13:00:00Z</CreationDateTime></ApplicationArea>
      <DataArea><Sync/><MaterialInformation><MaterialLot><ID>MUSH-LOT-U1182</ID><Status>Quarantined</Status>
      <Disposition>Closed</Disposition></MaterialLot></MaterialInformation></DataArea></SyncMaterialInformation>"""
    ok(admin.post("/v1/b2mml", content=xml, headers={"Content-Type": "application/xml"}))
    lot = ok(admin.get("/v1/material-lots/MUSH-LOT-U1182"))
    assert lot["status"] == "quarantined" and lot["disposition"] == "closed" and lot["quantity"] == 2


def test_a_failed_import_changes_nothing(admin):
    xml = f"""<PersonnelInformation xmlns="{B[1:-1]}"><ID>X</ID>
      <Person><ID>NEW-HIRE</ID><PersonnelClassID>PIZZA-MAKER</PersonnelClassID></Person>
      <Person><ID>GHOST</ID><PersonnelClassID>NO-SUCH-CLASS</PersonnelClassID></Person></PersonnelInformation>"""
    r = admin.post("/v1/b2mml", content=xml, headers={"Content-Type": "application/xml"})
    assert r.status_code == 422 and r.json()["error"] == "import_failed"
    assert any("GHOST" in d and "NO-SUCH-CLASS" in d for d in r.json()["details"])
    assert admin.get("/v1/persons/NEW-HIRE").status_code == 404
    assert admin.get("/v1/persons/GHOST").status_code == 404


def test_bad_documents_are_refused(admin):
    def post(body):
        return admin.post("/v1/b2mml", content=body, headers={"Content-Type": "application/xml"})

    assert post("<Person><ID>").status_code == 400
    assert post("<Recipe><ID>X</ID></Recipe>").status_code == 400
    bomb = '<!DOCTYPE x [<!ENTITY a "aaaa">]><Person xmlns="http://www.mesa.org/xml/B2MML"><ID>&a;</ID></Person>'
    assert post(bomb).status_code == 400
    assert post(f'<Person xmlns="{B[1:-1]}"><Description>no id</Description></Person>').status_code == 400


def test_import_needs_write_permission(app, admin):
    viewer = next(r for r in ok(admin.get("/api/admin/roles")) if r["name"] == "Viewer")
    key = ok(admin.post("/api/admin/api-keys", json={"name": "b2mml-viewer", "role_id": viewer["id"]}), 201)["key"]
    client = TestClient(app, headers={"Authorization": f"Bearer {key}"})
    assert client.get("/v1/b2mml/personnel").status_code == 200
    xml = f'<Person xmlns="{B[1:-1]}"><ID>TONY-BELL</ID><Description>changed</Description></Person>'
    assert client.post("/v1/b2mml", content=xml, headers={"Content-Type": "application/xml"}).status_code == 403
    assert ok(admin.get("/v1/persons/TONY-BELL"))["description"] != "changed"


def test_work_schedule_and_performance_nest_and_unnest(admin):
    """Requests and orders are written inside their schedule; ones that belong to nothing are documents of their own."""
    def post(collection, doc):
        return ok(admin.post(f"/v1/{collection}", json=doc), 201)

    post("work-schedules", {"id": "B-WEEK"})
    post("work-schedules", {"id": "B-MONDAY", "parent": "B-WEEK", "schedule_state": "released"})
    post("work-requests", {"id": "B-REQ", "work_schedule": "B-MONDAY", "priority": "High"})
    post("work-requests", {"id": "B-REQ-PART", "work_schedule": "B-MONDAY", "parent": "B-REQ", "priority": "2"})
    post("job-orders", {
        "id": "B-JOB", "work_request": "B-REQ-PART", "dispatch_status": "pending", "command": "Hold",
        "workflow_id": "Bake pizza",
        "job_order_parameters": [{"id": "P", "value": 1.5, "children": [{"id": "Q", "value": "x"}]}],
        "equipment_requirements": [
            {"id": "LINE", "equipment": ["OVEN-1"], "equipment_level": "work unit", "children": ["RACK"],
             "properties": [{"id": "MAX-TEMPERATURE", "value": 300, "quantity": 1, "maps_to": "MAX-TEMPERATURE"}]},
            {"id": "RACK", "equipment_classes": ["OVEN-RACK"], "test_specifications": ["SAUCE-RECEIVING-CHECK"]}],
        "material_requirements": [
            {"id": "KIT", "assembly_type": "logical", "assembled_from": ["PART"]},
            {"id": "PART", "material_lots": ["MOZZ-LOT-M7710"], "material_use": "consumable"}],
    })
    post("job-orders", {"id": "B-LOOSE-JOB", "priority": "urgent"})
    post("job-lists", {"id": "B-LIST", "job_orders": ["B-JOB", "B-LOOSE-JOB"]})
    post("job-responses", {
        "id": "B-LOOSE-RESPONSE", "job_order": "B-LOOSE-JOB", "job_state": "held",
        "physical_asset_actuals": [{"id": "A", "physical_assets": ["ASSET-OVEN-A"], "test_results": ["MUSH-LOT-U1182-RECEIVING"]}],
    })
    post("job-response-lists", {"id": "B-RESPONSES", "version": "2", "job_responses": ["B-LOOSE-RESPONSE"]})

    archive = admin.get("/v1/b2mml/work-schedule")
    assert archive.headers["content-type"] == "application/zip"
    z = zipfile.ZipFile(io.BytesIO(archive.content))
    docs = {n.split("/")[1].rsplit("-", 1)[0]: ET.fromstring(z.read(n)) for n in z.namelist()}
    assert {"WorkSchedule-SHOP-2026-12-04", "WorkSchedule-B-WEEK", "JobOrder-B-LOOSE-JOB", "JobList-B-LIST"} <= set(docs)
    assert not {"WorkSchedule-B-MONDAY", "WorkRequest-B-REQ", "JobOrder-B-JOB"} & set(docs)
    week = docs["WorkSchedule-B-WEEK"]
    job = week.find(f"{B}WorkScheduleChild/{B}WorkRequest/{B}WorkRequestChild/{B}JobOrder")
    assert job.findtext(f"{B}ID") == "B-JOB" and job.findtext(f"{B}DispatchStatus") == "Pending"
    assert job.findtext(f"{X}WorkflowID") == "Bake pizza"
    request = week.find(f"{B}WorkScheduleChild/{B}WorkRequest")
    assert request.find(f"{B}Priority") is None and request.findtext(f"{X}Priority") == "High"   # not a number
    assert request.findtext(f"{B}WorkRequestChild/{B}Priority") == "2"
    assert job.findtext(f"{B}EquipmentRequirement/{B}EquipmentRequirementChild/{B}ID") == "RACK"
    assert job.findtext(f"{B}MaterialRequirement/{B}AssemblyRequirement/{B}MaterialLotID") == "MOZZ-LOT-M7710"
    assert [e.findtext(f"{B}ID") for e in docs["JobList-B-LIST"].findall(f"{B}JobOrder")] == ["B-JOB", "B-LOOSE-JOB"]
    assert docs["JobOrder-B-LOOSE-JOB"].findtext(f"{X}Priority") == "urgent"

    report = ok(admin.post("/v1/b2mml", content=admin.get("/v1/b2mml").content,
                           headers={"Content-Type": "application/zip"}))
    assert report["warnings"] == []
    assert report["created"] == {} and report["updated"] == {}, report

    # Into an empty place: a nested child request is put in its parent's schedule.
    for collection, oid in (("job-lists", "B-LIST"), ("job-orders", "B-JOB"), ("work-requests", "B-REQ-PART")):
        ok(admin.delete(f"/v1/{collection}/{oid}"), 204)
    report = ok(admin.post("/v1/b2mml", content=z.read(next(n for n in z.namelist() if "B-WEEK" in n)),
                           headers={"Content-Type": "application/xml"}))
    assert report["created"] == {"work-requests": 1, "job-orders": 1}
    part = ok(admin.get("/v1/work-requests/B-REQ-PART"))
    assert (part["parent"], part["work_schedule"], part["job_orders"]) == ("B-REQ", "B-MONDAY", ["B-JOB"])
    again = ok(admin.get("/v1/job-orders/B-JOB"))
    assert again["workflow_id"] == "Bake pizza"
    assert again["equipment_requirements"][0]["children"] == ["RACK"]
    assert again["equipment_requirements"][0]["properties"][0]["quantity"] == 1
    assert again["job_order_parameters"][0]["children"][0]["value"] == "x"
