# {{mission95_client}}


def execute(inputs, outputs, props, action_props):
    # Removes the assembled-from links of the Material. The lot or sublot itself, and the
    # lots and sublots it was assembled from, are kept.
    material = value_input(inputs, "Material")
    oid = as_text(material.get("id")).strip()
    if not oid:
        raise ValueError("input Material has no id")
    m95 = Mission95.from_props(props)
    collection, doc = m95.find_material(oid)
    if doc is None:
        return finish(inputs, outputs, False, f"No lot or sublot '{oid}'")
    m95.patch(collection, oid, {"assembled_from_lots": [], "assembled_from_sublots": []})
    return finish(inputs, outputs, True, f"'{oid}' is no longer an assembly")
