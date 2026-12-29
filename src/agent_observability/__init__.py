"""Lightweight observability for LLM agents: traces, cost, latency."""
from .metrics import Summary, Thresholds, check_thresholds, summarize
from .pricing import DEFAULT_PRICES, ModelPrice, PriceTable
from .report import export_json, html_report, load_json, text_summary, text_timeline
from .spans import FakeClock, Span, Trace, Tracer

__all__ = [
    "Tracer", "Trace", "Span", "FakeClock",
    "PriceTable", "ModelPrice", "DEFAULT_PRICES",
    "summarize", "Summary", "Thresholds", "check_thresholds",
    "export_json", "load_json", "text_timeline", "text_summary",
    "html_report",
]
