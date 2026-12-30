"""Explicit trusted Blood build and zero-import WebAssembly ABI validation."""
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import uuid

from .sandbox import snapshot, archive
from .studio import workspace_root, _linked
from .wasm_native import VECTORS, ITERATIONS, expected_checksum

MAX_WASM = 4*1024*1024
MAGIC = b"\x00asm\x01\x00\x00\x00"
TARGET = "wasm32-unknown-unknown"
ROOT = "aegis_wasm.root"

class WasmStore:
    def __init__(self,path):
        self.path=Path(path)
        self.path.parent.mkdir(parents=True,exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS wasm_runs(id INTEGER PRIMARY KEY, payload TEXT NOT NULL)")
    def add(self,payload):
        with closing(sqlite3.connect(self.path)) as db, db:
            return db.execute("INSERT INTO wasm_runs(payload) VALUES(?)",(json.dumps(payload),)).lastrowid
    def history(self,limit=50):
        with closing(sqlite3.connect(self.path)) as db:
            return [{"id":i,**json.loads(p)} for i,p in db.execute(
                "SELECT id,payload FROM wasm_runs ORDER BY id DESC LIMIT ?",(limit,))]

def tools():
    return {name:shutil.which(name) for name in ("blood","clang","wasm-ld","node")}

def artifact(path):
    if _linked(path) or not path.is_file():
        raise ValueError("Artefato ausente ou link")
    with path.open("rb") as stream:
        raw=stream.read(MAX_WASM+1)
    if len(raw)>MAX_WASM or not raw.startswith(MAGIC):
        raise ValueError("Artefato não é WASM v1 válido no limite de 4 MiB")
    return raw

def build_args(binary, output, native=False):
    args=[binary,"build",ROOT,"--emit","cdylib"]
    if not native:
        args+=["--target",TARGET]
    return args+["-o",str(output)]

def process(args,cwd,timeout,env):
    start=time.perf_counter()
    p=subprocess.run(args,cwd=cwd,env=env,shell=False,capture_output=True,
                     text=True,encoding="utf-8",errors="replace",timeout=timeout)
    return p,round((time.perf_counter()-start)*1000,3)

def verdict(p, native=False):
    if p.returncode:
        raise ValueError("Runtime falhou: "+p.stderr[-2000:])
    value=json.loads(p.stdout)
    if not isinstance(value,dict) or value.get("status")!="PASS" or value.get("iterations")!=ITERATIONS:
        raise ValueError("Relatório runtime inválido")
    expected=[dict(a=a,b=b,expected=c,actual=c) for a,b,c in VECTORS]
    if value.get("cases")!=expected or value.get("checksum")!=expected_checksum():
        raise ValueError("Paridade divergente")
    if not native and value.get("imports")!=[]:
        raise ValueError("Imports de host não permitidos")
    samples=value.get("samples_ms")
    if not isinstance(samples,list) or len(samples)!=3 or not all(
        type(x) in (int,float) and math.isfinite(x) and x>=0 for x in samples):
        raise ValueError("Métricas inválidas")
    if value.get("median_ms")!=sorted(samples)[1]:
        raise ValueError("Mediana inválida")
    return value

def validate(store,workspace,*,trusted=False,compare=False,timeout=180):
    if not trusted:
        raise ValueError("Requer --trusted; build e biblioteca nativa não são sandbox")
    if not 1<=timeout<=600:
        raise ValueError("Timeout inválido")
    root=workspace_root(workspace)
    files=snapshot(root,"aegis_wasm")
    result={"created":datetime.now(timezone.utc).isoformat(),"project":"aegis_wasm",
            "source_sha256":hashlib.sha256(archive(files)).hexdigest(),"status":"UNAVAILABLE",
            "target":TARGET,"compare":compare,"steps":[],"artifact":None}
    available=tools()
    if any(not available[x] for x in ("blood","clang","wasm-ld","node")):
        result["reason"]="Toolchain incompleta: "+", ".join(x for x,v in available.items() if not v)
        return {"id":store.add(result),**result}
    try:
        with tempfile.TemporaryDirectory(prefix="aegis-wasm-") as tmp:
            base=Path(tmp)
            src=base/"aegis_wasm";src.mkdir()
            for name,data in files.items():
                (src/name).write_bytes(data)
            env={**os.environ,"BLOOD_CACHE_DIR":str(base/"cache"),"BLOOD_OFFLINE":"1",
                 "BLOOD_CC":available["clang"],"BLOOD_WASM_LD":available["wasm-ld"]}
            result["status"]="FAIL"
            def step(name,args):
                p,elapsed=process(args,src,timeout,env)
                result["steps"].append({"name":name,"status":"PASS" if p.returncode==0 else "FAIL",
                    "exit_code":p.returncode,"duration_ms":elapsed,"output":(p.stdout+p.stderr)[-4000:]})
                if p.returncode: raise ValueError(name+" falhou: "+(p.stderr or p.stdout)[-2000:])
                return p
            step("check",[available["blood"],"check"])
            step("test",[available["blood"],"test"])
            wasm=base/"aegis_wasm.wasm"
            step("build_wasm",build_args(available["blood"],wasm))
            raw=artifact(wasm)
            p=step("node_abi",[available["node"],str(Path(__file__).with_name("wasm_node.mjs").resolve()),str(wasm)])
            result["wasm"]=verdict(p)
            if compare:
                suffix=".dll" if os.name=="nt" else ".dylib" if sys.platform=="darwin" else ".so"
                lib=base/("aegis_wasm"+suffix)
                step("build_native",build_args(available["blood"],lib,native=True))
                if not lib.is_file() or _linked(lib):
                    raise ValueError("Biblioteca nativa não encontrada")
                p=step("native_abi",[sys.executable,str(Path(__file__).with_name("wasm_native.py").resolve()),str(lib)])
                result["native"]=verdict(p,native=True)
            output=root/"wasm_out"
            if _linked(output): raise ValueError("Diretório de saída é link")
            output.mkdir(exist_ok=True)
            run_dir=output/uuid.uuid4().hex
            run_dir.mkdir()
            dest=run_dir/"aegis_wasm.wasm"
            dest.write_bytes(raw)
            result["artifact"]={"path":str(dest),"sha256":hashlib.sha256(raw).hexdigest(),"bytes":len(raw)}
            result["status"]="PASS"
    except subprocess.TimeoutExpired:
        result["status"]="TIMEOUT";result["reason"]="Tempo limite por etapa excedido"
    except (ValueError,OSError) as exc:
        result["status"]="FAIL";result["reason"]=str(exc)[:2000]
    return {"id":store.add(result),**result}
