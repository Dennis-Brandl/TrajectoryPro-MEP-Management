# {{mission95_client}}


def execute(inputs, outputs, props, action_props):
    # An assembly is a lot or sublot; its assembly_ids are what it is assembled from.
    oid = required(inputs, "AssemblyID")
    m95 = Mission95.from_props(props)
    collection, doc = m95.find_material(oid)
    if doc is None:
        return finish(inputs, outputs, False, f"No lot or sublot '{oid}'", Material="")
    return finish(inputs, outputs, True, f"Read assembly '{oid}'", Material=material_value(m95, collection, doc))
