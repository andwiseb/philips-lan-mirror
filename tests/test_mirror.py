import argparse
import http.client
import json
import re
import shutil
import socket
import struct
import subprocess
import tempfile
import threading
import unittest
import zlib
from pathlib import Path

import mirror


class ConfigurationTests(unittest.TestCase):
    def test_ipv4(self):
        self.assertEqual(mirror.ipv4_address(' 192.168.1.50 '), '192.168.1.50')
        for bad in ('localhost', '127.0.0.1', '8.8.8.8', '0.0.0.0', '224.0.0.1', '::1', '1.2.3.999'):
            with self.subTest(bad=bad), self.assertRaises(argparse.ArgumentTypeError):
                mirror.ipv4_address(bad)

    def test_ports(self):
        self.assertEqual(mirror.port_number('8765'), 8765)
        for bad in ('abc', '80', '65536'):
            with self.assertRaises(argparse.ArgumentTypeError):
                mirror.port_number(bad)

    def test_html_controls(self):
        ids = re.findall(r'\bid="([^"]+)"', mirror.HTML)
        self.assertEqual(len(ids), len(set(ids)))
        for name in re.findall(r"getElementById\('([^']+)'\)", mirror.HTML):
            self.assertIn(name, ids)
        self.assertIn('gammaIndex=4,satIndex=5,blackIndex=5', mirror.HTML)
        self.assertIn('maxBitrate=6000000', mirror.HTML)

    @unittest.skipUnless(shutil.which('node'), 'Node.js not installed')
    def test_javascript_syntax(self):
        script = mirror.HTML.split('<script>', 1)[1].split('</script>', 1)[0]
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'app.js'
            path.write_text(script, encoding='utf-8')
            subprocess.run(['node', '--check', str(path)], check=True)


class SignalingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Simulate separate sender and receiver IPs on Linux loopback.
        mirror.MAC_IP = '127.0.0.1'
        mirror.TV_IP = '127.0.0.2'
        mirror.STUN_PORT = 3478
        cls.server = mirror.ThreadingHTTPServer(('127.0.0.1', 0), mirror.Handler)
        mirror.HTTP_PORT = cls.server.server_port
        cls.worker = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.worker.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.worker.join(2)

    def setUp(self):
        with mirror.lock:
            mirror.state.update(epoch=0, offer=None, answer=None)
            mirror.reference_png = None

    def request(self, method, path, payload=None, tv=False, headers=None, ip=None):
        conn = http.client.HTTPConnection('127.0.0.1', mirror.HTTP_PORT,
            timeout=3, source_address=(ip or ('127.0.0.2' if tv else '127.0.0.1'), 0))
        hdr = dict(headers or {})
        if isinstance(payload, dict):
            payload = json.dumps(payload).encode()
            hdr.setdefault('Content-Type', 'application/json')
        try:
            conn.request(method, path, body=payload, headers=hdr)
            response = conn.getresponse()
            return response.status, response.read()
        finally:
            conn.close()

    def test_pages_and_dynamic_config(self):
        code, body = self.request('GET', '/send')
        self.assertEqual(code, 200)
        self.assertIn(b'stun:127.0.0.1:3478', body)
        self.assertIn(f'http://127.0.0.1:{mirror.HTTP_PORT}'.encode(), body)
        self.assertNotIn(b'__STUN_ADDRESS__', body)
        self.assertEqual(self.request('GET', '/', tv=True)[0], 200)
        self.assertEqual(self.request('GET', '/test')[0], 200)
        self.assertEqual(self.request('GET', '/send', tv=True)[0], 404)

    def test_reject_unapproved_ip_and_host(self):
        self.assertEqual(self.request('GET', '/state', ip='127.0.0.3')[0], 403)
        self.assertEqual(self.request('GET', '/state', headers={'Host': 'example.org'})[0], 403)

    def test_reject_cross_origin_and_wrong_role(self):
        self.assertEqual(self.request('POST', '/offer', {}, headers={'Origin': 'https://example.org'})[0], 403)
        self.assertEqual(self.request('POST', '/offer', {}, tv=True)[0], 403)
        self.assertEqual(self.request('POST', '/ready', {})[0], 403)
        self.assertEqual(self.request('POST', '/offer', b'{}', headers={'Content-Type': 'text/plain'})[0], 400)

    def test_signaling_lifecycle(self):
        code, body = self.request('POST', '/ready', {}, tv=True)
        self.assertEqual(code, 200)
        epoch = json.loads(body)['epoch']
        offer = {'id': 'test-stream', 'epoch': epoch, 'sdp': {'type': 'offer', 'sdp': 'test'}}
        self.assertTrue(json.loads(self.request('POST', '/offer', offer)[1])['ok'])
        self.assertEqual(json.loads(self.request('GET', '/state', tv=True)[1])['offer'], offer)
        answer = {'id': 'test-stream', 'epoch': epoch, 'sdp': {'type': 'answer', 'sdp': 'test'}}
        self.assertTrue(json.loads(self.request('POST', '/answer', answer, tv=True)[1])['ok'])
        self.assertEqual(json.loads(self.request('GET', '/state')[1])['answer'], answer)
        self.assertTrue(json.loads(self.request('POST', '/stop', {'id': 'test-stream'})[1])['ok'])
        self.assertIsNone(json.loads(self.request('GET', '/state')[1])['offer'])

    def test_stale_epoch_rejected(self):
        self.request('POST', '/ready', {}, tv=True)
        result = self.request('POST', '/offer', {'id': 'old', 'epoch': 0, 'sdp': {}})
        self.assertFalse(json.loads(result[1])['ok'])

    def test_reference_png_permissions_and_cleanup(self):
        self.assertEqual(self.request('GET', '/reference.png', tv=True)[0], 404)
        self.request('POST', '/offer', {'id': 'png-test', 'epoch': 0, 'sdp': {}})
        png = b'\x89PNG\r\n\x1a\n' + b'test'
        hdr = {'Content-Type': 'image/png', 'X-Stream-Id': 'wrong'}
        self.assertEqual(self.request('POST', '/reference.png', png, headers=hdr)[0], 409)
        hdr['X-Stream-Id'] = 'png-test'
        self.assertEqual(self.request('POST', '/reference.png', png, headers=hdr)[0], 200)
        self.assertEqual(self.request('GET', '/reference.png', tv=True), (200, png))
        self.assertEqual(self.request('GET', '/reference.png')[0], 404)
        self.request('POST', '/stop', {'id': 'png-test'})
        self.assertEqual(self.request('GET', '/reference.png', tv=True)[0], 404)


class StunTests(unittest.TestCase):
    def test_local_binding_response(self):
        mirror.MAC_IP, mirror.TV_IP = '127.0.0.1', '127.0.0.2'
        mirror.stun = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        mirror.stun.bind(('127.0.0.1', 0))
        destination = mirror.stun.getsockname()
        worker = threading.Thread(target=mirror.stun_server, daemon=True)
        worker.start()
        client = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        client.bind(('127.0.0.1', 0))
        client.settimeout(2)
        try:
            txid = b'0123456789ab'
            req = struct.pack('!HHI', 1, 0, mirror.MAGIC) + txid
            client.sendto(req, destination)
            packet, _ = client.recvfrom(2048)
            self.assertEqual(struct.unpack('!HHI', packet[:8]), (0x0101, len(packet)-20, mirror.MAGIC))
            self.assertEqual(packet[8:20], txid)
            self.assertEqual(struct.unpack('!HH', packet[20:24]), (0x0020, 8))
            _, family, port, ip = struct.unpack('!BBHI', packet[24:32])
            self.assertEqual(family, 1)
            self.assertEqual(port ^ (mirror.MAGIC >> 16), client.getsockname()[1])
            self.assertEqual(socket.inet_ntoa(struct.pack('!I', ip ^ mirror.MAGIC)), '127.0.0.1')
            self.assertEqual(struct.unpack('!HHI', packet[-8:]), (0x8028, 4, zlib.crc32(packet[:-8]) ^ 0x5354554e))
        finally:
            client.close()
            mirror.stun.close()


if __name__ == '__main__':
    unittest.main()
