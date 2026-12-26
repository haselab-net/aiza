// The shared the deployment notes interaction, kept in the digest bundle so
// it works when the inbox is a cross-origin iframe.
window.digestBusy = function (btn, work, options = {}) {
  if (btn.getAttribute('aria-busy') === 'true') return Promise.resolve();
  btn.setAttribute('aria-busy', 'true');
  btn.classList.remove('busy-fail');
  const timer = setTimeout(() => {
    if (!btn.isConnected || btn.getAttribute('aria-busy') !== 'true') return;
    const note = document.createElement('span');
    note.className = 'busy-note';
    note.setAttribute('role', 'status');
    note.textContent = options.note || '処理中…';
    btn.after(note);
    btn._digestBusyNote = note;
  }, 3000);
  const end = () => {
    clearTimeout(timer);
    btn.removeAttribute('aria-busy');
    if (btn._digestBusyNote) { btn._digestBusyNote.remove(); btn._digestBusyNote = null; }
  };
  return Promise.resolve().then(work).then(value => { end(); return value; }, error => {
    end();
    btn.classList.add('busy-fail');
    setTimeout(() => btn.classList.remove('busy-fail'), 1200);
    throw error;
  });
};
