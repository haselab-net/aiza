"""Management-only Discord Gateway bot. No generic signing endpoint.

Optional discord.py is imported only by explicit run(). No credentials/settings
are loaded at import time. Synthetic tests exercise the same on-message filter.
"""
import asyncio
import base64
import hashlib
import hmac
import json
import os
import time
from external_bridge import validate_scope, plain_text
from external_notice import Store, Rejected, identifier, decode_secret
from external_notice_relay import UnixConnection, owner_socket, load_private_config


class Forwarder:
    def __init__(self,store,scope,registration_id,signing_secret,owner,*,connection=UnixConnection,resolve=owner_socket,clock=time.time):
        self.store=store
        self.scope=validate_scope(scope)
        if self.scope['service']!='discord':
            raise Rejected('discord scope required')
        self.registration=identifier(registration_id)
        self.key=decode_secret(signing_secret)
        self.owner=identifier(owner)
        self.connection,self.resolve,self.clock=connection,resolve,clock
        with store.transaction() as db:
            db.execute('CREATE TABLE IF NOT EXISTS discord_forwarded (registration TEXT,event TEXT,digest TEXT,sequence INTEGER,PRIMARY KEY(registration,event))')

    def on_message(self,message,application_id):
        """Called only by authenticated Client events, with verified app ID."""
        if application_id is None or str(application_id)!=self.scope['installation']:
            raise Rejected('unverified application')
        if (message.guild is None or message.author.bot or message.webhook_id is not None
                or message.type.value!=0 or message.attachments or message.embeds
                or message.stickers or message.edited_at is not None):
            raise Rejected('not a plain new user post')
        parent_id=getattr(message.channel,'parent_id',None)
        if parent_id is None:
            raise Rejected('thread required')
        # Populate identities exclusively from authenticated Gateway objects.
        event=dict(service='discord',organization=str(message.guild.id),installation=str(application_id),
                   channel=str(parent_id),thread=str(message.channel.id),sender=str(message.author.id),
                   kind='message',action='created',id=str(message.id),text=plain_text(message.content))
        if any(event[k]!=self.scope[k] for k in ('organization','installation','channel','thread','sender')):
            raise Rejected('unregistered source')
        if type(message.id) is not int or not 0<message.id<2**63:
            raise Rejected('invalid message id')
        raw=json.dumps(event,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()
        digest=hashlib.sha256(raw).hexdigest()
        with self.store.transaction() as db:
            old=db.execute('SELECT digest FROM discord_forwarded WHERE registration=? AND event=?',(self.registration,event['id'])).fetchone()
            if old:
                if old['digest']!=digest:
                    raise Rejected('changed duplicate')
                return False
            last=db.execute('SELECT max(sequence) FROM discord_forwarded WHERE registration=?',(self.registration,)).fetchone()[0]
            if last is not None and message.id<=last:
                raise Rejected('out of order')
            # Commit before sending. Gateway reconnect/replay never resends an
            # attempted event, including timeout/uncertain delivery results.
            db.execute('INSERT INTO discord_forwarded VALUES (?,?,?,?)',(self.registration,event['id'],digest,message.id))
        stamp=str(int(self.clock()))
        signature=base64.b64encode(hmac.digest(self.key,event['id'].encode()+b'.'+stamp.encode()+b'.'+raw,'sha256')).decode()
        connection=self.connection(self.resolve(self.owner))
        try:
            connection.request('POST','/bridge/'+self.registration,body=raw,headers={
                'Content-Type':'application/json','X-Aiza-Via':'webhook-relay',
                'webhook-id':event['id'],'webhook-timestamp':stamp,'webhook-signature':'v1,'+signature})
            return connection.getresponse().status==202
        finally:
            connection.close()


def run(config_path,*,enabled=False):
    if not enabled or os.geteuid()!=0:
        raise Rejected('disabled management bot')
    config=load_private_config(config_path)
    if set(config)!={'scope','registration_id','signing_secret','owner','state_dir','bot_token'}:
        raise Rejected('invalid bot configuration')
    token=config['bot_token']
    if not isinstance(token,str) or not token or token==config['signing_secret']:
        raise Rejected('separate credentials required')
    # State dir must already exist as root-owned 0700; never create a path from
    # incoming events. Store validates all ancestors and refuses symlinks.
    store=Store(config['state_dir'])
    forwarder=Forwarder(store,config['scope'],config['registration_id'],config['signing_secret'],config['owner'])
    import discord  # optional maintained Gateway client, not a user token client
    intents=discord.Intents.none()
    intents.guilds=True
    intents.guild_messages=True
    intents.message_content=True
    class Client(discord.Client):
        verified_application=None
        def __init__(self,**kwargs):
            super().__init__(**kwargs)
            self.delivery_lock=asyncio.Lock()
            self.pending=0
        async def on_ready(self):
            # application_id is learned by this Client's authenticated login/
            # Gateway READY, never passed as a configuration constructor option.
            self.verified_application=self.application_id
            if self.verified_application is None or str(self.verified_application)!=forwarder.scope['installation']:
                self.verified_application=None
                await self.close()
        async def on_disconnect(self):
            self.verified_application=None
        async def on_resumed(self):
            await self.on_ready()
        async def on_message(self,message):
            if self.verified_application is None or self.application_id!=self.verified_application:
                return
            if self.pending>=100:
                return
            self.pending+=1
            try:
                async with self.delivery_lock:
                    if self.verified_application is None or self.application_id!=self.verified_application:
                        return
                    await asyncio.to_thread(forwarder.on_message,message,self.verified_application)
            except Exception:
                return
            finally:
                self.pending-=1
    client=Client(intents=intents,max_messages=None,chunk_guilds_at_startup=False)
    try:
        client.run(token,log_handler=None)
    finally:
        store.close()
