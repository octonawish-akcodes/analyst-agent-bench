"""CLI
  python -m bench build                      build the warehouse
  python -m bench eval --variant semantic    run the 48 questions (needs an Anthropic API key)
  python -m bench eval --variant oracle      validate the harness (no key needed)
  python -m bench report                     compare all runs -> site/report.html
  python -m bench ask "question"             one question, with the agent's steps
  python -m bench serve                      local web UI on http://127.0.0.1:8787
"""
from __future__ import annotations

import argparse
import json

from . import agent, data, evaluate, report, server, site


def main() -> None:
    p = argparse.ArgumentParser(prog="bench")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("build")
    e = sub.add_parser("eval")
    e.add_argument("--variant", default="semantic", choices=["semantic", "schema", "oracle"])
    e.add_argument("--model", default=None)
    e.add_argument("--effort", default="medium", choices=["low", "medium", "high", "xhigh", "max"])
    e.add_argument("--only", default=None, help="comma-separated question ids, e.g. M1,M2")
    e.add_argument("--workers", type=int, default=4)
    e.add_argument("--label", default=None)
    r = sub.add_parser("report")
    r.add_argument("runs", nargs="*")
    a = sub.add_parser("ask")
    a.add_argument("question")
    a.add_argument("--variant", default="semantic", choices=["semantic", "schema"])
    s = sub.add_parser("serve")
    s.add_argument("--port", type=int, default=8787)
    args = p.parse_args()

    if args.cmd == "build":
        print(data.build())
    elif args.cmd == "eval":
        out = evaluate.evaluate(args.variant, args.model, args.effort,
                                args.only.split(",") if args.only else None, args.workers, args.label)
        print("report:", report.render(), "site:", site.render())
        print("run saved to", out)
    elif args.cmd == "report":
        print(report.render(args.runs or None), site.render())
    elif args.cmd == "ask":
        run = agent.run(args.question, variant=args.variant)
        for st in run.steps:
            if st.kind == "tool":
                print(f"  → {st.name} {st.detail.get('sql', '')[:110]} {('ERROR ' + st.detail['error']) if 'error' in st.detail else ''}")
        print(json.dumps(run.answer, indent=2))
        print(f"[{run.stop} · {run.seconds}s · ${run.cost_usd:.4f}]")
    elif args.cmd == "serve":
        server.serve(args.port)


if __name__ == "__main__":
    main()
