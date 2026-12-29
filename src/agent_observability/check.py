"""CI-friendly threshold check.

Usage:
    python -m agent_observability.check --demo \
        --max-avg-cost 0.05 --max-p95-ms 5000 --max-error-rate 0.5
    python -m agent_observability.check traces.json --max-error-rate 0.1

Exit code 0 = within thresholds, 1 = violation (fails the CI step).
"""
from __future__ import annotations

import argparse
import sys

from .demo_agent import run_demo
from .metrics import Thresholds, check_thresholds, summarize
from .report import load_json, text_summary


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", nargs="?",
                        help="JSON export from export_json()")
    parser.add_argument("--demo", action="store_true",
                        help="check the fictional demo traces instead")
    parser.add_argument("--max-avg-cost", type=float)
    parser.add_argument("--max-p95-ms", type=float)
    parser.add_argument("--max-error-rate", type=float)
    args = parser.parse_args(argv)

    if args.demo:
        traces = run_demo().traces
    elif args.file:
        with open(args.file) as fh:
            traces = load_json(fh.read())
    else:
        parser.error("give a traces JSON file or --demo")

    summary = summarize(traces)
    print(text_summary(summary))
    violations = check_thresholds(summary, Thresholds(
        max_avg_cost_per_run_usd=args.max_avg_cost,
        max_p95_run_ms=args.max_p95_ms,
        max_error_rate=args.max_error_rate))
    for v in violations:
        print(f"VIOLATION: {v}")
    print("check: FAIL" if violations else "check: PASS")
    return 1 if violations else 0


if __name__ == "__main__":
    sys.exit(main())
