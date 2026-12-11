"""The Mama Jane's sample loads, and says what the example in Mission Commander and Designer says.

Loaded in a transaction that is rolled back, so the other tests never see it.
"""

from pathlib import Path

import pytest

from mission95 import repo
from mission95.catalogue import COLLECTIONS
from mission95.loader import load_documents
from mission95.repo import ApiError

SAMPLE = Path(__file__).resolve().parents[2] / "samples" / "mama-janes" / "mama-janes.json"
COUNTER = "589bdf50-398e-40df-802d-1cc0cb74a32a"
MAKE = "c22a084b-a62f-441c-9cda-c97e7c096b84"


@pytest.fixture()
def conn(app):
    with app.state.engine.connect() as c:
        tx = c.begin()
        yield c
        tx.rollback()


def get(conn, collection, oid):
    return repo.get(conn, COLLECTIONS[collection], oid)


def items(conn, collection, **params):
    return [x["id"] for x in repo.list_objects(conn, COLLECTIONS[collection], {**params, "limit": "1000"})["items"]]


def test_mama_janes_sample(conn):
    report = load_documents(conn, [(SAMPLE.name, SAMPLE.read_bytes())], "test")
    assert report["objects"] == 104

    shop = get(conn, "workcenters", "MAMA-JANES-FIRST-SHOP")
    assert (shop["name"], shop["parent"]) == ("Mama Jane's First Pizza Shop", "MAMA-JANES")
    assert sorted(shop["children"]) == ["MAMA-JANES-FIRST-SHOP-COUNTER", "MAMA-JANES-FIRST-SHOP-KITCHEN"]

    assert sorted(items(conn, "persons", personnel_classes="Order Taker")) == [
        "aaron", "george", "jane", "john", "johnny"]
    assert sorted(get(conn, "equipment", "Oven")["children"]) == [f"Oven Slot {n}" for n in range(1, 5)]

    # Each workflow is found from its ID.
    assert items(conn, "work-masters", workflow_ids=MAKE) == ["WM-MAKE-AND-COOK"]
    assert items(conn, "operations-definitions", workflow_ids=COUNTER) == ["OD-COUNTER-ORDER"]
    assert len(items(conn, "job-orders", workflow_id=MAKE)) == 5
    assert get(conn, "operations-schedules", "OPS-SCHEDULE-2026-12-07")["workflow_ids"] == [COUNTER, MAKE]

    # Prices follow the Calculate Price script: size + crust extra + 0.50 a topping.
    costs = {r["id"]: next(d["value"] for d in r["job_response_data"] if d["id"] == "Cost")
             for r in (get(conn, "job-responses", f"ORDER-{n}-COUNTER-DONE") for n in range(101, 106))}
    assert costs == {"ORDER-101-COUNTER-DONE": "4.00", "ORDER-102-COUNTER-DONE": "8.83",
                     "ORDER-103-COUNTER-DONE": "7.66", "ORDER-104-COUNTER-DONE": "7.50",
                     "ORDER-105-COUNTER-DONE": "6.00"}

    order = get(conn, "work-requests", "ORDER-102")
    assert sorted(order["job_orders"]) == ["ORDER-102-COUNTER", "ORDER-102-PIZZA"]
    made = get(conn, "job-responses", "ORDER-102-PIZZA-DONE")
    assert made["equipment_actuals"][2]["equipment"] == ["Oven Slot 2"]

    # The test lots load on top of it: 12 lots with two sublots each, and 4 assemblies.
    lots = SAMPLE.with_name("test-lots.json")
    report = load_documents(conn, [(lots.name, lots.read_bytes())], "test")
    assert report["created"] == {"material-lots": 16, "material-sublots": 24}
    assert len(items(conn, "material-sublots", material_lot="LOT-BOX-001")) == 2
    pizza = get(conn, "material-lots", "PIZZA-LOT-003")
    assert pizza["assembled_from_lots"] == ["LOT-ONIONS-001"]
    assert pizza["assembled_from_sublots"] == ["LOT-CRUST-DETROIT-001-A", "LOT-EXTRACHEESE-001-B", "LOT-BOX-001-B"]
    assert len(items(conn, "material-lots", q="PIZZA-LOT-")) == 4

    # Loading again replaces every object and creates none.
    again = load_documents(conn, [(SAMPLE.name, SAMPLE.read_bytes())], "test")
    assert again["created"] == {} and sum(again["replaced"].values()) == 104


def test_load_names_the_bad_object(conn):
    bad = b'{"workcenters": [{"id": "WC-A", "parent": "WC-NOWHERE"}]}'
    with pytest.raises(ApiError) as e:
        load_documents(conn, [("bad.json", bad)], "test")
    assert e.value.message.startswith("bad.json: workcenters 'WC-A':")
    with pytest.raises(ApiError, match="unknown collection 'work-alerts'"):
        load_documents(conn, [("old.json", b'{"work-alerts": []}')], "test")
