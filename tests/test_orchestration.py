import json
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from aegiscode import orchestration as o

def reply(text="Proposta revisável.", truncated=False, output=50, prompt=100):
    return dict(text=text,truncated=truncated,output_tokens=output,input_tokens=prompt,
                duration_ms=20,done_reason="length" if truncated else "stop")

class OrchestrationTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/"db.sqlite3"
        self.store=o.OrchestrationStore(self.path)
        self.ident=self.store.create("qwen2.5:3b","Revisar","namespace demo",budget=4096)
    def test_create(self):
        state=self.store.get(self.ident)
        self.assertEqual(state["status"],"READY")
        self.assertEqual(state["context_sha256"],o.text_hash("namespace demo"))
        self.assertEqual(state["audit_events"],1)
        self.assertEqual(self.store.history()[0]["completed"],0)
    def test_invalid_model(self):
        for model in ("qwen-cloud","--flag","https://x?x",""):
            with self.assertRaises(ValueError):self.store.create(model,"task")
    def test_invalid_task_context(self):
        for task,context in (("",""),("x"*1501,""),("task","x"*3001)):
            with self.assertRaises(ValueError):self.store.create("qwen",task,context)
    def test_invalid_limits(self):
        for budget,quota in [(512,512),(9000,512),(4096,123),(4096,True)]:
            with self.assertRaises(ValueError):self.store.create("qwen","task",budget=budget,quota=quota)
    def test_claim_charges_before_call(self):
        state,role,token=self.store.claim(self.ident)
        self.assertEqual(role,"planner")
        self.assertEqual(state["reserved"],512)
        self.assertEqual(self.store.get(self.ident)["status"],"RUNNING")
        self.assertEqual(self.store.get(self.ident)["active"]["token"],token)
        with self.assertRaises(ValueError):self.store.claim(self.ident)
    def test_concurrent_claim(self):
        def claim():
            try:
                return self.store.claim(self.ident)[1]
            except ValueError:
                return None
        with ThreadPoolExecutor(max_workers=2) as pool:
            result=list(pool.map(lambda _:claim(), range(2)))
        self.assertCountEqual(result,["planner",None])
        self.assertEqual(self.store.get(self.ident)["reserved"],512)
    def test_finish_stale_token(self):
        _,_,token=self.store.claim(self.ident)
        with self.assertRaises(ValueError):self.store.finish(self.ident,"wrong",reply())
        self.store.finish(self.ident,token,reply())
        self.assertEqual(self.store.get(self.ident)["status"],"READY")
    @patch("aegiscode.orchestration.ask",return_value=reply())
    def test_full_sequence(self,ask):
        result=o.resume(self.store,self.ident)
        self.assertEqual(result["status"],"PENDING_REVIEW")
        self.assertEqual([s["role"] for s in result["steps"]],[r for r,_ in o.ROLES])
        self.assertEqual(result["reserved"],3072)
        self.assertEqual(result["reported_output_tokens"],300)
        self.assertEqual(result["reported_input_tokens"],600)
        self.assertEqual(result["audit_events"],13)
        self.assertEqual(ask.call_count,6)
        for idx,call in enumerate(ask.call_args_list):
            self.assertEqual(len(call.args[0]["steps"]),idx)
            self.assertEqual(call.args[0]["reserved"],(idx+1)*512)
    @patch("aegiscode.orchestration.ask",return_value=reply())
    def test_one_step_and_restart(self,ask):
        r=o.resume(self.store,self.ident,one_step=True)
        self.assertEqual(r["completed"],1)
        second=o.OrchestrationStore(self.path)
        r=o.resume(second,self.ident)
        self.assertEqual(r["status"],"PENDING_REVIEW")
        self.assertEqual(ask.call_count,6)
        self.assertEqual(ask.call_args_list[1].args[1],"blood_dev")
    @patch("aegiscode.orchestration.ask",side_effect=[reply(),ValueError("offline"),reply(),reply(),reply(),reply(),reply()])
    def test_pause_retry(self,ask):
        r=o.resume(self.store,self.ident)
        self.assertEqual(r["status"],"PAUSED")
        self.assertEqual(r["completed"],1)
        self.assertEqual(r["reserved"],1024)
        r=o.resume(self.store,self.ident)
        self.assertEqual(r["status"],"PENDING_REVIEW")
        self.assertEqual(r["reserved"],3584)
        self.assertEqual(ask.call_args_list[2].args[1],"blood_dev")
    @patch("aegiscode.orchestration.ask",side_effect=ValueError("unavailable"))
    def test_budget_fail_closed(self,ask):
        ident=self.store.create("qwen","task",budget=1536,quota=256)
        for _ in range(6):
            self.assertEqual(o.resume(self.store,ident)["status"],"PAUSED")
        r=o.resume(self.store,ident)
        self.assertEqual(r["status"],"BUDGET_EXHAUSTED")
        self.assertEqual(r["reserved"],1536)
        self.assertEqual(ask.call_count,6)
    @patch("aegiscode.orchestration.ask",side_effect=KeyboardInterrupt)
    def test_interrupt(self,ask):
        r=o.resume(self.store,self.ident)
        self.assertEqual(r["status"],"PAUSED")
        self.assertEqual(r["reserved"],512)
    def test_recovery_invalidates_claim(self):
        _,_,token=self.store.claim(self.ident)
        with self.assertRaises(ValueError):self.store.recover(self.ident)
        self.store.recover(self.ident,confirmed=True)
        state=self.store.get(self.ident)
        self.assertEqual(state["status"],"PAUSED")
        self.assertEqual(state["reserved"],512)
        with self.assertRaises(ValueError):self.store.finish(self.ident,token,reply())
        _,role,new_token=self.store.claim(self.ident)
        self.assertEqual(role,"planner")
        self.assertNotEqual(token,new_token)
    def test_recover_idle_refused(self):
        with self.assertRaises(ValueError):self.store.recover(self.ident,confirmed=True)
    def test_decision_before_review_refused(self):
        with self.assertRaises(ValueError):self.store.decide(self.ident,"APPROVED")
    @patch("aegiscode.orchestration.ask",return_value=reply())
    def test_approve_once(self,ask):
        o.resume(self.store,self.ident)
        self.store.decide(self.ident,"APPROVED","revisado")
        self.assertEqual(self.store.get(self.ident)["decision"]["note"],"revisado")
        with self.assertRaises(ValueError):self.store.decide(self.ident,"REJECTED")
        self.assertEqual(o.resume(self.store,self.ident)["status"],"APPROVED")
        self.assertEqual(ask.call_count,6)
    @patch("aegiscode.orchestration.ask",return_value=reply(truncated=True))
    def test_partial_approval_requires_ack(self,ask):
        o.resume(self.store,self.ident)
        with self.assertRaises(ValueError):self.store.decide(self.ident,"APPROVED")
        self.store.decide(self.ident,"APPROVED",acknowledge_partial=True)
        self.assertTrue(self.store.get(self.ident)["decision"]["acknowledged_partial"])
    @patch("aegiscode.orchestration.ask",return_value=reply(truncated=True))
    def test_reject_partial(self,ask):
        o.resume(self.store,self.ident)
        self.store.decide(self.ident,"REJECTED")
        self.assertEqual(self.store.get(self.ident)["status"],"REJECTED")
    @patch("aegiscode.orchestration.ask",return_value=reply(output=None,prompt=None))
    def test_missing_usage_explicit(self,ask):
        r=o.resume(self.store,self.ident,one_step=True)
        self.assertEqual(r["unknown_usage"],1)
        self.assertEqual(r["reported_output_tokens"],0)
        self.assertEqual(r["reserved"],512)
    @patch("aegiscode.orchestration.ask",return_value=reply(output=999))
    def test_over_quota_pauses(self,ask):
        r=o.resume(self.store,self.ident)
        self.assertEqual(r["status"],"PAUSED")
        self.assertEqual(r["completed"],0)
        self.assertEqual(r["reserved"],512)
    def test_state_tamper(self):
        with closing(sqlite3.connect(self.path)) as db,db:
            s=json.loads(db.execute("SELECT state FROM orchestration_runs WHERE id=?",(self.ident,)).fetchone()[0])
            s["budget"]=99999
            db.execute("UPDATE orchestration_runs SET state=? WHERE id=?",(json.dumps(s),self.ident))
        with self.assertRaises(ValueError):self.store.get(self.ident)
        self.assertEqual(self.store.history()[0]["status"],"AUDIT_INVALID")
    def test_event_tamper(self):
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute("UPDATE orchestration_events SET event='ALTERED' WHERE run_id=?",(self.ident,))
        with self.assertRaises(ValueError):self.store.events(self.ident)
    def test_public_hides_raw_context_and_claim_token(self):
        self.store.claim(self.ident)
        r=self.store.public(self.store.get(self.ident))
        self.assertNotIn("context",r)
        self.assertNotIn("active",r)
        self.assertEqual(r["active_role"],"planner")
    @patch("aegiscode.orchestration.models",return_value=["qwen2.5:3b"])
    @patch("aegiscode.orchestration.request_json")
    def test_ollama_protocol(self,request,models):
        state,role,_=self.store.claim(self.ident)
        request.return_value={"message":{"content":"resposta"},"done":True,"eval_count":12,
                              "prompt_eval_count":24,"done_reason":"stop"}
        result=o.ask(state,role,30)
        self.assertEqual(result["output_tokens"],12)
        path,payload=request.call_args.args
        self.assertEqual(path,"/api/chat")
        self.assertFalse(payload["stream"])
        self.assertEqual(payload["options"]["num_predict"],512)
        self.assertNotIn("tools",payload)
        self.assertEqual(payload["keep_alive"],0)
        self.assertIn("dados não confiáveis",payload["messages"][0]["content"])
    @patch("aegiscode.orchestration.models",return_value=["qwen2.5:3b"])
    @patch("aegiscode.orchestration.request_json",return_value={"message":{"content":"text","tool_calls":[{}]},"done":True})
    def test_tool_calls_rejected(self,request,models):
        state,role,_=self.store.claim(self.ident)
        with self.assertRaises(ValueError):o.ask(state,role,30)
    @patch("aegiscode.orchestration.models",return_value=[])
    @patch("aegiscode.orchestration.request_json")
    def test_uninstalled_model(self,request,models):
        state,role,_=self.store.claim(self.ident)
        with self.assertRaises(ValueError):o.ask(state,role,30)
        request.assert_not_called()
    @patch("aegiscode.orchestration.models",return_value=["qwen2.5:3b"])
    @patch("aegiscode.orchestration.request_json")
    def test_length_reason_recorded(self,request,models):
        state,role,_=self.store.claim(self.ident)
        request.return_value={"message":{"content":"parcial"},"done":True,"done_reason":"length","eval_count":512}
        self.assertTrue(o.ask(state,role,30)["truncated"])
    def test_bad_response_metrics(self):
        for response in (reply(output=-1),reply(prompt=True),reply(text=""),{**reply(),"duration_ms":-1}):
            with self.assertRaises(ValueError):o.validate_reply(response,512)
    def test_timeout_validation(self):
        with self.assertRaises(ValueError):o.resume(self.store,self.ident,0)
