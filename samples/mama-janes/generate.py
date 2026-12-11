"""Write mama-janes.json, the Mama Jane's sample, from the example in Mission Commander and Designer.

    python samples/mama-janes/generate.py

Order prices are worked out with the rules of the Calculate Price script of Pizza - Counter Order Screen.
"""

import json
import sys
from pathlib import Path

OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name("mama-janes.json")

# Workflow IDs (Designer specification ID = Commander workflow oid) of the workflows loaded in
# Commander's "Mama Jane's First Pizza Shop" work center.
COUNTER = "589bdf50-398e-40df-802d-1cc0cb74a32a"     # Pizza - Counter Order Screen 1.0.0 (Mama Jane's Pizza library)
MAKE = "c22a084b-a62f-441c-9cda-c97e7c096b84"        # Pizza - Make and Cook 1.1.0 (Workflow Test Library)

DAY = "2026-12-07"
TZ = "-05:00"


def at(hhmm: str) -> str:
    return f"{DAY}T{hhmm}:00{TZ}"


def prop(pid, value, uom=None, description=None, **kw):
    d = {"id": pid, "value": value}
    if uom:
        d["value_unit_of_measure"] = uom
    if description:
        d["description"] = description
    d.update(kw)
    return d


# ---- menu, from the order form and the Calculate Price script --------------------
SIZES = {"small": ("Small", 3.50), "medium": ("Medium", 5.50), "large": ("Large", 7.50)}
CRUSTS = {"thin": ("Classic Thin Crust", 0.0), "newyork": ("New York Style", 0.33),
          "detroit": ("Detroit Style", 0.0), "chicago": ("Chicago Style", 0.66)}
TOPPINGS = {"pepperoni": "Pepperoni", "extracheese": "Extra Cheese", "mushrooms": "Mushrooms",
            "onions": "Onions", "sausage": "Sausage"}
PER_TOPPING = 0.50


def price(size, crust, toppings):
    return f"{SIZES[size][1] + CRUSTS[crust][1] + PER_TOPPING * len(toppings):.2f}"


def code_id(prefix, code):
    return f"{prefix}-{code.upper()}"


data: dict[str, list] = {}

# ---- workcenters -------------------------------------------------------------------
data["workcenters"] = [
    {"id": "MAMA-JANES", "name": "Mama Jane's Pizza", "description": "The Mama Jane's chain of pizza shops"},
    {"id": "MAMA-JANES-FIRST-SHOP", "name": "Mama Jane's First Pizza Shop", "parent": "MAMA-JANES",
     "description": "The First Pizza Shop in the Mama Jane's chain. Mission Commander work center "
                    "'Mama Jane's First Pizza Shop' (type Site)"},
    {"id": "MAMA-JANES-FIRST-SHOP-COUNTER", "name": "Front Counter", "parent": "MAMA-JANES-FIRST-SHOP",
     "description": "Where order takers run the Pizza - Counter Order Screen workflow"},
    {"id": "MAMA-JANES-FIRST-SHOP-KITCHEN", "name": "Kitchen", "parent": "MAMA-JANES-FIRST-SHOP",
     "description": "Where the Pizza - Make and Cook workflow runs on the Mama Jane's Pizza Environment"},
]

# ---- operational locations ---------------------------------------------------------
data["operational-location-classes"] = [
    {"id": "PIZZA-SHOP", "description": "A Mama Jane's pizza shop"},
    {"id": "SHOP-AREA", "description": "An area of a pizza shop"},
]
data["operational-locations"] = [
    {"id": "FIRST-SHOP", "description": "Mama Jane's First Pizza Shop", "operational_location_classes": ["PIZZA-SHOP"]},
    {"id": "FIRST-SHOP-COUNTER", "description": "Front counter of the first shop", "parent": "FIRST-SHOP",
     "operational_location_classes": ["SHOP-AREA"]},
    {"id": "FIRST-SHOP-KITCHEN", "description": "Kitchen of the first shop", "parent": "FIRST-SHOP",
     "operational_location_classes": ["SHOP-AREA"]},
]
COUNTER_LOC = {"operational_location": "FIRST-SHOP-COUNTER", "operational_location_type": "operational location"}
KITCHEN_LOC = {"operational_location": "FIRST-SHOP-KITCHEN", "operational_location_type": "operational location"}

# ---- personnel: Commander roles and the users of the work center -------------------
data["personnel-classes"] = [
    {"id": "Order Taker", "description": "Person who can take Pizza Orders (Mission Commander UI role; "
                                         "may run Pizza - Counter Order Screen)"},
    {"id": "Time Sheet Approver", "description": "Mission Commander UI role"},
    {"id": "Former Presidents", "description": "Testing role for former presidents (Mission Commander UI role; "
                                               "may run Pizza - Counter Order Screen)"},
    {"id": "Former Vice President", "description": "Mission Commander UI role"},
]
USERS = [  # Commander login name, display name, roles in the work center
    ("aaron", "Aaron", ["Order Taker", "Former Vice President"]),
    ("alex", "Alexander Hamilton", ["Former Presidents", "Time Sheet Approver"]),
    ("george", "George Washington", ["Former Presidents", "Order Taker"]),
    ("jane", "Jane Doe", ["Time Sheet Approver", "Order Taker"]),
    ("john", "John Adams", ["Order Taker", "Former Presidents"]),
    ("johnny", "John Doe", ["Former Presidents", "Order Taker"]),
    ("madison", "James Madison", ["Former Presidents"]),
    ("monroe", "James Monroe", ["Former Presidents"]),
]
data["persons"] = [
    {"id": login, "name": name, "status": "active", "personnel_classes": roles, **COUNTER_LOC,
     "description": "Mission Commander user of Mama Jane's First Pizza Shop"}
    for login, name, roles in USERS
]

# ---- equipment: the environment's resources ----------------------------------------
data["equipment-classes"] = [
    {"id": "PIZZA-SHOP", "equipment_level": "site", "description": "A pizza shop"},
    {"id": "PIZZA-KITCHEN", "equipment_level": "area", "description": "A pizza kitchen"},
    {"id": "CRUST-STATION", "equipment_level": "work unit", "description": "Area and equipment to make the pizza crust",
     "properties": [{"id": "Capacity", "property_type": "class type", "value_unit_of_measure": "pizzas",
                     "description": "Pizzas that can be worked on at once"}]},
    {"id": "TOPPINGS-STATION", "equipment_level": "work unit", "description": "Area and equipment to add toppings"},
    {"id": "PIZZA-OVEN", "equipment_level": "work unit", "description": "Oven used to cook pizzas",
     "properties": [{"id": "Capacity", "property_type": "class type", "value_unit_of_measure": "pizzas"}]},
    {"id": "OVEN-SLOT", "equipment_level": "other", "description": "Slot for cooking a pizza"},
    {"id": "COOLING-RACK", "equipment_level": "work unit", "description": "Rack where cooked pizzas cool"},
    {"id": "COOLING-SPACE", "equipment_level": "other", "description": "Space on the cooling rack for one pizza"},
    {"id": "BOXING-STATION", "equipment_level": "work unit",
     "description": "Area and equipment used to box pizza and apply box label"},
]
RES = "Mission Commander resource of the Mama Jane's Pizza Environment"
data["equipment"] = [
    {"id": "FIRST-SHOP", "description": "Mama Jane's First Pizza Shop", "equipment_level": "site",
     "equipment_classes": ["PIZZA-SHOP"], "status": "available",
     "operational_location": "FIRST-SHOP", "operational_location_type": "operational location"},
    {"id": "FIRST-SHOP-KITCHEN", "description": "Kitchen of the first shop", "equipment_level": "area",
     "equipment_classes": ["PIZZA-KITCHEN"], "parent": "FIRST-SHOP", "status": "available", **KITCHEN_LOC},
    {"id": "CrustStation", "description": f"Area and Equipment to make the Pizza Crust. {RES} "
                                          "(binary shared use with pool limits, use limit 2)",
     "equipment_level": "work unit", "equipment_classes": ["CRUST-STATION"], "parent": "FIRST-SHOP-KITCHEN",
     "status": "available", **KITCHEN_LOC, "properties": [prop("Capacity", 2, "pizzas", maps_to="Capacity")]},
    {"id": "ToppingsStation", "description": f"Area and equipment to add toppings. {RES} (binary exclusive use)",
     "equipment_level": "work unit", "equipment_classes": ["TOPPINGS-STATION"], "parent": "FIRST-SHOP-KITCHEN",
     "status": "available", **KITCHEN_LOC},
    {"id": "Oven", "description": f"Oven used to cook Pizzas. {RES} (binary shared use with pool limits, use limit 4)",
     "equipment_level": "work unit", "equipment_classes": ["PIZZA-OVEN"], "parent": "FIRST-SHOP-KITCHEN",
     "status": "available", **KITCHEN_LOC, "properties": [prop("Capacity", 4, "pizzas", maps_to="Capacity")]},
    *[{"id": f"Oven Slot {n}", "description": f"Slot {n} of the oven: 'Slot {n}' of the OvenSlot named pool "
                                              "of Pizza - Make and Cook",
       "equipment_level": "other", "equipment_classes": ["OVEN-SLOT"], "parent": "Oven", "status": "available",
       **KITCHEN_LOC} for n in range(1, 5)],
    {"id": "Cooling Rack", "description": "Rack where cooked pizzas cool before boxing",
     "equipment_level": "work unit", "equipment_classes": ["COOLING-RACK"], "parent": "FIRST-SHOP-KITCHEN",
     "status": "available", **KITCHEN_LOC},
    *[{"id": f"Cooling Space {n}", "description": f"'Space {n}' of the CoolingSpace named pool of "
                                                  "Pizza - Make and Cook",
       "equipment_level": "other", "equipment_classes": ["COOLING-SPACE"], "parent": "Cooling Rack",
       "status": "available", **KITCHEN_LOC} for n in range(1, 3)],
    {"id": "BoxingStation", "description": f"Area and equipment used to box pizza and apply box label. {RES} "
                                           "(binary exclusive use)",
     "equipment_level": "work unit", "equipment_classes": ["BOXING-STATION"], "parent": "FIRST-SHOP-KITCHEN",
     "status": "available", **KITCHEN_LOC},
]

# ---- material: the menu -------------------------------------------------------------
USD = "USD"
data["material-classes"] = [
    {"id": "PIZZA", "description": "A pizza made to order",
     "properties": [{"id": "Price", "property_type": "class type", "value_unit_of_measure": USD},
                    {"id": "OrderCode", "property_type": "class type",
                     "description": "Value the order form and workflows use"}]},
    {"id": "CRUST", "description": "Pizza crust style",
     "properties": [{"id": "PriceExtra", "property_type": "class type", "value_unit_of_measure": USD},
                    {"id": "OrderCode", "property_type": "class type"}]},
    {"id": "TOPPING", "description": "Pizza topping",
     "properties": [{"id": "Price", "property_type": "class type", "value": PER_TOPPING, "value_unit_of_measure": USD},
                    {"id": "OrderCode", "property_type": "class type"}]},
    {"id": "PACKAGING", "description": "Pizza box and box label"},
]
data["material-definitions"] = [
    *[{"id": code_id("PIZZA", code), "description": f"{label} pizza", "material_classes": ["PIZZA"],
       "properties": [prop("Price", p, USD, "Base price before crust and toppings"), prop("OrderCode", code)]}
      for code, (label, p) in SIZES.items()],
    *[{"id": code_id("CRUST", code), "description": label, "material_classes": ["CRUST"],
       "properties": [prop("PriceExtra", extra, USD), prop("OrderCode", code)]}
      for code, (label, extra) in CRUSTS.items()],
    *[{"id": code_id("TOPPING", code), "description": label, "material_classes": ["TOPPING"],
       "properties": [prop("Price", PER_TOPPING, USD), prop("OrderCode", code)]}
      for code, label in TOPPINGS.items()],
    {"id": "PIZZA-BOX", "description": "Pizza box", "material_classes": ["PACKAGING"]},
    {"id": "BOX-LABEL", "description": "Box label with the order number", "material_classes": ["PACKAGING"]},
]

# ---- operations definitions: one per workflow --------------------------------------
ORDER_PARAMS = [
    {"id": "OrderNumber", "description": "Order number"},
    {"id": "Size", "description": "small, medium or large"},
    {"id": "Crust", "description": "thin, newyork, detroit or chicago"},
    {"id": "Toppings", "description": "JSON list of topping codes"},
]


def eq(seg, ident, cls, equipment=None, qty=1):
    d = {"id": ident, "equipment_class": cls, "quantity": qty, "equipment_use": seg, **KITCHEN_LOC}
    if equipment:
        d["equipment"] = equipment
    return d


def mat(ident, use, cls=None, definition=None, qty=1, uom="each"):
    d = {"id": ident, "material_use": use}
    if qty is not None:
        d |= {"quantity": qty, "quantity_unit_of_measure": uom}
    else:
        d["description"] = "One of each topping ordered"
    if cls:
        d["material_class"] = cls
    if definition:
        d["material_definition"] = definition
    return d


MAKE_SEGMENTS = [
    {"id": "MAKE-CRUST", "description": "Make Crust (action Make Crust: Size, Crust)",
     "parameter_specifications": ORDER_PARAMS[1:3],
     "equipment_specifications": [eq("Make crust", "CRUST-STATION", "CRUST-STATION", "CrustStation")],
     "material_specifications": [mat("CRUST", "material consumed", cls="CRUST")]},
    {"id": "ADD-TOPPINGS", "description": "Add Toppings (action Add Toppings: Size, Toppings)",
     "parameter_specifications": [ORDER_PARAMS[1], ORDER_PARAMS[3]],
     "equipment_specifications": [eq("Add toppings", "TOPPINGS-STATION", "TOPPINGS-STATION", "ToppingsStation")],
     "material_specifications": [mat("TOPPINGS", "material consumed", cls="TOPPING", qty=None)]},
    {"id": "COOK-PIZZA", "description": "Cook Pizza (action Cook Pizza: Crust). An error, timeout or abort is caught "
                                        "as OverCooked: the pizza is discarded and the workflow restarts clean",
     "parameter_specifications": [ORDER_PARAMS[2]],
     "equipment_specifications": [eq("Cook", "OVEN", "PIZZA-OVEN", "Oven"), eq("Cook", "OVEN-SLOT", "OVEN-SLOT")]},
    {"id": "REMOVE-FROM-OVEN", "description": "Remove From Oven (action Remove From Oven: OvenSlot, CoolingSpace)",
     "equipment_specifications": [eq("Cool", "COOLING-SPACE", "COOLING-SPACE")]},
    {"id": "MOVE-TO-BOXING", "description": "Move To Boxing (action Move To Boxing: CoolingSpace)",
     "equipment_specifications": [eq("Box", "BOXING-STATION", "BOXING-STATION", "BoxingStation")]},
    {"id": "BOX-AND-LABEL", "description": "Box and Label (action Box and Label: OrderNumber, Size)",
     "parameter_specifications": [ORDER_PARAMS[0], ORDER_PARAMS[1]],
     "equipment_specifications": [eq("Box", "BOXING-STATION", "BOXING-STATION", "BoxingStation")],
     "material_specifications": [mat("BOX", "material consumed", definition="PIZZA-BOX"),
                                 mat("LABEL", "material consumed", definition="BOX-LABEL"),
                                 mat("PIZZA", "material produced", cls="PIZZA")]},
]
COUNTER_SEGMENTS = [
    {"id": "SELECT-PIZZA", "description": "Select Pizza and Ingredients (user interaction): size, crust, toppings "
                                          "and customer name",
     "personnel_specifications": [{"id": "ORDER-TAKER", "personnel_class": "Order Taker", "quantity": 1,
                                   "personnel_use": "Takes the order", **COUNTER_LOC}]},
    {"id": "CALCULATE-PRICE", "description": "Calculate Price (script): size price + crust extra + "
                                             f"{PER_TOPPING:.2f} per topping",
     "parameter_specifications": [
         {"id": "SizePrice", "description": "Small 3.50, Medium 5.50, Large 7.50", "value_unit_of_measure": USD},
         {"id": "CrustExtra", "description": "New York 0.33, Chicago 0.66, others 0", "value_unit_of_measure": USD},
         {"id": "ToppingPrice", "value": PER_TOPPING, "value_unit_of_measure": USD}]},
    {"id": "CONFIRM-ORDER", "description": "Order and Payment OK (yes/no)",
     "personnel_specifications": [{"id": "ORDER-TAKER", "personnel_class": "Order Taker", "quantity": 1,
                                   **COUNTER_LOC}]},
    {"id": "START-MAKE-AND-COOK", "description": "Create and Start Runtime Workflow: starts Pizza - Make and Cook "
                                                 "through Mission Broker",
     "parameter_specifications": ORDER_PARAMS},
    {"id": "RESET-ORDER", "description": "Reset Order Information (script): next order number, clear the order"},
]


def chain(segments):
    return [{"id": f"{a['id']}-THEN-{b['id']}", "from_segment": a["id"], "to_segment": b["id"],
             "dependency_type": "after end"} for a, b in zip(segments, segments[1:])]


data["operations-definitions"] = [
    {"id": "OD-COUNTER-ORDER", "description": "Take a pizza order at the counter (Pizza - Counter Order Screen)",
     "version": "1.0.0", "operations_type": "production", "definition_type": "instance",
     "workflow_ids": [COUNTER], "segments": COUNTER_SEGMENTS, "segment_dependencies": chain(COUNTER_SEGMENTS)},
    {"id": "OD-MAKE-AND-COOK", "description": "Make, cook and box one pizza (Pizza - Make and Cook)",
     "version": "1.1.0", "operations_type": "production", "definition_type": "instance",
     "workflow_ids": [MAKE], "segments": MAKE_SEGMENTS, "segment_dependencies": chain(MAKE_SEGMENTS)},
]

# ---- work definition and capability ------------------------------------------------
data["work-masters"] = [
    {"id": "WM-COUNTER-ORDER", "description": "Pizza - Counter Order Screen", "version": "1.0.0",
     "work_type": "production", "definition_type": "instance", "operations_definitions": ["OD-COUNTER-ORDER"],
     "operations_segments": [s["id"] for s in COUNTER_SEGMENTS], "workflow_ids": [COUNTER],
     "personnel_specifications": [{"id": "ORDER-TAKER", "personnel_class": "Order Taker", "quantity": 1,
                                   **COUNTER_LOC}]},
    {"id": "WM-MAKE-AND-COOK", "description": "Pizza - Make and Cook: simulation of making and cooking the pizza, "
                                              "using the environment's resources",
     "version": "1.1.0", "work_type": "production", "definition_type": "instance",
     "operations_definitions": ["OD-MAKE-AND-COOK"], "operations_segments": [s["id"] for s in MAKE_SEGMENTS],
     "workflow_ids": [MAKE], "parameter_specifications": ORDER_PARAMS,
     "equipment_specifications": [eq("Make crust", "CRUST-STATION", "CRUST-STATION", "CrustStation"),
                                  eq("Add toppings", "TOPPINGS-STATION", "TOPPINGS-STATION", "ToppingsStation"),
                                  eq("Cook", "OVEN-SLOT", "OVEN-SLOT"),
                                  eq("Cool", "COOLING-SPACE", "COOLING-SPACE"),
                                  eq("Box", "BOXING-STATION", "BOXING-STATION", "BoxingStation")],
     "material_specifications": [mat("CRUST", "material consumed", cls="CRUST"),
                                 mat("TOPPINGS", "material consumed", cls="TOPPING", qty=None),
                                 mat("BOX", "material consumed", definition="PIZZA-BOX"),
                                 mat("LABEL", "material consumed", definition="BOX-LABEL"),
                                 mat("PIZZA", "material produced", cls="PIZZA")]},
]


def cap(ident, equipment, qty, description):
    return {"id": ident, "capability_type": "total", "equipment": [equipment], "quantity": qty,
            "quantity_unit_of_measure": "pizzas", "description": description, **KITCHEN_LOC}


data["work-master-capabilities"] = [
    {"id": "WMC-COUNTER-ORDER", "description": "Order takers who can run Pizza - Counter Order Screen",
     "work_masters": ["WM-COUNTER-ORDER"], "workflow_ids": [COUNTER], "operations_type": "production",
     "capability_type": "total", "start_time": at("11:00"), "end_time": at("22:00"),
     "personnel_capabilities": [{"id": "ORDER-TAKERS", "capability_type": "total", "personnel_classes": ["Order Taker"],
                                 "persons": [p for p, _, roles in USERS if "Order Taker" in roles],
                                 "quantity": 5, **COUNTER_LOC}]},
    {"id": "WMC-MAKE-AND-COOK", "description": "Pizzas the kitchen can have in each step of Pizza - Make and Cook at once",
     "work_masters": ["WM-MAKE-AND-COOK"], "workflow_ids": [MAKE], "operations_type": "production",
     "capability_type": "total", "start_time": at("11:00"), "end_time": at("22:00"),
     "equipment_capabilities": [cap("CRUST", "CrustStation", 2, "Use limit 2"),
                                cap("TOPPINGS", "ToppingsStation", 1, "Exclusive use"),
                                cap("OVEN", "Oven", 4, "Use limit 4: the four oven slots"),
                                cap("COOLING", "Cooling Rack", 2, "Two cooling spaces"),
                                cap("BOXING", "BoxingStation", 1, "Exclusive use")]},
]
data["work-capabilities"] = [
    {"id": "WCAP-FIRST-SHOP-KITCHEN", "description": "Pizza-making capability of the first shop's kitchen on "
                                                     f"{DAY}: the oven's four slots limit it",
     "operations_type": "production", "capability_type": "available", "start_time": at("11:00"),
     "end_time": at("22:00"), "work_master_capabilities": ["WMC-MAKE-AND-COOK"], "workflow_id": MAKE,
     "equipment_capabilities": [cap("OVEN", "Oven", 4, "All four slots in service")]},
]

# ---- the day's orders ----------------------------------------------------------------
# order number, customer, order taker, size, crust, toppings, taken at, oven slot, cooling space, overcooked first?
ORDERS = [
    (101, "Pat", "jane", "small", "thin", ["pepperoni"], "11:42", 1, 1, False),
    (102, "Sam", "george", "large", "newyork", ["extracheese", "mushrooms"], "12:05", 2, 2, False),
    (103, "Lee", "aaron", "medium", "chicago", ["sausage", "onions", "pepperoni"], "12:07", 3, 1, False),
    (104, "Robin", "john", "large", "detroit", [], "12:31", 1, 2, True),
    (105, "Chris", "johnny", "medium", "thin", ["extracheese"], "18:15", 4, 1, False),
]


def plus(hhmm, minutes):
    h, m = map(int, hhmm.split(":"))
    t = h * 60 + m + minutes
    return f"{t // 60:02d}:{t % 60:02d}"


data["operations-schedules"] = [
    {"id": f"OPS-SCHEDULE-{DAY}", "description": f"Mama Jane's First Pizza Shop, {DAY}", "operations_type": "production",
     "start_time": at("11:00"), "end_time": at("22:00"), "published_date": at("10:30"), "schedule_state": "completed",
     "workflow_ids": [COUNTER, MAKE]},
]
data["operations-requests"] = [
    {"id": f"OPS-REQUEST-{DAY}", "description": "Pizzas to order", "operations_schedule": f"OPS-SCHEDULE-{DAY}",
     "operations_type": "production", "start_time": at("11:00"), "end_time": at("22:00"), "request_state": "completed",
     "operations_definitions": ["OD-COUNTER-ORDER", "OD-MAKE-AND-COOK"], "workflow_ids": [COUNTER, MAKE]},
]
data["operations-performances"] = [
    {"id": f"OPS-PERFORMANCE-{DAY}", "description": f"What the first shop made on {DAY}",
     "operations_type": "production", "start_time": at("11:00"), "end_time": at("22:00"),
     "performance_state": "closed", "published_date": at("22:15"), "operations_schedules": [f"OPS-SCHEDULE-{DAY}"],
     "workflow_ids": [COUNTER, MAKE]},
]
data["operations-responses"] = [
    {"id": f"OPS-RESPONSE-{DAY}", "description": f"{len(ORDERS)} orders, {len(ORDERS)} pizzas",
     "operations_performance": f"OPS-PERFORMANCE-{DAY}", "operations_type": "production",
     "start_time": at("11:42"), "end_time": at(plus(ORDERS[-1][6], 25)), "response_state": "completed",
     "operations_requests": [f"OPS-REQUEST-{DAY}"], "operations_definitions": ["OD-COUNTER-ORDER", "OD-MAKE-AND-COOK"],
     "workflow_ids": [COUNTER, MAKE]},
]

data["work-schedules"] = [
    {"id": f"FIRST-SHOP-{DAY}", "description": f"Orders taken at the counter of the first shop on {DAY}",
     "work_type": "production", "start_time": at("11:00"), "end_time": at("22:00"), "published_date": at("10:30"),
     "schedule_state": "completed", "workflow_id": COUNTER},
]
data["work-requests"], data["job-orders"] = [], []
data["work-performances"] = [
    {"id": f"FIRST-SHOP-{DAY}-DONE", "description": f"What the first shop made on {DAY}", "work_type": "production",
     "start_time": at("11:00"), "end_time": at("22:00"), "published_date": at("22:15"), "work_state": "closed",
     "work_schedule": f"FIRST-SHOP-{DAY}", "workflow_id": COUNTER},
]
data["work-responses"], data["job-responses"] = [], []

for num, customer, taker, size, crust, tops, taken, slot, space, overcooked in ORDERS:
    order = f"ORDER-{num}"
    cost = price(size, crust, tops)
    pizza = f"{SIZES[size][0]} {CRUSTS[crust][0]}" + (", " + ", ".join(TOPPINGS[t] for t in tops) if tops else "")
    started = plus(taken, 2)
    done = plus(started, 30 if overcooked else 18)
    params = [prop("OrderNumber", str(num)), prop("Size", size), prop("Crust", crust), prop("Toppings", tops)]
    data["work-requests"].append(
        {"id": order, "description": f"Order {num} for {customer}: {pizza}, {cost} USD",
         "work_schedule": f"FIRST-SHOP-{DAY}", "work_type": "production", "start_time": at(taken),
         "end_time": at(done), "request_state": "completed", "workflow_id": COUNTER,
         "operations_requests": [f"OPS-REQUEST-{DAY}"]})
    data["job-orders"] += [
        {"id": f"{order}-COUNTER", "description": f"Take order {num} at the counter", "work_request": order,
         "work_type": "production", "work_master": "WM-COUNTER-ORDER", "work_master_version": "1.0.0",
         "workflow_id": COUNTER, "start_time": at(taken), "end_time": at(started), "dispatch_status": "completed",
         "personnel_requirements": [{"id": "ORDER-TAKER", "personnel_classes": ["Order Taker"], "quantity": 1,
                                     **COUNTER_LOC}]},
        {"id": f"{order}-PIZZA", "description": f"Make and cook order {num}: {pizza}", "work_request": order,
         "work_type": "production", "work_master": "WM-MAKE-AND-COOK", "work_master_version": "1.1.0",
         "workflow_id": MAKE, "start_time": at(started), "end_time": at(done), "dispatch_status": "completed",
         "job_order_parameters": params,
         "equipment_requirements": [
             {"id": "CRUST-STATION", "equipment": ["CrustStation"], "quantity": 1, **KITCHEN_LOC},
             {"id": "TOPPINGS-STATION", "equipment": ["ToppingsStation"], "quantity": 1, **KITCHEN_LOC},
             {"id": "OVEN-SLOT", "equipment_classes": ["OVEN-SLOT"], "quantity": 1, **KITCHEN_LOC},
             {"id": "COOLING-SPACE", "equipment_classes": ["COOLING-SPACE"], "quantity": 1, **KITCHEN_LOC},
             {"id": "BOXING-STATION", "equipment": ["BoxingStation"], "quantity": 1, **KITCHEN_LOC}],
         "material_requirements": [
             mat("CRUST", "material consumed", qty=1) | {"material_definitions": [code_id("CRUST", crust)]},
             *[mat(f"TOPPING-{t.upper()}", "material consumed") | {"material_definitions": [code_id("TOPPING", t)]}
               for t in tops],
             mat("BOX", "material consumed") | {"material_definitions": ["PIZZA-BOX"]},
             mat("LABEL", "material consumed") | {"material_definitions": ["BOX-LABEL"]},
             mat("PIZZA", "material produced") | {"material_definitions": [code_id("PIZZA", size)]}]},
    ]
    data["work-responses"].append(
        {"id": f"{order}-DONE", "description": f"Order {num} for {customer}: boxed and labelled",
         "work_performance": f"FIRST-SHOP-{DAY}-DONE", "work_type": "production", "start_time": at(taken),
         "end_time": at(done), "response_state": "completed", "work_request": order, "workflow_id": COUNTER})
    consumed = [{"id": "CRUST", "material_definitions": [code_id("CRUST", crust)],
                 "material_use": "material consumed", "quantity": 2 if overcooked else 1,
                 "quantity_unit_of_measure": "each"},
                *[{"id": f"TOPPING-{t.upper()}", "material_definitions": [code_id("TOPPING", t)],
                   "material_use": "material consumed", "quantity": 2 if overcooked else 1,
                   "quantity_unit_of_measure": "each"} for t in tops],
                {"id": "BOX", "material_definitions": ["PIZZA-BOX"], "material_use": "material consumed",
                 "quantity": 1, "quantity_unit_of_measure": "each"},
                {"id": "LABEL", "material_definitions": ["BOX-LABEL"], "material_use": "material consumed",
                 "quantity": 1, "quantity_unit_of_measure": "each"},
                {"id": "PIZZA", "material_definitions": [code_id("PIZZA", size)], "material_use": "material produced",
                 "quantity": 1, "quantity_unit_of_measure": "each"}]
    if overcooked:
        consumed.append({"id": "DISCARDED", "material_definitions": [code_id("PIZZA", size)],
                         "material_use": "by-product produced", "quantity": 1, "quantity_unit_of_measure": "each",
                         "description": "Overcooked pizza thrown away by Discard Pizza"})
    data["job-responses"] += [
        {"id": f"{order}-COUNTER-DONE", "description": f"Order {num} taken by {taker}", "work_response": f"{order}-DONE",
         "job_order": f"{order}-COUNTER", "work_type": "production", "start_time": at(taken), "end_time": at(started),
         "job_state": "completed", "work_master": "WM-COUNTER-ORDER", "workflow_id": COUNTER,
         "job_response_data": [prop("CustomerName", customer), prop("Cost", cost, USD), *params],
         "personnel_actuals": [{"id": "ORDER-TAKER", "persons": [taker], "personnel_classes": ["Order Taker"],
                                "quantity": 1, **COUNTER_LOC}]},
        {"id": f"{order}-PIZZA-DONE",
         "description": f"Order {num} made" + (": overcooked once, discarded and made again" if overcooked else ""),
         "work_response": f"{order}-DONE", "job_order": f"{order}-PIZZA", "work_type": "production",
         "start_time": at(started), "end_time": at(done), "job_state": "completed", "work_master": "WM-MAKE-AND-COOK",
         "workflow_id": MAKE,
         "job_response_data": [*params, prop("CookTime", 7 if not overcooked else 11, "min"),
                               prop("OvenSlotUsed", f"Slot {slot}"), prop("CoolingSpaceUsed", f"Space {space}"),
                               *([prop("OverCooked", "Cook Pizza timed out; pizza discarded and the workflow "
                                                     "restarted clean")] if overcooked else [])],
         "equipment_actuals": [
             {"id": "CRUST-STATION", "equipment": ["CrustStation"], "quantity": 1, **KITCHEN_LOC},
             {"id": "TOPPINGS-STATION", "equipment": ["ToppingsStation"], "quantity": 1, **KITCHEN_LOC},
             {"id": "OVEN-SLOT", "equipment": [f"Oven Slot {slot}"], "quantity": 1, **KITCHEN_LOC},
             {"id": "COOLING-SPACE", "equipment": [f"Cooling Space {space}"], "quantity": 1, **KITCHEN_LOC},
             {"id": "BOXING-STATION", "equipment": ["BoxingStation"], "quantity": 1, **KITCHEN_LOC}],
         "material_actuals": consumed},
    ]

OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
print("wrote", OUT, {k: len(v) for k, v in data.items()})
