import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient


class IntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        root = Path(cls.temp.name)
        (root / 'welcome.md').write_text('# Привет', encoding='utf-8')
        (root / 'secret.txt').write_text('secret')
        (root / 'link.md').symlink_to(root / 'secret.txt')
        (root / 'large.md').write_bytes(b'x' * 65537)
        cls.env = dict(os.environ, MD_DIR=str(root), MCP_TOKEN='test-token')
        cls.process = subprocess.Popen([sys.executable, 'mcp_server.py'], env=cls.env,
                                      cwd=Path(__file__).resolve().parents[1], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            try:
                cls.rpc('ping')
                break
            except OSError:
                time.sleep(.05)
        else:
            cls.process.terminate()
            raise RuntimeError('MCP did not start')
        import chat_server
        cls.client = TestClient(chat_server.app)

    @classmethod
    def tearDownClass(cls):
        cls.client.close()
        cls.process.terminate()
        cls.process.wait(timeout=5)
        cls.temp.cleanup()

    @staticmethod
    def rpc(method, params=None):
        request = Request('http://127.0.0.1:8001/mcp', json.dumps({
            'jsonrpc': '2.0', 'id': 7, 'method': method, 'params': params or {}}).encode(),
            headers={'Content-Type': 'application/json', 'Accept': 'application/json, text/event-stream',
                     'Authorization': 'Bearer test-token', 'MCP-Protocol-Version': '2025-11-25'})
        with urlopen(request, timeout=3) as response:
            return json.load(response)

    def test_rpc_and_files(self):
        self.assertEqual(self.rpc('initialize')['result']['protocolVersion'], '2025-11-25')
        self.assertEqual(len(self.rpc('tools/list')['result']['tools']), 3)
        self.assertEqual(self.rpc('missing')['error']['code'], -32601)
        def call(tool_name, **args):
            return self.rpc('tools/call', {'name': tool_name, 'arguments': args})['result']
        files = call('list_files')['content'][0]['text']
        self.assertIn('welcome.md', files)
        self.assertNotIn('secret.txt', files)
        self.assertNotIn('link.md', files)
        self.assertFalse(call('create_file', name='new.md', content='Текст')['isError'])
        self.assertEqual(call('read_file', name='new.md')['content'][0]['text'], 'Текст')
        for name in ['../outside.md', '/tmp/out.md', 'secret.txt', 'link.md', 'large.md', 'absent.md']:
            self.assertTrue(call('read_file', name=name)['isError'], name)
        self.assertTrue(call('create_file', name='new.md', content='Overwrite')['isError'])
        self.assertTrue(call('create_file', name='big.md', content='я' * 40000)['isError'])
        self.assertTrue(call('read_file', name=12)['isError'])

    def test_http_auth_origin_and_notifications(self):
        from urllib.error import HTTPError
        for headers, status in [({}, 401), ({'Origin': 'https://evil.example'}, 403)]:
            with self.assertRaises(HTTPError) as error:
                urlopen(Request('http://127.0.0.1:8001/mcp', b'{}', headers=headers))
            self.assertEqual(error.exception.code, status)
            error.exception.close()
        headers = {'Authorization': 'Bearer test-token', 'Content-Type': 'application/json'}
        with urlopen(Request('http://127.0.0.1:8001/mcp', b'bad', headers=headers)) as response:
            self.assertEqual(json.load(response)['error']['code'], -32700)
        notice = b'{"jsonrpc":"2.0","method":"notifications/initialized"}'
        with urlopen(Request('http://127.0.0.1:8001/mcp', notice, headers=headers)) as response:
            self.assertEqual(response.status, 202)

    def test_websocket_validation(self):
        self.assertEqual(self.client.get('/').status_code, 200)
        with self.client.websocket_connect('/ws', headers={'Origin': 'http://testserver'}) as ws:
            ws.send_text(' ')
            self.assertEqual(ws.receive_json()['type'], 'error')
            ws.send_text('x' * 8001)
            self.assertEqual(ws.receive_json()['type'], 'error')
        from starlette.websockets import WebSocketDisconnect
        with self.assertRaises(WebSocketDisconnect):
            with self.client.websocket_connect('/ws', headers={'Origin': 'https://evil.example'}):
                pass


if __name__ == '__main__':
    unittest.main()
