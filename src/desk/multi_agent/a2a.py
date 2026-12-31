"""A2A 1.0-style JSON-RPC transport for the pricing auditor."""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.request import Request, urlopen


AGENT_CARD = {"protocolVersion": "1.0.0", "name": "desk-pricing-auditor", "description": "Audits order prices against the Meridian product catalog", "version": "ch12", "capabilities": {"streaming": False, "pushNotifications": False}, "defaultInputModes": ["application/json"], "defaultOutputModes": ["application/json"], "skills": [{"id": "pricing-audit", "name": "Pricing audit", "description": "Compare order line prices with catalog prices", "tags": ["pricing", "orders"]}]}


class PricingA2AHandler(BaseHTTPRequestHandler):
    auditor = None
    card = AGENT_CARD
    def do_GET(self):
        if self.path == "/.well-known/agent-card.json": self._send(200, self.card)
        else: self._send(404, self._error(None, -32601, "Method not found"))
    def do_POST(self):
        if self.path != "/": self._send(404, self._error(None, -32601, "Method not found")); return
        try:
            size = int(self.headers.get("Content-Length", "0")); request = json.loads(self.rfile.read(size))
            if request.get("jsonrpc") != "2.0" or request.get("method") != "message/send":
                self._send(400, self._error(request.get("id"), -32600, "Invalid JSON-RPC A2A request")); return
            params = request.get("params", {}); message = params.get("message", {})
            data = next((p.get("data") for p in message.get("parts", []) if p.get("data")), None)
            if not data or "batch_id" not in data or "orders" not in data:
                self._send(400, self._error(request.get("id"), -32602, "message.parts must contain batch data")); return
            result = self.auditor.audit(data["batch_id"], data["orders"])
            task = {"id": params.get("taskId", data["batch_id"]), "status": {"state": "completed"}, "artifacts": [{"name": "pricing-report", "parts": [{"data": result}]}]}
            self._send(200, {"jsonrpc": "2.0", "id": request["id"], "result": task})
        except (ValueError, KeyError, json.JSONDecodeError) as exc:
            self._send(400, self._error(None, -32602, str(exc)))
    @staticmethod
    def _error(request_id, code, message):
        return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}
    def _send(self, status, payload):
        body=json.dumps(payload).encode(); self.send_response(status); self.send_header("Content-Type","application/json"); self.send_header("Content-Length",str(len(body))); self.end_headers(); self.wfile.write(body)
    def log_message(self, *args): pass


def serve(auditor, host="127.0.0.1", port=8765):
    # Pricing batches must be able to use the orchestrator's worker pool in
    # parallel; HTTPServer would serialize every A2A request.
    server = ThreadingHTTPServer((host, port), PricingA2AHandler)
    PricingA2AHandler.auditor = auditor
    PricingA2AHandler.card = {**AGENT_CARD, "url": f"http://{host}:{server.server_address[1]}"}
    return server


def call_pricing_agent(url, batch_id, orders):
    payload = {"jsonrpc": "2.0", "id": f"pricing-{batch_id}", "method": "message/send", "params": {"message": {"role": "user", "parts": [{"data": {"batch_id": batch_id, "orders": orders}}]}}}
    request = Request(url.rstrip("/") + "/", data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"}, method="POST")
    with urlopen(request, timeout=30) as response: envelope = json.loads(response.read())
    if "error" in envelope: raise RuntimeError(envelope["error"]["message"])
    return envelope["result"]["artifacts"][0]["parts"][0]["data"]
