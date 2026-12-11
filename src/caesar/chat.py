"""The chat call Caesar makes: aip's, with the message laid out so less of it is paid for twice.

aip turns a pause into one message: the prompt, the state it reads, the references, the answer's
shape. Two things in that cost tokens for nothing, on every provider:

- A prompt that already shows the state (`{task}` and the rest filled in) is followed by the same
  state again as JSON. `arrange` drops the copy when every value is in the prompt.
- What never changes (the instructions, the references) sits after what changes every call, so a
  provider's prompt cache, which matches from the start of the message, never matches. `arrange`
  puts the message in order of how long each part stays the same; a prompt says where its parts
  end with a line holding `MARK`.

Ordering is all that OpenAI, Gemini, DeepSeek, Groq and local servers need: they cache a repeated
start on their own. Anthropic caches only where a request says to, and only on its own Messages
API (its OpenAI-compatible endpoint ignores the mark; tried 2026-12-08), so a model at
`api.anthropic.com` is asked there. OpenRouter takes the same marks in the OpenAI shape and
passes them to the providers that want them.
"""

from __future__ import annotations

import json
import time
from urllib.parse import urlparse

import httpx
from aip.chat import RETRY_STATUSES, ChatClient, ChatError, Completion

MARK = "<!-- cache -->"                 # in a prompt: what is above changes less often than what is below
STATE = "\n## State it reads\n```json\n"  # how aip opens the state of a task
MARKED = {"cache_control": {"type": "ephemeral"}}
ANTHROPIC, OPENROUTER = "api.anthropic.com", "openrouter.ai"


def arrange(text: str) -> list[str]:
    """A pause's message as parts, the longest-lived first: the instructions with the references
    and the answer's shape, then what holds for the task, then what changes every call. A message
    of several tasks, or one aip did not lay out, is returned whole."""
    if text.count(STATE) != 1:
        return [text]
    head, rest = text.split(STATE, 1)
    state, closed, tail = rest.partition("\n```\n")
    header, blank, prompt = head.partition("\n\n")
    if not closed or not blank:
        return [text]
    title, _, loop = header.partition("\n")
    try:
        values = json.loads(state)
    except ValueError:
        return [text]
    shown = isinstance(values, dict) and all(isinstance(v, str) and v in prompt for v in values.values())
    fixed, *later = prompt.split(MARK)
    about = tail.strip() + "\n"                          # the references, the answer's shape, the hint
    last = (later[-1].strip("\n") + "\n" if later else "") + (f"\n{loop}\n" if loop else "")
    if not shown:
        last += f"{STATE}{state}\n```\n"
    if not later:                                        # an unmarked prompt may change anywhere: only what aip added leads
        parts = [f"{title}\n\n{about}", f"\n{prompt.strip()}\n{last}"]
    else:
        parts = [f"{title}\n\n{fixed.strip()}\n\n{about}"] + [f"\n{part.strip()}\n" for part in later[:-1]] + [f"\n{last}"]
    return [part for part in parts if part.strip()]


def cached_of(reply: Completion) -> int:
    """The prompt tokens of a reply that the provider read from its cache, as each one reports it."""
    usage = reply.raw.get("usage") or {}
    details = usage.get("prompt_tokens_details") or {}
    return int(usage.get("cache_read_input_tokens") or details.get("cached_tokens") or 0)


class Chat(ChatClient):
    """aip's chat client, sending each pause's message arranged, and marked where the endpoint wants marks."""

    def complete(self, model, messages, tools=None, max_tokens=16384) -> Completion:
        host = urlparse(self.url).hostname or ""
        marks = host in (ANTHROPIC, OPENROUTER)
        shaped = []
        for place, message in enumerate(messages):
            content = message.get("content")
            if place == 1 and message.get("role") == "user" and isinstance(content, str):    # the pause; what follows is corrections
                parts = arrange(content)
                content = "".join(parts)
                if marks and len(parts) > 1:             # every part but the last is worth keeping for the next call
                    content = [{"type": "text", "text": p, **(MARKED if i < len(parts) - 1 else {})} for i, p in enumerate(parts)]
            shaped.append({**message, "content": content})
        if host == ANTHROPIC and not tools:
            return self.native(model, shaped, max_tokens)
        return super().complete(model, shaped, tools, max_tokens)

    def native(self, model: str, messages: list[dict], max_tokens: int) -> Completion:
        """One call of Anthropic's Messages API, answered in the shape aip reads."""
        system = "\n\n".join(m["content"] for m in messages if m["role"] == "system" and isinstance(m["content"], str))
        body = {"model": model, "max_tokens": max_tokens, "messages": [m for m in messages if m["role"] != "system"]}
        if system:
            body["system"] = system
        headers = {"x-api-key": self.key or "", "anthropic-version": "2023-06-01", "content-type": "application/json"}
        wait = self.backoff
        for attempt in range(self.retries + 1):
            try:
                reply = self.session.post(f"{self.url}/messages", json=body, headers=headers)
            except httpx.HTTPError as exc:
                if attempt < self.retries:
                    time.sleep(wait)
                    wait *= 2
                    continue
                raise ChatError(f"{self.url}: {exc}") from exc
            if reply.status_code in RETRY_STATUSES and attempt < self.retries:
                time.sleep(wait)
                wait *= 2
                continue
            if reply.status_code >= 400:
                raise ChatError(f"{self.url} answered {reply.status_code}: {reply.text[:500]}")
            try:
                data = reply.json()
                text = "".join(block.get("text", "") for block in data["content"] if block.get("type") == "text")
                usage = data.get("usage") or {}
                read, wrote = int(usage.get("cache_read_input_tokens") or 0), int(usage.get("cache_creation_input_tokens") or 0)
                return Completion({"role": "assistant", "content": text}, data.get("stop_reason"),
                                  int(usage.get("input_tokens") or 0) + read + wrote, int(usage.get("output_tokens") or 0), data)
            except (ValueError, KeyError, TypeError, AttributeError) as exc:
                raise ChatError(f"{self.url} answered with something that is not a message: {reply.text[:300]}") from exc
        raise ChatError(f"{self.url}: no answer after {self.retries + 1} tries")
