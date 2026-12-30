"""Project discovery and toolchain diagnostics for explicitly chosen local workspaces."""
from pathlib import Path
import re
import shutil
import subprocess

NAME = re.compile(r"[a-z][a-z0-9_]{0,63}\Z")
RESERVED = {"con", "prn", "aux", "nul"} | {f"{p}{n}" for p in ("com", "lpt") for n in range(1,10)}
MAX_SOURCE = 256 * 1024

def valid_name(name):
    return bool(NAME.fullmatch(name)) and name not in RESERVED

def _linked(path):
    # Windows junctions as well as symlinks (is_junction added in Python 3.12).
    return path.is_symlink() or getattr(path, "is_junction", lambda: False)()

def workspace_root(workspace):
    root = workspace.resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Workspace deve ser um diretório")
    return root

def project_path(workspace, name):
    if not valid_name(name):
        raise ValueError("Nome inválido: use letras minúsculas, dígitos e underscore")
    root = workspace_root(workspace)
    path = root / name
    if _linked(path) or path.resolve().parent != root:
        raise ValueError("Projeto fora do workspace ou link")
    return path

def list_projects(workspace):
    root = workspace_root(workspace)
    projects = []
    for path in sorted(root.iterdir(), key=lambda p: p.name):
        manifest = path / "package.blood"
        if not valid_name(path.name) or _linked(path) or not path.is_dir() or _linked(manifest) or not manifest.is_file():
            continue
        files = []
        # Deliberately show only first-level Blood sources, not cached or dependency files.
        for source in sorted(path.glob("*.blood")):
            if not _linked(source) and source.is_file() and source.stat().st_size <= MAX_SOURCE:
                files.append(source.name)
        projects.append({"name": path.name, "files": files})
    return projects

def read_source(workspace, name, filename):
    project = project_path(workspace, name)
    if not project.is_dir() or _linked(project / "package.blood") or not (project / "package.blood").is_file():
        raise ValueError("Projeto Blood não encontrado")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+\.blood", filename) or filename.startswith("."):
        raise ValueError("Arquivo Blood inválido")
    source = project / filename
    if _linked(source) or source.resolve().parent != project or not source.is_file():
        raise ValueError("Arquivo não encontrado")
    with source.open("rb") as f:
        data = f.read(MAX_SOURCE + 1)
    if len(data) > MAX_SOURCE:
        raise ValueError("Arquivo maior que 256 KiB")
    return data.decode("utf-8-sig")

def toolchain():
    return {name: shutil.which(name) for name in ("blood", "clang", "lld-link")}

def create_project(workspace, name, timeout=90):
    target = project_path(workspace, name)
    if target.exists():
        raise ValueError("Projeto já existe; nenhum arquivo foi alterado")
    binary = shutil.which("blood")
    if not binary:
        raise ValueError("Blood não encontrado no PATH")
    proc = subprocess.run([binary, "new", name], cwd=target.parent, shell=False,
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    return {"project": name, "exit_code": proc.returncode,
            "output": (proc.stdout + proc.stderr)[-16000:]}
