"""Windows Codex. No model, network, real accounts or Windows credentials."""
import contextlib
import fcntl
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch, Mock
from test_shared_search import B

W = B.wc


class Windows(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        p = patch.object(W, 'private', return_value=self.home)
        p.start()
        self.addCleanup(p.stop)
        self.data = json.dumps({"tokens":{"access_token":"fake","refresh_token":"fake"}}).encode()

    def fake(self, home):
        f = home / "auth.json"
        f.write_bytes(self.data)
        f.chmod(0o600)
        return f

    def test_no_root_or_other_target(self):
        with patch.object(W.os, "getuid", return_value=0):
            with self.assertRaises(ValueError):
                self.private_original()
        with patch.object(W, "targets", return_value={"test":"lab"}):
            with self.assertRaises(ValueError):
                W.selection("local")

    private_original = staticmethod(W.private)

    def test_credentials(self):
        self.assertFalse(W.status()["loggedIn"])
        f = self.fake(self.home)
        self.assertTrue(W.status()["loggedIn"])
        f.chmod(0o644)
        self.assertIn("error", W.status())
        f.chmod(0o600)
        os.link(f, self.home / "copy")
        self.assertIn("error", W.status())
        f.unlink()
        f.symlink_to("copy")
        self.assertIn("error", W.status())
        with self.assertRaises(ValueError):
            W.logout(lambda: True)

    def test_logout(self):
        f = self.fake(self.home)
        with W.exclusive(), self.assertRaises(ValueError):
            W.logout(lambda: True)
        with self.assertRaises(ValueError):
            W.logout(lambda: False)
        self.assertTrue(f.exists())
        W.logout(lambda: True)
        self.assertFalse(f.exists())

    def test_login_unchanged_if_expired(self):
        with patch.object(W, "version"):
            login = W.Login("owner", "generation")
        self.addCleanup(login.stack.close)
        self.fake(login.home)
        with patch.object(W.subprocess,"run",return_value=Mock(returncode=0,stdout=b"ChatGPT",stderr=b"")):
            with self.assertRaises(ValueError):
                login.finish(lambda: False)
            self.assertFalse((self.home/"auth.json").exists())
            login.finish(lambda: True)
            self.assertEqual(W.auth(self.home), self.data)

    def test_device_login_home(self):
        with patch.object(W, "version"):
            login = W.Login("owner", "generation")
        with login.stack:
            argv = login.device_argv()
            self.assertEqual(argv[-3:], [W.CLI, "login", "--device-auth"])
            self.assertNotIn("--symlink", argv)
            self.assertEqual(argv[argv.index("--bind")+1:][:2],
                             [f"/proc/self/fd/{login.source}", str(W.INSIDE)])
            self.assertFalse(os.get_inheritable(login.source))
            old = self.fake(self.home)
            old.write_bytes(b"original")
            (login.home / "auth.json").unlink(missing_ok=True)
            self.fake(login.home)
            (login.home / "config.toml").write_text("fake")
            with self.assertRaises(ValueError):
                login.device_argv()
            with patch.object(W.subprocess, "run", return_value=Mock(returncode=0,stdout=b"ChatGPT",stderr=b"")) as run:
                with self.assertRaises(ValueError):
                    login.finish(lambda: False)
                self.assertEqual(old.read_bytes(), b"original")
                login.finish(lambda: True)
                self.assertIn("--symlink", run.call_args.args[0])
                self.assertEqual(W.auth(self.home), self.data)
        self.assertEqual(list(self.home.iterdir()), [old])

    def test_device_home_replaced(self):
        with patch.object(W, "version"):
            login = W.Login("owner", "generation")
        with login.stack:
            login.home.chmod(0o755)
            with self.assertRaises(ValueError):
                login.device_argv()
            login.home.chmod(0o700)
            moved = self.home / "moved"
            login.home.rename(moved)
            login.home.mkdir(mode=0o700)
            try:
                with self.assertRaises(ValueError):
                    login.device_argv()
                with self.assertRaises(ValueError):
                    login.finish(lambda: True)
            finally:
                login.home.rmdir()
                moved.rename(login.home)

    def test_ssh_boundary(self):
        with patch.object(W, "targets", return_value={"test":"lab"}), \
             patch.object(W, "binding", return_value="stamp"), \
             patch.object(W, "managed", return_value=b'{"jump":"hop"}'), \
             patch.object(W, "authorize", side_effect=[ValueError(),None]), \
             patch.object(W.os, "execve") as exe:
            with self.assertRaises(ValueError):
                W.ssh("test","stamp")
            exe.assert_not_called()
            W.ssh("test","stamp")
            path,args,env = exe.call_args.args
            self.assertEqual(set(env), {"LANG","PATH"})
            self.assertEqual(path, "/usr/bin/ssh")
            self.assertEqual(args[-2:], ["test",W.REMOTE])
            for k in ("StrictHostKeyChecking=yes","ControlPath=none","ForwardAgent=no","ForwardX11=no"):
                self.assertEqual(" ".join(args).count(k),2)

    def test_direct(self):
        with patch.object(W, "targets", return_value={"test":"lab"}), \
             patch.object(W, "binding", return_value="stamp"), \
             patch.object(W, "managed", return_value=b'{"jump":null}'), \
             patch.object(W, "authorize"), patch.object(W.os, "execve") as exe:
            W.ssh("test","stamp")
            self.assertEqual(exe.call_args.args[1][-3:], ["ProxyCommand=none","test",W.REMOTE])

    def test_remote_only(self):
        selected = [{"environmentId":"win","cwd":"C:\\Users\\lab"}]
        config = W.environment_file("test","stamp")
        self.assertIn(b"include_local=false", config)
        entry = dict(selected[0],runtimeWorkspaceRoots=[selected[0]["cwd"]])
        result = dict(thread=dict(environments=[entry]),sandbox=dict(type="workspaceWrite"),approvalPolicy="on-request")
        W.verify(result,selected)
        for entries in ([], [entry,entry], [dict(entry,cwd="/")], [dict(entry,environmentId="local")]):
            with self.assertRaises(ValueError):
                W.verify(dict(result,thread=dict(environments=entries)),selected)

    def test_guard(self):
        allow = Mock(side_effect=[True,False])
        g = W.Guard(allow)
        self.addCleanup(g.close)
        with patch.object(W,"GATE",str(g.path)):
            W.authorize()
            with self.assertRaises(ValueError):
                W.authorize()
        allow.assert_called_with(os.getpid())

    def test_missing_windows_login_is_distinct_from_error(self):
        with patch.dict(B.WIN_CHATS, {"codex-win-test":"test"}), \
             patch.object(B, "_win_owner", return_value="generation") as owner, \
             patch.object(B, "_win_available"), patch.object(W, "binding", return_value="stamp"), \
             patch.object(W, "status") as status, patch.object(B, "tmux_exec") as tmux:
            status.return_value = {"loggedIn": False}
            with self.assertRaises(B.WindowsLoginRequired):
                B.create_session("codex-win-test", "test")
            status.return_value = {"error": "unavailable"}
            with self.assertRaises(ValueError) as err:
                B.create_session("codex-win-test", "test")
            self.assertNotIsInstance(err.exception, B.WindowsLoginRequired)
            status.reset_mock()
            owner.side_effect = ValueError("no access")
            with self.assertRaisesRegex(ValueError, "no access"):
                B.create_session("codex-win-test", "test")
            status.assert_not_called()
            tmux.assert_not_called()

    def test_browser(self):
        with patch.dict(B._win_runs, {"sid":("key","gen","test","stamp")}), \
             patch.dict(B.WIN_CHATS, {"p":"test"}), \
             patch.object(B._REQ,"unlock_key","key",create=True), \
             patch.object(B,"_win_owner",return_value="gen"), \
             patch.object(W,"binding",return_value="stamp"), \
             patch.object(B,"_window_still_authorized",side_effect=[True,False]):
            B._win_input("sid","p")
            with self.assertRaises(B.ChatNotSent):
                B._win_input("sid","p")
            B._REQ.unlock_key="other"
            with self.assertRaises(B.ChatNotSent):
                B._win_input("sid","p")

    def test_private(self):
        self.assertIsNone(B.share_mode(dict(preset="codex-win-test",shared_with=["alice"]),"alice"))
        with patch.dict(B._win_runs, {"id":object()}), self.assertRaises(ValueError):
            B._win_available()

    def test_bound_process(self):
        run = ("k","g","test","stamp")
        with patch.dict(B._win_runs, {"sid":run}), patch.object(W,"binding",return_value="stamp"), \
             patch.object(B,"tmux_query",return_value=Mock(returncode=0,stdout=str(os.getsid(0)))), \
             patch.object(B,"_window_still_authorized",side_effect=[True,False]):
            self.assertFalse(B._win_permit("sid",tuple(list(run)),os.getpid()))
            self.assertTrue(B._win_permit("sid",run,os.getpid()))
            self.assertFalse(B._win_permit("sid",run,os.getpid()))

    def test_login_not_personal(self):
        argv = W.box(self.home,[W.CLI, "login","--device-auth"])
        self.assertIn("--unshare-pid",argv)
        self.assertEqual(W.env(W.INSIDE)["HOME"], str(W.INSIDE))
        self.assertEqual(W.env(W.INSIDE)["CODEX_HOME"], str(W.INSIDE))
        self.assertNotIn("OPENAI_API_KEY",W.env(W.INSIDE))
        self.assertIn(W.LOGIN,B._LOGIN_PROMPT_TIERS)


class WindowsStartPage(unittest.TestCase):
    def test_login_offer(self):
        root = Path(__file__).resolve().parents[1]
        subprocess.run(["node", "-e", r"""
const fs = require("node:fs"), vm = require("node:vm"), assert = require("node:assert/strict");
const read = name => fs.readFileSync("static/" + name + ".js", "utf8");
const api = read("api"), ops = read("sessionops");
const code = api.slice(api.indexOf("  function api("), api.indexOf("  // ---- Passkey unlock")) +
  ops.slice(ops.indexOf("  async function offerWindowsLogin"), ops.indexOf("  // ← is a link"));
async function verify(mode) {
  const calls = [], opened = [], ctx = {}, presetEl = {value:"codex-win-winbox-a"};
  let click, prompts=0, closed=0, reports=0;
  const field = {value:"private"};
  const stub = {ui:{
    start:{ctx:()=>ctx,linked:()=>false,close:()=>closed++,launchPreset:p=>p},
    confirm:async()=>{prompts++;if(mode==="change")presetEl.value="shell";return mode!=="cancel"},
    busy:async(b,f)=>f(),busyPressed(){},toast(){}
  },deskOps:[],deskRoute:p=>p,DESK_EXPECTED:new Set([409]),deskAuto:()=>reports++,
  window:{aizaBase:""},createBtn:{addEventListener:(k,f)=>click=f},presetEl,
  document:{getElementById:()=>field},presetForm:()=>({}),computeScreenRows:()=>24,computeScreenCols:()=>80,
  folderEffectiveWorkdir:()=>null,
  newSessionFolder:null,withUnlockRetry:f=>f(),t:k=>k,refreshSessions:async()=>{},
  chatNow:{open:m=>opened.push(m.id)},setNewSessionFolder(){},resumeEl:{},sshResumeEl:{},
  fetch:async(path,opts)=>{
    calls.push([path,JSON.parse(opts.body)]);
    if(path.endsWith("/login"))return {ok:true,json:async()=>({id:"login"})};
    if(mode==="ready")return {ok:true,json:async()=>({id:"chat"})};
    return {ok:false,status:409,json:async()=>({windows_login_required:mode==="other"?false:true})};
  }};
  vm.runInNewContext(code,stub);
  await click();
  assert.equal(prompts,["other","ready"].includes(mode)?0:1,mode);
  assert.equal(calls.length,mode==="accept"?2:1,mode);
  if(mode==="accept")assert.deepEqual(calls[1],["/agents/api/codex-auth/login",{scope:"windows"}]);
  assert.deepEqual(opened,mode==="accept"?["login"]:mode==="ready"?["chat"]:[],mode);
  assert.equal(reports,0);
  assert.equal(closed,opened.length);
}
(async()=>{for(const m of ["accept","cancel","change","other","ready"])await verify(m)})()
 .catch(e=>{console.error(e);process.exitCode=1});
"""], check=True, cwd=root, timeout=15)
