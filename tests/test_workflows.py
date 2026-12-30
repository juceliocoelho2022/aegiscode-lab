import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from aegiscode.workflows import WorkflowStore, validate, fingerprint

class WorkflowTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.project = self.root / "demo"
        self.project.mkdir()
        (self.project / "package.blood").write_text("Package {}")
        self.source = self.project / "main.blood"
        self.source.write_text("namespace demo")
        self.store = WorkflowStore(self.root / "history.sqlite3")

    def record(self, command, project, timeout, trusted=True, status="PASS"):
        return dict(created="now", command=command, project=str(project), status=status,
                    exit_code=0 if status == "PASS" else 1, duration_ms=1, output="test")

    @patch("aegiscode.workflows.invoke")
    def test_pass_without_run(self, invoke):
        invoke.side_effect = self.record
        result = validate(self.store, self.root, "demo", trusted=True)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual([s["command"] for s in result["steps"]], ["check", "test"])
        self.assertEqual(len(self.store.runs.all()), 2)
        self.assertEqual(self.store.history(), [result])

    @patch("aegiscode.workflows.invoke")
    def test_run_after_pass(self, invoke):
        invoke.side_effect = self.record
        result = validate(self.store, self.root,"demo", trusted=True, run=True)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual([s["command"] for s in result["steps"]], ["check","test","run"])
        for step in result["steps"]:
            self.assertEqual(self.store.runs.get(step["run_id"])["command"], step["command"])
        self.assertIsNotNone(result["finished"])

    @patch("aegiscode.workflows.invoke")
    def test_fail_fast(self, invoke):
        for failure in ("FAIL", "UNAVAILABLE", "TIMEOUT", "ERROR"):
            invoke.reset_mock()
            invoke.side_effect = lambda c,p,t,**kw: self.record(c,p,t,status=failure)
            result = validate(self.store, self.root, "demo", trusted=True, run=True)
            self.assertEqual(result["status"], "FAIL")
            self.assertEqual([s["status"] for s in result["steps"]], [failure,"SKIPPED","SKIPPED"])
            self.assertEqual(invoke.call_count, 1)

    @patch("aegiscode.workflows.invoke")
    def test_failed_test_skips_run(self, invoke):
        invoke.side_effect = lambda c,p,t,**kw: self.record(c,p,t,status="FAIL" if c=="test" else "PASS")
        result = validate(self.store,self.root,"demo",trusted=True,run=True)
        self.assertEqual([s["status"] for s in result["steps"]], ["PASS","FAIL","SKIPPED"])

    @patch("aegiscode.workflows.invoke")
    def test_changed_sources_block(self, invoke):
        def mutate(c,p,t,**kw):
            self.source.write_text("changed")
            return self.record(c,p,t)
        invoke.side_effect = mutate
        result = validate(self.store,self.root,"demo",trusted=True,run=True)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(invoke.call_count, 1)
        self.assertEqual(result["steps"][1]["status"],"SKIPPED")

    @patch("aegiscode.workflows.invoke", side_effect=KeyboardInterrupt)
    def test_interrupt(self, invoke):
        result = validate(self.store,self.root,"demo",trusted=True,run=True)
        self.assertEqual(result["status"],"INTERRUPTED")
        self.assertEqual(result["steps"][0]["status"],"INTERRUPTED")
        self.assertIsNone(result["steps"][0]["run_id"])

    @patch("aegiscode.workflows.invoke")
    def test_untrusted(self, invoke):
        with self.assertRaises(ValueError):
            validate(self.store,self.root,"demo")
        invoke.assert_not_called()
        self.assertEqual(self.store.history(),[])

    def test_invalid_timeout(self):
        with self.assertRaises(ValueError):
            validate(self.store,self.root,"demo",trusted=True,timeout=0)

    def test_invalid_project(self):
        for name in ("../demo","missing"):
            with self.assertRaises(ValueError):
                validate(self.store,self.root,name,trusted=True)

    def test_fingerprint_changes(self):
        before=fingerprint(self.root,"demo")
        self.source.write_text("new")
        self.assertNotEqual(before,fingerprint(self.root,"demo"))
        after=fingerprint(self.root,"demo")
        (self.project/"another.blood").write_text("new")
        self.assertNotEqual(after,fingerprint(self.root,"demo"))

    def test_compiler_cache_ignored(self):
        before = fingerprint(self.root,"demo")
        (self.project/".blood").mkdir()
        self.assertEqual(before,fingerprint(self.root,"demo"))

    def test_links_rejected(self):
        try:
            (self.project/"link.blood").symlink_to(self.source)
        except OSError:
            self.skipTest("Symlink não permitido neste ambiente")
        with self.assertRaises(ValueError):
            fingerprint(self.root,"demo")

    def test_oversize_rejected(self):
        self.source.write_bytes(b"x"*262145)
        with self.assertRaises(ValueError):
            fingerprint(self.root,"demo")

    def test_missing_workflow(self):
        with self.assertRaises(ValueError):
            self.store.get(999)

    def test_finished_cannot_update(self):
        ident,steps=self.store.start(self.project,"abc",False)
        self.store.update(ident,steps,"FAIL")
        with self.assertRaises(ValueError):
            self.store.update(ident,steps,"PASS")
