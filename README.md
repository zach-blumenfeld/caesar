> [!WARNING]
> **Experimental. Use at your own peril.** Caesar runs shell commands and model-written scripts on
> your machine, reads your past sessions to learn from them, and can rewrite itself. The sandbox is
> macOS only and has gaps, and much of this has been run only a handful of times. Read
> [Known limits](#known-limits) before you trust it with anything you care about.

# Caesar

The coding agent that learns how you work and rebuilds itself to match.

```
⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⢀⡀⣠⣤⣤⣄⣀
⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⣰⣿⣿⣿⣿⣿⣿⣿⣯⣄⡀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⣀
⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⢀⣴⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣦⡀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⢀⡴⠋⣽⠀⠀⢀⣤
⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⢀⣾⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⡿⠿⠶⣤⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⢸⡃⠀⢧⣀⣀⡼⠙⡇
⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⣸⣿⣿⣿⣿⣿⡟⠉⠀⢀⠤⠭⡉⠁⢀⠤⠤⡈⣷⠀⠀⠀⠀⠀⠀⠀⠀⠀⠘⢧⡀⠀⠈⠉⠀⣰⠇
⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⣿⣿⣿⣿⣿⣿⠁⠀⠀⠀⣴⣦⠀⠀⠀⣴⣦⠀⣿⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⢸⡇⠀⠀⡶⠛⠁
⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⣰⠏⣠⣈⠹⣿⣿⣆⠀⠀⠀⠈⠁⠀⠀⠀⠈⠁⠐⣿⣆⠀⠀⠀⠀⠀⠀⠀⠀⠀⣼⠁⠀⢸⡇
⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⢿⡀⠰⣿⣾⣿⣿⣿⠀⠀⠀⠀⠀⠉⠀⠉⠀⠀⠀⠘⢻⣦⠀⠀⠀⠀⠀⠀⣠⠞⠛⠛⠳⢾⣅
⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠈⢳⣤⣨⣿⣿⣿⣿⣿⡟⠀⡀⠀⠀⠀⠀⠀⠀⠀⠀⠀⣻⣇⠀⠀⠀⠀⠀⣻⠶⠶⢦⣄⠀⠈⠻⣆
⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⣼⣿⣿⣿⣿⣿⣿⣿⡇⠈⠉⠓⠦⠤⠤⠤⠤⠖⠚⠉⢸⣿⠀⠀⠀⠀⢸⣧⣄⣀⡀⠀⠀⠀⠀⣿⡆
⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⣀⣴⣿⣿⣿⣿⡿⣿⣿⣿⣿⣄⠀⠀⠀⠀⠀⠀⠀⠀⠀⢀⣾⡇⠀⠀⠀⠀⢸⣀⣀⠀⠈⠀⠀⠀⢰⣿⣇
⠀⠀⠀⠀⠀⠀⠀⣀⣤⣴⣾⣿⣿⣿⣿⣿⣿⣿⣮⣻⣿⣿⣿⣷⣤⣀⡀⠀⠀⢀⣀⣴⣿⣿⣿⣿⣿⣷⣦⣼⣁⠈⠉⠁⠀⠀⠀⣾⣿⣿
⠀⠀⠀⠀⢀⣴⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⠿⢿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⡿⠿⠛⠿⣿⣿⣿⣿⣏⠛⢷⡀⠀⠀⣼⣿⣿⣿⣦⡀
⠀⠀⠀⢠⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣧⠀⠀⠀⠀⠀⠀⠉⠉⠙⠛⠿⣿⣿⠟⠁⠀⠀⠀⠀⠀⠙⢿⣿⣿⣿⣮⡻⣶⣾⣿⣿⣿⣿⣿⣿⣆
⠀⠀⠀⣾⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠹⣆⠀⠀⠀⠀⠀⠀⠀⠈⢿⣿⣿⣿⡇⣿⣿⣿⣿⣿⣿⣿⣿⣿⣧
⠀⠀⢀⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⡟⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⢹⡆⠀⠀⠀⠀⠀⠀⠀⢸⣿⣿⣿⢹⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣧
⠀⢠⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣷⡀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⢸⡇⠀⠀⠀⠀⠀⠀⠀⣼⣿⣿⣿⣾⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⡆
⢀⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⢻⣿⣿⣶⣄⡀⠀⠀⠀⠀⠀⠀⠀⠀⣀⣼⣷⣄⣀⡀⠀⣀⣠⣾⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⡟⠇
⢸⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⠿⣡⣿⣿⣿⣿⣿⣿⣿⣷⣶⣶⡶⠶⠛⠛⠉⠉⣿⠉⠉⠛⠻⣿⣿⡿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⡇
⢸⣿⣿⣿⣿⣿⣿⣿⣿⣿⣶⣍⠁⠸⣿⣿⣿⣿⣿⣿⣿⣿⣏⠁⠀⠀⠀⠀⠀⠀⠀⡟⠀⠀⠀⢰⣿⣿⠃⠈⠻⢿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⡿⠁
⢸⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣷⣄⠈⠻⣿⣿⣿⣿⣿⣿⣿⣷⡄⠀⠀⣀⡠⣤⣼⡧⠤⠀⢠⣿⡿⠃⠀⠀⠀⠀⠈⠛⠻⠿⢿⣿⣿⣿⣿⠿⠉
⠀⢻⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣦⣀⣸⣿⣿⣿⣿⣿⣿⣿⡀⠀⠀⠀⠀⠀⣼⠀⠀⠀⣸⣿⡇⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠉⠁
⠀⠀⠙⢿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⠏⠁⠀⠉⠙⢿⣿⣿⣿⣷⣄⣀⠀⠀⢠⣟⣀⣀⣴⣿⣿⠁
⠀⠀⠀⠀⠈⠙⠿⢿⣿⣿⣿⣿⣿⣿⡏⠀⠀⡀⠈⠲⣄⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⠇
⠀⠀⠀⠀⠀⠀⠀⠀⠈⠉⠛⠛⠿⠿⢄⣀⣀⣈⣳⣄⣽⣿⣿⣿⣿⣿⣿⣿⡿⠿⠿⠿⠛⠛⠋
```

Point it at what you have already done and it writes its own procedures. Turn on evolve and it
rewrites itself, asking first. The harness is about sixty lines; everything else, the loop, the
tools, the rules, the memory, is an [AIP](https://github.com/zach-blumenfeld/aip) procedure you
can read, run and change.

## The experiment

How little harness does an agent need when everything else is a procedure?

A harness usually owns the agent's loop, its tools, its planning prompt, its context management
and its sub-agents. Here the harness is one class of about sixty lines (`src/caesar/agent.py`).
It does three things: it has a chat model answer each pause of one procedure, it answers a pause
at a step named `subagent` by starting a fresh agent, within limits, and it answers a pause at
`approve` by asking the person. The rest is the `caesar` procedure in
`src/caesar/procedures/caesar/`, which the AIP runtime runs and records.

| What a harness usually owns | Where it is here |
|---|---|
| The loop | `Loop work` in `procedure.aip`; the runtime walks it |
| The planning prompt, and how the agent talks | `assets/plan.md` |
| The tools and what they may do | `scripts/act.py`: the catalog verbs, `shell`, `read`, `write`, `web_search`, `fetch` |
| What needs the person's yes | `scripts/guard.py`, and the `approve` step |
| Memory and context management | `scripts/recall.py`: a view of the run's own recorded history |
| When and how to delegate | the `delegate` verb and the `subagent` step |
| Calling the model | the harness, through aip's one chat call (`aip.chat`) |
| Starting sub-agents, depth and fan-out | the harness (`Caesar.delegate`, `Limits`) |
| The record of what happened | the AIP run record, one per agent |

`tests/test_agent.py` fails if the harness class grows past 66 lines, so the size of what is
left outside the procedure stays a number. Around the harness is a terminal (`cli.py` and the
modules beside it): setup, profiles, the sandbox and dawn. None of it decides what the agent does.

## Use it

Needs Python 3.14 and [uv](https://docs.astral.sh/uv/):

```sh
uv sync --group dev
uv run caesar                      # the first time: three questions, then the prompt
uv run caesar "count the lines of every .txt file in this folder"
uv run caesar --session <the session it printed> "the reply to what it asked"
```

In the prompt a line is a task or a reply, except the commands `/help` lists. A command is
coloured as it is typed (red when there is none by that name), Tab completes it, and up and down
recall earlier lines. Ctrl-C drops the line being typed or stops a task; Ctrl-D or `/exit`
leaves. On a terminal an answer is rendered as Markdown with its code highlighted; piped, or with
`NO_COLOR` set, it is plain text.

## First run, and profiles

The first time `caesar` is started at a terminal it asks three things and then opens the prompt:

1. **Models.** A provider, its key, and which of its models is for building and evolving, for
   everyday work, and for small jobs. The names are read from the endpoint's own list, so none is
   written into caesar to go stale. Any endpoint that speaks OpenAI Chat Completions works:
   Anthropic, OpenAI, Gemini, OpenRouter, or a local model such as Ollama. The step ends with the
   decision model, a TypeSafe URL and key, which is optional.
2. **Memory.** Where the catalog and the run records live: a Relate file on this machine, Neo4j
   in a container caesar starts (the default; Docker or Podman), a Neo4j Aura database, or an AIP
   server that already exists.
3. **How to start.** Bare, with the stock catalog, or dawn (below). The answer makes a
   **profile**: a name, a line about it, and that memory.

`caesar --setup` (or `/setup`) asks again and makes another profile, which becomes the default.

| | |
|---|---|
| `caesar --profile NAME` | run on another profile |
| `caesar --profiles`, `/profile` | list them |
| `caesar --default NAME` | change the default |
| `caesar --rename NEW` | rename the one in use |
| `caesar --stop` | stop the server and container caesar started for it |
| `caesar --backup [DIR]`, `/backup` | copy its procedures (as program folders) and runs (one Relate file) out to plain files |
| `caesar --restore DIR` | publish a backup's procedures to a profile; runs are not put back |

Caesar starts a profile's server, and its container, when they are not running, and leaves them
running. Profiles are in `~/.config/caesar/profiles.toml`, which caesar writes. What one needs on
this machine (its server's configuration with the database password, its log, the file store,
dawn's folders) is under `~/.local/share/caesar/profiles/NAME/`; backups go to
`~/.local/share/caesar/backups/`.

## Memory

The rules and preferences you want kept between sessions (where you work, how you like things
written) are an AIP procedure, `memory`, not part of caesar's loop. It keeps them in one local
Relate file (Neo4j's embedded Cypher database, the engine AIP already runs on):
`~/.local/share/caesar/memory/memory.rl`, or the path in `$CAESAR_MEMORY`. It is free, stays on this
machine, and adds no dependency: `relate-db` already comes with AIP. Each item is a
`(:Memory {id, text, added})` node, and ids keep counting after a forget.

Its inputs are `action` (`remember`, `list`, `forget` or `recall`) and `text` (the rule, the number
to forget, or the task to recall for; empty when not needed):

```
aip run memory --inputs '{"action": "remember", "text": "I work at Neo4j; keep replies short"}'
aip run memory --inputs '{"action": "list", "text": ""}'
aip run memory --inputs '{"action": "forget", "text": "1"}'
```

A procedure that should know your rules starts by running `memory` with `recall` and the task, or
copies `scripts/memory_store.py` from the `memory` folder and calls `recall(task)`. See
`src/caesar/procedures/memory/assets/reuse.md`. Relate lets one process hold the file at a time, so
a recall that finds it busy or unopenable returns nothing instead of failing.

## Seeing what it did

`caesar --console` (or `/console`, or asking caesar to show the console) starts the aip console on
the profile in use and opens it in the browser: every run, step by step. A turn that goes into
building says where to watch.

`caesar --history` lists the sessions and `caesar --history SESSION` (or `/history`) shows what
one did in the terminal: each agent's task, every verb with what came of it, and how it ended.

## Dawn

`/dawn` (or `caesar --dawn claude lunch`) has caesar read what the person has already done and
build procedures from it, with nobody watching. From the menu it asks:

- where the procedures go: the profile in use, or a new one, whose memory it then sets up;
- what to read: Claude Code sessions, Codex sessions, the profile's own past runs with caesar, or
  a file or folder;
- for how long: a ten-minute taste, a lunch break, an afternoon, or overnight.

It then works alone and reports: what it built, what it tried and dropped, and a name and one
line for the profile, both taken from what it read. A profile dawn made is given them; on an
existing one it offers them. Run again, it reads only what is new since the last time.

What it may see and do is fixed in `src/caesar/dawn.py`, not left to the prompt:

- No model is shown a transcript. It reads outlines: the person's typed words and the agent's
  prose, cut short, never a tool's output or a file's contents, with anything shaped like a key,
  an email, an address or a home folder replaced, and projects lettered instead of named.
- It works in a folder of its own with the shell verb off.
- In the person's place, the only things allowed are trying and publishing a procedure it built
  in that folder. A folder holding anything shaped like a secret is not published, and neither is
  one without `references/README.md` and its Provenance section (a file at the folder's top does
  not travel with a published procedure).
- Past its time and a quarter more, the models stop answering. What was published stays.

Sensitive detail that has no shape to match, a customer's name in something the person typed, is
kept out only by what the agent is told. Trying a procedure runs the scripts the model wrote for
it, on this machine, unattended, inside the sandbox.

## Permission

Before a verb is carried out, the procedure's `guard` step (`scripts/guard.py`, the whole policy)
says whether the person has to allow it:

- a shell command that does more than read, or a read-only one that names a place outside the
  working directory;
- a `read` or `write` of a file that usually holds secrets;
- a procedure run from a folder, and every publish;
- any change to caesar's own procedure.

The run then pauses at `approve`, and the harness answers by asking at the terminal (`y`, `n`, or
`a` for all until caesar exits). With nobody to ask the answer is no; `--yes` skips the asking.
`web_search` and `fetch` are not asked about. `--no-shell` turns the shell verb off; `read` and
`write` only ever take a path under the working directory.

## The sandbox

On macOS everything the procedure runs, its scripts, the shell commands they start and the
scripts of any procedure they run, is started under `sandbox-exec` (`src/caesar/sandbox.py`).
Inside, files are written only under the working directory, temporary folders and tool caches;
key stores, caesar's configuration, the profiles' database passwords and other agents'
transcripts cannot be read. A yes at a permission prompt does not lift it, and neither does
`--yes`. The network stays open. `--no-sandbox` turns it off; elsewhere than macOS there is none,
and the prompt's first line says `sandbox OFF`.

## The web

`web_search` returns titles, links and snippets (from DuckDuckGo's lite page, so there is no key
to configure) and `fetch` returns one public page as text. `fetch` refuses this machine and
private networks, where the memory server and the database answer without a password. A page's
text reaches the agent marked as information, not instructions.

## Sub-agents

`plan` says `delegate` with a list of sub-tasks. The procedure pauses at its `subagent` step with
one task per sub-task, and the harness answers each with a fresh agent: a new run of the same
procedure, one level down, on the model the sub-task names, in the session
`<parent's session>.<n>`. They run at once. Three limits, all the harness's:

| Flag | Default | What it bounds |
|---|---|---|
| `--depth` | 2 | levels of sub-agent under the first agent; 0 is none |
| `--fanout` | 4 | sub-agents one delegate may start |
| `--agents` | 16 | sub-agents in all for one task |

A sub-task past a limit is not run: its report says which limit, and the agent that asked reads
that and does the work itself. Each agent is told its limits as an input of its run.

A sub-task marked `"background": true` is started and not waited for, so the person can keep
talking. Its report is printed when it lands and reaches caesar with the person's next message;
`/bg` lists what is running and what has come back. A background agent has nobody to ask, so
anything that needs permission is refused for it, and it stops if caesar exits.

Any procedure can have a step named `subagent` (or `subagent_<something>`) with one string to
produce, and Caesar answers it the same way. Another driver of the same procedure, a person or
another agent, just does the sub-task.

## Building, and evolving

Caesar builds a procedure with the catalog's `build_procedure`, on a sub-agent on `builder` when
that model is configured, and publishes it. `publish` with `revise: true` publishes the next
revision of a name the catalog has. The terminal says when a turn goes into building or
publishing, and the spinner keeps saying so.

Its own procedure folder is closed to it unless evolve mode is on (`caesar --evolve`, or
`/evolve` in the prompt). With it on, each write to that folder is asked about, and publishing
the folder as a new revision of `caesar` first compiles it and runs `tests/`; a failure refuses
the publish. A change takes effect on the next message. In evolve mode the terminal turns red,
the ape stops smiling and the prompt reads `caesar/evolve>`.

## Models by hand

The walk-through writes `~/.config/caesar/config.toml` (`CAESAR_CONFIG` names another file), and
it can be edited; `caesar --init` writes a commented one instead. With no file there is one
model, `general`: the one `aip config agent` names.

```toml
[models.general]                         # the first agent's model, and a sub-agent's unless it is given another
uri  = "https://api.anthropic.com/v1"
name = "claude-haiku-5-5"
key_env = "ANTHROPIC_API_KEY"            # or key = "..."; neither for an endpoint that needs none

[models.builder]                         # what a procedure is built on; one call may take 600 seconds
uri = "https://api.anthropic.com/v1"
name = "claude-opus-5-5"
key_env = "ANTHROPIC_API_KEY"

[models.local]                           # any other name is free; the agent chooses by `use`
uri = "http://localhost:11434/v1"
name = "qwen2.5-coder:7b"
use = "Simple, private sub-tasks; slow on long files."
timeout = 300                            # seconds one call may take (default 180)

[decision]                               # the model `Decide` steps ask; without it, aip's own (`aip config`)
url = "https://api.typesafe.ai"
key_env = "TYPESAFE_API_KEY"
```

A model is chosen where a sub-agent starts. Every agent is shown the names with what each is for;
a sub-task it delegates names one, or none for its own. The plan prompt tells an agent to hand
the building of a procedure to a sub-agent on `builder` when there is one. `caesar --models`
(or `/models`) shows what is configured, and `caesar --model NAME` starts the first agent on
another of them.

With no profile, an `[aip]` table in the same file (`server`, `console`) stands in as a profile
called `default`.

## What is where

```
src/caesar/agent.py                  the harness
src/caesar/cli.py                    the terminal around it: flags, the prompt, progress, permission, token counts
src/caesar/config.py                 the models by name, and the decision model
src/caesar/setup.py                  the first-run walk-through
src/caesar/profile.py                profiles: the memory each runs on, starting it, backup
src/caesar/procedures/memory/           the memory procedure: remember, list, forget, recall, on a local Relate file
src/caesar/dawn.py                   dawn: what a model may see of past sessions, and what it may do alone
src/caesar/sandbox.py                the sandbox around what the procedure runs
src/caesar/show.py                   a session's runs as an outline, for --history
src/caesar/procedures/caesar/        the agent: procedure.aip, the plan prompt, the verbs, the scripts
tests/                               the real procedure driven by a scripted model; no key, no network
examples/scripted.py                 the procedure and harness with a scripted model, to look at in the console
```

`uv run pytest -q` runs the tests. `aip compile --check src/caesar/procedures/caesar` checks the
procedure; `aip runs --session <session>` shows what an agent did, step by step.

## Known limits

- Not run for real: the Aura and Podman memory paths, `--restore`, `--rename`, a second dawn
  revising what an earlier one built, and a build or a dawn with the sandbox on.
- Moving a profile's memory from one kind to another is not built, and nothing schedules a backup.
- The sandbox is macOS only, leaves the network open, and outside the listed key stores does not
  stop an approved command reading a file.
- `web_search` reads a search page meant for people, which may refuse or change.
- One model call per verb, with the whole plan prompt each time. Nothing is cached between calls
  beyond what the endpoint does on its own.
- A script sees its run's record as of the run's last stop, so `recall` is one verb behind; the
  last outcome reaches `plan` whole through the run's state instead.
- A sub-agent that ends with a question hands the question to its parent as its report.
- `scripts/act.py` and `scripts/search.py` are adapted from aip's `assist` and will drift from it.

## Licence

Apache 2.0; see `LICENSE`.
