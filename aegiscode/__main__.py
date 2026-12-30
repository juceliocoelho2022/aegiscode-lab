import argparse
from pathlib import Path
import json
import subprocess
from .studio import list_projects, create_project, toolchain
from .core import Store, invoke, policy, export_report
from .web import serve

def main():
    parser = argparse.ArgumentParser(prog="aegiscode", description="AegisCode Lab")
    parser.add_argument("--db", type=Path, default=Path.home()/".aegiscode"/"history.sqlite3")
    sub = parser.add_subparsers(dest="action", required=True)
    for name in ("version", "check", "test", "run"):
        p = sub.add_parser(name)
        p.add_argument("--project", type=Path, default=Path.cwd())
        p.add_argument("--timeout", type=int, default=90)
        if name == "run":
            p.add_argument("--trusted", action="store_true", required=True, help="Confirma código local confiável")
    p = sub.add_parser("serve")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--workspace", type=Path, default=Path.cwd())
    p = sub.add_parser("projects")
    p.add_argument("--workspace", type=Path, default=Path.cwd())
    p = sub.add_parser("new")
    p.add_argument("name")
    p.add_argument("--workspace", type=Path, default=Path.cwd())
    sub.add_parser("doctor")
    p = sub.add_parser("policy")
    p.add_argument("profile")
    p.add_argument("caps", nargs="*")
    p = sub.add_parser("export")
    p.add_argument("path", type=Path)
    args = parser.parse_args()
    try:
        if args.action == "policy":
            print(json.dumps(policy(args.profile, args.caps), indent=2))
            return 0
        if args.action == "projects":
            print(json.dumps(list_projects(args.workspace), ensure_ascii=False, indent=2))
            return 0
        if args.action == "new":
            result = create_project(args.workspace, args.name)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0 if result["exit_code"] == 0 else 1
        if args.action == "doctor":
            print(json.dumps(toolchain(), ensure_ascii=False, indent=2))
            return 0
        store = Store(args.db)
        if args.action == "serve":
            serve(store, args.port, args.workspace)
            return 0
        if args.action == "export":
            export_report(store, args.path)
            print(args.path)
            return 0
        record = invoke(args.action, args.project, args.timeout, trusted=getattr(args, "trusted", False))
        store.add(record)
        print(json.dumps(record, ensure_ascii=False, indent=2))
        return 0 if record["status"] == "PASS" else 1
    except (ValueError, OSError, subprocess.TimeoutExpired) as error:
        parser.exit(2, f"Erro: {error}\n")

if __name__ == "__main__":
    raise SystemExit(main())
