# Rules for each kind of message

One section per kind. The heading names the kind and, in brackets, the names a person may give
it. To add a kind, add a section here: a heading and a few lines. No step of the procedure
changes.

A kind with no section gets the general rules of the revise step only, and the result says so.
`reply` alone is not a kind of its own: use the section for what the incoming message is (an
email, a chat message, a comment) and say so.

The built-in dont-care list is not here: it is `assets/dont_care.json`.

## Email (email, mail, reply to an email)

- Subject line. The message starts with `Subject:` and the subject, then a blank line. Keep the
  person's subject, fixing only spelling. A reply keeps the subject of the incoming message when
  it shows one. When there is no subject to keep, add none of your own: ask for one under the
  open questions (`revise_questions`), offering one made of the draft's own words.
- Sign-off. The message ends with a sign-off and the person's name. Keep the person's own. When
  the draft has none, add none: say so under the open questions.

## Chat (Slack, DM, direct message, text)

- Short. Keep it as short as the person wrote it; never lengthen it.
- No greeting. Drop an opening greeting line and list it under the changes.

## Social post (social post, a post on a named social platform)

- Hashtags. Keep the hashtags the person wrote, check their spelling as names are checked, and
  add none.
- Length limits. No number is stated here, because none was given. Keep the person's length.
  When the post may be over the limit of the platform it is for, do not state a limit from
  memory: it is an uncertain claim to look up, or a question for the person.

## GitHub text (PR comment, pull request comment, issue comment)

- Markdown. Write it as GitHub markdown: code, commands and file names in backticks, longer code
  in fenced blocks, links as markdown links, lists as markdown lists. Keep the markdown the
  person already wrote.
- The commit, pull request and issue signature rule is not part of this procedure: add no
  signature line and remove none.

## Kinds with no rules of their own yet

LinkedIn message and forum post are kinds the person may name, but they have no rules here.
Until a section is added they get the general rules only, and the result says so.
