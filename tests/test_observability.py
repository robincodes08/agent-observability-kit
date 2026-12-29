import unittest

from agent_observability import (
    FakeClock, PriceTable, Thresholds, Tracer, check_thresholds,
    export_json, html_report, load_json, summarize, text_timeline,
)
from agent_observability.check import main as check_main
from agent_observability.demo_agent import run_demo
from agent_observability.metrics import percentile


class TestSpans(unittest.TestCase):
    def test_nesting_and_latency(self):
        clock = FakeClock()
        tracer = Tracer(clock=clock)
        with tracer.trace("run"):
            with tracer.span("tool-a", kind="tool"):
                clock.advance(0.5)
        trace = tracer.traces[0]
        self.assertEqual(trace.duration_ms, 500.0)
        child = trace.children_of(trace.root.span_id)[0]
        self.assertEqual(child.name, "tool-a")
        self.assertEqual(child.latency_ms, 500.0)

    def test_error_recorded_and_reraised(self):
        tracer = Tracer(clock=FakeClock())
        with self.assertRaises(ValueError):
            with tracer.trace("run"):
                with tracer.span("boom", kind="tool"):
                    raise ValueError("bad input")
        span = tracer.traces[0].spans[-1]
        self.assertEqual(span.status, "error")
        self.assertIn("ValueError: bad input", span.error)

    def test_span_outside_trace_rejected(self):
        with self.assertRaises(RuntimeError):
            with Tracer().span("orphan"):
                pass

    def test_bad_kind_rejected(self):
        tracer = Tracer(clock=FakeClock())
        with self.assertRaises(ValueError):
            with tracer.trace("run"):
                with tracer.span("x", kind="banana"):
                    pass

    def test_decorator(self):
        clock = FakeClock()
        tracer = Tracer(clock=clock)

        @tracer.instrument(kind="tool")
        def fetch():
            clock.advance(0.1)
            return 42

        with tracer.trace("run"):
            self.assertEqual(fetch(), 42)
        names = [s.name for s in tracer.traces[0].spans]
        self.assertIn("fetch", names)


class TestSampling(unittest.TestCase):
    def test_zero_rate_drops_clean_keeps_errors(self):
        tracer = Tracer(clock=FakeClock(), sample_rate=0.0)
        with tracer.trace("clean", trace_id="a"):
            pass
        try:
            with tracer.trace("bad", trace_id="b"):
                with tracer.span("x", kind="tool"):
                    raise RuntimeError("nope")
        except RuntimeError:
            pass
        self.assertEqual([t.trace_id for t in tracer.traces], ["b"])
        self.assertEqual(tracer.dropped, 1)

    def test_sampling_deterministic(self):
        kept = []
        for _ in range(2):
            tracer = Tracer(clock=FakeClock(), sample_rate=0.5,
                            keep_errors=False)
            for i in range(20):
                with tracer.trace("r", trace_id=f"t{i}"):
                    pass
            kept.append([t.trace_id for t in tracer.traces])
        self.assertEqual(kept[0], kept[1])


class TestCostAndMetrics(unittest.TestCase):
    def test_cost_math(self):
        prices = PriceTable()
        # 1M in + 1M out on sonnet estimate = 3 + 15
        self.assertAlmostEqual(
            prices.cost_usd("claude-sonnet", 1_000_000, 1_000_000), 18.0)
        self.assertEqual(prices.cost_usd("unknown-model", 100, 100), 0.0)

    def test_demo_summary(self):
        summary = summarize(run_demo().traces)
        self.assertEqual(summary.traces, 3)
        self.assertEqual(summary.error_traces, 1)
        self.assertEqual(summary.retries, 1)
        self.assertGreater(summary.est_cost_usd, 0)
        self.assertEqual(summary.unknown_model_calls, 0)
        self.assertIn("claude-opus", summary.cost_by_model)

    def test_percentile(self):
        self.assertEqual(percentile([], 95), 0.0)
        self.assertEqual(percentile([10, 20, 30, 40], 50), 20)
        self.assertEqual(percentile([10, 20, 30, 40], 95), 40)

    def test_thresholds(self):
        summary = summarize(run_demo().traces)
        ok = Thresholds(max_avg_cost_per_run_usd=1.0,
                        max_p95_run_ms=60_000, max_error_rate=0.5)
        self.assertEqual(check_thresholds(summary, ok), [])
        bad = Thresholds(max_error_rate=0.1)
        self.assertEqual(len(check_thresholds(summary, bad)), 1)


class TestReport(unittest.TestCase):
    def test_json_round_trip(self):
        traces = run_demo().traces
        loaded = load_json(export_json(traces, summarize(traces)))
        self.assertEqual(len(loaded), 3)
        self.assertEqual(loaded[1].has_error, True)
        self.assertAlmostEqual(loaded[0].duration_ms,
                               traces[0].duration_ms)

    def test_timeline_and_html(self):
        traces = run_demo().traces
        timeline = text_timeline(traces[1])
        self.assertIn("attempt 2", timeline)
        self.assertIn("ERROR", timeline)
        page = html_report(traces, summarize(traces))
        self.assertIn("<html", page)
        self.assertIn("demo-clean", page)

    def test_check_cli_demo_pass_and_fail(self):
        self.assertEqual(check_main(["--demo", "--max-error-rate", "0.5"]), 0)
        self.assertEqual(check_main(["--demo", "--max-error-rate", "0.1"]), 1)


if __name__ == "__main__":
    unittest.main()
