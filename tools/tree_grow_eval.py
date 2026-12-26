#!/usr/bin/env python3
"""木を育てる判定の評価 (2026-12-06, the user via the aiza 担当): the scripted words of the scenes of
tests/test_tree_scenarios.py (no real conversation), judged by the real small model with the very prompt
G2 uses (aiza-backend's TREE_GROW_SYSTEM / tree_grow_prompt). Counts how often same / new / unsure is what
the scene wants, whether the parent picked is the one wanted, and whether the title is a usable one.
By hand, not in the test run (it calls the model): in one's devbox,

    python3 tools/tree_grow_eval.py [--runs N] [--model haiku] [--md out.md]

Since 2026-12-24 the words make no branch (決まり 1・2): only same / back on a closed branch act (it opens again, or
the session goes back to another); "new" tells the session's AI. The open branches' scenes stay as a check of the prompt.
"""
import argparse
import importlib.machinery
import importlib.util
import json
import re
import subprocess
import sys
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def backend():
    loader = importlib.machinery.SourceFileLoader("aiza_backend_eval", str(ROOT / "bin" / "aiza-backend"))
    spec = importlib.util.spec_from_loader("aiza_backend_eval", loader)
    m = importlib.util.module_from_spec(spec)
    loader.exec_module(m)
    return m


AROUND_DEV = ["AI座の開発", "AI座", "新着の未読の数", "上のバーの溢れ", "木の枝の色"]   # (a): parent, root, siblings
ROLES_DEV = ["parent", "root", "sibling", "sibling", "sibling"]


def roles_for(around, at):
    """Each candidate's place (aiza-backend's TREE_GROW_ROLES): (a)'s, else the parent then the branch."""
    base = ROLES_DEV if around == AROUND_DEV else ["parent"] + ["sibling"] * (len(around) - 1)
    return ["self" if i == at else r for i, r in enumerate(base)]
# (scene, branch title or None, closed, status lines, around, at, words, wanted verdicts, wanted parent or None, title words)
CASES = [
    # (a) the 担当 jumps between topics (F1): new work (its branch not there yet), and back to one that is (back)
    ("a", "新着の未読の数", False, ["未読の数を出すところを直している"], AROUND_DEV[:3], 2,
     "それと上のバーが溢れるのも直して", {"new"}, "AI座の開発", ["バー", "溢れ"]),
    ("a", "上のバーの溢れ", False, ["バーを ⋯ にまとめた"], AROUND_DEV[:4], 3,
     "バーは ⋯ にまとめる形でいいです。ドキュメントを一番上に", {"same"}, None, []),
    ("a", "上のバーの溢れ", False, ["バーを ⋯ にまとめた"], AROUND_DEV[:4], 3,
     "木の枝の色も変えたい。済んだ枝を灰色に", {"new"}, "AI座の開発", ["枝", "色"]),
    ("a", "木の枝の色", False, ["済んだ枝を灰色にした"], AROUND_DEV, 4,
     "新着のメールの要約が長すぎるので短くして", {"new"}, "AI座の開発", ["要約"]),
    ("a", "木の枝の色", False, ["済んだ枝を灰色にした"], AROUND_DEV, 4,
     "灰色が薄すぎて読めない。もう少し濃く", {"same"}, None, []),
    ("a", "上のバーの溢れ", False, ["⋯ のメニューを作った"], AROUND_DEV, 3,
     "研究室の3Dプリンタの予約表を作りたい", {"new"}, "AI座", ["3D", "プリンタ", "予約"]),
    ("a", "木の枝の色", False, ["済んだ枝を灰色にした"], AROUND_DEV, 4,
     "上のバーの ⋯ の順番、ドキュメントを一番上にして", {"back"}, "上のバーの溢れ", []),
    ("a", "上のバーの溢れ", False, ["⋯ の順番を直した"], AROUND_DEV, 3,
     "新着の未読の数が0のときは出さないで", {"back"}, "新着の未読の数", []),
    # (b) done, then more of the same (the pen's mark, F3)
    ("b", "ペンの印", True, ["ペンの印を直した"], ["画面", "ペンの印"], 1,
     "ペンの印をもう少し大きくして", {"same"}, None, ["ペン"]),
    ("b", "ペンの印", True, ["ペンの印を大きくした"], ["画面", "ペンの印"], 1,
     "ペンの印、スマホだと押しにくい", {"same"}, None, ["ペン"]),
    ("b", "ペンの印", True, ["ペンの印を大きくした"], ["画面", "ペンの印"], 1,
     "ペンの印の色を青に", {"same"}, None, ["ペン"]),
    ("b", "ペンの印", True, ["ペンの印を直した"], ["画面", "ペンの印"], 1,
     "通知が二重に来るのを止めて", {"new"}, "画面", ["通知"]),
    # (c) garbled voice, long-ish answers (short ones never reach the model)
    ("c", "測定のグラフ", False, ["グラフの軸を直している"], ["実験", "測定のグラフ"], 1,
     "えーとあのそのグラフのえーっと", {"same", "unsure"}, None, []),
    ("c", "測定のグラフ", False, ["軸を対数にした"], ["実験", "測定のグラフ"], 1,
     "確認しましたが、凡例の位置が右上だと重なるので左に", {"same"}, None, []),
    ("c", "測定のグラフ", False, ["軸を対数にした"], ["実験", "測定のグラフ"], 1,
     "はいそれでお願いします。あと保存も", {"same", "unsure"}, None, []),
    ("c", "測定のグラフ", False, ["軸を対数にした"], ["実験", "測定のグラフ"], 1,
     "あれ今のって何の話でしたっけ", {"same", "unsure"}, None, []),
    # (e)(f) plans and meetings: the words to a session on a plan's parent
    ("e", "卒論", False, ["章立てを10に分けた"], ["卒論"], 0,
     "まず第1章の背景を書こう", {"same", "new"}, "卒論", ["背景", "第1章", "1章"]),
    ("f", "12月の発表", False, ["過去の枝を集めた"], ["発表の準備", "12月の発表"], 1,
     "スライドの3枚目のグラフを差し替えて", {"same"}, None, []),
    # (h) other kinds' everyday words
    ("h", "メールの返事", False, ["返事の下書きを作った"], ["仕事", "メールの返事"], 1,
     "この下書きでいいので送って", {"same"}, None, []),
    ("h", "サーバの更新", False, ["パッケージを更新した"], ["インフラ", "サーバの更新"], 1,
     "ついでに nginx の証明書の期限も見て", {"new", "same"}, "インフラ", ["証明書"]),
    ("h", "サーバの更新", False, ["パッケージを更新した"], ["インフラ", "サーバの更新"], 1,
     "再起動は夜にして", {"same"}, None, []),
    # (i) checked (closed) then the same work
    ("i", "配線図", True, ["配線図を見てください"], ["装置", "配線図"], 1,
     "配線図のここ、GND が抜けてる", {"same"}, None, ["配線"]),
    ("i", "配線図", True, ["配線図を見てください"], ["装置", "配線図"], 1,
     "基板の発注先を決めたい", {"new"}, "装置", ["基板", "発注"]),
]


def judge(B, system, prompt, model, timeout=120):
    schema = json.dumps(B.TREE_GROW_SCHEMA)
    r = subprocess.run(["claude", "-p", "--model", model, "--output-format", "json", "--json-schema", schema, "--tools", "",
                        "--strict-mcp-config", "--no-session-persistence", "--setting-sources", "", "--system-prompt", system],
                       input=prompt, capture_output=True, text=True, timeout=timeout)
    try:
        res = json.loads(r.stdout or "{}")
    except ValueError:
        return None
    got = res.get("structured_output")
    return got if isinstance(got, dict) else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--backend")
    ap.add_argument("--runs", type=int, default=1)
    ap.add_argument("--model", default=None)
    ap.add_argument("--md")
    ap.add_argument("--json")
    a = ap.parse_args()
    B = backend()
    if a.backend:
        loader = importlib.machinery.SourceFileLoader("aiza_backend_other", a.backend)
        spec = importlib.util.spec_from_loader("aiza_backend_other", loader)
        B = importlib.util.module_from_spec(spec)
        loader.exec_module(B)
    model = a.model or B.TREE_GROW_MODEL
    rows, per = [], defaultdict(lambda: [0, 0, 0, 0, 0, 0])   # n, verdict ok, parent asked, parent ok, title asked, title ok
    for run in range(a.runs):
        for scene, title, closed, said, around, at, words, want, parent, tw in CASES:
            prompt = "\n\n".join(B.tree_grow_prompt(title, closed, said, around, at, words, roles=roles_for(around, at))
                                   if "roles" in B.tree_grow_prompt.__code__.co_varnames else
                                   B.tree_grow_prompt(title, closed, said, around, at, words))
            t0 = time.time()
            got = judge(B, B.TREE_GROW_SYSTEM, prompt, model) or {}
            v = got.get("verdict")
            k = got.get("parent")
            picked = around[k] if isinstance(k, int) and not isinstance(k, bool) and 0 <= k < len(around) else None
            name = B.tree_grow_title(got.get("title")) if hasattr(B, "tree_grow_title") else got.get("title")
            ok_v = v in want
            p = per[scene]
            p[0] += 1
            p[1] += ok_v
            ok_p = ok_t = None
            if v in ("new", "back") and parent is not None and title is not None:
                p[2] += 1
                # none picked = the same parent as the branch (around[0] when it has one)
                ok_p = (picked or (around[0] if v == "new" else None)) == parent
                p[3] += ok_p
            if v == "new" and tw:
                p[4] += 1
                ok_t = bool(name) and any(w in name for w in tw)
                p[5] += ok_t
            rows.append({"scene": scene, "words": words, "want": "/".join(sorted(want)), "got": v, "ok": ok_v,
                         "parent": picked, "parent_want": parent, "parent_ok": ok_p, "title": name, "title_ok": ok_t,
                         "sec": round(time.time() - t0, 1)})
            print(f"[{scene}] {'○' if ok_v else '×'} {v!s:7} {words[:30]!r} parent={picked} title={name}", file=sys.stderr)
    out = ["| 場面 | 件数 | 判定が合う | 親が合う | 題が使える |", "|---|---|---|---|---|"]
    tot = [0] * 6
    for s in sorted(per):
        p = per[s]
        tot = [x + y for x, y in zip(tot, p)]
        out.append(f"| ({s}) | {p[0]} | {p[1]}/{p[0]} | {p[3]}/{p[2]} | {p[5]}/{p[4]} |")
    out.append(f"| 計 | {tot[0]} | {tot[1]}/{tot[0]} | {tot[3]}/{tot[2]} | {tot[5]}/{tot[4]} |")
    miss = [r for r in rows if not r["ok"] or r["parent_ok"] is False or r["title_ok"] is False]
    if miss:
        out += ["", "外れ:", ""] + [f"- ({r['scene']}) 「{r['words']}」 期待 {r['want']} → {r['got']}"
                                     + (f"、親 {r['parent']}(期待 {r['parent_want']})" if r["parent_ok"] is False else "")
                                     + (f"、題「{r['title']}」" if r["title_ok"] is False else "") for r in miss]
    md = "\n".join(out)
    print(md)
    if a.md:
        Path(a.md).write_text(md + "\n")
    if a.json:
        Path(a.json).write_text(json.dumps(rows, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
