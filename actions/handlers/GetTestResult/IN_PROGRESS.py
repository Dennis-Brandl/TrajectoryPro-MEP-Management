# {{mission95_client}}


def execute(inputs, outputs, props, action_props):
    return get_class(inputs, outputs, props, "test-results", "TestResult", test_result_entries, "test result")
