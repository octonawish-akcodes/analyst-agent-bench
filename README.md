# Analyst Agent Bench

Every company wants "AI that talks to our data", and almost nobody measures whether it gives the right number. This project is both halves:

1. **An AI data analyst.** Claude with tools over a DuckDB warehouse. It explores the schema, writes SQL, fixes its own errors, and either answers, asks a clarifying question, or says the data can't answer.
2. **The harness that grades it.** 48 business questions with gold answers. Each answer is scored by **executing the agent's SQL**, not by reading its prose. The harness also measures cost, latency and self-correction, and traces every step with OpenTelemetry.

![Project site](docs/site.png)

```
make setup && make build && make test     # 26 tests, no API key needed
make oracle                               # harness self-check: must score 48/48
make eval                                 # both prompt variants against Claude (needs ANTHROPIC_API_KEY)
make report                               # side-by-side comparison -> site/report.html
make serve                                # ask questions in a local web UI
```

## The warehouse is built to trip agents up

"Fieldnote" is a fictional B2B SaaS company with two years of data in 8 tables: accounts, plans, subscriptions, invoices, fx_rates, users, 385k product events, and support tickets. Like a real warehouse, it has traps that make a plausible query wrong:

| Trap | Plausible but wrong | Correct (per the metric definitions) |
|---|---|---|
| Test accounts | `COUNT(*) FROM accounts` | exclude `is_test` from every business metric |
| Invoice status | `SUM(amount)` | `status = 'paid'` only; open, void and refunded invoices are not revenue |
| Currency | sum the amounts | convert at that month's `fx_rates` (USD, EUR, GBP, INR) |
| Activity | any event | `login_failed` is not activity |
| Point-in-time | "active subscriptions" | `start_date <= D AND (end_date IS NULL OR end_date > D)` |
| Data range | answer anything | there is no 2023, and no future |

The agent can read the definitions through a `get_metric_definitions` tool, a small **semantic layer** written in plain English.

## The test set: 48 questions in 8 categories

| Category | Example | Pass condition |
|---|---|---|
| lookup, aggregation, join, time | "Which month of 2025 had the most support tickets opened?" | result matches gold |
| metric | "What was MRR at the end of December 2025?" | follows the definitions |
| multi-step | "Which region grew revenue the fastest from 2024 to 2025?" | result matches gold |
| clarify | "What's the churn rate?" (no period, and no definition) | asks a clarifying question |
| refuse | "What is our Net Promoter Score?" (CSAT is not NPS) | says the data can't answer |

## How the scoring works (`bench/scorer.py`)

The agent's final SQL is run and its result is compared with the gold result.
- **Lenient, as a human reviewer would be:** column names and order, extra columns, row order (unless the question asks for an order), rounding to 0.5%, a ratio given as a percentage, and a month written as `2025-10`.
- **Strict where it matters:** every gold column must be present, the row count must match, and rows must match as whole tuples, not just column by column.

Failures are sorted into types: wrong result, wrong status (answered when it should have asked, or the reverse), SQL error, schema hallucination (made-up table or column), or no answer. Accuracy is reported with a 95% Wilson confidence interval, because 48 questions is a small sample and the report should say so.

**The scorer is tested before any model is.** The test suite proves:
- the oracle (the gold answers) scores 100%
- 6 rewritten-but-equivalent answers are accepted: rounded, as a percentage, columns reordered, an extra column, `'2025-10'` for a month, `quantile_cont` instead of `MEDIAN`
- 8 classic mistakes are rejected: counting unpaid invoices, ignoring currency, including test accounts, counting failed logins, the mean instead of the median, returning too many rows

## The agent (`bench/agent.py`)

- A manual tool-use loop on the Messages API (`claude-opus-5-5`, set `BENCH_MODEL` to change it). Every model call and tool call is a recorded step and an OpenTelemetry span.
- Tools: `list_tables`, `get_metric_definitions`, `run_sql` (read-only, 50-row preview), and `submit_answer`, a strict schema with `status` ∈ {answered, needs_clarification, cannot_answer}, the final SQL, and one or two sentences for a business user.
- A failed query goes back to the model as an error it can read and fix. The harness counts these self-corrections.
- The system prompt is cached. Cost per question is calculated from token usage, including cache reads. Server-side refusal fallback is enabled.
- **Two prompt variants**, so the report measures what the semantic layer is worth:
  - `schema`: the agent sees tables and columns only
  - `semantic`: the agent also gets the metric definitions and analyst rules

### Safety
The warehouse connection is read-only, with file access disabled in the engine (no `ATTACH`, `read_csv` or `COPY`), its configuration locked, and only single `SELECT` statements allowed. Tests try each escape route.

## Tracing

`bench/tracing.py` sends spans (`agent.run` → `gen_ai.chat` → `tool.run_sql` with `db.statement`) to any OpenTelemetry backend:

```
export OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4318   # e.g. a local SigNoz or Jaeger
make eval
```

Without a backend, spans are written to `runs/<run>/spans.jsonl`. In a trace backend you can sort failures by cause, for example finding every run where the first `run_sql` errored, or the questions where token use spiked.

## The site and the report

`site/index.html` is the project website. Every number on it is computed from the warehouse and saved runs when it's built, so it can't drift from the code.


`site/report.html` compares runs side by side:
- accuracy with confidence intervals
- cost per question and per *correct* answer
- p50 and p95 latency, tool calls, self-correction rate and prompt-cache hit rate
- accuracy by category and failure types
- a question-by-question grid that highlights what each change fixed or broke
- the SQL behind every failure

## Results

`make eval` runs both prompt variants on Claude. My estimate is a few dollars per 48-question run on Opus 5.5. The results will go here once that run is done; they aren't in yet.

## Layout

```
bench/data.py        warehouse generator + metric definitions
bench/questions.py   48 questions, gold SQL, expected status
bench/scorer.py      execution-based scoring
bench/agent.py       the agent loop, tools, prompt variants, cost
bench/evaluate.py    runs the test set in parallel, summary statistics
bench/tracing.py     OpenTelemetry (OTLP or JSONL)
bench/site.py        project website
bench/report.py      HTML run comparison report
bench/server.py      local web UI (web/index.html)
tests/               26 tests
```
