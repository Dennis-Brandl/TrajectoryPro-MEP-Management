# ---- BEGIN mission95_client (inlined by actions/build.py; edit actions/common/mission95_client.py) ----
# Mission 95 REST client and helpers for Mission Autopilot action code.
# Standard library only: Mission Autopilot runs each state's code as one source
# file on stock CPython.
#
# Configuration, first match wins:
#   environment action property Mission95: BaseURL, ApiKey, TimeoutSeconds
#   container environment:                 MISSION95_URL, MISSION95_API_KEY
import decimal as _m95_decimal
import json as _m95_json
import os as _m95_os
import urllib.error as _m95_urlerror
import urllib.parse as _m95_urlparse
import urllib.request as _m95_urlrequest


class Mission95Error(RuntimeError):
    """Mission 95 refused or failed a request."""

    def __init__(self, status, error, message):
        super().__init__(f"Mission 95 {status} {error}: {message}")
        self.status = status
        self.error = error


class Mission95:
    def __init__(self, base_url, api_key="", timeout=15.0):
        if not base_url:
            raise ValueError("Mission 95 URL is not configured: set BaseURL in the Mission95 "
                             "action property of the environment, or the MISSION95_URL variable")
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout

    @classmethod
    def from_props(cls, props):
        cfg = (props or {}).get("Mission95", {}) or {}
        base = (cfg.get("BaseURL") or _m95_os.environ.get("MISSION95_URL", "")).strip()
        key = (cfg.get("ApiKey") or _m95_os.environ.get("MISSION95_API_KEY", "")).strip()
        try:
            timeout = float(cfg.get("TimeoutSeconds") or 15)
        except ValueError:
            timeout = 15.0
        return cls(base, key, timeout)

    def request(self, method, collection, oid=None, body=None, query=None, if_match=None):
        url = self.base_url + "/v1/" + collection
        if oid is not None:
            url += "/" + _m95_urlparse.quote(str(oid), safe="")
        if query:
            url += "?" + _m95_urlparse.urlencode(query)
        headers = {"Accept": "application/json"}
        if self.api_key:
            headers["Authorization"] = "Bearer " + self.api_key
        if if_match is not None:
            headers["If-Match"] = str(if_match)
        data = None
        if body is not None:
            data = _m95_json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = _m95_urlrequest.Request(url, data=data, method=method, headers=headers)
        try:
            with _m95_urlrequest.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read()
        except _m95_urlerror.HTTPError as e:
            with e:
                raw = e.read()
            try:
                payload = _m95_json.loads(raw.decode("utf-8"))
            except ValueError:
                payload = {}
            if not isinstance(payload, dict):
                payload = {}
            raise Mission95Error(e.code, payload.get("error", "error"),
                                 payload.get("message") or raw.decode("utf-8", "replace")[:300]) from None
        except _m95_urlerror.URLError as e:
            raise Mission95Error(0, "unreachable", f"{self.base_url}: {e.reason}") from None
        return _m95_json.loads(raw.decode("utf-8")) if raw else None

    def find(self, collection, oid):
        """The object, or None when there is none with that ID."""
        try:
            return self.request("GET", collection, oid)
        except Mission95Error as e:
            if e.status == 404:
                return None
            raise

    def ids_where(self, collection, **filters):
        r = self.request("GET", collection, query={**filters, "limit": "1000"})
        return [x["id"] for x in r["items"]]

    def id_matches(self, collection, match):
        """The objects whose ID contains match, whatever the case, in ID order. All of them when
        match is empty."""
        found, offset, wanted = [], 0, match.lower()
        while True:
            # q narrows the search on the server; it also matches descriptions and names.
            page = self.request("GET", collection, query={"q": match, "limit": "1000", "offset": str(offset)})
            items = page["items"]
            found += [x for x in items if wanted in str(x["id"]).lower()]
            offset += len(items)
            if not items or offset >= page.get("total", 0):
                return found

    def create(self, collection, body):
        return self.request("POST", collection, body=body)

    def patch(self, collection, oid, body, if_match=None):
        return self.request("PATCH", collection, oid, body=body, if_match=if_match)

    def find_material(self, oid):
        """(collection, object) of the lot or sublot with this ID, or (None, None)."""
        for collection in ("material-lots", "material-sublots"):
            doc = self.find(collection, oid)
            if doc is not None:
                return collection, doc
        return None, None


# ---- inputs ----

def text(inputs, name, default=""):
    v = inputs.get(name)
    if v is None:
        return default
    v = str(v).strip()
    return v if v else default


def required(inputs, name):
    v = text(inputs, name)
    if not v:
        raise ValueError(f"missing required input: {name}")
    return v


def positive_number(inputs, name):
    v = required(inputs, name)
    try:
        n = _m95_decimal.Decimal(v)
    except _m95_decimal.InvalidOperation:
        raise ValueError(f"input {name}: {v!r} is not a number") from None
    if not n.is_finite():
        raise ValueError(f"input {name}: {v!r} is not a number")
    if not n > 0:
        raise ValueError(f"input {name}: {v!r} must be greater than 0")
    return n


def parse_list(raw):
    """A list given as a JSON array (["a", "b"]) or as comma-separated text (a, b).

    Returns (items, as_json): as_json says which form the list arrived in."""
    if isinstance(raw, list):                 # already a list, in a Value Type given as a JSON object
        return raw, True
    raw = "" if raw is None else str(raw).strip()
    if not raw:
        return [], True
    if raw.startswith("["):
        try:
            value = _m95_json.loads(raw)
        except ValueError:
            value = None
        if isinstance(value, list):
            return value, True
    return [x.strip() for x in raw.split(",") if x.strip()], False


def format_list(items, as_json=True):
    if as_json:
        return _m95_json.dumps(items, separators=(",", ":"), ensure_ascii=False)
    return ", ".join(as_text(x) for x in items)


def id_list(raw):
    return [as_text(x) for x in parse_list(raw)[0] if as_text(x)]


def value_input(inputs, name):
    """A Value Type input as a dict. Mission Engine sends a whole Value Property as a JSON
    list of {name, value}; a plain JSON object is accepted too."""
    raw = required(inputs, name)
    try:
        value = _m95_json.loads(raw)
    except ValueError:
        raise ValueError(f"input {name} is not a {name} value: {raw[:80]!r}") from None
    if isinstance(value, list):
        return {str(e.get("name")): e.get("value") for e in value if isinstance(e, dict)}
    if isinstance(value, dict):
        return value
    raise ValueError(f"input {name} is not a {name} value: {raw[:80]!r}")


# ---- outputs (every output is a string) ----

def as_text(value):
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, _m95_decimal.Decimal):
        return format(value.normalize(), "f") if value else "0"
    if isinstance(value, (dict, list)):
        return _m95_json.dumps(value, separators=(",", ":"), ensure_ascii=False)
    return str(value)


def value_output(entries):
    """A Value Type output: a JSON list of {name, value}, which Mission Engine writes into
    the target Value Property entry by entry. List entries are JSON arrays of IDs."""
    return _m95_json.dumps([{"name": k, "value": as_text(v)} for k, v in entries.items()],
                           separators=(",", ":"), ensure_ascii=False)


class ActionFailed(RuntimeError):
    """The result was not a success and the ErrorOnFail input asked for the action to fail."""


def finish(inputs, outputs, success, message, **values):
    """Set the outputs and complete. A result that is not a success completes with
    Success = false, unless the ErrorOnFail input is true: then the action fails with the
    message, so that the workflow can handle it with TRY and CATCH."""
    for k, v in values.items():
        outputs[k] = as_text(v)
    outputs["Success"] = "true" if success else "false"
    outputs["Message"] = message
    print(message)
    if not success and text(inputs, "ErrorOnFail").lower() in ("true", "yes", "y", "1", "on"):
        raise ActionFailed(message)
    return True


# ---- Value Types from Mission 95 objects ----

def _ids(doc, key):
    return list(doc.get(key) or [])


def _one(value):
    return [value] if value else []


def _common(doc):
    return {"property_ids": [p.get("id") for p in doc.get("properties") or []],
            "test_specification_ids": _ids(doc, "test_specifications")}


def _spatial(doc):
    return (doc.get("spatial_definition") or {}).get("value")


def material_value(m95, collection, doc):
    """The Material Value Type of a lot or sublot."""
    if collection == "material-lots":
        definition = doc.get("material_definition")
        sublots = m95.ids_where("material-sublots", material_lot=doc["id"])
    else:
        lot = m95.find("material-lots", doc.get("material_lot")) or {}
        definition = lot.get("material_definition")
        sublots = m95.ids_where("material-sublots", parent_sublot=doc["id"])
    return value_output({
        "id": doc["id"], "description": doc.get("description"), "status": doc.get("status"),
        "quantity": doc.get("quantity"), "quantity_unit_of_measure": doc.get("quantity_unit_of_measure"),
        "material_definition_ids": _one(definition),
        "property_ids": _common(doc)["property_ids"],
        "sublot_ids": sublots,
        "test_specification_ids": _common(doc)["test_specification_ids"],
        "assembly_ids": _ids(doc, "assembled_from_lots") + _ids(doc, "assembled_from_sublots"),
    })


def equipment_value(doc):
    return value_output({
        "id": doc["id"], "description": doc.get("description"),
        "equipment_level": doc.get("equipment_level"), "status": doc.get("status"),
        "spatial_definition": _spatial(doc),
        "operational_location": doc.get("operational_location"),
        "operational_location_type": doc.get("operational_location_type"),
        "equipment_class_ids": _ids(doc, "equipment_classes"),
        "parent_id": doc.get("parent"), "children_ids": _ids(doc, "children"), **_common(doc),
    })


def physical_asset_value(doc):
    return value_output({
        "id": doc["id"], "description": doc.get("description"), "status": doc.get("status"),
        "spatial_definition": _spatial(doc),
        "physical_location": doc.get("physical_location"),
        "physical_location_type": doc.get("physical_location_type"),
        "physical_asset_class_ids": _ids(doc, "physical_asset_classes"),
        "parent_id": doc.get("parent"), "children_ids": _ids(doc, "children"), **_common(doc),
    })


def person_value(doc):
    return value_output({
        "id": doc["id"], "description": doc.get("description"), "name": doc.get("name"),
        "status": doc.get("status"), "spatial_definition": _spatial(doc),
        "operational_location": doc.get("operational_location"),
        "operational_location_type": doc.get("operational_location_type"),
        "personnel_class_ids": _ids(doc, "personnel_classes"), **_common(doc),
    })


def material_class_entries(doc):
    return {"id": doc["id"], "description": doc.get("description"), "base_class_ids": _ids(doc, "base_classes"),
            **_common(doc), "assembly_ids": _ids(doc, "assembled_from")}


def material_definition_entries(doc):
    return {"id": doc["id"], "description": doc.get("description"),
            "material_class_ids": _ids(doc, "material_classes"),
            **_common(doc), "assembly_ids": _ids(doc, "assembled_from")}


def tree_class_entries(doc):
    """An equipment class or a physical asset class."""
    return {"id": doc["id"], "description": doc.get("description"), "base_class_ids": _ids(doc, "base_classes"),
            "parent_id": doc.get("parent"), "children_ids": _ids(doc, "children"), **_common(doc)}


def personnel_class_entries(doc):
    return {"id": doc["id"], "description": doc.get("description"), "base_class_ids": _ids(doc, "base_classes"),
            **_common(doc)}


# ---- shared action bodies ----

def get_information(inputs, outputs, props, id_input, collection, output, to_value, what):
    oid = required(inputs, id_input)
    m95 = Mission95.from_props(props)
    doc = m95.find(collection, oid)
    if doc is None:
        return finish(inputs, outputs, False, f"No {what} '{oid}'", **{output: ""})
    value = to_value(m95, collection, doc) if to_value is material_value else to_value(doc)
    return finish(inputs, outputs, True, f"Read {what} '{oid}'", **{output: value})


def get_class(inputs, outputs, props, collection, output, to_entries, what):
    """Read a class or definition by its ID into a Value Type output."""
    return get_information(inputs, outputs, props, "ID", collection, output,
                           lambda doc: value_output(to_entries(doc)), what)


def get_list(inputs, outputs, props, collection, output, what):
    """The IDs of the classes or definitions whose ID contains MatchString, as a JSON array.
    An empty MatchString matches them all."""
    match = text(inputs, "MatchString")
    found = [doc["id"] for doc in Mission95.from_props(props).id_matches(collection, match)]
    where = f" with an ID containing '{match}'" if match else ""
    if not found:
        return finish(inputs, outputs, False, f"No {what}{where}", **{output: [], "Count": 0})
    return finish(inputs, outputs, True, f"Found {len(found)} {what}{where}", **{output: found, "Count": len(found)})


def set_status(inputs, outputs, props, id_input, collections, what):
    oid, status = required(inputs, id_input), required(inputs, "Status")
    m95 = Mission95.from_props(props)
    for collection in collections:
        if m95.find(collection, oid) is not None:
            m95.patch(collection, oid, {"status": status})
            return finish(inputs, outputs, True, f"Status of {what} '{oid}' set to '{status}'")
    return finish(inputs, outputs, False, f"No {what} '{oid}'")


def change_quantity(inputs, outputs, props, id_input, collection, what, sign):
    """Add (sign=1) or subtract (sign=-1) Quantity. Retried when someone else changed the object.
    The arithmetic is decimal, so that 0.1 + 0.7 is 0.8 and a lot can be consumed to exactly 0."""
    oid, amount = required(inputs, id_input), positive_number(inputs, "Quantity")
    m95 = Mission95.from_props(props)
    for attempt in range(5):
        doc = m95.find(collection, oid)
        if doc is None:
            return finish(inputs, outputs, False, f"No {what} '{oid}'", NewQuantity="")
        have = _m95_decimal.Decimal(str(doc.get("quantity") or 0))
        new = have + sign * amount
        if new < 0:
            raise ValueError(f"cannot consume {as_text(amount)} from {what} '{oid}': it has {as_text(have)}")
        try:
            # As text: JSON has no decimal number, and Mission 95 reads the text exactly.
            m95.patch(collection, oid, {"quantity": as_text(new)}, if_match=doc["revision"])
        except Mission95Error as e:
            if e.status == 409 and attempt < 4:
                continue
            raise
        verb = "Produced" if sign > 0 else "Consumed"
        return finish(inputs, outputs, True, f"{verb} {as_text(amount)} of {what} '{oid}': now {as_text(new)}",
                      NewQuantity=new)

# ---- properties and locations ----

# What the ObjectType input of GetProperty may say -> the collection the object is in.
OBJECT_TYPES = {
    "material lot": "material-lots", "lot": "material-lots",
    "material sublot": "material-sublots", "sublot": "material-sublots",
    "material class": "material-classes", "material definition": "material-definitions",
    "equipment": "equipment", "equipment class": "equipment-classes",
    "physical asset": "physical-assets", "physical asset class": "physical-asset-classes",
    "person": "persons", "personnel class": "personnel-classes",
    "location": "operational-locations", "operational location": "operational-locations",
    "location class": "operational-location-classes",
    "operational location class": "operational-location-classes",
    "test specification": "test-specifications",
}

# The attribute that holds the location of an object, by collection.
LOCATION_ATTRIBUTES = {
    "material-lots": "storage_location", "material-sublots": "storage_location",
    "equipment": "operational_location", "persons": "operational_location",
    "physical-assets": "physical_location",
}


def object_collection(object_type):
    """The collection an ObjectType names. The collection name itself is accepted too."""
    key = " ".join(object_type.replace("-", " ").replace("_", " ").lower().split())
    collection = OBJECT_TYPES.get(key)
    if collection is None and key.replace(" ", "-") in OBJECT_TYPES.values():
        collection = key.replace(" ", "-")
    if collection is None:
        names = ", ".join(k for k in OBJECT_TYPES if k not in ("lot", "sublot", "operational location",
                                                               "operational location class"))
        raise ValueError(f"input ObjectType: {object_type!r} is not one of {names}")
    return collection


def find_property(properties, pid):
    """The property with this ID in a list of properties or in the properties nested in them."""
    for p in properties or []:
        if p.get("id") == pid:
            return p
        found = find_property(p.get("children"), pid)
        if found is not None:
            return found
    return None


def property_entries(p):
    return {"id": p.get("id"), "description": p.get("description"), "property_type": p.get("property_type"),
            "value": p.get("value"), "value_unit_of_measure": p.get("value_unit_of_measure"),
            "children_ids": [c.get("id") for c in p.get("children") or []]}


def location_entries(doc):
    return {"id": doc["id"], "description": doc.get("description"),
            "base_class_ids": _ids(doc, "operational_location_classes"),
            "parent_id": doc.get("parent"), "children_ids": _ids(doc, "children"),
            "property_ids": _common(doc)["property_ids"]}


def get_property(inputs, outputs, props):
    object_type, oid, pid = required(inputs, "ObjectType"), required(inputs, "ObjectID"), required(inputs, "PropertyID")
    collection = object_collection(object_type)
    doc = Mission95.from_props(props).find(collection, oid)
    if doc is None:
        return finish(inputs, outputs, False, f"No {object_type} '{oid}'", Property="")
    p = find_property(doc.get("properties"), pid)
    if p is None:
        return finish(inputs, outputs, False, f"No property '{pid}' on {object_type} '{oid}'", Property="")
    return finish(inputs, outputs, True, f"Read property '{pid}' of {object_type} '{oid}'",
                  Property=value_output(property_entries(p)))


def _new_value(raw, current):
    """The Value input as the value to store: a number when the property holds a number now and
    the text is one, otherwise the text. Blank clears the value."""
    if raw == "":
        return None
    if isinstance(current, (int, float)) and not isinstance(current, bool):
        try:
            n = float(raw)
        except ValueError:
            return raw
        if n == n and abs(n) != float("inf"):
            return int(n) if n.is_integer() else n
    return raw


def _find_in(m95, collections, oid):
    for collection in collections:
        doc = m95.find(collection, oid)
        if doc is not None:
            return collection, doc
    return None, None


def _patch_current(m95, collections, oid, change):
    """Patch the object with what change(collection, doc) returns, against the revision that was
    read; read again and retry when someone else changed the object. change returns None to
    leave the object alone. Returns False when there is no such object."""
    for attempt in range(5):
        collection, doc = _find_in(m95, collections, oid)
        if doc is None:
            return False
        body = change(collection, doc)
        if body is None:
            return True
        try:
            m95.patch(collection, oid, body, if_match=doc["revision"])
        except Mission95Error as e:
            if e.status == 409 and attempt < 4:
                continue
            raise
        return True


def set_property(inputs, outputs, props, id_input, collections, what):
    """Set the value of a property the object already has."""
    oid, pid, raw = required(inputs, id_input), required(inputs, "PropertyID"), text(inputs, "Value")
    result = {}

    def change(collection, doc):
        properties = doc.get("properties") or []
        p = find_property(properties, pid)
        result["found"] = p is not None
        if p is None:
            return None
        p["value"] = _new_value(raw, p.get("value"))
        return {"properties": properties}

    if not _patch_current(Mission95.from_props(props), collections, oid, change):
        return finish(inputs, outputs, False, f"No {what} '{oid}'")
    if not result["found"]:
        return finish(inputs, outputs, False, f"No property '{pid}' on {what} '{oid}'")
    done = f"set to '{raw}'" if raw else "cleared"
    return finish(inputs, outputs, True, f"Property '{pid}' of {what} '{oid}' {done}")


def set_location(inputs, outputs, props, id_input, collections, what):
    """Put the object at an operational location."""
    oid, location = required(inputs, id_input), required(inputs, "LocationID")
    m95 = Mission95.from_props(props)
    if _find_in(m95, collections, oid)[1] is None:
        return finish(inputs, outputs, False, f"No {what} '{oid}'")
    if m95.find("operational-locations", location) is None:
        return finish(inputs, outputs, False, f"No location '{location}'")

    def change(collection, doc):
        attribute = LOCATION_ATTRIBUTES[collection]
        return {attribute: location, attribute + "_type": "operational location"}

    if not _patch_current(m95, collections, oid, change):
        return finish(inputs, outputs, False, f"No {what} '{oid}'")
    return finish(inputs, outputs, True, f"Location of {what} '{oid}' set to '{location}'")

# ---- test specifications and test results ----

# The object types a test can be for -> the collection the object is in.
TESTABLE_TYPES = {
    "material class": "material-classes", "material definition": "material-definitions",
    "material lot": "material-lots", "material sublot": "material-sublots",
    "personnel class": "personnel-classes", "person": "persons",
    "equipment class": "equipment-classes", "equipment": "equipment",
    "physical asset class": "physical-asset-classes", "physical asset": "physical-assets",
}


def testable_type(object_type):
    """The testable object type an ObjectType names."""
    collection = object_collection(object_type)
    for name, c in TESTABLE_TYPES.items():
        if c == collection:
            return name
    raise ValueError(f"input ObjectType: {object_type!r} cannot be tested; it must be one of {', '.join(TESTABLE_TYPES)}")


def _testables(doc):
    """Testable objects as text: 'equipment:Oven'."""
    return [f"{t.get('object_type')}:{t.get('object_id')}" for t in doc.get("testable_objects") or []]


def _item_ids(doc, key):
    return [x.get("id") for x in doc.get(key) or []]


def test_specification_entries(doc):
    return {
        "id": doc["id"], "description": doc.get("description"), "version": doc.get("version"),
        "effective_start_date": doc.get("effective_start_date"), "effective_end_date": doc.get("effective_end_date"),
        "published_date": doc.get("published_date"),
        "test_sample_size": doc.get("test_sample_size"),
        "test_sample_size_unit_of_measure": doc.get("test_sample_size_unit_of_measure"),
        "physical_sample_required": doc.get("physical_sample_required"),
        "recurrence_quantity": doc.get("recurrence_quantity"),
        "recurrence_quantity_unit_of_measure": doc.get("recurrence_quantity_unit_of_measure"),
        "recurrence_time_interval": doc.get("recurrence_time_interval"),
        "parent_id": doc.get("parent"), "children_ids": _ids(doc, "children"),
        "testable_objects": _testables(doc), "property_ids": _item_ids(doc, "properties"),
        "criterion_ids": _item_ids(doc, "criteria"), "evaluated_property_ids": _item_ids(doc, "evaluated_properties"),
    }


def test_result_entries(doc):
    return {
        "id": doc["id"], "description": doc.get("description"),
        "test_specification_id": doc.get("test_specification"), "evaluation_date": doc.get("evaluation_date"),
        "evaluated_criterion_result": doc.get("evaluated_criterion_result"), "expiration": doc.get("expiration"),
        "operations_test_requirement": doc.get("operations_test_requirement"),
        "parent_id": doc.get("parent"), "children_ids": _ids(doc, "children"),
        "testable_objects": _testables(doc), "measurement_ids": _item_ids(doc, "property_measurements"),
    }


def _plain(*names):
    return lambda item: {n: item.get(n) for n in names}


criterion_entries = _plain("id", "description", "sequence", "expression", "result")
evaluated_property_entries = _plain("id", "description", "property_id", "test_specification_property", "work_definition")
measurement_entries = _plain("id", "description", "measurement_date", "value", "value_unit_of_measure", "expiration",
                             "evaluated_property", "property_id", "work_definition")


def get_item(inputs, outputs, props, owner_input, collection, owner_what, items, id_input, output, to_entries, what):
    """Read one of the items a test specification or test result holds, by the owner's ID and its own."""
    oid, iid = required(inputs, owner_input), required(inputs, id_input)
    doc = Mission95.from_props(props).find(collection, oid)
    if doc is None:
        return finish(inputs, outputs, False, f"No {owner_what} '{oid}'", **{output: ""})
    item = next((x for x in doc.get(items) or [] if x.get("id") == iid), None)
    if item is None:
        return finish(inputs, outputs, False, f"No {what} '{iid}' in {owner_what} '{oid}'", **{output: ""})
    return finish(inputs, outputs, True, f"Read {what} '{iid}' of {owner_what} '{oid}'",
                  **{output: value_output(to_entries(item))})


def get_list_for(inputs, outputs, props, collection, output, what):
    """The IDs of the test specifications or test results that are for an object, as a JSON array."""
    object_type, oid = required(inputs, "ObjectType"), required(inputs, "ObjectID")
    wanted = {"object_type": testable_type(object_type), "object_id": oid}
    found = [doc["id"] for doc in Mission95.from_props(props).id_matches(collection, "")
             if wanted in (doc.get("testable_objects") or [])]
    if not found:
        return finish(inputs, outputs, False, f"No {what} for {object_type} '{oid}'", **{output: [], "Count": 0})
    return finish(inputs, outputs, True, f"Found {len(found)} {what} for {object_type} '{oid}'",
                  **{output: found, "Count": len(found)})


def _now():
    import datetime
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def _testable_input(raw):
    """Testable objects given as text ('equipment:Oven') -> what Mission 95 stores."""
    out = []
    for entry in id_list(raw):
        kind, sep, oid = entry.partition(":")
        if not sep or not oid.strip():
            raise ValueError(f"testable object {entry!r} must be written as type:ID, such as equipment:Oven")
        out.append({"object_type": testable_type(kind), "object_id": oid.strip()})
    return out


def create_test_result(inputs, outputs, props):
    value = value_input(inputs, "TestResult")
    oid = as_text(value.get("id")).strip()
    if not oid:
        raise ValueError("input TestResult has no id")
    testables = _testable_input(value.get("testable_objects"))
    m95 = Mission95.from_props(props)
    if m95.find("test-results", oid) is not None:
        return finish(inputs, outputs, False, f"Test result '{oid}' already exists")
    spec, parent = as_text(value.get("test_specification_id")).strip(), as_text(value.get("parent_id")).strip()
    if spec and m95.find("test-specifications", spec) is None:
        return finish(inputs, outputs, False, f"No test specification '{spec}'")
    if parent and m95.find("test-results", parent) is None:
        return finish(inputs, outputs, False, f"No test result '{parent}' to be the parent of '{oid}'")
    for t in testables:
        if m95.find(TESTABLE_TYPES[t["object_type"]], t["object_id"]) is None:
            return finish(inputs, outputs, False, f"No {t['object_type']} '{t['object_id']}' to record '{oid}' for")
    body = {"id": oid, "test_specification": spec or None, "parent": parent or None, "testable_objects": testables}
    for entry in ("description", "evaluation_date", "evaluated_criterion_result", "expiration", "operations_test_requirement"):
        body[entry] = as_text(value.get(entry)).strip() or None
    m95.create("test-results", body)
    return finish(inputs, outputs, True, f"Created test result '{oid}'")


def set_test_result_evaluation(inputs, outputs, props):
    oid, result = required(inputs, "TestResultID"), required(inputs, "Result")
    change = lambda collection, doc: {"evaluated_criterion_result": result, "evaluation_date": _now()}
    if not _patch_current(Mission95.from_props(props), ("test-results",), oid, change):
        return finish(inputs, outputs, False, f"No test result '{oid}'")
    return finish(inputs, outputs, True, f"Test result '{oid}' evaluated as '{result}'")


def _measured(raw):
    """A measurement is a number when its text is one, otherwise the text."""
    try:
        n = _m95_decimal.Decimal(raw)
    except _m95_decimal.InvalidOperation:
        return raw
    if not n.is_finite():
        return raw
    return int(n) if n == n.to_integral_value() else float(n)


def record_property_measurement(inputs, outputs, props):
    """Add a measurement to a test result, or update the one with that ID."""
    oid, mid, raw = required(inputs, "TestResultID"), required(inputs, "MeasurementID"), required(inputs, "Value")
    optional = {"value_unit_of_measure": text(inputs, "UnitOfMeasure"),
                "evaluated_property": text(inputs, "EvaluatedPropertyID"), "property_id": text(inputs, "PropertyID")}
    result = {}

    def change(collection, doc):
        measurements = doc.get("property_measurements") or []
        m = next((x for x in measurements if x.get("id") == mid), None)
        result["added"] = m is None
        if m is None:
            m = {"id": mid}
            measurements.append(m)
        m.update(value=_measured(raw), measurement_date=_now())
        m.update({k: v for k, v in optional.items() if v})        # blank leaves what is there
        return {"property_measurements": measurements}

    if not _patch_current(Mission95.from_props(props), ("test-results",), oid, change):
        return finish(inputs, outputs, False, f"No test result '{oid}'")
    verb = "Recorded" if result["added"] else "Updated"
    return finish(inputs, outputs, True, f"{verb} measurement '{mid}' of test result '{oid}': {raw}")
# ---- END mission95_client ----
