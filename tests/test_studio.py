import json
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from unittest.mock import patch
from aegiscode.core import Store, invoke
from aegiscode.agents import AgentStore
from aegiscode.workflows import WorkflowStore
from aegiscode.orchestration import OrchestrationStore
from aegiscode.studio import create_project, list_projects, read_source, toolchain, valid_name, MAX_SOURCE
from aegiscode.web import make_server

class StudioTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.project=self.root/"demo"
        self.project.mkdir()
        (self.project/"package.blood").write_text('Package { name: "demo" }')
        (self.project/"main.blood").write_text("namespace demo")
        (self.project/"secret.txt").write_text("secret")
    def test_list(self):
        self.assertEqual(list_projects(self.root), [{"name":"demo","files":["main.blood","package.blood"]}])
    def test_name(self):
        self.assertTrue(valid_name("aegis_math"))
        for name in ["../evil", "C:","-a","a b","con","com1","LPT1","", "a"*65]:
            self.assertFalse(valid_name(name))
    def test_read(self):
        self.assertEqual(read_source(self.root,"demo","main.blood"),"namespace demo")
    def test_read_bad_names(self):
        for p, f in [("../","main.blood"),("demo","../main.blood"),("demo","secret.txt"),("demo","missing.blood"),("missing","main.blood")]:
            with self.assertRaises(ValueError): read_source(self.root,p,f)
    def test_large_file(self):
        (self.project/"big.blood").write_bytes(b"a"*(MAX_SOURCE+1))
        self.assertNotIn("big.blood",list_projects(self.root)[0]["files"])
        with self.assertRaises(ValueError): read_source(self.root,"demo","big.blood")
    def test_bad_encoding(self):
        (self.project/"bad.blood").write_bytes(b"\xff")
        with self.assertRaises(UnicodeError): read_source(self.root,"demo","bad.blood")
    def test_wrong_workspace(self):
        with self.assertRaises(FileNotFoundError): list_projects(self.root/"missing")
    def test_not_directory(self):
        with self.assertRaises(ValueError): list_projects(self.project/"main.blood")
    def test_missing_manifest(self):
        (self.project/"package.blood").unlink()
        self.assertEqual(list_projects(self.root),[])
        with self.assertRaises(ValueError): read_source(self.root,"demo","main.blood")
    def test_symlink_rejected(self):
        source=self.project/"link.blood"
        try: source.symlink_to(self.project/"secret.txt")
        except OSError: self.skipTest("Symlink não permitido neste ambiente")
        with self.assertRaises(ValueError): read_source(self.root,"demo","link.blood")
    @patch("aegiscode.studio.shutil.which",return_value=None)
    def test_doctor_missing(self,_):
        self.assertEqual(toolchain(),{"blood":None,"clang":None,"lld-link":None})
    @patch("aegiscode.studio.shutil.which",return_value="/fake/blood")
    @patch("aegiscode.studio.subprocess.run")
    def test_create(self,run,_):
        run.return_value=subprocess.CompletedProcess([],0,"created","")
        self.assertEqual(create_project(self.root,"new_demo")["exit_code"],0)
        self.assertEqual(run.call_args.args[0],["/fake/blood","new","new_demo"])
        self.assertFalse(run.call_args.kwargs["shell"])
    @patch("aegiscode.studio.shutil.which",return_value=None)
    def test_create_missing_compiler(self,_):
        with self.assertRaises(ValueError): create_project(self.root,"new_demo")
    def test_create_existing(self):
        with self.assertRaises(ValueError): create_project(self.root,"demo")
    @patch("aegiscode.core.shutil.which",return_value="/fake/blood")
    @patch("aegiscode.core.subprocess.run")
    def test_trusted_run(self,run,_):
        run.return_value=subprocess.CompletedProcess([],0,"output")
        self.assertEqual(invoke("run",self.root,trusted=True)["status"],"PASS")
        self.assertEqual(run.call_args.args[0],["/fake/blood","run"])
    def test_untrusted_run(self):
        with self.assertRaises(ValueError): invoke("run",self.root)

    def test_http_endpoints(self):
        store=Store(self.root/"db.sqlite3")
        AgentStore(store.path).add("qwen","review","task","","proposal")
        WorkflowStore(store.path).start(self.project,"example",False)
        ident=OrchestrationStore(store.path).create("qwen","task","secret-source")
        server=make_server(store,0,self.root)
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            url=f"http://127.0.0.1:{server.server_port}"
            with urlopen(url,timeout=3) as response:
                self.assertIn(b"Blood Compiler Studio", response.read())
            with urlopen(url+"/api/status",timeout=3) as response:
                self.assertIn("toolchain",json.load(response))
                self.assertIn("frame-ancestors",response.headers["Content-Security-Policy"])
            with urlopen(url+"/api/agents",timeout=3) as response:
                self.assertEqual(json.load(response)["proposals"][0]["status"],"PENDING")
            with urlopen(url+"/api/workflows",timeout=3) as response:
                self.assertEqual(json.load(response)["workflows"][0]["status"],"RUNNING")
            with urlopen(url+"/api/sandbox",timeout=3) as response:
                self.assertEqual(json.load(response)["sandboxes"],[])
            with urlopen(url+"/api/wasm",timeout=3) as response:
                self.assertEqual(json.load(response)["wasm_runs"],[])
            with urlopen(url+"/wasm-lab",timeout=3) as response:
                self.assertIn(b"WebAssembly Lab",response.read())
                self.assertIn("'wasm-unsafe-eval'",response.headers["Content-Security-Policy"])
            with urlopen(url+"/wasm_worker.mjs",timeout=3) as response:
                self.assertIn(b"evaluateWasm",response.read())
            with urlopen(url+"/api/orchestrations",timeout=3) as response:
                self.assertEqual(json.load(response)["orchestrations"][0]["status"],"READY")
            with urlopen(url+f"/api/orchestration?id={ident}",timeout=3) as response:
                record=json.load(response)
                self.assertEqual(record["completed"],0)
                self.assertNotIn("context",record)
            with urlopen(url+"/api/rag",timeout=3) as response:
                self.assertEqual(json.load(response)["status"],"EMPTY")
            from aegiscode.rag import KnowledgeStore
            (self.root/"knowledge.md").write_text("testes Blood",encoding="utf-8")
            KnowledgeStore(store.path).build(self.root,["knowledge.md"])
            with urlopen(url+"/api/rag/search?q=testes",timeout=3) as response:
                self.assertEqual(json.load(response)["hits"][0]["source"],"knowledge.md")
            with urlopen(url+"/api/observability",timeout=3) as response:
                self.assertEqual(json.load(response)["runs"],1)
            with urlopen(url+"/api/agent-registry",timeout=3) as response:
                self.assertEqual(len(json.load(response)),6)
            with urlopen(url+f"/api/trace?id={ident}",timeout=3) as response:
                record=json.load(response)
                self.assertEqual(record["quality"]["verdict"],"FAIL")
                self.assertNotIn("secret-source",json.dumps(record))
            with urlopen(url+"/metrics",timeout=3) as response:
                self.assertIn(b"aegiscode_window_runs 1",response.read())
            with urlopen(url+"/api/projects",timeout=3) as response:
                self.assertEqual(json.load(response)["projects"][0]["name"],"demo")
            with urlopen(url+"/api/source?project=demo&file=main.blood",timeout=3) as response:
                self.assertEqual(json.load(response)["content"],"namespace demo")
            for request, code in [
                (Request(url+"/api/source?project=demo&file=../secret.txt"),400),
                (Request(url+"/missing"),404),
                (Request(url+"/api/status",headers={"Host":"example.com"}),403),
                (Request(url+"/api/status",headers={"Origin":"https://example.com"}),403),
                (Request(url+"/api/status",data=b"{}",method="POST"),501),
            ]:
                with self.assertRaises(HTTPError) as ctx: urlopen(request,timeout=3)
                try:
                    self.assertEqual(ctx.exception.code,code)
                finally:
                    ctx.exception.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=3)

if __name__=="__main__": unittest.main()
