"""A 4xx/5xx answer leaves one line in the log saying where it was refused (2026-12-05, the 担当: a POST
/sessions 400 could not be traced): the route with ids and names left out, the error's kind and the
function and line it was raised at -- never its text.

    python3 -m unittest discover -s tests -v
"""
import unittest
from unittest import mock

from test_shared_search import B


class RefusalLogTest(unittest.TestCase):
    def logged(self, path, raise_it):
        got = []
        with mock.patch.object(B, "log", got.append):
            if raise_it:
                try:
                    B.create_session("no-such-preset", "名前 secret")
                except ValueError:
                    B.refusal_log("POST", path, 400)
            else:
                B.refusal_log("POST", path, 403)
        return got

    def test_route_kind_and_place_not_the_text(self):
        (line,) = self.logged("/sessions", True)
        self.assertRegex(line, r"^refused POST /sessions 400 \(ValueError at create_session:\d+\)$")
        self.assertNotIn("secret", line)
        self.assertNotIn("no-such-preset", line)

    def test_ids_and_names_left_out(self):
        (line,) = self.logged("/sessions/0123456789ab/out/秘密の名前.pdf?x=1", False)
        self.assertEqual(line, "refused POST /sessions/<x>/out/<x> 403 (no exception: a check in the route)")


if __name__ == "__main__":
    unittest.main()
