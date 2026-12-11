"""Count the items a message_draft run is to look up on the web, and keep to the cap.

Says whether there is anything to look up (when there is nothing, no search is run), passes on
at most 40 items, and sets aside any past the cap so the result can say they were not looked up.

Outside systems: none. Files outside the working directory: none. Credentials: none.
It reads one JSON object on stdin and prints one JSON object. It searches nothing itself.
"""
import json
import sys

# The same number as At_Most on the each_lookup loop in procedure.aip.
CAP = 40


def plain(value):
    # An answer may arrive as an object holding `value`; return the bare value.
    if isinstance(value, dict) and 'value' in value:
        return value['value']
    return value


def emit(result, expects):
    # Print exactly the keys the step declares.
    wanted = []
    if isinstance(expects, (dict, list)):
        wanted = [key for key in expects if isinstance(key, str) and key in result]
    if wanted:
        result = {key: result[key] for key in wanted}
    json.dump(result, sys.stdout)


def main():
    payload = json.load(sys.stdin)
    state = payload.get('state') or {}
    expects = payload.get('expects') or {}

    lookups = plain(state.get('lookups'))
    if not isinstance(lookups, list):
        lookups = []

    items = []
    for entry in lookups:
        if isinstance(entry, str) and entry.strip():
            items.append({'what': entry.strip(), 'kind': '', 'why': '', 'query': entry.strip()})
        elif isinstance(entry, dict) and str(entry.get('what', '')).strip():
            items.append(entry)

    emit({
        'needs_search': bool(items),
        'lookup_items': items[:CAP],
        'lookups_over_cap': items[CAP:],
    }, expects)


if __name__ == '__main__':
    main()
