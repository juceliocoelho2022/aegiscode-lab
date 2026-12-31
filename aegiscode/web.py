from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
import json
from .core import CAPABILITIES, PROFILES, compiler_available
from .studio import list_projects, read_source, toolchain, workspace_root
from .agents import AgentStore
from .workflows import WorkflowStore
from .sandbox import SandboxStore
from .wasm import WasmStore
from .orchestration import OrchestrationStore
from . import observability, rag

def make_server(store, port, workspace):
    root = workspace_root(workspace)
    agents = AgentStore(store.path)
    workflows = WorkflowStore(store.path)
    sandboxes = SandboxStore(store.path)
    wasms = WasmStore(store.path)
    orchestrations = OrchestrationStore(store.path)
    knowledge = rag.KnowledgeStore(store.path)
    html = Path(__file__).with_name("dashboard.html").read_bytes()
    class Handler(BaseHTTPRequestHandler):
        def send_content(self, code, content, mime):
            self.send_response(code)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(content)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            csp = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'"
            if urlsplit(self.path).path in ("/wasm-lab","/wasm_worker.mjs","/wasm_runtime.mjs"):
                csp = "default-src 'none'; script-src 'self' 'unsafe-inline' 'wasm-unsafe-eval'; style-src 'unsafe-inline'; worker-src 'self'; base-uri 'none'; frame-ancestors 'none'"
            self.send_header("Content-Security-Policy", csp)
            self.end_headers()
            self.wfile.write(content)
        def send_json(self, code, value):
            self.send_content(code, json.dumps(value).encode(), "application/json; charset=utf-8")
        def do_GET(self):
            # Block browser DNS rebinding and cross-origin requests.
            if self.headers.get("Host") not in (f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"):
                self.send_json(403, {"error": "Host não permitido"})
                return
            origin = self.headers.get("Origin")
            if origin and origin not in (f"http://127.0.0.1:{self.server.server_port}", f"http://localhost:{self.server.server_port}"):
                self.send_json(403, {"error": "Origem não permitida"})
                return
            url = urlsplit(self.path)
            try:
                if url.path == "/":
                    self.send_content(200, html, "text/html; charset=utf-8")
                elif url.path == "/api/status":
                    self.send_json(200, {"compiler": compiler_available(), "runs": store.all(), "stats": store.stats(),
                         "profiles": {name: sorted(caps) for name,caps in PROFILES.items()},
                         "capabilities": CAPABILITIES, "toolchain": toolchain()})
                elif url.path == "/api/agents":
                    self.send_json(200, {"proposals": agents.history()})
                elif url.path == "/api/workflows":
                    self.send_json(200, {"workflows": workflows.history()})
                elif url.path == "/api/sandbox":
                    self.send_json(200, {"sandboxes": sandboxes.history()})
                elif url.path == "/api/wasm":
                    self.send_json(200, {"wasm_runs": wasms.history()})
                elif url.path == "/wasm-lab":
                    self.send_content(200,Path(__file__).with_name("wasm_browser.html").read_bytes(),"text/html; charset=utf-8")
                elif url.path in ("/wasm_worker.mjs","/wasm_runtime.mjs"):
                    self.send_content(200,Path(__file__).with_name(url.path[1:]).read_bytes(),"text/javascript; charset=utf-8")
                elif url.path == "/api/orchestrations":
                    self.send_json(200,{"orchestrations":orchestrations.history()})
                elif url.path == "/api/orchestration":
                    ident=int(parse_qs(url.query).get("id",["0"])[0])
                    self.send_json(200,orchestrations.public(orchestrations.get(ident)))
                elif url.path == "/metrics":
                    self.send_content(200,observability.prometheus(orchestrations).encode(),"text/plain; version=0.0.4; charset=utf-8")
                elif url.path == "/api/observability":
                    self.send_json(200,observability.overview(orchestrations))
                elif url.path == "/api/agent-registry":
                    self.send_json(200,observability.registry())
                elif url.path == "/api/trace":
                    ident=int(parse_qs(url.query).get("id",["0"])[0])
                    self.send_json(200,observability.trace(orchestrations,ident))
                elif url.path == "/api/rag":
                    self.send_json(200,knowledge.status())
                elif url.path == "/api/rag/search":
                    args=parse_qs(url.query)
                    self.send_json(200,knowledge.search(args.get("q",[""])[0],lexical=True))
                elif url.path == "/api/projects":
                    self.send_json(200, {"projects": list_projects(root)})
                elif url.path == "/api/source":
                    args = parse_qs(url.query)
                    self.send_json(200, {"content": read_source(root, args.get("project", [""])[0], args.get("file", [""])[0])})
                else:
                    self.send_json(404, {"error": "Não encontrado"})
            except (ValueError, OSError, UnicodeError):
                self.send_json(400, {"error": "Projeto ou arquivo indisponível"})
        def log_message(self, *args):
            pass
    return ThreadingHTTPServer(("127.0.0.1", port), Handler)

def serve(store, port, workspace=Path.cwd()):
    with make_server(store, port, workspace) as server:
        print(f"AegisCode Lab: http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
