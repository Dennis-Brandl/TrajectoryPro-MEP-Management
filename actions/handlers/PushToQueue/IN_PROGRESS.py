# {{mission95_client}}


def execute(inputs, outputs, props, action_props):
    items, as_json = parse_list(inputs.get("List"))
    item = required(inputs, "Item")
    if not as_json and "," in item:
        as_json = True  # a comma inside an item would split it in the comma-separated form
    items.append(item)
    return finish(inputs, outputs, True, f"Added '{item}', {len(items)} in the queue",
                  List=format_list(items, as_json), Count=str(len(items)))
