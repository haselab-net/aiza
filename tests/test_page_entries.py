"""Every place app.js moves between pages is listed here (the deployment notes):
either the row of tests/test_page_flow.py that goes through it, or why it is
not run there yet. A new way to move between pages -- a new call of a
page-moving function (tests/page_entries.py) -- fails this test until it is
put in the table, so it gets a flow row or at least a stated reason.

    python3 -m unittest discover -s tests -v
"""
import unittest

from page_entries import entries
from test_page_flow import FLOWS

NOT_RUN = "not run: "
ENTRIES = {
    "rcSubmit -> openSession": NOT_RUN + "new or branched chat covered by test_page_runtime_controls",
    # by link (#) and Back
    "applyHash -> openAuthView": "reload on settings",
    "applyHash -> showPage": "settings, then this host's list by link",
    "applyHash -> selectMachine": "another machine's list by link, then a session here",
    "applyHash -> openSession": "list, a session, back",
    "on window popstate -> closeSession": "list, a session, back",
    # the tabs (the deployment notes)
    "top: ui.pages.settings = () => openAuthView() -> openAuthView": "tabs: 設定, 仕事, its views",   # (showTab, returnToTab)
    "top: ui.pages.showTodo = (view) => showTodoVi -> showTodoView": "tabs: 設定, 仕事, its views",
    "top: ui.pages.hideTodo = () => hideTodoView() -> hideTodoView": "tabs: 設定, 仕事, its views",
    "showTab -> showPage": "tabs: 設定, 仕事, its views",
    "returnToTab -> showPage": "list, a session, back",
    # the machine menu and settings
    "applyMachineFilter -> openAuthView": "settings and back by the menu",
    "applyMachineFilter -> showPage": "settings and back by the menu",
    "openAuthView -> showPage": "reload on settings",
    "openSessionFromAuth -> openSession": "設定's ログイン, back to 設定",   # (authLogin, by openSessionFromAuth)
    # sessions
    "openSession -> showPage": "list, a session, back",
    "openSession -> selectMachine": "another machine's list by link, then a session here",
    "openSession -> hideTodoView": "an extension opens a session over the to-do list",
    "openSession -> openSession": "an extension opens a session over the to-do list",
    "makeSessionRow -> openSession": "list: tap a session row, ← back",
    "runNameSearch -> openSession": "search by name, open a session",
    "moveResume -> openSession": NOT_RUN + "設定's 引っ越し: 🧳 引っ越した会話の続きから, the new chat (test_movein_convs: the API)",
    "drawerAction -> showPage": "list: tap a session row, ← back",
    "on viewChat click -> closeSession": "設定's ログイン ended, a tap goes back to 設定",
    "offerWindowsLogin -> openSession": NOT_RUN + "Windows personal login covered by test_page_form.test_windows_login",
    "on createBtn click -> openSession": "start a new session",
    "on placeEl change -> selectMachine": "start screen: an ssh machine in どこで",
    "openStart -> selectMachine": "start screen opened for a machine",
    "adoptSession -> openSession": "attach a tmux session",
    "openLockedSession -> openSession": "a row locked behind the passkey",
    "openSearchHit -> openSession": "search, open a hit",
    "fillArchivedList -> openSession": "the archived list",
    "othersRow -> openSession": "a session shared with me",
    "mineRow -> openSession": NOT_RUN + "📁 自分: a row of mine shared with others (test_page_share, 📁 自分)",
    "forkAt -> openSession": NOT_RUN + "⎇ 分岐 / ⎇ ここで分岐: the new chat (test_fork, test_fork_shared: the API)",
    "tiesBox -> openSession": "share pane: → a linked session",
    "drawSessionMenu -> openSession": "share pane: move to the Email box",
    "on ccRemoveScreenBtn click -> openSession": NOT_RUN + "Codex screen switch (test_page_codex_model)",
    "resumeEndedSession -> openSession": "resume an ended session from its chat",
    "resumeToSend -> openSession": "send to a stopped session: resumed first, then sent",
    "resumeSharedToSend -> openSession": NOT_RUN + "send to a co-worked stopped chat (test_page_shared_send)",
    "top: ui.chatTakeActs = (sid, owner) => { -> openSession": "take over a session shared with me read-only",
    "startIssueSession -> openSession": "a GitHub issue link",
    "connectSessionEvents -> openSession": "a session whose history asks for the passkey again after the unlock",
    "patrolGo -> openSession": "patrol: next",
    "patrolAct -> openSession": "⋯: delete goes to the next",
    "patrolAct -> closeSession": "⋯: delete the last one goes to the list",
    "app.openSession -> openSession": "an extension opens a session over the to-do list",
    "app.openSessionById -> openSession": "an extension opens a session by id",
    # the to-do list
    "openSessionOverTodo -> openSession": "to-do list: open a session from it, back returns to it",   # (its links, and the tree's ▶ 🤛 ✍: test_page_tree)
    "top: if (TODO_PAGE) { -> showTodoView": "/todo opened directly",
    "treeMenuItems -> setTodo": "⛓ from a node's ⋯, ← back to the tree",
    "renderChain -> setTodo": "⛓ from a node's ⋯, ← back to the tree",
    "top: ui.go = (href, opts) => { -> showPage": NOT_RUN + "folder jump from chat keeps the session (test_page_jump_links)",
    "top: ui.go = (href, opts) => { -> closeSession": NOT_RUN + "a jump from a chat (the deployment notes): test_page_jump_links",
    "openOne -> openSession": NOT_RUN + "💬 聞く: sent, or a recent one pressed (test_page_ask)",
    "name -> openSession": NOT_RUN + "💬 聞く: 名前を付けて一覧へ, the session again as an ordinary one (test_page_ask)",
    "toPickFrom -> closeSession": NOT_RUN + "＋ 接続's 📋 一覧から選ぶ (addTie, addHomeTie, addXlinkTo), a narrow screen: the chat steps back to the list (test_page_share, ＋ from the list)",
    "toPickFrom -> openSession": NOT_RUN + "＋ 接続's 📋 一覧から選ぶ: the chat again once chosen or ended (test_page_share, ＋ from the list)",
    "TodoTree -> setTodo": NOT_RUN + "an old 見方 (木 / 人と AI) kept in this browser: 番ごと (the deployment notes 段5)",
    # the blackboard and voice
    "renderBoard -> openSession": "blackboard: open a session using a machine",
    "voiceOpen -> openSession": "voice: a session by its name, 戻って",
    "voiceBack -> closeSession": "voice: a session by its name, 戻って",
    "voiceBack -> hideTodoView": "voice: やること, 戻って",
    "voiceAct -> closeSession": "voice: close the session (the server's answer)",
}


class PageEntriesTest(unittest.TestCase):
    def test_every_entry_is_classified(self):
        found = set(entries())
        self.assertEqual(sorted(found - set(ENTRIES)), [],
                         "new ways to move between pages: add a row to test_page_flow.FLOWS or a reason here")
        self.assertEqual(sorted(set(ENTRIES) - found), [], "gone from app.js: take them out of ENTRIES")

    def test_rows_exist(self):
        for k, v in ENTRIES.items():
            if not v.startswith(NOT_RUN):
                self.assertIn(v, FLOWS, k)

    def test_report(self):
        run = sum(1 for v in ENTRIES.values() if not v.startswith(NOT_RUN))
        print(f"\npage entries: {run} of {len(ENTRIES)} run in test_page_flow")


if __name__ == "__main__":
    unittest.main()
