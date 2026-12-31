"""Read-only telemetry derived from verified orchestration checkpoints."""
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import math
import sqlite3
import statistics
import unicodedata
from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler

from .orchestration import ROLES

WINDOW = 100
POLICY_VERSION = "quality-v1"
STATES = ("READY", "RUNNING", "PAUSED", "PENDING_REVIEW", "APPROVED",
          "REJECTED", "BUDGET_EXHAUSTED", "AUDIT_INVALID")
CONTRACTS = {
    "planner": "Requisitos, critérios de aceitação e riscos; não escreva a implementação.",
    "blood_dev": "Proposta de código ou pseudocódigo identificado e limitações do compilador.",
    "qa": "Casos novos de fronteira, entrada, saída esperada e estratégia de validação.",
    "security": "Ameaças, capacidades, controles e riscos residuais; não repita a lista de testes.",
    "reviewer": "Contradições, lacunas e avaliação crítica das propostas; não as copie.",
    "supervisor": "Decisão proposta, divergências, pendências e próximos passos; não copie respostas.",
}


def registry():
    return [{"role": role, "instruction": instruction, "contract": CONTRACTS[role],
             "tools": [], "mode": "text_only", "human_approval": True} for role, instruction in ROLES]


def normalized(text):
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def evaluate(state):
    """Deterministic structural gate, never a correctness or safety certificate."""
    seen = {}
    findings = []
    rows = []
    for step in state["steps"]:
        role = step["role"]
        key = hashlib.sha256(normalized(step["text"]).encode()).hexdigest()
        duplicate = seen.get(key)
        if duplicate:
            findings.append({"code": "DUPLICATE", "role": role, "matches": duplicate})
        else:
            seen[key] = role
        if step["truncated"]:
            findings.append({"code": "TRUNCATED", "role": role})
        missing = step["input_tokens"] is None or step["output_tokens"] is None
        if missing:
            findings.append({"code": "USAGE_UNKNOWN", "role": role})
        rows.append({"role": role, "duration_ms": step["duration_ms"],
                     "input_tokens": step["input_tokens"], "output_tokens": step["output_tokens"],
                     "truncated": step["truncated"], "duplicate_of": duplicate})
    complete = [s["role"] for s in rows] == [role for role, _ in ROLES]
    if not complete:
        findings.append({"code": "INCOMPLETE"})
    return {"policy": POLICY_VERSION, "verdict": "PASS" if not findings else "FAIL",
            "completed": len(rows), "total_roles": len(ROLES), "findings": findings,
            "unique_responses": len(seen), "steps": rows,
            "semantic_quality": "NOT_EVALUATED"}


def snapshot(store, ident):
    # Same read transaction for verified state and events, including under concurrent writes.
    with closing(sqlite3.connect(store.path)) as db:
        db.execute("BEGIN")
        state, seq, head = store._load(db, ident)
        db.row_factory = sqlite3.Row
        events = [dict(row) for row in db.execute(
            "SELECT * FROM orchestration_events WHERE run_id=? ORDER BY seq", (ident,))]
    return state, events


def ns(value):
    moment = datetime.fromisoformat(value)
    if moment.tzinfo is None:
        raise ValueError("Timestamp sem fuso")
    delta = moment - datetime(1970, 1, 1, tzinfo=timezone.utc)
    return ((delta.days * 86400 + delta.seconds) * 10**9 + delta.microseconds * 1000)


def trace(store, ident):
    state, events = snapshot(store, ident)
    return trace_from_snapshot(ident, state, events)


def trace_from_snapshot(ident, state, events):
    # Stable trace/span IDs based on first audit digest, not a persistent machine identifier.
    trace_id = events[0]["event_digest"][:32]
    spans = []
    active = None
    completed = {s["role"]: s for s in state["steps"]}
    for event in events:
        action, _, role = event["event"].partition(":")
        if action == "CLAIM":
            active = (role, event)
        elif action in ("COMPLETED", "PAUSED", "RECOVERED") and active:
            active_role, claim = active
            start = ns(claim["created"])
            end = max(start, ns(event["created"]))
            step = completed.get(active_role) if action == "COMPLETED" else None
            spans.append({"role": active_role, "attempt_event": claim["seq"],
                          "span_id": claim["event_digest"][:16], "status": action,
                          "start_ns": str(start), "end_ns": str(end),
                          "duration_ms": step["duration_ms"] if step else None,
                          "input_tokens": step["input_tokens"] if step else None,
                          "output_tokens": step["output_tokens"] if step else None})
            active = None
    from .rag import citation_report
    knowledge=state.get("knowledge")
    rag_metrics=({"mode":knowledge["mode"],"duration_ms":knowledge["duration_ms"],
                  "embedding_input_tokens":knowledge["embedding_input_tokens"],
                  "embedding_unknown_batches":knowledge["embedding_unknown_batches"],
                  "citations":citation_report(state)} if knowledge else None)
    return {"rag":rag_metrics,"id": ident, "trace_id": trace_id, "status": state["status"],
            "audit_events": len(events), "active_role": active[0] if active else None,
            "spans":spans, "quality":evaluate(state), "reserved":state["reserved"],
            "budget":state["budget"], "attempts":state["attempts"],
            "reported_input_tokens":state["reported_input_tokens"],
            "reported_output_tokens":state["reported_output_tokens"],
            "unknown_usage":state["unknown_usage"]}


def overview(store, limit=WINDOW):
    if type(limit) is not int or not 1 <= limit <= WINDOW:
        raise ValueError("Janela deve estar entre 1 e 100")
    with closing(sqlite3.connect(store.path)) as db:
        db.execute("BEGIN")
        ids = [row[0] for row in db.execute("SELECT id FROM orchestration_runs ORDER BY id DESC LIMIT ?", (limit,))]
        records = []
        invalid = 0
        for ident in ids:
            try:
                state, _, _ = store._load(db, ident)
                records.append((state, evaluate(state)))
            except (ValueError, KeyError, TypeError):
                invalid += 1
    states = {status: 0 for status in STATES}
    states["AUDIT_INVALID"] = invalid
    roles = []
    for role, _ in ROLES:
        items = [step for _, ev in records for step in ev["steps"] if step["role"] == role]
        durations = sorted(s["duration_ms"] for s in items)
        roles.append({"role": role, "completed":len(items),
                      "mean_ms":round(statistics.mean(durations), 2) if durations else None,
                      "p95_ms":durations[math.ceil(len(durations)*.95)-1] if durations else None,
                      "reported_input_tokens":sum(s["input_tokens"] or 0 for s in items),
                      "reported_output_tokens":sum(s["output_tokens"] or 0 for s in items),
                      "duplicates":sum(s["duplicate_of"] is not None for s in items),
                      "truncated":sum(s["truncated"] for s in items),
                      "unknown_usage":sum(s["input_tokens"] is None or s["output_tokens"] is None for s in items)})
    for state, _ in records:
        states[state["status"]] += 1
    return {"window":limit, "runs":len(ids), "verified":len(records), "states":states,
            "quality_pass":sum(ev["verdict"]=="PASS" for _,ev in records),
            "quality_fail":sum(ev["verdict"]=="FAIL" for _,ev in records),
            "attempts":sum(s["attempts"] for s,_ in records),
            "reserved":sum(s["reserved"] for s,_ in records), "roles":roles}


def prometheus(store):
    data = overview(store)
    lines = []
    def metric(name, help_text, values):
        full = "aegiscode_window_" + name
        lines.extend([f"# HELP {full} {help_text}", f"# TYPE {full} gauge"])
        for label, value in values:
            if value is not None:
                lines.append(f"{full}{label} {value}")
    metric("runs", "Runs in the latest 100 checkpoint window", [("",data["runs"])])
    metric("run_status", "Runs by state in window", [(f'{{status="{s}"}}',v) for s,v in data["states"].items()])
    metric("quality", "Structural gate verdict on verified runs", [('{verdict="PASS"}',data["quality_pass"]),('{verdict="FAIL"}',data["quality_fail"])])
    metric("reserved_output_tokens", "Reserved output tokens in verified window", [("",data["reserved"])])
    metric("attempts", "Reserved attempts in verified window", [("",data["attempts"])])
    for key in ("completed","mean_ms","p95_ms","reported_input_tokens","reported_output_tokens","duplicates","truncated","unknown_usage"):
        metric("agent_"+key, "Agent "+key+" in verified window", [(f'{{role="{r["role"]}"}}',r[key]) for r in data["roles"]])
    return "\n".join(lines)+"\n"


def otlp(record):
    def attr(key, value):
        return {"key":key,"value":{"intValue":str(value)} if type(value) is int else {"stringValue":str(value)}}
    spans = []
    for item in record["spans"]:
        attrs = [attr("aegiscode.run_id",record["id"]),attr("aegiscode.role",item["role"]),
                 attr("aegiscode.attempt_event",item["attempt_event"]),attr("aegiscode.outcome",item["status"])]
        for key in ("duration_ms","input_tokens","output_tokens"):
            if item[key] is not None:
                attrs.append(attr("aegiscode."+key,item[key]))
        spans.append({"traceId":record["trace_id"],"spanId":item["span_id"],"name":"agent."+item["role"],
                      "kind":1,"startTimeUnixNano":item["start_ns"],"endTimeUnixNano":item["end_ns"],
                      "attributes":attrs,"status":{"code":1 if item["status"]=="COMPLETED" else 2}})
    if spans:
        root_id=hashlib.sha256((record["trace_id"]+"root").encode()).hexdigest()[:16]
        for span in spans:
            span["parentSpanId"]=root_id
        spans.insert(0,{"traceId":record["trace_id"],"spanId":root_id,
                       "name":"orchestration.audit_replay","kind":1,
                       "startTimeUnixNano":str(min(int(s["startTimeUnixNano"]) for s in spans)),
                       "endTimeUnixNano":str(max(int(s["endTimeUnixNano"]) for s in spans)),
                       "attributes":[attr("aegiscode.run_id",record["id"]),attr("aegiscode.reconstructed", "true")],
                       "status":{"code":0}})
    return {"resourceSpans":[{"resource":{"attributes":[attr("service.name","aegiscode-lab")]},
             "scopeSpans":[{"scope":{"name":"aegiscode.audit-replay","version":"0.8.0"},"spans":spans}]}]}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def send_otlp(payload):
    # Explicit operator action only; no environment endpoints, proxies, redirects or text.
    spans = payload["resourceSpans"][0]["scopeSpans"][0]["spans"]
    if not spans:
        raise ValueError("Nenhuma etapa encerrada para exportar")
    request = Request("http://127.0.0.1:4318/v1/traces",
                      data=json.dumps(payload).encode(), headers={"Content-Type":"application/json"})
    with build_opener(ProxyHandler({}),NoRedirect()).open(request, timeout=10) as response:
        raw = response.read(65537)
        if len(raw) > 65536:
            raise ValueError("Resposta do collector muito grande")
        result = json.loads(raw or b"{}")
        if not isinstance(result,dict) or not isinstance(result.get("partialSuccess",{}),dict):
            raise ValueError("Resposta OTLP inválida")
        partial = result.get("partialSuccess", {})
        if int(partial.get("rejectedSpans",0)):
            raise ValueError("Collector rejeitou spans")
        return {"status":"SENT","spans":len(spans),"warning":bool(partial.get("errorMessage"))}
