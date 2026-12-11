# {{mission95_client}}


def execute(inputs, outputs, props, action_props):
    # Records that the Material is assembled from the lots and sublots in its assembly_ids.
    # A Material that is not yet a lot or sublot is created as a lot.
    material = value_input(inputs, "Material")
    oid = as_text(material.get("id")).strip()
    if not oid:
        raise ValueError("input Material has no id")
    m95 = Mission95.from_props(props)

    parts = {"material-lots": [], "material-sublots": []}
    for part in id_list(material.get("assembly_ids")):
        collection, _ = m95.find_material(part)
        if collection is None:
            return finish(inputs, outputs, False, f"No lot or sublot '{part}' to assemble '{oid}' from")
        parts[collection].append(part)
    links = {"assembled_from_lots": parts["material-lots"], "assembled_from_sublots": parts["material-sublots"]}
    count = len(parts["material-lots"]) + len(parts["material-sublots"])

    collection, existing = m95.find_material(oid)
    if existing is not None:
        m95.patch(collection, oid, links)
        return finish(inputs, outputs, True, f"'{oid}' is now assembled from {count} lot(s) and sublot(s)")

    lot = {"id": oid, **links}
    definitions = id_list(material.get("material_definition_ids"))
    if definitions:
        if m95.find("material-definitions", definitions[0]) is None:
            return finish(inputs, outputs, False, f"No material definition '{definitions[0]}' for '{oid}'")
        lot["material_definition"] = definitions[0]
    for key in ("description", "status", "quantity_unit_of_measure"):
        if as_text(material.get(key)).strip():
            lot[key] = as_text(material[key]).strip()
    quantity = as_text(material.get("quantity")).strip()
    if quantity:
        try:
            lot["quantity"] = float(quantity)
        except ValueError:
            raise ValueError(f"Material quantity {quantity!r} is not a number") from None
    tests = id_list(material.get("test_specification_ids"))
    if tests:
        lot["test_specifications"] = tests
    m95.create("material-lots", lot)
    return finish(inputs, outputs, True, f"Created lot '{oid}', assembled from {count} lot(s) and sublot(s)")
