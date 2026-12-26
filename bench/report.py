"""Compare eval runs side by side: accuracy (with confidence intervals), cost,
latency, failure types, and which questions each change fixed or broke."""
from __future__ import annotations

import html
import json
from pathlib import Path

from .data import ROOT
from .evaluate import RUNS
from .questions import CATEGORIES
from .site import FONTS

CHART_JS = "https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.1/chart.umd.min.js"
CSS = """
:root{--bg:#F2F5F9;--card:#fff;--ink:#0F1A2E;--muted:#56617A;--line:#D3DAE5;--accent:#2F5BD3;--good:#18794E;--bad:#D92D20}
*{box-sizing:border-box}html,body{overflow-x:hidden}body{margin:0;color:var(--ink);font:15px/1.55 'Archivo',system-ui,sans-serif;
background-color:var(--bg);background-image:linear-gradient(#E2E8F0 1px,transparent 1px),linear-gradient(90deg,#E2E8F0 1px,transparent 1px);background-size:28px 28px}
main{max-width:1160px;margin:0 auto;padding:40px 24px 72px}
h1{font-weight:850;font-size:clamp(34px,5vw,56px);line-height:1;letter-spacing:-.03em;margin:0 0 10px;font-variation-settings:'wdth' 118}
h2{font-weight:800;font-size:22px;margin:0 0 10px;font-variation-settings:'wdth' 112}
.sub,.note{color:var(--muted)}.note{font-size:13.5px}.card{background:var(--card);border:1.5px solid var(--ink);border-radius:10px;padding:20px;margin-top:18px;min-width:0}
table{width:100%;border-collapse:collapse;font-size:14px}th,td{text-align:left;padding:8px 10px;border-bottom:1px solid var(--line);vertical-align:top}
th{color:var(--muted);font-weight:600;border-bottom:1.5px solid var(--ink)}td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}.scroll{overflow-x:auto}
.ok{color:var(--good);font-weight:700}.no{color:var(--bad);font-weight:700}.fix{background:color-mix(in srgb,var(--good) 12%,transparent)}
.reg{background:color-mix(in srgb,var(--bad) 12%,transparent)}code,pre{font:12.5px/1.5 'JetBrains Mono',ui-monospace,monospace}
pre{white-space:pre-wrap;background:#0F1A2E;color:#E6ECF5;border-radius:8px;padding:10px 12px;margin:6px 0}
.grid{display:grid;gap:18px;grid-template-columns:repeat(auto-fit,minmax(min(100%,460px),1fr))}.grid .card{margin-top:0}
.back{display:inline-block;margin-bottom:22px;font-weight:700;text-decoration:none;color:var(--ink)}
"""


def load(run_id: str) -> dict:
    d = RUNS / run_id
    return {"summary": json.loads((d / "summary.json").read_text()),
            "rows": [json.loads(l) for l in (d / "results.jsonl").read_text().splitlines() if l.strip()]}


def available() -> list[str]:
    return sorted(p.parent.name for p in RUNS.glob("*/summary.json"))


def render(run_ids: list[str] | None = None, out: Path | None = None) -> Path:
    run_ids = run_ids or available()
    runs = [load(r) for r in run_ids]
    out = out or ROOT / "site" / "report.html"
    out.parent.mkdir(exist_ok=True)

    head = "".join(
        f"<tr><td><b>{s['run_id']}</b><br><span class=note>{s['variant']} · {s['model']} · effort {s.get('effort', '-')}</span></td>"
        f"<td class=n><b>{s['accuracy']:.0%}</b><br><span class=note>{s['accuracy_ci95'][0]:.0%}–{s['accuracy_ci95'][1]:.0%}</span></td>"
        f"<td class=n>{s['correct']}/{s['n']}</td><td class=n>${s['cost_usd_per_question']:.4f}</td><td class=n>${s['cost_usd_per_correct']:.4f}</td>"
        f"<td class=n>{s['latency_p50_s']}s / {s['latency_p95_s']}s</td><td class=n>{s['avg_tool_calls']}</td>"
        f"<td class=n>{s['self_corrected']}/{s['runs_with_sql_errors']}</td><td class=n>{s['cache_read_share']:.0%}</td></tr>"
        for s in (r["summary"] for r in runs))

    cats = [c for c in CATEGORIES if any(c in r["summary"]["by_category"] for r in runs)]
    chart = {"type": "bar", "data": {"labels": cats, "datasets": [
        {"label": r["summary"]["run_id"], "data": [round(r["summary"]["by_category"].get(c, {}).get("accuracy", 0) * 100) for c in cats]}
        for r in runs]}, "options": {"scales": {"y": {"max": 100, "title": {"display": True, "text": "% correct"}}}}}

    outcomes = sorted({o for r in runs for o in r["summary"]["outcomes"]})
    out_rows = "".join(f"<tr><td>{o.replace('_', ' ')}</td>" + "".join(
        f"<td class=n>{r['summary']['outcomes'].get(o, 0)}</td>" for r in runs) + "</tr>" for o in outcomes)

    by_id = [{x["id"]: x for x in r["rows"]} for r in runs]
    ids = [x["id"] for x in runs[0]["rows"]] if runs else []
    matrix = []
    for qid in ids:
        cells, marks = [], [b.get(qid, {}).get("correct") for b in by_id]
        for b in by_id:
            x = b.get(qid)
            cells.append("<td>–</td>" if x is None else
                         f"<td title='{html.escape(x['detail'])}'>{'<span class=ok>✓</span>' if x['correct'] else '<span class=no>✗</span> <span class=note>' + x['outcome'].replace('_', ' ') + '</span>'}</td>")
        cls = ""
        if len(marks) >= 2 and None not in marks[-2:]:
            cls = " class=fix" if (not marks[-2] and marks[-1]) else (" class=reg" if (marks[-2] and not marks[-1]) else "")
        q = by_id[0][qid]
        matrix.append(f"<tr{cls}><td><b>{qid}</b></td><td>{html.escape(q['question'])}</td>{''.join(cells)}</tr>")

    last = runs[-1]["rows"] if runs else []
    fails = "".join(
        f"<div style='margin-bottom:14px'><b>{x['id']}</b> · {html.escape(x['question'])}<br><span class=note>{x['outcome'].replace('_', ' ')}: {html.escape(x['detail'])}</span>"
        f"{'<pre>' + html.escape((x['run'].get('answer') or {}).get('sql') or '') + '</pre>' if (x['run'].get('answer') or {}).get('sql') else ''}"
        f"<span class=note>{html.escape((x['run'].get('answer') or {}).get('answer_text') or '')}</span></div>"
        for x in last if not x["correct"]) or "<p class=note>No failures in this run.</p>"

    page = f"""<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>Run report · Analyst Agent Bench</title>{FONTS}<style>{CSS}</style></head><body><main>
<a class="back" href="index.html">Analyst Agent Bench</a>
<h1>Run report</h1>
<p class=sub>How often does an AI data analyst get the right number? 48 business questions over an 8-table SaaS warehouse, scored by executing the agent's SQL against gold answers.</p>
<div class=card><h2>Runs</h2><div class=scroll><table>
<tr><th>Run</th><th class=n>Accuracy (95% CI)</th><th class=n>Correct</th><th class=n>$/question</th><th class=n>$/correct</th><th class=n>Latency p50/p95</th><th class=n>Tool calls</th><th class=n>Self-corrected</th><th class=n>Cache hits</th></tr>
{head}</table></div><p class=note>Self-corrected = questions where a query failed and the agent still ended up correct. Cache hits = share of input tokens served from the prompt cache.</p></div>
<div class=grid style="margin-top:16px"><div class=card><h2>Accuracy by category</h2><canvas id=cat height=220></canvas></div>
<div class=card><h2>What went wrong</h2><div class=scroll><table><tr><th>Outcome</th>{''.join(f"<th class=n>{r['summary']['run_id']}</th>" for r in runs)}</tr>{out_rows}</table></div>
<p class=note>wrong result = valid SQL, wrong number · wrong status = answered when it should have asked or declined (or the reverse) · schema hallucination = used a table or column that doesn't exist.</p></div></div>
<div class=card><h2>Question by question</h2><p class=note>Green rows: fixed by the last run compared with the one before. Red rows: broken by it.</p>
<div class=scroll><table><tr><th>ID</th><th>Question</th>{''.join(f"<th>{r['summary']['run_id']}</th>" for r in runs)}</tr>{''.join(matrix)}</table></div></div>
<div class=card><h2>Failures in {runs[-1]['summary']['run_id'] if runs else '-'}</h2>{fails}</div>
</main><script src="{CHART_JS}"></script><script>
const cs=getComputedStyle(document.documentElement),c=v=>cs.getPropertyValue(v).trim();
Chart.defaults.color=c('--muted');Chart.defaults.borderColor=c('--line');
const cfg={json.dumps(chart)};const pal=['#9AA3B5','#2F5BD3','#18794E','#D92D20','#7A4CC2'];
cfg.data.datasets.forEach((d,i)=>{{d.backgroundColor=pal[i%pal.length]}});new Chart(document.getElementById('cat'),cfg);
</script></body></html>"""
    out.write_text(page)
    return out
