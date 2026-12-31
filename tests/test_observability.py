import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch, MagicMock

from aegiscode import orchestration as o, observability as obs


class ObservabilityTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store=o.OrchestrationStore(Path(tmp.name)/"test.sqlite3")
        self.ident=self.store.create("qwen2.5:3b","SECRET TASK","SECRET SOURCE")

    def complete(self, texts=None, *, truncated=False, unknown=False):
        for i,(role,_) in enumerate(o.ROLES):
            state,_,token=self.store.claim(self.ident)
            self.store.finish(self.ident,token,dict(text=texts[i] if texts else "answer "+role,
                    input_tokens=None if unknown else 100+i,
                    output_tokens=50+i,truncated=truncated,duration_ms=1000+i*100,
                    done_reason="length" if truncated else "stop"))

    def test_registry(self):
        self.assertEqual([r["role"] for r in obs.registry()],[r for r,_ in o.ROLES])
        self.assertEqual(len({r["contract"] for r in obs.registry()}),6)
        self.assertTrue(all(not r["tools"] and r["human_approval"] for r in obs.registry()))

    def test_empty_gate(self):
        ev=obs.trace(self.store,self.ident)["quality"]
        self.assertEqual(ev["findings"],[{"code":"INCOMPLETE"}])
        self.assertEqual(ev["verdict"],"FAIL")

    def test_good_gate(self):
        self.complete()
        result=obs.trace(self.store,self.ident)
        self.assertEqual(result["quality"]["verdict"],"PASS")
        self.assertEqual(result["quality"]["semantic_quality"],"NOT_EVALUATED")
        self.assertEqual(result["quality"]["unique_responses"],6)

    def test_actual_pattern_duplicates(self):
        self.complete(["plan","dev","qa","same","same","same"])
        ev=obs.trace(self.store,self.ident)["quality"]
        self.assertEqual(ev["unique_responses"],4)
        self.assertEqual(ev["findings"],[{"code":"DUPLICATE","role":"reviewer","matches":"security"},
                                         {"code":"DUPLICATE","role":"supervisor","matches":"security"}])

    def test_unicode_whitespace_duplicates(self):
        self.complete(["A  b","Ａ\nB","c","d","e","f"])
        self.assertEqual(obs.trace(self.store,self.ident)["quality"]["steps"][1]["duplicate_of"],"planner")

    def test_truncated(self):
        self.complete(truncated=True)
        self.assertEqual([f["code"] for f in obs.trace(self.store,self.ident)["quality"]["findings"]],["TRUNCATED"]*6)

    def test_unknown_usage(self):
        self.complete(unknown=True)
        self.assertEqual([f["code"] for f in obs.trace(self.store,self.ident)["quality"]["findings"]],["USAGE_UNKNOWN"]*6)
        self.assertEqual(obs.overview(self.store)["roles"][0]["unknown_usage"],1)

    def test_quality_gate_approval(self):
        self.complete()
        self.store.decide(self.ident,"APPROVED","reviewed",require_quality=True)
        self.assertTrue(self.store.get(self.ident)["decision"]["quality_required"])

    def test_quality_gate_blocks(self):
        self.complete(["repeat"]*6)
        with self.assertRaisesRegex(ValueError,"Quality gate"):
            self.store.decide(self.ident,"APPROVED",require_quality=True)
        self.assertEqual(self.store.get(self.ident)["status"],"PENDING_REVIEW")

    def test_legacy_manual_approval(self):
        self.complete(["repeat"]*6)
        self.store.decide(self.ident,"APPROVED","manual")
        self.assertFalse(self.store.get(self.ident)["decision"]["quality_required"])

    def test_overview(self):
        self.complete()
        data=obs.overview(self.store)
        self.assertEqual(data["quality_pass"],1)
        self.assertEqual(data["states"]["PENDING_REVIEW"],1)
        self.assertEqual(data["reserved"],3072)
        self.assertEqual(data["roles"][5]["mean_ms"],1500)
        self.assertEqual(data["roles"][5]["p95_ms"],1500)
        self.assertEqual(data["roles"][5]["reported_output_tokens"],55)

    def test_window_limit(self):
        self.complete()
        self.store.create("qwen","next")
        data=obs.overview(self.store,1)
        self.assertEqual((data["runs"],data["quality_pass"],data["quality_fail"]),(1,0,1))
        for limit in (0,101,True):
            with self.assertRaises(ValueError): obs.overview(self.store,limit)

    def test_tampered_excluded(self):
        self.complete()
        with closing(sqlite3.connect(self.store.path)) as db,db:
            db.execute("UPDATE orchestration_events SET event='BAD' WHERE seq=1")
        data=obs.overview(self.store)
        self.assertEqual(data["states"]["AUDIT_INVALID"],1)
        self.assertEqual(data["verified"],0)
        self.assertEqual(data["reserved"],0)
        with self.assertRaises(ValueError):obs.trace(self.store,self.ident)

    def test_live_and_recovered_attempt(self):
        _,_,token=self.store.claim(self.ident)
        live=obs.trace(self.store,self.ident)
        self.assertEqual(live["active_role"],"planner")
        self.assertEqual(live["spans"],[])
        self.store.recover(self.ident,True)
        self.complete()
        trace=obs.trace(self.store,self.ident)
        self.assertEqual(len(trace["spans"]),7)
        self.assertEqual(trace["spans"][0]["status"],"RECOVERED")
        self.assertIsNone(trace["spans"][0]["duration_ms"])
        self.assertEqual(trace["attempts"],7)

    def test_paused_attempt(self):
        _,_,token=self.store.claim(self.ident)
        self.store.finish(self.ident,token,error="SECRET ERROR")
        trace=obs.trace(self.store,self.ident)
        self.assertEqual(trace["spans"][0]["status"],"PAUSED")
        self.assertNotIn("SECRET",json.dumps(trace))

    def test_trace_privacy(self):
        self.complete(["SECRET RESPONSE "+str(i) for i in range(6)])
        trace=obs.trace(self.store,self.ident)
        self.assertNotIn("SECRET",json.dumps(trace))
        self.assertEqual(len(trace["trace_id"]),32)
        self.assertEqual(len({s["span_id"] for s in trace["spans"]}),6)
        self.assertTrue(all(int(s["end_ns"])>=int(s["start_ns"]) for s in trace["spans"]))
        self.assertEqual(trace,obs.trace(self.store,self.ident))

    def test_metrics(self):
        self.complete()
        output=obs.prometheus(self.store)
        self.assertIn('# TYPE aegiscode_window_runs gauge',output)
        self.assertIn('aegiscode_window_agent_mean_ms{role="planner"} 1000',output)
        self.assertNotIn("SECRET",output)
        self.assertNotIn("qwen",output)
        self.assertTrue(output.endswith("\n"))

    def test_empty_metrics_no_fake_latency(self):
        output=obs.prometheus(self.store)
        self.assertNotIn('aegiscode_window_agent_mean_ms{role=',output)
        self.assertIn('aegiscode_window_agent_completed{role="planner"} 0',output)

    def test_otlp(self):
        self.complete()
        payload=obs.otlp(obs.trace(self.store,self.ident))
        spans=payload["resourceSpans"][0]["scopeSpans"][0]["spans"]
        self.assertEqual(len(spans),7)
        self.assertEqual(spans[1]["parentSpanId"],spans[0]["spanId"])
        self.assertEqual(spans[1]["status"]["code"],1)
        self.assertNotIn("SECRET",json.dumps(payload))

    def test_otlp_empty(self):
        with self.assertRaises(ValueError):
            obs.send_otlp(obs.otlp(obs.trace(self.store,self.ident)))

    @patch("aegiscode.observability.build_opener")
    def test_otlp_send_local(self,opener):
        self.complete()
        response=opener.return_value.open.return_value.__enter__.return_value
        response.read.return_value=b'{}'
        payload=obs.otlp(obs.trace(self.store,self.ident))
        self.assertEqual(obs.send_otlp(payload)["spans"],7)
        request=opener.return_value.open.call_args.args[0]
        self.assertEqual(request.full_url,"http://127.0.0.1:4318/v1/traces")
        self.assertEqual(request.get_method(),"POST")
        self.assertEqual(opener.call_args.args[0].proxies,{})
        self.assertIsInstance(opener.call_args.args[1],obs.NoRedirect)

    @patch("aegiscode.observability.build_opener")
    def test_otlp_partial_rejection(self,opener):
        self.complete()
        opener.return_value.open.return_value.__enter__.return_value.read.return_value=b'{"partialSuccess":{"rejectedSpans":"1"}}'
        with self.assertRaises(ValueError):
            obs.send_otlp(obs.otlp(obs.trace(self.store,self.ident)))

    def test_cli_gate_exit_codes(self):
        command=[sys.executable,"-m","aegiscode","--db",str(self.store.path),"observe","gate",str(self.ident)]
        failed=subprocess.run(command, capture_output=True, encoding="utf-8",env={**os.environ,"PYTHONUTF8":"1"})
        self.assertEqual(failed.returncode,1)
        self.assertEqual(json.loads(failed.stdout)["verdict"],"FAIL")
        self.complete()
        passed=subprocess.run(command,capture_output=True,encoding="utf-8",env={**os.environ,"PYTHONUTF8":"1"})
        self.assertEqual(passed.returncode,0)
        self.assertEqual(json.loads(passed.stdout)["verdict"],"PASS")

    def test_p95_multiple_samples(self):
        self.complete()
        for value in (2000,3000,4000):
            ident=self.store.create("qwen","task")
            _,_,token=self.store.claim(ident)
            self.store.finish(ident,token,dict(text="other",duration_ms=value,input_tokens=1,
                output_tokens=1,truncated=False,done_reason="stop"))
        role=obs.overview(self.store)["roles"][0]
        self.assertEqual(role["mean_ms"],2500)
        self.assertEqual(role["p95_ms"],4000)

    def test_no_redirect(self):
        self.assertIsNone(obs.NoRedirect().redirect_request(None,None,302,None,None,"https://example.com"))

if __name__=="__main__":
    unittest.main()
