# {{mission95_client}}


def execute(inputs, outputs, props, action_props):
    return get_class(inputs, outputs, props, "equipment-classes", "EquipmentClass", tree_class_entries, "equipment class")
