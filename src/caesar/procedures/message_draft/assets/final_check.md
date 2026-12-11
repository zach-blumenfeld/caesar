# One final check

A draft message is having its final checks before the person sends it themselves. Do this one
check and report what you find. Do not change the message, and send nothing.

The check, with its name and its question:

{final_check}

The kind of message:

{kind_used}

The message:

{message}

The message being replied to (empty when there is none):

{incoming}

Answer the check's question from the text in front of you, and quote the words you mean. This
procedure cannot attach files, so an attachment the text mentions is always something for the
person to do.

Answer with `check_result`: an object with the keys

- `what`: the check's `name`;
- `found`: what you found, in a sentence or two, quoting the message;
- `source`: where it was read: `the message`, or `the incoming message`;
- `question`: a question for the person when the finding needs their decision or their action (a
  file to attach, an ask left unanswered, a line to reword); an empty string when it needs none.
