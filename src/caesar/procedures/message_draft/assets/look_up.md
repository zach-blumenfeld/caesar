# Look one item up

One item from a draft message is to be checked on the web. The message is a draft the person
will send themselves: you only read the web. Send, post and submit nothing.

The item:

{lookup}

The message it comes from:

{message}

Search the web for the item and open the page you rely on: a search snippet is a lead, not a
source. Search with the public name, date, link or claim only, never with the rest of the
message. For a link, open the link itself and say whether it loads and shows what the message
says it does. Prefer the source closest to the thing: the project's or the company's own page
for a name, the organiser's page for a date.

When you have no way to search the web in this run, do not answer from memory: say it was not
checked.

Answer with `finding`: an object with the keys

- `what`: the item, as the message has it;
- `found`: what the page says, in a sentence or two; or that nothing was found; or that it was
  not checked, and why;
- `source`: the address of the page you read; an empty string when there is none;
- `verified`: true only when a page you read confirms what the message says; false when it
  contradicts it, when nothing was found, or when it was not checked.
