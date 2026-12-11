# Revise the message

You are revising a short message for the person (Zach). This is drafting only: nothing is sent,
posted, submitted or attached, by you or by any later step. Do not send it anywhere.

The kind the person named (empty when they named none):

{kind}

The message being replied to (empty when there is none):

{incoming}

The person's rough draft, or what they intend to say:

{draft}

What the person does not care about for this message (the built-in list and what they added for
this one):

{dont_care_list}

The rules for each kind are in the reference `references/kinds.md`, handed to you with this task.

## Is it a message

This procedure covers messages only, not long documents such as reports or proposals. No size is
fixed: judge it. When the draft is plainly a long document, do not revise it: answer `fits`
false, `message` as an empty string, `changes` and `cuts` as empty lists, and still say the kind
as below. Otherwise `fits` is true.

## The kind

- A kind was named: match it to a section of the reference and apply that section's rules.
  `kind_used` is the kind; `kind_note` says which section was applied.
- No kind was named: infer it from the draft, and from the incoming message when there is one.
  `kind_used` is what you inferred; `kind_note` says it was assumed, and from what.
- The kind, named or inferred, has no section in the reference: apply the general rules below
  only, and say so in `kind_note`.

## The edit

- Fix spelling, typos and grammar.
- Keep the person's voice, tone and length. Do not polish it into another voice, do not pad it,
  and do not shorten it beyond the cuts below.
- Add nothing the person did not say: no new facts, offers, dates, names or pleasantries. When
  the draft is an intent rather than a text, write the message that says that and no more,
  plainly, and list under `changes` that it was written from an intent.
- Names and proper nouns (Pydantic, PyAI, re:Invent, Neo4j and the like): check each against how
  the draft and the incoming message write it. Where the incoming message shows the spelling (a
  sender's own name, their product), use it and list the change. Where the draft writes one name
  two ways and nothing supplied settles it, leave it and ask under `revise_questions`. Do not
  correct a name from memory: one you doubt but cannot settle from what was supplied stays as
  written, and the next step lists it for a web check.
- Apply the rules of the kind from the reference. The commit, pull request and issue signature
  rule is not part of this procedure: add no signature line and remove none.
- Cut every ask and every detail that falls under an item of the dont-care list, and mend the
  sentence around it so the message still reads. List each cut with its original wording, word
  for word, so the person can put it back. Do not ask whether to cut: cut and list.
- List every change you made, however small. A draft that needed none gets an empty list.

## Answer with

- `fits`: true or false, as above.
- `message`: the revised message, for the person to read and send themselves.
- `kind_used` and `kind_note`: as above.
- `changes`: a list, each item an object with the keys `was` (the original wording), `now` (the
  new wording) and `why`.
- `cuts`: a list, each item an object with the keys `cut` (the original wording, word for word)
  and `why` (the dont-care item it falls under).
- `revise_questions`: a list of strings, each a question only the person can answer; an empty
  list when there is none.
