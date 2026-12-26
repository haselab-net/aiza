import test from 'node:test';
import assert from 'node:assert/strict';
import vm from 'node:vm';
import { readFileSync } from 'node:fs';

const src = readFileSync(new URL('../digest/server.mjs', import.meta.url),'utf8');
const action = src.slice(src.indexOf('async function heldAct('),src.indexOf('function heldOpened('));
test('held release requires confirmation and reports cancelled or unresolved actions', async () => {
  for (const mode of ['cancel','error','removed','held','release']) {
    let posts=0, starts=0;
    const messages=[], btn={disabled:false,isConnected:mode!=='removed'};
    const ctx={ITEMS:{row:{held:mode==='held'}}, QB:'/', L:k=>k,
      popConfirm:async()=>{if(mode==='error')throw Error();return mode!=='cancel'},
      popToast:k=>messages.push(k), fetch:async()=>{posts++;return {ok:true}},
      refreshItem:async()=>true, CSS:{escape:x=>x}, document:{querySelector:()=>({})},
      window:{digestBusy:async()=>{starts++}}};
    vm.runInNewContext(action,ctx);
    await Promise.all([ctx.heldAct('row','release',btn),ctx.heldAct('row','release',btn)]);
    assert.equal(posts,Number(['held','release'].includes(mode)),mode);
    assert.equal(starts,Number(mode==='release'),mode);
    if(mode!=='release')assert.equal(btn.disabled,false);
    assert.deepEqual(messages,mode==='release'?[]:[mode==='held'?'mail.held_unverified':
      mode==='error'?'mail.held_no_confirm':'mail.held_cancelled']);
  }
});
