"""The analyst agent: Claude with tools over the warehouse.

A manual tool-use loop (not a black-box framework), so every model call and
tool call becomes an OpenTelemetry span and a step in the run record.
Two prompt variants are built in, to measure what the semantic layer is worth:

- "schema": tables and columns only
- "semantic": + the metric definitions tool and analyst rules
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import asdict, dataclass, field

from opentelemetry import trace

from .data import METRICS_DOC, connect

tracer = trace.get_tracer("analyst-agent-bench")

MODEL = os.environ.get("BENCH_MODEL", "claude-opus-5-5")
MAX_STEPS = 14
MAX_ROWS = 50
PRICES = {  # USD per million tokens: input, output, cache read
    "claude-opus-5-5": (4.0, 20.0, 0.20), "claude-sonnet-5-5": (2.0, 10.0, 0.10),
    "claude-haiku-5-5": (0.10, 0.50, 0.01), "claude-fable-5-2": (8.0, 40.0, 0.20),
}

BASE_SYSTEM = """You are a data analyst for Fieldnote, a B2B SaaS company. You answer business questions by querying its DuckDB warehouse.

Explore the tables before you query them. Every number you report must come from a query you ran. When you are done, call submit_answer exactly once:
- status "answered": include the final SQL whose result is the answer. Its result must contain the answer itself (not intermediate steps).
- status "needs_clarification": the question is ambiguous in a way that changes the answer; ask one short clarifying question.
- status "cannot_answer": the data does not contain what is needed; say what is missing."""

SEMANTIC_RULES = """

Before answering anything about revenue, MRR, customers, churn, activity or support, call get_metric_definitions and follow those definitions exactly; they override your intuition. Common traps: test accounts, unpaid or refunded invoices, currencies, failed logins, open tickets.
Ask for clarification only when a reasonable analyst could not pick one interpretation; answer directly when the metric definitions settle it. Say cannot_answer when the warehouse simply has no such data, including dates outside the data range or the future."""

SQL_TOOL = {"name": "run_sql", "description": f"Run one read-only DuckDB SELECT. Returns up to {MAX_ROWS} rows as JSON, or the error message.",
            "input_schema": {"type": "object", "properties": {"sql": {"type": "string"}}, "required": ["sql"], "additionalProperties": False}}
LIST_TOOL = {"name": "list_tables", "description": "List all tables with their columns and types.",
             "input_schema": {"type": "object", "properties": {}, "additionalProperties": False}}
METRICS_TOOL = {"name": "get_metric_definitions", "description": "The company's official metric definitions and data rules.",
                "input_schema": {"type": "object", "properties": {}, "additionalProperties": False}}
SUBMIT_TOOL = {"name": "submit_answer", "description": "Submit the final answer. Call once, at the end.", "strict": True,
               "input_schema": {"type": "object", "additionalProperties": False,
                                "required": ["status", "sql", "answer_text"],
                                "properties": {
                                    "status": {"type": "string", "enum": ["answered", "needs_clarification", "cannot_answer"]},
                                    "sql": {"type": "string", "description": "Final SQL whose result is the answer; empty unless answered."},
                                    "answer_text": {"type": "string", "description": "One or two sentences for a business user, or the clarifying question, or what data is missing."}}}}

VARIANTS = {
    "schema": {"system": BASE_SYSTEM, "tools": [LIST_TOOL, SQL_TOOL, SUBMIT_TOOL]},
    "semantic": {"system": BASE_SYSTEM + SEMANTIC_RULES, "tools": [LIST_TOOL, METRICS_TOOL, SQL_TOOL, SUBMIT_TOOL]},
}


@dataclass
class Step:
    kind: str  # llm | tool
    name: str
    ms: int
    detail: dict = field(default_factory=dict)


@dataclass
class Run:
    question: str
    variant: str
    model: str
    answer: dict | None = None
    steps: list[Step] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    sql_errors: int = 0
    seconds: float = 0.0
    stop: str = ""

    @property
    def cost_usd(self) -> float:
        pi, po, pc = PRICES.get(self.model, PRICES["claude-opus-5-5"])
        return round((self.input_tokens * pi + self.output_tokens * po + self.cache_read_tokens * pc) / 1e6, 5)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["cost_usd"] = self.cost_usd
        return d


class Warehouse:
    def __init__(self, con=None):
        self.con = con or connect()

    def list_tables(self) -> str:
        rows = self.con.execute("SELECT table_name, column_name, data_type FROM information_schema.columns ORDER BY table_name, ordinal_position").fetchall()
        out: dict[str, list] = {}
        for t, c, ty in rows:
            out.setdefault(t, []).append(f"{c} {ty}")
        return json.dumps(out)

    def run_sql(self, sql: str) -> str:
        s = sql.strip().rstrip(";")
        if ";" in s or not s.lower().startswith(("select", "with", "from")):
            raise ValueError("Only a single SELECT statement is allowed.")
        cur = self.con.execute(s)
        cols = [d[0] for d in cur.description]
        rows = cur.fetchmany(MAX_ROWS + 1)
        return json.dumps({"columns": cols, "rows": [list(r) for r in rows[:MAX_ROWS]],
                           "truncated": len(rows) > MAX_ROWS}, default=str)


def _usage(resp) -> tuple[int, int, int]:
    u = resp.usage
    return u.input_tokens, u.output_tokens, getattr(u, "cache_read_input_tokens", 0) or 0


def run(question: str, variant: str = "semantic", client=None, warehouse: Warehouse | None = None,
        model: str = MODEL, effort: str = "medium") -> Run:
    if client is None:
        import anthropic
        client = anthropic.Anthropic()
    wh = warehouse or Warehouse()
    cfg = VARIANTS[variant]
    system = [{"type": "text", "text": cfg["system"], "cache_control": {"type": "ephemeral"}}]
    r = Run(question=question, variant=variant, model=model)
    messages: list = [{"role": "user", "content": question}]
    t0 = time.time()
    with tracer.start_as_current_span("agent.run") as root:
        root.set_attributes({"question": question, "variant": variant, "gen_ai.request.model": model})
        for _ in range(MAX_STEPS):
            t = time.time()
            with tracer.start_as_current_span("gen_ai.chat") as span:
                resp = client.beta.messages.create(
                    model=model, max_tokens=16000, system=system, tools=cfg["tools"], messages=messages,
                    output_config={"effort": effort}, betas=["server-side-fallback-2026-07-01"], fallbacks="default")
                i, o, c = _usage(resp)
                span.set_attributes({"gen_ai.usage.input_tokens": i, "gen_ai.usage.output_tokens": o,
                                     "gen_ai.response.finish_reasons": [resp.stop_reason or ""]})
            r.input_tokens += i; r.output_tokens += o; r.cache_read_tokens += c
            r.steps.append(Step("llm", resp.stop_reason or "", int((time.time() - t) * 1000), {"in": i, "out": o}))
            messages.append({"role": "assistant", "content": resp.content})
            if resp.stop_reason == "refusal":
                r.stop = "refusal"
                break
            if resp.stop_reason == "pause_turn":
                continue
            calls = [b for b in resp.content if b.type == "tool_use"]
            if not calls:
                r.stop = "no_submit"  # ended without submit_answer
                break
            results, submitted = [], False
            for call in calls:
                t = time.time()
                args = dict(call.input)
                with tracer.start_as_current_span(f"tool.{call.name}") as span:
                    try:
                        if call.name == "submit_answer":
                            r.answer, submitted = args, True
                            out = "Submitted."
                        elif call.name == "run_sql":
                            span.set_attribute("db.statement", args.get("sql", ""))
                            out = wh.run_sql(args["sql"])
                        elif call.name == "list_tables":
                            out = wh.list_tables()
                        elif call.name == "get_metric_definitions" and variant == "semantic":
                            out = METRICS_DOC
                        else:
                            raise ValueError(f"Unknown tool {call.name}")
                        results.append({"type": "tool_result", "tool_use_id": call.id, "content": out})
                        err = None
                    except Exception as e:
                        err = str(e).splitlines()[0][:300]
                        span.set_status(trace.Status(trace.StatusCode.ERROR, err))
                        r.sql_errors += call.name == "run_sql"
                        results.append({"type": "tool_result", "tool_use_id": call.id, "content": f"Error: {err}", "is_error": True})
                r.steps.append(Step("tool", call.name, int((time.time() - t) * 1000),
                                    {k: v for k, v in {"sql": args.get("sql"), "error": err}.items() if v}))
            messages.append({"role": "user", "content": results})
            if submitted:
                r.stop = "submitted"
                break
        else:
            r.stop = "max_steps"
        r.seconds = round(time.time() - t0, 2)
        root.set_attributes({"status": (r.answer or {}).get("status", "none"), "stop": r.stop,
                             "cost_usd": r.cost_usd, "sql_errors": r.sql_errors})
    return r
