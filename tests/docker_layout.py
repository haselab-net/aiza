"""An image of docker/ laid out in a folder, without Docker: the Dockerfile's COPY and `rm -rf` lines and
.dockerignore are read from the files themselves. For test_docker_images.py and the extensions' own tests."""
import fnmatch
import re
import shutil
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCKER = ROOT / "docker"


def ignored(rel, rules):
    """Docker's rule: the last line that matches the path, or a folder above it, decides."""
    out = False
    parts = rel.split("/")
    above = ["/".join(parts[:i]) for i in range(1, len(parts) + 1)]
    for rule in rules:
        keep, pat = rule.startswith("!"), rule.lstrip("!").strip("/")
        pats = [pat, pat[3:]] if pat.startswith("**/") else [pat]
        if any(len(a.split("/")) == len(p.split("/")) and fnmatch.fnmatchcase(a, p) for a in above for p in pats) or (
                pat.startswith("**/") and any(fnmatch.fnmatchcase(x, pat[3:]) for x in parts)):
            out = not keep
    return out


def lay_out(dockerfile, dst):
    """The files of the image `dockerfile` makes from this repository, under dst."""
    rules = [l.strip() for l in (ROOT / ".dockerignore").read_text().splitlines() if l.strip() and not l.startswith("#")]
    text = "\n".join(l for l in dockerfile.read_text().splitlines() if not l.lstrip().startswith("#"))
    for line in text.replace("\\\n", " ").splitlines():
        words = line.split()
        if words[:1] == ["COPY"]:
            *srcs, to = words[1:]
            for src in srcs:
                s = ROOT / src
                if not s.exists():
                    raise AssertionError(f"{dockerfile}: COPY of what is not there: {src}")
                files = [f for f in s.rglob("*") if f.is_file()] if s.is_dir() else [s]
                for f in files:
                    if ignored(f.relative_to(ROOT).as_posix(), rules):
                        continue
                    end = Path(to, f.relative_to(s)) if s.is_dir() else Path(to, s.name) if to.endswith("/") else Path(to)
                    out = Path(dst, *end.parts[1:])
                    out.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(f, out)
        elif words[:1] == ["RUN"]:
            for m in re.finditer(r"rm -rf ((?:/\S+\s*)+)", line):
                for p in m[1].split():
                    q = Path(dst, *Path(p).parts[1:])
                    if q.is_dir():
                        shutil.rmtree(q)
                    else:
                        q.unlink(missing_ok=True)
    return Path(dst)


class Image:
    """One image laid out; the classes below name its Dockerfile."""

    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory(prefix="aiza-test-image-")
        cls.addClassCleanup(tmp.cleanup)
        cls.image = lay_out(cls.dockerfile, tmp.name)
