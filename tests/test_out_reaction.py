"""Offline DOM contract. No browser or real Slack connection."""
import subprocess
import unittest
from pathlib import Path


class SlackReactionTest(unittest.TestCase):
    def test_bound_action(self):
        src = (Path(__file__).resolve().parents[1] / "bin/aiza-out").read_text()
        js = src[src.index("function slackWorkspace("):src.index("function slackTarget(")]
        subprocess.run(["node", "--input-type=module"], input=js + r"""
import assert from 'node:assert/strict';
const link = 'https://ws.slack.com/archives/C1/p1700000000000100';
const path = '/client/T1/C1';
const t = {...reactionTarget(link, 'eyes'), link, path};
assert.equal(t.ts, '1700000000.000100');
assert.equal(slackWorkspace('https://app.slack.com/client/T1/C1'), 'T1');
for (const u of ['https://app.slack.com/client', 'https://ws.slack.com.invalid/archives/C1', 'https://ws.slack.com@bad.invalid/', 'https://ws.slack.com:444/archives/C1']) assert.equal(slackWorkspace(u), '');
assert.throws(()=>reactionTarget(link + '?thread_ts=1700000000.000100&cid=C2','eyes'));
assert.throws(()=>reactionTarget(link,'eyes\n'));
assert(slackSignIn('https://ws.slack.com/signin',t.workspace));
assert(!slackSignIn('https://other.slack.com/signin',t.workspace));
const err = new Error('timeout');
await slackFailure({ev:async()=> 'https://slack.com/signin'},err,t.workspace);
assert.match(err.message,/ログインが切れ/);
const fail = new Error('timeout');
await slackFailure({ev:async js=> js==='location.href' ? link : true},fail,t.workspace);
assert.match(fail.message,/ログインが切れ/);
globalThis.location = {origin:'https://app.slack.com', pathname:path};
let clicks=0;
function node(attrs={}) {
  return {getClientRects:()=>[1],closest:()=>null, getAttribute:k=>attrs[k]??null,querySelector:()=>null,
    click(){clicks++; attrs['aria-pressed']='true'}};
}
let buttons=[], add=[];
const row=node({'data-item-key':t.ts});
const inRow=s=>s==='[data-item-key]'?row:null;
const anchor=Object.assign(node(),{href:link,closest:inRow});
let stamps=[anchor];
const head=node({'data-team-id':'T1','data-team-domain':'ws'});
head.querySelectorAll=()=>[];
let heads=[head];
row.querySelectorAll=s=>s==='a[href]'?[anchor]:s.includes('c-timestamp')?stamps:s.includes('add_reaction')?add:buttons;
globalThis.document={querySelectorAll:s=>s.includes('team_menu')?heads:[row]};
assert.equal(reactionStep(t,'add'),'unknown');
const choice=state=>Object.assign(node({'data-emoji-name':'eyes','aria-pressed':state}),{closest:inRow});
buttons=[choice(null)];
assert.equal(reactionStep(t,'add'),'unknown');
buttons=[choice('false'),choice('false')];
assert.equal(reactionStep(t,'add'),'unknown');
buttons.pop();
location.pathname='/client/T2/C1';
assert.equal(reactionStep({...t,path:location.pathname},'add'),'wrong');
location.pathname=path;
heads=[];
assert.equal(reactionStep(t,'add'),'wrong');
heads=[head];
stamps=[];
assert.equal(reactionStep(t,'add'),'unknown');
stamps=[anchor,anchor];
assert.equal(reactionStep(t,'add'),'unknown');
stamps=[anchor];
anchor.closest=s=>s.includes('message-text')?{}:inRow(s);
assert.equal(reactionStep(t,'add'),'unknown');
anchor.closest=inRow;
location.pathname='/client/T2/C1';
assert.equal(reactionStep(t,'add'),'wrong');
location.pathname=path;
location.origin='https://app.slack.com.invalid';
assert.equal(reactionStep(t,'add'),'wrong');
location.origin='https://app.slack.com';
anchor.href=link+'1';
assert.equal(reactionStep(t,'add'),'unknown');
anchor.href=link;
assert.equal(clicks,0);
assert.equal(reactionStep(t,'add'),'clicked');
assert.equal(reactionStep(t,'add'),'present');
assert.equal(clicks,1);
buttons=[];
add=[node({'aria-expanded':'true','aria-controls':'p'})];
add[0].closest=inRow;
const picker=node();
const opt=choice('false');
picker.querySelectorAll=()=>[opt];
document.getElementById=id=>id==='p'?picker:null;
assert.equal(reactionStep(t,'choose'),'clicked');
assert.equal(reactionStep(t,'choose'),'unknown');
assert.equal(clicks,2);
""", text=True, check=True, timeout=10)
