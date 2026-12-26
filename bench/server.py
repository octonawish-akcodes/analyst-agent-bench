"""A small local web UI: ask a question, see the answer, the SQL, the result
table and every step the agent took. Standard library only; binds to 127.0.0.1."""
from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import agent
from .data import ROOT, connect

PAGE = ROOT / "web" / "index.html"


class Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
        else:
            self._send(404, b"not found", "text/plain")

    def do_POST(self):
        if self.path != "/api/ask":
            return self._send(404, b"not found", "text/plain")
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0)) or 2) or b"{}")
            q = str(body.get("question", "")).strip()[:500]
            if not q:
                return self._send(400, b'{"error":"empty question"}', "application/json")
            run = agent.run(q, variant=body.get("variant", "semantic") if body.get("variant") in agent.VARIANTS else "semantic")
            result = None
            ans = run.answer or {}
            if ans.get("status") == "answered" and ans.get("sql"):
                cur = connect().execute(ans["sql"])
                result = {"columns": [d[0] for d in cur.description], "rows": [list(r) for r in cur.fetchmany(50)]}
            payload = {"answer": ans, "result": result, "steps": [s.__dict__ for s in run.steps],
                       "cost_usd": run.cost_usd, "seconds": run.seconds, "stop": run.stop}
            self._send(200, json.dumps(payload, default=str).encode(), "application/json")
        except Exception as e:  # surface the error in the UI instead of a dead request
            self._send(500, json.dumps({"error": str(e)[:300]}).encode(), "application/json")


def serve(port: int = 8787) -> None:
    print(f"http://127.0.0.1:{port}")
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
