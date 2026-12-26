"""Synthetic outgoing mail and action files shared by the Email tests."""

import email.message
import email.policy
import hashlib
import json
from pathlib import Path


def write_action(root, oid, action, eml=None):
    d = Path(root) / ".out" / oid
    d.mkdir(parents=True)
    if eml is not None:
        (d / "message.eml").write_bytes(eml)
        action = dict(action, eml="message.eml", eml_sha256=hashlib.sha256(eml).hexdigest())
    raw = json.dumps(dict({"v": 1}, **action), ensure_ascii=False).encode()
    (d / "action.json").write_bytes(raw)
    return hashlib.sha256(raw).hexdigest()


def mail_bytes(to="tanaka@example.ac.jp, 佐藤 <sato@example.ac.jp>", subject="日程", body="本文です\n二行目", att=None):
    m = email.message.EmailMessage(policy=email.policy.default)
    m["To"], m["Subject"] = to, subject
    m.set_content(body)
    if att:
        m.add_attachment(att, maintype="application", subtype="pdf", filename="資料.pdf")
    return m.as_bytes()
