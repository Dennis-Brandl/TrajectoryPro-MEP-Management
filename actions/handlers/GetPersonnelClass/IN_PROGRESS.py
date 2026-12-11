# {{mission95_client}}


def execute(inputs, outputs, props, action_props):
    return get_class(inputs, outputs, props, "personnel-classes", "PersonnelClass", personnel_class_entries, "personnel class")
