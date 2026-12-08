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

In the prompt loop a line is a task or a reply, except `/help`, `/models` (what is configured),
`/init` and `/exit` or `/quit`. On a terminal the output is coloured and an answer is
rendered as Markdown with its code highlighted; piped, or with `NO_COLOR` set, it is plain text.

The model is any endpoint that speaks OpenAI Chat Completions, which is what `aip config agent`
(or `AIP_AGENT_MODEL_URI`, `AIP_AGENT_MODEL_NAME`, `AIP_AGENT_MODEL_KEY`) names: Anthropic,
OpenAI, OpenRouter, or a local model, for example Ollama at `http://localhost:11434/v1`.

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

An `[aip]` table in the same file says where runs are recorded (`server`) and where a console on
that server is open (`console`), so neither has to be an environment variable.

`caesar --history` lists the sessions and `caesar --history SESSION` (or `/history` in the prompt
loop) shows what one did: each agent's task, every verb with what came of it, and how it ended.

`examples/scripted.py` runs the real procedure and harness with a scripted stand-in for the
model, sub-agents included, to look at in the console without a key.

The agent runs shell commands in the working directory without asking. `--no-shell` turns that
verb off; `read` and `write` only ever take a path under the working directory.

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

Its own procedure folder is closed to it unless build-myself mode is on (`caesar --build-myself`,
or `/build-myself` in the prompt loop). With it on, each write to that folder is asked about, and
publishing the folder as a new revision of `caesar` first compiles it and runs `tests/`; a
failure refuses the publish. A change takes effect on the next message.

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
src/caesar/procedures/caesar/        the agent: procedure.aip, the plan prompt, the verbs, the scripts
tests/test_agent.py                  the real procedure driven by a scripted model; no key, no network
```

`uv run pytest -q` runs the tests. `aip compile --check src/caesar/procedures/caesar` checks the
procedure; `aip runs --session <session>` shows what an agent did, step by step.

## Known limits

- It has not yet been run against a real model, only the scripted one in the tests.
- One model call per verb, with the whole plan prompt each time. Nothing is cached between calls
  beyond what the endpoint does on its own.
- A script sees its run's record as of the run's last stop, so `recall` is one verb behind; the
  last outcome reaches `plan` whole through the run's state instead.
- A sub-agent that ends with a question hands the question to its parent as its report.
- `scripts/act.py` and `scripts/search.py` are adapted from aip's `assist` and will drift from it.
