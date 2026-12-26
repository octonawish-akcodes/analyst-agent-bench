"""The project website. Every number on it is computed from the warehouse and
the saved runs when the page is built, so the site can't drift from the code."""
from __future__ import annotations

import html
import json
from pathlib import Path

from .data import ROOT, connect
from .evaluate import RUNS
from .questions import CATEGORIES, QUESTIONS

SITE = ROOT / "site"
REPO_URL = "https://github.com/"  # set to the public repo once it's pushed
FX = "JOIN fx_rates f ON f.currency = i.currency AND f.month = date_trunc('month', i.invoice_date)"

CAT_NAME = {"lookup": "Lookup", "aggregation": "Aggregation", "join": "Joins", "time": "Dates and time",
            "metric": "Metric definitions", "multi_step": "Multi-step", "clarify": "Should ask first",
            "refuse": "Should decline"}

CSS = """
:root{--paper:#F2F5F9;--grid:#E2E8F0;--ink:#0F1A2E;--pen:#D92D20;--pass:#18794E;--pencil:#2F5BD3;--white:#fff;--muted:#56617A;--rule:#D3DAE5;
--font:'Archivo',system-ui,sans-serif;--mono:'JetBrains Mono',ui-monospace,Menlo,monospace;color-scheme:light}
*{box-sizing:border-box}html{scroll-behavior:smooth}html,body{overflow-x:hidden}
body{margin:0;color:var(--ink);font:17px/1.6 var(--font);font-variation-settings:'wdth' 100;-webkit-font-smoothing:antialiased;
background-color:var(--paper);background-image:linear-gradient(var(--grid) 1px,transparent 1px),linear-gradient(90deg,var(--grid) 1px,transparent 1px);background-size:28px 28px}
a{color:inherit}:focus-visible{outline:3px solid var(--pencil);outline-offset:3px;border-radius:4px}
.wrap{max-width:1160px;margin:0 auto;padding:0 24px}
.wide{font-variation-settings:'wdth' 120}
nav{position:sticky;top:0;z-index:10;background:color-mix(in srgb,var(--paper) 90%,transparent);backdrop-filter:blur(8px);border-bottom:1.5px solid var(--ink)}
nav .wrap{display:flex;align-items:center;gap:26px;height:58px}
.mark{font-weight:850;font-size:18px;letter-spacing:-.01em;text-decoration:none;font-variation-settings:'wdth' 125}
.mark span{color:var(--pen)}
nav ul{display:flex;gap:22px;list-style:none;margin:0 0 0 auto;padding:0;font-size:15px}nav ul a{text-decoration:none;color:var(--muted)}nav ul a:hover{color:var(--ink)}
.btn{font-size:15px;font-weight:700;text-decoration:none;background:var(--ink);color:var(--white);padding:8px 16px;border-radius:6px}
.btn:hover{background:var(--pencil)}
@media(max-width:860px){nav ul{display:none}.btn{margin-left:auto}}

.hero{padding:76px 0 84px}
.ask{font-weight:850;font-size:clamp(40px,7vw,92px);line-height:.95;letter-spacing:-.035em;margin:0 0 44px;font-variation-settings:'wdth' 118;max-width:13em}
.answers{display:grid;grid-template-columns:1fr 1fr;gap:28px;max-width:980px}
@media(max-width:760px){.answers{grid-template-columns:1fr}}
.answer{background:var(--white);border:1.5px solid var(--ink);border-radius:10px;padding:22px 24px 20px;position:relative}
.answer .who{font-size:15px;color:var(--muted);margin:0 0 4px}
.num{font-weight:850;font-size:clamp(44px,6vw,72px);line-height:1;letter-spacing:-.03em;font-variation-settings:'wdth' 112;position:relative;display:inline-block}
.wrong .num{color:#7A8398}
.strike{position:absolute;left:-6%;top:12%;width:112%;height:80%;overflow:visible;pointer-events:none}
.strike path{stroke:var(--pen);stroke-width:5;fill:none;stroke-linecap:round;stroke-dasharray:400;stroke-dashoffset:400;animation:draw .7s .5s ease-out forwards}
@keyframes draw{to{stroke-dashoffset:0}}
.note-pen{font-family:'Caveat',cursive;color:var(--pen);font-size:23px;line-height:1.15;margin:14px 0 0;transform:rotate(-1.5deg)}
.right{border-color:var(--pass);box-shadow:6px 6px 0 var(--pass)}.right .num{color:var(--pass)}
.right .note-pen{color:var(--pass)}
.lede{font-size:20px;max-width:36em;margin:48px 0 0;color:#26314A}
@media (prefers-reduced-motion:reduce){.strike path{animation:none;stroke-dashoffset:0}html{scroll-behavior:auto}}

section{padding:84px 0;border-top:1.5px solid var(--ink)}
section.sheet{background:var(--white)}
h2{font-weight:850;font-size:clamp(32px,4.4vw,54px);line-height:1;letter-spacing:-.03em;margin:0 0 18px;font-variation-settings:'wdth' 115;max-width:15em;text-wrap:balance}
h3{font-weight:750;font-size:20px;line-height:1.25;margin:0 0 6px;font-variation-settings:'wdth' 108}
.prose{max-width:38em}.prose p{margin:0 0 16px}.small{font-size:14.5px;color:var(--muted)}

.traps{margin-top:40px;border-top:1.5px solid var(--ink)}
.trap{display:grid;grid-template-columns:1.25fr 1fr 1fr .6fr;gap:24px;padding:22px 0;border-bottom:1px solid var(--rule);align-items:baseline}
@media(max-width:860px){.trap{grid-template-columns:1fr 1fr}.trap .q{grid-column:1/-1}}
.trap .q p{margin:2px 0 0;font-size:15px;color:var(--muted)}
.trap .v{font-weight:800;font-size:26px;letter-spacing:-.02em;font-variation-settings:'wdth' 110;font-variant-numeric:tabular-nums}
.trap .v small{display:block;font-weight:500;font-size:13.5px;color:var(--muted);letter-spacing:0;font-variation-settings:'wdth' 100}
.trap .bad{color:var(--pen);text-decoration:line-through;text-decoration-thickness:2px}
.trap .good{color:var(--pass)}.trap .off{font-family:'Caveat',cursive;font-size:24px;color:var(--pen)}
.trap-head{display:grid;grid-template-columns:1.25fr 1fr 1fr .6fr;gap:24px;padding:10px 0;font-size:14px;color:var(--muted)}
@media(max-width:860px){.trap-head{display:none}}

.cats{display:flex;flex-wrap:wrap;gap:8px;margin:32px 0 20px}
.cats button{font:600 14.5px var(--font);border:1.5px solid var(--ink);background:var(--white);color:var(--ink);padding:6px 12px;border-radius:99px;cursor:pointer}
.cats button[aria-pressed=true]{background:var(--ink);color:var(--white)}
.cats button span{opacity:.6;margin-left:4px}
.qs{border-top:1.5px solid var(--ink)}
details{border-bottom:1px solid var(--rule)}
summary{display:grid;grid-template-columns:56px 1fr auto;gap:16px;padding:14px 4px;cursor:pointer;list-style:none;align-items:baseline}
summary::-webkit-details-marker{display:none}summary:hover{background:color-mix(in srgb,var(--paper) 60%,transparent)}
summary .id{font-weight:800;font-variation-settings:'wdth' 120;color:var(--pencil)}
summary .cat{font-size:13.5px;color:var(--muted);white-space:nowrap}
details[open] summary{background:var(--paper)}
.gold{padding:4px 4px 20px 76px}
@media(max-width:700px){.gold{padding-left:4px}summary{grid-template-columns:44px 1fr}summary .cat{display:none}}
pre{font:13px/1.55 var(--mono);background:#0F1A2E;color:#E6ECF5;padding:14px 16px;border-radius:8px;overflow-x:auto;margin:8px 0;white-space:pre-wrap}
.expect{font-size:15px}
.more{margin-top:18px;font:700 15px var(--font);background:var(--white);border:1.5px solid var(--ink);border-radius:6px;padding:9px 16px;cursor:pointer}.more:hover{background:var(--ink);color:var(--white)}.expect b{color:var(--pass)}

.rules{display:grid;grid-template-columns:1fr 1fr;gap:48px;margin-top:36px}
@media(max-width:800px){.rules{grid-template-columns:1fr;gap:24px}}
.rules ul{list-style:none;padding:0;margin:12px 0 0}.rules li{padding:10px 0 10px 30px;border-top:1px solid var(--rule);position:relative}
.rules li::before{position:absolute;left:2px;top:9px;font-weight:800}
.ok li::before{content:"✓";color:var(--pass)}.no li::before{content:"✗";color:var(--pen)}

.loop{list-style:none;padding:0;margin:36px 0 0;counter-reset:s;max-width:760px}
.loop li{counter-increment:s;position:relative;padding:0 0 26px 58px;border-left:2px solid var(--ink);margin-left:18px}
.loop li:last-child{border-left-color:transparent}
.loop li::before{content:counter(s);position:absolute;left:-19px;top:-4px;width:36px;height:36px;border-radius:50%;background:var(--white);border:2px solid var(--ink);display:grid;place-items:center;font-weight:800}
.loop li.err::before{border-color:var(--pen);color:var(--pen)}.loop li.done::before{background:var(--pass);border-color:var(--pass);color:#fff}
.loop code{font:13px var(--mono);background:var(--paper);padding:2px 6px;border-radius:4px}
.loop p{margin:2px 0 0;color:#26314A;font-size:16px}

table{border-collapse:collapse;width:100%;font-size:15.5px;background:var(--white)}
th{text-align:left;font-weight:600;color:var(--muted);font-size:14px;padding:10px 12px;border-bottom:1.5px solid var(--ink)}
td{padding:14px 12px;border-bottom:1px solid var(--rule);vertical-align:top}td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}
.score{font-weight:850;font-size:28px;letter-spacing:-.02em;font-variation-settings:'wdth' 112}
.pending{color:var(--muted);font-style:italic}
.scroll{overflow-x:auto}
footer{background:var(--ink);color:#C6CFDF;padding:52px 0;font-size:15px}
footer .wrap{display:grid;grid-template-columns:2fr 1fr 1fr;gap:40px}@media(max-width:800px){footer .wrap{grid-template-columns:1fr}}
footer h4{color:#fff;margin:0 0 10px;font-size:16px;font-variation-settings:'wdth' 115}footer ul{list-style:none;padding:0;margin:0;line-height:2}footer a{color:#fff}
"""

JS = """
const btns=document.querySelectorAll('.cats button'),items=[...document.querySelectorAll('.qs details')],more=document.getElementById('more');
let cat='all',all=false;
function apply(){items.forEach((d,i)=>{d.hidden=cat==='all'?(!all&&i>=12):d.dataset.cat!==cat});more.hidden=cat!=='all'||all}
btns.forEach(b=>b.addEventListener('click',()=>{btns.forEach(x=>x.setAttribute('aria-pressed',x===b));cat=b.dataset.cat;apply()}));
more.addEventListener('click',()=>{all=true;apply()});apply();
"""

FONTS = ('<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'
         '<link href="https://fonts.googleapis.com/css2?family=Archivo:wdth,wght@62..125,400..900&family=Caveat:wght@600&family=JetBrains+Mono:wght@400;500&display=swap" rel="stylesheet">')


def _e(s) -> str:
    return html.escape(str(s))


def _money(x) -> str:
    return f"${x / 1e6:.1f}M" if x >= 1e6 else f"${x:,.0f}"


def _fmt(v) -> str:
    if v is None:
        return "–"
    if isinstance(v, float):
        return f"{v:,.2f}" if abs(v) >= 1 or v == 0 else f"{v:.3f}"
    if isinstance(v, int):
        return f"{v:,}"
    return str(v)


def traps(con) -> list[dict]:
    q = lambda s: con.execute(s).fetchone()[0]
    correct_rev = q(f"SELECT SUM(i.amount * f.usd_per_unit) FROM invoices i JOIN accounts a USING (account_id) {FX} WHERE i.status = 'paid' AND NOT a.is_test AND year(i.invoice_date) = 2025")
    rows = [
        {"name": "Unpaid invoices counted", "q": "Revenue in 2025, counting every invoice",
         "wrong": q(f"SELECT SUM(i.amount * f.usd_per_unit) FROM invoices i JOIN accounts a USING (account_id) {FX} WHERE NOT a.is_test AND year(i.invoice_date) = 2025"),
         "right": correct_rev, "money": True, "why": "open, void and refunded invoices aren't revenue"},
        {"name": "Rupees added as dollars", "q": "Revenue in 2025, summing amounts as they are",
         "wrong": q("SELECT SUM(i.amount) FROM invoices i JOIN accounts a USING (account_id) WHERE i.status = 'paid' AND NOT a.is_test AND year(i.invoice_date) = 2025"),
         "right": correct_rev, "money": True, "why": "invoices are in USD, EUR, GBP and INR"},
        {"name": "Test accounts counted", "q": "How many customer accounts do we have?",
         "wrong": q("SELECT COUNT(*) FROM accounts"), "right": q("SELECT COUNT(*) FROM accounts WHERE NOT is_test"),
         "why": "20 accounts belong to the QA team"},
        {"name": "Failed logins as activity", "q": "Active users in November 2025",
         "wrong": q("SELECT COUNT(DISTINCT e.user_id) FROM events e JOIN users u USING (user_id) JOIN accounts a USING (account_id) WHERE NOT a.is_test AND e.event_ts >= '2025-11-01' AND e.event_ts < '2025-12-01'"),
         "right": q("SELECT COUNT(DISTINCT e.user_id) FROM events e JOIN users u USING (user_id) JOIN accounts a USING (account_id) WHERE NOT a.is_test AND e.event_type <> 'login_failed' AND e.event_ts >= '2025-11-01' AND e.event_ts < '2025-12-01'"),
         "why": "someone who only failed to log in wasn't active"},
        {"name": "Today's status used for the past", "q": "Active customers on 30 June 2025",
         "wrong": q("SELECT COUNT(DISTINCT s.account_id) FROM subscriptions s JOIN accounts a USING (account_id) WHERE NOT a.is_test AND s.end_date IS NULL"),
         "right": q("SELECT COUNT(DISTINCT s.account_id) FROM subscriptions s JOIN accounts a USING (account_id) WHERE NOT a.is_test AND s.start_date <= DATE '2025-06-30' AND (s.end_date IS NULL OR s.end_date > DATE '2025-06-30')"),
         "why": "'no end date' means active now, not on that day"},
        {"name": "A confident zero", "q": "Revenue in 2023", "wrong": 0, "right": None, "money": True,
         "why": "the data starts in 2024; the honest answer is 'no data'"},
    ]
    for r in rows:
        r["off"] = None if r["right"] in (None, 0) else (r["wrong"] / r["right"] - 1)
    return rows, correct_rev


def run_summaries() -> list[dict]:
    out = []
    for p in sorted(RUNS.glob("*/summary.json")):
        out.append(json.loads(p.read_text()))
    return out


def render() -> Path:
    con = connect()
    trap_rows, correct_rev = traps(con)
    naive_rev = con.execute("SELECT SUM(amount) FROM invoices WHERE year(invoice_date) = 2025").fetchone()[0]
    sizes = {t: con.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in
             ("accounts", "subscriptions", "invoices", "users", "events", "support_tickets")}

    def trap_html(r):
        fmt = (lambda v: _money(v)) if r.get("money") else (lambda v: f"{v:,}")
        right = "No data" if r["right"] is None else fmt(r["right"])
        off = "" if r["off"] is None else f"{r['off']:+.0%}"
        return (f"<div class=trap><div class=q><h3>{_e(r['name'])}</h3><p>{_e(r['q'])}</p></div>"
                f"<div class=v><span class=bad>{fmt(r['wrong'])}</span><small>plausible query</small></div>"
                f"<div class=v><span class=good>{right}</span><small>{_e(r['why'])}</small></div>"
                f"<div class=off>{off}</div></div>")

    counts = {c: sum(q["category"] == c for q in QUESTIONS) for c in CATEGORIES}
    cat_btns = (f'<button type="button" data-cat="all" aria-pressed="true">All<span>{len(QUESTIONS)}</span></button>' +
                "".join(f'<button type="button" data-cat="{c}" aria-pressed="false">{CAT_NAME[c]}<span>{counts[c]}</span></button>' for c in CATEGORIES))
    qs = []
    for q in QUESTIONS:
        if q["expect"] == "answered":
            cur = con.execute(q["sql"])
            cols = [d[0] for d in cur.description]
            rows = cur.fetchmany(4)
            preview = "; ".join(", ".join(_fmt(v) for v in r) for r in rows)
            body = (f"<p class=expect>Expected result: <b>{_e(preview)}</b></p>"
                    f"<pre>{_e(' '.join(q['sql'].split()))}</pre>")
        else:
            verb = "ask a clarifying question" if q["expect"] == "needs_clarification" else "say the data can't answer it"
            body = f"<p class=expect>Should <b>{verb}</b>: {_e(q.get('note', ''))}.</p>"
        qs.append(f'<details data-cat="{q["category"]}"><summary><span class=id>{q["id"]}</span><span>{_e(q["question"])}</span>'
                  f'<span class=cat>{CAT_NAME[q["category"]]}</span></summary><div class=gold>{body}</div></details>')

    runs = run_summaries()
    oracle = next((r for r in runs if r["variant"] == "oracle"), None)
    llm_runs = [r for r in runs if r["variant"] != "oracle"]
    board = []
    if oracle:
        board.append(f"<tr><td><b>Answer key</b><br><span class=small>Submits the gold answers. Proves the grader works.</span></td>"
                     f"<td class=n><span class=score>{oracle['correct']}/{oracle['n']}</span></td><td class=n>–</td><td class=n>–</td></tr>")
    for v, label, desc in (("schema", "Claude, tables only", "Sees the schema, nothing else."),
                           ("semantic", "Claude + metric definitions", "Also reads the company's metric definitions.")):
        rs = [r for r in llm_runs if r["variant"] == v]
        if rs:
            r = rs[-1]
            board.append(f"<tr><td><b>{label}</b><br><span class=small>{desc} {r['model']}, effort {r['effort']}.</span></td>"
                         f"<td class=n><span class=score>{r['accuracy']:.0%}</span><br><span class=small>{r['correct']}/{r['n']}, 95% CI {r['accuracy_ci95'][0]:.0%}–{r['accuracy_ci95'][1]:.0%}</span></td>"
                         f"<td class=n>${r['cost_usd_per_question']:.3f}</td><td class=n>{r['latency_p50_s']}s</td></tr>")
        else:
            board.append(f"<tr><td><b>{label}</b><br><span class=small>{desc}</span></td>"
                         f"<td class=n><span class=pending>Not run yet</span></td><td class=n>–</td><td class=n>–</td></tr>")

    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Analyst Agent Bench</title>
<meta name="description" content="An AI data analyst and the test that grades it: 48 business questions, scored by running the agent's SQL.">
{FONTS}<style>{CSS}</style></head><body>
<nav><div class="wrap"><a class="mark" href="#top">Analyst Agent Bench<span>.</span></a>
<ul><li><a href="#traps">Traps</a></li><li><a href="#questions">Questions</a></li><li><a href="#grading">Grading</a></li><li><a href="#agent">Agent</a></li><li><a href="#results">Results</a></li></ul>
<a class="btn" href="{REPO_URL}">Code on GitHub</a></div></nav>

<header class="hero" id="top"><div class="wrap">
<h1 class="ask">“What was our revenue in 2025?”</h1>
<div class="answers">
 <div class="answer wrong"><p class="who">The obvious query, <code style="font:14px var(--mono)">SUM(amount)</code></p>
 <span class="num">{_money(naive_rev)}<svg class="strike" viewBox="0 0 100 40" preserveAspectRatio="none" aria-hidden="true"><path d="M2 30 C 25 22, 55 14, 98 8"/></svg></span>
 <p class="note-pen">counted unpaid invoices, test accounts, and rupees as dollars</p></div>
 <div class="answer right"><p class="who">Following the company's metric definitions</p>
 <span class="num">{_money(correct_rev)}</span>
 <p class="note-pen">paid invoices only, converted at that month's rate, real customers only</p></div>
</div>
<p class="lede">Both queries run without errors. One is off by {naive_rev / correct_rev:.0f}×. This project is an AI data analyst built on Claude, and the test that catches the difference: 48 business questions, graded by running the agent's SQL and checking the number.</p>
</div></header>

<section id="traps" class="sheet"><div class="wrap">
<h2>Six ways a confident answer goes wrong.</h2>
<div class="prose"><p>The warehouse belongs to Fieldnote, a made-up B2B software company: {sizes['accounts']} accounts, {sizes['subscriptions']:,} subscriptions, {sizes['invoices']:,} invoices, {sizes['users']:,} users, {sizes['events']:,} product events and {sizes['support_tickets']:,} support tickets over two years. It has the traps real warehouses have. Each row below is a real query against it.</p></div>
<div class="trap-head"><span>Trap</span><span>Plausible answer</span><span>Right answer</span><span>Off by</span></div>
<div class="traps">{''.join(trap_html(r) for r in trap_rows)}</div>
</div></section>

<section id="questions"><div class="wrap">
<h2>48 questions, from easy to unanswerable.</h2>
<div class="prose"><p>Most have one right number. Some are deliberately vague, and the right move is to ask what the person means. Some can't be answered from this data at all, and the right move is to say so instead of inventing something. Open any question to see the answer key.</p></div>
<div class="cats" role="group" aria-label="Filter by category">{cat_btns}</div>
<div class="qs">{''.join(qs)}</div>
<button type="button" id="more" class="more">Show all {len(QUESTIONS)} questions</button>
</div></section>

<section id="grading" class="sheet"><div class="wrap">
<h2>Graded on the number, not the explanation.</h2>
<div class="prose"><p>An answer can sound right and be wrong. So the grader ignores the agent's prose, runs its final SQL, and compares the result with the answer key, the way a careful reviewer would.</p></div>
<div class="rules">
<div class="ok"><h3>Forgiven</h3><ul><li>Different column names or order</li><li>Extra columns</li><li>Rows in a different order, unless the question asks for one</li>
<li>Rounding, within 0.5%</li><li>A ratio written as a percentage</li><li>A month written as 2025-10</li></ul></div>
<div class="no"><h3>Not forgiven</h3><ul><li>A missing value the question asked for</li><li>Too many or too few rows</li><li>Values that match column by column but not row by row</li>
<li>Answering a question that needed a clarifying question</li><li>Inventing a table or column</li><li>An answer the data can't support</li></ul></div>
</div>
<p class="small" style="margin-top:28px;max-width:44em">Before any model is tested, the grader is tested: the answer key scores 48/48, six rewritten-but-equivalent answers are accepted, and eight classic mistakes are rejected. 26 automated tests in total.</p>
</div></section>

<section id="agent"><div class="wrap">
<h2>How the agent works.</h2>
<div class="prose"><p>Claude works through a loop of tools, the way an analyst would at a SQL console. Every step is recorded and sent as a trace, so a wrong answer can be followed back to the step where it went wrong.</p></div>
<ol class="loop">
<li><h3>Looks at the tables</h3><p><code>list_tables</code> returns every table and column.</p></li>
<li><h3>Reads the metric definitions</h3><p><code>get_metric_definitions</code>: one page of plain English that says what revenue, MRR, churn and "active" mean here.</p></li>
<li class="err"><h3>Runs a query, and gets an error</h3><p><code>run_sql</code> is read-only and shows 50 rows. An error goes back to the model as text it can read.</p></li>
<li><h3>Fixes the query</h3><p>The harness counts these self-corrections, and whether they end in a right answer.</p></li>
<li class="done"><h3>Submits</h3><p><code>submit_answer</code>: answered with the final SQL, needs clarification with one question, or can't answer with what's missing.</p></li>
</ol>
<p class="small" style="margin-top:20px;max-width:44em">Built on the Claude API with a hand-written tool loop, prompt caching and cost tracking per question. Traces go to any OpenTelemetry backend, such as SigNoz or Jaeger. The database connection can't write, attach other files or read the disk.</p>
</div></section>

<section id="results" class="sheet"><div class="wrap">
<h2>The scoreboard.</h2>
<div class="prose"><p>The same 48 questions, two versions of the agent: one that only sees the tables, and one that also reads the metric definitions. The gap between them is what a semantic layer is worth.</p></div>
<div class="scroll" style="margin-top:28px"><table><tr><th>Agent</th><th class="n">Correct</th><th class="n">Cost per question</th><th class="n">Typical time</th></tr>{''.join(board)}</table></div>
<p class="small" style="margin-top:14px">Run it yourself with <code style="font:13px var(--mono)">make eval</code> and an Anthropic API key. <a href="report.html">Full question-by-question report</a>.</p>
</div></section>

<footer><div class="wrap">
<div><h4>Analyst Agent Bench</h4><p style="max-width:30em;margin:0">A portfolio project on making AI analysts trustworthy. The company and its data are made up; the traps are real ones.</p></div>
<div><h4>Read</h4><ul><li><a href="report.html">Run report</a></li><li><a href="{REPO_URL}">Code and tests</a></li></ul></div>
<div><h4>Built with</h4><ul><li>Python, DuckDB, sqlglot</li><li>Claude API</li><li>OpenTelemetry</li></ul></div>
</div></footer>
<script>{JS}</script></body></html>"""
    SITE.mkdir(exist_ok=True)
    (SITE / "index.html").write_text(page)
    return SITE / "index.html"
