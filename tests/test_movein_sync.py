"""🧳 段3a 同期 (PC → AI座; the deployment notes, 2026-12-11; the 漏洩対策 audit): the PC's list
(paths, sizes, sha256) is compared three ways with the devbox's ~/.claude and what both had at the last sync;
only the ticked kinds and the tied projects; changed on the PC alone goes in, on both is held for the person,
gone from the PC is asked (never for a conversation), a running or taken conversation is left, a secret-looking
conversation waits for the card each time it grows; what arrived is put in only by the plan's sha256.

    python3 -m unittest tests.test_movein_sync -v
"""
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path

from test_movein import tgz
from test_movein_convs import U1, U2, conv
from test_shared_search import B

DEV = "a" * 32
PD = "-Users-tester-proj"


def sha(b):
    return hashlib.sha256(b).hexdigest()


def listing(files, projects=(), busy=()):
    out = ["V\t1"]
    out += [f"P\t{d}\t/Users/tester/proj\thttps://github.com/lab/proj.git" for d in projects]
    out += [f"F\t{sha(b)}\t{len(b)}\t{p}" for p, b in files.items()]
    out += [f"B\t{p}" for p in busy]
    return "\n".join(out) + "\n"


class SyncTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        names = ("MOVEIN_DIR", "SANDHOME", "MOVEIN_CONVS", "MOVEIN_SYNC", "MOVEIN_SYNC_DIR", "iter_session_dirs",
                 "load_meta", "research_log")
        self.saved = {n: getattr(B, n) for n in names}
        B.MOVEIN_DIR = root / "state" / "movein"
        B.MOVEIN_CONVS = root / "state" / "movein-convs.json"
        B.MOVEIN_SYNC = root / "state" / "movein-sync.json"
        B.MOVEIN_SYNC_DIR = root / "state" / "movein-sync"
        (root / "state").mkdir()
        B.SANDHOME = root / "sandhome"
        (B.SANDHOME / ".claude").mkdir(parents=True)
        (B.SANDHOME / "proj" / ".git").mkdir(parents=True)
        (B.SANDHOME / "proj" / ".git" / "config").write_text('[remote "origin"]\n\turl = https://github.com/lab/proj.git\n')
        self.metas = {}
        B.iter_session_dirs = lambda: [Path(k) for k in self.metas]
        B.load_meta = lambda sid: self.metas.get(sid)
        self.logged = []
        B.research_log = lambda kind, *a, **kw: self.logged.append((kind, kw))
        self.claude = B.SANDHOME / ".claude"
        self.pkey = "projects/" + B.movein_project_key("proj")

    def tearDown(self):
        for n, v in self.saved.items():
            setattr(B, n, v)
        self.tmp.cleanup()

    def sync(self, files, projects=(), busy=(), send=None):
        """One run of the script: the list, then what is wanted (all of it, or `send`'s), then the apply."""
        r = B.movein_sync_manifest(DEV, listing(files, projects, busy))
        want = r["want"] if send is None else send
        if not want:
            return r, None
        rid = "1" * 32
        members = [("./" + p, files[p]) for p in want]
        B.movein_receive(tgz(members), rid=rid, sha="f" * 64, source="sync", into=B.MOVEIN_SYNC_DIR / DEV / "in")
        return r, B.movein_sync_apply(DEV, rid)

    def test_off_at_first(self):
        r, a = self.sync({"CLAUDE.md": b"hello\n"})
        self.assertEqual(r["want"], [])
        self.assertFalse((self.claude / "CLAUDE.md").exists())

    def test_three_ways(self):
        B.movein_sync_settings(DEV, ["claude_md", "skills", "rules"], {})
        files = {"CLAUDE.md": b"pc 1\n", "skills/a/SKILL.md": b"skill a\n", "rules/r.md": b"r1\n"}
        r, a = self.sync(files)
        self.assertEqual(sorted(r["want"]), sorted(files))
        self.assertEqual((self.claude / "CLAUDE.md").read_bytes(), b"pc 1\n")
        self.assertIn("入れた物 3", a["say"])
        # nothing changed: nothing wanted
        r, a = self.sync(files)
        self.assertEqual(r["want"], [])
        # changed on the PC only -> in (the old one to backups/)
        files["CLAUDE.md"] = b"pc 2\n"
        r, a = self.sync(files)
        self.assertEqual(r["want"], ["CLAUDE.md"])
        self.assertEqual((self.claude / "CLAUDE.md").read_bytes(), b"pc 2\n")
        self.assertTrue(list((self.claude / "backups").glob("movein-*/CLAUDE.md")))
        # changed in AI座 only -> left
        (self.claude / "rules" / "r.md").write_bytes(b"aiza edit\n")
        r, a = self.sync(files)
        self.assertEqual(r["want"], [])
        self.assertIn("AI座 で変わった物 1", r["say"][0])
        self.assertEqual((self.claude / "rules" / "r.md").read_bytes(), b"aiza edit\n")
        # changed on both -> held, nothing written; the person picks the PC's
        files["rules/r.md"] = b"pc edit\n"
        r, a = self.sync(files)
        self.assertEqual(r["want"], ["rules/r.md"])
        self.assertEqual((self.claude / "rules" / "r.md").read_bytes(), b"aiza edit\n")
        st = B.movein_sync_state()["devices"][DEV]
        self.assertEqual(st["conflicts"], [{"path": "rules/r.md", "pc": "rules/r.md"}])
        self.assertIn("PC", B.movein_sync_diff(DEV, "rules/r.md")["text"])
        r, a = self.sync(files)
        self.assertEqual(r["want"], [])              # the same conflict is not asked for again
        B.movein_sync_decide(DEV, "conflict", "rules/r.md", "pc")
        self.assertEqual((self.claude / "rules" / "r.md").read_bytes(), b"pc edit\n")
        self.assertEqual(list((B.MOVEIN_SYNC_DIR / DEV / "held").iterdir()), [])
        r, a = self.sync(files)
        self.assertEqual(r["want"], [])

    def test_conflict_keep_aiza(self):
        B.movein_sync_settings(DEV, ["claude_md"], {})
        self.sync({"CLAUDE.md": b"1\n"})
        (self.claude / "CLAUDE.md").write_bytes(b"aiza\n")
        self.sync({"CLAUDE.md": b"pc\n"})
        B.movein_sync_decide(DEV, "conflict", "CLAUDE.md", "aiza")
        self.assertEqual((self.claude / "CLAUDE.md").read_bytes(), b"aiza\n")
        r, a = self.sync({"CLAUDE.md": b"pc\n"})
        self.assertEqual(r["want"], [])
        with self.assertRaises(LookupError):
            B.movein_sync_decide(DEV, "conflict", "CLAUDE.md", "pc")

    def test_gone_from_the_pc(self):
        B.movein_sync_settings(DEV, ["commands"], {})
        self.sync({"commands/a.md": b"a\n", "commands/b.md": b"b\n"})
        r, a = self.sync({"commands/a.md": b"a\n"})
        self.assertIn("PC で消えた物 1", r["say"][0])
        self.assertTrue((self.claude / "commands" / "b.md").exists())      # never taken away by itself
        st = B.movein_sync_state()["devices"][DEV]
        self.assertEqual([x["path"] for x in st["deletions"]], ["commands/b.md"])
        B.movein_sync_decide(DEV, "deletion", "commands/b.md", "delete")
        self.assertFalse((self.claude / "commands" / "b.md").exists())
        self.assertTrue(list((self.claude / "backups").glob("movein-sync-*/commands/b.md")))
        r, a = self.sync({"commands/a.md": b"a\n"})
        self.assertIn("PC で消えた物 0", r["say"][0])

    def test_unticked_and_bad_names(self):
        B.movein_sync_settings(DEV, ["skills"], {})
        r = B.movein_sync_manifest(DEV, listing({"CLAUDE.md": b"x", "skills/../x": b"y", "settings.json": b"{}",
                                                 "skills/s/SKILL.md": b"ok"}))
        self.assertEqual(r["want"], ["skills/s/SKILL.md"])
        with self.assertRaises(ValueError):
            B.movein_sync_settings(DEV, ["skills"], {"bad dir": "proj"})
        with self.assertRaises((ValueError, OSError)):
            B.movein_sync_settings(DEV, ["skills"], {PD: "../etc"})
        with self.assertRaises(ValueError):
            B.movein_sync_manifest("not-a-device", "V\t1\n")

    def test_only_planned_bytes_go_in(self):
        B.movein_sync_settings(DEV, ["claude_md", "agents"], {})
        r = B.movein_sync_manifest(DEV, listing({"CLAUDE.md": b"listed\n"}))
        rid = "2" * 32
        B.movein_receive(tgz([("./CLAUDE.md", b"something else\n"), ("./agents/x.md", b"not asked\n")]), rid=rid,
                         sha="f" * 64, source="sync", into=B.MOVEIN_SYNC_DIR / DEV / "in")
        a = B.movein_sync_apply(DEV, rid)
        self.assertIn("入れなかった物 2", a["say"])
        self.assertFalse((self.claude / "CLAUDE.md").exists())
        self.assertFalse((self.claude / "agents").exists())

    def test_secret_file_not_taken(self):
        B.movein_sync_settings(DEV, ["rules"], {})
        r, a = self.sync({"rules/k.md": b"password = abcdefghijklmnop\n"})
        self.assertIn("受け取らなかったファイル 1", a["say"])
        self.assertFalse((self.claude / "rules" / "k.md").exists())

    def test_conversations(self):
        B.movein_sync_settings(DEV, ["convs", "memory"], {})
        c1 = conv("はじめ")
        files = {f"projects/{PD}/{U1}.jsonl": c1, f"projects/{PD}/memory/MEMORY.md": b"- m\n"}
        r, a = self.sync(files, projects=[PD])
        self.assertEqual(r["want"], [])                       # its project not tied yet
        self.assertIn("結んでいない作業の物 2", r["say"][0])
        st = B.movein_sync_state()
        self.assertEqual(st["devices"][DEV]["projects"][0]["suggest"], "proj")
        B.movein_sync_settings(DEV, ["convs", "memory"], {PD: "proj"})
        r, a = self.sync(files, projects=[PD])
        self.assertEqual(len(r["want"]), 2)
        self.assertEqual((self.claude / self.pkey / f"{U1}.jsonl").read_bytes(), c1)
        self.assertEqual((self.claude / self.pkey / "memory" / "MEMORY.md").read_bytes(), b"- m\n")
        self.assertEqual(B.movein_offset(U1), len(c1))        # M1: all of it is from before
        # grown on the PC: in again (the old one to backups/), its offset moved on
        c2 = c1 + b'{"type":"user","message":{"role":"user","content":"next"}}\n'
        files[f"projects/{PD}/{U1}.jsonl"] = c2
        r, a = self.sync(files, projects=[PD])
        self.assertEqual(r["want"], [f"projects/{PD}/{U1}.jsonl"])
        self.assertEqual((self.claude / self.pkey / f"{U1}.jsonl").read_bytes(), c2)
        self.assertEqual(B.movein_offset(U1), len(c2))
        # a session took it up: never written again; written on the PC in the last 60 s: left too
        self.metas["s1"] = {"claude_session_id": U1}
        files[f"projects/{PD}/{U1}.jsonl"] = c2 + b'{"x":1}\n'
        r, a = self.sync(files, projects=[PD])
        self.assertEqual(r["want"], [])
        self.assertIn("動いている会話 1", r["say"][0])
        del self.metas["s1"]
        r, a = self.sync(files, projects=[PD], busy=[f"projects/{PD}/{U1}.jsonl"], send=[])
        self.assertEqual(r["want"], [])
        # gone from the PC (its Claude Code drops old ones): never asked to delete
        r, a = self.sync({f"projects/{PD}/memory/MEMORY.md": b"- m\n"}, projects=[PD])
        self.assertIn("PC で消えた物 0", r["say"][0])

    def test_what_grew_on_the_pc_is_never_research_material(self):
        """M1 (the audit's 中, 段3a): a moved-in conversation synced again after it grew on the PC -- its record's
        start (bytes, lines, each subagent log's) moves to the end of what came, so nothing the PC wrote reaches
        the research record, a title or a summary."""
        B.movein_sync_settings(DEV, ["convs"], {PD: "proj"})
        c1 = conv("はじめ")
        sub = f"projects/{PD}/{U1}/subagents/agent-a1.jsonl"
        files = {f"projects/{PD}/{U1}.jsonl": c1, sub: b'{"s":1}\n'}
        self.sync(files, projects=[PD])
        c2 = c1 + b'{"type":"user","message":{"role":"user","content":"written on the PC"}}\n' * 3
        files = {f"projects/{PD}/{U1}.jsonl": c2, sub: b'{"s":1}\n{"s":2}\n'}
        self.sync(files, projects=[PD])
        path = self.claude / self.pkey / f"{U1}.jsonl"
        self.assertEqual(path.read_bytes(), c2)
        self.assertEqual(B.movein_offset(U1), len(c2))
        m = B.movein_moved_convs()[U1]
        self.assertEqual(m["lines"], c2.count(b"\n"))
        self.assertEqual(m["subs"]["agent-a1.jsonl"], [len(b'{"s":1}\n{"s":2}\n'), 2])
        keep = (B.sb_open, B.sb_stat)
        B.sb_open, B.sb_stat = open, os.stat
        try:
            self.assertEqual(B.movein_record_start(U1, path), (len(c2), c2.count(b"\n")))
        finally:
            B.sb_open, B.sb_stat = keep
        self.assertEqual(B.movein_sub_start(U1, "agent-a1.jsonl")[0], len(b'{"s":1}\n{"s":2}\n'))

    def test_secret_conversation_waits_for_the_card(self):
        B.movein_sync_settings(DEV, ["convs"], {PD: "proj"})
        c1 = conv("token ghp_" + "a" * 36)
        files = {f"projects/{PD}/{U2}.jsonl": c1}
        r, a = self.sync(files, projects=[PD])
        self.assertIn("カードを待つ会話 1", a["say"])
        self.assertFalse((self.claude / self.pkey / f"{U2}.jsonl").exists())
        st = B.movein_sync_state()["devices"][DEV]
        self.assertEqual(st["flagged"][0]["id"], U2)
        self.assertTrue(st["flagged"][0]["hits"])
        self.assertNotIn("ghp_", json.dumps(st))
        r, a = self.sync(files, projects=[PD])
        self.assertEqual(r["want"], [])                       # the same, still waiting
        c2 = c1 + b'{"type":"user","message":{"role":"user","content":"more"}}\n'
        files[f"projects/{PD}/{U2}.jsonl"] = c2
        r, a = self.sync(files, projects=[PD])                # grown: checked again, waits again
        self.assertIn("カードを待つ会話 1", a["say"])
        B.movein_sync_decide(DEV, "flagged", U2, "in")
        self.assertEqual((self.claude / self.pkey / f"{U2}.jsonl").read_bytes(), c2)
        self.assertEqual(B.movein_offset(U2), len(c2))
        self.assertEqual(list((B.MOVEIN_SYNC_DIR / DEV / "held").iterdir()), [])
        r, a = self.sync(files, projects=[PD])
        self.assertEqual(r["want"], [])

    def test_the_first_ask_reads_nothing(self):
        B.movein_sync_settings(DEV, ["skills", "convs"], {PD: "proj"})
        self.sync({"skills/a/SKILL.md": b"a\n"})
        r = B.movein_sync_manifest(DEV, f"V\t1\nQ\nP\t{PD}\t\t\nP\t-Users-tester-other\t\t\n")
        self.assertEqual((r["kinds"], r["tied"], r["want"]), (["convs", "skills"], [PD], []))
        st = B.movein_sync_state()["devices"][DEV]
        self.assertEqual(st["deletions"], [])         # no list of files: nothing is gone
        self.assertEqual(sorted(p["dir"] for p in st["projects"]), ["-Users-tester-other", PD])

    def test_name_shapes(self):
        for bad in ("skills/.hidden/x.md", "skills/日本語/SKILL.md", "skills/a b/x.md", "skills/" + "a/" * 9 + "x.md"):
            self.assertEqual(B.movein_sync_kind(bad), (None, None), bad)
        self.assertEqual(B.movein_sync_kind(f"projects/{PD}/{U1}.jsonl"), ("convs", PD))

    def test_forget(self):
        B.movein_sync_settings(DEV, ["claude_md"], {})
        self.sync({"CLAUDE.md": b"1\n"})
        B.movein_sync_forget(DEV)
        self.assertEqual(B.movein_sync_state()["devices"], {})
        self.assertFalse((B.MOVEIN_SYNC_DIR / DEV).exists())



class SyncDownTest(SyncTest):
    """段3b: down only when switched on for a kind also synced up (never conversations); each file waits on the
    screen and goes only for the sha256 approved with the host window open; a danger in its front matter, a
    settings/hooks file or a secret-looking line is never offered; only where the PC still has what it had."""

    def setUp(self):
        super().setUp()
        self.unlocked = True
        self.saved["require_unlock_if_outside_sandbox"] = B.require_unlock_if_outside_sandbox

        def gate(loc):
            if not self.unlocked:
                raise B.UnlockRequired("locked", "host")
        B.require_unlock_if_outside_sandbox = gate

    def put(self, rel, text):
        (self.claude / rel).parent.mkdir(parents=True, exist_ok=True)
        (self.claude / rel).write_bytes(text)

    def test_off_at_first_and_only_with_its_up(self):
        B.movein_sync_settings(DEV, ["skills"], {}, down=["skills", "convs", "commands"])
        st = B.movein_sync_state()["devices"][DEV]
        self.assertEqual(st["down"], ["skills"])           # convs never; commands not synced up
        B.movein_sync_settings(DEV, ["skills"], {})
        self.sync({"skills/a/SKILL.md": b"a\n"})
        self.put("skills/a/SKILL.md", b"aiza a\n")
        r, _ = self.sync({"skills/a/SKILL.md": b"a\n"})
        self.assertEqual(r["down"], [])
        self.assertEqual(B.movein_sync_state()["devices"][DEV]["down_pending"], [])

    def test_changed_and_new_wait_then_go_by_sha(self):
        B.movein_sync_settings(DEV, ["skills", "commands"], {}, down=["skills", "commands"])
        pc = {"skills/a/SKILL.md": b"a\n"}
        self.sync(pc)
        self.put("skills/a/SKILL.md", b"aiza a\n")
        self.put("commands/new.md", b"new command\n")
        r, _ = self.sync(pc)
        self.assertEqual(r["down"], [])
        st = B.movein_sync_state()["devices"][DEV]
        waiting = {x["path"]: x for x in st["down_pending"]}
        self.assertEqual(set(waiting), {"skills/a/SKILL.md", "commands/new.md"})
        self.assertTrue(waiting["commands/new.md"]["new"])
        v = B.movein_sync_down_view(DEV, "skills/a/SKILL.md")
        self.assertEqual((v["text"], v["old"]), ("aiza a\n", sha(b"a\n")))
        self.unlocked = False
        with self.assertRaises(B.UnlockRequired):
            B.movein_sync_down_decide(DEV, "skills/a/SKILL.md", sha(b"aiza a\n"), "ok")
        self.unlocked = True
        with self.assertRaises(LookupError):
            B.movein_sync_down_decide(DEV, "skills/a/SKILL.md", sha(b"other"), "ok")
        B.movein_sync_down_decide(DEV, "skills/a/SKILL.md", sha(b"aiza a\n"), "ok")
        B.movein_sync_down_decide(DEV, "commands/new.md", sha(b"new command\n"), "skip")
        r, _ = self.sync(pc)
        self.assertEqual(r["down"], [{"path": "skills/a/SKILL.md", "sha": sha(b"aiza a\n"), "size": 7, "old": sha(b"a\n")}])
        self.assertEqual(B.movein_sync_down_file(DEV, "skills/a/SKILL.md", sha(b"aiza a\n")), b"aiza a\n")
        with self.assertRaises(LookupError):
            B.movein_sync_down_file(DEV, "commands/new.md", sha(b"new command\n"))     # skipped: not approved
        self.assertEqual(B.movein_sync_state()["devices"][DEV]["down_pending"], [])     # skipped: not asked again
        # the PC has it now: same on both, nothing more to do
        pc["skills/a/SKILL.md"] = b"aiza a\n"
        r, _ = self.sync(pc)
        self.assertEqual((r["down"], B.movein_sync_state()["devices"][DEV]["down_ok"]), ([], []))
        # changed again in AI座: the skipped one is offered again
        self.put("commands/new.md", b"new command 2\n")
        self.sync(pc)
        self.assertEqual([x["path"] for x in B.movein_sync_state()["devices"][DEV]["down_pending"]], ["commands/new.md"])

    def test_an_approval_goes_when_either_side_changes(self):
        B.movein_sync_settings(DEV, ["rules"], {}, down=["rules"])
        pc = {"rules/r.md": b"r\n"}
        self.sync(pc)
        self.put("rules/r.md", b"aiza r\n")
        self.sync(pc)
        B.movein_sync_down_decide(DEV, "rules/r.md", sha(b"aiza r\n"), "ok")
        self.put("rules/r.md", b"aiza r 2\n")                 # changed in AI座 after the approval
        r, _ = self.sync(pc)
        self.assertEqual(r["down"], [])
        st = B.movein_sync_state()["devices"][DEV]
        self.assertEqual((st["down_ok"], [x["sha"] for x in st["down_pending"]]), ([], [sha(b"aiza r 2\n")]))
        B.movein_sync_down_decide(DEV, "rules/r.md", sha(b"aiza r 2\n"), "ok")
        r, _ = self.sync({"rules/r.md": b"pc edit\n"}, send=[])   # changed on the PC meanwhile: both changed
        self.assertEqual(r["down"], [])
        self.assertEqual(B.movein_sync_state()["devices"][DEV]["down_ok"], [])

    def test_dangers_are_never_offered(self):
        B.movein_sync_settings(DEV, ["skills", "agents", "claude_md"], {}, down=["skills", "agents", "claude_md"])
        self.sync({})
        self.put("agents/x.md", b"---\nname: x\nallowed-tools: Bash(*)\n---\nbody\n")
        self.put("skills/h/SKILL.md", b"---\nname: h\nhooks:\n  Stop: []\n---\n")
        self.put("skills/h/settings.json", b"{}")
        self.put("skills/p/SKILL.md", b"---\npermission_mode: bypass\nmcpServers: {}\n---\n")
        self.put("CLAUDE.md", b"password = abcdefghijklmnop\n")
        self.put("skills/ok/SKILL.md", b"---\nname: ok\ndescription: fine\n---\nhi\n")
        self.put("skills/q/SKILL.md", b"---\n\"allowed-tools\": Bash(*)\n'hooks': {}\n---\n")
        self.put("skills/b/SKILL.md", "\ufeff\n---\nPermission-Mode: bypass\n---\n".encode())
        self.put("skills/f/SKILL.md", b"---\n{name: f, mcp_servers: {x: 1}}\n---\n")
        self.sync({})
        w = {x["path"]: x["danger"] for x in B.movein_sync_state()["devices"][DEV]["down_pending"]}
        self.assertEqual(w["agents/x.md"], ["allowed-tools"])
        self.assertEqual(w["skills/h/SKILL.md"], ["hooks"])
        self.assertEqual(w["skills/h/settings.json"], ["settings"])
        self.assertEqual(w["skills/p/SKILL.md"], ["permissionMode", "mcpServers"])
        self.assertEqual(w["CLAUDE.md"], ["secret"])
        self.assertEqual(w["skills/ok/SKILL.md"], [])
        self.assertEqual(w["skills/q/SKILL.md"], ["allowed-tools", "hooks"])     # quoted keys
        self.assertEqual(w["skills/b/SKILL.md"], ["permissionMode"])             # after a BOM
        self.assertEqual(w["skills/f/SKILL.md"], ["mcpServers"])                 # a flow mapping
        for p in ("agents/x.md", "CLAUDE.md", "skills/h/settings.json"):
            with self.assertRaises(ValueError):
                B.movein_sync_down_decide(DEV, p, sha((self.claude / p).read_bytes()), "ok")

    def test_code_and_imports_are_marked(self):
        B.movein_sync_settings(DEV, ["skills", "rules"], {}, down=["skills", "rules"])
        self.sync({})
        self.put("skills/s/run.py", b"print(1)\n")
        self.put("skills/s/tool", b"#!/bin/sh\necho\n")
        self.put("rules/r.md", b"See @~/notes/x.md and @/etc/hosts\n")
        self.put("rules/plain.md", b"mail me at a@b.example\n")
        self.sync({})
        w = {x["path"]: x for x in B.movein_sync_state()["devices"][DEV]["down_pending"]}
        self.assertEqual((w["skills/s/run.py"]["notes"], w["skills/s/tool"]["notes"]), (["code"], ["code"]))
        self.assertEqual((w["rules/r.md"]["notes"], w["rules/plain.md"]["notes"]), (["imports"], []))
        self.assertEqual(w["rules/r.md"]["danger"], [])                         # still the person's to choose

    def test_memory_of_a_tied_project_and_links(self):
        B.movein_sync_settings(DEV, ["memory", "skills"], {PD: "proj"}, down=["memory", "skills"])
        self.sync({}, projects=[PD])
        self.put(f"{self.pkey}/memory/note.md", b"- aiza note\n")
        self.put(f"{self.pkey}/{U1}.jsonl", b"{}\n")          # a conversation: never
        outside = Path(self.tmp.name) / "outside"
        outside.mkdir()
        (outside / "SKILL.md").write_text("x\n")
        (self.claude / "skills").mkdir(exist_ok=True)
        os.symlink(outside, self.claude / "skills" / "linked")
        self.sync({}, projects=[PD])
        w = {x["path"]: x["pc"] for x in B.movein_sync_state()["devices"][DEV]["down_pending"]}
        self.assertEqual(w, {f"{self.pkey}/memory/note.md": f"projects/{PD}/memory/note.md"})

    def test_the_page_route_is_the_owners_and_needs_the_window(self):
        B.movein_sync_settings(DEV, ["rules"], {}, down=["rules"])
        self.sync({})
        self.put("rules/n.md", b"n\n")
        self.sync({})
        self.unlocked = False
        with self.assertRaises(B.UnlockRequired):
            B.movein_sync_down_decide(DEV, "rules/n.md", sha(b"n\n"), "ok")
        B.movein_sync_down_decide(DEV, "rules/n.md", sha(b"n\n"), "skip")    # skipping needs no window


if __name__ == "__main__":
    unittest.main()
