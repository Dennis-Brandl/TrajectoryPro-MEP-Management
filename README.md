# TrajectoryPro Mission 95

Material, Equipment and Personnel data for TrajectoryPro, following the ISA-95 object models of
IEC 62264-2 Ed3 (resources and operations) and IEC 62264-4 Ed2 (work). It has:

- a **PostgreSQL database** of the ISA-95 models,
- a **web management application** to create, read, update and delete the data, with its own
  accounts and role-based access (separate from TrajectoryPro accounts),
- a **REST interface** for TrajectoryPro actions,
- **B2MML V7.0 import and export** (Part 2) for the resource models, operations test, operations
  definition, work schedule and work performance, with a pizza-shop sample data set.
- **TrajectoryPro actions** (Part 3): five Mission Autopilot environments whose actions read and
  update material, equipment, physical asset, personnel and test data from a workflow.

## Run with Docker

```sh
cp .env.example .env          # set MISSION95_DB_PASSWORD
docker compose up --build -d
```

Open <http://localhost:3010>. The first visit asks you to create the first administrator.

Data is in the `pgdata` volume. `docker compose up --build` keeps it; `docker compose down -v`
deletes it.

A newer version upgrades the database when it starts: it creates the tables that are missing, adds
the columns and indexes that are missing from the tables that exist, seeds the enumerations that
are new and gives the `Viewer` and `Editor` roles the model areas that are new. It only adds: your
data, and any column a newer version no longer uses, stay as they are. Back up the volume before an
upgrade all the same.

## Run locally (no Docker)

Needs Python 3.11+, Node 20+ and a PostgreSQL database you can connect to.

```sh
cd frontend && npm install && npm run build && cd ..
cd backend && python -m venv .venv && .venv/Scripts/pip install -e .     # bin/ instead of Scripts/ on Linux/macOS
export MISSION95_DATABASE_URL=postgresql://user:password@localhost:5432/mission95     # PowerShell: $env:MISSION95_DATABASE_URL = "..."
.venv/Scripts/python -m mission95
```

The tables are created on first start.

| Variable | Default | Meaning |
|---|---|---|
| `MISSION95_DATABASE_URL` | (required) | PostgreSQL connection URL |
| `MISSION95_HOST` / `MISSION95_PORT` | `127.0.0.1` / `3010` | Listen address |
| `MISSION95_SESSION_HOURS` | `12` | How long a sign-in lasts |
| `MISSION95_COOKIE_SECURE` | `false` | Set `true` when served over HTTPS |
| `MISSION95_STATIC_DIR` | `frontend/dist` | Built web app |

## The data model

`backend/mission95/catalogue.py` declares every model once. The database tables, validation, the REST API
and the forms in the web app are all generated from it, so a model change is made in one place.

The web app's left pane shows the models as a tree with three top levels. "Part" is the part of
IEC 62264 that defines the model; workcenters are not from the standard.

**Resource Information**

| Model | Part, clause | Collections |
|---|---|---|
| Operational location | 2, 5.3 | `operational-location-classes`, `operational-locations` |
| Personnel | 2, 5.4 | `personnel-classes`, `persons` |
| Role-based equipment | 2, 5.5 | `equipment-classes`, `equipment` |
| Physical asset | 2, 5.6 | `physical-asset-classes`, `physical-assets`, `equipment-asset-mappings` |
| Material | 2, 5.7 | `material-classes`, `material-definitions`, `material-lots`, `material-sublots` |
| Resource relationship network | 4, 5 | `resource-network-connection-types`, `resource-relationship-networks` |
| Workcenter | — | `workcenters` |

**Operations Information**

| Model | Part, clause | Collections |
|---|---|---|
| Operations definition | 2, 6.1 | `operations-material-bills`, `operations-definitions` |
| Operations schedule | 2, 6.2 | `operations-schedules`, `operations-requests`, `segment-requirements` |
| Operations performance | 2, 6.3 | `operations-performances`, `operations-responses`, `segment-responses` |
| Operations capability | 2, 6.4 | `operations-capabilities` |
| Operations test | 2, 5.9 | `test-specifications`, `test-results` |

**Work Information**

| Model | Part, clause | Collections |
|---|---|---|
| Work definition | 4, 6 | `work-masters` |
| Work schedule | 4, 7 | `work-schedules`, `work-requests`, `job-orders`, `job-lists` |
| Work performance | 4, 8 | `work-performances`, `work-responses`, `job-responses`, `job-response-lists` |
| Work capability | 4, 9 | `work-capabilities` |
| Work master capability | 4, 10 | `work-master-capabilities` |
| Work calendar | 4, 13 | `work-calendar-definitions`, `work-calendars` |

Differences from the standard's models:

- **No `hierarchy_scope`**, on objects or on anything nested inside them.
- **`parent`** on every object the standard gives a child hierarchy: operational location classes,
  operational locations, equipment classes, equipment, physical asset classes, physical assets, test
  specifications, test results, segment requirements, segment responses, work masters, work
  schedules, work requests, work performances, work responses and work master capabilities, as well
  as workcenters. `parent` is the stored column; `children` is derived from it. Writing a `children`
  list sets the parent of those objects.
- **Requests, job orders and responses are objects of their own**, not parts nested inside their
  schedule or performance. Each names what it belongs to (`work_request` on a job order,
  `operations_response` on a segment response, ...) and the container lists them in a derived,
  read-only attribute (`job_orders` on a work request, ...). So one job response can be created or
  changed without rewriting the whole work performance, and an ID is unique across the database
  rather than within its request.
- **Requirements, actuals and capabilities** (personnel, equipment, physical asset, material) and
  parameters and data are parts of the object that owns them. Their references to classes, persons,
  equipment, physical assets, definitions, lots and sublots are checked.
- **A resource reference** in a resource relationship network is a resource type and ID. The ID must
  exist when the type is one stored here; process segments and operations segments are not.
- **Workflows are TrajectoryPro workflows.** IEC 62264-4 workflow specifications are not included.
  Instead, these objects hold a list of TrajectoryPro workflow IDs, `workflow_ids`: operations
  definitions, schedules, requests, performances and responses, work masters and work master
  capabilities. These hold one, `workflow_id`: work schedules, work requests, job orders, work
  performances, work responses, job responses and work capabilities. The workflows are in
  TrajectoryPro, so the IDs are not checked.
- **Workcenters** (`workcenters`) are a hierarchy of their own, not from the standard: `id`,
  `name`, `description` and `parent`.
- **Not included:** process segment capability and operations segment capability (clauses 6.5 and
  6.6 of Part 2), requested segment response, work directives, workflow specifications, work
  alerts, work KPIs and work records.
- **`status`** on persons, equipment and physical assets, as well as material lots and sublots.
- **Editable enumerations**, one table each: `operational-location-types`,
  `physical-location-types`, `storage-location-types`, `material-lot-statuses` (lots and sublots),
  `physical-asset-statuses`, `equipment-statuses`, `person-statuses`. Renaming a value updates every
  object that uses it. A value in use cannot be deleted. The location types `operational location`,
  `equipment` and `physical asset` cannot be renamed or deleted: a location of one of those types is
  checked against the objects of that kind, and the `Set...Location` actions set the type by name.

How it is stored:

- One table per object type, keyed by the ISA-95 `id`. References are foreign keys, so an object
  that is still referenced cannot be deleted.
- Lists of references (`equipment_classes`, `test_specifications`, ...) are link tables.
- Contained parts (properties, criteria, measurements, bill items, segments and their
  specifications) are child tables. Nested properties and bill items point at their parent row.
- A location (`operational_location`, `physical_location`, `storage_location`) is text. When its
  type is `operational location`, `equipment` or `physical asset`, it must be the ID of an existing
  object of that kind.
- Every create, update and delete is written to a `history` table with who made it and the
  resulting document.

## REST interface

Interactive documentation is at `/docs`. Sign in through the web app, or send an API key
(Administration > API keys) as `Authorization: Bearer <key>`. An API key has the permissions of one
role.

| Route | Purpose |
|---|---|
| `GET /v1/models` | The model catalogue |
| `GET /v1/{collection}` | List. Filters: any top-level attribute (`?status=available`, `?equipment_classes=Filler`, `?workflow_ids=Bake%20pizza`, `?parent=null`), `q` (search ID, name and description), `limit`, `offset` |
| `POST /v1/{collection}` | Create |
| `GET /v1/{collection}/{id}` | Read |
| `PUT /v1/{collection}/{id}` | Replace. `If-Match: <revision>` refuses the update if the object changed since it was read |
| `PATCH /v1/{collection}/{id}` | Change only the top-level attributes sent |
| `DELETE /v1/{collection}/{id}` | Delete |
| `GET /v1/{collection}/{id}/history` | Change history |
| `GET /v1/enumerations` | All enumerations and their values |
| `GET, POST /v1/enumerations/{name}`; `PUT, DELETE /v1/enumerations/{name}/{value}` | Edit an enumeration |

Errors are `{"error", "message", "details"}` with status 400 (invalid), 401, 403, 404, 409
(duplicate, stale revision, still in use, protected), 413 (a body over 10 MB, or over 50 MB for a
B2MML import) or 422 (refers to something that does not exist).

An object cannot be deleted while another refers to it, whether through a reference, as the
location of a lot, a person, a piece of equipment or a physical asset, as a testable object, or as
a resource in a resource relationship network.

## TrajectoryPro actions

The 55 actions are offered through five environments, so that a workflow brings in only the parts
it uses. A workflow can use more than one. An action is written once, in the action library
`Mission 95 Actions`; an environment refers to the actions it needs and has the Value Types those
actions use.

| Environment | Actions | Value Types |
|---|---|---|
| `Mission 95 Material` | 25: lots, sublots, assemblies, material classes and definitions | `MaterialClass`, `MaterialDefinition`, `Material` |
| `Mission 95 Equipment` | 11: equipment and equipment classes | `EquipmentClass`, `Equipment` |
| `Mission 95 Physical Assets` | 10: physical assets and physical asset classes | `PhysicalAssetClass`, `PhysicalAsset` |
| `Mission 95 Personnel` | 11: persons and personnel classes | `PersonnelClass`, `Person` |
| `Mission 95 Tests` | 18: test specifications and test results | `TestSpecification`, `TestCriterion`, `EvaluatedProperty`, `TestResult`, `PropertyMeasurement` |

Each count includes the five actions that are in every environment (`GetProperty`, `GetLocation`,
`SetLocationProperty`, `PushToQueue`, `RemoveFromQueue`), and every environment also has the
`Property` and `Location` Value Types. A maintenance workflow might use Physical Assets and Tests,
a quality workflow Tests and Material, and a warehouse workflow Material alone.

**The action library needs Mission Autopilot 4.0.0 or later.** Earlier versions cannot hold one
action in more than one environment, so they cannot take all five bundles.

`actions/dist/` holds the packages, built from the same definition:

| File | Load it into | Contains |
|---|---|---|
| `Mission 95(1.0.0).WFenvirLibX` | Mission Designer | The five environments with their Value Types, and the action library with the 55 action specifications |
| `Mission 95 Material.WFenvirBundleX`, `Mission 95 Equipment.WFenvirBundleX`, `Mission 95 Physical Assets.WFenvirBundleX`, `Mission 95 Personnel.WFenvirBundleX`, `Mission 95 Tests.WFenvirBundleX` | Mission Autopilot (Environments > Upload Package) | One environment each, with its action specifications and the Python code of its actions. An action that is in several environments has the same ID and the same code in each bundle |

The action code calls the REST interface. Each environment has its own `Mission95` action property.
After uploading a bundle, open that environment's `Mission95` action property in Mission Autopilot
and set:

| Entry | Value |
|---|---|
| `BaseURL` | Where Mission Autopilot reaches Mission 95. The default, `http://host.docker.internal:3010`, works when both run under Docker Desktop on one machine. |
| `ApiKey` | A Mission 95 API key (Administration > API keys). Its role needs read, create and update on Material and Operations test, and read and update on Role-based equipment, Personnel, Physical asset and Operational location. Leave it blank to use the `MISSION95_API_KEY` variable of the Mission Autopilot container. |
| `TimeoutSeconds` | Time allowed for one request (15). |

The same API key can be stored in all five environments. Uploading a bundle again replaces the
`Mission95` property of that environment with the packaged values, which clears its `ApiKey`: set
it again after each upload, or keep the key in `MISSION95_API_KEY`.

### Actions

Every input and output is text. Every action also takes the input `ErrorOnFail` and returns
`Success` and `Message`. When an action cannot do what it was asked because an object it refers to
was not found, the result depends on `ErrorOnFail`:

- `false` (the default): the action completes with `Success` = `false` and the reason in
  `Message`, and the workflow can branch on it.
- `true`: the action fails with that message, so the workflow can handle it with TRY and CATCH.

Other problems fail the action whatever `ErrorOnFail` says: a missing input, an `ObjectType` that is not known, a status that is not
in Mission 95's status list, consuming more than a lot holds, or Mission 95 being unreachable.

The Environment column gives the environment an action is in, without the `Mission 95` at the start
of its name. A row with several actions lists the environments in the order of its actions.

| Action | Environment | Inputs | Outputs | What it does |
|---|---|---|---|---|
| `GetLotInformation` | Material | `LotID` | `Material` | Reads a material lot |
| `GetSublotInformation` | Material | `SublotID` | `Material` | Reads a material sublot |
| `GetAssemblyInformation` | Material | `AssemblyID` | `Material` | Reads a lot or sublot; `assembly_ids` are what it is assembled from |
| `GetEquipmentInformation` | Equipment | `EquipmentID` | `Equipment` | Reads a piece of equipment |
| `GetPhysicalAssetInformation` | Physical Assets | `PhysicalAssetID` | `PhysicalAsset` | Reads a physical asset |
| `GetPersonInformation` | Personnel | `PersonID` | `Person` | Reads a person |
| `GetMaterialClass`, `GetMaterialDefinition`, `GetEquipmentClass`, `GetPhysicalAssetClass`, `GetPersonnelClass` | Material, Equipment, Physical Assets, Personnel | `ID` | `MaterialClass`, `MaterialDefinition`, `EquipmentClass`, `PhysicalAssetClass` or `PersonnelClass` | Reads a class or a material definition |
| `GetListOfMaterialClasses`, `GetListOfMaterialDefinitions`, `GetListOfEquipmentClasses`, `GetListOfPhysicalAssetClasses`, `GetListOfPersonnelClasses` | Material, Equipment, Physical Assets, Personnel | `MatchString` | `MaterialClasses`, `MaterialDefinitions`, `EquipmentClasses`, `PhysicalAssetClasses` or `PersonnelClasses`; `Count` | Lists the IDs of the classes or definitions whose ID contains `MatchString`; `Success` is `false` when there are none |
| `GetProperty` | All | `ObjectType`, `ObjectID`, `PropertyID` | `Property` | Reads a property of an object |
| `GetLocation` | All | `ID` | `Location` | Reads a location (an operational location) |
| `SetLotProperty`, `SetSublotProperty`, `SetAssemblyProperty`, `SetEquipmentProperty`, `SetPhysicalAssetProperty`, `SetPersonProperty`, `SetLocationProperty` | Material, Equipment, Physical Assets, Personnel; `SetLocationProperty` in all | `LotID`, `SublotID`, `AssemblyID`, `EquipmentID`, `PhysicalAssetID`, `PersonID` or `LocationID`; `PropertyID`, `Value` | | Sets the value of a property the object already has; `Success` is `false` when it has no such property |
| `SetLotLocation`, `SetSublotLocation`, `SetAssemblyLocation`, `SetEquipmentLocation`, `SetPhysicalAssetLocation`, `SetPersonLocation` | Material, Equipment, Physical Assets, Personnel | `LotID`, `SublotID`, `AssemblyID`, `EquipmentID`, `PhysicalAssetID` or `PersonID`; `LocationID` | | Puts the object at an operational location; `Success` is `false` when there is no such location |
| `GetTestSpecification`, `GetTestResult` | Tests | `ID` | `TestSpecification` or `TestResult` | Reads a test specification or a test result |
| `GetTestCriterion`, `GetEvaluatedProperty` | Tests | `TestSpecificationID`; `CriterionID` or `EvaluatedPropertyID` | `TestCriterion` or `EvaluatedProperty` | Reads a criterion or an evaluated property of a test specification |
| `GetPropertyMeasurement` | Tests | `TestResultID`, `MeasurementID` | `PropertyMeasurement` | Reads a measurement of a test result |
| `GetListOfTestSpecifications`, `GetListOfTestResults` | Tests | `MatchString` | `TestSpecifications` or `TestResults`; `Count` | Lists the IDs of those whose ID contains `MatchString` |
| `GetListOfTestSpecificationsFor`, `GetListOfTestResultsFor` | Tests | `ObjectType`, `ObjectID` | `TestSpecifications` or `TestResults`; `Count` | Lists the IDs of the test specifications that specify a test for an object, or of the test results recorded for it |
| `CreateTestResult` | Tests | `TestResult` | | Creates a test result; `Success` is `false` when the ID exists, or when its test specification, parent or a testable object does not |
| `RecordPropertyMeasurement` | Tests | `TestResultID`, `MeasurementID`, `Value`, `UnitOfMeasure`, `EvaluatedPropertyID`, `PropertyID` | | Adds a measurement to a test result, or updates the one with that ID, and sets its measurement date to now |
| `SetTestResultEvaluation` | Tests | `TestResultID`, `Result` | | Sets the evaluated criterion result of a test result and its evaluation date to now |
| `SetTestSpecificationProperty` | Tests | `TestSpecificationID`, `PropertyID`, `Value` | | Sets the value of a property the test specification already has |
| `SetMaterialStatus` | Material | `LotID`, `Status` | | Sets the status of a lot, or of a sublot when given a sublot ID |
| `SetEquipmentStatus` | Equipment | `EquipmentID`, `Status` | | Sets the status of a piece of equipment |
| `SetPersonStatus` | Personnel | `PersonID`, `Status` | | Sets the status of a person |
| `ProduceLot`, `ProduceSublot` | Material | `LotID` or `SublotID`, `Quantity` | `NewQuantity` | Adds to the quantity |
| `ConsumeLot`, `ConsumeSublot` | Material | `LotID` or `SublotID`, `Quantity` | `NewQuantity` | Subtracts from the quantity; fails rather than go below zero |
| `CreateAssembly` | Material | `Material` | | Records that the material is assembled from the lots and sublots in its `assembly_ids`. A material that is not yet a lot or sublot is created as a lot |
| `DeleteAssembly` | Material | `Material` | | Removes those assembled-from links. The lot or sublot and its former parts stay |
| `RemoveFromQueue` | All | `List` | `Item`, `Remaining`, `List` | Takes the first item off a list; `Success` is `false` when the list is empty |
| `PushToQueue` | All | `List`, `Item` | `List`, `Count` | Adds an item to the end of a list |

The list actions compare `MatchString` with the ID only, in any case, anywhere in the ID, so the
start of an ID works too; a blank `MatchString` lists them all. The list output is a JSON array of
the IDs, in ID order, such as `["CRUST","PACKAGING"]`, and `[]` when nothing matches. Read one of
them with the matching `Get...` action, or work through the list with `RemoveFromQueue`.

A property has no ID of its own in Mission 95: it belongs to one object, and two objects can each
have a property called `Capacity`. So `GetProperty` names the object too. `ObjectType` is one of
`material lot`, `material sublot`, `material class`, `material definition`, `equipment`,
`equipment class`, `physical asset`, `physical asset class`, `person`, `personnel class`,
`location`, `location class` or `test specification`, in any case. A property nested in another property is found by its
own ID. The `Set...Property` actions change the value only: they never add a property. `Value` is
stored as a number when the property holds a number now and the text is one, otherwise as text; a
blank `Value` clears it.

The `Set...Location` actions set the storage location of a lot, sublot or assembly, the
operational location of a piece of equipment or a person, and the physical location of a physical
asset, each with the location type `operational location`. `AssemblyID` is the ID of the lot or
sublot that is the assembly.

The actions record test results; they do not write test specifications, apart from the value of a
property. A workflow creates a result with `CreateTestResult`, adds its measurements one at a time
with `RecordPropertyMeasurement`, and closes it with `SetTestResultEvaluation`. Criteria, evaluated
properties and measurements belong to one test specification or test result, so they are read with
its ID and their own. A testable object is written as its type and ID, `equipment:Oven` or
`material lot:LOT-1`; the types, also for the `ObjectType` of the two `...For` lists, are
`material class`, `material definition`, `material lot`, `material sublot`, `personnel class`,
`person`, `equipment class`, `equipment`, `physical asset class` and `physical asset`. A
measurement's `Value` is stored as a number when it is one, otherwise as text. In
`RecordPropertyMeasurement`, a blank `UnitOfMeasure`, `EvaluatedPropertyID` or `PropertyID` leaves
an existing measurement's entry as it is. `CreateTestResult` does not use `children_ids` and
`measurement_ids`.

The two queue actions do not use Mission 95. A list is comma-separated text
(`extracheese, mushrooms`) or a JSON array (`["extracheese", "mushrooms"]`), and the `List` output
comes back in the form it was given in. An action cannot change its input, so point the `List`
output at the same property as the input to update the queue.

### Value Types

A Value Type output fills a Value Property entry by entry. Entries ending in `_ids` hold a JSON
array of IDs, such as `["A","B"]`. `testable_objects` holds a JSON array of `type:ID` entries, such as
`["equipment:Oven"]`.

| Value Type | Entries |
|---|---|
| `Material` | `id`, `description`, `status`, `quantity`, `quantity_unit_of_measure`, `material_definition_ids`, `property_ids`, `sublot_ids`, `test_specification_ids`, `assembly_ids` |
| `Equipment` | `id`, `description`, `equipment_level`, `status`, `spatial_definition`, `operational_location`, `operational_location_type`, `equipment_class_ids`, `parent_id`, `children_ids`, `property_ids`, `test_specification_ids` |
| `PhysicalAsset` | `id`, `description`, `status`, `spatial_definition`, `physical_location`, `physical_location_type`, `physical_asset_class_ids`, `parent_id`, `children_ids`, `property_ids`, `test_specification_ids` |
| `Person` | `id`, `description`, `name`, `status`, `spatial_definition`, `operational_location`, `operational_location_type`, `personnel_class_ids`, `property_ids`, `test_specification_ids` |
| `MaterialClass` | `id`, `description`, `base_class_ids`, `property_ids`, `test_specification_ids`, `assembly_ids` |
| `MaterialDefinition` | `id`, `description`, `material_class_ids`, `property_ids`, `test_specification_ids`, `assembly_ids` |
| `EquipmentClass`, `PhysicalAssetClass` | `id`, `description`, `base_class_ids`, `parent_id`, `children_ids`, `property_ids`, `test_specification_ids` |
| `PersonnelClass` | `id`, `description`, `base_class_ids`, `property_ids`, `test_specification_ids` |
| `Property` | `id`, `description`, `property_type`, `value`, `value_unit_of_measure`, `children_ids` |
| `Location` | `id`, `description`, `base_class_ids`, `parent_id`, `children_ids`, `property_ids` |
| `TestSpecification` | `id`, `description`, `version`, `effective_start_date`, `effective_end_date`, `published_date`, `test_sample_size`, `test_sample_size_unit_of_measure`, `physical_sample_required`, `recurrence_quantity`, `recurrence_quantity_unit_of_measure`, `recurrence_time_interval`, `parent_id`, `children_ids`, `testable_objects`, `property_ids`, `criterion_ids`, `evaluated_property_ids` |
| `TestCriterion` | `id`, `description`, `sequence`, `expression`, `result` |
| `EvaluatedProperty` | `id`, `description`, `property_id`, `test_specification_property`, `work_definition` |
| `TestResult` | `id`, `description`, `test_specification_id`, `evaluation_date`, `evaluated_criterion_result`, `expiration`, `operations_test_requirement`, `parent_id`, `children_ids`, `testable_objects`, `measurement_ids` |
| `PropertyMeasurement` | `id`, `description`, `measurement_date`, `value`, `value_unit_of_measure`, `expiration`, `evaluated_property`, `property_id`, `work_definition` |

`Material` stands for a lot, a sublot or a material assembly, and `Equipment` for a piece of
equipment or an equipment assembly (`children_ids` are the equipment it is made up of). A sublot's
`material_definition_ids` is that of its lot. `property_type` of a `Property` is only set on a
property of a class, and its `children_ids` are the properties nested in it. `base_class_ids` of a
`Location` are its operational location classes.

### Test workflow

`samples/action-test/Mission 95 Action Test(1.0.0).WFmasterX` is a workflow that uses all five
environments and calls every action. Import it into Mission Designer; it brings the Mission 95
environments and action library with it. It expects the Mama Jane's sample and `test-lots.json` to
be loaded, and leaves that data as it found it, so it can be run again.

Its 77 action steps run in one line. An action that is in every environment is called once through
each of them, in steps named for the environment, such as *Get Property - Material*. The steps are:
the six reads, the four status changes, consume and produce on a sublot and a lot, create and
delete an assembly (`PIZZA-LOT-TEST`), the two queue actions on a `Toppings` property, the five
class and definition reads, the five lists, a property and a location read, and the thirteen
property and location changes. The changes set the oven's `Capacity` and the locations to the
values the sample already has. The steps that ask for physical assets, which the sample does not
have, the *Set ... Property* steps on objects without properties, and the thirteen test steps, for
which the sample has no test specifications or test results, complete with `Success` = `false`. The
last step, *Missing Lot*, does the same for a lot with `ErrorOnFail` = `true`: the action fails,
its TRY sends the workflow to the CATCH, and the RETURN completes the step.
`samples/action-test/generate.py` writes the package.

### Changing the actions

The environments, actions and Value Types are declared in `actions/mission95.json`. Each action
names the environments it is in with `"environments"`: a list of environment keys, or `"all"`. The
build fails on an action that names none, and on a Value Type that no action uses. Each action's
code is `actions/handlers/<Action>/IN_PROGRESS.py`; the shared code in
`actions/common/mission95_client.py` is copied into each one at build time, because Mission
Autopilot runs an action's code as a single file. After a change, rebuild and commit the packages:

```sh
python actions/build.py
python actions/action_doc.py ACTIONS.html
chrome --headless --no-pdf-header-footer --print-to-pdf=ACTIONS.pdf ACTIONS.html
```

`ACTIONS.pdf` is the action catalogue: every action's inputs and outputs, and the Value Types.

`HELP.pdf` is the help file for the actions: it explains each object in the words of IEC 62264-2, says what
Mission 95 holds for it, and describes the actions that work on it. It is generated the same way, by
`python actions/help_doc.py HELP.html`.

The tests run every action's built code against the REST interface, and fail when
`actions/dist/` is out of date.

## B2MML import and export

B2MML V7.0 XML, from the web app (Exchange > B2MML import and export), the REST interface, or the
command line.

| Route | Purpose |
|---|---|
| `GET /v1/b2mml/{area}` | One document with every object of a model area: `operational-location`, `personnel`, `role-based-equipment`, `physical-asset`, `material`, `operations-test`, `operations-definition`. For `work-schedule` and `work-performance`, a zip archive (see below) |
| `GET /v1/b2mml` | A zip archive of all of them |
| `POST /v1/b2mml` | Import. The body is an XML document, a zip archive of XML documents, or JSON `{"files": [{"name", "content_base64"}]}` (the file's own bytes, in whatever encoding its XML declaration names; `content` takes text instead). At most 50 MB. `?dry_run=true` checks and reports without storing |

```sh
python -m mission95 import [--dry-run] FILE...     # XML files or zip archives, imported together
python -m mission95 export DIRECTORY               # one file per model area; a folder for work schedule and performance
```

Import rules:

- Everything sent in one import is stored together or not at all. Files may refer to each other in
  any order.
- Objects are created or updated by ID. An attribute the file does not mention is left unchanged on
  an existing object; a list that is present replaces the stored list. Nothing is deleted.
- It reads the `...Information` documents, single objects (`<Equipment>`, `<MaterialLot>`,
  `<WorkSchedule>`, `<JobResponse>`, ...) and transaction messages (`SyncEquipmentInformation`, ...);
  the verb of a message is not interpreted.
- The report lists every element that was read but not stored (`HierarchyScope`, `Version` where the
  model has none, ...).
- Documents with a DOCTYPE are refused.

How the models map:

- Exports follow the element sequence of the V7.0 schemas. `backend/mission95/b2mml_v7.json` holds that
  sequence and the code lists, extracted from the schemas.
- `parent`/`children` are written as nested objects (`EquipmentChild`, ...). Sublots are nested in
  their lot, equipment asset mappings in their physical asset, child segments in their segment, and
  a segment dependency in the segment it starts from.
- B2MML V7.0 has no information document for work schedule or work performance. Each work schedule
  is a document, with its work requests and their job orders nested in it; each work performance
  likewise, with its work responses and their job responses. Job lists and job response lists are
  documents too, and so is a request, order or response that belongs to no schedule or performance.
  An export of these two areas is therefore a set of files, `work-schedule/WorkSchedule-<ID>-<n>.xml`.
- The other new models (operations schedule, performance and capability, work definition, work
  capability, work calendar, resource relationship network, workcenter) have no B2MML mapping yet.
- Attributes that B2MML V7.0 has no element for are written in the B2MML extension namespace
  (`http://www.mesa.org/xml/B2MML-AllExtensions`), after the standard elements:
  `Status` of a person, equipment and physical asset; `TestSpecificationID` of a test result; the
  typed list of testable objects (`TestableObject`); material classes and definitions of a bill
  item; the ID and description of an equipment asset mapping; the exact duration and unit of a
  segment; the second and later classes of an operational location; the TrajectoryPro workflow
  IDs (`WorkflowID`) of operations definitions and of work schedule and performance objects; a priority that is not a number (`Priority` is numeric in the schema).
- A plain `TestableObjectID` is resolved on import to whichever kind of object has that ID.
- A value keeps its type through `DataType`. A value with no `DataType` is read as text.
- Location types and statuses are matched to the enumeration values without regard to case. A value
  that is not in the enumeration is refused; add it to the enumeration first.

The Business To Manufacturing Markup Language (B2MML) is used courtesy of MESA International.

## Sample data: a pizza shop

`samples/pizza-shop/` holds nine B2MML files: the shop's locations, four staff and their
qualifications, the ovens (with their racks), mixer, prep table and cooler, the machines behind
them, ingredients with lots and sublots, receiving and cooler checks with results, the definition
of how a pepperoni pizza is made, the work schedule of one day (customer orders as work requests,
one job order per pizza) and the work performance that reports what was made.

```sh
docker exec trajectorypro-mission-95-app-1 sh -c "python -m mission95 import samples/pizza-shop/*.xml"
```

or choose the nine files on the B2MML page of the web app.

Each pizza is a material lot, and the job order that made it has the same ID. The job response of
that order records who made the pizza, on which equipment, and from which lots and sublots, as
references to the stored person, equipment and material:

```
GET /v1/job-orders/ORDER-1042-PIZZA-1
  work_request            ORDER-1042                             the customer order
  job_responses           ["ORDER-1042-PIZZA-1-DONE"]

GET /v1/job-responses/ORDER-1042-PIZZA-1-DONE
  personnel_actuals       MADE-BY   persons          ["TONY-BELL"]
  equipment_actuals       BAKED-ON  equipment        ["OVEN-1-RACK-2"]
  material_actuals        SAUCE     material_sublots ["SAUCE-LOT-S5521-TUB-A"]   consumed, 0.09 kg
                          PIZZA     material_lots    ["ORDER-1042-PIZZA-1"]      produced
  job_response_data       BAKED-AT, BAKE-TEMPERATURE = 290 °C

GET /v1/material-lots?assembled_from_sublots=SAUCE-LOT-S5521-TUB-B     every pizza made from that tub
```

The pizza lot also keeps its genealogy (`assembled_from_lots`, `assembled_from_sublots`), which is
what answers the last question: the list filters work on an object's own attributes, not on the
actuals nested inside a job response.

## Sample data: Mama Jane's Pizza

`samples/mama-janes/mama-janes.json` is the Mama Jane's example of Mission Commander and Mission
Designer, as stored here. Load it with

```sh
docker exec trajectorypro-mission-95-app-1 python -m mission95 load samples/mama-janes/mama-janes.json
```

`load` reads JSON files of the form `{"collection": [object, ...], ...}`, in order, and creates each
object or replaces the one with the same ID. A file is loaded whole or not at all; `--dry-run`
checks it without storing anything.

What it holds, and where it comes from:

| Here | From |
|---|---|
| Workcenters `MAMA-JANES` > `MAMA-JANES-FIRST-SHOP` > front counter and kitchen | Commander work center *Mama Jane's First Pizza Shop* |
| Personnel classes (`Order Taker`, ...) and the eight persons, by login name | Commander UI roles and the work center's users |
| Equipment `CrustStation`, `ToppingsStation`, `Oven` (slots 1 to 4), `Cooling Rack` (spaces 1 and 2), `BoxingStation` | Resources of *Mama Jane's Pizza Environment* and the named pools of *Pizza - Make and Cook* |
| Material definitions for the sizes, crusts and toppings, with prices | The order form and the *Calculate Price* script |
| Operations definitions and work masters `…-COUNTER-ORDER` and `…-MAKE-AND-COOK`, one segment per step | *Pizza - Counter Order Screen* 1.0.0 and *Pizza - Make and Cook* 1.1.0 |
| Operations schedule, request, performance and response; work schedule and performance for 2026-12-07 | Five orders, each with a counter job and a make-and-cook job; order 104 is overcooked once and remade |

The workflow IDs are the IDs of the two workflows loaded in the Commander work center (the Designer
specification IDs): `589bdf50-398e-40df-802d-1cc0cb74a32a` for *Pizza - Counter Order Screen* and
`c22a084b-a62f-441c-9cda-c97e7c096b84` for *Pizza - Make and Cook*. `GET
/v1/job-orders?workflow_id=c22a084b-a62f-441c-9cda-c97e7c096b84` lists the five pizzas made with it.

`samples/mama-janes/generate.py` writes the file; change that and run it rather than editing the JSON.

`samples/mama-janes/test-lots.json` adds made-up material for trying the TrajectoryPro actions: 12
lots of crusts, toppings, boxes and labels (`LOT-…`), each split into sublots `-A` and `-B`, and 4
pizzas (`PIZZA-LOT-001` to `-004`) assembled from them. Load it after `mama-janes.json`;
`generate_test_lots.py` writes it.

## Accounts and roles

- An **administrator** has full access and manages users, roles and API keys.
- A **role** grants read, create, update and delete separately for each model area, plus editing of
  enumerations. A user can have several roles. New databases start with `Viewer` and `Editor`.
- Everyone who is signed in can read the enumerations and the model catalogue.

## Development

```sh
docker compose up -d postgres
docker exec trajectorypro-mission-95-postgres-1 psql -U mission95 -d mission95 -c "CREATE DATABASE mission95_test"
cd backend && pip install -e ".[dev]"
MISSION95_TEST_DATABASE_URL=postgresql://mission95:<password>@127.0.0.1:54329/mission95_test python -m pytest
```

The tests wipe the database they are pointed at. For UI work, run the backend and then
`npm run dev` in `frontend/` (port 5180, API calls are forwarded to port 3010).

`MODELS.pdf` lists every object type and attribute. It is generated from the catalogue; after changing
`backend/mission95/catalogue.py`, rebuild it:

```sh
cd backend && python -m mission95.model_doc ../MODELS.html
chrome --headless --no-pdf-header-footer --print-to-pdf=../MODELS.pdf ../MODELS.html
```

`TrajectoryPro-ActionLibraries/` is an earlier project kept for reference only.

## Licence

Mission 95 is licensed under the [Apache License, Version 2.0](LICENSE).
