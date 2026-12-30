import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from aegiscode import wasm
from aegiscode.wasm_native import VECTORS, ITERATIONS, expected_checksum

# Hand-encoded tiny original WASM fixture: (i32,i32)->i32, a*3+b.
# It is only a test fixture, not Blood compiler output.
FIXTURE=bytes.fromhex("0061736d01000000 01070160027f7f017f 03020100 070f010b61656769735f73636f72650000 0a0c010a00200041036c20016a0b")
WRONG=FIXTURE.replace(bytes.fromhex("4103"),bytes.fromhex("4102"))
IMPORTED=bytes.fromhex("0061736d01000000 010401600000 020701016d01660000")
def runtime_report(native=False):
    data={"status":"PASS","cases":[dict(a=a,b=b,expected=c,actual=c) for a,b,c in VECTORS],
          "iterations":ITERATIONS,"checksum":expected_checksum(),"samples_ms":[3,1,2],"median_ms":2}
    if not native:data["imports"]=[]
    return data

def proc(data="",code=0):
    return subprocess.CompletedProcess([],code,data,"error" if code else "")

class WasmTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.project=self.root/"aegis_wasm";self.project.mkdir()
        (self.project/"package.blood").write_text("Package {}")
        (self.project/"main.blood").write_text("namespace aegis_wasm")
        self.store=wasm.WasmStore(self.root/"db.sqlite3")
        self.file=self.root/"fixture.wasm"
        self.file.write_bytes(FIXTURE)

    def test_artifact(self):
        self.assertEqual(wasm.artifact(self.file),FIXTURE)
    def test_invalid_magic(self):
        self.file.write_bytes(b"not wasm")
        with self.assertRaises(ValueError):wasm.artifact(self.file)
    def test_artifact_size(self):
        self.file.write_bytes(wasm.MAGIC+b"x"*wasm.MAX_WASM)
        with self.assertRaises(ValueError):wasm.artifact(self.file)
    def test_link(self):
        p=self.root/"link.wasm"
        try:p.symlink_to(self.file)
        except OSError:self.skipTest("Symlink indisponível")
        with self.assertRaises(ValueError):wasm.artifact(p)
    def test_build_args(self):
        args=wasm.build_args("blood",self.file)
        self.assertEqual(args[:4],["blood","build","aegis_wasm.root","--emit"])
        self.assertIn("wasm32-unknown-unknown",args)
        self.assertNotIn("--target",wasm.build_args("blood",self.file,True))
    def test_verdict_valid(self):
        self.assertEqual(wasm.verdict(proc(json.dumps(runtime_report()))),runtime_report())
    def test_verdict_bad_imports(self):
        data=runtime_report();data["imports"]=["env"]
        with self.assertRaises(ValueError):wasm.verdict(proc(json.dumps(data)))
    def test_verdict_bad_checksum(self):
        data=runtime_report();data["checksum"]=0
        with self.assertRaises(ValueError):wasm.verdict(proc(json.dumps(data)))
    def test_verdict_bad_metrics(self):
        data=runtime_report();data["samples_ms"]=[1,2,float("nan")]
        with self.assertRaises(ValueError):wasm.verdict(proc(json.dumps(data)))
    def test_verdict_runtime_exit(self):
        with self.assertRaises(ValueError):wasm.verdict(proc(code=1))
    def test_untrusted(self):
        with self.assertRaises(ValueError):wasm.validate(self.store,self.root)
    def test_timeout_invalid(self):
        with self.assertRaises(ValueError):wasm.validate(self.store,self.root,trusted=True,timeout=0)
    @patch("aegiscode.wasm.tools",return_value={"blood":None,"clang":None,"wasm-ld":None,"node":None})
    def test_unavailable(self,p):
        result=wasm.validate(self.store,self.root,trusted=True)
        self.assertEqual(result["status"],"UNAVAILABLE")
        self.assertEqual(self.store.history(),[result])
    @patch("aegiscode.wasm.tools",return_value={x:x for x in ("blood","clang","wasm-ld","node")})
    @patch("aegiscode.wasm.process")
    def test_build_and_compare(self,process,tools):
        def simulate(args,cwd,timeout,env):
            self.assertNotEqual(Path(env["BLOOD_CACHE_DIR"]).parent,cwd)
            if "build" in args:
                path=Path(args[-1]);path.write_bytes(FIXTURE if path.suffix==".wasm" else b"native")
            if args[0]=="node":return proc(json.dumps(runtime_report())),3
            if "wasm_native.py" in args[1]:return proc(json.dumps(runtime_report(True))),3
            return proc(),1
        process.side_effect=simulate
        result=wasm.validate(self.store,self.root,trusted=True,compare=True)
        self.assertEqual(result["status"],"PASS",result)
        self.assertEqual(Path(result["artifact"]["path"]).read_bytes(),FIXTURE)
        self.assertEqual(result["wasm"]["checksum"],result["native"]["checksum"])
        self.assertEqual(len(result["steps"]),6)
    @patch("aegiscode.wasm.tools",return_value={x:x for x in ("blood","clang","wasm-ld","node")})
    @patch("aegiscode.wasm.process",return_value=(proc(code=1),1))
    def test_fail_fast(self,process,tools):
        result=wasm.validate(self.store,self.root,trusted=True)
        self.assertEqual(result["status"],"FAIL")
        self.assertIsNone(result["artifact"])
        process.assert_called_once()
    @patch("aegiscode.wasm.tools",return_value={x:x for x in ("blood","clang","wasm-ld","node")})
    @patch("aegiscode.wasm.process",side_effect=subprocess.TimeoutExpired("blood",1))
    def test_timeout(self,process,tools):
        self.assertEqual(wasm.validate(self.store,self.root,trusted=True)["status"],"TIMEOUT")
    @unittest.skipUnless(shutil.which("node"),"Node indisponível")
    def test_real_node_abi(self):
        script=Path(wasm.__file__).with_name("wasm_node.mjs")
        p=subprocess.run(["node",str(script),str(self.file)],capture_output=True,text=True,timeout=15)
        self.assertEqual(wasm.verdict(p)["status"],"PASS")
    @unittest.skipUnless(shutil.which("node"),"Node indisponível")
    def test_real_node_wrong_math(self):
        self.file.write_bytes(WRONG)
        script=Path(wasm.__file__).with_name("wasm_node.mjs")
        p=subprocess.run(["node",str(script),str(self.file)],capture_output=True,text=True,timeout=15)
        self.assertNotEqual(p.returncode,0)
        self.assertIn("divergente",p.stderr)
    @unittest.skipUnless(shutil.which("node"),"Node indisponível")
    def test_real_node_imports_rejected(self):
        self.file.write_bytes(IMPORTED)
        script=Path(wasm.__file__).with_name("wasm_node.mjs")
        p=subprocess.run(["node",str(script),str(self.file)],capture_output=True,text=True,timeout=15)
        self.assertNotEqual(p.returncode,0)
        self.assertIn("imports de host",p.stderr)


    @unittest.skipUnless(sys.platform.startswith("linux") and shutil.which("gcc"),"GCC Linux indisponível")
    def test_real_native_abi_fixture(self):
        # Original C fixture validates the ctypes runner, not the Blood compiler.
        source=self.root/"fixture.c"
        source.write_text("int aegis_score(int a,int b){return 3*a+b;}")
        lib=self.root/"fixture.so"
        subprocess.run(["gcc","-shared","-fPIC",str(source),"-o",str(lib)],check=True,timeout=15)
        script=Path(wasm.__file__).with_name("wasm_native.py")
        p=subprocess.run([sys.executable,str(script),str(lib)],capture_output=True,text=True,timeout=15)
        self.assertEqual(wasm.verdict(p,native=True)["status"],"PASS")
