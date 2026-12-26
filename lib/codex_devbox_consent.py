"""Host-only launch settings and single-use browser consent challenges."""
import json
import os
import secrets
import threading
import time
from pathlib import Path


class Store:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.lock = threading.RLock()
        self.pending = {}

    def read(self, sid):
        path = self.directory / (sid + '.json')
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        except FileNotFoundError:
            return None
        with os.fdopen(fd) as f:
            value = json.load(f)
        if not isinstance(value, dict) or type(value.get('skip')) is not bool:
            raise ValueError('起動設定の記録を確認できません')
        return value

    def record(self, sid, skip, kind):
        """kind: 'claude' or 'codex' (a record without one, from before, is a Codex's)."""
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        self._write(sid, json.dumps(dict(skip=skip, kind=kind, revision=secrets.token_hex(16))))

    def _write(self, sid, text):
        temp = self.directory / ('.' + secrets.token_hex(16))
        fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, 'w') as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, self.directory / (sid + '.json'))

    def raw(self, sid):
        """The record as it is written (None: none), for put_raw to put back when a start fails."""
        try:
            fd = os.open(self.directory / (sid + '.json'), os.O_RDONLY | os.O_NOFOLLOW)
        except OSError:
            return None
        with os.fdopen(fd) as f:
            return f.read()

    def put_raw(self, sid, text):
        if text is None:
            self.forget(sid)
        elif text != self.raw(sid):
            self._write(sid, text)

    def forget(self, sid):
        (self.directory / (sid + '.json')).unlink(missing_ok=True)

    def prepare(self, sid, browser, snapshot):
        now = time.monotonic()
        self.pending = {k: v for k, v in self.pending.items() if v['expires'] > now}
        if sid in self.pending:
            raise ValueError('この会話の確認がすでに開いています。取り消してからやり直してください')
        nonce = secrets.token_urlsafe(32)
        self.pending[sid] = dict(nonce=nonce, browser=browser, snapshot=snapshot, expires=now + 120)
        return nonce

    def consume(self, sid, browser, nonce, snapshot):
        value = self.pending.pop(sid, None)
        if (not value or value['expires'] <= time.monotonic() or value['browser'] != browser
                or not isinstance(nonce, str) or not secrets.compare_digest(value['nonce'], nonce)
                or value['snapshot'] != snapshot):
            raise ValueError('確認が失効しました。会話を選び直してください')
