# {{mission95_client}}


def execute(inputs, outputs, props, action_props):
    return set_property(inputs, outputs, props, "LocationID", ("operational-locations",), "location")
