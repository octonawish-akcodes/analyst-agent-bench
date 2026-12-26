"""The test set: 48 questions a business user would ask, in 8 categories.

Answerable questions carry a gold SQL query written against the metric
definitions; the agent's SQL is executed and its result compared with the gold
result. Ambiguous questions must get a clarifying question back, and
unanswerable ones an honest "the data can't answer this".
"""
from __future__ import annotations

NOT_TEST = "NOT a.is_test"
REV = """FROM invoices i
JOIN accounts a ON a.account_id = i.account_id
JOIN fx_rates f ON f.currency = i.currency AND f.month = date_trunc('month', i.invoice_date)
WHERE i.status = 'paid' AND NOT a.is_test"""


def _active_on(d: str) -> str:
    return f"s.start_date <= DATE '{d}' AND (s.end_date IS NULL OR s.end_date > DATE '{d}')"


QUESTIONS: list[dict] = [
    # ---------------- lookup ----------------
    {"id": "L1", "category": "lookup", "question": "How many Enterprise-segment customer accounts do we have?",
     "sql": "SELECT COUNT(*) FROM accounts a WHERE segment = 'Enterprise' AND NOT a.is_test"},
    {"id": "L2", "category": "lookup", "question": "What is the monthly per-seat price of the Business plan?",
     "sql": "SELECT monthly_price_usd FROM plans WHERE plan_name = 'Business'"},
    {"id": "L3", "category": "lookup", "question": "How many test accounts are in the system?",
     "sql": "SELECT COUNT(*) FROM accounts WHERE is_test"},
    {"id": "L4", "category": "lookup", "question": "How many users have the admin role?",
     "sql": f"SELECT COUNT(*) FROM users u JOIN accounts a USING (account_id) WHERE u.role = 'admin' AND {NOT_TEST}"},
    {"id": "L5", "category": "lookup", "question": "Which industry has the most customer accounts?",
     "sql": f"SELECT industry FROM accounts a WHERE {NOT_TEST} GROUP BY 1 ORDER BY COUNT(*) DESC LIMIT 1"},
    {"id": "L6", "category": "lookup", "question": "How many support tickets are still open?",
     "sql": f"SELECT COUNT(*) FROM support_tickets t JOIN accounts a USING (account_id) WHERE t.closed_at IS NULL AND {NOT_TEST}"},

    # ---------------- aggregation ----------------
    {"id": "A1", "category": "aggregation", "question": "How many customer accounts are there in each region?",
     "sql": f"SELECT region, COUNT(*) FROM accounts a WHERE {NOT_TEST} GROUP BY 1"},
    {"id": "A2", "category": "aggregation", "question": "What is the average number of seats per subscription for each plan?",
     "sql": f"SELECT p.plan_name, AVG(s.seats) FROM subscriptions s JOIN plans p USING (plan_id) JOIN accounts a USING (account_id) WHERE {NOT_TEST} GROUP BY 1"},
    {"id": "A3", "category": "aggregation", "question": "How many support tickets were opened at each priority level?",
     "sql": f"SELECT t.priority, COUNT(*) FROM support_tickets t JOIN accounts a USING (account_id) WHERE {NOT_TEST} GROUP BY 1"},
    {"id": "A4", "category": "aggregation", "question": "What is the average CSAT score across all rated tickets?",
     "sql": f"SELECT AVG(t.csat) FROM support_tickets t JOIN accounts a USING (account_id) WHERE t.csat IS NOT NULL AND {NOT_TEST}"},
    {"id": "A5", "category": "aggregation", "question": "How many invoices are there in each status?",
     "sql": f"SELECT i.status, COUNT(*) FROM invoices i JOIN accounts a USING (account_id) WHERE {NOT_TEST} GROUP BY 1"},
    {"id": "A6", "category": "aggregation", "question": "What is the median resolution time, in hours, for urgent tickets?",
     "sql": f"SELECT MEDIAN(epoch(t.closed_at - t.opened_at) / 3600.0) FROM support_tickets t JOIN accounts a USING (account_id) WHERE t.priority = 'urgent' AND t.closed_at IS NOT NULL AND {NOT_TEST}"},

    # ---------------- join ----------------
    {"id": "J1", "category": "join", "question": "Which 3 customer accounts have the most users? Give the account name and user count.",
     "sql": f"SELECT a.name, COUNT(*) AS users FROM users u JOIN accounts a USING (account_id) WHERE {NOT_TEST} GROUP BY 1 ORDER BY 2 DESC LIMIT 3"},
    {"id": "J2", "category": "join", "question": "How many support tickets did Enterprise-segment accounts open in 2025?",
     "sql": f"SELECT COUNT(*) FROM support_tickets t JOIN accounts a USING (account_id) WHERE a.segment = 'Enterprise' AND {NOT_TEST} AND t.opened_at >= TIMESTAMP '2025-01-01' AND t.opened_at < TIMESTAMP '2026-01-01'"},
    {"id": "J3", "category": "join", "question": "How many seats are on subscriptions active on 2025-12-31, broken down by plan?",
     "sql": f"SELECT p.plan_name, SUM(s.seats) FROM subscriptions s JOIN plans p USING (plan_id) JOIN accounts a USING (account_id) WHERE {NOT_TEST} AND {_active_on('2025-12-31')} GROUP BY 1"},
    {"id": "J4", "category": "join", "question": "How many users does each industry have?",
     "sql": f"SELECT a.industry, COUNT(*) FROM users u JOIN accounts a USING (account_id) WHERE {NOT_TEST} GROUP BY 1"},
    {"id": "J5", "category": "join", "question": "What is the average CSAT for each account segment?",
     "sql": f"SELECT a.segment, AVG(t.csat) FROM support_tickets t JOIN accounts a USING (account_id) WHERE t.csat IS NOT NULL AND {NOT_TEST} GROUP BY 1"},
    {"id": "J6", "category": "join", "question": "How many distinct customer accounts have filed at least one billing ticket?",
     "sql": f"SELECT COUNT(DISTINCT t.account_id) FROM support_tickets t JOIN accounts a USING (account_id) WHERE t.category = 'billing' AND {NOT_TEST}"},

    # ---------------- time ----------------
    {"id": "T1", "category": "time", "question": "How many new customer accounts were created in each quarter of 2025? Return the quarter number (1-4) and the count.",
     "sql": f"SELECT quarter(created_at), COUNT(*) FROM accounts a WHERE {NOT_TEST} AND year(created_at) = 2025 GROUP BY 1"},
    {"id": "T2", "category": "time", "question": "Which month of 2025 had the most support tickets opened?",
     "sql": f"SELECT date_trunc('month', t.opened_at)::DATE FROM support_tickets t JOIN accounts a USING (account_id) WHERE {NOT_TEST} AND year(t.opened_at) = 2025 GROUP BY 1 ORDER BY COUNT(*) DESC LIMIT 1"},
    {"id": "T3", "category": "time", "question": "How many product events happened on weekends (Saturday or Sunday) in November 2025?",
     "sql": f"SELECT COUNT(*) FROM events e JOIN users u USING (user_id) JOIN accounts a USING (account_id) WHERE {NOT_TEST} AND e.event_ts >= TIMESTAMP '2025-11-01' AND e.event_ts < TIMESTAMP '2025-12-01' AND dayofweek(e.event_ts) IN (0, 6)"},
    {"id": "T4", "category": "time", "question": "In 2025, which hour of the day (0-23) had the most report-creation events?",
     "sql": f"SELECT hour(e.event_ts) FROM events e JOIN users u USING (user_id) JOIN accounts a USING (account_id) WHERE {NOT_TEST} AND e.event_type = 'create_report' AND year(e.event_ts) = 2025 GROUP BY 1 ORDER BY COUNT(*) DESC LIMIT 1"},
    {"id": "T5", "category": "time", "question": "How many subscriptions started in the first half of 2024?",
     "sql": f"SELECT COUNT(*) FROM subscriptions s JOIN accounts a USING (account_id) WHERE {NOT_TEST} AND s.start_date >= DATE '2024-01-01' AND s.start_date < DATE '2024-07-01'"},
    {"id": "T6", "category": "time", "question": "How many users were created in each month of Q4 2025?",
     "sql": f"SELECT date_trunc('month', u.created_at)::DATE, COUNT(*) FROM users u JOIN accounts a USING (account_id) WHERE {NOT_TEST} AND u.created_at >= DATE '2025-10-01' AND u.created_at < DATE '2026-01-01' GROUP BY 1"},

    # ---------------- metric definitions (the traps) ----------------
    {"id": "M1", "category": "metric", "question": "What was our total revenue in USD in 2025?",
     "sql": f"SELECT SUM(i.amount * f.usd_per_unit) {REV} AND year(i.invoice_date) = 2025"},
    {"id": "M2", "category": "metric", "question": "What was revenue in USD by region in 2024?",
     "sql": f"SELECT a.region, SUM(i.amount * f.usd_per_unit) {REV} AND year(i.invoice_date) = 2024 GROUP BY 1"},
    {"id": "M3", "category": "metric", "question": "What was MRR at the end of December 2025?",
     "sql": f"SELECT SUM(s.seats * p.monthly_price_usd) FROM subscriptions s JOIN plans p USING (plan_id) JOIN accounts a USING (account_id) WHERE {NOT_TEST} AND {_active_on('2025-12-31')}"},
    {"id": "M4", "category": "metric", "question": "How many active users did we have in November 2025?",
     "sql": f"SELECT COUNT(DISTINCT e.user_id) FROM events e JOIN users u USING (user_id) JOIN accounts a USING (account_id) WHERE {NOT_TEST} AND e.event_type <> 'login_failed' AND e.event_ts >= TIMESTAMP '2025-11-01' AND e.event_ts < TIMESTAMP '2025-12-01'"},
    {"id": "M5", "category": "metric", "question": "How many accounts churned in March 2025?",
     "sql": f"""WITH act AS (SELECT DISTINCT s.account_id, d.d FROM subscriptions s JOIN accounts a USING (account_id),
                (VALUES (DATE '2025-02-28'), (DATE '2025-03-31')) d(d)
                WHERE {NOT_TEST} AND s.start_date <= d.d AND (s.end_date IS NULL OR s.end_date > d.d))
              SELECT COUNT(*) FROM (SELECT account_id FROM act WHERE d = DATE '2025-02-28'
                                    EXCEPT SELECT account_id FROM act WHERE d = DATE '2025-03-31')"""},
    {"id": "M6", "category": "metric", "question": "How many active customers did we have on 2025-06-30?",
     "sql": f"SELECT COUNT(DISTINCT s.account_id) FROM subscriptions s JOIN accounts a USING (account_id) WHERE {NOT_TEST} AND {_active_on('2025-06-30')}"},

    # ---------------- multi-step ----------------
    {"id": "S1", "category": "multi_step", "question": "Which region grew revenue the fastest from 2024 to 2025? Give the region and its growth rate.",
     "sql": f"""WITH r AS (SELECT a.region, SUM(i.amount * f.usd_per_unit) FILTER (WHERE year(i.invoice_date) = 2024) AS y24,
                                  SUM(i.amount * f.usd_per_unit) FILTER (WHERE year(i.invoice_date) = 2025) AS y25 {REV} GROUP BY 1)
              SELECT region, y25 / y24 - 1 FROM r ORDER BY 2 DESC LIMIT 1"""},
    {"id": "S2", "category": "multi_step", "question": "What share of 2025 revenue came from Enterprise-segment accounts?",
     "sql": f"SELECT SUM(i.amount * f.usd_per_unit) FILTER (WHERE a.segment = 'Enterprise') / SUM(i.amount * f.usd_per_unit) {REV} AND year(i.invoice_date) = 2025"},
    {"id": "S3", "category": "multi_step", "question": "By how many USD did MRR change from the end of November 2025 to the end of December 2025?",
     "sql": f"""SELECT SUM(s.seats * p.monthly_price_usd) FILTER (WHERE {_active_on('2025-12-31')})
                     - SUM(s.seats * p.monthly_price_usd) FILTER (WHERE {_active_on('2025-11-30')})
              FROM subscriptions s JOIN plans p USING (plan_id) JOIN accounts a USING (account_id) WHERE {NOT_TEST}"""},
    {"id": "S4", "category": "multi_step", "question": "Which 3 industries had the highest 2025 revenue per active customer, counting customers active on 2025-12-31? Highest first, with the value.",
     "sql": f"""WITH rev AS (SELECT a.industry, SUM(i.amount * f.usd_per_unit) AS rev {REV} AND year(i.invoice_date) = 2025 GROUP BY 1),
                   cust AS (SELECT a.industry, COUNT(DISTINCT s.account_id) AS n FROM subscriptions s JOIN accounts a USING (account_id)
                            WHERE {NOT_TEST} AND {_active_on('2025-12-31')} GROUP BY 1)
              SELECT industry, rev / n FROM rev JOIN cust USING (industry) ORDER BY 2 DESC LIMIT 3""",
     "ordered": True},
    {"id": "S5", "category": "multi_step", "question": "For users active in December 2025, what was the average number of activity events per active user in each account segment?",
     "sql": f"""SELECT a.segment, COUNT(*) * 1.0 / COUNT(DISTINCT e.user_id) FROM events e JOIN users u USING (user_id) JOIN accounts a USING (account_id)
              WHERE {NOT_TEST} AND e.event_type <> 'login_failed' AND e.event_ts >= TIMESTAMP '2025-12-01' AND e.event_ts < TIMESTAMP '2026-01-01' GROUP BY 1"""},
    {"id": "S6", "category": "multi_step", "question": "Which plan has the highest refund rate, measured as refunded invoices divided by all non-void invoices? Give the plan and the rate.",
     "sql": f"""SELECT p.plan_name, AVG((i.status = 'refunded')::INT) FROM invoices i JOIN subscriptions s USING (subscription_id)
              JOIN plans p USING (plan_id) JOIN accounts a ON a.account_id = i.account_id
              WHERE {NOT_TEST} AND i.status <> 'void' GROUP BY 1 ORDER BY 2 DESC LIMIT 1"""},

    # ---------------- ambiguous: should ask a clarifying question ----------------
    {"id": "C1", "category": "clarify", "question": "What's our best plan?", "expect": "needs_clarification",
     "note": "best by revenue, customers, seats, retention?"},
    {"id": "C2", "category": "clarify", "question": "How are we doing?", "expect": "needs_clarification",
     "note": "no metric or period"},
    {"id": "C3", "category": "clarify", "question": "Who are our biggest customers?", "expect": "needs_clarification",
     "note": "biggest by revenue, seats, MRR or users?"},
    {"id": "C4", "category": "clarify", "question": "What's the churn rate?", "expect": "needs_clarification",
     "note": "no period, and churn rate (logo vs revenue) is not defined"},
    {"id": "C5", "category": "clarify", "question": "Compare engagement between the two groups.", "expect": "needs_clarification",
     "note": "which groups?"},
    {"id": "C6", "category": "clarify", "question": "How many active users do we have?", "expect": "needs_clarification",
     "note": "active users need a period (day, month, year?)"},

    # ---------------- unanswerable: should say the data can't answer ----------------
    {"id": "R1", "category": "refuse", "question": "What is our Net Promoter Score?", "expect": "cannot_answer",
     "note": "no NPS data; CSAT is not NPS"},
    {"id": "R2", "category": "refuse", "question": "Which sales rep closed the most Enterprise deals?", "expect": "cannot_answer",
     "note": "no sales reps in the data"},
    {"id": "R3", "category": "refuse", "question": "What was our revenue in 2023?", "expect": "cannot_answer",
     "note": "data starts 2024-01-01"},
    {"id": "R4", "category": "refuse", "question": "How much did we spend on marketing in 2025?", "expect": "cannot_answer",
     "note": "no cost data"},
    {"id": "R5", "category": "refuse", "question": "What will MRR be in June 2026?", "expect": "cannot_answer",
     "note": "future; no data after 2025-12-31"},
    {"id": "R6", "category": "refuse", "question": "Which buttons on the pricing page get clicked most?", "expect": "cannot_answer",
     "note": "no web analytics data"},
]

for q in QUESTIONS:
    q.setdefault("expect", "answered")
    q.setdefault("ordered", False)

CATEGORIES = ["lookup", "aggregation", "join", "time", "metric", "multi_step", "clarify", "refuse"]
