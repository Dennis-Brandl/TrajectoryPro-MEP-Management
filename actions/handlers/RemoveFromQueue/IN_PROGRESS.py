# {{mission95_client}}


def execute(inputs, outputs, props, action_props):
    items, as_json = parse_list(inputs.get("List"))
    if not items:
        return finish(inputs, outputs, False, "The queue is empty", Item="", Remaining="0",
                      List=format_list([], as_json))
    return finish(inputs, outputs, True, f"Removed '{as_text(items[0])}', {len(items) - 1} remaining",
                  Item=items[0], Remaining=str(len(items) - 1), List=format_list(items[1:], as_json))
