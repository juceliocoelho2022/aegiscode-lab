from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import json
from .core import CAPABILITIES, PROFILES, compiler_available

def serve(store, port):
    html = Path(__file__).with_name("dashboard.html").read_bytes()
    class Handler(BaseHTTPRequestHandler):
        def send_content(self, code, content, mime):
            self.send_response(code)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(content)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(content)
        def do_GET(self):
            if self.path == "/":
                self.send_content(200, html, "text/html; charset=utf-8")
            elif self.path == "/api/status":
                result = {"compiler": compiler_available(), "runs": store.all(), "stats": store.stats(),
                          "profiles": {name: sorted(caps) for name,caps in PROFILES.items()},
                          "capabilities": CAPABILITIES}
                self.send_content(200, json.dumps(result).encode(), "application/json; charset=utf-8")
            else:
                self.send_content(404, b"Not found", "text/plain")
        def log_message(self, *args):
            pass
    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as server:
        print(f"AegisCode Lab: http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
