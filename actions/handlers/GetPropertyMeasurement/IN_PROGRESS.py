# {{mission95_client}}


def execute(inputs, outputs, props, action_props):
    return get_item(inputs, outputs, props, "TestResultID", "test-results", "test result",
                    "property_measurements", "MeasurementID", "PropertyMeasurement", measurement_entries, "measurement")
