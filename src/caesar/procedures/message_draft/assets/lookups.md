# List what to look up

A message has been revised for the person. It is a draft they will send themselves; nothing is
sent here. This step only lists what should be looked up on the web: do not look anything up
yet, and do not change the message.

The revised message:

{message}

The person's own draft:

{draft}

The message being replied to (empty when there is none):

{incoming}

How much to check in this run:

{check_scope}

What the person supplied settles a spelling: a name written the way the incoming message or the
draft consistently writes it is not uncertain for that reason alone. Never settle a doubt from
memory: when you doubt it, list it.

Keep the list to 40 items. When there are more, put the ones that matter most first: items past
the fortieth are reported as not looked up.

Answer with `lookups`: a list, each item an object with the keys

- `what`: the name, date, link or claim, as the message has it;
- `kind`: one of `name`, `date`, `link`, `claim`;
- `why`: why it is on the list (what looks uncertain about it, or that this is the final check);
- `query`: what to search for, made of the public name, date or claim only.

An empty list when there is nothing to look up.
