import json
import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from aegiscode.core import Store, invoke, policy, export_report

class CoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_policy_allow(self):
        self.assertEqual(policy("offline", ["Clock"])["decision"], "ALLOW")

    def test_policy_denies(self):
        self.assertEqual(policy("offline", ["Net", "Process"])["denied"], ["Net", "Process"])

    def test_policy_invalid(self):
        for profile,caps in [("unknown", []), ("offline", ["bad"])]:
            with self.assertRaises(ValueError):
                policy(profile,caps)

    def test_policy_deduplicate(self):
        self.assertEqual(policy("offline", ["Net", "Net"])["denied"], ["Net"])

    def test_command_allowlist(self):
        with self.assertRaises(ValueError):
            invoke("run", self.root)

    def test_missing_project(self):
        with self.assertRaises(ValueError):
            invoke("check", self.root/"missing")

    def test_invalid_timeout(self):
        with self.assertRaises(ValueError):
            invoke("check", self.root, 0)

    @patch("aegiscode.core.shutil.which", return_value=None)
    def test_missing_compiler(self, _):
        self.assertEqual(invoke("check", self.root)["status"], "UNAVAILABLE")

    @patch("aegiscode.core.subprocess.run")
    @patch("aegiscode.core.shutil.which", return_value="/fake/blood")
    def test_pass_and_args(self, _, run):
        run.return_value = subprocess.CompletedProcess([], 0, "ok")
        self.assertEqual(invoke("test", self.root)["status"], "PASS")
        self.assertEqual(run.call_args.args[0], ["/fake/blood", "test"])
        self.assertFalse(run.call_args.kwargs["shell"])

    @patch("aegiscode.core.subprocess.run")
    @patch("aegiscode.core.shutil.which", return_value="/fake/blood")
    def test_failure(self, _, run):
        run.return_value = subprocess.CompletedProcess([], 2, "bad")
        self.assertEqual(invoke("check", self.root)["status"], "FAIL")

    @patch("aegiscode.core.subprocess.run", side_effect=subprocess.TimeoutExpired("blood", 1, output=b"partial"))
    @patch("aegiscode.core.shutil.which", return_value="/fake/blood")
    def test_timeout(self, _, run):
        self.assertEqual(invoke("test", self.root)["status"], "TIMEOUT")

    @patch("aegiscode.core.subprocess.run", side_effect=OSError("bad executable"))
    @patch("aegiscode.core.shutil.which", return_value="/fake/blood")
    def test_error(self, _, run):
        self.assertEqual(invoke("test", self.root)["status"], "ERROR")

    @patch("aegiscode.core.shutil.which", return_value=None)
    def test_history_and_export(self, _):
        store=Store(self.root/"test.sqlite3")
        record=invoke("check", self.root)
        store.add(record)
        self.assertEqual(store.stats(), {"UNAVAILABLE":1})
        self.assertEqual(store.all()[0]["command"], "check")
        path=self.root/"report.json"
        export_report(store, path)
        self.assertEqual(json.loads(path.read_text())["runs"][0]["status"], "UNAVAILABLE")

    def test_connections_closed_after_each_operation(self):
        connections = []
        connect = sqlite3.connect

        def track(*args, **kwargs):
            db = connect(*args, **kwargs)
            connections.append(db)
            return db

        def assert_closed():
            for db in connections:
                with self.assertRaises(sqlite3.ProgrammingError):
                    db.execute("SELECT 1")

        try:
            with patch("aegiscode.core.sqlite3.connect", side_effect=track):
                store = Store(self.root / "closed.sqlite3")
                assert_closed()
                with patch("aegiscode.core.shutil.which", return_value=None):
                    store.add(invoke("check", self.root))
                assert_closed()
                store.all()
                assert_closed()
                store.stats()
                assert_closed()
                # Verify the exceptional path also closes the connection.
                with self.assertRaises(sqlite3.ProgrammingError):
                    store.add({})
                assert_closed()
                (self.root / "closed.sqlite3").unlink()
        finally:
            for db in connections:
                db.close()

if __name__ == "__main__":
    unittest.main()
