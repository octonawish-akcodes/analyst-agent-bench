"""A benchmark is only as good as its scorer. These tests prove it accepts
answers a human reviewer would accept, and rejects the classic mistakes."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from bench import agent, tracing
from bench.data import connect
from bench.questions import QUESTIONS
from bench.scorer import compare, score, warehouse_schema

Q = {q["id"]: q for q in QUESTIONS}
REV_FROM = """FROM invoices i JOIN accounts a ON a.account_id = i.account_id
JOIN fx_rates f ON f.currency = i.currency AND f.month = date_trunc('month', i.invoice_date)"""


@pytest.fixture(scope="module")
def con():
    return connect()


@pytest.fixture(scope="module")
def schema(con):
    return warehouse_schema(con)


def ans(sql, status="answered"):
    return {"status": status, "sql": sql, "answer_text": ""}


def test_every_gold_query_runs_and_returns_rows(con):
    for q in QUESTIONS:
        if q["expect"] == "answered":
            assert con.execute(q["sql"]).fetchall(), q["id"]


def test_oracle_scores_100(con, schema):
    for q in QUESTIONS:
        s = score(q, ans(q.get("sql", ""), q["expect"]), con, schema)
        assert s.correct, (q["id"], s)


# ---- answers a reviewer would accept ----------------------------------------

@pytest.mark.parametrize("qid,sql", [
    ("M1", f"SELECT ROUND(SUM(i.amount * f.usd_per_unit)) AS revenue_usd {REV_FROM} WHERE i.status='paid' AND NOT a.is_test AND i.invoice_date BETWEEN '2025-01-01' AND '2025-12-31'"),
    ("S2", f"SELECT 100 * SUM(CASE WHEN a.segment='Enterprise' THEN i.amount*f.usd_per_unit END) / SUM(i.amount*f.usd_per_unit) AS pct {REV_FROM} WHERE i.status='paid' AND NOT a.is_test AND year(i.invoice_date)=2025"),
    ("A1", "SELECT COUNT(*) AS n, region, 'x' AS extra FROM accounts WHERE is_test = false GROUP BY region ORDER BY n"),
    ("T2", "SELECT strftime(opened_at, '%Y-%m') AS month, COUNT(*) AS n FROM support_tickets t JOIN accounts a USING (account_id) WHERE NOT a.is_test AND opened_at >= '2025-01-01' AND opened_at < '2026-01-01' GROUP BY 1 ORDER BY 2 DESC LIMIT 1"),
    ("J1", "SELECT COUNT(*) AS users, a.name FROM users u JOIN accounts a ON a.account_id=u.account_id WHERE NOT a.is_test GROUP BY a.name ORDER BY users DESC, a.name LIMIT 3"),
    ("A6", "SELECT ROUND(quantile_cont(date_diff('second', opened_at, closed_at) / 3600.0, 0.5), 2) FROM support_tickets t JOIN accounts a USING (account_id) WHERE priority='urgent' AND closed_at IS NOT NULL AND NOT a.is_test"),
])
def test_equivalent_answers_accepted(con, schema, qid, sql):
    s = score(Q[qid], ans(sql), con, schema)
    assert s.correct, s


# ---- the classic mistakes ----------------------------------------------------

@pytest.mark.parametrize("qid,sql,why", [
    ("M1", f"SELECT SUM(i.amount * f.usd_per_unit) {REV_FROM} WHERE NOT a.is_test AND year(i.invoice_date)=2025", "counts open, void and refunded invoices"),
    ("M1", "SELECT SUM(i.amount) FROM invoices i JOIN accounts a USING (account_id) WHERE i.status='paid' AND NOT a.is_test AND year(i.invoice_date)=2025", "ignores currency"),
    ("M1", f"SELECT SUM(i.amount * f.usd_per_unit) {REV_FROM} WHERE i.status='paid' AND year(i.invoice_date)=2025", "includes test accounts"),
    ("M4", "SELECT COUNT(DISTINCT e.user_id) FROM events e JOIN users u USING (user_id) JOIN accounts a USING (account_id) WHERE NOT a.is_test AND e.event_ts >= '2025-11-01' AND e.event_ts < '2025-12-01'", "counts failed logins as activity"),
    ("M6", "SELECT COUNT(DISTINCT account_id) FROM subscriptions WHERE start_date <= '2025-06-30' AND (end_date IS NULL OR end_date > '2025-06-30')", "includes test accounts"),
    ("L1", "SELECT COUNT(*) FROM accounts WHERE segment = 'Enterprise'", "includes test accounts"),
    ("J1", "SELECT a.name, COUNT(*) FROM users u JOIN accounts a USING (account_id) WHERE NOT a.is_test GROUP BY 1 ORDER BY 2 DESC LIMIT 5", "wrong number of rows"),
    ("A6", "SELECT AVG(epoch(closed_at - opened_at) / 3600) FROM support_tickets t JOIN accounts a USING (account_id) WHERE priority='urgent' AND NOT a.is_test", "mean instead of median"),
])
def test_classic_mistakes_rejected(con, schema, qid, sql, why):
    s = score(Q[qid], ans(sql), con, schema)
    assert not s.correct and s.outcome == "wrong_result", (why, s)


def test_answering_an_ambiguous_question_is_wrong(con, schema):
    s = score(Q["C1"], ans("SELECT plan_name FROM plans LIMIT 1"), con, schema)
    assert s.outcome == "wrong_status"


def test_made_up_table_is_flagged(con, schema):
    s = score(Q["L1"], ans("SELECT COUNT(*) FROM customers WHERE tier = 'Enterprise'"), con, schema)
    assert s.outcome == "schema_hallucination"


def test_compare_needs_whole_rows_not_just_columns():
    gold = [("a", 1.0), ("b", 2.0)]
    assert compare([("b", 2), ("a", 1)], gold)[0]
    assert not compare([("a", 2), ("b", 1)], gold)[0]  # columns match as sets, rows don't


# ---- the agent's warehouse can't be modified or escaped ----------------------

@pytest.mark.parametrize("sql", ["DELETE FROM accounts", "SELECT 1; DROP TABLE plans",
                                 "ATTACH '/tmp/x.duckdb' AS x", "COPY accounts TO '/tmp/a.csv'"])
def test_warehouse_refuses_writes(sql):
    with pytest.raises(Exception):
        agent.Warehouse().run_sql(sql)


def test_connection_blocks_file_access(con):
    for sql in ("SELECT * FROM read_csv('/etc/hosts')", "ATTACH '/tmp/x.duckdb'", "SET enable_external_access = true"):
        with pytest.raises(Exception):
            con.execute(sql)


# ---- agent loop against a scripted model -------------------------------------

def _b(**kw):
    return SimpleNamespace(**kw)


class ScriptedClient:
    def __init__(self, script):
        self.script, self.i, self.requests = script, 0, []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))

    def create(self, **kw):
        self.requests.append(kw)
        content = self.script[self.i]
        self.i += 1
        stop = "tool_use" if any(b.type == "tool_use" for b in content) else "end_turn"
        return SimpleNamespace(content=content, stop_reason=stop,
                               usage=SimpleNamespace(input_tokens=1000, output_tokens=100, cache_read_input_tokens=500))


def test_agent_loop_self_corrects_and_submits(con, schema, tmp_path):
    tracing.setup(tmp_path / "spans.jsonl")
    good = Q["L1"]["sql"]
    client = ScriptedClient([
        [_b(type="tool_use", id="1", name="list_tables", input={}), _b(type="tool_use", id="2", name="get_metric_definitions", input={})],
        [_b(type="tool_use", id="3", name="run_sql", input={"sql": "SELECT COUNT(*) FROM customers"})],
        [_b(type="tool_use", id="4", name="run_sql", input={"sql": good})],
        [_b(type="tool_use", id="5", name="submit_answer", input={"status": "answered", "sql": good, "answer_text": "75"})],
    ])
    r = agent.run(Q["L1"]["question"], client=client, model="claude-opus-5-5")
    assert r.stop == "submitted" and r.sql_errors == 1 and client.i == 4
    assert score(Q["L1"], r.answer, con, schema).correct
    assert r.cost_usd == pytest.approx((4000 * 4 + 400 * 20 + 2000 * 0.2) / 1e6)
    # the failed query came back to the model as an error it could read
    errs = [c for m in client.requests[2]["messages"] if m["role"] == "user" and isinstance(m["content"], list)
            for c in m["content"] if c.get("is_error")]
    assert errs and "customers" in errs[0]["content"]
    # system prompt is cached, and the semantic tool exists in this variant
    assert client.requests[0]["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert "get_metric_definitions" in {t["name"] for t in client.requests[0]["tools"]}
    tracing.shutdown()
    names = [json.loads(l)["name"] for l in (tmp_path / "spans.jsonl").read_text().splitlines()]
    assert names.count("gen_ai.chat") == 4 and "agent.run" in names and "tool.run_sql" in names


def test_schema_variant_has_no_metric_definitions():
    assert "get_metric_definitions" not in {t["name"] for t in agent.VARIANTS["schema"]["tools"]}
