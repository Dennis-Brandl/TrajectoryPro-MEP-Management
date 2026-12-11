"""Write test-lots.json: material lots, sublots and assemblies for trying the Mission 95 actions.

    python samples/mama-janes/generate_test_lots.py

Load it after mama-janes.json, which has the material definitions and locations it refers to.
Everything here is made up: 12 ingredient and packaging lots, each split into two sublots,
and 4 pizzas assembled from them.
"""

import json
from pathlib import Path

KITCHEN = {"storage_location": "FIRST-SHOP-KITCHEN", "storage_location_type": "operational location"}

# id, material definition, description, quantity, unit, status
LOTS = [
    ("LOT-CRUST-THIN-001", "CRUST-THIN", "Thin crust dough balls", 40, "each", "available"),
    ("LOT-CRUST-NEWYORK-001", "CRUST-NEWYORK", "New York crust dough balls", 30, "each", "available"),
    ("LOT-CRUST-DETROIT-001", "CRUST-DETROIT", "Detroit crust dough, panned", 20, "each", "available"),
    ("LOT-CRUST-CHICAGO-001", "CRUST-CHICAGO", "Chicago deep dish dough", 20, "each", "quarantined"),
    ("LOT-PEPPERONI-001", "TOPPING-PEPPERONI", "Sliced pepperoni", 6, "kg", "available"),
    ("LOT-PEPPERONI-002", "TOPPING-PEPPERONI", "Sliced pepperoni, older delivery", 1.5, "kg", "expired"),
    ("LOT-EXTRACHEESE-001", "TOPPING-EXTRACHEESE", "Shredded mozzarella", 10, "kg", "available"),
    ("LOT-MUSHROOMS-001", "TOPPING-MUSHROOMS", "Sliced mushrooms", 4, "kg", "available"),
    ("LOT-ONIONS-001", "TOPPING-ONIONS", "Diced onions", 3, "kg", "available"),
    ("LOT-SAUSAGE-001", "TOPPING-SAUSAGE", "Italian sausage", 5, "kg", "on hold"),
    ("LOT-BOX-001", "PIZZA-BOX", "Pizza boxes", 200, "each", "available"),
    ("LOT-LABEL-001", "BOX-LABEL", "Box labels, one roll", 500, "each", "available"),
]

# id, pizza definition, description, parts (lots and sublots)
PIZZAS = [
    ("PIZZA-LOT-001", "PIZZA-SMALL", "Small thin crust with pepperoni",
     ["LOT-CRUST-THIN-001-A", "LOT-PEPPERONI-001-A", "LOT-BOX-001-A", "LOT-LABEL-001-A"]),
    ("PIZZA-LOT-002", "PIZZA-LARGE", "Large New York with extra cheese and mushrooms",
     ["LOT-CRUST-NEWYORK-001-A", "LOT-EXTRACHEESE-001-A", "LOT-MUSHROOMS-001-A", "LOT-BOX-001-A",
      "LOT-LABEL-001-A"]),
    ("PIZZA-LOT-003", "PIZZA-MEDIUM", "Medium Detroit with onions and extra cheese",
     ["LOT-CRUST-DETROIT-001-A", "LOT-ONIONS-001", "LOT-EXTRACHEESE-001-B", "LOT-BOX-001-B"]),
    ("PIZZA-LOT-004", "PIZZA-LARGE", "Large thin crust, plain, not boxed yet",
     ["LOT-CRUST-THIN-001-B", "LOT-EXTRACHEESE-001"]),
]


def main() -> None:
    lots, sublots = [], []
    for oid, definition, description, quantity, unit, status in LOTS:
        lots.append({"id": oid, "description": description, "material_definition": definition, "status": status,
                     "disposition": "unrestricted" if status == "available" else "restricted",
                     "quantity": quantity, "quantity_unit_of_measure": unit, **KITCHEN})
        # Sublot A is the part in use at the stations (a quarter), B is the rest in storage.
        for suffix, share, where in (("A", 0.25, "in use at the kitchen stations"), ("B", 0.75, "in storage")):
            sublots.append({"id": f"{oid}-{suffix}", "description": f"{description}, {where}", "material_lot": oid,
                            "status": status, "quantity": quantity * share, "quantity_unit_of_measure": unit,
                            **KITCHEN})
    lot_ids = {lot["id"] for lot in lots}
    pizzas = []
    for oid, definition, description, parts in PIZZAS:
        pizzas.append({"id": oid, "description": description, "material_definition": definition,
                     "status": "available", "disposition": "unrestricted", "quantity": 1,
                     "quantity_unit_of_measure": "each", "assembly_type": "physical",
                     "assembly_relationship": "permanent", **KITCHEN,
                     "assembled_from_lots": [p for p in parts if p in lot_ids],
                     "assembled_from_sublots": [p for p in parts if p not in lot_ids]})
    out = Path(__file__).with_name("test-lots.json")
    # Three steps, because a pizza refers to sublots and a sublot refers to its lot.
    steps = [{"material-lots": lots}, {"material-sublots": sublots}, {"material-lots": pizzas}]
    out.write_text(json.dumps(steps, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(out, len(lots), "lots,", len(sublots), "sublots,", len(pizzas), "assemblies")


if __name__ == "__main__":
    main()
