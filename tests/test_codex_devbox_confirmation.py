"""The unsupported devbox confirmation mode must fail before any launch."""
import ast
import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch
from test_shared_search import B

ROOT = Path(__file__).resolve().parents[1]


class DevboxConfirmationTest(unittest.TestCase):
    def test_creation_and_old_resume_rejected_before_side_effects(self):
        for preset in ('codex-chat', 'codex-tui'):
            for extra in ({}, {'resume': 'old-thread', 'replace_session': 'abcdef123456'}):
                with self.subTest(preset=preset, extra=extra), patch.object(B, 'clean_label') as clean:
                    with self.assertRaisesRegex(ValueError, '確認つきでは動きません'):
                        B.create_session(preset, '', skip_permissions=False, **extra)
                    clean.assert_not_called()

    def test_supported_launches_pass_guard(self):
        for preset, skip in [('codex-chat', True), ('codex-tui', True),
                             ('claude-chat', False), ('claude-tui', False),
                             ('mail-shell', False), ('codex-root', False), ('codex-host', False)]:
            with self.subTest(preset=preset), patch.object(B, 'clean_label', side_effect=RuntimeError('past guard')):
                with self.assertRaisesRegex(RuntimeError, 'past guard'):
                    B.create_session(preset, '', skip_permissions=skip)

    def test_legacy_meta_blocks_even_when_request_omits_false(self):
        tree = ast.parse((ROOT / 'bin/aiza-backend').read_text())
        guard = next(n for n in ast.walk(tree) if isinstance(n, ast.If)
                     and '_devbox_consent is not None' in ast.unparse(n)
                     and '(resume or replace_session or fork)' in ast.unparse(n.test))
        code = compile(ast.Module(body=[guard], type_ignores=[]), '<resume guard>', 'exec')
        from types import SimpleNamespace
        for incoming in (True, False, None):
            for source in ('replace', 'fork', 'unresolved'):
                env = dict(preset='codex-chat', resume='thread', replace_session='abcdef123456' if source == 'replace' else None,
                           fork='abcdef123456' if source == 'fork' else None, skip_permissions=incoming,
                           _devbox_consent=None, _REQ=SimpleNamespace(), SESSION_ID_RE=B.SESSION_ID_RE,
                           DevboxCodexConsentRequired=B.DevboxCodexConsentRequired,
                           load_meta=lambda _: {'preset':'codex-chat', 'skip_permissions': False},
                           _devbox_store=lambda: SimpleNamespace(read=lambda _: None))
                with self.assertRaisesRegex(ValueError, '本人による'):
                    exec(code, env)
        # Host record takes precedence over a forged true in box-writable metadata.
        env.update(replace_session='abcdef123456', fork=None,
                   load_meta=lambda _: {'preset':'codex-chat', 'skip_permissions': True},
                   _devbox_store=lambda: SimpleNamespace(read=lambda _: {'skip':False}))
        with self.assertRaises(ValueError): exec(code, env)
        env['_devbox_store'] = lambda: SimpleNamespace(read=lambda _: None)
        with self.assertRaises(B.DevboxCodexConsentRequired): exec(code, env)
        env['_devbox_store'] = lambda: SimpleNamespace(read=lambda _: {'skip':True})
        exec(code, env)  # only host-recorded true can resume without consent

    def test_chat_resume_preserves_false_without_launch(self):
        source = (ROOT / 'static/sessionops.js').read_text()
        start = source.index('  function resumeBody(s) {')
        end = source.index('\n  // Force-stopping', start)
        script = source[start:end] + """
const assert = require('assert');
function computeScreenCols() { return 80; }
function computeScreenRows() { return 24; }
function sessionKind() { return {tui:false, launch:null}; }
const body = resumeBody({id:'test', preset:'codex-chat', launch:null, skip_permissions:false});
assert.strictEqual(body.skip_permissions, false);
"""
        subprocess.run(['node', '-e', script], check=True)

    def test_ui_selection_and_request(self):
        form = (ROOT / 'static/form.js').read_text()
        begin = form.index('    const devboxCodex =')
        block = form[begin:form.index('    skipLabelEl.textContent', begin)]
        ops = (ROOT / 'static/sessionops.js').read_text()
        begin = ops.index('body.skip_permissions = (preset')
        request = ops[begin:ops.index(';', begin)+1]
        script = '''
const assert = require('assert');
const els = {};
const document = {getElementById: (id) => els[id] ||= {}};
const box = document.getElementById('skip-permissions'), note = document.getElementById('codex-devbox-note');
const show = (preset, skip) => {
  const presetEl = {value:preset}, form = {skip}, skipRowEl = {};
  BLOCK
  return skipRowEl;
};
for (const preset of ['codex-chat', 'codex-tui', 'claude-chat', 'mail-shell', 'codex-root']) {
  // the box is as it was left, whichever way; one's own PC (the deployment notes) has a choice of its own
  for (const was of [true, false]) {
    box.checked = was;
    show(preset, 'codex');
    assert.equal(box.checked, was);
    assert.equal(document.getElementById('home-skip-note').hidden, true);
    assert.equal(document.getElementById('home-mode-row').hidden, true);
    assert.equal(show('claude-tui-home1', 'home').hidden, true);
    assert.equal(box.checked, was);
    assert.equal(document.getElementById('home-mode-row').hidden, false);
    assert.equal(document.getElementById('home-skip-note').hidden, false);
    show(preset, 'codex');
    assert.equal(box.checked, was);
  }
  const skipRowEl = show(preset, 'codex');
  const expected = ['codex-chat','codex-tui'].includes(preset);
  assert.equal(skipRowEl.hidden, expected);
  assert.equal(note.hidden, !expected);
  const body = {}, skipPermissionsEl = {checked:false};
  REQUEST
  assert.equal(body.skip_permissions, expected);
}
'''.replace('BLOCK', block).replace('REQUEST', request)
        subprocess.run(['node', '-e', script], check=True)
        html = (ROOT / 'static/index.html').read_text()
        self.assertIn('id="codex-devbox-note" hidden', html)
