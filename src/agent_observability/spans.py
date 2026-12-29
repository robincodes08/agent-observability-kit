"""Structured trace spans for LLM agent runs.

A trace is one agent run. Spans nest: agent run -> LLM calls / tool calls /
retries. Timing uses an injectable clock so demos and tests are
deterministic; production code gets time.perf_counter by default.
"""
from __future__ import annotations

import hashlib
import itertools
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Callable, Iterator, Optional

KINDS = ("agent", "llm", "tool", "retrieval", "other")
STATUSES = ("ok", "error")


@dataclass
class Span:
    span_id: str
    trace_id: str
    parent_id: Optional[str]
    name: str
    kind: str
    start_s: float
    end_s: Optional[float] = None
    status: str = "ok"
    error: Optional[str] = None
    attempt: int = 1
    model: Optional[str] = None
    input_tokens: int = 0
    output_tokens: int = 0
    attributes: dict = field(default_factory=dict)

    @property
    def latency_ms(self) -> float:
        if self.end_s is None:
            return 0.0
        return (self.end_s - self.start_s) * 1000.0

    def to_dict(self) -> dict:
        return {
            "span_id": self.span_id,
            "trace_id": self.trace_id,
            "parent_id": self.parent_id,
            "name": self.name,
            "kind": self.kind,
            "start_s": round(self.start_s, 6),
            "end_s": None if self.end_s is None else round(self.end_s, 6),
            "latency_ms": round(self.latency_ms, 3),
            "status": self.status,
            "error": self.error,
            "attempt": self.attempt,
            "model": self.model,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "attributes": self.attributes,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Span":
        return cls(
            span_id=d["span_id"], trace_id=d["trace_id"],
            parent_id=d.get("parent_id"), name=d["name"], kind=d["kind"],
            start_s=d["start_s"], end_s=d.get("end_s"),
            status=d.get("status", "ok"), error=d.get("error"),
            attempt=d.get("attempt", 1), model=d.get("model"),
            input_tokens=d.get("input_tokens", 0),
            output_tokens=d.get("output_tokens", 0),
            attributes=d.get("attributes", {}),
        )


@dataclass
class Trace:
    trace_id: str
    name: str
    spans: list = field(default_factory=list)
    sampled: bool = True

    @property
    def root(self) -> Optional[Span]:
        for s in self.spans:
            if s.parent_id is None:
                return s
        return None

    @property
    def has_error(self) -> bool:
        return any(s.status == "error" for s in self.spans)

    @property
    def duration_ms(self) -> float:
        r = self.root
        return r.latency_ms if r else 0.0

    def children_of(self, span_id: Optional[str]) -> list:
        return [s for s in self.spans if s.parent_id == span_id]

    def to_dict(self) -> dict:
        return {
            "trace_id": self.trace_id,
            "name": self.name,
            "sampled": self.sampled,
            "duration_ms": round(self.duration_ms, 3),
            "has_error": self.has_error,
            "spans": [s.to_dict() for s in self.spans],
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Trace":
        return cls(
            trace_id=d["trace_id"], name=d["name"],
            spans=[Span.from_dict(s) for s in d["spans"]],
            sampled=d.get("sampled", True),
        )


class FakeClock:
    """Deterministic clock for demos/tests: advance() moves time forward."""

    def __init__(self, start: float = 0.0):
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def _sampled(trace_id: str, rate: float) -> bool:
    """Deterministic head sampling: same trace id, same decision."""
    if rate >= 1.0:
        return True
    if rate <= 0.0:
        return False
    digest = hashlib.sha256(trace_id.encode()).hexdigest()
    return (int(digest[:8], 16) % 10000) / 10000.0 < rate


class Tracer:
    """Collects traces. Sampling: head-sample by rate, but always keep
    traces containing an error (tail sampling) when keep_errors=True —
    errors are exactly the runs you cannot afford to drop."""

    def __init__(self, clock: Optional[Callable[[], float]] = None,
                 sample_rate: float = 1.0, keep_errors: bool = True):
        self.clock = clock or time.perf_counter
        self.sample_rate = sample_rate
        self.keep_errors = keep_errors
        self.traces: list = []
        self.dropped = 0
        self._ids = itertools.count(1)
        self._stack: list = []
        self._current: Optional[Trace] = None

    @contextmanager
    def trace(self, name: str, trace_id: Optional[str] = None) -> Iterator[Trace]:
        tid = trace_id or f"trace-{next(self._ids):04d}"
        trace = Trace(trace_id=tid, name=name)
        prev, self._current = self._current, trace
        try:
            with self.span(name, kind="agent"):
                yield trace
        finally:
            self._current = prev
            trace.sampled = _sampled(tid, self.sample_rate) or (
                self.keep_errors and trace.has_error)
            if trace.sampled:
                self.traces.append(trace)
            else:
                self.dropped += 1

    @contextmanager
    def span(self, name: str, kind: str = "other", model: Optional[str] = None,
             attempt: int = 1, **attributes) -> Iterator[Span]:
        if self._current is None:
            raise RuntimeError("span() outside trace() — open a trace first")
        if kind not in KINDS:
            raise ValueError(f"kind must be one of {KINDS}, got {kind!r}")
        span = Span(
            span_id=f"s{next(self._ids):04d}",
            trace_id=self._current.trace_id,
            parent_id=self._stack[-1].span_id if self._stack else None,
            name=name, kind=kind, start_s=self.clock(),
            model=model, attempt=attempt, attributes=dict(attributes),
        )
        self._current.spans.append(span)
        self._stack.append(span)
        try:
            yield span
        except Exception as exc:  # record, then re-raise — never swallow
            span.status = "error"
            span.error = f"{type(exc).__name__}: {exc}"
            raise
        finally:
            span.end_s = self.clock()
            self._stack.pop()

    def llm_call(self, name: str, model: str, input_tokens: int,
                 output_tokens: int, **attributes):
        """Context manager for an LLM call with token accounting."""
        cm = self.span(name, kind="llm", model=model, **attributes)

        @contextmanager
        def _wrap():
            with cm as span:
                span.input_tokens = input_tokens
                span.output_tokens = output_tokens
                yield span

        return _wrap()

    def instrument(self, kind: str = "tool", name: Optional[str] = None):
        """Decorator: trace a function as a span inside the current trace."""
        def deco(fn):
            def wrapper(*args, **kwargs):
                with self.span(name or fn.__name__, kind=kind):
                    return fn(*args, **kwargs)
            wrapper.__name__ = fn.__name__
            return wrapper
        return deco
