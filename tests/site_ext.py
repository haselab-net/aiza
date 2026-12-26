"""For the core's tests that also read a lab-only extension (ext/README.md): the public repository has the
core's tests without those extensions, so what needs one is skipped there -- and only there. Skipped by the
extension's folder, not by the file it reads: a file moved or renamed inside it still fails here.

    from site_ext import load_rab, needs_site
"""
import importlib.machinery
import importlib.util
import os
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def needs_ext(name):
    return unittest.skipUnless((ROOT / "ext" / name).is_dir(), f"ext/{name} is not in this copy")


needs_site = needs_ext("site")


def load_rab(name):
    """The site's aiza-resume-after-boot as a module of its own; None where ext/site is left out."""
    if not (ROOT / "ext" / "site").is_dir():
        return None
    loader = importlib.machinery.SourceFileLoader(
        name, str(ROOT / "ext/site/host/usr/local/sbin/aiza-resume-after-boot"))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    old = os.umask(0o022)       # the script sets 077 for itself
    try:
        loader.exec_module(mod)
    finally:
        os.umask(old)
    return mod
