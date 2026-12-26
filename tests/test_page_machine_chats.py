"""A machine's name in 📊 利用's マシン opens 探す's 状態 narrowed to that machine's chats (2026-12-26, the user), in headless Chrome against the stand-in backend: running, stopped and
archived ones, its address the same place when opened by itself, Back to 利用 (from a chat of it, first to it), × for
every machine's, and where a new chat starts left as it was.

    python3 -m unittest discover -s tests -v
"""
import unittest
from concurrent.futures import ThreadPoolExecutor

import test_page_folders as PF
from page_harness import T0
from page_run import budget, run_page
from test_page_flow import CHROME

A, B, C, D, L = ("a" * 10 + x for x in ("a1", "a2", "a3", "a4", "b1"))


def sess(i, label, where="ssh:winbox", alive=True, **kw):
    return dict({"id": i, "label": label, "alive": alive, "stopped": not alive, "created_ts": T0,
                 "preset": "claude-tui-winbox" if where != "container" else "claude-tui", "tmux_location": where}, **kw)


HERE = sess(L, "ここの", "container", task={"state": "you", "ts": T0, "text": "見て", "declared": True, "seen": True})
WIN = [sess(A, "動く"), sess(B, "止まり", alive=False), sess(C, "片付け", alive=False, archived=True),
       sess(D, "番", task={"state": "you", "ts": T0, "text": "決めて", "declared": True, "seen": True})]


def lists(*sessions):
    return {"faults": {"GET /sessions": [{"every": True, "body": {"sessions": list(sessions)}}]}}


SEEN = ("({ page: window.__aizaTab(), hash: location.hash, chat: window.__aizaSession() || null, machine: window.__aizaMachine(),"
        " groups: [...document.querySelectorAll('#state-results .group .fold-name')].map((e) => e.textContent),"
        " names: [...document.querySelectorAll('#state-results .item .who')].map((e) => e.textContent.trim().split(' ').pop()),"
        " chip: document.getElementById('state-machine').textContent,"
        " empty: (document.querySelector('#state-results .empty') || {}).textContent || null })")
MACHINES = [("document.querySelector('#work-views a[data-view=usage]').click()", 900),
            ("document.querySelector('.usage-tabs [data-k=machines]').click()", 900)]
WINBOX = ("const a = document.querySelector('#board-modal a.name'); out.href = a.getAttribute('href'); a.click()", 1500)
CASES = {
    "winbox, a chat, Back, Back": (lists(HERE, *WIN), MACHINES + [
        WINBOX,
        (f"out.at = {SEEN}; document.querySelector('#state-results a.body[href$=\"{A}\"]').click()", 1500),
        (f"out.chat = {SEEN}; history.back()", 1500),
        (f"out.back1 = {SEEN}; history.back()", 1500),
        (f"out.back2 = {SEEN}", 100)], {}),
    "× shows every machine's": (lists(HERE, *WIN), MACHINES + [
        WINBOX,
        ("document.querySelector('#state-machine button').click()", 900),
        (f"out.at = {SEEN}; history.back()", 1500),
        (f"out.back = {SEEN}", 100)], {}),
    "探す's own tab is not narrowed": (lists(HERE, *WIN), MACHINES + [
        WINBOX,
        ("document.querySelector('#work-views a[data-view=tree]').click()", 700),
        ("document.querySelector('#work-views a[data-view=search]').click()", 900),
        (f"out.at = {SEEN}", 100)], {}),
    "this host": (lists(HERE, *WIN), MACHINES + [
        ("const a = document.querySelector('#board-modal .mpick'); out.href = a.getAttribute('href'); a.click()", 1500),
        (f"out.at = {SEEN}", 100)], {}),
    "opened by its address": (lists(HERE, *WIN), [(f"out.at = {SEEN}", 100)], {"start": "/work/search#machine=winbox"}),
    "none there, start one": (lists(HERE), MACHINES + [
        WINBOX,
        (f"out.at = {SEEN}; document.querySelector('#state-results .machine-start').click()", 900),
        ("out.place = document.getElementById('place').value; out.start = !document.getElementById('start-modal').hidden", 100)], {}),
    "beside an open chat, a wide window": (lists(HERE, *WIN), [
        (f"location.hash = '#{L}'", 1500), *MACHINES, WINBOX,
        (f"out.at = {SEEN}; history.back()", 1500),
        (f"out.back = {SEEN}", 100)], {"width": 1300}),
}
ALL = {"groups": ["あなたの番", "動いている", "止まっている", "アーカイブ済み"], "names": ["番", "動く", "止まり"]}


@unittest.skipUnless(CHROME, "headless Chrome is needed for the page tests")
class PageMachineChatsTest(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        def one(case):
            settings, steps, kw = case
            return run_page(PF.probe(steps), settings, budget(steps), **kw)
        with ThreadPoolExecutor(max_workers=4) as pool:
            cls.results = dict(zip(CASES, pool.map(one, CASES.values())))

    def got(self, name):
        out = self.results[name]
        self.assertNotIn("unfinished", out, name)
        self.assertNotIn("thrown", out)
        self.assertEqual(out["errors"], [])
        return out

    def shows_winbox(self, at):
        self.assertEqual({k: at[k] for k in ALL}, ALL)
        self.assertEqual((at["page"], at["hash"], at["chip"]), ("work/search", "#machine=winbox", "マシン: winbox ×"))

    def test_its_chats_and_back(self):
        out = self.got("winbox, a chat, Back, Back")
        self.assertTrue(out["href"].endswith("/work/search#machine=winbox"), out["href"])
        self.shows_winbox(out["at"])
        self.assertEqual(out["at"]["machine"], "local")          # where a new chat starts: as it was
        self.assertEqual(out["chat"]["chat"], A)
        self.shows_winbox(out["back1"])
        self.assertEqual(out["back2"]["page"], "work/usage")

    def test_taken_off(self):
        out = self.got("× shows every machine's")
        self.assertEqual((out["at"]["hash"], out["at"]["chip"]), ("", ""))
        self.assertEqual(sorted(out["at"]["names"][:2]), ["ここの", "番"])
        self.assertEqual(out["back"]["page"], "work/usage")

    def test_the_tab_shows_every_machine(self):
        at = self.got("探す's own tab is not narrowed")["at"]
        self.assertEqual((at["page"], at["hash"], at["chip"]), ("work/search", "", ""))
        self.assertIn("ここの", at["names"])

    def test_this_host(self):
        out = self.got("this host")
        self.assertTrue(out["href"].endswith("/work/search#machine=local"), out["href"])
        self.assertEqual(out["at"]["names"], ["ここの", "shared"])       # and one shared with me
        self.assertTrue(out["at"]["chip"].startswith("マシン: "))

    def test_by_its_address(self):
        self.shows_winbox(self.got("opened by its address")["at"])

    def test_none_there(self):
        out = self.got("none there, start one")
        self.assertEqual((out["at"]["names"], out["at"]["empty"]), ([], "このマシンのチャットはまだありません"))
        self.assertEqual((out["start"], out["place"]), (True, "ssh:winbox"))

    def test_the_open_chat_stays_beside_it(self):
        out = self.got("beside an open chat, a wide window")
        self.assertEqual(out["at"]["chat"], L)
        self.shows_winbox(out["at"])
        self.assertEqual((out["back"]["chat"], out["back"]["page"]), (L, "work/usage"))


if __name__ == "__main__":
    unittest.main()
