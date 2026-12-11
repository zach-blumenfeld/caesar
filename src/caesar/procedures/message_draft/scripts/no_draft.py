"""End a message_draft run that was given no draft.

Returns an empty message, empty lists and one open question asking for the draft or intent. It
writes no message of its own.

Outside systems: none. Files outside the working directory: none. Credentials: none.
It reads one JSON object on stdin and prints one JSON object.
"""
import json
import sys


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
    expects = payload.get('expects') or {}
    emit({
        'message': '',
        'kind_used': '',
        'kind_note': 'No kind was settled: there was no draft to read.',
        'changes': [],
        'cuts': [],
        'checks': [],
        'open_questions': [
            'No draft or intent was given, so there is nothing to revise. What should the '
            'message say?'
        ],
    }, expects)


if __name__ == '__main__':
    main()
