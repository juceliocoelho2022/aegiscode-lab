"""Experimental Docker execution for explicitly approved, trusted local images.
No host mounts, no fallback to the host compiler. The daemon remains trusted.
"""
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import io
import json
import re
import shutil
import sqlite3
import subprocess
import tarfile
import tempfile
import threading
import uuid

from .studio import project_path, _linked, MAX_SOURCE
from .core import CAPABILITIES, policy

IMAGE = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._:/-]{0,255}\Z")
IMAGE_ID = re.compile(r"sha256:[0-9a-f]{64}\Z")
SOURCE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*\.blood\Z")
TOKEN = re.compile(r'//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\])*"', re.S)

def snapshot(workspace, name):
    project = project_path(workspace, name)
    files = {}
    if not project.is_dir():
        raise ValueError("Projeto inexistente")
    for p in sorted(project.glob("*.blood")):
        if p.name == ".blood":
            continue
        if not SOURCE.fullmatch(p.name) or _linked(p) or not p.is_file():
            raise ValueError("Fonte inválida ou link")
        with p.open("rb") as f:
            data = f.read(MAX_SOURCE + 1)
        if len(data) > MAX_SOURCE:
            raise ValueError("Fonte excede 256 KiB")
        files[p.name] = data
        if len(files) > 64 or sum(map(len, files.values())) > 4*1024*1024:
            raise ValueError("Snapshot excede 64 arquivos ou 4 MiB")
    if "package.blood" not in files or len(files) < 2:
        raise ValueError("Manifesto e pelo menos uma fonte necessários")
    return files

def analyze(files, profile="offline"):
    caps = set()
    evidence = {}
    for name, raw in files.items():
        code = TOKEN.sub(" ", raw.decode("utf-8-sig"))
        found = {c for c in CAPABILITIES if re.search(r"\bstd\s*\.\s*sys\s*\.\s*"+re.escape(c)+r"\b", code)}
        caps.update(found)
        if found:
            evidence[name] = sorted(found)
    return {**policy(profile, sorted(caps)), "evidence": evidence,
            "scope": "heurística lexical; não prova ausência de efeitos"}

def archive(files):
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w", format=tarfile.USTAR_FORMAT) as tar:
        for name, data in sorted(files.items()):
            if not SOURCE.fullmatch(name):
                raise ValueError("Nome de fonte inválido")
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mode = 0o644
            tar.addfile(info, io.BytesIO(data))
    return stream.getvalue()

def command(docker, *args, timeout=15):
    return subprocess.run([docker, *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=timeout, shell=False)

def local_image(docker, image):
    if not IMAGE.fullmatch(image):
        raise ValueError("Imagem inválida")
    ctx = command(docker, "context", "inspect", "--format", "{{.Endpoints.docker.Host}}")
    # Reject remote contexts and explicit remote overrides.
    import os
    host = os.environ.get("DOCKER_HOST") or ctx.stdout.strip()
    if ctx.returncode or not host.startswith(("unix:///", "npipe://")):
        raise ValueError("Use um daemon Docker local (Linux containers)")
    if os.environ.get("DOCKER_CONTEXT") and os.environ.get("DOCKER_HOST"):
        raise ValueError("Remova configurações Docker conflitantes")
    info = command(docker, "info", "--format", "{{.OSType}}")
    if info.returncode or info.stdout.strip() != "linux":
        raise ValueError("Docker Linux indisponível")
    result = command(docker, "image", "inspect", "--format", "{{json .}}", image)
    if result.returncode:
        raise ValueError("Imagem local não encontrada; prepare-a antes")
    row = json.loads(result.stdout)
    ident = row.get("Id", "")
    if not IMAGE_ID.fullmatch(ident) or row.get("Os") != "linux":
        raise ValueError("Imagem Linux inválida")
    if (row.get("Config") or {}).get("Volumes"):
        raise ValueError("Imagem com volumes declarados não permitida")
    return ident

def create_args(name, image, action, cpu, memory):
    if action not in ("probe", "check", "test", "run") or not IMAGE_ID.fullmatch(image):
        raise ValueError("Ação ou imagem inválida")
    if cpu not in (0.5, 1.0, 2.0) or memory not in (512, 1024, 2048):
        raise ValueError("Limites inválidos")
    return ["create", "-i", "--name", name, "--pull", "never",
            "--network", "none", "--read-only", "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges=true", "--user", "10001:10001",
            "--cpus", str(cpu), "--memory", f"{memory}m", "--memory-swap", f"{memory}m",
            "--pids-limit", "128", "--log-driver", "none", "--no-healthcheck",
            "--tmpfs", "/work:rw,exec,nosuid,nodev,size=256m,uid=10001,gid=10001,mode=0700",
            "--tmpfs", "/tmp:rw,exec,nosuid,nodev,size=128m,mode=1777",
            "--env", "HOME=/work", "--env", "BLOOD_CACHE_DIR=/tmp/blood-cache",
            "--entrypoint", "/usr/local/bin/aegis-sandbox-entry", image, action]

def config_matches(row, image, cpu, memory):
    """Verify Docker's stored create configuration before starting the container."""
    h = row.get("HostConfig") or {}
    config = row.get("Config") or {}
    mounts = row.get("Mounts") or []
    return (
        row.get("Image") == image and config.get("User") == "10001:10001"
        and h.get("NetworkMode") == "none" and h.get("ReadonlyRootfs") is True
        and h.get("Privileged") is False and "ALL" in (h.get("CapDrop") or [])
        and not h.get("CapAdd") and not h.get("Binds") and not h.get("Devices")
        and not h.get("DeviceRequests") and not h.get("Mounts")
        and all(m.get("Type") == "tmpfs" for m in mounts)
        and not h.get("PortBindings")
        and h.get("Memory") == memory * 1024 * 1024
        and h.get("MemorySwap") == memory * 1024 * 1024
        and h.get("NanoCpus") == int(cpu * 1_000_000_000)
        and h.get("PidsLimit") == 128
        and any(x in ("no-new-privileges", "no-new-privileges=true", "no-new-privileges:true")
                for x in (h.get("SecurityOpt") or []))
        and set(h.get("Tmpfs") or {}) == {"/work", "/tmp"}
    )

def attached(docker, name, data, timeout):
    """Bound captured output to 32 KiB; drain excess, terminate client on timeout."""
    buf = bytearray()
    truncated = False
    with tempfile.TemporaryFile() as input_file:
        input_file.write(data)
        input_file.seek(0)
        with subprocess.Popen([docker, "start", "-a", "-i", name], stdin=input_file,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, shell=False) as proc:
            def drain():
                nonlocal truncated
                while True:
                    chunk = proc.stdout.read(8192)
                    if not chunk:
                        break
                    remaining = 32768 - len(buf)
                    buf.extend(chunk[:remaining])
                    if len(chunk) > remaining:
                        truncated = True
            thread = threading.Thread(target=drain, daemon=True)
            thread.start()
            try:
                code = proc.wait(timeout=timeout)
            except (subprocess.TimeoutExpired, KeyboardInterrupt):
                proc.kill()
                proc.wait()
                raise
            finally:
                thread.join(timeout=5)
            if thread.is_alive():
                raise OSError("Captura de saída não terminou")
    return code, buf.decode("utf-8", errors="replace") + ("\n[saída truncada]" if truncated else "")

def cleanup(docker, name):
    try:
        command(docker, "rm", "-f", name)
        state = command(docker, "ps", "-a", "--filter", f"name=^/{name}$", "--format", "{{.Names}}")
        return state.returncode == 0 and not state.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return False

def execute(docker, image, action, data, cpu, memory, timeout):
    name = "aegiscode-" + uuid.uuid4().hex
    result = {"command": action, "container": name, "status": "ERROR", "exit_code": None, "output": ""}
    try:
        created = command(docker, *create_args(name, image, action, cpu, memory))
        if created.returncode:
            result["output"] = created.stderr[-2000:]
        else:
            inspection = command(docker, "inspect", "--format", "{{json .}}", name)
            if inspection.returncode or not config_matches(json.loads(inspection.stdout), image, cpu, memory):
                result.update(status="BLOCKED", output="Configuração Docker divergente; container não iniciado")
            else:
                result["config_verified"] = True
                code, output = attached(docker, name, data, timeout)
                # Confirm actual container exit code, not merely successful attach.
                state = command(docker, "inspect", "--format", "{{.State.Status}} {{.State.ExitCode}}", name)
                result.update(exit_code=code, output=output,
                              status="PASS" if code == 0 and state.returncode == 0 and state.stdout.strip() == "exited 0" else "FAIL")
    except subprocess.TimeoutExpired:
        result["status"] = "TIMEOUT"
    except KeyboardInterrupt:
        result["status"] = "INTERRUPTED"
    except (OSError, ValueError) as exc:
        result["output"] = str(exc)[:2000]
    finally:
        result["cleanup_verified"] = cleanup(docker, name)
        if not result["cleanup_verified"]:
            result["status"] = "CLEANUP_UNVERIFIED"
    return result

class SandboxStore:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS sandbox_runs(id INTEGER PRIMARY KEY, payload TEXT NOT NULL)")

    def add(self, payload):
        with closing(sqlite3.connect(self.path)) as db, db:
            return db.execute("INSERT INTO sandbox_runs(payload) VALUES(?)", (json.dumps(payload),)).lastrowid

    def history(self, limit=50):
        with closing(sqlite3.connect(self.path)) as db:
            return [{"id": ident, **json.loads(payload)} for ident, payload in db.execute(
                "SELECT id,payload FROM sandbox_runs ORDER BY id DESC LIMIT ?", (limit,))]

def validate(store, workspace, project, image, approved=False, run=False, cpu=1.0, memory=1024, timeout=90):
    if not approved:
        raise ValueError("Confirme imagem e projeto confiáveis com --approved")
    if timeout not in range(1, 601) or cpu not in (0.5, 1.0, 2.0) or memory not in (512, 1024, 2048):
        raise ValueError("Limites inválidos")
    files = snapshot(workspace, project)
    data = archive(files)
    result = {"created": datetime.now(timezone.utc).isoformat(), "project": project,
              "sha256": hashlib.sha256(data).hexdigest(), "image_requested": image,
              "image_id": None, "cpu": cpu, "memory_mib": memory, "timeout_per_step": timeout,
              "status": "BLOCKED", "policy": analyze(files), "steps": []}
    docker = shutil.which("docker")
    if result["policy"]["decision"] != "ALLOW":
        result["reason"] = "Perfil offline negou capacidade detectada"
    elif not docker:
        result["status"] = "UNAVAILABLE"
        result["reason"] = "Docker não encontrado; sem fallback"
    else:
        try:
            result["image_id"] = local_image(docker, image)
            result["status"] = "PASS"
            for action in ["probe", "check", "test"] + (["run"] if run else []):
                step = execute(docker, result["image_id"], action, data if action != "probe" else b"", cpu, memory, timeout)
                result["steps"].append(step)
                if step["status"] != "PASS":
                    result["status"] = step["status"]
                    break
        except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
            result["status"] = "UNAVAILABLE"
            result["reason"] = str(exc)[:2000]
    return {"id": store.add(result), **result}

