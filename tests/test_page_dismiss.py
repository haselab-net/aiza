"""Transient controls in the list and chat, including non-bubbling outside clicks."""
import unittest

import test_page_failures as page
from test_page_flow import CHROME


@unittest.skipUnless(CHROME, "headless Chrome required")
class ChatDismissTest(unittest.TestCase):
    def check_steps(self, steps, expected):
        result = page.PageFailureTest.run_case({}, steps)
        result.pop("log", None)
        self.assertEqual(result, dict(expected, errors=[], alerts=[]))

    def test_menu_outside_and_action(self):
        self.check_steps([
            ("""document.getElementById('share-btn').click();
                out.open = shareVisible;
                document.body.dispatchEvent(new PointerEvent('pointerdown', {bubbles:true}));
                out.pointer = shareVisible;
                setShareVisible(true);
                document.body.click();
                out.click = shareVisible;
                setShareVisible(true);
                document.getElementById('share-download-btn').click();
                out.action = shareVisible;""", 150),
        ], dict(open=True, pointer=False, click=False, action=False))

    def test_shortened_output_and_scroll(self):
        self.check_steps([
            ("""messagesEl.replaceChildren();
                renderEvent(currentSessionId, {type:'live_tail', text:'long line\\n'.repeat(250)});
                scrollTop();
                renderEvent(currentSessionId, {type:'live_tail', text:'long line\\n'.repeat(280)});
                out.before = newMsgBtnEl.classList.contains('visible');
                renderEvent(currentSessionId, {type:'live_tail', text:'done'});""", 180),
            ("""out.short = newMsgBtnEl.classList.contains('visible');
                renderEvent(currentSessionId, {type:'live_tail', text:'line\\n'.repeat(250)});
                scrollTop();
                afterChatAppend(false);
                messagesEl.scrollTop = messagesEl.scrollHeight;
                messagesEl.dispatchEvent(new Event('scroll'));
                out.bottom = newMsgBtnEl.classList.contains('visible');""", 100),
        ], dict(before=True, short=False, bottom=False))

    def test_list_menu_and_navigation(self):
        self.check_steps([
            ("""const pen = document.querySelector('#sessions .row-more');
                pen.click();
                const acts = pen.parentNode.querySelector('.row-acts');
                out.open = !acts.hidden;
                document.body.addEventListener('click', e => e.stopPropagation(), {once:true});
                document.body.click();
                out.closed = acts.hidden;
                setShareVisible(true);
                showNewMsgBtn();
                closeSession();
                out.left = !shareVisible && !newMsgBtnEl.classList.contains('visible');""", 150),
        ], dict(open=True, closed=True, left=True))

    def test_switch_to_another_chat_and_fold(self):
        self.check_steps([
            ("""const block = document.createElement('div');
                block.style.cssText = 'flex:none;height:3000px';
                messagesEl.replaceChildren(block);
                showNewMsgBtn();
                block.remove();""", 200),
            ("""out.folded = !newMsgBtnEl.classList.contains('visible');
                document.querySelector('#sessions .row-more').click();
                setShareVisible(true);
                showNewMsgBtn();
                window.aizaExt.app.openSessionById('""" + page.S1 + """');""", 1200),
            ("""out.changed = currentSessionId;
                out.row = !!document.querySelector('.row-acts:not([hidden])');
                out.chat = shareVisible;
                out.badge = newMsgBtnEl.classList.contains('visible');""", 100)
        ], dict(folded=True, changed=page.S1, row=False, chat=False, badge=False))

    def test_drawer_over_live_chat(self):
        self.check_steps([
            ("""showNewMsgBtn();
                btwShow({id:'demo', q:'question'});
                ui.dialog('chat');
                ui.confirm('nested').then(v => out.answer = v);
                out.open = document.querySelectorAll('.aiza-pop').length;
                document.getElementById('back-btn').click();
                out.list = ui.get().page;
                out.badge = newMsgBtnEl.classList.contains('visible');
                showNewMsgBtn();
                out.late = newMsgBtnEl.classList.contains('visible');
                btwShow({id:'demo', a:'answer'});
                out.card = btwCardsEl.hidden;""", 150),
            ("""out.left = document.querySelectorAll('.aiza-pop').length;
                out.inert = document.querySelector('#sessions').closest('[inert]') !== null;
                ui.drawer.hide();
                out.back = !btwCardsEl.hidden && btwCardsEl.textContent.includes('answer');
                showNewMsgBtn();
                out.live = newMsgBtnEl.classList.contains('visible');""", 100),
        ], dict(open=2, answer=False, list='list', badge=False, late=False,
                card=True, left=0, inert=False, back=True, live=True))

    def test_browser_back_closes_card(self):
        self.check_steps([
            ("""const real = window.fetch;
                window.fetch = (url, ...args) => String(url).includes('/out/demo')
                    ? Promise.resolve(new Response(JSON.stringify({tool:'demo',id:'demo',answer:'deny'})))
                    : real(url, ...args);
                showOutPage(currentSessionId, 'demo');""", 200),
            ("""out.open = !!document.querySelector('.out-page');
                history.back();""", 500),
            ("""out.left = !!document.querySelector('.out-page');
                out.chat = ui.get().page === 'chat';""", 100)
        ], dict(open=True, left=False, chat=False))

    def test_switch_during_card_load(self):
        self.check_steps([
            ("""const real = window.fetch;
                window.fetch = (url, ...args) => String(url).includes('/out/demo')
                    ? new Promise(resolve => window.finishCard = () => resolve(new Response(
                        JSON.stringify({tool:'demo',id:'demo',answer:'deny'}))))
                    : real(url, ...args);
                showOutPage(currentSessionId, 'demo');
                ui.dialog('chat');
                window.aizaExt.app.openSessionById('""" + page.S1 + """');""", 1200),
            ("""window.finishCard();""", 250),
            ("""out.changed = currentSessionId;
                out.left = !!document.querySelector('.out-page,.aiza-pop');""", 100)
        ], dict(changed=page.S1, left=False))

    def test_share_panel_and_picker_leave_draft_and_list_dialog_alone(self):
        self.check_steps([
            ("""document.getElementById('share-btn').click();
                document.getElementById('share-open-btn').click();
                out.open = !!document.querySelector('.aiza-pop-share');
                document.getElementById('text').value = 'draft';
                document.getElementById('ref-pick').hidden = false;
                document.getElementById('slash-pick').hidden = false;
                ui.drawer.show();""", 200),
            ("""out.closed = !document.querySelector('.aiza-pop-share');
                out.pickers = ['ref-pick','slash-pick'].every(id => document.getElementById(id).hidden);
                out.draft = document.getElementById('text').value;
                const d = ui.dialog('list');
                closeSession();
                out.listDialog = d.el.isConnected;
                d.close();""", 100)
        ], dict(open=True, closed=True, pickers=True, draft='draft', listDialog=True))
