"""End a message_draft run whose draft was judged a long document.

message_draft covers messages only, not long documents such as reports or proposals. The revise
step judged this draft to be one and did not revise it; this script says so as the first open
question, keeps any question the revise step raised, and returns an empty list of checks.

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

    raised = plain(state.get('revise_questions'))
    if not isinstance(raised, list):
        raised = []

    questions = [
        'The draft reads as a long document (such as a report or a proposal), which '
        'message_draft does not cover, so it was not revised. If it is meant as a message, '
        'which part should be worked on?'
    ]
    for question in raised:
        if isinstance(question, str) and question.strip():
            questions.append(question.strip())

    emit({'checks': [], 'open_questions': questions}, expects)


if __name__ == '__main__':
    main()
