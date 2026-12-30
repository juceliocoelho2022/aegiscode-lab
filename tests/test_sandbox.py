import io
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch
from aegiscode import sandbox as sb

IMAGE = "sha256:" + "a"*64

def configuration():
    return {"Image":IMAGE,"Config":{"User":"10001:10001"},"HostConfig":{
        "NetworkMode":"none","ReadonlyRootfs":True,"Privileged":False,"CapDrop":["ALL"],
        "Memory":1024*1024*1024,"MemorySwap":1024*1024*1024,"NanoCpus":1000000000,
        "PidsLimit":128,"SecurityOpt":["no-new-privileges=true"],"Tmpfs":{"/work":"","/tmp":""}}}

def proc(out="", rc=0, err=""):
    return subprocess.CompletedProcess([], rc, out, err)

class SandboxTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.p=self.root/"demo"
        self.p.mkdir()
        (self.p/"package.blood").write_text("Package {}")
        (self.p/"main.blood").write_text("namespace demo\nneeds { std.sys.Stdio }")
        self.store=sb.SandboxStore(self.root/"db.sqlite3")
    def test_snapshot_excludes_secrets(self):
        (self.p/"secret.txt").write_text("secret")
        (self.p/".blood").mkdir()
        self.assertEqual(set(sb.snapshot(self.root,"demo")),{"package.blood","main.blood"})
    def test_snapshot_size(self):
        (self.p/"large.blood").write_bytes(b"x"*262145)
        with self.assertRaises(ValueError): sb.snapshot(self.root,"demo")
    def test_snapshot_project_invalid(self):
        for name in ("../demo","missing"):
            with self.assertRaises(ValueError): sb.snapshot(self.root,name)
    def test_snapshot_symlink(self):
        try: (self.p/"linked.blood").symlink_to(self.p/"main.blood")
        except OSError: self.skipTest("Symlink indisponível")
        with self.assertRaises(ValueError): sb.snapshot(self.root,"demo")
    def test_snapshot_manifest(self):
        (self.p/"package.blood").unlink()
        with self.assertRaises(ValueError): sb.snapshot(self.root,"demo")
    def test_archive_deterministic(self):
        files=sb.snapshot(self.root,"demo")
        a=sb.archive(files)
        self.assertEqual(a,sb.archive(dict(reversed(list(files.items())))))
        with tarfile.open(fileobj=io.BytesIO(a)) as tar:
            self.assertEqual(set(tar.getnames()),set(files))
            self.assertTrue(all(m.isfile() for m in tar))
    def test_archive_traversal(self):
        with self.assertRaises(ValueError): sb.archive({"../bad.blood":b"x"})
    def test_analysis(self):
        result=sb.analyze({"main.blood":b'// std.sys.Net\n"std.sys.Process"\nstd.sys.Stdio'})
        self.assertEqual(result["decision"],"ALLOW")
        self.assertEqual(result["requested"],["Stdio"])
    def test_analysis_deny(self):
        result=sb.analyze({"main.blood":b"needs { std.sys.Net, std.sys.Fs }"})
        self.assertEqual(result["decision"],"DENY")
        self.assertEqual(result["denied"],["Fs","Net"])
    def test_command_flags(self):
        a=sb.create_args("test",IMAGE,"run",1.0,1024)
        for opt in ("--network","--read-only","--cap-drop","--security-opt","--pids-limit","--memory-swap","--pull","--no-healthcheck"):
            self.assertIn(opt,a)
        for opt in ("--privileged","--volume","--mount","--device","--publish"):
            self.assertNotIn(opt,a)
        self.assertEqual(a[a.index("--network")+1],"none")
        self.assertEqual(a[-2:], [IMAGE,"run"])
        self.assertIn("BLOOD_CACHE_DIR=/tmp/blood-cache",a)
        self.assertNotIn("BLOOD_CACHE_DIR=/work/.cache",a)
    def test_invalid_commands(self):
        for action,image,cpu,mem in [("bash",IMAGE,1,1024),("run","tag",1,1024),("run",IMAGE,8,1024),("run",IMAGE,1,128)]:
            with self.assertRaises(ValueError): sb.create_args("test",image,action,cpu,mem)
    @patch.dict(os.environ,{},clear=True)
    @patch("aegiscode.sandbox.command")
    def test_image_id(self,c):
        c.side_effect=[proc("unix:///var/run/docker.sock"),proc("linux"),proc(json.dumps({"Id":IMAGE,"Os":"linux","Config":{}}))]
        self.assertEqual(sb.local_image("docker","blood:local"),IMAGE)
    @patch.dict(os.environ,{},clear=True)
    @patch("aegiscode.sandbox.command",return_value=proc("ssh://remote"))
    def test_remote_refused(self,c):
        with self.assertRaises(ValueError): sb.local_image("docker","blood:local")
        self.assertEqual(c.call_count,1)
    @patch.dict(os.environ,{},clear=True)
    @patch("aegiscode.sandbox.command")
    def test_volume_refused(self,c):
        c.side_effect=[proc("npipe:////./pipe/docker_engine"),proc("linux"),proc(json.dumps({"Id":IMAGE,"Os":"linux","Config":{"Volumes":{"/x":{}}}}))]
        with self.assertRaises(ValueError): sb.local_image("docker","blood:local")
    @patch("aegiscode.sandbox.shutil.which",return_value=None)
    def test_no_docker(self,_):
        result=sb.validate(self.store,self.root,"demo","tag",approved=True)
        self.assertEqual(result["status"],"UNAVAILABLE")
        self.assertEqual(self.store.history(),[result])
    @patch("aegiscode.sandbox.execute")
    def test_not_approved(self,execute):
        with self.assertRaises(ValueError): sb.validate(self.store,self.root,"demo","tag")
        execute.assert_not_called()
    @patch("aegiscode.sandbox.execute")
    def test_policy_blocks(self,execute):
        (self.p/"main.blood").write_text("needs { std.sys.Net }")
        r=sb.validate(self.store,self.root,"demo","tag",approved=True)
        self.assertEqual(r["status"],"BLOCKED")
        execute.assert_not_called()
    @patch("aegiscode.sandbox.shutil.which",return_value="docker")
    @patch("aegiscode.sandbox.local_image",return_value=IMAGE)
    @patch("aegiscode.sandbox.execute")
    def test_validate_steps(self,execute,_,__):
        execute.side_effect=lambda docker,image,action,*rest: {"command":action,"status":"PASS"}
        r=sb.validate(self.store,self.root,"demo","tag",approved=True,run=True)
        self.assertEqual(r["status"],"PASS")
        self.assertEqual([x["command"] for x in r["steps"]],["probe","check","test","run"])
        self.assertEqual(execute.call_args_list[0].args[3],b"")
        self.assertEqual(execute.call_args_list[1].args[3],execute.call_args_list[3].args[3])
    @patch("aegiscode.sandbox.shutil.which",return_value="docker")
    @patch("aegiscode.sandbox.local_image",return_value=IMAGE)
    @patch("aegiscode.sandbox.execute",return_value={"command":"probe","status":"FAIL"})
    def test_fail_fast(self,execute,_,__):
        r=sb.validate(self.store,self.root,"demo","tag",approved=True,run=True)
        self.assertEqual(r["status"],"FAIL")
        execute.assert_called_once()
    def test_config_matches(self):
        self.assertTrue(sb.config_matches(configuration(), IMAGE, 1, 1024))
        for field,value in [("Privileged",True),("Binds",["/host:/host"]),("Memory",0),("NetworkMode","bridge"),("CapAdd",["SYS_ADMIN"])]:
            row=configuration()
            row["HostConfig"][field]=value
            self.assertFalse(sb.config_matches(row, IMAGE, 1,1024))

    @patch("aegiscode.sandbox.cleanup",return_value=True)
    @patch("aegiscode.sandbox.attached")
    @patch("aegiscode.sandbox.command",side_effect=[proc(),proc("{}")])
    def test_mismatched_config_blocks(self,command,attach,cleanup):
        result=sb.execute("docker",IMAGE,"run",b"",1,1024,30)
        self.assertEqual(result["status"],"BLOCKED")
        attach.assert_not_called()
        cleanup.assert_called_once()

    @patch("aegiscode.sandbox.cleanup",return_value=True)
    @patch("aegiscode.sandbox.attached",return_value=(0,"ok"))
    @patch("aegiscode.sandbox.command")
    def test_execute_actual_status(self,command,_,cleanup):
        command.side_effect=[proc("cid"),proc(json.dumps(configuration())),proc("exited 1")]
        r=sb.execute("docker",IMAGE,"test",b"",1,1024,30)
        self.assertEqual(r["status"],"FAIL")
        cleanup.assert_called_once()
    @patch("aegiscode.sandbox.cleanup",return_value=True)
    @patch("aegiscode.sandbox.attached",side_effect=subprocess.TimeoutExpired("docker",1))
    @patch("aegiscode.sandbox.command",side_effect=[proc(),proc(json.dumps(configuration()))])
    def test_timeout_cleanup(self,_,__,cleanup):
        r=sb.execute("docker",IMAGE,"test",b"",1,1024,1)
        self.assertEqual(r["status"],"TIMEOUT")
        cleanup.assert_called_once()
    @patch("aegiscode.sandbox.cleanup",return_value=False)
    @patch("aegiscode.sandbox.attached",return_value=(0,"ok"))
    @patch("aegiscode.sandbox.command")
    def test_cleanup_unverified(self,command,_,__):
        command.side_effect=[proc("id"),proc(json.dumps(configuration())),proc("exited 0")]
        self.assertEqual(sb.execute("docker",IMAGE,"run",b"",1,1024,1)["status"],"CLEANUP_UNVERIFIED")
    @patch("aegiscode.sandbox.command")
    def test_cleanup_checks_presence(self,command):
        command.side_effect=[proc(),proc("aegiscode-test")]
        self.assertFalse(sb.cleanup("docker","aegiscode-test"))
