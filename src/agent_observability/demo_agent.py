"""Fictional offline demo agent: a support-ticket resolver.

Deterministic via FakeClock — latencies/tokens below are simulated
inputs, and every number in the report is computed from them. No API
key, no network, no real customer data.
"""
from __future__ import annotations

from .spans import FakeClock, Tracer


def run_demo(sample_rate: float = 1.0) -> Tracer:
    clock = FakeClock()
    tracer = Tracer(clock=clock, sample_rate=sample_rate)

    # Run 1: clean resolution.
    with tracer.trace("resolve-ticket", trace_id="demo-clean"):
        with tracer.llm_call("plan", "claude-sonnet", 1200, 300):
            clock.advance(0.85)
        with tracer.span("search-kb", kind="retrieval"):
            clock.advance(0.12)
        with tracer.span("get-order", kind="tool"):
            clock.advance(0.20)
        with tracer.llm_call("draft-reply", "claude-haiku", 2400, 450):
            clock.advance(0.60)

    # Run 2: tool timeout, retry succeeds.
    with tracer.trace("resolve-ticket", trace_id="demo-retry"):
        with tracer.llm_call("plan", "claude-sonnet", 1100, 280):
            clock.advance(0.80)
        try:
            with tracer.span("get-order", kind="tool", attempt=1):
                clock.advance(2.00)
                raise TimeoutError("order service timed out after 2s")
        except TimeoutError:
            pass
        with tracer.span("get-order", kind="tool", attempt=2):
            clock.advance(0.25)
        with tracer.llm_call("draft-reply", "claude-haiku", 2300, 430):
            clock.advance(0.55)

    # Run 3: escalation path, bigger model.
    with tracer.trace("resolve-ticket", trace_id="demo-escalation"):
        with tracer.llm_call("plan", "claude-sonnet", 1500, 400):
            clock.advance(0.95)
        with tracer.span("search-kb", kind="retrieval"):
            clock.advance(0.15)
        with tracer.llm_call("deep-analysis", "claude-opus", 6000, 1200):
            clock.advance(2.40)
        with tracer.span("create-escalation", kind="tool"):
            clock.advance(0.30)

    return tracer
