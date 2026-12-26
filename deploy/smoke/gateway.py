"""Stands in for LiteLLM in the smoke run: it lists model roles and answers nothing else.
Under /missing/ it lists one role short, so core must refuse to start."""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROLES = ["yeti-fast", "yeti-deep", "yeti-private", "yeti-embed"]


class Gateway(BaseHTTPRequestHandler):
    def do_GET(self):
        roles = [r for r in ROLES if not (self.path.startswith("/missing") and r == "yeti-private")]
        body = json.dumps({"object": "list", "data": [{"id": r, "object": "model"} for r in roles]})
        self.send_response(200 if self.path.endswith("/models") else 404)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body.encode())


ThreadingHTTPServer(("0.0.0.0", 4000), Gateway).serve_forever()
