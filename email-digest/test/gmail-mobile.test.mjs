import test from 'node:test';
import assert from 'node:assert/strict';
import vm from 'node:vm';
import { makeBox, startServer, PRIVATE } from './helpers.mjs';

const id = '18a0000000000001', tid = '18a0000000000002';
const base = 'https://mail.google.com/mail/mu/mp/39/#cv/all/';
const desktop = 'https://mail.google.com/mail/u/0/#all/example';
const item = { id:'mail:' + id, threadId:tid, source:'mail', link:desktop,
  title:'fixture', summary:'s', action:'a', status:'未決', time:'2026-11-01T09:00', from:'x' };

test('Gmail on initial and newly fetched rows, at click time only', async () => {
  const b = makeBox({ drop:PRIVATE, publicOnly:true, items:{items:[item],runs:[]} });
  const s = await startServer(b);
  try {
    const html = (await s.get('/email/')).text;
    const late = (await s.get('/email/row?id=' + encodeURIComponent(item.id))).text;
    for (const row of [html, late]) assert.ok(row.includes('href="' + desktop + '" data-mobile="' + base + tid + '"'));
    const mobile = late.match(/data-mobile="([^"]+)"/)[1];
    const code = html.slice(html.indexOf('function gmailThread(a)'), html.indexOf('// End Gmail links.'));
    let click, restore;
    const navigator = {userAgent:'Desktop', maxTouchPoints:5};
    vm.runInNewContext(code, {URL, navigator, setTimeout: f => {restore=f;},
      document:{addEventListener(k,f,capture){assert.equal(k,'click'); assert.ok(capture); click=f;}}});
    const heldCode=html.split('\n').find(line=>line.startsWith("document.addEventListener('click',e=>{const b=e.target.closest") && line.includes('[data-on]'));
    let heldClick, recorded=0;
    vm.runInNewContext(code+'\n'+heldCode, {URL,navigator,setTimeout:f=>{restore=f;},
      document:{addEventListener(k,f){if(heldClick)click=heldClick; heldClick=f;}},
      onAct(){recorded++;}});
    const tryLink = (href=desktop, value=mobile, patch={}, inRow=true) => {
      const a = {href, dataset:{mobile:value}, closest:()=>inRow, getAttribute:()=>href,
        setAttribute(k,v){assert.equal(k,'href'); this.href=v;}};
      restore=null;
      click({button:0,isTrusted:true,target:{closest:()=>a},...patch});
      const link=a.href;
      restore?.();
      assert.equal(a.href,href);
      return link;
    };
    assert.equal(tryLink(),desktop);
    for (const ua of ['iPhone','iPad','Macintosh']) {
      navigator.userAgent=ua;
      assert.equal(tryLink(),base + tid);
    }
    const intent='intent://mail.google.com/mail/u/0/#all/'+tid
      +'#Intent;scheme=https;package=com.google.android.gm;S.browser_fallback_url='
      +encodeURIComponent(base+tid)+';end';
    navigator.userAgentData={mobile:true,platform:'Android'};
    navigator.userAgent='Mobile';
    assert.equal(tryLink(),base+tid);
    delete navigator.userAgentData;
    navigator.userAgent='Mozilla/5.0 (Linux; Android 15)';
    assert.equal(tryLink(desktop+'?private=never'),base+tid);
    assert.equal(tryLink(desktop, mobile+';package=bad'),desktop);
    const held = (href, tamper=false) => {
      let prevented=false;
      const a={tagName:'A', href, dataset:{mobile}, closest:()=>true,
        getAttribute:k=>k==='href'?href:null,setAttribute(k,v){this.href=v;}};
      const e={button:0,isTrusted:true,target:{closest:()=>a},preventDefault(){prevented=true;}};
      restore=null; click(e);
      if(tamper)a.href='intent://other';
      heldClick(e); restore?.();
      return prevented;
    };
    assert.equal(held(desktop),false);
    assert.equal(held(desktop,true),true);
    assert.equal(held(intent),true);
    assert.equal(held('https://example.org/'),true);
    assert.equal(recorded,4);
    for (const patch of [{ctrlKey:true},{altKey:true},{shiftKey:true},{metaKey:true},{button:1},{isTrusted:false}])
      assert.equal(tryLink(desktop,mobile,patch),desktop);
    for (const bad of ['https://mail.google.com.example/mail/', 'https://u@mail.google.com/mail/',
      'https://mail.google.com:8443/mail/', 'http://mail.google.com/mail/', 'https://mail.google.com/other'])
      assert.equal(tryLink(bad),bad);
    for (const bad of [mobile+'x', mobile+'\n',mobile.slice(0,-1), 'https://example.org/'+tid, 'x'+mobile])
      assert.equal(tryLink(desktop,bad),desktop);
    assert.equal(tryLink(desktop,mobile,{},false),desktop);
  } finally { await s.stop(); b.cleanup(); }
});
