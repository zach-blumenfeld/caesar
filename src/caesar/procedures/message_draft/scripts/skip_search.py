"""Record that a message_draft run made no web check, and why.

Runs only when the list of things to look up is empty. It returns one entry for the list of
checks saying that no web check was run. It searches nothing.

Outside systems: none. Files outside the working directory: none. Credentials: none.
It reads one JSON object on stdin and prints one JSON object.
"""
import json
import sys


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

    if plain(state.get('mode_used')) == 'final':
        found = ('No web check was run: the message holds no name, date, link or factual claim '
                 'to look up.')
    else:
        found = 'No web check was needed: no name, date or claim in the message looked uncertain.'

    emit({
        'findings': [{'what': 'web check', 'found': found, 'source': '', 'verified': True}],
    }, expects)


if __name__ == '__main__':
    main()
