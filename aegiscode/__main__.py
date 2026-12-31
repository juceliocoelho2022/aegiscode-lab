import argparse
from pathlib import Path
import json
import subprocess
from .studio import list_projects, create_project, toolchain
from .core import Store, invoke, policy, export_report
from .web import serve
from .agents import AgentStore, models, propose, MODES
from .studio import read_source
from .workflows import WorkflowStore, validate
from . import sandbox, wasm, orchestration, observability, rag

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
    p = sub.add_parser("ai", help="Assistente Ollama local, somente propostas")
    ai = p.add_subparsers(dest="ai_action", required=True)
    ai.add_parser("models")
    ai.add_parser("history")
    a = ai.add_parser("ask")
    a.add_argument("--model", required=True)
    a.add_argument("--mode", choices=MODES, default="generate")
    a.add_argument("--task", required=True)
    a.add_argument("--workspace", type=Path, default=Path.cwd())
    a.add_argument("--project")
    a.add_argument("--source")
    a.add_argument("--run-id", type=int)
    a.add_argument("--timeout", type=int, default=120)
    for action in ("approve","reject"):
        a = ai.add_parser(action)
        a.add_argument("id", type=int)
    p = sub.add_parser("workflow", help="Quality gate auditável para projetos confiáveis")
    wf = p.add_subparsers(dest="workflow_action", required=True)
    w = wf.add_parser("validate")
    w.add_argument("--workspace", type=Path, default=Path.cwd())
    w.add_argument("--project", required=True)
    w.add_argument("--trusted", action="store_true", required=True)
    w.add_argument("--run", action="store_true", help="Executa programa após check e test")
    w.add_argument("--timeout", type=int, default=90, help="Timeout por etapa")
    wf.add_parser("history")
    w = wf.add_parser("show")
    w.add_argument("id", type=int)
    p = sub.add_parser("sandbox", help="Execução Docker experimental, sem fallback")
    sb = p.add_subparsers(dest="sandbox_action", required=True)
    sb.add_parser("history")
    for action in ("analyze", "validate"):
        a = sb.add_parser(action)
        a.add_argument("--workspace", type=Path, default=Path.cwd())
        a.add_argument("--project", required=True)
        if action == "validate":
            a.add_argument("--image", default="aegiscode-blood:0.0.26")
            a.add_argument("--approved", action="store_true", required=True)
            a.add_argument("--run", action="store_true")
            a.add_argument("--cpu", type=float, choices=(0.5,1.0,2.0), default=1.0)
            a.add_argument("--memory", type=int, choices=(512,1024,2048), default=1024)
            a.add_argument("--timeout", type=int, default=90)
    p = sub.add_parser("wasm", help="Laboratório WebAssembly experimental")
    ws = p.add_subparsers(dest="wasm_action", required=True)
    ws.add_parser("doctor")
    ws.add_parser("history")
    w = ws.add_parser("validate")
    w.add_argument("--workspace",type=Path,default=Path.cwd())
    w.add_argument("--trusted",action="store_true",required=True)
    w.add_argument("--compare",action="store_true",help="Compara ABI com cdylib nativa confiável")
    w.add_argument("--timeout",type=int,default=180)
    p=sub.add_parser("orchestrate",help="Especialistas Ollama com checkpoints e revisão humana")
    orch=p.add_subparsers(dest="orch_action",required=True)
    orch.add_parser("roles")
    orch.add_parser("history")
    for action in ("create","start"):
        a=orch.add_parser(action)
        a.add_argument("--model",default="qwen2.5:3b")
        a.add_argument("--task",required=True)
        a.add_argument("--workspace",type=Path,default=Path.cwd())
        a.add_argument("--project")
        a.add_argument("--source")
        a.add_argument("--budget",type=int,default=4096)
        a.add_argument("--quota",type=int,choices=(256,512,768,1024),default=512)
        a.add_argument("--rag",action="store_true",help="Anexa snapshot de conhecimento por papel")
        a.add_argument("--rag-lexical",action="store_true",help="Busca textual explícita, exige --rag")
        if action=="start":
            a.add_argument("--timeout",type=int,default=180)
            a.add_argument("--one-step",action="store_true")
    for action in ("show","audit","resume","recover","approve","reject"):
        a=orch.add_parser(action)
        a.add_argument("id",type=int)
        if action=="resume":
            a.add_argument("--timeout",type=int,default=180)
            a.add_argument("--one-step",action="store_true")
        if action=="recover":
            a.add_argument("--confirm-stopped",action="store_true",required=True)
        if action in ("approve","reject"):
            a.add_argument("--note",default="")
        if action=="approve":
            a.add_argument("--acknowledge-partial",action="store_true")
            a.add_argument("--require-quality",action="store_true",help="Exige gate estrutural aprovado")
            a.add_argument("--require-citations",action="store_true",help="Exige referências conhecidas por etapa")
    p=sub.add_parser("observe",help="Telemetria verificada e avaliação estrutural")
    obs=p.add_subparsers(dest="obs_action",required=True)
    obs.add_parser("registry")
    a=obs.add_parser("summary"); a.add_argument("--limit",type=int,default=100)
    obs.add_parser("metrics")
    for action in ("trace","evaluate","gate","otlp"):
        a=obs.add_parser(action); a.add_argument("id",type=int)
        if action=="otlp":
            a.add_argument("--send",action="store_true",help="Envia apenas métricas de span ao collector local")
    p=sub.add_parser("rag",help="Base de conhecimento local")
    kb=p.add_subparsers(dest="rag_action",required=True)
    kb.add_parser("status")
    a=kb.add_parser("index")
    a.add_argument("--workspace",type=Path,default=Path.cwd())
    a.add_argument("--file",action="append",help="Arquivo relativo revisado; repita para selecionar")
    a.add_argument("--embedding-model")
    a.add_argument("--confirm-reviewed",action="store_true",required=True)
    for action in ("search","evaluate"):
        a=kb.add_parser(action)
        if action=="search": a.add_argument("--query",required=True)
        a.add_argument("--top-k",type=int,default=3)
        a.add_argument("--lexical",action="store_true")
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
        if args.action == "ai":
            if args.ai_action == "models":
                print(json.dumps(models(), ensure_ascii=False, indent=2))
                return 0
            agents = AgentStore(args.db)
            if args.ai_action == "history":
                print(json.dumps(agents.history(), ensure_ascii=False, indent=2))
                return 0
            if args.ai_action in ("approve", "reject"):
                agents.decide(args.id, "APPROVED" if args.ai_action=="approve" else "REJECTED")
                print("Decisão registrada. Nenhuma execução ou alteração de arquivo.")
                return 0
            context = ""
            if bool(args.project) != bool(args.source):
                raise ValueError("Informe --project e --source juntos")
            if args.project:
                context = read_source(args.workspace, args.project, args.source)[:4000]
            if args.run_id is not None:
                record = Store(args.db).get(args.run_id)
                if record is None:
                    raise ValueError("Execução não encontrada")
                context = (context + "\nLOG: " + record["output"][-4000:])[-4000:]
            response = propose(args.model,args.mode,args.task,context,args.timeout)
            ident = agents.add(args.model,args.mode,args.task,context,response)
            print(json.dumps({"id":ident,"status":"PENDING","response":response,"review":"Nenhuma execução automática."},ensure_ascii=False,indent=2))
            return 0
        if args.action == "workflow":
            workflows = WorkflowStore(args.db)
            if args.workflow_action == "validate":
                result = validate(workflows, args.workspace, args.project,
                                  trusted=args.trusted, run=args.run, timeout=args.timeout)
                print(json.dumps(result, ensure_ascii=False, indent=2))
                return 0 if result["status"] == "PASS" else 1
            result = workflows.history() if args.workflow_action == "history" else workflows.get(args.id)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        if args.action == "sandbox":
            if args.sandbox_action == "analyze":
                result = sandbox.analyze(sandbox.snapshot(args.workspace,args.project))
                print(json.dumps(result,ensure_ascii=False,indent=2))
                return 0 if result["decision"] == "ALLOW" else 1
            storage = sandbox.SandboxStore(args.db)
            if args.sandbox_action == "history":
                print(json.dumps(storage.history(),ensure_ascii=False,indent=2))
                return 0
            result = sandbox.validate(storage,args.workspace,args.project,args.image,
                approved=args.approved,run=args.run,cpu=args.cpu,memory=args.memory,timeout=args.timeout)
            print(json.dumps(result,ensure_ascii=False,indent=2))
            return 0 if result["status"] == "PASS" else 1
        if args.action == "wasm":
            if args.wasm_action == "doctor":
                print(json.dumps(wasm.tools(),ensure_ascii=False,indent=2))
                return 0
            storage=wasm.WasmStore(args.db)
            if args.wasm_action == "history":
                print(json.dumps(storage.history(),ensure_ascii=False,indent=2))
                return 0
            result=wasm.validate(storage,args.workspace,trusted=args.trusted,compare=args.compare,timeout=args.timeout)
            print(json.dumps(result,ensure_ascii=False,indent=2))
            return 0 if result["status"]=="PASS" else 1
        if args.action=="rag":
            kb=rag.KnowledgeStore(args.db)
            action=args.rag_action
            if action=="status": result=kb.status()
            elif action=="index": result=kb.build(args.workspace,args.file or rag.DEFAULT_FILES,args.embedding_model)
            elif action=="search": result=kb.search(args.query,args.top_k,args.lexical)
            else: result=rag.benchmark(kb,args.top_k,args.lexical)
            print(json.dumps(result,ensure_ascii=False,indent=2))
            return 1 if action=="evaluate" and result["hit_rate"]<1 else 0
        if args.action=="observe":
            action=args.obs_action
            o=orchestration.OrchestrationStore(args.db)
            if action=="registry":
                result=observability.registry()
            elif action=="summary":
                result=observability.overview(o,args.limit)
            elif action=="metrics":
                print(observability.prometheus(o),end="")
                return 0
            else:
                record=observability.trace(o,args.id)
                if action=="trace": result=record
                elif action=="otlp":
                    result=observability.otlp(record)
                    if args.send: result=observability.send_otlp(result)
                else: result=record["quality"]
            print(json.dumps(result,ensure_ascii=False,indent=2))
            return 1 if action=="gate" and result["verdict"]!="PASS" else 0
        if args.action=="orchestrate":
            action=args.orch_action
            if action=="roles":
                print(json.dumps([{"role":role,"instruction":instruction} for role,instruction in orchestration.ROLES],ensure_ascii=False,indent=2))
                return 0
            o=orchestration.OrchestrationStore(args.db)
            if action=="history":
                result=o.history()
            elif action in ("create","start"):
                if bool(args.project)!=bool(args.source):
                    raise ValueError("Informe --project e --source juntos")
                context=""
                source=None
                if args.project:
                    original=read_source(args.workspace,args.project,args.source)
                    context=original[:3000]
                    source={"project":args.project,"file":args.source,"truncated":len(original)>3000}
                if args.rag_lexical and not args.rag:
                    raise ValueError("--rag-lexical exige --rag")
                knowledge=None
                if args.rag:
                    orchestration.make_state(args.model,args.task,context,source,args.budget,args.quota)
                    knowledge=rag.knowledge_snapshot(rag.KnowledgeStore(args.db),args.task,args.rag_lexical)
                ident=o.create(args.model,args.task,context,source,args.budget,args.quota,knowledge)
                result=orchestration.resume(o,ident,args.timeout,args.one_step) if action=="start" else o.public(o.get(ident))
            elif action=="resume":
                result=orchestration.resume(o,args.id,args.timeout,args.one_step)
            elif action=="audit":
                result=o.events(args.id)
            elif action=="show":
                result=o.public(o.get(args.id))
            elif action=="recover":
                o.recover(args.id,args.confirm_stopped)
                result=o.public(o.get(args.id))
            else:
                o.decide(args.id,"APPROVED" if action=="approve" else "REJECTED",args.note,getattr(args,"acknowledge_partial",False),getattr(args,"require_quality",False),getattr(args,"require_citations",False))
                result=o.public(o.get(args.id))
            print(json.dumps(result,ensure_ascii=False,indent=2))
            if action in ("start","resume") and result["status"] not in ("READY","PENDING_REVIEW","APPROVED"):
                return 1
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
