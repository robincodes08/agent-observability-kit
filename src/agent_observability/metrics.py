"""Aggregate metrics + alert thresholds over collected traces."""
from __future__ import annotations

import math
from dataclasses import dataclass

from .pricing import PriceTable


def percentile(values: list, pct: float) -> float:
    """Nearest-rank percentile; 0.0 for empty input."""
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = max(1, math.ceil(pct / 100.0 * len(ordered)))
    return ordered[rank - 1]


@dataclass
class Summary:
    traces: int
    spans: int
    error_traces: int
    error_spans: int
    retries: int
    input_tokens: int
    output_tokens: int
    est_cost_usd: float
    unknown_model_calls: int
    p50_run_ms: float
    p95_run_ms: float
    cost_by_model: dict
    latency_by_kind_ms: dict  # kind -> (count, p95)

    @property
    def error_rate(self) -> float:
        return self.error_traces / self.traces if self.traces else 0.0

    @property
    def avg_cost_per_run_usd(self) -> float:
        return self.est_cost_usd / self.traces if self.traces else 0.0

    def to_dict(self) -> dict:
        return {
            "traces": self.traces, "spans": self.spans,
            "error_traces": self.error_traces,
            "error_rate": round(self.error_rate, 4),
            "error_spans": self.error_spans, "retries": self.retries,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "est_cost_usd": round(self.est_cost_usd, 6),
            "avg_cost_per_run_usd": round(self.avg_cost_per_run_usd, 6),
            "unknown_model_calls": self.unknown_model_calls,
            "p50_run_ms": round(self.p50_run_ms, 1),
            "p95_run_ms": round(self.p95_run_ms, 1),
            "cost_by_model_usd": {k: round(v, 6)
                                  for k, v in sorted(self.cost_by_model.items())},
            "p95_latency_by_kind_ms": {
                k: {"count": c, "p95_ms": round(p, 1)}
                for k, (c, p) in sorted(self.latency_by_kind_ms.items())},
        }


def summarize(traces: list, prices: PriceTable | None = None) -> Summary:
    prices = prices or PriceTable()
    spans = [s for t in traces for s in t.spans]
    cost_by_model: dict = {}
    unknown = 0
    for s in spans:
        if s.kind == "llm":
            if prices.known(s.model):
                cost_by_model[s.model] = cost_by_model.get(s.model, 0.0) + \
                    prices.cost_usd(s.model, s.input_tokens, s.output_tokens)
            else:
                unknown += 1
    by_kind: dict = {}
    for s in spans:
        by_kind.setdefault(s.kind, []).append(s.latency_ms)
    durations = [t.duration_ms for t in traces]
    return Summary(
        traces=len(traces), spans=len(spans),
        error_traces=sum(1 for t in traces if t.has_error),
        error_spans=sum(1 for s in spans if s.status == "error"),
        retries=sum(1 for s in spans if s.attempt > 1),
        input_tokens=sum(s.input_tokens for s in spans),
        output_tokens=sum(s.output_tokens for s in spans),
        est_cost_usd=sum(cost_by_model.values()),
        unknown_model_calls=unknown,
        p50_run_ms=percentile(durations, 50),
        p95_run_ms=percentile(durations, 95),
        cost_by_model=cost_by_model,
        latency_by_kind_ms={k: (len(v), percentile(v, 95))
                            for k, v in by_kind.items()},
    )


@dataclass
class Thresholds:
    max_avg_cost_per_run_usd: float | None = None
    max_p95_run_ms: float | None = None
    max_error_rate: float | None = None


def check_thresholds(summary: Summary, thresholds: Thresholds) -> list:
    """Return human-readable violations; empty list = pass (CI gate)."""
    violations = []
    if (thresholds.max_avg_cost_per_run_usd is not None
            and summary.avg_cost_per_run_usd > thresholds.max_avg_cost_per_run_usd):
        violations.append(
            f"avg cost/run ${summary.avg_cost_per_run_usd:.4f} > "
            f"${thresholds.max_avg_cost_per_run_usd:.4f}")
    if (thresholds.max_p95_run_ms is not None
            and summary.p95_run_ms > thresholds.max_p95_run_ms):
        violations.append(
            f"p95 run latency {summary.p95_run_ms:.0f}ms > "
            f"{thresholds.max_p95_run_ms:.0f}ms")
    if (thresholds.max_error_rate is not None
            and summary.error_rate > thresholds.max_error_rate):
        violations.append(
            f"error rate {summary.error_rate:.1%} > "
            f"{thresholds.max_error_rate:.1%}")
    return violations
