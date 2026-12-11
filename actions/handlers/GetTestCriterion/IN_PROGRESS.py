# {{mission95_client}}


def execute(inputs, outputs, props, action_props):
    return get_item(inputs, outputs, props, "TestSpecificationID", "test-specifications", "test specification",
                    "criteria", "CriterionID", "TestCriterion", criterion_entries, "criterion")
