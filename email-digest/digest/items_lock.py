"""items.json を Python から書くときの錠と合わせ方(lib.mjs の saveItems・keepSessions と同じ。2026-12-04 不具合:
1つの項目にセッションが2つ)。錠は DATA/.items.lock の flock(持ち主のプロセスが居なくなれば OS が外す)。
書く前に今のファイルを読み、ほかのプロセスがその間に項目に付けたセッションは消さない。"""
import fcntl
import hashlib
import json
import os
import time

# 読んだときの項目の印(load_items が付け、save_items が使う)。lib.mjs の BASES と同じ考え(2026-12-05 不具合: 本人がページで
# 既決にした項目が、gate.py の check〔読んでからローカルモデルで確かめ終えるまで数十秒〕の書き戻しで前の状態に戻り、出来事も残らなかった)
_BASES = {}


def _mark(i):
    return hashlib.sha1(json.dumps(i, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def load_items(db, default=None):
    """items.json を読み、項目ごとの印を覚える(save_items が、読んだ後に変えた項目だけを書くため)。"""
    try:
        with open(db, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        d = default if default is not None else {"items": [], "runs": []}
    _BASES[id(d)] = {i["id"]: _mark(i) for i in d.get("items") or [] if isinstance(i, dict) and isinstance(i.get("id"), str)}
    return d


def merge3(d, disk, base):
    """lib.mjs の mergeItems3 と同じ: 読んだ後に変えていない項目は今のファイルのもの、その間にほかが足した項目は残す。"""
    if not base or not isinstance(disk, dict) or not isinstance(disk.get("items"), list):
        return
    now = {i["id"]: i for i in disk["items"] if isinstance(i, dict) and isinstance(i.get("id"), str)}
    mine = {i.get("id") for i in d.get("items") or [] if isinstance(i, dict)}
    d["items"] = [now[i["id"]] if isinstance(i, dict) and base.get(i.get("id")) == _mark(i) and i.get("id") in now else i
                  for i in d.get("items") or []]
    d["items"] += [i for i in disk["items"] if isinstance(i, dict) and i.get("id") and i["id"] not in mine and i["id"] not in base]


def _events(db, before, after):
    """lib.mjs の itemEvents の一部(作った・状態・待ち)。by は auto。項目は id のハッシュだけ、中身は書かない。失敗しても保存は止めない。"""
    try:
        old = {i.get("id"): i for i in (before or {}).get("items") or [] if isinstance(i, dict)}
        ts, rows = time.time(), []
        for i in (after or {}).get("items") or []:
            if not isinstance(i, dict) or not i.get("id"):
                continue
            ev = lambda e, **x: rows.append({"ts": ts, "kind": "digest", "ev": e, "by": "auto",
                                             "item": hashlib.sha256(str(i["id"]).encode()).hexdigest()[:12], **x})
            p = old.get(i["id"])
            if not p:
                ev("create", status=i.get("status"))
                continue
            if p.get("status") != i.get("status"):
                ev("status", **{"from": p.get("status"), "to": i.get("status")})
            if not p.get("wait") and i.get("wait"):
                ev("wait_set")
            elif p.get("wait") and not i.get("wait"):
                ev("wait_removed")
        if rows:
            fd = os.open(os.path.join(os.path.dirname(db), "events.jsonl"), os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
            with os.fdopen(fd, "a", encoding="utf-8") as f:
                f.write("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    except Exception:  # noqa: BLE001 -- 記録は保存を止めない
        pass


def _stamp(s):
    return max([v for v in (s.get("created"), s.get("resumed"), s.get("at")) if isinstance(v, str)] or [""]) if isinstance(s, dict) else ""


def keep_sessions(d, disk):
    was = {i.get("id"): i for i in (disk or {}).get("items") or [] if isinstance(i, dict)}
    for it in (d or {}).get("items") or []:
        p = was.get(it.get("id"))
        if not p or not isinstance(p.get("session"), dict) or not p["session"].get("id"):
            continue
        s = it.get("session")
        if not isinstance(s, dict) or not s.get("id") or (s["id"] != p["session"]["id"] and _stamp(p["session"]) > _stamp(s)):
            it["session"] = p["session"]
            if p.get("autoStart"):
                it["autoStart"] = p["autoStart"]
        elif s["id"] == p["session"]["id"]:
            for k in ("deleted", "archived", "resumed"):
                if p["session"].get(k) and not s.get(k):
                    s[k] = p["session"][k]


def keep_held(d, disk, released=()):
    """関門の保留の印(held・heldWhy)は一方向: 今のファイルにあれば残す。外すのは release(本人の「AIに渡す」)の項目だけ。"""
    was = {i.get("id"): i for i in (disk or {}).get("items") or [] if isinstance(i, dict)}
    for it in (d or {}).get("items") or []:
        p = was.get(it.get("id"))
        if p and p.get("held") and not it.get("held") and it.get("id") not in released:
            it["held"] = p["held"]
            if p.get("heldWhy") and not it.get("heldWhy"):
                it["heldWhy"] = p["heldWhy"]


def save_items(db, data, mode=0o644, released=()):
    """db(items.json の道)に data を、錠の中で今のファイルと合わせて書く。released: 保留を外した項目の id(gate.py release)。"""
    lockf = os.path.join(os.path.dirname(db), ".items.lock")
    fd = os.open(lockf, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        try:
            with open(db, encoding="utf-8") as f:
                disk = json.load(f)
        except (OSError, ValueError):
            disk = None
        # 読んだ後に変えた項目だけを書く(load_items で読んだとき。読んでいない data なら今までどおり丸ごと)
        merge3(data, disk, _BASES.pop(id(data), None))
        keep_sessions(data, disk)
        keep_held(data, disk, released)
        tmp = db + ".tmp"
        with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode), "w", encoding="utf-8", errors="replace") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.chmod(tmp, mode)
        os.replace(tmp, db)
        _events(db, disk, data)
    finally:
        os.close(fd)
