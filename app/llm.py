"""Model access: Fireworks' OpenAI-compatible endpoint, streamed, with the speed of every call measured.

With a Nexus key the model is `auto` (Nexus Auto picks the model for each turn). With a Fireworks platform key any
serverless model id works, including the Ultra-fast router.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Any, Protocol

FIREWORKS_BASE_URL = "https://api.fireworks.ai/inference/v1"
ULTRA_FAST = "accounts/fireworks/routers/deepseek-v4p1-flash-1017-ultrafast"
STANDARD = "accounts/fireworks/models/deepseek-v4p1-flash-1017"
NEXUS_AUTO = "auto"
# The decode loop's default: DeepSeek V4.1 Flash on Fireworks Ultra-fast, reachable with a Nexus key.
ULTRA_FAST = "accounts/fireworks/routers/deepseek-v4p1-flash-1017-ultrafast"
CHARS_PER_TOKEN = 3.6  # for reasoning cut short, where the endpoint reports no usage
NOTES_LIMIT = 12000


class LLMError(RuntimeError):
    pass


class EmptyAnswer(LLMError):
    """The model finished with no answer text, usually after spending its tokens on reasoning."""


@dataclass
class Completion:
    text: str
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cached_tokens: int = 0
    ttft: float = 0.0
    seconds: float = 0.0
    reasoning: str = ""
    thought_tokens: int = 0
    finish_reason: str = ""

    @property
    def tokens_per_second(self) -> float:
        gen = self.seconds - self.ttft
        return self.completion_tokens / gen if gen > 0 and self.completion_tokens else 0.0

    def metrics(self) -> dict[str, Any]:
        return {
            "served_model": self.model,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "cached_tokens": self.cached_tokens,
            "ttft": round(self.ttft, 3),
            "seconds": round(self.seconds, 3),
            "tps": round(self.tokens_per_second, 1),
            "thought_tokens": self.thought_tokens,
        }


class LLM(Protocol):
    name: str

    def complete(
        self, messages: list[dict[str, str]], on_text: Callable[[str], None] | None = None, think: int = 0
    ) -> Completion: ...


@dataclass
class Endpoint:
    """Which key, model and endpoint a run uses. Read from the environment by default."""

    api_key: str
    model: str = NEXUS_AUTO
    base_url: str = FIREWORKS_BASE_URL
    label: str = ""
    max_tokens: int = 4000
    temperature: float = 0.3
    reasoning_effort: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    @staticmethod
    def from_env(model: str | None = None, label: str | None = None) -> Endpoint | None:
        key = os.environ.get("READBACK_API_KEY") or os.environ.get("FIREWORKS_API_KEY")
        if not key:
            return None
        m = model or os.environ.get("READBACK_MODEL") or ULTRA_FAST
        return Endpoint(
            api_key=key,
            model=m,
            base_url=os.environ.get("READBACK_BASE_URL") or FIREWORKS_BASE_URL,
            label=label or os.environ.get("READBACK_ENDPOINT_LABEL") or describe_model(m),
            reasoning_effort=os.environ.get("READBACK_REASONING_EFFORT") or "none",
        )


def describe_model(model: str) -> str:
    if model == NEXUS_AUTO:
        return "Nexus Auto"
    if model == ULTRA_FAST:
        return "DeepSeek V4.1 Flash, Ultra-fast"
    if model == STANDARD:
        return "DeepSeek V4.1 Flash, standard"
    return model.rsplit("/", 1)[-1]


class FireworksLLM:
    """Streams a chat completion and measures time to first token, total time and output tokens per second."""

    def __init__(self, endpoint: Endpoint, retries: int = 3, timeout: float = 180.0) -> None:
        from openai import OpenAI  # imported here so the offline paths need no network client

        self.endpoint = endpoint
        self.name = endpoint.label or endpoint.model
        self.retries = retries
        self.client = OpenAI(api_key=endpoint.api_key, base_url=endpoint.base_url, timeout=timeout, max_retries=0)

    def complete(
        self, messages: list[dict[str, str]], on_text: Callable[[str], None] | None = None, think: int = 0
    ) -> Completion:
        """One turn. With think > 0, the model first reasons for about that many tokens, then answers."""
        last: Exception | None = None
        for attempt in range(self.retries):
            try:
                if think:
                    return self._think_then_answer(messages, on_text, think)
                return self._once(messages, on_text)
            except EmptyAnswer:
                if attempt + 1 < self.retries:
                    continue
                raise
            except LLMError:
                raise
            except Exception as e:  # noqa: BLE001 - the SDK raises many types; retry the transient ones
                last = e
                status = getattr(e, "status_code", None)
                if status is not None and status not in (408, 409, 429, 500, 502, 503, 504):
                    raise LLMError(_short_error(e)) from e
                time.sleep(min(8.0, 1.5 * 2**attempt))
        raise LLMError(_short_error(last) if last else "the model call failed")

    def _think_then_answer(
        self, messages: list[dict[str, str]], on_text: Callable[[str], None] | None, budget: int
    ) -> Completion:
        """Reason with a budget the endpoint cannot enforce: stream the reasoning, stop it at `budget` tokens, then
        ask for the answer with reasoning off and the reasoning so far as notes. If the model answers within the
        budget, that answer is used as is."""
        started = time.perf_counter()
        kwargs = self._kwargs(messages, reasoning="high", max_tokens=budget + self.endpoint.max_tokens)
        reasoning: list[str] = []
        text: list[str] = []
        chars = 0
        first: float | None = None
        served = self.endpoint.model
        stream = self.client.chat.completions.create(**kwargs)
        try:
            for chunk in stream:
                if getattr(chunk, "model", None):
                    served = chunk.model
                for choice in chunk.choices or []:
                    thought = getattr(choice.delta, "reasoning_content", None) or ""
                    piece = getattr(choice.delta, "content", None) or ""
                    if (thought or piece) and first is None:
                        first = time.perf_counter() - started
                    if thought:
                        reasoning.append(thought)
                        chars += len(thought)
                    if piece:
                        text.append(piece)
                        if on_text:
                            on_text(piece)
                if not text and chars / CHARS_PER_TOKEN >= budget:
                    break
        finally:
            close = getattr(stream, "close", None)
            if close:
                close()
        thought_tokens = round(chars / CHARS_PER_TOKEN)
        notes = "".join(reasoning)
        if "".join(text).strip():
            return Completion(
                "".join(text),
                served,
                completion_tokens=thought_tokens + round(len("".join(text)) / CHARS_PER_TOKEN),
                ttft=first or 0.0,
                seconds=time.perf_counter() - started,
                reasoning=notes,
                thought_tokens=thought_tokens,
            )
        note = (
            messages[-1]["content"]
            + "\n\nYour own thinking about this turn so far (cut short):\n"
            + notes[-NOTES_LIMIT:]
            + "\n\nNow answer: one or two sentences, then the blocks."
        )
        answer = self._once(
            [*messages[:-1], {"role": messages[-1]["role"], "content": note}], on_text, reasoning="none"
        )
        answer.seconds = time.perf_counter() - started
        answer.ttft = first or answer.ttft
        answer.reasoning = notes
        answer.thought_tokens = thought_tokens
        answer.completion_tokens += thought_tokens
        return answer

    def _kwargs(
        self, messages: list[dict[str, str]], reasoning: str | None = None, max_tokens: int | None = None
    ) -> dict[str, Any]:
        ep = self.endpoint
        kwargs: dict[str, Any] = {
            "model": ep.model,
            "messages": messages,
            "max_tokens": max_tokens or ep.max_tokens,
            "temperature": ep.temperature,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        extra = dict(ep.extra)
        effort = reasoning if reasoning is not None else ep.reasoning_effort
        if effort:
            extra["reasoning_effort"] = effort
        if extra:
            kwargs["extra_body"] = extra
        return kwargs

    def _once(
        self, messages: list[dict[str, str]], on_text: Callable[[str], None] | None, reasoning: str | None = None
    ) -> Completion:
        ep = self.endpoint
        kwargs = self._kwargs(messages, reasoning=reasoning)
        started = time.perf_counter()
        first: float | None = None
        text: list[str] = []
        thoughts: list[str] = []
        finish = ""
        served = ep.model
        usage: Any = None
        stream: Iterator[Any] = self.client.chat.completions.create(**kwargs)
        for chunk in stream:
            if getattr(chunk, "model", None):
                served = chunk.model
            if getattr(chunk, "usage", None):
                usage = chunk.usage
            for choice in chunk.choices or []:
                if getattr(choice, "finish_reason", None):
                    finish = str(choice.finish_reason)
                delta = choice.delta
                piece = getattr(delta, "content", None) or ""
                thought = getattr(delta, "reasoning_content", None) or ""
                if (piece or thought) and first is None:
                    first = time.perf_counter() - started
                if thought:
                    thoughts.append(thought)
                if piece:
                    text.append(piece)
                    if on_text:
                        on_text(piece)
        seconds = time.perf_counter() - started
        out = Completion(
            "".join(text),
            served,
            ttft=first or seconds,
            seconds=seconds,
            reasoning="".join(thoughts),
            finish_reason=finish,
        )
        if usage is not None:
            out.prompt_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
            out.completion_tokens = int(getattr(usage, "completion_tokens", 0) or 0)
            details = getattr(usage, "prompt_tokens_details", None)
            out.cached_tokens = int(getattr(details, "cached_tokens", 0) or 0) if details else 0
        if not out.text.strip():
            raise EmptyAnswer(
                f"no answer text after {out.completion_tokens} tokens ({len(out.reasoning)} of reasoning)"
            )
        return out


def _short_error(e: Exception | None) -> str:
    if e is None:
        return "unknown error"
    msg = str(e)
    return f"{type(e).__name__}: {msg[:300]}"


class ScriptedLLM:
    """Answers from a list, for tests and for reopening saved runs."""

    def __init__(self, answers: list[str], name: str = "scripted", tps: float = 1000.0) -> None:
        self.answers = list(answers)
        self.name = name
        self.tps = tps
        self.calls: list[list[dict[str, str]]] = []
        self.thinks: list[int] = []

    def complete(
        self, messages: list[dict[str, str]], on_text: Callable[[str], None] | None = None, think: int = 0
    ) -> Completion:
        self.calls.append([dict(m) for m in messages])
        self.thinks.append(think)
        if not self.answers:
            raise LLMError("no more scripted answers")
        text = self.answers.pop(0)
        if on_text:
            on_text(text)
        tokens = max(1, len(text) // 4)
        return Completion(
            text,
            self.name,
            prompt_tokens=sum(len(m["content"]) // 4 for m in messages),
            completion_tokens=tokens,
            ttft=0.0,
            seconds=tokens / self.tps,
        )


LANE_TEMPERATURES = (0.3, 0.8, 1.0, 0.6)


def lane_endpoints(endpoint: Endpoint, lanes: int) -> list[Endpoint]:
    """One endpoint per racing lane, each at its own temperature, so the lanes explore different readers."""
    from dataclasses import replace

    return [replace(endpoint, temperature=LANE_TEMPERATURES[k % len(LANE_TEMPERATURES)]) for k in range(max(1, lanes))]


def lane_llms(endpoint: Endpoint, lanes: int) -> list[LLM]:
    return [FireworksLLM(e) for e in lane_endpoints(endpoint, lanes)]
