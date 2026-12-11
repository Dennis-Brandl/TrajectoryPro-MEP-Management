# {{mission95_client}}


def execute(inputs, outputs, props, action_props):
    return set_status(inputs, outputs, props, "LotID", ("material-lots", "material-sublots"), "lot or sublot")
