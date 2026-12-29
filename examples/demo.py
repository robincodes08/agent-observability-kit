"""Run the fictional demo agent and print timelines + summary.

    PYTHONPATH=src python examples/demo.py
"""
from agent_observability import summarize, text_summary, text_timeline
from agent_observability.demo_agent import run_demo


def main() -> None:
    tracer = run_demo()
    for trace in tracer.traces:
        print(text_timeline(trace))
        print()
    print(text_summary(summarize(tracer.traces)))


if __name__ == "__main__":
    main()
