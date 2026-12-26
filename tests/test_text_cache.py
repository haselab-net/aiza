"""sb_read_text_cached (aiza-backend): the text of a file is reused only while the file is the same one."""
import importlib.machinery
import importlib.util
import os
import pathlib
import tempfile
import time
import unittest

BACKEND = pathlib.Path(__file__).resolve().parent.parent / "bin" / "aiza-backend"
_l = importlib.machinery.SourceFileLoader("ab_textcache", str(BACKEND))
ab = importlib.util.module_from_spec(importlib.util.spec_from_loader("ab_textcache", _l))
_l.exec_module(ab)


class TextCacheTest(unittest.TestCase):
    def setUp(self):
        self.d = pathlib.Path(tempfile.mkdtemp())
        self.f = self.d / "meta.json"

    def settle(self):
        time.sleep(ab._TEXT_RACY_NS / 1e9 + 0.05)      # a file is kept only once it has been still for a while

    def test_a_same_size_rewrite_right_after_a_read_is_seen(self):
        # what tests/test_xlink.py does: shared_with -> shared_read (the same size), in place, within a few ms
        for i in range(50):
            self.f.write_text('{"shared_with":["a"]}')
            self.assertEqual(ab.sb_read_text_cached(self.f), '{"shared_with":["a"]}')
            self.f.write_text('{"shared_read":["a"]}')
            self.assertEqual(ab.sb_read_text_cached(self.f), '{"shared_read":["a"]}', i)

    def test_same_file_is_reused_and_a_change_is_read(self):
        self.f.write_text('{"a":1}')
        self.settle()
        self.assertEqual(ab.sb_read_text_cached(self.f), '{"a":1}')
        self.assertIn(str(self.f), ab._TEXT_CACHE)
        self.f.write_text('{"a":22}')
        self.assertEqual(ab.sb_read_text_cached(self.f), '{"a":22}')

    def test_same_size_and_mtime_put_back_by_utime_is_still_read_again(self):
        self.f.write_text('{"a":1}')
        st = os.stat(self.f)
        self.settle()
        self.assertEqual(ab.sb_read_text_cached(self.f), '{"a":1}')
        time.sleep(0.05)                                   # past the kernel's coarse clock tick (ctime)
        self.f.write_text('{"a":2}')                       # the same size
        os.utime(self.f, ns=(st.st_atime_ns, st.st_mtime_ns))   # the old mtime back
        self.assertEqual(ab.sb_read_text_cached(self.f), '{"a":2}')

    def test_a_rename_over_it_is_read_again(self):
        self.f.write_text('{"a":1}')
        self.settle()
        ab.sb_read_text_cached(self.f)
        tmp = self.d / "t"
        tmp.write_text('{"a":3}')
        os.replace(tmp, self.f)
        self.assertEqual(ab.sb_read_text_cached(self.f), '{"a":3}')

    def test_a_link_is_never_kept(self):
        real = self.d / "real.json"
        real.write_text('{"a":4}')
        self.f.symlink_to(real)
        ab._TEXT_CACHE.pop(str(self.f), None)
        self.assertEqual(ab.sb_read_text_cached(self.f), '{"a":4}')
        self.assertNotIn(str(self.f), ab._TEXT_CACHE)


if __name__ == "__main__":
    unittest.main()
