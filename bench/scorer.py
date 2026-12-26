"""Execution-based scoring.

The agent's final SQL is executed and its result compared with the gold
result, not the agent's prose. The comparison is lenient where a human
reviewer would be and strict where it matters:

- lenient: column names and order, extra columns, row order (unless the question
  asks for an order), rounding (0.5% relative), a ratio given as a percentage,
  a month written as '2025-10'
- strict: every gold column must be present, row counts must match, and every
  value must match
"""
from __future__ import annotations

import datetime as dt
import math
import re
from dataclasses import dataclass

import sqlglot
from sqlglot import exp

REL_TOL = 0.005


def _norm(v):
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return None
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, (int, float)):
        return float(v)
    if hasattr(v, "__float__") and not isinstance(v, (str, dt.date)):  # Decimal, numpy
        return float(v)
    if isinstance(v, dt.datetime):
        return v.date().isoformat() if v.time() == dt.time() else v.isoformat()
    if isinstance(v, dt.date):
        return v.isoformat()
    s = str(v).strip()
    if re.fullmatch(r"\d{4}-\d{2}", s):
        s += "-01"
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}[ T]00:00:00", s):
        s = s[:10]
    try:
        return float(s.replace(",", "")) if re.fullmatch(r"-?[\d,]*\.?\d+(e-?\d+)?", s) else s.lower()
    except ValueError:
        return s.lower()


def _eq(a, g, scale=1.0) -> bool:
    if a is None or g is None:
        return a is None and g is None
    if isinstance(a, float) and isinstance(g, float):
        g = g * scale
        return abs(a - g) <= max(1e-6, REL_TOL * abs(g))
    return a == g


def _col(rows, j):
    return [r[j] for r in rows]


def _cols_match(a_col, g_col, ordered: bool) -> float | None:
    """Return the scale (1 or 100) at which the columns match, else None."""
    for scale in (1.0, 100.0):
        if scale == 100.0 and not all(isinstance(g, float) and abs(g) <= 1.5 for g in g_col if g is not None):
            continue
        if ordered:
            if all(_eq(a, g, scale) for a, g in zip(a_col, g_col)):
                return scale
        else:
            key = lambda x: (x is None, str(type(x)), x if x is not None else 0)
            if all(_eq(a, g, scale) for a, g in zip(sorted(a_col, key=key), sorted(g_col, key=key))):
                return scale
    return None


def compare(agent_rows: list[tuple], gold_rows: list[tuple], ordered: bool = False) -> tuple[bool, str]:
    A = [tuple(_norm(v) for v in r) for r in agent_rows]
    G = [tuple(_norm(v) for v in r) for r in gold_rows]
    if len(A) != len(G):
        return False, f"row count {len(A)} vs expected {len(G)}"
    if not G:
        return True, "both empty"
    n_a, n_g = len(A[0]), len(G[0])
    # map each gold column to an agent column whose values match
    mapping, used = {}, set()
    for j in range(n_g):
        for k in range(n_a):
            if k in used:
                continue
            scale = _cols_match(_col(A, k), _col(G, j), ordered)
            if scale is not None:
                mapping[j] = (k, scale)
                used.add(k)
                break
        else:
            return False, f"no column matches expected column {j + 1} (e.g. {G[0][j]!r})"
    # then the rows must line up as whole tuples, not just column by column
    proj = [tuple(r[mapping[j][0]] for j in range(n_g)) for r in A]
    scales = [mapping[j][1] for j in range(n_g)]
    row_eq = lambda a, g: all(_eq(x, y, s) for x, y, s in zip(a, g, scales))
    if ordered:
        ok = all(row_eq(a, g) for a, g in zip(proj, G))
    else:
        left = list(proj)
        ok = True
        for g in G:
            hit = next((i for i, a in enumerate(left) if row_eq(a, g)), None)
            if hit is None:
                ok = False
                break
            left.pop(hit)
    return (True, "match") if ok else (False, "values match per column but not per row")


def referenced_schema(sql: str) -> tuple[set[str], set[str]]:
    """Tables and columns a query references (CTE names excluded)."""
    try:
        tree = sqlglot.parse_one(sql, read="duckdb")
    except Exception:
        return set(), set()
    ctes = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
    tables = {t.name.lower() for t in tree.find_all(exp.Table) if t.name and t.name.lower() not in ctes}
    aliases = {a.alias.lower() for a in tree.find_all(exp.Alias) if a.alias}
    cols = {c.name.lower() for c in tree.find_all(exp.Column) if c.name and c.name.lower() not in aliases}
    return tables, cols


@dataclass
class Score:
    correct: bool
    outcome: str  # correct | wrong_result | wrong_status | sql_error | no_answer | schema_hallucination
    detail: str


def score(question: dict, answer: dict, con, schema: dict[str, set[str]]) -> Score:
    """answer: {"status", "sql", "answer_text"} from the agent (or None)."""
    expect = question["expect"]
    if not answer or not answer.get("status"):
        return Score(False, "no_answer", "the agent never submitted an answer")
    status = answer["status"]
    if expect != "answered":
        ok = status == expect
        return Score(ok, "correct" if ok else "wrong_status", f"expected {expect}, got {status}")
    if status != "answered":
        return Score(False, "wrong_status", f"expected an answer, got {status}")
    sql = answer.get("sql") or ""
    tables, cols = referenced_schema(sql)
    known_cols = set().union(*schema.values())
    unknown = (tables - set(schema)) | {c for c in cols if c not in known_cols}
    try:
        agent_rows = con.execute(sql).fetchmany(1000)
    except Exception as e:
        if unknown:
            return Score(False, "schema_hallucination", f"unknown names {sorted(unknown)}")
        return Score(False, "sql_error", str(e).splitlines()[0][:200])
    gold_rows = con.execute(question["sql"]).fetchall()
    ok, why = compare(agent_rows, gold_rows, question.get("ordered", False))
    return Score(ok, "correct" if ok else "wrong_result", why)


def warehouse_schema(con) -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for t, c in con.execute("SELECT table_name, column_name FROM information_schema.columns").fetchall():
        out.setdefault(t.lower(), set()).add(c.lower())
    return out
