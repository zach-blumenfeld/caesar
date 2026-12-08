# Caesar

An experiment: how little harness does an agent need when everything else is an
[AIP](https://github.com/zach-blumenfeld/aip) procedure?

A harness usually owns the agent's loop, its tools, its planning prompt, its context management
and its sub-agents. Here the harness is one class of about fifty lines (`src/caesar/agent.py`).
It does two things: it has a chat model answer each pause of one procedure, and it answers a
pause at a step named `subagent` by starting a fresh agent, within limits. The rest is the
`caesar` procedure in `src/caesar/procedures/caesar/`, which the AIP runtime runs and records.

| What a harness usually owns | Where it is here |
|---|---|
| The loop | `Loop work` in `procedure.aip`; the runtime walks it |
| The planning prompt | `assets/plan.md` |
| The tools and what they may do | `scripts/act.py`: the catalog verbs, `shell`, `read`, `write` |
| Memory and context management | `scripts/recall.py`: a view of the run's own recorded history |
| When and how to delegate | the `delegate` verb and the `subagent` step |
| Calling the model | the harness, through aip's one chat call (`aip.chat`) |
| Starting sub-agents, depth and fan-out | the harness (`Caesar.delegate`, `Limits`) |
| The record of what happened | the AIP run record, one per agent |

`tests/test_agent.py` fails if the harness class grows past 60 lines, so the size of what is
left outside the procedure stays a number.

## Use it

Needs Python 3.14, [uv](https://docs.astral.sh/uv/) and a chat model configured for aip:

```sh
uv sync --group dev
aip config agent --model-uri https://api.anthropic.com/v1 --model-name claude-haiku-5-5 --model-key KEY
uv run caesar "count the lines of every .txt file in this folder"
uv run caesar --session <the session it printed> "the reply to what it asked"
uv run caesar                      # a prompt loop, one session
```

In the prompt loop a line is a task or a reply, except the commands `/help` lists. A command is
coloured as it is typed (red when there is none by that name), Tab completes it, and up and down
recall earlier lines. On a terminal the output is coloured and an answer is
rendered as Markdown with its code highlighted; piped, or with `NO_COLOR` set, it is plain text.

The model is any endpoint that speaks OpenAI Chat Completions, which is what `aip config agent`
(or `AIP_AGENT_MODEL_URI`, `AIP_AGENT_MODEL_NAME`, `AIP_AGENT_MODEL_KEY`) names: Anthropic,
OpenAI, OpenRouter, or a local model, for example Ollama at `http://localhost:11434/v1`.

## First run, and profiles

The first time `caesar` is started at a terminal it asks three things and then opens the prompt:

1. **Models.** A provider, its key, and which of its models is for building and evolving, for
   everyday work, and for small jobs. The names are read from the endpoint's own list, so none is
   written into caesar to go stale. An optional TypeSafe key is the decision model.
2. **Memory.** Where the catalog and the run records live: a file on this machine, Neo4j in a
   container caesar starts (the default; Docker or Podman), a Neo4j Aura database, or an AIP
   server that already exists.
3. **How to start.** Bare, with the stock catalog, or dawn (below). The answer makes a
   **profile**: a name, a line about it, and that memory.

`caesar --setup` (or `/setup`) asks again and makes another profile; the last one made is the
default (`caesar --default NAME` changes it, `caesar --rename NEW` renames the one in use). `caesar --profile NAME` runs on another, `caesar --profiles` (or `/profile`) lists them,
and `/console` opens the aip console on the one in use. Caesar starts a profile's server, and its
container, when they are not running, and leaves them running; `caesar --stop` stops them.

`caesar --backup` copies a profile's memory out to plain files under
`~/.local/share/caesar/backups/`: each published procedure as its program folder, and every run
as one Relate file. `caesar --restore DIR` publishes those procedures to a profile; runs are not
put back.

Profiles are in `~/.config/caesar/profiles.toml`, which caesar writes. What one needs on this
machine (its server's configuration, log, and the file store) is under
`~/.local/share/caesar/profiles/NAME/`. Moving a profile's memory from one kind to another is
not built.

## Dawn

`/dawn` (or `caesar --dawn claude lunch`) has caesar read what the person has already done and
build procedures from it, with nobody watching. It asks what to read (Claude Code sessions, Codex
sessions, the profile's own past runs with caesar, a file or folder) and for how long (a ten-minute taste, lunch break, an afternoon, overnight), then works
alone and reports. From the menu it first asks whether the procedures go to the profile in use
or to a new one, and says which profile it is on before it starts. Run again, it reads only what is new since the last time. Started from the
walk-through, it names the profile.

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

Trying a procedure runs the scripts the model wrote for it, on this machine, unattended.

## Models

With no configuration there is one model, `general`: the one `aip config agent` names. To give
the agent several, write `~/.config/caesar/config.toml` (`CAESAR_CONFIG` names another file);
`caesar --init`, or `/init` in the prompt loop, writes a commented one to edit:

```toml
[models.general]                         # the first agent's model, and a sub-agent's unless it is given another
uri  = "https://api.anthropic.com/v1"
name = "claude-haiku-5-5"
key_env = "ANTHROPIC_API_KEY"            # or key = "..."; neither for an endpoint that needs none

[models.builder]                         # what a procedure is built on
uri = "https://api.anthropic.com/v1"
name = "claude-opus-5-5"
key_env = "ANTHROPIC_API_KEY"

[models.local]                           # any other name is free; the agent chooses by `use`
uri = "http://localhost:11434/v1"
name = "qwen2.5-coder:7b"
use = "Simple, private sub-tasks; slow on long files."

[decision]                               # the model `Decide` steps ask; without it, aip's own (`aip config`)
url = "https://api.typesafe.ai"
key_env = "TYPESAFE_API_KEY"
```

A model is chosen where a sub-agent starts. Every agent is shown the names with what each is for;
a sub-task it delegates names one, or none for its own. The plan prompt tells an agent to hand
the building of a procedure to a sub-agent on `builder` when there is one. `caesar --models`
shows what is configured, and `caesar --model NAME` starts the first agent on another of them.

With no profile, an `[aip]` table in the same file (`server`, `console`) stands in as a profile
called `default`.

`caesar --history` lists the sessions and `caesar --history SESSION` (or `/history` in the prompt
loop) shows what one did: each agent's task, every verb with what came of it, and how it ended.

`examples/scripted.py` runs the real procedure and harness with a scripted stand-in for the
model, sub-agents included, to look at in the console without a key.

`--no-shell` turns the shell verb off; `read` and `write` only ever take a path under the working
directory.

## The sandbox

On macOS everything the procedure runs, its scripts, the shell commands they start and the
scripts of any procedure they run, is started under `sandbox-exec` (`src/caesar/sandbox.py`).
Inside, files are written only under the working directory, temporary folders and tool caches;
key stores, caesar's configuration, the profiles' database passwords and other agents'
transcripts cannot be read. A yes at a permission prompt does not lift it, and neither does
`--yes`. The network stays open. `--no-sandbox` turns it off; elsewhere than macOS there is none,
and the prompt's first line says `sandbox OFF`.

A read-only command is still run without asking, unless it names a place outside the working
directory; then it is shown first.

## Permission, and building itself

Before a verb is carried out, the procedure's `guard` step (`scripts/guard.py`, the whole policy)
says whether the person has to allow it: a shell command that does more than read, a file that
usually holds secrets, a procedure run from a folder, every publish. The run then pauses at
`approve`, and the harness answers that pause by asking at the terminal (`y`, `n`, or `a` for
all until caesar exits). With nobody to ask the answer is no; `--yes` skips the asking.

Caesar builds a procedure with the catalog's `build_procedure`, on a sub-agent on `builder` when
that model is configured, and publishes it. `publish` with `revise: true` publishes the next
revision of a name the catalog has. The terminal says when a turn goes into building or
publishing, and the spinner keeps saying so.

Its own procedure folder is closed to it unless evolve mode is on (`caesar --evolve`,
or `/evolve` in the prompt loop). With it on, each write to that folder is asked about, and
publishing the folder as a new revision of `caesar` first compiles it and runs `tests/`; a
failure refuses the publish. A change takes effect on the next message. In evolve mode the terminal turns red, the ape
stops smiling and the prompt reads `caesar/evolve>`.

## Sub-agents

`plan` says `delegate` with a list of sub-tasks. The procedure pauses at its `subagent` step with
one task per sub-task, and the harness answers each with a fresh agent: a new run of the same
procedure, one level down, on the model the sub-task names, in the session
`<parent's session>.<n>`. They run at once. Three
limits, all the harness's:

| Flag | Default | What it bounds |
|---|---|---|
| `--depth` | 2 | levels of sub-agent under the first agent; 0 is none |
| `--fanout` | 4 | sub-agents one delegate may start |
| `--agents` | 16 | sub-agents in all for one task |

A sub-task past a limit is not run: its report says which limit, and the agent that asked reads
that and does the work itself. Each agent is told its limits as an input of its run.

Any procedure can have a step named `subagent` (or `subagent_<something>`) with one string to
produce, and Caesar answers it the same way. Another driver of the same procedure, a person or
another agent, just does the sub-task.

## What is where

```
src/caesar/agent.py                  the harness
src/caesar/cli.py                    the terminal around it: flags, token counts, a session's earlier turns
src/caesar/config.py                 the models by name, and the decision model
src/caesar/profile.py                profiles: the memory each runs on, and starting it
src/caesar/setup.py                  the first-run walk-through
src/caesar/dawn.py                   dawn: what a model may see of past sessions, and what it may do alone
src/caesar/sandbox.py                the sandbox around what the procedure runs
src/caesar/procedures/caesar/        the agent: procedure.aip, the plan prompt, the verbs, the scripts
tests/test_agent.py                  the real procedure driven by a scripted model; no key, no network
```

`uv run pytest -q` runs the tests. `aip compile --check src/caesar/procedures/caesar` checks the
procedure; `aip runs --session <session>` shows what an agent did, step by step.

## Known limits

- Moving a profile's memory between kinds is not built. The Aura and Podman paths are written but have not been run.
- One model call per verb, with the whole plan prompt each time. Nothing is cached between calls
  beyond what the endpoint does on its own.
- A script sees its run's record as of the run's last stop, so `recall` is one verb behind; the
  last outcome reaches `plan` whole through the run's state instead.
- A sub-agent that ends with a question hands the question to its parent as its report.
- `scripts/act.py` and `scripts/search.py` are adapted from aip's `assist` and will drift from it.
