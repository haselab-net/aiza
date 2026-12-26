"""The digest's server started from what docker/Dockerfile and docker/room/Dockerfile put into their images
(tests/docker_layout.py; no Docker). Why this test: the room's image named the server's files one by one, the
server came to read more of them, and in a room it ended at its first import (2026-12-24; to be seen only once
a room was opened). And its licences (README 第三者の部品) go with it: it is installed without static/vendor.

    python3 -m unittest discover -s ext/digest/tests -p 'test_digest_images.py' -v
"""
import hashlib
import hmac
import json
import os
import pwd
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tests"))
from docker_layout import DOCKER, ROOT, Image  # noqa: E402
from free_port import free_port

ME = pwd.getpwuid(os.getuid()).pw_name
CLEAN = {k: v for k, v in os.environ.items() if not k.startswith(("DIGEST_", "MAILBOX_", "AIZA_"))}


class Digest(Image):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="aiza-test-seat-")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)

    def serve(self, code, data, **env):
        """The digest's page as its owner gets it, from the server started in `code`."""
        port, key = free_port(), "test-key"
        (self.home / "viewer.key").write_text(key + "\n")
        log = open(self.home / "server.log", "w+")
        self.addCleanup(log.close)
        p = subprocess.Popen(["node", str(code / "server.mjs")], stdout=log, stderr=log, stdin=subprocess.DEVNULL, cwd="/",
                             env={**CLEAN, "HOME": str(self.home), "DIGEST_DATA": str(data), "DIGEST_HOST": "127.0.0.1",
                                  "DIGEST_PORT": str(port), "DIGEST_VIEWER_KEY": str(self.home / "viewer.key"),
                                  "DIGEST_NOTIFY_URL": "http://127.0.0.1:9/notify", **env})
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        exp = str(int(time.time()) + 600)
        sign = {"X-Aiza-User": ME, "X-Aiza-Exp": exp,
                "X-Aiza-Sig": hmac.new(key.encode(), f"{ME}\n{exp}".encode(), hashlib.sha256).hexdigest()}
        said = lambda: (self.home / "server.log").read_text()[-2000:]
        for _ in range(150):
            if p.poll() is not None:
                self.fail(f"the digest's server ended: {said()}")
            try:
                with urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}/", headers=sign), timeout=10) as r:
                    return r.read().decode()
            except urllib.error.HTTPError as e:
                self.fail(f"the digest's page: {e.code}: {said()}")
            except OSError:
                time.sleep(0.1)
        self.fail(f"the digest's server did not answer: {said()}")

    def test_nothing_of_the_digests_private_side(self):
        names = [f.relative_to(self.image).as_posix() for f in self.image.rglob("*")]
        self.assertEqual([n for n in names if re.search(r"digest/(private|tools|test)(/|$)", n)], [])


class RoomImage(Digest, unittest.TestCase):
    dockerfile = DOCKER / "room" / "Dockerfile"

    def test_the_digest_starts_on_the_sample(self):
        data = self.home / "digest-demo"        # as docker/room/start-backend makes it
        (data / "local").mkdir(parents=True)
        sample = self.image / "opt" / "aiza-digest-sample"
        shutil.copy(sample / "items.json", data / "items.json")
        shutil.copy(sample / "config.json", data / "local" / "config.json")
        page = self.serve(self.image / "opt" / "aiza-digest", data, DIGEST_NO_TOOLS="1")
        self.assertIn(json.loads((sample / "items.json").read_text())["items"][0]["title"], page)


class DockerVersionImage(Digest, unittest.TestCase):
    dockerfile = DOCKER / "Dockerfile"

    def test_the_digest_starts_once_set_up(self):
        code = self.image / "opt" / "sandbox-shared" / "email-digest" / "digest"
        data = self.home / "digest"
        env = {**CLEAN, "HOME": str(self.home), "MAILBOX_HOME": str(self.home), "DIGEST_DATA": str(data)}
        r = subprocess.run(["node", str(code / "setup.mjs"), "init", "--name", "見本", "--sources", "gmail"], env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr or r.stdout)
        self.assertTrue((data / "start.sh").is_file())
        page = self.serve(code, data, MAILBOX_HOME=str(self.home))
        self.assertIn("<title>新着まとめ</title>", page)


class Licenses(unittest.TestCase):
    def test_its_own_copies(self):
        code, vendor = ROOT / "email-digest" / "digest", ROOT / "static" / "vendor"
        for name in ("tailwindcss", "shadcn"):
            self.assertEqual((code / f"LICENSE-{name}").read_bytes(), (vendor / f"LICENSE-{name}").read_bytes(), name)
        # Lucide's without two names of its list that are words the digest's public files must not have
        # (test/purity.test.mjs); every notice is whole, and icons.js here has neither icon
        own = re.sub(r"\n\(In this copy .*\)\n", "", (code / "LICENSE-lucide").read_text())
        full = (vendor / "LICENSE-lucide").read_text()
        self.assertEqual(own, full.replace(", zoom-in, zoom-out\n", "\n"))
        self.assertNotIn("zoom", (code / "icons.js").read_text())
        self.assertIn("LICENSE-lucide", (code / "icons.js").read_text()[:600])
        head = (code / "shadcn.css").read_text()[:400]
        self.assertIn("LICENSE-tailwindcss", head)
        self.assertIn("LICENSE-shadcn", head)


if __name__ == "__main__":
    unittest.main()
