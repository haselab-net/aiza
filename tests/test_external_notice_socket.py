"""Synthetic AF_UNIX identity and replacement checks; no real service sockets."""
import os
import pathlib
import socket
import struct
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'lib'))
from external_notice_relay import UnixConnection, SocketTarget, owner_socket
from external_notice import Rejected

REAL_SOCKET=socket.socket

class SocketTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.directory=pathlib.Path(self.tmp.name)/'private'; self.directory.mkdir(mode=0o700)
        self.path=self.directory/'ingress.sock'
        self.server=REAL_SOCKET(socket.AF_UNIX,socket.SOCK_STREAM)
        self.server.bind(str(self.path)); self.path.chmod(0o600); self.server.listen(4)
        self.server.settimeout(2); self.addCleanup(self.server.close)
        self.target=SocketTarget(str(self.path),os.getuid())
    def capture(self):
        result=[]
        def reader():
            try:
                conn,_=self.server.accept()
                with conn:
                    conn.settimeout(2)
                    data=conn.recv(8192)
                    if data:
                        while b'\r\n\r\n' not in data or not data.endswith(b'BODY'):
                            data+=conn.recv(8192)
                        conn.sendall(b'HTTP/1.0 202 Accepted\r\nContent-Length: 0\r\n\r\n')
                    result.append(data)
            except Exception as e:
                result.append(type(e).__name__)
        worker=threading.Thread(target=reader); worker.start()
        return result,worker
    def request(self,target=None):
        client=UnixConnection(target or self.target)
        try:
            client.request('POST','/receive/fixture',body=b'BODY')
            return client.getresponse().status
        finally:
            client.close()
    def test_normal_private_target_sends_after_checks(self):
        result,worker=self.capture()
        self.assertEqual(self.request(),202)
        worker.join(); self.assertTrue(result[0].endswith(b'BODY'))
    def test_wrong_peer_uid_no_header_or_body(self):
        class WrongPeer(REAL_SOCKET):
            def getsockopt(self,level,option,*args):
                if option==socket.SO_PEERCRED:
                    return struct.pack('3i',os.getpid(),os.getuid()+1,os.getgid())
                return super().getsockopt(level,option,*args)
        result,worker=self.capture()
        with patch('external_notice_relay.socket.socket',WrongPeer):
            with self.assertRaises(Rejected): self.request()
        worker.join(); self.assertEqual(result,[b''])
    def test_terminal_replacement_uses_pinned_inode_and_sends_nothing(self):
        old=self.path
        replacement=REAL_SOCKET(socket.AF_UNIX,socket.SOCK_STREAM); self.addCleanup(replacement.close)
        class ReplaceBeforeConnect(REAL_SOCKET):
            def connect(sock,address):
                self.assertTrue(address.startswith('/proc/self/fd/'))
                old.unlink(); replacement.bind(str(old)); old.chmod(0o600); replacement.listen()
                return super().connect(address)
        result,worker=self.capture()
        with patch('external_notice_relay.socket.socket',ReplaceBeforeConnect):
            with self.assertRaises(Rejected): self.request()
        worker.join(); self.assertEqual(result,[b''])
    def test_parent_replacement_after_connect_sends_nothing(self):
        directory=self.directory
        class ReplaceParent(REAL_SOCKET):
            def connect(sock,address):
                result=super().connect(address)
                directory.rename(directory.with_name('old'))
                directory.mkdir(mode=0o700)
                return result
        result,worker=self.capture()
        with patch('external_notice_relay.socket.socket',ReplaceParent):
            with self.assertRaises(Rejected): self.request()
        worker.join(); self.assertEqual(result,[b''])
    def test_symlink_parent_terminal_wrong_owner_and_modes(self):
        link=self.directory.parent/'link'; link.symlink_to(self.directory,target_is_directory=True)
        with self.assertRaises(OSError): self.request(SocketTarget(str(link/'ingress.sock'),os.getuid()))
        terminal=self.directory/'linked.sock'; terminal.symlink_to(self.path)
        with self.assertRaises(Rejected): self.request(SocketTarget(str(terminal),os.getuid()))
        with self.assertRaises(Rejected): self.request(SocketTarget(str(self.path),os.getuid()+1))
        self.path.chmod(0o666)
        with self.assertRaises(Rejected): self.request()
        self.path.chmod(0o600); self.directory.chmod(0o755)
        with self.assertRaises(Rejected): self.request()
    def test_plain_path_cannot_omit_expected_uid(self):
        with self.assertRaises(Rejected): UnixConnection(str(self.path))
    def test_owner_resolution_pins_passwd_uid(self):
        from types import SimpleNamespace
        with patch('external_notice_relay.pwd.getpwnam',return_value=SimpleNamespace(pw_uid=1234,pw_dir='/home/fixture')):
            self.assertEqual(owner_socket('fixture'),SocketTarget('/home/fixture/.aiza-state/external-webhooks/ingress.sock',1234))

if __name__=='__main__': unittest.main()
