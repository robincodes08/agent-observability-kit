"""JSON export, terminal timeline, and a self-contained HTML report."""
from __future__ import annotations

import html
import json

from .metrics import Summary
from .pricing import PriceTable


def export_json(traces: list, summary: Summary) -> str:
    return json.dumps(
        {"summary": summary.to_dict(),
         "traces": [t.to_dict() for t in traces]},
        indent=2)


def load_json(text: str):
    from .spans import Trace
    data = json.loads(text)
    return [Trace.from_dict(t) for t in data["traces"]]


def _span_line(span, prices: PriceTable, depth: int) -> str:
    parts = [f"{'  ' * depth}- {span.name} [{span.kind}] "
             f"{span.latency_ms:.0f}ms"]
    if span.attempt > 1:
        parts.append(f"attempt {span.attempt}")
    if span.kind == "llm":
        cost = prices.cost_usd(span.model, span.input_tokens,
                                span.output_tokens)
        parts.append(f"{span.model} {span.input_tokens}+"
                     f"{span.output_tokens} tok ~${cost:.4f}")
    if span.status == "error":
        parts.append(f"ERROR {span.error}")
    return " ".join(parts)


def text_timeline(trace, prices: PriceTable | None = None) -> str:
    prices = prices or PriceTable()
    lines = [f"trace {trace.trace_id} {trace.name} "
             f"{trace.duration_ms:.0f}ms"
             f"{' (has error)' if trace.has_error else ''}"]

    def walk(parent_id, depth):
        for span in trace.children_of(parent_id):
            lines.append(_span_line(span, prices, depth))
            walk(span.span_id, depth + 1)

    walk(None, 0)
    return "\n".join(lines)


def text_summary(summary: Summary) -> str:
    d = summary.to_dict()
    lines = [
        f"runs {d['traces']}  spans {d['spans']}  "
        f"error runs {d['error_traces']} ({d['error_rate']:.1%})  "
        f"retries {d['retries']}",
        f"tokens in {d['input_tokens']}  out {d['output_tokens']}  "
        f"est. cost ${d['est_cost_usd']:.4f} "
        f"(avg ${d['avg_cost_per_run_usd']:.4f}/run)",
        f"run latency p50 {d['p50_run_ms']:.0f}ms  "
        f"p95 {d['p95_run_ms']:.0f}ms",
    ]
    for model, cost in d["cost_by_model_usd"].items():
        lines.append(f"  cost {model}: ${cost:.4f}")
    for kind, v in d["p95_latency_by_kind_ms"].items():
        lines.append(f"  p95 {kind}: {v['p95_ms']:.0f}ms (n={v['count']})")
    if d["unknown_model_calls"]:
        lines.append(f"  WARNING {d['unknown_model_calls']} LLM call(s) "
                     "with unknown model price, costed as $0")
    return "\n".join(lines)


def html_report(traces: list, summary: Summary,
                prices: PriceTable | None = None) -> str:
    """One self-contained HTML file, no external assets."""
    prices = prices or PriceTable()
    rows = []
    for trace in traces:
        rows.append(f"<h2>{html.escape(trace.trace_id)} "
                    f"{html.escape(trace.name)} "
                    f"<small>{trace.duration_ms:.0f}ms</small></h2><pre>"
                    f"{html.escape(text_timeline(trace, prices))}</pre>")
    return ("<!DOCTYPE html><html><head><meta charset='utf-8'>"
            "<title>Agent traces</title><style>"
            "body{font-family:system-ui,sans-serif;margin:2rem}"
            "pre{background:#111;color:#eee;padding:1rem;overflow:auto}"
            "</style></head><body><h1>Agent observability report</h1>"
            f"<pre>{html.escape(text_summary(summary))}</pre>"
            + "".join(rows) + "</body></html>")
