"""Generate the warehouse for "Fieldnote", a fictional B2B SaaS company.

Two years of data (2024-01-01 to 2025-12-31) across 8 tables, with the kind of
traps real warehouses have: test accounts, refunds and voids, invoices in four
currencies, failed logins that aren't activity, and customers who churn and
come back. A correct answer has to respect the metric definitions in
METRICS_DOC; a plausible-looking query usually doesn't.
"""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "warehouse.duckdb"
SEED = 11
START, END = date(2024, 1, 1), date(2025, 12, 31)

PLANS = [(1, "Starter", 12.0), (2, "Team", 29.0), (3, "Business", 49.0), (4, "Enterprise", 89.0)]
REGION_CCY = {"North America": ["USD"], "EMEA": ["EUR", "GBP"], "APAC": ["USD", "INR"], "LATAM": ["USD"]}
FX_BASE = {"USD": 1.0, "EUR": 1.09, "GBP": 1.27, "INR": 0.012}
INDUSTRIES = ["Retail", "Healthcare", "Fintech", "Education", "Manufacturing", "Media"]
_W1 = ["Blue", "North", "Bright", "Silver", "Cedar", "Atlas", "Nova", "Harbor", "Summit", "Pixel", "Orbit", "Maple"]
_W2 = ["Labs", "Health", "Logistics", "Retail", "Systems", "Learning", "Works", "Media", "Capital", "Foods", "Motors", "Studio"]

METRICS_DOC = """Fieldnote metric definitions (the source of truth; follow them exactly)

Scope
- Data covers 2024-01-01 to 2025-12-31. There is no data after 2025-12-31.
- Test accounts (accounts.is_test = true) are not customers. Exclude them from every business metric unless the question explicitly asks about test accounts.

Revenue
- Revenue = invoices with status = 'paid' only. 'open' is not yet revenue, 'void' never was, 'refunded' was given back.
- invoices.amount is in invoices.currency. Convert to USD with fx_rates for the invoice's month:
  amount * fx_rates.usd_per_unit, joining on currency and fx_rates.month = date_trunc('month', invoice_date).
- "Revenue in a period" uses invoice_date.

MRR (monthly recurring revenue), USD
- MRR at the end of month M = sum over subscriptions active on the last day of M of seats * plans.monthly_price_usd.
- A subscription is active on day D if start_date <= D and (end_date IS NULL or end_date > D).

Customers and churn
- An active customer on day D is a non-test account with at least one subscription active on D.
- An account churned in month M if it was an active customer on the last day of M-1 and is not an active customer on the last day of M.

Product usage
- Activity = any event except event_type = 'login_failed'.
- An active user in a period is a user with at least one activity event in that period. Same for an active account (via users.account_id).

Support
- Resolution time = closed_at - opened_at, in hours, for closed tickets only (closed_at IS NOT NULL).
- csat is 1-5 and only present for some closed tickets; averages use non-null values only.

Answer format
- Ratios and rates as fractions between 0 and 1 unless the question asks for a percentage.
- Months as the first day of the month (DATE).
"""


def _month_starts(a: date, b: date) -> list[date]:
    out, d = [], date(a.year, a.month, 1)
    while d <= b:
        out.append(d)
        d = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    return out


def generate(seed: int = SEED) -> dict[str, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    days = (END - START).days

    # accounts
    n_acc = 800
    regions = rng.choice(list(REGION_CCY), n_acc, p=[0.42, 0.3, 0.18, 0.1])
    segments = rng.choice(["SMB", "Mid-Market", "Enterprise"], n_acc, p=[0.6, 0.3, 0.1])
    created = [START + timedelta(days=int(x)) for x in rng.integers(-200, days - 30, n_acc)]
    is_test = rng.random(n_acc) < 0.03
    names = [f"{rng.choice(_W1)} {rng.choice(_W2)}" if not t else f"Test Account {i}" for i, t in enumerate(is_test)]
    names = [f"{n} {i}" if not t else n for i, (n, t) in enumerate(zip(names, is_test))]
    accounts = pd.DataFrame({
        "account_id": np.arange(1, n_acc + 1), "name": names,
        "industry": rng.choice(INDUSTRIES, n_acc), "region": regions, "segment": segments,
        "created_at": pd.to_datetime(created), "is_test": is_test,
        "currency": [rng.choice(REGION_CCY[r]) for r in regions],
    })

    plans = pd.DataFrame(PLANS, columns=["plan_id", "plan_name", "monthly_price_usd"])

    # subscriptions: a chain per account (start, maybe upgrade, maybe churn, maybe return)
    subs, sid = [], 1
    seg_seats = {"SMB": (2, 15), "Mid-Market": (15, 80), "Enterprise": (80, 400)}
    seg_plan = {"SMB": [0.5, 0.35, 0.15, 0.0], "Mid-Market": [0.1, 0.4, 0.4, 0.1], "Enterprise": [0, 0.1, 0.4, 0.5]}
    for a in accounts.itertuples():
        d = max(a.created_at.date(), START)
        plan = int(rng.choice([1, 2, 3, 4], p=seg_plan[a.segment]))
        seats = int(rng.integers(*seg_seats[a.segment]))
        while d <= END:
            r = rng.random()
            length = int(rng.integers(60, 500))
            end = d + timedelta(days=length)
            if end > END:  # still running when the data ends
                subs.append((sid, a.account_id, plan, seats, d, None)); sid += 1
                break
            subs.append((sid, a.account_id, plan, seats, d, end)); sid += 1
            if r < 0.45:  # upgrade or seat change, continuous
                plan = min(4, plan + int(rng.random() < 0.5))
                seats = max(1, int(seats * rng.uniform(0.8, 1.6)))
                d = end
            elif r < 0.6:  # churn, then come back later
                d = end + timedelta(days=int(rng.integers(45, 300)))
            else:  # churn for good
                break
    subscriptions = pd.DataFrame(subs, columns=["subscription_id", "account_id", "plan_id", "seats", "start_date", "end_date"])
    subscriptions["start_date"] = pd.to_datetime(subscriptions["start_date"])
    subscriptions["end_date"] = pd.to_datetime(subscriptions["end_date"])

    # fx rates: monthly, gentle random walk
    months = _month_starts(START, END)
    fx = []
    for c, base in FX_BASE.items():
        walk = base * np.exp(np.cumsum(rng.normal(0, 0.012 if c != "USD" else 0, len(months))))
        fx += [(c, m, float(round(w, 6))) for m, w in zip(months, walk)]
    fx_rates = pd.DataFrame(fx, columns=["currency", "month", "usd_per_unit"])
    fx_rates["month"] = pd.to_datetime(fx_rates["month"])
    fx_lookup = {(c, m): v for c, m, v in fx}

    # invoices: one per active subscription per month, billed on the 1st
    inv, iid = [], 1
    price = dict((p[0], p[2]) for p in PLANS)
    ccy = dict(zip(accounts["account_id"], accounts["currency"]))
    for s in subscriptions.itertuples():
        s_start = s.start_date.date()
        s_end = END if pd.isna(s.end_date) else s.end_date.date()
        for m in months:
            if m < date(s_start.year, s_start.month, 1) or m > s_end:
                continue
            usd = s.seats * price[s.plan_id]
            c = ccy[s.account_id]
            amount = round(usd / fx_lookup[(c, m)], 2)
            st = rng.choice(["paid", "open", "void", "refunded"], p=[0.9, 0.035, 0.03, 0.035])
            if m >= date(2025, 12, 1) and st == "paid" and rng.random() < 0.4:
                st = "open"  # recent invoices not yet paid
            inv.append((iid, s.account_id, s.subscription_id, m, amount, c, st)); iid += 1
    invoices = pd.DataFrame(inv, columns=["invoice_id", "account_id", "subscription_id", "invoice_date", "amount", "currency", "status"])
    invoices["invoice_date"] = pd.to_datetime(invoices["invoice_date"])

    # users
    users, uid = [], 1
    for a in accounts.itertuples():
        k = int(np.clip(rng.poisson({"SMB": 5, "Mid-Market": 14, "Enterprise": 35}[a.segment]), 1, None))
        for _ in range(k):
            cd = max(a.created_at.date(), START) + timedelta(days=int(rng.integers(0, 120)))
            users.append((uid, a.account_id, min(cd, END), rng.choice(["admin", "member", "viewer"], p=[0.12, 0.68, 0.2])))
            uid += 1
    users = pd.DataFrame(users, columns=["user_id", "account_id", "created_at", "role"])
    users["created_at"] = pd.to_datetime(users["created_at"])

    # events: users are active while their account has an active subscription
    active_spans = subscriptions.assign(end=subscriptions["end_date"].fillna(pd.Timestamp(END)))
    spans = active_spans.groupby("account_id")[["start_date", "end"]].apply(lambda g: list(zip(g["start_date"], g["end"]))).to_dict()
    etypes = ["login", "login_failed", "create_report", "share_report", "export", "api_call"]
    ev = []
    for u in users.itertuples():
        engagement = rng.gamma(1.2, 1.0)
        for s, e in spans.get(u.account_id, []):
            s = max(s, u.created_at)
            span_days = (e - s).days
            if span_days <= 0:
                continue
            n = rng.poisson(engagement * span_days / 7)
            if n == 0:
                continue
            ts = s + pd.to_timedelta(rng.integers(0, span_days * 86400, n), unit="s")
            types = rng.choice(etypes, n, p=[0.34, 0.08, 0.22, 0.1, 0.08, 0.18])
            ev.append(pd.DataFrame({"user_id": u.user_id, "event_type": types, "event_ts": ts}))
    events = pd.concat(ev, ignore_index=True).sort_values("event_ts").reset_index(drop=True)
    events.insert(0, "event_id", np.arange(1, len(events) + 1))

    # support tickets
    n_t = 4200
    acc_ids = accounts["account_id"].to_numpy()
    opened = pd.Timestamp(START) + pd.to_timedelta(rng.integers(0, days * 86400, n_t), unit="s")
    prio = rng.choice(["low", "normal", "high", "urgent"], n_t, p=[0.3, 0.45, 0.18, 0.07])
    hours = rng.lognormal(np.log(np.select([prio == "urgent", prio == "high", prio == "normal"], [6, 18, 40], 70)), 0.8)
    closed = opened + pd.to_timedelta(hours * 3600, unit="s")
    still_open = (rng.random(n_t) < 0.05) | (closed > pd.Timestamp(END) + pd.Timedelta(days=1))
    csat = np.where(rng.random(n_t) < 0.55, np.clip(np.rint(5 - hours / 60 + rng.normal(0, 0.8)), 1, 5), np.nan)
    tickets = pd.DataFrame({
        "ticket_id": np.arange(1, n_t + 1), "account_id": rng.choice(acc_ids, n_t),
        "opened_at": opened, "closed_at": pd.Series(closed).where(~still_open),
        "priority": prio, "category": rng.choice(["billing", "bug", "how_to", "feature_request"], n_t, p=[0.2, 0.35, 0.3, 0.15]),
        "csat": pd.Series(csat).where(~still_open).astype("Int64"),
    })

    return {"accounts": accounts.drop(columns=["currency"]), "plans": plans, "subscriptions": subscriptions,
            "invoices": invoices, "fx_rates": fx_rates, "users": users, "events": events, "support_tickets": tickets}


def build(path: Path = DB_PATH) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    con = duckdb.connect(str(path))
    for name, df in generate().items():
        con.register("_df", df)
        con.execute(f"CREATE TABLE {name} AS SELECT * FROM _df")
        con.unregister("_df")
    for t, cols in {"subscriptions": ["start_date", "end_date"], "invoices": ["invoice_date"], "fx_rates": ["month"]}.items():
        for c in cols:
            con.execute(f"ALTER TABLE {t} ALTER {c} TYPE DATE")
    con.close()
    return path


def connect(path: Path = DB_PATH) -> duckdb.DuckDBPyConnection:
    """Read-only, no file system access, config locked: the agent's connection."""
    if not path.exists():
        build(path)
    return duckdb.connect(str(path), read_only=True,
                          config={"enable_external_access": False, "lock_configuration": True})
