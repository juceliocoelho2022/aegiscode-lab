"""Políticas de laboratório e histórico de comandos reais."""
from __future__ import annotations
import json
import shutil
import sqlite3
import subprocess
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

CAPABILITIES = ("Fs", "Clock", "Net", "Process", "Random", "Scheduler", "Stdio")
PROFILES = {
    "readonly": {"Fs", "Clock", "Stdio"},
    "analytics": {"Fs", "Clock", "Random", "Stdio"},
    "offline": {"Clock", "Random", "Scheduler", "Stdio"},
}
COMMANDS = {"version", "check", "test"}

def policy(profile: str, requested: list[str]) -> dict:
    if profile not in PROFILES:
        raise ValueError("Perfil desconhecido")
    if any(c not in CAPABILITIES for c in requested):
        raise ValueError("Capacidade desconhecida")
    denied = sorted(set(requested) - PROFILES[profile])
    return {"profile": profile, "requested": sorted(set(requested)),
            "denied": denied, "decision": "DENY" if denied else "ALLOW",
            "mode": "simulation"}

class Store:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS runs(
              id INTEGER PRIMARY KEY, created TEXT NOT NULL, command TEXT NOT NULL,
              project TEXT NOT NULL, status TEXT NOT NULL, exit_code INTEGER,
              duration_ms INTEGER NOT NULL, output TEXT NOT NULL)""")

    def add(self, record: dict) -> int:
        with closing(sqlite3.connect(self.path)) as db, db:
            cur = db.execute("""INSERT INTO runs
               (created,command,project,status,exit_code,duration_ms,output)
               VALUES (:created,:command,:project,:status,:exit_code,:duration_ms,:output)""", record)
            return cur.lastrowid

    def all(self, limit=100) -> list[dict]:
        with closing(sqlite3.connect(self.path)) as db, db:
            db.row_factory = sqlite3.Row
            return [dict(row) for row in db.execute(
                "SELECT * FROM runs ORDER BY id DESC LIMIT ?", (limit,))]

    def get(self, ident: int):
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            row = db.execute("SELECT * FROM runs WHERE id=?", (ident,)).fetchone()
            return dict(row) if row else None

    def stats(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            return dict(db.execute("SELECT status, COUNT(*) FROM runs GROUP BY status"))

def compiler_available() -> bool:
    return shutil.which("blood") is not None

def invoke(command: str, project: Path, timeout: int = 90, *, trusted: bool = False) -> dict:
    if command not in COMMANDS and not (command == "run" and trusted):
        raise ValueError("Comando não permitido")
    if not 1 <= timeout <= 600:
        raise ValueError("Timeout deve estar entre 1 e 600")
    project = project.resolve()
    if not project.is_dir():
        raise ValueError("Diretório de projeto inexistente")
    start = time.monotonic()
    binary = shutil.which("blood")
    result = {"created": datetime.now(timezone.utc).isoformat(), "command": command,
              "project": str(project), "status": "UNAVAILABLE", "exit_code": None,
              "duration_ms": 0, "output": "Compilador Blood não encontrado no PATH."}
    if binary:
        try:
            proc = subprocess.run([binary, command], cwd=project, shell=False,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  text=True, encoding="utf-8", errors="replace", timeout=timeout)
            result.update(status="PASS" if proc.returncode == 0 else "FAIL",
                          exit_code=proc.returncode, output=proc.stdout[-16000:])
        except subprocess.TimeoutExpired as error:
            out = error.stdout or ""
            if isinstance(out, bytes):
                out = out.decode("utf-8", errors="replace")
            result.update(status="TIMEOUT", output=out[-15900:] + "\nTempo limite excedido.")
        except OSError as error:
            result.update(status="ERROR", output=str(error))
    result["duration_ms"] = round((time.monotonic() - start) * 1000)
    return result

def export_report(store: Store, path: Path):
    path.write_text(json.dumps({"schema_version": 1, "runs": store.all(10000)},
                              ensure_ascii=False, indent=2), encoding="utf-8")
