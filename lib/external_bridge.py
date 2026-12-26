"""Disabled-by-default Slack and Discord bridge with authenticated ingress.

Administration requires the SAME trusted owner-page gate as webhook registration.
Slack uses native HTTP signatures; Discord uses the authenticated Gateway bot
and its separate signing key over the private management socket.
No outbound APIs, history fetching, attachments, edits or automatic replies.
"""
import hashlib
import hmac
import json
import re
import time
import unicodedata
from external_notice import Rejected, identifier, unique_json, MAX_BODY, decode_secret, verify


def plain_text(value, limit=4000, byte_limit=8192):
    if not isinstance(value, str) or not 1 <= len(value) <= limit:
        raise Rejected('invalid text')
    if any(unicodedata.category(c) in ('Cc','Cf','Cs') and c != '\n' for c in value):
        raise Rejected('control text')
    if len(value.encode('utf-8')) > byte_limit:
        raise Rejected('text too large')
    return value


def validate_scope(scope):
    fields = {'service','organization','installation','channel','thread','sender','work_scope','allow_body'}
    if not isinstance(scope,dict) or set(scope) != fields or scope['service'] not in ('slack','discord') or scope['allow_body'] is not True:
        raise Rejected('unsupported bridge scope')
    for name in ('organization','installation','channel','sender'):
        if not isinstance(scope[name],str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}',scope[name]):
            raise Rejected('invalid scope id')
    thread_pattern = r'[0-9]{1,12}\.[0-9]{6}' if scope['service']=='slack' else r'[0-9]{1,20}'
    if not isinstance(scope['thread'],str) or not re.fullmatch(thread_pattern,scope['thread']):
        raise Rejected('invalid thread')
    plain_text(scope['work_scope'],2000,8192)
    if len(json.dumps(scope,ensure_ascii=False).encode()) > 16384:
        raise Rejected('scope too large')
    return json.loads(json.dumps(scope))


class Bridge:
    def __init__(self, store, managed, *, enabled=False, clock=time.time):
        self.store, self.managed = store, managed
        self.enabled, self.clock = enabled, clock
        with store.transaction() as db:
            db.execute('CREATE TABLE IF NOT EXISTS bridge_registrations (id TEXT PRIMARY KEY, scope TEXT NOT NULL, secret BLOB NOT NULL, active INTEGER NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS bridge_receipts (source TEXT, event TEXT, digest TEXT NOT NULL, registration TEXT NOT NULL, sequence INTEGER NOT NULL, text TEXT NOT NULL, status TEXT NOT NULL, receipt TEXT, PRIMARY KEY(source,event))')
            db.execute('CREATE TABLE IF NOT EXISTS bridge_order (registration TEXT PRIMARY KEY, sequence INTEGER NOT NULL)')

    def register(self, session_id, scope, signing_secret):
        identifier(session_id)
        scope = validate_scope(scope)
        if scope['service']=='discord':
            secret=decode_secret(signing_secret)
        else:
            if not isinstance(signing_secret,str) or not re.fullmatch(r'[a-fA-F0-9]{32,128}',signing_secret):
                raise Rejected('invalid signing secret')
            # Slack uses the literal secret string, not hexadecimal decoding.
            secret=signing_secret.encode('ascii')
        with self.store.transaction() as db:
            r = self.managed.managed_notice_register('bridge',session_id,spec=scope)
            rid = identifier(r['id'])
            if not r.get('active') or r.get('source')!='bridge' or r.get('session')!=session_id or r.get('spec')!=scope:
                raise Rejected('invalid management registration')
            db.execute('INSERT INTO bridge_registrations VALUES (?,?,?,1)',(rid,json.dumps(scope),secret))
        return r

    def revoke(self,rid):
        identifier(rid)
        with self.store.transaction() as db:
            db.execute('UPDATE bridge_registrations SET active=0 WHERE id=?',(rid,))
            db.execute("UPDATE bridge_receipts SET status='rejected',text='' WHERE registration=? AND status='queued'",(rid,))
        return self.managed.managed_notice_revoke(rid)

    def current(self,rid,scope):
        r=self.managed.managed_notice_registration(rid)
        if not isinstance(r,dict) or r.get('id')!=rid or not r.get('active') or r.get('source')!='bridge' or r.get('spec')!=scope:
            raise Rejected('inactive registration')
        return r

    def receive(self,rid,raw,headers):
        if not self.enabled:
            raise Rejected('disabled')
        identifier(rid)
        if not isinstance(raw,bytes) or len(raw)>MAX_BODY:
            raise Rejected('body too large')
        with self.store.transaction(timeout=0.5) as db:
            local=db.execute('SELECT * FROM bridge_registrations WHERE id=? AND active=1',(rid,)).fetchone()
            if not local:
                raise Rejected('inactive registration')
            scope=unique_json(local['scope'])
            self.current(rid,scope)
            if scope['service']=='discord':
                event_id=verify(raw,headers,local['secret'],self.clock())
                event=unique_json(raw)
                fields=('service','organization','installation','channel','thread','sender')
                if set(event)!=set(fields)|{'kind','action','id','text'} or any(event.get(k)!=scope[k] for k in fields) or event.get('kind')!='message' or event.get('action')!='created' or event.get('id')!=event_id:
                    raise Rejected('invalid discord event')
                if not re.fullmatch(r'[0-9]{1,19}',event_id) or not 0<int(event_id)<2**63:
                    raise Rejected('invalid sequence')
                sequence=int(event_id)
                text=plain_text(event.get('text'))
            else:
                stamp=headers.get('x-slack-request-timestamp','')
                signature=headers.get('x-slack-signature','')
                if not isinstance(stamp,str) or not re.fullmatch(r'[0-9]{1,12}',stamp) or abs(self.clock()-int(stamp))>300:
                    raise Rejected('invalid time')
                expected='v0='+hmac.new(local['secret'],b'v0:'+stamp.encode()+b':'+raw,hashlib.sha256).hexdigest()
                if not isinstance(signature,str) or not signature.isascii() or not hmac.compare_digest(expected,signature):
                    raise Rejected('invalid signature')
                outer=unique_json(raw)
                # Signed URL verification does not start or feed a conversation.
                if outer.get('type')=='url_verification':
                    challenge=outer.get('challenge')
                    if not isinstance(challenge,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,256}',challenge):
                        raise Rejected('invalid challenge')
                    return {'challenge':challenge}
                if (outer.get('type')!='event_callback' or outer.get('team_id')!=scope['organization'] or outer.get('api_app_id')!=scope['installation']):
                    raise Rejected('invalid source')
                event=outer.get('event')
                if (not isinstance(event,dict) or event.get('type')!='message' or any(k in event for k in ('subtype','edited','deleted_ts','files','attachments','bot_id'))
                        or event.get('channel')!=scope['channel'] or event.get('user')!=scope['sender'] or event.get('thread_ts')!=scope['thread']):
                    raise Rejected('not a registered new post')
                event_id=identifier(outer.get('event_id'))
                if len(event_id)>160:
                    raise Rejected('event id too long')
                ts=event.get('ts')
                if not isinstance(ts,str) or not re.fullmatch(r'[0-9]{1,12}\.[0-9]{6}',ts):
                    raise Rejected('invalid sequence')
                sec,micro=ts.split('.')
                sequence=int(sec)*1000000+int(micro)
                text=plain_text(event.get('text'))
            source=json.dumps([scope['service'],scope['organization'],scope['installation'],scope['channel'],scope['thread'],scope['sender']])
            digest=hashlib.sha256(raw).hexdigest()
            old=db.execute('SELECT digest FROM bridge_receipts WHERE source=? AND event=?',(source,event_id)).fetchone()
            if old:
                if old['digest']!=digest:
                    raise Rejected('changed duplicate')
                return {'duplicate':True}
            last=db.execute('SELECT sequence FROM bridge_order WHERE registration=?',(rid,)).fetchone()
            if last and sequence<=last['sequence']:
                raise Rejected('out of order')
            # Bounded queue: stop accepting rather than silently dropping text.
            if db.execute("SELECT count(*) FROM bridge_receipts WHERE registration=? AND status='queued'",(rid,)).fetchone()[0]>=100:
                raise Rejected('queue full')
            db.execute('INSERT INTO bridge_receipts VALUES (?,?,?,?,?,?,?,NULL)',(source,event_id,digest,rid,sequence,text,'queued'))
            db.execute('INSERT INTO bridge_order VALUES (?,?) ON CONFLICT(registration) DO UPDATE SET sequence=excluded.sequence',(rid,sequence))
            return {'duplicate':False}

    def dispatch_once(self):
        if not self.enabled:
            return False
        with self.store.transaction() as db:
            # An ambiguous predecessor blocks later messages for that registration.
            row=db.execute("SELECT * FROM bridge_receipts q WHERE status='queued' AND NOT EXISTS (SELECT 1 FROM bridge_receipts p WHERE p.registration=q.registration AND p.status='unconfirmed') ORDER BY sequence LIMIT 1").fetchone()
            if row is None:
                return False
            db.execute("UPDATE bridge_receipts SET status='unconfirmed' WHERE source=? AND event=?",(row['source'],row['event']))
        # Claim was committed before any effect. Restart never replays this row.
        # Never hold SQLite while a conversation starts: HTTP receive must be
        # able to commit another queued event and acknowledge it promptly.
        with self.store.transaction() as db:
            local=db.execute('SELECT * FROM bridge_registrations WHERE id=? AND active=1',(row['registration'],)).fetchone()
        try:
            if not local:
                raise Rejected('revoked')
            self.current(row['registration'],unique_json(local['scope']))
        except (ValueError,KeyError):
            with self.store.transaction() as db:
                db.execute("UPDATE bridge_receipts SET status='rejected',text='' WHERE source=? AND event=?",(row['source'],row['event']))
            return True
        receipt=self.managed.managed_notice_accept('bridge',row['registration'],row['event'])
        if (receipt.get('source')!='bridge' or receipt.get('registration_id')!=row['registration'] or receipt.get('occurrence_id')!=row['event']):
            raise Rejected('invalid receipt')
        receipt_id=identifier(receipt['id'])
        status=receipt.get('status')
        if status=='accepted':
            sent=self.managed.managed_notice_deliver(receipt_id,external_text=row['text'])
            status='sent' if sent is True else 'unconfirmed'
        if status not in ('sent','unconfirmed','rejected'):
            raise Rejected('invalid receipt status')
        with self.store.transaction() as db:
            db.execute("UPDATE bridge_receipts SET status=?,receipt=?,text='' WHERE source=? AND event=?",(status,receipt_id,row['source'],row['event']))
        return True


# Compatibility with the initial Slack-only draft.
SlackBridge = Bridge
