"""Run the test set against an agent, score every answer, save the run."""
from __future__ import annotations

import json
import math
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import agent as agent_mod
from . import tracing
from .data import ROOT, connect
from .questions import CATEGORIES, QUESTIONS
from .scorer import score, warehouse_schema

RUNS = ROOT / "runs"


def oracle(q: dict) -> agent_mod.Run:
    """Submits the gold answer. Must score 100%: it validates the harness."""
    r = agent_mod.Run(question=q["question"], variant="oracle", model="none", stop="submitted")
    r.answer = {"status": q["expect"], "sql": q.get("sql", ""), "answer_text": ""}
    return r


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return 0.0, 0.0
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return round(c - h, 3), round(c + h, 3)


def summarize(rows: list[dict]) -> dict:
    n = len(rows)
    k = sum(r["correct"] for r in rows)
    by_cat = {}
    for c in CATEGORIES:
        rs = [r for r in rows if r["category"] == c]
        if rs:
            by_cat[c] = {"n": len(rs), "correct": sum(r["correct"] for r in rs),
                         "accuracy": round(sum(r["correct"] for r in rs) / len(rs), 3)}
    outcomes: dict[str, int] = {}
    for r in rows:
        outcomes[r["outcome"]] = outcomes.get(r["outcome"], 0) + 1
    secs = sorted(r["run"]["seconds"] for r in rows)
    errored = [r for r in rows if r["run"]["sql_errors"] > 0]
    tin = sum(r["run"]["input_tokens"] for r in rows)
    tcache = sum(r["run"]["cache_read_tokens"] for r in rows)
    return {
        "n": n, "correct": k, "accuracy": round(k / n, 3), "accuracy_ci95": wilson(k, n),
        "by_category": by_cat, "outcomes": outcomes,
        "cost_usd_total": round(sum(r["run"]["cost_usd"] for r in rows), 4),
        "cost_usd_per_question": round(sum(r["run"]["cost_usd"] for r in rows) / n, 5),
        "cost_usd_per_correct": round(sum(r["run"]["cost_usd"] for r in rows) / max(1, k), 5),
        "latency_p50_s": secs[n // 2] if secs else 0, "latency_p95_s": secs[min(n - 1, int(n * 0.95))] if secs else 0,
        "avg_tool_calls": round(statistics.mean(sum(s["kind"] == "tool" for s in r["run"]["steps"]) for r in rows), 2),
        "runs_with_sql_errors": len(errored),
        "self_corrected": sum(r["correct"] for r in errored),
        "cache_read_share": round(tcache / max(1, tin + tcache), 3),
    }


def evaluate(variant: str = "semantic", model: str | None = None, effort: str = "medium",
             only: list[str] | None = None, workers: int = 4, label: str | None = None, log=print) -> Path:
    qs = [q for q in QUESTIONS if not only or q["id"] in only]
    run_id = label or f"{time.strftime('%Y%m%d-%H%M%S')}-{variant}"
    out = RUNS / run_id
    out.mkdir(parents=True, exist_ok=True)
    where = tracing.setup(out / "spans.jsonl")
    log(f"run {run_id}: {len(qs)} questions, variant={variant}, model={model or agent_mod.MODEL}, traces -> {where}")
    con = connect()
    schema = warehouse_schema(con)

    def one(q):
        if variant == "oracle":
            r = oracle(q)
        else:
            r = agent_mod.run(q["question"], variant=variant, model=model or agent_mod.MODEL, effort=effort,
                              warehouse=agent_mod.Warehouse(connect()))
        s = score(q, r.answer, connect(), schema)
        log(f"  {q['id']:<3} {'✓' if s.correct else '✗'} {s.outcome:<20} {s.detail[:70]}")
        return {"id": q["id"], "category": q["category"], "question": q["question"], "expect": q["expect"],
                "correct": s.correct, "outcome": s.outcome, "detail": s.detail, "run": r.to_dict()}

    with ThreadPoolExecutor(max_workers=1 if variant == "oracle" else workers) as ex:
        rows = list(ex.map(one, qs))
    tracing.shutdown()
    summary = summarize(rows) | {"run_id": run_id, "variant": variant, "model": model or agent_mod.MODEL if variant != "oracle" else "none",
                                 "effort": effort, "finished": time.strftime("%Y-%m-%d %H:%M")}
    (out / "results.jsonl").write_text("\n".join(json.dumps(r, default=str) for r in rows) + "\n")
    (out / "summary.json").write_text(json.dumps(summary, indent=2))
    log(f"accuracy {summary['correct']}/{summary['n']} = {summary['accuracy']:.0%} "
        f"(95% CI {summary['accuracy_ci95'][0]:.0%}-{summary['accuracy_ci95'][1]:.0%}) · "
        f"${summary['cost_usd_total']:.2f} total · p50 {summary['latency_p50_s']}s")
    return out
