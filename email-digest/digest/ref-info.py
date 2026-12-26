#!/usr/bin/env python3
# まとめ項目の refs(mail:<threadId>)に、差出人・件名・時刻・リンクを付ける(2026-11-05 ユーザー依頼)
# 使い方: ref-info.py <threadId>...  → {"mail:<threadId>": {"label", "time", "url", "mobile"}} を JSON で出す(add.mjs が呼ぶ)
#        ref-info.py --keys <threadId>... → {"<threadId>": {"subj", "addrs", "reply"}}(同じ話のスレッドを見分ける。add.mjs が呼ぶ)
#        ref-info.py --latest <threadId>... → {"<threadId>": {"id", "time", "from", "me"}}(スレッドの最新のメッセージ。下書きは除く。match.mjs・add.mjs が呼ぶ)
#        ref-info.py --fill            → items.json の refs を持つ項目で、refInfo の無いものを埋める(既存の項目の後付け用)
import importlib.util, json, os, sys, email.utils, re
from datetime import timedelta, timezone

spec = importlib.util.spec_from_file_location("gmail", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "gmail.py"))
g = importlib.util.module_from_spec(spec); spec.loader.exec_module(g)
JST = timezone(timedelta(hours=9))


def info(tids):
    if not tids:
        return {}
    svc = g.service()
    got = g._batch_get(svc, lambda t: svc.users().threads().get(
        userId="me", id=t, format="metadata", metadataHeaders=["From", "Subject", "Date"]), tids)
    out = {}
    for t in tids:
        msgs = (got.get(t) or {}).get("messages") or []
        if not msgs:
            continue
        first, last = g._headers(msgs[0], "subject"), g._headers(msgs[-1], "from", "date")
        name, addr = email.utils.parseaddr(last.get("from", ""))
        try:
            tm = email.utils.parsedate_to_datetime(last["date"]).astimezone(JST).strftime("%Y-%m-%dT%H:%M")
        except Exception:
            tm = ""
        subj = re.sub(r"\s+", " ", first.get("subject", "(件名なし)")).strip()
        out["mail:" + t] = {"label": f"{name or addr}: {subj}" + (f"({len(msgs)}通)" if len(msgs) > 1 else ""),
                            "time": tm, "url": g.thread_url(t), "mobile": g.thread_url(t, True)}
    return out


def norm_subject(s):
    s = re.sub(r"\s+", " ", s or "").strip()
    while True:
        t = re.sub(r"^(?:re|fw|fwd|aw|wg|sv|答复|回复|转发|返信|転送)\s*(?:\[\d+\])?\s*[:：]\s*", "", s, flags=re.I)
        if t == s:
            return s.lower()
        s = t


def keys(tids):
    """{threadId: {"subj", "addrs"}}: 件名(Re:/Fwd: を除く)と、本人以外の差出人。Gmail が同じ話を別スレッドに分けたもの
    (In-Reply-To が無い返信)を add.mjs が1つの項目にまとめるのに使う(2026-11-10 ユーザー依頼)"""
    if not tids:
        return {}
    svc = g.service()
    got = g._batch_get(svc, lambda t: svc.users().threads().get(
        userId="me", id=t, format="metadata", metadataHeaders=["From", "Subject"]), tids)
    try:  # 本人の送信元アドレス(別のアカウントから転送されて SENT の付かない本人のメールもある)
        me = {x["sendAsEmail"].lower() for x in svc.users().settings().sendAs().list(userId="me").execute().get("sendAs", [])}
    except Exception:
        me = set()
    out = {}
    for t in tids:
        msgs = (got.get(t) or {}).get("messages") or []
        if not msgs:
            continue
        addrs = sorted({email.utils.parseaddr(g._headers(m, "from").get("from", ""))[1].lower()
                        for m in msgs if "SENT" not in (m.get("labelIds") or [])} - me - {""})
        subj = g._headers(msgs[0], "subject").get("subject", "")
        out[t] = {"subj": norm_subject(subj), "addrs": addrs, "reply": norm_subject(subj) != re.sub(r"\s+", " ", subj).strip().lower()}
    return out


def latest(tids):
    """{threadId: {"id", "time", "from", "me"}}: スレッドの最新のメッセージ(下書きは除く)。me は本人が送ったもの(SENT か本人の送信元アドレス)。
    返信の突き合わせ(match.mjs)と、本人の返信の確認(add.mjs)が使う"""
    if not tids:
        return {}
    svc = g.service()
    got = g._batch_get(svc, lambda t: svc.users().threads().get(
        userId="me", id=t, format="metadata", metadataHeaders=["From", "Date"]), tids)
    try:
        me = {x["sendAsEmail"].lower() for x in svc.users().settings().sendAs().list(userId="me").execute().get("sendAs", [])}
    except Exception:
        me = set()
    out = {}
    for t in tids:
        msgs = [m for m in (got.get(t) or {}).get("messages") or [] if "DRAFT" not in (m.get("labelIds") or [])]
        if not msgs:
            continue
        last = msgs[-1]
        h = g._headers(last, "from", "date")
        name, addr = email.utils.parseaddr(h.get("from", ""))
        try:
            tm = email.utils.parsedate_to_datetime(h["date"]).astimezone(JST).strftime("%Y-%m-%dT%H:%M")
        except Exception:
            continue
        out[t] = {"id": last.get("id"), "time": tm, "from": name or addr,
                  "me": "SENT" in (last.get("labelIds") or []) or addr.lower() in me}
    return out


if __name__ == "__main__":
    if sys.argv[1:2] == ["--latest"]:
        print(json.dumps(latest(sys.argv[2:]), ensure_ascii=False))
        sys.exit(0)
    if sys.argv[1:2] == ["--keys"]:
        print(json.dumps(keys(sys.argv[2:]), ensure_ascii=False))
        sys.exit(0)
    if sys.argv[1:] == ["--fill"]:
        db = os.path.join(os.environ.get("DIGEST_DATA") or os.path.dirname(os.path.abspath(__file__)), "items.json")
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from items_lock import save_items, load_items
        d = load_items(db)   # 読んだ後に変えた項目だけを書く(Gmail に聞く間にページで変えたものを戻さない、2026-12-05)
        n = 0
        for it in d["items"]:
            miss = [r[5:] for r in it.get("refs") or [] if r.startswith("mail:") and r not in (it.get("refInfo") or {})]
            if miss and it.get("status") != "既決":
                it.setdefault("refInfo", {}).update(info(miss)); n += len(miss)
        # 錠の中で、ほかで付いたセッションを消さずに書く(items_lock.py、2026-12-04)
        save_items(db, d, 0o644)
        print("filled", n)
    else:
        print(json.dumps(info(sys.argv[1:]), ensure_ascii=False))
