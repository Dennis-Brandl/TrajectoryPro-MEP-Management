# {{mission95_client}}


def execute(inputs, outputs, props, action_props):
    return set_property(inputs, outputs, props, "AssemblyID", ("material-lots", "material-sublots"), "assembly")
