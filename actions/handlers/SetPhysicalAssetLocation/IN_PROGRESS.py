# {{mission95_client}}


def execute(inputs, outputs, props, action_props):
    return set_location(inputs, outputs, props, "PhysicalAssetID", ("physical-assets",), "physical asset")
