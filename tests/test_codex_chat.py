"""Public chat parity and durable replay of Codex's completed UI records."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
import runpy
from unittest.mock import patch
from test_shared_search import B
from codex_chat import parse_chunk


def row(kind,payload):
    return (json.dumps({'type':kind,'timestamp':'2026-11-14T08:00:00Z','payload':payload})+'\n').encode()

def meta():return row('session_meta',{'id':'thread-a','history_mode':'paginated','source':'cli'})
def item(kind,identity,**kw):return row('event_msg',{'type':'item_completed','item':{'type':kind,'id':identity,**kw}})
def answer(identity,text):return item('AgentMessage',identity,content=[{'type':'Text','text':text}],phase='final_answer')
def human(identity,text):return item('UserMessage',identity,content=[{'type':'text','text':text}])


class DecoderTest(unittest.TestCase):
    def test_paginated_is_single_canonical_source(self):
        data=(meta()+human('u1','質問')+answer('a1','答え')+
              row('response_item',{'type':'message','id':'a1','role':'assistant','content':[{'type':'output_text','text':'答え'}]})+
              row('event_msg',{'type':'task_complete','last_agent_message':'答え'}))
        used,events=parse_chunk(data,{})
        self.assertEqual(used,len(data));self.assertEqual([e['text'] for e in events],['質問','答え'])
        self.assertEqual(len(set(e['codex_event_id'] for e in events)),2)

    def test_only_public_reasoning_no_instructions_tools_or_raw_reasoning(self):
        data=meta()+item('Reasoning','r1',summary_text=['public summary'],raw_content=['PRIVATE'])
        data+=row('response_item',{'type':'message','role':'developer','content':[{'type':'input_text','text':'PRIVATE'}]})
        data+=item('CommandExecution','c1',aggregated_output='PRIVATE')
        data+=item('Reasoning','r2',summary_text=[],raw_content=['PRIVATE'])
        self.assertEqual([e['text'] for e in parse_chunk(data,{})[1]],['public summary'])

    def test_partial_scalar_and_bad_json(self):
        complete=meta()+b'null\n[]\n42\nBAD\n'+answer('a','ok')
        pending=answer('b','あとで')
        state={};used,events=parse_chunk(complete+pending[:20],state)
        self.assertEqual(used,len(complete));self.assertEqual([e['text'] for e in events],['ok'])
        self.assertEqual([e['text'] for e in parse_chunk(pending,state,used)[1]],['あとで'])

    def test_legacy_uses_user_events_not_model_input(self):
        data=row('session_meta',{'id':'legacy'})
        data+=row('response_item',{'type':'message','role':'user','content':[{'type':'input_text','text':'instructions'}]})
        data+=row('event_msg',{'type':'user_message','message':'hello'})
        data+=row('response_item',{'type':'message','id':'a','role':'assistant','content':[{'type':'output_text','text':'world'}]})
        self.assertEqual([e['text'] for e in parse_chunk(data,{})[1]],['hello','world'])


class ReplayTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.sid='aabb00112233'
        self.sdir=self.root/self.sid;self.sdir.mkdir();(self.sdir/'events.jsonl').write_text('')
        self.old=B.session_roots;B.session_roots=lambda:[self.root]
        self.sources={};self.seen=set();self.users=[];self.old_assistant=[]
        self.path=self.root/'rollout-test.jsonl'
    def tearDown(self):
        B.session_roots=self.old;B._pending_user.pop(self.sid,None);self.tmp.cleanup()
    def consume(self):B._consume_codex_source(self.sid,str(self.path),self.sources,self.seen,self.users,self.old_assistant)
    def events(self):return [json.loads(l) for l in (self.sdir/'events.jsonl').read_text().splitlines()]
    def test_checkpoint_crash_and_repeated_identical_replies(self):
        self.path.write_bytes(meta()+answer('a','same')+answer('b','same'))
        self.consume();self.sources={}
        self.seen,self.users,self.old_assistant=B._codex_existing_events(self.sid)
        self.consume()
        self.assertEqual([e['text'] for e in self.events()],['same','same'])
    def test_existing_web_user_and_new_terminal_user(self):
        sent=B.append_event(self.sid,{'type':'user_message','text':'web'})
        self.seen,self.users,self.old_assistant=B._codex_existing_events(self.sid)
        self.path.write_bytes(meta()+human('u1','web')+answer('a','ok')+human('u2','terminal')+human('u3','web'))
        self.consume()
        self.assertEqual([e['text'] for e in self.events() if e['type']=='user_message'],['web','terminal','web'])
        self.sources={};self.seen,self.users,self.old_assistant=B._codex_existing_events(self.sid);self.consume()
        self.assertEqual(len([e for e in self.events() if e['type']=='user_message']),3)
    def test_moved_child_keeps_sender(self):
        body = 'test reply'
        B.append_event(self.sid, {'type':'user_message', 'text':body, 'from':'⤵ 子「調査」', 'queued':True})
        sent = self.events()[-1]
        self.seen,self.users,self.old_assistant = B._codex_existing_events(self.sid)
        self.path.write_bytes(meta()+human('queued',body))
        with patch.dict(B._pending_user,{self.sid:[sent]}), patch.dict(B._last_agent_seq,{self.sid:sent['seq']+1}):
            self.consume()
        moved = self.events()[-1]
        self.assertEqual(moved['moved_from'],sent['seq'])
        self.assertEqual(moved.get('from'),sent['from'])
        self.assertNotIn('queued',moved)

    def test_relay_switch_deduplicates_direct_rollout(self):
        self.path.write_bytes(meta()+answer('a','one'));self.consume()
        ev=parse_chunk(meta()+answer('a','one')+answer('b','two'),{})[1]
        self.path=self.root/'codex-chat.jsonl';self.path.write_text(''.join(json.dumps({'type':'aiza_codex_event','event':e})+'\n' for e in ev))
        self.consume();self.assertEqual([e['text'] for e in self.events()],['one','two'])


def at(rowbytes, ts):
    rec=json.loads(rowbytes);rec['timestamp']=ts;return (json.dumps(rec)+'\n').encode()
def commentary(identity,text):return item('AgentMessage',identity,content=[{'type':'Text','text':text}],phase='commentary')
def reasoning(identity,text):return item('Reasoning',identity,summary_text=[text])


class _NowTimer:
    """threading.Timer that runs at once (the decision delay is not under test)."""
    def __init__(self,delay,fn,args=()):self.fn,self.args=fn,args
    def start(self):self.fn(*self.args)


class CodexTaskTest(ReplayTest):
    """The to-do list follows Codex's public record (the deployment notes)."""
    T0='2026-11-14T10:00:00Z'; T1='2026-11-14T10:01:00Z'; T2='2026-11-14T10:02:00Z'
    def setUp(self):
        super().setUp()
        self.pushes=[]
        self.p=[patch.object(B.threading,'Timer',_NowTimer),
                patch.object(B,'send_push_notification',lambda sid,msg:self.pushes.append(msg)),
                patch.object(B,'load_meta',lambda sid:{'id':sid})]
        for x in self.p:x.start()
    def tearDown(self):
        for x in self.p:x.stop()
        super().tearDown()
    def task(self):return B.load_task(self.sid)
    def feed(self,*rows):
        with open(self.path,'ab') as f:
            for r in rows:f.write(r)
        self.consume()
    def test_user_turn_then_final_with_status_line(self):
        B.save_task(self.sid,{'state':'done','text':'','ts':1,'seen':True})
        self.feed(meta(),at(human('u1','do it'),self.T0))
        self.assertEqual(self.task()['state'],'working')
        self.feed(at(commentary('c1','looking'),self.T1),at(reasoning('r1','hmm'),self.T1))
        self.assertEqual(self.task()['state'],'working')
        self.feed(at(answer('a1','done.\n状態: 要判断 — 見てほしい'),self.T2))
        t=self.task();self.assertEqual((t['state'],t['text'],t['declared']),('you','見てほしい',True))
    def test_event_time_not_read_time(self):
        self.feed(meta(),at(answer('a1','ok\n状態: 済み — 終わり'),self.T0))
        from codex_chat import timestamp
        self.assertEqual(self.task()['ts'],timestamp(self.T0))
        self.assertEqual(self.pushes,[])            # written long ago: no buzz
    def test_final_without_status_line_is_undeclared(self):
        self.feed(meta(),at(answer('a1','just stopped'),self.T0))
        t=self.task();self.assertEqual((t['state'],t['declared']),('you',False))
    def test_old_final_does_not_override_newer_states(self):
        from codex_chat import timestamp
        for newer in ({'state':'working','text':'','ts':timestamp(self.T2),'seen':True},
                      {'state':'you','text':'permission','ts':timestamp(self.T2),'declared':True,'prompt':True},
                      {'state':'done','text':'','ts':timestamp(self.T2),'seen':True,'by_hand':True}):
            self.path.write_bytes(b'');self.sources={};self.seen=set()
            B.save_task(self.sid,dict(newer))
            self.feed(meta(),at(answer('a1','old\n状態: 要判断 — old'),self.T0))
            self.assertEqual(self.task(),newer)
    def test_replay_of_same_final_is_not_rewritten(self):
        self.feed(meta(),at(answer('a1','x\n状態: 済み — x'),self.T0))
        B.task_update(self.sid,{'seen':True});before=self.task()
        self.sources={};self.seen=set();self.consume()
        self.assertEqual(self.task(),before)
    def test_only_newest_of_a_batch(self):
        B.save_task(self.sid,{'state':'done','text':'','ts':1,'seen':True})
        self.feed(meta(),at(answer('a1','x\n状態: 要判断 — first'),self.T0),at(human('u1','next'),self.T1))
        self.assertEqual(self.task()['state'],'working')
    def test_recent_you_pushes(self):
        import datetime
        now=datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.%fZ')
        self.feed(meta(),at(answer('a1','x\n状態: 要判断 — 見て'),now))
        self.assertEqual(self.pushes,['🙋 要判断: 見て'])

    def test_stop_return_is_aiza_note_and_working(self):
        # The Stop hook's one return reaches Codex's record as a user turn; the
        # chat shows aiza's note, never the owner's words, and Codex works on.
        from codex_chat import timestamp
        self.feed(meta(),at(answer('a1','途中です'),self.T0),at(human('u1',B.CODEX_STOP_REMINDER),self.T1))
        last=self.events()[-1]
        self.assertEqual((last['type'],last['text'],last['aiza_stop_return']),('system',B.CODEX_STOP_NOTE,True))
        self.assertNotIn('user_message',[e['type'] for e in self.events()])
        self.assertEqual(self.task()['state'],'working')
        B.save_task(self.sid,None);B._codex_task_backfill(self.sid)
        self.assertEqual(self.task()['state'],'working')
        # Anything but the exact words stays a user message.
        self.feed(meta(),at(human('u2','[aigw 状態確認] 送って'),self.T2))
        self.assertEqual(self.events()[-1]['type'],'user_message')

    def test_hook_and_backend_have_the_same_words(self):
        hook=(Path(__file__).resolve().parent.parent/'bin'/'aiza-codex-hook').read_text()
        if 'STOP_REMINDER' not in hook:
            self.skipTest('the hook has no Stop return yet')
        self.assertEqual(runpy.run_path(str(Path(__file__).resolve().parent.parent/'bin'/'aiza-codex-hook'),
                                        run_name='x')['STOP_REMINDER'],B.CODEX_STOP_REMINDER)

    def test_user_turn_without_a_task_is_working(self):
        self.feed(meta(),at(human('u1','go'),self.T0))
        self.assertEqual(self.task()['state'],'working')
    def test_phase_final_counts_and_no_phase_does_not(self):
        legacy=row('response_item',{'type':'message','role':'assistant','id':'m1',
                   'content':[{'type':'output_text','text':'x\n状態: 済み — legacy'}]})
        self.path.write_bytes(row('session_meta',{'id':'thread-b'})+at(legacy,self.T0));self.consume()
        self.assertIsNone(self.task())
        final=item('AgentMessage','a9',content=[{'type':'Text','text':'x\n状態: 済み — f'}],phase='final')
        self.feed(meta(),at(final,self.T1))
        self.assertEqual(self.task()['state'],'done')
    def test_backfill_from_the_chat_keeps_newer_and_equal(self):
        from codex_chat import timestamp
        self.feed(meta(),at(answer('a1','x\n状態: 済み — f'),self.T1))
        B.save_task(self.sid,{'state':'working','text':'','ts':timestamp(self.T0),'seen':True})
        B._codex_task_backfill(self.sid)
        self.assertEqual(self.task()['state'],'done')
        B.task_update(self.sid,{'seen':True});kept=self.task()
        B._codex_task_backfill(self.sid)
        self.assertEqual(self.task(),kept)
        hand={'state':'you','text':'','ts':timestamp(self.T2),'seen':True,'by_hand':True}
        B.save_task(self.sid,dict(hand));B._codex_task_backfill(self.sid)
        self.assertEqual(self.task(),hand)
    def test_backfill_counts_a_web_sent_turn(self):
        from codex_chat import timestamp
        B.save_task(self.sid,{'state':'done','text':'','ts':1,'seen':True})
        sent=B.append_event(self.sid,{'type':'user_message','text':'web','ts':timestamp(self.T2)})
        self.seen,self.users,self.old_assistant=B._codex_existing_events(self.sid)
        self.feed(meta(),at(answer('a1','x\n状態: 済み — f'),self.T1),at(human('u1','web'),self.T2))
        B.save_task(self.sid,{'state':'done','text':'','ts':1,'seen':True})
        B._codex_task_backfill(self.sid)
        self.assertEqual(self.task()['state'],'working')

    def test_ended_session_keeps_an_equal_state(self):
        from codex_chat import timestamp
        ts=timestamp(self.T0);kept={'state':'you','text':'','ts':ts,'seen':True,'by_hand':True}
        B.save_task(self.sid,dict(kept))
        with patch.object(B,'load_meta',lambda sid:{'id':sid,'stopped':True}):
            B._task_decide_stop(self.sid,None,ts,False,True)
        self.assertEqual(self.task(),kept)

    def test_bad_times_never_set_the_state(self):
        import time as _t
        B.save_task(self.sid,{'state':'done','text':'','ts':1,'seen':True})
        before=self.task()
        bad=[_t.time()+86400*365*70,float('nan'),float('inf'),-5.0,0,10**400]
        for i,ts in enumerate(bad):
            B.task_codex_events(self.sid,[{'type':'user_message','text':'x','ts':ts},
                                         {'type':'agent_output','phase':'final_answer','text':'状態: 要判断 — x','ts':ts}])
            self.assertEqual(self.task(),before,ts)
        line=json.dumps({'type':'event_msg','timestamp':'2100-01-01T00:00:00Z','payload':{'type':'item_completed',
              'item':{'type':'UserMessage','id':'u9','content':[{'type':'text','text':'future'}]}}})+'\n'
        self.feed(meta(),line.encode())
        self.assertEqual(self.task(),before)
        self.assertIn('future',[e['text'] for e in self.events()])   # still shown in the chat
        for ts in (float('nan'),float('inf'),-1):
            B.save_task(self.sid,{'state':'you','ts':ts});self.assertEqual(self.task(),before)
    def test_final_snooze_line_sets_until(self):
        import datetime
        now=datetime.datetime.now(datetime.timezone.utc)
        when=(now+datetime.timedelta(days=2)).astimezone()
        self.feed(meta(),at(answer('a1',f'x\n状態: 寝かせ {when.month}/{when.day} 9:00 — 返事待ち'),
                          now.strftime('%Y-%m-%dT%H:%M:%S.%fZ')))
        t=self.task()
        self.assertEqual((t['state'],t['text'],t['declared']),('snooze','返事待ち',True))
        self.assertEqual(datetime.datetime.fromtimestamp(t['until']).replace(second=0),
                         when.replace(hour=9,minute=0,second=0,microsecond=0,tzinfo=None))
        self.assertEqual(self.pushes,[])


class RelayTest(unittest.TestCase):
    def test_private_relay_and_partial_record(self):
        hook=Path(__file__).resolve().parents[1]/'bin/aiza-codex-hook'
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);session=root/'session';session.mkdir()
            transcript=root/'rollout-test.jsonl';data=meta()+human('u','hi')+answer('a','hello')
            transcript.write_bytes(data+answer('b','partial')[:25])
            env=dict(os.environ,AIZA_TALKTO=str(session/'talkto_out.jsonl'))
            relay = runpy.run_path(str(hook))
            with patch.dict(os.environ, env):
                for _ in range(2): relay['sync'](str(transcript), 'thread-a')
            spool=session/'codex-chat.jsonl';rows=[json.loads(l) for l in spool.read_text().splitlines()]
            self.assertEqual([r['event']['text'] for r in rows],['hi','hello'])
            self.assertEqual(spool.stat().st_mode & 0o777,0o600)
            transcript.write_bytes(data+answer('b','partial'))
            with patch.dict(os.environ, env): relay['sync'](str(transcript), 'thread-a')
            self.assertEqual(len(spool.read_text().splitlines()),3)

class UsageLimitTest(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).resolve().parents[1] / "bin" / "aiza-codex-chat"
        self.relay = runpy.run_path(str(path))["Relay"]([])
        self.relay.thread = "own-thread"
        self.rows = []
        self.relay.emit = self.rows.append
        self.relay.check_updated = lambda: None
        self.notify("turn/started", {"threadId": "own-thread", "turn": {"id": "own-turn"}})

    def notify(self, method, params):
        self.relay.notification({"method": method, "params": params})

    def finish(self, reason, thread="own-thread"):
        self.notify("turn/completed", {"threadId": thread, "turn": {
            "id": "own-turn", "status": "failed",
            "error": {"codexErrorInfo": reason, "message": "usage limit 5h SECRET"},
        }})

    def read(self, account="PRIVATE-ACCOUNT", rid=None):
        body = {"accountId": account, "rateLimitsByLimitId": {"codex": {"limitId": "codex",
                "primary": {"usedPercent": 12, "windowDurationMins": 300},
                "secondary": {"usedPercent": 3, "windowDurationMins": 10080}}}}
        with patch.object(self.relay, "call", return_value=body) as rpc:
            self.relay.read_usage(rid)
            rpc.assert_called_once_with("account/rateLimits/read", {}, timeout=8)

    def test_initial_read_and_partial_update_preserve_the_other_window(self):
        self.read()
        self.assertEqual(self.rows[-1]["windows"], [{"used": 12, "minutes": 300}, {"used": 3, "minutes": 10080}])
        self.notify("account/rateLimits/updated", {"rateLimits": {"limitId": "codex",
                    "primary": {"usedPercent": 20, "windowDurationMins": 300}, "secondary": None}})
        self.assertEqual(self.rows[-1]["windows"], [{"used": 20, "minutes": 300}, {"used": 3, "minutes": 10080}])
        self.assertIsNone(self.rows[-1]["limit"])
        self.assertNotIn("PRIVATE-ACCOUNT", str(self.rows))

    def test_recovery_retains_context_and_stop_only_for_same_account(self):
        self.read()
        self.notify("thread/tokenUsage/updated", {"threadId": "own-thread", "turnId": "own-turn",
                    "tokenUsage": {"last": {"totalTokens": 25}, "modelContextWindow": 100}})
        self.finish("usageLimitExceeded", thread="other-thread")
        self.assertIsNone([r for r in self.rows if r.get("type") == "aiza_codex_usage"][-1]["limit"])
        self.finish("usageLimitExceeded")
        self.read(rid="recovery")
        self.assertEqual(self.rows[-1]["request_id"], "recovery")
        self.assertEqual(self.rows[-1]["context"], {"used": 25, "size": 100})
        self.assertEqual(self.rows[-1]["limit"], {"reset": None})
        self.read(account="OTHER-PRIVATE-ACCOUNT", rid="recovery-2")
        self.assertIsNone(self.rows[-1]["context"])
        self.assertIsNone(self.rows[-1]["limit"])
        self.assertNotIn("PRIVATE-ACCOUNT", str(self.rows))

    def test_concurrent_partial_update_wins_over_the_recovery_read(self):
        self.read()

        def fetch(*args, **kwargs):
            self.notify("account/rateLimits/updated", {"rateLimits": {"limitId": "codex",
                        "primary": {"usedPercent": 35, "windowDurationMins": 300}}})
            return {"accountId": "PRIVATE-ACCOUNT", "rateLimits": {"limitId": "codex",
                    "primary": {"usedPercent": 30, "windowDurationMins": 300},
                    "secondary": {"usedPercent": 6, "windowDurationMins": 10080}}}

        with patch.object(self.relay, "call", side_effect=fetch):
            self.relay.read_usage("recovery")
        self.assertEqual(self.rows[-1]["windows"], [{"used": 35, "minutes": 300}, {"used": 6, "minutes": 10080}])

    def test_unidentified_account_only_shows_fresh_windows(self):
        self.read()
        self.finish("usageLimitExceeded")
        self.read(account=None, rid="recovery")
        self.assertIsNone(self.rows[-1]["limit"])
        self.assertEqual(len(self.rows[-1]["windows"]), 2)

    def test_auth_errors_and_partial_notifications_cannot_restore_old_usage(self):
        self.read()
        self.notify("error", {"threadId": "own-thread", "error": {"codexErrorInfo": "unauthorized", "message": "SECRET"}})
        self.notify("account/rateLimits/updated", {"rateLimits": {"limitId": "codex",
                    "primary": {"usedPercent": 100, "windowDurationMins": 300}}})
        with patch.object(self.relay, "call", side_effect=RuntimeError("SECRET")):
            self.relay.read_usage("recovery")
        self.assertEqual(self.rows[-1]["windows"], [])
        self.assertIsNone(self.rows[-1]["limit"])
        self.assertIsNone(self.rows[-1]["context"])
        self.assertNotIn("SECRET", str(self.rows))

    def test_backend_restart_requeries_and_checks_nonce_run_and_thread(self):
        sid = "aabb00112233"
        meta = {"preset": "codex-chat", "tmux_location": "container"}
        binding = [self.relay.usage_run, self.relay.thread]
        snapshot = {"type": "aiza_codex_usage", "session_id": binding[1], "usage_run": binding[0],
                    "windows": [{"used": 25, "minutes": 300}], "limit": {"reset": "SECRET"}}
        with tempfile.TemporaryDirectory() as tmp, patch.multiple(
            B, CHAT_STATE_DIR=Path(tmp), _chat_mem={}, chat_is=lambda _: True, load_meta=lambda _: meta,
            spawn_kind_of=lambda _: "devbox", _codex_conv_of=lambda _: binding[1], chat_write=lambda *args: None,
        ):
            st = B._chat_state(sid)
            st["codex_usage_binding"] = binding
            B._chat_line(sid, snapshot, st)
            B._chat_state_save(sid)
            self.assertNotIn("codex_windows", B._chat_state_path(sid).read_text())
            B._chat_mem.clear()
            st = B._chat_state(sid)
            self.assertIsNone(B.codex_chat_limit(sid, meta))
            self.assertEqual([row["name"] for row in B.chat_commands(sid)], ["model"])
            with patch.object(B, "chat_write") as sent:
                B._request_codex_usage(sid, st)
                rid = sent.call_args.args[1]["request_id"]
                self.assertEqual(sent.call_args.args[1]["request"]["subtype"], "read_codex_usage")
            for rejected in (snapshot, dict(snapshot, request_id="old"),
                             dict(snapshot, request_id=rid, usage_run="f" * 32),
                             dict(snapshot, request_id=rid, session_id="old-thread")):
                B._chat_line(sid, rejected, st)
                self.assertIsNone(B.codex_chat_limit(sid, meta))
            B._chat_line(sid, dict(snapshot, request_id=rid), st)
            self.assertEqual(B.codex_chat_limit(sid, meta), {"reset": None})
            self.assertIn("usage", [row["name"] for row in B.chat_commands(sid)])
            with patch.object(B, "_codex_conv_of", return_value="other-thread"):
                self.assertIsNone(B.codex_chat_limit(sid, meta))
                self.assertNotIn("usage", [row["name"] for row in B.chat_commands(sid)])
        self.assertFalse(B._shared_get_path_allowed(["sessions", sid, "codex-usage"]))

    def test_restarted_tailer_recovers_from_the_live_output_after_its_checkpoint(self):
        sid = "aabb00112233"
        binding = [self.relay.usage_run, self.relay.thread]
        meta = {"preset": "codex-chat", "tmux_location": "container"}
        windows = [{"used": 75, "minutes": 300}]
        with tempfile.TemporaryDirectory() as tmp:
            chat_dir = Path(tmp)
            path = chat_dir / B.CHAT_OUT
            path.write_text("{}\n")

            def load_meta(_):
                return None if B._chat_mem[sid].get("codex_windows") == windows else meta

            def reply(_sid, request):
                self.assertEqual(request["request"]["subtype"], "read_codex_usage")
                with path.open("a") as out:
                    out.write(json.dumps({"type": "aiza_codex_usage", "session_id": binding[1],
                                          "usage_run": binding[0], "request_id": request["request_id"],
                                          "windows": windows}) + "\n")

            with patch.multiple(B, CHAT_STATE_DIR=chat_dir, _chat_mem={}, chat_is=lambda _: True,
                                spawn_kind_of=lambda _: "devbox", _chat_dir=lambda _: chat_dir,
                                _codex_conv_of=lambda _: binding[1], load_meta=load_meta,
                                sb_open=open, chat_write=reply), patch.object(
                                    B.time, "sleep", side_effect=AssertionError("missing recovery response")):
                B._chat_state(sid).update(ino=path.stat().st_ino, off=path.stat().st_size,
                                          codex_usage_binding=binding)
                B._chat_state_save(sid)
                B._chat_mem.clear()
                B._tail_chat_out(sid)
                self.assertEqual(B._codex_usage_for_owner(sid, meta)["windows"], windows)


class LimitTest(unittest.TestCase):
    """2026-12-14: a turn stopped at the usage limit, from the token_count Codex writes then (numbers only)."""
    def tc(self, reached, used, resets=1797654122, window='primary'):
        return row('event_msg', {'type': 'token_count', 'info': None, 'rate_limits': {
            'limit_id': 'codex', window: {'used_percent': used, 'window_minutes': 300, 'resets_at': resets},
            'rate_limit_reached_type': reached}})

    def test_reached_gives_one_limit_event(self):
        events = parse_chunk(meta() + self.tc('rate_limit_reached', 100.0), {})[1]
        self.assertEqual([(e['type'], e['resets']) for e in events], [('limit', 1797654122)])
        self.assertEqual(events[0]['text'], '')

    def test_ordinary_counts_are_nothing(self):
        for reached, used in ((None, 100.0), (None, 35.0), ('rate_limit_reached', 80.0)):
            self.assertEqual(parse_chunk(meta() + self.tc(reached, used), {})[1], [], (reached, used))

    def test_the_relay_carries_it(self):
        ev = parse_chunk(meta() + self.tc('rate_limit_reached', 100.0, window='secondary'), {})[1][0]
        relayed = (json.dumps({'type': 'aiza_codex_event', 'event': ev}) + '\n').encode()
        self.assertEqual(parse_chunk(relayed, {})[1], [ev])
        bad = (json.dumps({'type': 'aiza_codex_event', 'event': dict(ev, resets='soon')}) + '\n').encode()
        self.assertEqual(parse_chunk(bad, {})[1], [])


class LimitConsumeTest(ReplayTest):
    def test_a_limit_starts_a_wait_and_is_not_a_chat_line(self):
        got = []
        with patch.object(B, 'limit_note_codex', lambda sid, e: got.append((sid, e['resets']))):
            self.path.write_bytes(meta() + answer('a', '途中') + LimitTest.tc(None, 'rate_limit_reached', 100.0))
            self.consume()
        self.assertEqual(got, [(self.sid, 1797654122)])
        self.assertEqual([e['type'] for e in self.events()], ['agent_output'])

    def test_one_older_than_the_chat_is_not_started(self):
        B.append_event(self.sid, {'type': 'agent_output', 'text': 'later', 'ts': 1797000000.0})
        self.seen, self.users, self.old_assistant = B._codex_existing_events(self.sid)
        got = []
        with patch.object(B, 'limit_note_codex', lambda sid, e: got.append(sid)):
            self.path.write_bytes(meta() + LimitTest.tc(None, 'rate_limit_reached', 100.0))   # 2026-11-14
            self.consume()
        self.assertEqual(got, [])


if __name__ == '__main__':
    unittest.main()


class UserInputCardTest(unittest.TestCase):
    """item/tool/requestUserInput -> an AskUserQuestion card and back; what cannot be shown is refused."""
    Q = {"id": "q1", "header": "H", "question": "Which?", "isOther": False, "isSecret": False,
         "options": [{"label": "A", "description": "a"}, {"label": "B", "description": "b"}]}

    def setUp(self):
        path = Path(__file__).resolve().parents[1] / "bin" / "aiza-codex-chat"
        self.relay = runpy.run_path(str(path))["Relay"]([])
        self.rows, self.sent = [], []
        self.relay.emit = self.rows.append
        self.relay.send = self.sent.append

    def ask(self, *qs):
        self.relay.server_request({"id": 7, "method": "item/tool/requestUserInput",
                                   "params": {"questions": list(qs), "threadId": "t", "turnId": "u", "itemId": "i"}})

    def test_card_and_answer(self):
        self.ask(self.Q)
        req = self.rows[0]["request"]
        self.assertEqual(req["tool_name"], "AskUserQuestion")
        q = req["input"]["questions"][0]
        self.assertEqual((q["question"], q["multiSelect"], [o["label"] for o in q["options"]]), ("Which?", False, ["A", "B"]))
        self.assertEqual(q["header"], "Codex 質問/Question/问题")      # fixed, never Codex's own "H"
        rid = self.rows[0]["request_id"]
        self.relay.answer(rid, {"behavior": "allow", "updatedInput": {"answers": {"Which?": "B"}}})
        self.assertEqual(self.sent, [{"id": 7, "result": {"answers": {"q1": {"answers": ["B"]}}}}])

    def test_deny_is_an_error(self):
        self.ask(self.Q)
        self.relay.answer(self.rows[0]["request_id"], {"behavior": "deny", "message": "x"})
        self.assertIn("error", self.sent[0])

    def test_turned_into_words_the_reason_goes_as_the_answer(self):
        # Codex gives the model nothing of an error's words: the reason goes where the answer would.
        self.ask(self.Q, dict(self.Q, id="q2"))
        self.relay.answer(self.rows[0]["request_id"], {"behavior": "deny", "message": "x", "to_text": "答えなし。文で"})
        got = self.sent[0]["result"]["answers"]
        self.assertEqual((got["q1"]["answers"], list(got)), (["答えなし。文で"], ["q1", "q2"]))

    def test_refused_without_card(self):
        for bad in (dict(self.Q, isSecret=True), dict(self.Q, options=None), dict(self.Q, options=[])):
            self.sent.clear()
            self.ask(bad)
            self.assertEqual((self.rows, self.sent[0]["error"]["code"]), ([], -32602))

    def test_same_question_twice_and_foreign_answer(self):
        self.ask(self.Q, dict(self.Q, id="q2"))
        qs = self.rows[0]["request"]["input"]["questions"]
        self.assertEqual(len({x["question"] for x in qs}), 2)
        self.relay.answer(self.rows[0]["request_id"], {"behavior": "allow", "updatedInput": {"answers": {
            qs[1]["question"]: "A", "other": "Z"}}})
        self.assertIn("error", self.sent[0])    # q1 unanswered: an error, never an empty success

    def test_long_padded_and_duplicate_questions_match(self):
        long = dict(self.Q, question="  " + "x" * 500 + "  ")
        self.ask(long, dict(self.Q, id="q2", question="x" * 500), dict(self.Q, id="q3"))
        qs = [x["question"] for x in self.rows[0]["request"]["input"]["questions"]]
        self.assertEqual((len(set(qs)), max(map(len, qs))), (3, 400))
        self.relay.answer(self.rows[0]["request_id"], {"behavior": "allow", "updatedInput": {"answers": {
            q: "A" for q in qs}}})
        self.assertEqual(self.sent[0]["result"], {"answers": {k: {"answers": ["A"]} for k in ("q1", "q2", "q3")}})


class AsyncQuestionsCardTest(unittest.TestCase):
    """request_user_input_async: questions on the agentMessage item -> a card; the answer is a user message."""
    def setUp(self):
        path = Path(__file__).resolve().parents[1] / "bin" / "aiza-codex-chat"
        self.relay = runpy.run_path(str(path))["Relay"]([])
        self.rows, self.users = [], []
        self.relay.emit = self.rows.append
        self.relay.user = self.users.append

    def done(self, questions):
        self.relay.notification({"method": "item/completed", "params": {"item": {
            "type": "agentMessage", "id": "m", "text": "どれにしますか", "questions": questions}}})

    def test_card_and_answer_as_a_message(self):
        self.done([{"title": "どちら?", "options": ["A", "B"]}, {"title": "自由記述", "options": None}])
        req = self.rows[0]["request"]
        self.assertEqual(req["tool_name"], "AskUserQuestion")
        qs = req["input"]["questions"]
        self.assertEqual([(q["question"], [o["label"] for o in q["options"]]) for q in qs], [("どちら?", ["A", "B"])])
        self.assertEqual(qs[0]["header"], "Codex 質問/Question/问题")
        self.relay.answer(self.rows[0]["request_id"], {"behavior": "allow", "updatedInput": {"answers": {"どちら?": "B"}}})
        self.assertEqual(self.users[0]["message"]["content"], "どちら?: B")

    def test_nothing_to_show_no_card_and_dismiss_sends_nothing(self):
        self.done([{"title": "x", "options": None}, {"title": "y", "options": []}])
        self.assertEqual(self.rows, [])
        self.done([{"title": "x", "options": ["a"]}])
        self.relay.answer(self.rows[0]["request_id"], {"behavior": "deny", "message": "no"})
        self.assertEqual(self.users, [])
        self.relay.answer(self.rows[0]["request_id"], {"behavior": "allow", "updatedInput": {"answers": {"x": "a"}}})
        self.assertEqual(self.users, [])             # answered once only


class AsyncWithdrawTest(AsyncQuestionsCardTest):
    """A marker line, or a new async question, takes the open async cards back; nothing else."""
    def msg(self, text, questions=None):
        item = {"type": "agentMessage", "id": "m", "text": text}
        if questions is not None:
            item["questions"] = questions
        self.relay.notification({"method": "item/completed", "params": {"item": item}})

    def cancels(self):
        return [r["request_id"] for r in self.rows if r.get("type") == "control_cancel_request"]

    def test_marker_line_withdraws_only_async_cards(self):
        self.done([{"title": "a?", "options": ["x"]}])
        cx = self.rows[0]["request_id"]
        self.relay.asks["cx-sync"] = (5, "input", {})            # a sync question: not touched
        self.msg("やめます\n[[aiza:withdraw]]")
        self.assertEqual(self.cancels(), [cx])
        self.assertIn("cx-sync", self.relay.asks)
        self.assertNotIn(cx, self.relay.asks)
        self.relay.answer(cx, {"behavior": "allow", "updatedInput": {"answers": {"a?": "x"}}})
        self.assertEqual(self.users, [])                          # a withdrawn card gives no answer

    def test_the_marker_must_be_a_whole_line(self):
        self.done([{"title": "a?", "options": ["x"]}])
        self.msg("text [[aiza:withdraw]] more")
        self.msg("`[[aiza:withdraw]]` と書きます")
        self.assertEqual(self.cancels(), [])

    def test_a_new_async_question_takes_the_previous_back(self):
        self.done([{"title": "a?", "options": ["x"]}])
        first = self.rows[0]["request_id"]
        self.done([{"title": "b?", "options": ["y"]}])
        self.assertEqual(self.cancels(), [first])
        self.assertEqual(len([r for r in self.relay.asks.values() if r[1] == "async"]), 1)

    def test_marker_and_new_question_in_one_message(self):
        self.done([{"title": "a?", "options": ["x"]}])
        first = self.rows[0]["request_id"]
        self.msg("[[aiza:withdraw]]", [{"title": "c?", "options": ["z"]}])
        self.assertEqual(self.cancels(), [first])
        self.assertEqual([r["request"]["input"]["questions"][0]["question"] for r in self.rows
                          if r.get("type") == "control_request"], ["a?", "c?"])

    def test_the_instruction_goes_to_the_thread(self):
        text = Path(Path(__file__).resolve().parents[1] / "bin" / "aiza-codex-chat").read_text()
        self.assertIn('params["developerInstructions"] = WITHDRAW_NOTE', text)
        self.assertIn("[[aiza:withdraw]]", self.relay.__class__.__init__.__globals__["WITHDRAW_NOTE"])

    def test_an_evicted_old_async_ask_closes_its_card(self):
        for i in range(64):
            self.relay.asks[f"cx-old{i:02d}"] = (None, "async", ["q"])
        self.relay.withdraw_async = lambda: None          # only the cap is under test
        self.done([{"title": "new?", "options": ["x"]}])
        self.assertEqual(self.cancels(), ["cx-old00"])
        self.assertEqual(len(self.relay.asks), 64)
