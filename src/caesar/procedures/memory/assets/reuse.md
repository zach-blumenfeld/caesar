# The memory procedure: its actions, and reusing the recall elsewhere

All the Relate code is in `scripts/memory_store.py`: the standard library plus `relate` (the
`relate-db` package AIP already runs on), no other import. The store is one file: the path in the
`CAESAR_MEMORY` environment variable when it is set, else `~/.local/share/caesar/memory/memory.rl`. Each
memory is a `(:Memory {id, text, added})` node.

## The actions

| `action` | `text` | `memories` | `confirmation` |
|---|---|---|---|
| `remember` | the rule | `<id>. <text>` | `remembered as <id>`, `already remembered as <id>`, or `nothing to remember` |
| `list` | empty | one `<id>. <text>` per line | `<n> memories`, `1 memory`, or `nothing stored` |
| `forget` | the number | the line that was forgotten | `forgot <id>`, `no memory <id>`, or `forget takes the number of a memory, got '<text>'` |
| `recall` | the task, or empty | one `- <text>` per line | `recalled <n> memories`, or `nothing stored` |

Every result also has `store` (the file used) and `ok` (true when the action was carried out,
false when it was refused or the store could not be opened). A store that cannot be opened is
reported in `confirmation`; the run does not fail.

## Recall at the start of another procedure

Copy `scripts/memory_store.py` into that procedure's `scripts/` folder and make this its first
step (`task` is whatever string key holds the task there):

    Execute recall_memory "Recall the person's rules and preferences for the task." {
      Read task
      Run_Script scripts/memory_store.py
      Produce memory: string
      Next_Step <the next step>
    }

Run this way, with no arguments, the file reads the step's JSON on stdin, takes the string values
the step reads as the task, and prints the recall under the step's one Produce key. A store that
cannot be opened gives an empty string, never a failed step.

## From a script or a shell

    import memory_store
    text = memory_store.recall('the task')

    python scripts/memory_store.py recall the task
    python scripts/memory_store.py path

## Or run this procedure

Run `memory` with `action` = `recall` and `text` = the task; its `memories` is the same text.
