"""Synthetic local browser test: owner UI, explicit consent and transient key."""
import unittest
from page_run import run_page
from test_page_flow import CHROME

PROBE=r'''
setTimeout(async () => {
  const out = {};
  try {
    const realApi = api;
    let available = false, registrations = [], registrationsSent = 0, revokes = 0, release = null, fail = false;
    api = (path, options) => {
      if (!/\/sessions\/fixture\/(webhooks|bridge)$/.test(path)) return realApi(path, options);
      const body = JSON.parse(options.body);
      if (options.method !== 'POST' || path.includes('?')) throw new Error('bad transport');
      if (body.action === 'list') return Promise.resolve({available, registrations});
      if (body.action === 'revoke') { revokes++; registrations[0].active=false; return Promise.resolve({ok:true}); }
      if (body.action === 'register') {
        registrationsSent++;
        out.sentWithConsent = body.scope.allow_body === true;
        out.secretOnlyInRequest = body.secret === 'fictional_ui_test_key';
        if (fail) return Promise.reject(new Error('fixture failure'));
        return new Promise((resolve) => { release = () => { registrations=[{id:'registered-fixture',active:true,source:'bridge',spec:body.scope}]; resolve(registrations[0]); }; });
      }
      throw new Error('unexpected operation');
    };
    const session = {id:'fixture',preset:'claude-chat'};
    await externalNoticeDialog(session, 'webhooks');
    let dialog=document.querySelector('[data-notice-kind=webhooks]');
    out.disabledVisible=dialog.textContent.includes('まだ有効になっていません') && dialog.querySelector('fieldset').disabled;
    window.aizaPops.close(dialog);
    available=true;
    await externalNoticeDialog(session,'bridge');
    dialog=document.querySelector('[data-notice-kind=bridge]');
    const field=(key)=>dialog.querySelector('[data-notice-field='+key+']');
    const values={service:'slack',organization:'Tfixture',installation:'Afixture',channel:'Cfixture',thread:'1000.000001',sender:'Ufixture',work_scope:'架空の確認作業だけ'};
    for (const [key,value] of Object.entries(values)) { field(key).value=value; field(key).dispatchEvent(new Event('input',{bubbles:true})); }
    const consent=dialog.querySelector('[data-notice-consent]');
    field('secret').value='fictional_ui_test_key';
    out.passwordMasked=field('secret').type==='password' && field('secret').autocomplete==='off';
    await dialog.querySelector('form').onsubmit({preventDefault(){}});
    out.noImplicitConsent=registrationsSent===0;
    consent.checked=true;
    field('sender').dispatchEvent(new Event('input',{bubbles:true}));
    out.targetChangeRequiresConsent=!consent.checked;
    consent.checked=true;
    const pending=dialog.querySelector('form').onsubmit({preventDefault(){}});
    out.keyClearedBeforeResponse=field('secret').value==='';
    out.busyDisabled=dialog.querySelector('fieldset').disabled;
    release(); await pending;
    out.registeredVisible=dialog.querySelector('[data-notice-rows]').textContent.includes('registered-fixture') && dialog.textContent.includes('架空の確認作業だけ');
    out.noKeyInDom=!dialog.textContent.includes('fictional_ui_test_key') && ![...document.querySelectorAll('input')].some(x=>x.value==='fictional_ui_test_key');
    out.noKeyInStorage=!JSON.stringify({...localStorage,...sessionStorage}).includes('fictional_ui_test_key');
    await dialog.querySelector('[data-notice-rows] button').onclick();
    out.revoked=revokes===1 && dialog.querySelector('[data-notice-rows]').textContent.includes('解除済み');
    consent.checked=true; field('secret').value='fictional_ui_test_key'; fail=true;
    await dialog.querySelector('form').onsubmit({preventDefault(){}});
    out.unknownNotRetried=registrationsSent===2 && dialog.textContent.includes('自動再送はしません') && field('secret').value==='';
    field('secret').value='fictional_ui_test_key';
    const secret=field('secret');
    window.aizaPops.close(dialog); await Promise.resolve(); await Promise.resolve();
    out.closedClearsKey=secret.value==='';
  } catch (error) { out.failure=error.name+': '+error.message; }
  const pre=document.createElement('pre'); pre.id='probe-out'; pre.textContent=JSON.stringify(out); document.body.append(pre);
}, 1800);
'''

@unittest.skipUnless(CHROME,'headless Chrome required')
class ExternalNoticeUITest(unittest.TestCase):
    def test_register_review_revoke_consent_and_secret_lifetime(self):
        out=run_page(PROBE,budget=14000)
        self.assertNotIn('failure',out,out.get('failure'))
        self.assertNotIn('unfinished',out)
        for key in ('disabledVisible','passwordMasked','noImplicitConsent','targetChangeRequiresConsent','keyClearedBeforeResponse','busyDisabled','registeredVisible','noKeyInDom','noKeyInStorage','revoked','unknownNotRetried','closedClearsKey','sentWithConsent','secretOnlyInRequest'):
            self.assertTrue(out.get(key),key)

if __name__=='__main__': unittest.main()
