# agent-observability-kit

Lightweight observability for LLM agents: structured trace spans
(agent run → LLM calls → tool calls → retries), token/cost accounting,
latency percentiles, sampling that never drops error runs, and alert
thresholds you can gate CI on. Python standard library only — the demo
and tests run offline, no API key.

## Why

An agent run that "felt slow and expensive" is not debuggable. You need
to answer, per run and in aggregate: which step ate the latency, which
model ate the budget, how often tools fail and retry, and whether this
week's p95 / cost-per-run / error rate crossed a line you set. This kit
is that layer, small enough to read in one sitting and embed anywhere.

Companion repos: [agent-evals-harness](https://github.com/robincodes08/agent-evals-harness)
(does the agent answer well?), [mcp-tool-gateway](https://github.com/robincodes08/mcp-tool-gateway)
(are its tool calls safe?), [rag-reference](https://github.com/robincodes08/rag-reference)
(is retrieval grounded?). This one answers: what did the run cost, how
long did it take, and where did it break?

## Architecture

```mermaid
flowchart LR
    A[Agent code] -->|trace / span / llm_call / @instrument| T[Tracer]
    T -->|head sampling by rate| S{keep?}
    S -->|error trace: always| K[Kept traces]
    S -->|sampled in| K
    S -->|sampled out| D[Dropped counter]
    K --> M[summarize: cost, p50/p95, error rate, retries]
    M --> R[text timeline / JSON export / HTML report]
    M --> C[check thresholds -> CI exit code]
    P[PriceTable: configurable estimates] --> M
```

## Quickstart

```bash
PYTHONPATH=src python examples/demo.py
PYTHONPATH=src python -m unittest discover -s tests -v
PYTHONPATH=src python -m agent_observability.check --demo \
    --max-avg-cost 0.10 --max-p95-ms 5000 --max-error-rate 0.5
```

Instrument your own agent:

```python
from agent_observability import Tracer, summarize, text_summary

tracer = Tracer(sample_rate=0.2)          # keep 20% of clean runs,
                                          # 100% of error runs
with tracer.trace("resolve-ticket"):
    with tracer.llm_call("plan", "claude-sonnet", 1200, 300):
        ...                               # your model call
    with tracer.span("get-order", kind="tool", attempt=1):
        ...                               # your tool call

print(text_summary(summarize(tracer.traces)))
```

Real demo output (fictional support-ticket agent, deterministic clock —
latencies/tokens are simulated inputs, every number below is computed
from them; costs are list-price **estimates**, not billed usage):

```text
trace demo-retry resolve-ticket 3600ms (has error)
- resolve-ticket [agent] 3600ms
  - plan [llm] 800ms claude-sonnet 1100+280 tok ~$0.0075
  - get-order [tool] 2000ms ERROR TimeoutError: order service timed out after 2s
  - get-order [tool] 250ms attempt 2
  - draft-reply [llm] 550ms claude-haiku 2300+430 tok ~$0.0044

runs 3  spans 15  error runs 1 (33.3%)  retries 1
tokens in 14500  out 3060  est. cost $0.2152 (avg $0.0717/run)
run latency p50 3600ms  p95 3800ms
  cost claude-haiku: $0.0091
  cost claude-opus: $0.1800
  cost claude-sonnet: $0.0261
  p95 agent: 3800ms (n=3)
  p95 llm: 2400ms (n=6)
  p95 retrieval: 150ms (n=2)
  p95 tool: 2000ms (n=4)
```

The escalation run shows why per-model accounting matters: one Opus
call is $0.1800 of the $0.2152 total. And the retry run shows why
attempts are first-class: the 2s timeout is visible as its own span,
not hidden inside a "slow tool" average.

## What's inside

| Module | Role |
| --- | --- |
| `spans.py` | `Tracer` with `trace()` / `span()` / `llm_call()` context managers, `@instrument` decorator, parent/child nesting, error capture (records, then re-raises), deterministic head sampling + always-keep-errors tail sampling, injectable clock |
| `pricing.py` | Configurable `PriceTable`; unknown models cost $0 **and are counted as a warning**, never silently guessed |
| `metrics.py` | `summarize()` — cost by model, tokens, p50/p95 run latency, p95 by span kind, error rate, retry count; `Thresholds` + `check_thresholds()` |
| `report.py` | JSON export/load round-trip, terminal timeline, summary text, self-contained HTML report (no external assets) |
| `check.py` | CI gate CLI: exit 1 when avg cost/run, p95 latency, or error rate exceeds your thresholds |
| `demo_agent.py` | Fictional deterministic demo: clean run, tool-timeout-plus-retry run, escalation run |

## Design decisions

- **Errors are never sampled away.** Head sampling by deterministic
  hash of trace id (same id, same decision, reproducible), but any
  trace containing an error span is kept regardless of rate. The runs
  you most need are the ones that broke.
- **Costs are labelled estimates everywhere.** The default price table
  holds example list prices; override it with your provider's current
  pricing. Unknown models surface as a warning count instead of a
  plausible-looking invented number.
- **Retries are spans, not footnotes.** `attempt` is a field, retry
  count is a headline metric, and a timed-out attempt keeps its own
  latency and error text.
- **Clock is injectable.** Production uses `time.perf_counter`; demos
  and tests use `FakeClock`, so every number in this README reproduces
  exactly.
- **Exceptions propagate.** Span context managers record status/error
  and re-raise — observability must never change program behaviour.

## Limitations

- In-memory collection; export JSON and ship it to your store of
  choice. No OpenTelemetry exporter yet (span shape maps cleanly onto
  OTel, but that bridge is future work, not claimed here).
- Single-process, not thread-safe across concurrent traces sharing one
  `Tracer` (use one tracer per worker, or wrap it).
- Percentiles are nearest-rank over kept traces — with sampling on,
  they describe the sampled population, and error-keeping biases error
  rate upward by design. Read sampled error rate as "errors we kept",
  not population rate.
- Token counts are whatever the caller reports; the kit does not call
  provider APIs or tokenizers.

## Data note

All demo data is fictional (a made-up support-ticket agent, simulated
latencies/tokens). No employer or client code, data, or metrics.
14 tests, CI on Python 3.10–3.12.

MIT licensed.
