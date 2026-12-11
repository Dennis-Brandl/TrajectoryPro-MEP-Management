"""Regression tests for the defects found in the review before distribution."""

import base64
import io
import json
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import pytest
from sqlalchemy import inspect, text

from mission95 import b2mml
from mission95.migrate import migrate
from mission95.validation import normalize

ROOT = Path(__file__).resolve().parents[2]


def post(admin, collection, **doc):
    r = admin.post(f"/v1/{collection}", json=doc)
    assert r.status_code == 201, r.text
    return r


# ---- deleting what others refer to by text -------------------------------------

def test_delete_is_refused_while_referenced_by_text(admin):
    post(admin, "operational-locations", id="RF-KITCHEN")
    post(admin, "equipment", id="RF-OVEN")
    post(admin, "material-lots", id="RF-LOT", storage_location="RF-KITCHEN", storage_location_type="operational location")
    post(admin, "material-lots", id="RF-LOT-2", storage_location="RF-OVEN", storage_location_type="equipment")
    post(admin, "material-lots", id="RF-LOT-3", storage_location="RF-OVEN", storage_location_type="description")
    post(admin, "test-specifications", id="RF-TS", testable_objects=[{"object_type": "equipment", "object_id": "RF-OVEN"}])

    r = admin.delete("/v1/operational-locations/RF-KITCHEN")
    assert r.status_code == 409 and r.json()["error"] == "in_use" and "RF-LOT" in r.json()["message"]
    assert admin.delete("/v1/equipment/RF-OVEN").status_code == 409
    # The lot can still be changed, which is what the refusal protects.
    assert admin.patch("/v1/material-lots/RF-LOT", json={"quantity": 1}).status_code == 200

    assert admin.delete("/v1/material-lots/RF-LOT").status_code == 204
    assert admin.delete("/v1/operational-locations/RF-KITCHEN").status_code == 204
    assert admin.delete("/v1/material-lots/RF-LOT-2").status_code == 204
    assert admin.delete("/v1/equipment/RF-OVEN").status_code == 409          # the test specification
    assert admin.delete("/v1/test-specifications/RF-TS").status_code == 204
    assert admin.delete("/v1/equipment/RF-OVEN").status_code == 204          # a free-text location does not count


def test_an_object_that_refers_to_itself_can_be_deleted(admin):
    post(admin, "equipment", id="RF-SELF")
    r = admin.patch("/v1/equipment/RF-SELF", json={"operational_location": "RF-SELF", "operational_location_type": "equipment"})
    if r.status_code == 200:                 # only where the type list allows it
        assert admin.delete("/v1/equipment/RF-SELF").status_code == 204
    else:
        assert admin.delete("/v1/equipment/RF-SELF").status_code == 204


# ---- bad input is the client's error --------------------------------------------

@pytest.mark.parametrize("query", ["quantity=abc", "quantity=NaN", "quantity=1e999999999"])
def test_bad_filter_values_are_400(admin, query):
    r = admin.get(f"/v1/material-lots?{query}")
    assert r.status_code == 400 and "bad filter value" in r.json()["message"], r.text


def test_filters_compare_by_type(admin):
    post(admin, "material-lots", id="RF-Q", quantity=2.5)
    assert [x["id"] for x in admin.get("/v1/material-lots?quantity=2.50").json()["items"]] == ["RF-Q"]
    assert admin.get("/v1/equipment-asset-mappings?start_time=tomorrow").status_code == 400
    assert admin.get("/v1/equipment-asset-mappings?start_time=2026-01-01T00:00:00").status_code == 200


def test_list_of_things_that_are_not_objects_is_400(admin):
    r = admin.post("/v1/equipment", json={"id": "RF-BAD", "properties": ["a", "b"]})
    assert r.status_code == 400 and any("expected an object" in d for d in r.json()["details"])
    errors: list[str] = []
    normalize(b2mml.COLLECTIONS["equipment"].fields, {"id": "E", "properties": ["a", "b", {"id": "x"}, {"id": "x"}]}, "", errors, [])
    assert any("duplicate id 'x'" in e for e in errors)


@pytest.mark.parametrize("value", ["NaN", "Infinity", "-Infinity", '{"a": [1, NaN]}'])
def test_values_json_cannot_hold_are_400(admin, value):
    body = '{"id": "RF-NAN", "properties": [{"id": "p", "value": %s}]}' % value
    r = admin.post("/v1/equipment", content=body, headers={"Content-Type": "application/json"})
    assert r.status_code == 400 and any("NaN and Infinity" in d for d in r.json()["details"]), r.text


def test_a_body_that_is_too_large_is_refused_before_it_is_read(anon, admin):
    big = b"x" * (11 * 1024 * 1024)
    r = admin.post("/v1/equipment", content=big, headers={"Content-Type": "application/json"})
    assert r.status_code == 413 and r.json()["error"] == "too_large"
    # Without a Content-Length the body is counted as it arrives.
    r = admin.post("/v1/equipment", content=iter([big[:6000000], big[6000000:]]), headers={"Content-Type": "application/json"})
    assert r.status_code == 413
    # The import authenticates before it reads.
    assert anon.post("/v1/b2mml", content=b"<x/>").status_code == 401


# ---- sign-in ---------------------------------------------------------------------

def test_usernames_that_differ_only_in_case_clash(admin):
    user = {"username": "RfAlice", "password": "correct-horse-battery", "roles": []}
    created = admin.post("/api/admin/users", json=user)
    assert created.status_code == 201
    r = admin.post("/api/admin/users", json={**user, "username": "rfalice"})
    assert r.status_code == 409 and "RfAlice" in r.json()["message"]
    # The user's own name can change case.
    uid = created.json()["id"]
    assert admin.put(f"/api/admin/users/{uid}", json={"username": "rfALICE", "roles": []}).status_code == 200
    assert admin.delete(f"/api/admin/users/{uid}").status_code == 204


# ---- protected location types ------------------------------------------------------

def test_location_types_the_code_depends_on_are_protected(admin):
    name = "storage-location-types"
    values = {v["value"]: v for v in admin.get(f"/v1/enumerations/{name}").json()}
    for value in ("operational location", "equipment", "physical asset"):
        r = admin.put(f"/v1/enumerations/{name}/{value}", json={**values[value], "value": "Renamed"})
        assert r.status_code == 409 and r.json()["error"] == "protected", r.text
        assert admin.delete(f"/v1/enumerations/{name}/{value}").status_code == 409
    # Its description and order can still change, and the other values are free.
    edited = {**values["operational location"], "description": "An operational location of the site"}
    assert admin.put(f"/v1/enumerations/{name}/operational location", json=edited).status_code == 200
    assert admin.post(f"/v1/enumerations/{name}", json={"value": "rf shelf"}).status_code == 201
    assert admin.put(f"/v1/enumerations/{name}/rf shelf", json={"value": "rf rack"}).status_code == 200
    assert admin.delete(f"/v1/enumerations/{name}/rf rack").status_code == 204
    # "equipment" is an ordinary value of a status list.
    assert admin.post("/v1/enumerations/person-statuses", json={"value": "equipment"}).status_code == 201
    assert admin.delete("/v1/enumerations/person-statuses/equipment").status_code == 204


# ---- migration ---------------------------------------------------------------------

def test_migration_adds_what_an_older_database_lacks():
    """In a schema of its own: it takes tables away, which would leave the other tests' database short."""
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine

    from conftest import ADMIN, URL
    from mission95.app import _url, create_app

    if not URL:
        pytest.skip("MISSION95_TEST_DATABASE_URL is not set")
    plain = create_engine(_url(URL))
    with plain.begin() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS migration_test CASCADE"))
        conn.execute(text("CREATE SCHEMA migration_test"))
    plain.dispose()
    app = create_app(URL + ("&" if "?" in URL else "?") + "options=-csearch_path%3Dmigration_test", static_dir="no-such-dir")
    engine = app.state.engine
    admin = TestClient(app)
    assert admin.post("/api/auth/setup", json=ADMIN).status_code == 200

    assert migrate(engine) == []                                   # nothing to do on a current database
    post(admin, "operations-definitions", id="RF-OD", operations_type="production")
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE operations_definitions DROP COLUMN workflow_ids"))
        conn.execute(text("ALTER TABLE material_lots DROP COLUMN status"))          # a lookup: foreign key and index
        conn.execute(text("ALTER TABLE material_lots DROP COLUMN disposition"))     # an enum: check constraint
        conn.execute(text("DROP INDEX app_user_username_lower"))
        conn.execute(text("DROP TABLE enum_person_statuses CASCADE"))
        conn.execute(text("DELETE FROM app_role_permission WHERE area = 'personnel'"))
        for table in ("persons", "personnel_classes"):
            conn.execute(text(f"DROP TABLE {table} CASCADE"))

    changes = migrate(engine)
    assert {"column operations_definitions.workflow_ids", "column material_lots.status", "column material_lots.disposition",
            "enumeration person-statuses", "area personnel", "table persons"} <= set(changes), changes
    insp = inspect(engine)
    assert "app_user_username_lower" in {i["name"] for i in insp.get_indexes("app_user", schema="migration_test")}
    assert any(fk["constrained_columns"] == ["status"] for fk in insp.get_foreign_keys("material_lots", schema="migration_test"))
    assert admin.get("/v1/operations-definitions/RF-OD").json()["workflow_ids"] == []
    assert [v["value"] for v in admin.get("/v1/enumerations/person-statuses").json()] == ["active", "on leave", "inactive"]
    post(admin, "material-lots", id="RF-MIG", status="available", disposition="planned")
    assert admin.post("/v1/material-lots", json={"id": "RF-MIG-2", "status": "no such status"}).status_code == 422
    with engine.begin() as conn:
        assert conn.execute(text("SELECT count(*) FROM app_role_permission p JOIN app_role r ON r.id = p.role_id "
                                 "WHERE r.name = 'Viewer' AND p.area = 'personnel'")).scalar() == 1
        with pytest.raises(Exception):                              # the check constraint is back
            with conn.begin_nested():
                conn.execute(text("UPDATE material_lots SET disposition = 'nonsense' WHERE id = 'RF-MIG'"))
    assert migrate(engine) == []
    engine.dispose()
    plain = create_engine(_url(URL))
    with plain.begin() as conn:
        conn.execute(text("DROP SCHEMA migration_test CASCADE"))
    plain.dispose()


# ---- B2MML ---------------------------------------------------------------------------

@pytest.mark.parametrize("value, unit, expected", [
    (2, "h", "PT2H"), (1.5, "h", "PT1H30M"), (-2, "min", "-PT2M"), (0.5, "min", "PT30S"), (1.25, "s", "PT1.25S"),
    (1.5, "d", "P1DT12H"), (3, "day", "P3D"), (90.5, "min", "PT1H30M30S"), (2, "fortnight", None), (None, "h", None),
])
def test_durations_are_valid_xsd(value, unit, expected):
    assert b2mml._iso_duration(value, unit) == expected


def test_a_finder_zip_imports(admin):
    xml = admin.get("/v1/b2mml/operational-location").content
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("locations.XML", xml)
        z.writestr("__MACOSX/._locations.XML", b"\x00\x05\x16\x07 not xml")
        z.writestr("folder/._other.xml", b"\x00\x05\x16\x07")
    assert [n for n, _ in b2mml._files([("a.zip", archive.getvalue())])] == ["locations.XML"]
    r = admin.post("/v1/b2mml?dry_run=true", content=archive.getvalue(), headers={"Content-Type": "application/zip"})
    assert r.status_code == 200, r.text


def test_files_keep_their_own_encoding(admin):
    post(admin, "operational-locations", id="RF-CAFE", description="Café")
    xml = admin.get("/v1/b2mml/operational-location").content.decode("utf-8")
    assert "Café" in xml
    for encoding in ("utf-16", "iso-8859-1"):
        data = ET.tostring(ET.fromstring(xml), encoding=encoding, xml_declaration=True)
        assert "Café".encode("utf-8") not in data
        body = {"files": [{"name": "locations.xml", "content_base64": base64.b64encode(data).decode()}]}
        report = admin.post("/v1/b2mml", json=body)
        assert report.status_code == 200, report.text
        assert admin.get("/v1/operational-locations/RF-CAFE").json()["description"] == "Café"
    assert admin.post("/v1/b2mml", json={"files": [{"name": "x", "content_base64": "not base64!"}]}).status_code == 400
    # The web page sends the bytes, not decoded text.
    page = (ROOT / "frontend" / "src" / "B2mml.tsx").read_text(encoding="utf-8")
    assert "content_base64" in page and "f.text()" not in page


def test_a_status_named_like_an_alias_round_trips(admin):
    assert admin.post("/v1/enumerations/material-lot-statuses", json={"value": "consumed"}).status_code == 201
    post(admin, "material-lots", id="RF-USED", status="consumed")
    xml = admin.get("/v1/b2mml/material").content
    r = admin.post("/v1/b2mml", content=xml, headers={"Content-Type": "application/xml"})
    assert r.status_code == 200, r.text
    assert admin.get("/v1/material-lots/RF-USED").json()["status"] == "consumed"
    doc = {"storage_location_type": "OperationalLocationID", "status": "Consumed"}
    values = {"storage-location-types": {"operational location": "operational location"},
              "material-lot-statuses": {"consumed": "consumed"}}
    b2mml._fix_lookups(b2mml.COLLECTIONS["material-lots"].fields, doc, values)
    assert doc == {"storage_location_type": "operational location", "status": "consumed"}


def test_numbers_xml_can_hold_but_json_cannot_stay_text():
    def value(text, dtype="double"):
        el = ET.fromstring(f'<Value xmlns="{b2mml.NS}"><ValueString>{text}</ValueString><DataType>{dtype}</DataType></Value>')
        return b2mml._unvalue(el, False)[0]
    assert (value("NaN"), value("INF"), value("1e400"), value("1.5"), value("2")) == ("NaN", "INF", "1e400", 1.5, 2)


def test_segments_in_a_cycle_are_exported(admin):
    post(admin, "operations-definitions", id="RF-LOOP", operations_type="production", segments=[
        {"id": "A", "children": ["B"]}, {"id": "B", "children": ["A"]}, {"id": "C", "children": ["D"]}, {"id": "D"}])
    xml = admin.get("/v1/b2mml/operations-definition").content
    root = ET.fromstring(xml)
    ns = {"b": b2mml.NS}
    od = next(o for o in root.findall("b:OperationsDefinition", ns) if o.findtext("b:ID", namespaces=ns) == "RF-LOOP")
    ids = [e.text for e in od.iter(f"{{{b2mml.NS}}}ID")]
    assert {"A", "B", "C", "D"} <= set(ids)
    assert [s.findtext("b:ID", namespaces=ns) for s in od.findall("b:OperationsSegment", ns)] == ["C", "A"]
    assert admin.delete("/v1/operations-definitions/RF-LOOP").status_code == 204


def test_two_periods_of_one_mapping_are_both_imported(admin):
    post(admin, "equipment", id="RF-E")
    post(admin, "physical-assets", id="RF-A")
    post(admin, "equipment-asset-mappings", id="RF-TEMPLATE", equipment="RF-E", physical_asset="RF-A",
         start_time="2026-01-01T00:00:00+00:00", end_time="2026-03-31T00:00:00+00:00")
    xml = admin.get("/v1/b2mml/physical-asset").content.decode("utf-8")
    assert admin.delete("/v1/equipment-asset-mappings/RF-TEMPLATE").status_code == 204
    root = ET.fromstring(xml)
    parent, mapping = next((p, m) for p in root.iter() for m in p if m.tag.endswith("EquipmentAssetMapping")
                           and "RF-TEMPLATE" in ET.tostring(m, encoding="unicode"))
    for el in list(mapping):                        # as another tool writes it: no ID
        if "RF-TEMPLATE" in (el.text or ""):
            mapping.remove(el)
    second = ET.fromstring(ET.tostring(mapping, encoding="unicode").replace("2026-01-01", "2026-06-01").replace("2026-03-31", "2026-09-30"))
    parent.insert(list(parent).index(mapping) + 1, second)
    data = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    assert b"RF-TEMPLATE" not in data

    def mine():
        items = admin.get("/v1/equipment-asset-mappings?equipment=RF-E").json()["items"]
        return sorted((m["id"], m["start_time"][:10]) for m in items)

    r = admin.post("/v1/b2mml", content=data, headers={"Content-Type": "application/xml"})
    assert r.status_code == 200, r.text + data.decode()
    assert mine() == [("RF-E--RF-A", "2026-01-01"), ("RF-E--RF-A--2", "2026-06-01")], r.text + data.decode()
    assert mine() == [("RF-E--RF-A", "2026-01-01"), ("RF-E--RF-A--2", "2026-06-01")]
    r = admin.post("/v1/b2mml", content=data, headers={"Content-Type": "application/xml"})      # and again: nothing new
    assert r.status_code == 200 and not r.json()["created"].get("equipment-asset-mappings") and mine() == [("RF-E--RF-A", "2026-01-01"), ("RF-E--RF-A--2", "2026-06-01")]


# ---- actions ---------------------------------------------------------------------------

def test_action_arithmetic_is_decimal_and_lists_may_be_lists():
    sys.path.insert(0, str(ROOT / "actions"))
    ns: dict = {}
    exec(compile((ROOT / "actions" / "common" / "mission95_client.py").read_text(encoding="utf-8"), "client", "exec"), ns)  # noqa: S102
    assert ns["parse_list"](["A", "B"]) == (["A", "B"], True)
    assert ns["id_list"](["A", 2, ""]) == ["A", "2"]
    amount = ns["positive_number"]({"Quantity": "0.8"}, "Quantity")
    assert ns["as_text"](amount + ns["positive_number"]({"Quantity": "0.1"}, "Quantity") - amount) == "0.1"
    assert [ns["as_text"](ns["positive_number"]({"Q": v}, "Q")) for v in ("2.50", "1e3", "10")] == ["2.5", "1000", "10"]
    for bad in ("abc", "NaN", "Infinity", "0", "-1"):
        with pytest.raises(ValueError):
            ns["positive_number"]({"Q": bad}, "Q")


def test_a_number_the_database_cannot_hold_is_400(admin):
    r = admin.post("/v1/material-lots", content='{"id": "RF-HUGE", "quantity": 1e999999}', headers={"Content-Type": "application/json"})
    assert r.status_code == 400, r.text
    r = admin.post("/v1/material-lots", json={"id": "RF-HUGE", "quantity": "1e999999"})
    assert r.status_code == 400 and admin.get("/v1/material-lots/RF-HUGE").status_code == 404
