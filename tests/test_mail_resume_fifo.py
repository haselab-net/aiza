"""Use a disposable host FIFO. No mailbox, owner data or live service."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from test_shared_search import B


class MailResume(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.sid = '0123456789ab'
        self.thread = '019a0000-0000-7000-8000-0123456789ab'
        self.root = Path(tmp.name)
        self.d = self.root / self.sid
        self.d.mkdir()
        self.sent = self.d / 'chat.sent'
        self.sent.touch()
        self.fifo = self.d / 'chat.in'
        self.reader = self.open_reader()
        self.pins = (self.fifo.stat(), self.sent.stat())
        self.scope = patch.multiple(B, MAIL_CHAT_DIR=self.root, chat_root=lambda sid: False,
            chat_ssh=lambda sid: None, chat_mail=lambda sid: self.d, load_meta=lambda sid: {},
            spawn_kind_of=lambda sid: 'mail', session_unlock_location=lambda *a: None,
            _beneath_split=lambda p: None, set_task=lambda *a: None, _ask_close_later=lambda *a: None)
        self.scope.start()
        self.addCleanup(self.scope.stop)

    def open_reader(self):
        os.mkfifo(self.fifo, 0o600)
        fd = os.open(self.fifo, os.O_RDWR | os.O_NONBLOCK)
        self.addCleanup(os.close, fd)
        return fd

    def check(self, fifo, sent):
        return all(os.path.samestat(st, os.fstat(fd)) for st, fd in zip(self.pins, (fifo,sent)))

    def send(self, msg, check=None):
        B.chat_send(self.sid, msg, plain=True, mail_thread=self.thread, mail_check=check or self.check)

    def test_initial_and_followup(self):
        for text in ('initial','/model followup'):
            self.send(text)
            row = json.loads(os.read(self.reader, 4096))
            self.assertEqual((row['session_id'],row['message']['content']), (self.thread,text))
        # Each line starts with a newline of its own, so one cut short before it cannot join it.
        self.assertEqual(self.sent.read_text(),
                         ''.join(f'\n{hashlib.sha256(t.encode()).hexdigest()}\n' for t in ('initial','/model followup')))

    def test_fail_before_write(self):
        for check in (lambda *_:False, lambda *_:1):
            with self.assertRaises(RuntimeError): self.send('denied',check)
        self.sent.rename(self.d/'old')
        self.sent.touch()
        with self.assertRaises(RuntimeError): self.send('replaced')
        self.assertEqual(self.sent.stat().st_size, 0)
        self.sent.unlink()
        (self.d/'old').rename(self.sent)
        self.fifo.unlink()
        other = self.open_reader()
        with self.assertRaises(RuntimeError): self.send('wrong FIFO')
        self.assertEqual(self.sent.stat().st_size, 0)
        for reader in (other, self.reader):
            with self.assertRaises(BlockingIOError): os.read(reader, 1)

    def test_missing_check(self):
        with self.assertRaises(B.ChatSendGone):
            B.chat_send(self.sid, 'denied', plain=True, mail_thread=self.thread)
        self.assertEqual(self.sent.stat().st_size, 0)
