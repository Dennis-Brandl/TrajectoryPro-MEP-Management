# {{mission95_client}}


def execute(inputs, outputs, props, action_props):
    return change_quantity(inputs, outputs, props, "SublotID", "material-sublots", "sublot", -1)
