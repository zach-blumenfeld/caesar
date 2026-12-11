"""Prepare a message_draft run.

Settles the mode (final only when the input is exactly `final`; `light` or an empty string is
light; anything else is treated as light and the note says so), says whether there is a draft,
joins the built-in dont-care list with what the person added for this message, words the scope
of the web check for the mode, and picks the final checks that apply (a check that needs an
incoming message is skipped, and recorded as skipped, when there is none).

Outside systems: none. Files outside the working directory: none. Credentials: none.
It reads one JSON object on stdin (the run's inputs and the text of assets/dont_care.json and
assets/final_checks.json) and prints one JSON object.
"""
import json
import sys

LIGHT_SCOPE = (
    'Light mode. List only a name, a date or a claim in the message that looks uncertain: '
    'a proper noun whose spelling or capitals cannot be settled from what the person supplied, '
    'a date that may be wrong, a factual claim that may be untrue, a platform length limit the '
    'message may be over. When nothing looks uncertain, answer with an empty list: no search is '
    'run then, which keeps light mode fast and cheap.'
)
FINAL_SCOPE = (
    'Final mode. List every name, every date, every link and every factual claim in the message, '
    'one item each, whether or not it looks uncertain.'
)


def plain(value):
    # An answer may arrive as an object holding `value`; return the bare value.
    if isinstance(value, dict) and 'value' in value:
        return value['value']
    return value


def text(value):
    value = plain(value)
    return value.strip() if isinstance(value, str) else ''


def emit(result, expects):
    # Print exactly the keys the step declares.
    wanted = []
    if isinstance(expects, (dict, list)):
        wanted = [key for key in expects if isinstance(key, str) and key in result]
    if wanted:
        result = {key: result[key] for key in wanted}
    json.dump(result, sys.stdout)


def asset_list(assets, stem, key):
    raw = assets.get(stem)
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError as error:
            sys.exit('prepare: assets/' + stem + '.json is not valid JSON: ' + str(error))
    items = raw.get(key) if isinstance(raw, dict) else None
    if not isinstance(items, list):
        sys.exit('prepare: assets/' + stem + '.json has no list under `' + key + '`')
    return items


def main():
    payload = json.load(sys.stdin)
    state = payload.get('state') or {}
    assets = payload.get('assets') or {}
    expects = payload.get('expects') or {}

    mode_in = text(state.get('mode'))
    if mode_in == 'final':
        mode_used = 'final'
        mode_note = 'Final mode, as asked.'
    elif mode_in == 'light':
        mode_used = 'light'
        mode_note = 'Light mode, as asked.'
    elif mode_in == '':
        mode_used = 'light'
        mode_note = 'No mode was given, so light, the default, was used.'
    else:
        mode_used = 'light'
        mode_note = (
            'Mode `' + mode_in + '` is neither `light` nor `final`, so it was treated as light, '
            'the default.'
        )

    has_draft = bool(text(state.get('draft')))
    has_incoming = bool(text(state.get('incoming')))

    extra = []
    for line in text(state.get('dont_care')).splitlines():
        extra.extend(line.replace(';', ',').split(','))

    dont_care_list = []
    seen = set()
    for item in list(asset_list(assets, 'dont_care', 'dont_care')) + extra:
        if not isinstance(item, str) or not item.strip():
            continue
        folded = item.strip().lower()
        if folded in seen:
            continue
        seen.add(folded)
        dont_care_list.append(item.strip())

    final_checks = []
    skipped_checks = []
    if mode_used == 'final':
        for check in asset_list(assets, 'final_checks', 'checks'):
            if not isinstance(check, dict):
                continue
            name = str(check.get('name', '')).strip()
            question = str(check.get('question', '')).strip()
            if not name or not question:
                continue
            if check.get('needs_incoming') and not has_incoming:
                skipped_checks.append({
                    'what': name,
                    'found': 'Skipped: no incoming message was given, so there is nothing for '
                             'the draft to answer.',
                    'source': '',
                })
            else:
                final_checks.append({'name': name, 'question': question})

    emit({
        'mode_used': mode_used,
        'mode_note': mode_note,
        'has_draft': has_draft,
        'dont_care_list': dont_care_list,
        'check_scope': FINAL_SCOPE if mode_used == 'final' else LIGHT_SCOPE,
        'final_checks': final_checks,
        'skipped_checks': skipped_checks,
    }, expects)


if __name__ == '__main__':
    main()
