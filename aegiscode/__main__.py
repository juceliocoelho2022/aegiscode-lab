import argparse
from pathlib import Path
import json
from .core import Store, invoke, policy, export_report
from .web import serve

def main():
    parser = argparse.ArgumentParser(prog="aegiscode", description="AegisCode Lab")
    parser.add_argument("--db", type=Path, default=Path.home()/".aegiscode"/"history.sqlite3")
    sub = parser.add_subparsers(dest="action", required=True)
    for name in ("version", "check", "test"):
        p = sub.add_parser(name)
        p.add_argument("--project", type=Path, default=Path.cwd())
        p.add_argument("--timeout", type=int, default=90)
    p = sub.add_parser("serve")
    p.add_argument("--port", type=int, default=8765)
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
        store = Store(args.db)
        if args.action == "serve":
            serve(store, args.port)
            return 0
        if args.action == "export":
            export_report(store, args.path)
            print(args.path)
            return 0
        record = invoke(args.action, args.project, args.timeout)
        store.add(record)
        print(json.dumps(record, ensure_ascii=False, indent=2))
        return 0 if record["status"] == "PASS" else 1
    except (ValueError, OSError) as error:
        parser.exit(2, f"Erro: {error}\n")

if __name__ == "__main__":
    raise SystemExit(main())
