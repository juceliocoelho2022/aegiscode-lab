"""Local, explicitly trusted validation pipeline. Not a sandbox."""
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import sqlite3

from .core import Store, invoke
from .studio import project_path, _linked, MAX_SOURCE

def now():
    return datetime.now(timezone.utc).isoformat()

def fingerprint(workspace, name):
    root = project_path(workspace, name)
    manifest = root / "package.blood"
    if not root.is_dir() or not manifest.is_file():
        raise ValueError("Projeto Blood inexistente")
    files = sorted((p for p in root.glob("*.blood") if p.name != ".blood"), key=lambda p: p.name)
    if len(files) > 128:
        raise ValueError("Máximo de 128 fontes no primeiro nível")
    entries = []
    for file in files:
        if _linked(file) or not file.is_file() or file.resolve().parent != root:
            raise ValueError("Fonte inválida ou link")
        with file.open("rb") as stream:
            data = stream.read(MAX_SOURCE + 1)
        if len(data) > MAX_SOURCE:
            raise ValueError("Fonte acima de 256 KiB")
        entries.append((file.name, hashlib.sha256(data).hexdigest()))
    return hashlib.sha256(json.dumps(entries, ensure_ascii=False).encode()).hexdigest()

class WorkflowStore:
    def __init__(self, path):
        self.path = path
        self.runs = Store(path)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS workflows(
                id INTEGER PRIMARY KEY, created TEXT NOT NULL, finished TEXT,
                project TEXT NOT NULL, source_sha256 TEXT NOT NULL,
                status TEXT NOT NULL, steps TEXT NOT NULL, reason TEXT NOT NULL DEFAULT ''
            )""")

    def start(self, project, digest, run):
        commands = ["check", "test"] + (["run"] if run else [])
        steps = [{"command": c, "status": "WAITING", "run_id": None} for c in commands]
        with closing(sqlite3.connect(self.path)) as db, db:
            cur = db.execute("""INSERT INTO workflows
                (created,project,source_sha256,status,steps)
                VALUES (?,?,?,'RUNNING',?)""", (now(), str(project), digest, json.dumps(steps)))
            return cur.lastrowid, steps

    def update(self, ident, steps, status="RUNNING", reason=""):
        with closing(sqlite3.connect(self.path)) as db, db:
            cur = db.execute("""UPDATE workflows SET status=?, steps=?, reason=?, finished=?
                WHERE id=? AND status='RUNNING'""",
                (status, json.dumps(steps), reason, None if status == "RUNNING" else now(), ident))
            if cur.rowcount != 1:
                raise ValueError("Workflow não está em andamento")

    @staticmethod
    def decode(row):
        result = dict(row)
        result["steps"] = json.loads(result["steps"])
        return result

    def get(self, ident):
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            row = db.execute("SELECT * FROM workflows WHERE id=?", (ident,)).fetchone()
            if not row:
                raise ValueError("Workflow inexistente")
            return self.decode(row)

    def history(self, limit=50):
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            return [self.decode(row) for row in db.execute(
                "SELECT * FROM workflows ORDER BY id DESC LIMIT ?", (limit,))]

def validate(store, workspace, name, *, trusted=False, run=False, timeout=90):
    if not trusted:
        raise ValueError("Confirme que o projeto é confiável com --trusted; testes executam código")
    if not 1 <= timeout <= 600:
        raise ValueError("Timeout por etapa deve estar entre 1 e 600")
    project = project_path(workspace, name)
    digest = fingerprint(workspace, name)
    ident, steps = store.start(project, digest, run)

    def finish(status, reason=""):
        for step in steps:
            if step["status"] == "WAITING":
                step["status"] = "SKIPPED"
            elif step["status"] == "RUNNING":
                step["status"] = "INTERRUPTED"
        store.update(ident, steps, status, reason)
        return store.get(ident)

    def unchanged():
        return fingerprint(workspace, name) == digest

    try:
        for step in steps:
            if not unchanged():
                return finish("BLOCKED", "Fontes de primeiro nível mudaram")
            step["status"] = "RUNNING"
            store.update(ident, steps)
            record = invoke(step["command"], project, timeout, trusted=True)
            step["run_id"] = store.runs.add(record)
            step["status"] = record["status"]
            store.update(ident, steps)
            if record["status"] != "PASS":
                return finish("FAIL", "Etapa não aprovada: " + step["command"])
            if not unchanged():
                return finish("BLOCKED", "Fontes de primeiro nível mudaram durante a etapa")
        return finish("PASS")
    except KeyboardInterrupt:
        return finish("INTERRUPTED", "Interrompido pelo operador")
    except (ValueError, OSError) as error:
        return finish("ERROR", str(error))
