"""Stands in for LiteLLM in the smoke run: it lists model roles, and answers Hindsight's chat calls
with the text it was given as the one fact. Under /missing/ it lists one role short, so core must
refuse to start. A call for any role but yeti-private is refused, as Hindsight's key would."""

import json
import re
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

    def do_POST(self):
        if not self.path.endswith("/chat/completions"):  # core's embeddings: it has none here
            self.send_response(404)
            self.end_headers()
            return
        asked = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if asked.get("model") != "yeti-private":
            print("REFUSED model", asked.get("model"), flush=True)
            self.send_response(401)
            self.end_headers()
            return
        said = str(asked["messages"][-1].get("content"))
        found = re.search(r"Content:\n(.*?)\n\nWrite each fact", said, re.S)
        fact = {"when": "N/A", "where": "N/A", "who": "N/A", "why": "N/A", "fact_type": "world",
                "entities": []}  # fmt: skip
        facts = [fact | {"what": found.group(1).strip()}] if found else []
        message = {"role": "assistant", "content": json.dumps({"facts": facts})}
        body = {"id": "x", "object": "chat.completion", "created": 0, "model": "yeti-private",
                "choices": [{"index": 0, "finish_reason": "stop", "message": message}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}}  # fmt: skip
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())


ThreadingHTTPServer(("0.0.0.0", 4000), Gateway).serve_forever()
