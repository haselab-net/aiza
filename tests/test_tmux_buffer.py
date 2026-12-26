"""Exercise the production parser with anonymous pipes and a counting raw stream."""
import ast
import io
import os
from pathlib import Path
import queue
import threading
import unittest
from types import SimpleNamespace


def controller():
    tree = ast.parse((Path(__file__).resolve().parents[1]/"bin/aiza-backend").read_text())
    cls = next(x for x in tree.body if isinstance(x, ast.ClassDef) and x.name == "TmuxControl")
    ns = {"io": io, "queue": queue, "threading": threading, "time": __import__("time"),
          "TMUX_CTL_RETRY_INTERVAL": 30}
    exec(compile(ast.Module(body=[cls], type_ignores=[]), "control", "exec"), ns)
    return ns["TmuxControl"]


class Counting(io.RawIOBase):
    def __init__(self, data):
        self.data = io.BytesIO(data)
        self.calls = 0

    def readable(self):
        return True

    def readinto(self, buf):
        self.calls += 1
        return self.data.readinto(buf)


class ControlTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.control = controller()

    def pipe(self, c):
        r, w = os.pipe()
        writer = os.fdopen(w, "wb", buffering=0)
        self.addCleanup(writer.close)
        proc = SimpleNamespace(stdout=os.fdopen(r, "rb", buffering=0), kill=writer.close, wait=lambda timeout: None)
        c.proc = proc
        target = c.blocks = queue.Queue()
        thread = threading.Thread(target=c._reader, args=(proc, target), daemon=True)
        thread.start()
        return writer, target, thread, proc

    def test_open_pipe_and_following_block(self):
        c = self.control("host")
        w, q, thread, proc = self.pipe(c)
        w.write(b"%notice\n%begin 1\r\n\xe3")
        w.write(b"\x81\x82\r\n%end 1\r")
        w.write(b"\n")
        self.assertEqual(q.get(timeout=2), (True, ["あ"]))
        self.assertTrue(thread.is_alive())
        w.write(b"%begin 2\nerr\n%error 2\n%begin 3\nok\n%end 3\n")
        self.assertEqual(q.get(timeout=2), (False, ["err"]))
        self.assertEqual(q.get(timeout=2), (True, ["ok"]))
        w.close()
        self.assertIsNone(q.get(timeout=2))
        thread.join(2)
        self.assertTrue(proc.stdout.closed)

    def test_old_queue_does_not_follow_restart(self):
        c = self.control("host")
        old, oldq, first, _ = self.pipe(c)
        new, newq, second, _ = self.pipe(c)
        old.write(b"%begin 1\nold\n%end 1\n")
        old.close()
        self.assertEqual(oldq.get(timeout=2), (True, ["old"]))
        self.assertIsNone(oldq.get(timeout=2))
        self.assertTrue(newq.empty())
        new.write(b"%begin 2\npartial")
        with c.lock:
            c._stop()
        self.assertIsNone(newq.get(timeout=2))
        for t in first, second:
            t.join(2)
            self.assertFalse(t.is_alive())

    def test_call_count_and_utf8_boundary(self):
        c = self.control("host")
        content = "x" * (io.DEFAULT_BUFFER_SIZE - len(b"%begin 1\n") - 1) + "あ" + "a" * 65536
        data = ("%begin 1\n" + content + "\n%end 1\n").encode()
        old, new = Counting(data), Counting(data)
        a, b = queue.Queue(), queue.Queue()
        c._read_blocks(old, a)
        c._reader(SimpleNamespace(stdout=new), b)
        self.assertEqual(a.get_nowait(), (True,[content]))
        self.assertEqual(b.get_nowait(), (True,[content]))
        self.assertLess(new.calls * 100, old.calls)
        self.assertTrue(new.closed)
        print("raw / buffered reads", old.calls, new.calls)
