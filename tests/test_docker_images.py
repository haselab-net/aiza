"""docker/Dockerfile and docker/room/Dockerfile, without Docker (docker_layout.py): every script an image's
start-up names is in the image, and the work tree's store starts as the container starts it. Why this test:
the store came to want a ledger made once by hand, which nobody does in a container (2026-12-24), so the
demo's rooms would have had no tree. docker/test.sh and docker/demo-host/aiza-demo-check see the real images.

    python3 -m unittest discover -s tests -p 'test_docker_images.py' -v
"""
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from docker_layout import DOCKER, ROOT, Image

CLEAN = {k: v for k, v in os.environ.items() if not k.startswith("AIZA_")}


class StartUp(Image):
    def test_what_the_start_up_runs_is_in_the_image(self):
        entry = re.search(r'^ENTRYPOINT \["([^"]+)"\]', self.dockerfile.read_text(), re.M)[1]
        look, seen = [entry], set()
        while look:
            p = look.pop()
            if p in seen:
                continue
            seen.add(p)
            f = Path(self.image, *Path(p).parts[1:])
            self.assertTrue(f.is_file(), f"{p} is run at start-up but not in the image")
            if f.read_bytes()[:9] == b"#!/bin/sh":
                code = "\n".join(l for l in f.read_text().splitlines() if not l.lstrip().startswith("#"))
                look += re.findall(r"/usr/local/s?bin/[\w-]+|/opt/[\w/-]+\.mjs", code)
        self.assertIn("/usr/local/sbin/aiza-tree-store", seen)
        self.assertIn("/usr/local/sbin/aiza-gateway", seen)


class RoomImage(StartUp, unittest.TestCase):
    dockerfile = DOCKER / "room" / "Dockerfile"


class DockerVersionImage(StartUp, unittest.TestCase):
    dockerfile = DOCKER / "Dockerfile"


class TreeStoreStart(unittest.TestCase):
    """docker/start-tree-store, with this repository's own store."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="aiza-test-ts-")
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.data = self.dir / "data"
        # root's part, played by whoever runs the test: the store asks only its effective uid
        store = self.dir / "store"
        store.write_text(f"#!{sys.executable}\nimport os, runpy, sys\nos.geteuid = lambda: 0\n"
                         f"open({str(self.dir / 'runs')!r}, 'a').write(' '.join(sys.argv[1:]) + '|' + os.environ.get('AIZA_TREE_NOTIFY_HELPER', '-') + '\\n')\n"
                         f"runpy.run_path({str(ROOT / 'bin' / 'aiza-tree-store')!r}, run_name='__main__')\n")
        store.chmod(0o755)
        self.env = {**CLEAN, "AIZA_TREE_DIR": str(self.data), "AIZA_TREE_SOCK_DIR": str(self.dir / "run"),
                    "AIZA_TREE_STORE": str(store), "PYTHONDONTWRITEBYTECODE": "1"}

    def start(self):
        p = subprocess.Popen(["sh", str(DOCKER / "start-tree-store")], env=self.env, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True)
        self.addCleanup(p.stdout.close)
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        return p

    def ask(self, p, req):
        for _ in range(150):
            if p.poll() is not None:
                self.fail(f"the store ended: {p.stdout.read()}")
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                s.connect(str(self.dir / "run" / "sock"))
                s.sendall((json.dumps(req) + "\n").encode())
                return json.loads(s.makefile().readline())
            except (FileNotFoundError, ConnectionRefusedError):
                time.sleep(0.1)
            finally:
                s.close()
        self.fail("the store did not answer")

    def runs(self):
        return [l.split("|") for l in (self.dir / "runs").read_text().splitlines()]

    def test_a_new_container_gets_a_working_tree_and_keeps_it(self):
        p = self.start()
        made = self.ask(p, {"op": "add", "title": "見本の枝"})
        self.assertTrue(made.get("ok"), made)
        self.assertEqual([r[0] for r in self.runs()], ["--init-notice-epochs", ""])
        self.assertEqual(self.runs()[-1][1], "")            # no Discord notices from a container
        ledger = json.loads((self.data / "notice-epochs.json").read_text())["epoch"]
        p.kill()
        p.wait()
        p = self.start()                                    # the container started again
        self.assertIn("見本の枝", [n["title"] for n in self.ask(p, {"op": "list"})["nodes"]])
        self.assertEqual([r[0] for r in self.runs()], ["--init-notice-epochs", "", ""])
        self.assertEqual(json.loads((self.data / "notice-epochs.json").read_text())["epoch"], ledger)

    def test_a_tree_without_its_ledger_is_not_given_a_new_one(self):
        self.data.mkdir(mode=0o700)
        (self.data / "nodes.json").write_text("{}")
        p = self.start()
        self.assertNotEqual(p.wait(timeout=30), 0)
        self.assertEqual([r[0] for r in self.runs()], [""])
        self.assertFalse((self.data / "notice-epochs.json").exists())


if __name__ == "__main__":
    unittest.main()
