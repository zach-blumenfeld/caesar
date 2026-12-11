"""Assemble the checks and the open questions of a message_draft run.

Puts the web findings, any item past the lookup cap, and (in final mode) the skipped and the
done final checks into one list of checks, each with what was found and its source. Gathers the
open questions: those the revise step raised, one for every web item that could not be verified
or was not looked up, and those the final checks raised. It changes no wording of the message.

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


def as_list(value):
    value = plain(value)
    return value if isinstance(value, list) else []


def truthy(value):
    value = plain(value)
    if isinstance(value, str):
        return value.strip().lower() in ('true', 'yes')
    return bool(value)


def field(entry, key):
    value = plain(entry.get(key, ''))
    if value is None:
        return ''
    if isinstance(value, str):
        return value.strip()
    return json.dumps(value)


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

    checks = []
    open_questions = []

    for question in as_list(state.get('revise_questions')):
        if isinstance(question, str) and question.strip():
            open_questions.append(question.strip())

    for finding in as_list(state.get('findings')):
        if not isinstance(finding, dict):
            continue
        what = field(finding, 'what')
        found = field(finding, 'found')
        verified = truthy(finding.get('verified'))
        checks.append({
            'what': what,
            'found': found,
            'source': field(finding, 'source'),
            'verified': verified,
        })
        if not verified:
            open_questions.append('Could not verify: ' + what + '. ' + found)

    for item in as_list(state.get('lookups_over_cap')):
        what = field(item, 'what') if isinstance(item, dict) else str(item)
        checks.append({
            'what': what,
            'found': 'Not looked up: more than 40 items were listed and this one was past the '
                     'cap.',
            'source': '',
            'verified': False,
        })
        open_questions.append('Not looked up (past the cap of 40 items): ' + what)

    for skipped in as_list(state.get('skipped_checks')):
        if not isinstance(skipped, dict):
            continue
        checks.append({
            'what': field(skipped, 'what'),
            'found': field(skipped, 'found'),
            'source': field(skipped, 'source'),
        })

    for result in as_list(state.get('final_results')):
        if not isinstance(result, dict):
            continue
        checks.append({
            'what': field(result, 'what'),
            'found': field(result, 'found'),
            'source': field(result, 'source'),
        })
        question = field(result, 'question')
        if question:
            open_questions.append(question)

    emit({'checks': checks, 'open_questions': open_questions}, expects)


if __name__ == '__main__':
    main()
