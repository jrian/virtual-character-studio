import base64
import hashlib
import http.client
import importlib.util
import json
import os
from pathlib import Path
import stat
import tempfile
import threading
import time
import unittest
import urllib.parse
from unittest.mock import patch


ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location('drive_oauth_helper', ROOT / 'scripts/drive_oauth_helper.py')
oauth = importlib.util.module_from_spec(spec)
spec.loader.exec_module(oauth)


class FakeResponse:
    def __init__(self, body):
        self.body = body
        self.pos = 0

    def read(self, n=None):
        if n is None:
            data = self.body[self.pos:]
            self.pos = len(self.body)
            return data
        data = self.body[self.pos:self.pos + n]
        self.pos += len(data)
        return data

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class OAuthHelperTests(unittest.TestCase):
    def test_auth_url_is_minimal_and_does_not_include_secret(self):
        url = oauth.build_auth_url('client-id.apps.googleusercontent.com',
                                   'http://127.0.0.1:8765/oauth2callback', 'state-value', 'challenge-value')
        query = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        self.assertEqual(query['scope'], [oauth.SCOPE])
        self.assertEqual(query['response_type'], ['code'])
        self.assertEqual(query['access_type'], ['offline'])
        self.assertEqual(query['prompt'], ['consent'])
        self.assertEqual(query['code_challenge_method'], ['S256'])
        self.assertNotIn('client_secret', query)
        self.assertNotIn('secret', url)

    def test_pkce_challenge_matches_verifier(self):
        verifier, challenge = oauth.pkce_pair()
        expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode('ascii')).digest()).rstrip(b'=').decode('ascii')
        self.assertEqual(challenge, expected)
        self.assertGreaterEqual(len(verifier), 43)

    def test_env_write_preserves_existing_config_and_uses_0600(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / '.env.local'
            path.write_text('LOVART_ACCESS_KEY=keep\nGOOGLE_DRIVE_CLIENT_ID=old\n', encoding='utf-8')
            oauth.write_env(path, {
                'GOOGLE_DRIVE_CLIENT_ID': 'new-id',
                'GOOGLE_DRIVE_CLIENT_SECRET': 'new-secret',
                'GOOGLE_DRIVE_REFRESH_TOKEN': 'new-refresh',
                'GOOGLE_DRIVE_OUTFIT_FOLDER_ID': oauth.DEFAULT_FOLDER_ID,
            })
            text = path.read_text(encoding='utf-8')
            self.assertIn('LOVART_ACCESS_KEY=keep', text)
            self.assertIn('GOOGLE_DRIVE_CLIENT_ID=new-id', text)
            self.assertIn('GOOGLE_DRIVE_CLIENT_SECRET=new-secret', text)
            self.assertIn('GOOGLE_DRIVE_REFRESH_TOKEN=new-refresh', text)
            self.assertNotIn('GOOGLE_DRIVE_CLIENT_ID=old', text)
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            backups = list(Path(tmp).glob('.env.local.bak-*'))
            self.assertEqual(len(backups), 1)
            self.assertEqual(stat.S_IMODE(backups[0].stat().st_mode), 0o600)
            self.assertIn('GOOGLE_DRIVE_CLIENT_ID=old', backups[0].read_text(encoding='utf-8'))

    def test_exchange_requires_exact_read_only_scope_and_refresh_token(self):
        def opener_for(payload):
            reqs = []

            def opener(req, timeout=None):
                reqs.append(req)
                return FakeResponse(json.dumps(payload).encode())

            return opener, reqs

        opener, reqs = opener_for({'refresh_token': 'refresh-value', 'scope': oauth.SCOPE})
        self.assertEqual(oauth.exchange_code('cid', 'secret', 'code', 'http://127.0.0.1:1/cb', 'verifier', opener),
                         'refresh-value')
        self.assertIn(b'code_verifier=verifier', reqs[0].data)
        for payload in (
            {'refresh_token': 'refresh-value', 'scope': oauth.SCOPE + ' https://www.googleapis.com/auth/drive'},
            {'scope': oauth.SCOPE},
            {'refresh_token': 'refresh-value'},
        ):
            opener, _ = opener_for(payload)
            with self.assertRaises(oauth.OAuthError):
                oauth.exchange_code('cid', 'secret', 'code', 'http://127.0.0.1:1/cb', 'verifier', opener)

    def test_credentials_support_local_client_json_without_printing_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'client_secret.json'
            path.write_text(json.dumps({'installed': {
                'client_id': 'json-client-id', 'client_secret': 'json-client-secret',
            }}), encoding='utf-8')
            with patch.dict(os.environ, {'GOOGLE_DRIVE_CLIENT_ID': '', 'GOOGLE_DRIVE_CLIENT_SECRET': ''}):
                self.assertEqual(oauth.client_credentials(str(path)), ('json-client-id', 'json-client-secret'))

    def test_default_wait_is_longer_than_five_minutes_and_status_is_0600(self):
        self.assertGreaterEqual(oauth.DEFAULT_WAIT_SECONDS, 1800)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'status.json'
            oauth.write_status(path, oauth.auth_status(status='waiting_for_user', authUrl='https://example.invalid/auth'))
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            text = path.read_text(encoding='utf-8')
            self.assertIn('waiting_for_user', text)
            self.assertNotIn('client_secret', text)
            self.assertNotIn('refresh_token', text)

    def test_check_accepts_local_client_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            client = Path(tmp) / 'client.json'
            client.write_text(json.dumps({'installed': {
                'client_id': 'check-client-id', 'client_secret': 'check-client-secret',
            }}), encoding='utf-8')
            with patch.object(oauth, 'read_env', return_value={}):
                self.assertEqual(oauth.check(str(client)), 0)

    def test_run_flow_writes_waiting_then_authorized_status_without_secrets(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            client = tmp / 'client.json'
            client.write_text(json.dumps({'installed': {
                'client_id': 'local-client-id', 'client_secret': 'local-client-secret',
            }}), encoding='utf-8')
            status = tmp / 'auth-status.json'
            received = {}

            def fake_exchange(client_id, client_secret, code, redirect_uri, verifier, opener=None):
                received['code'] = code
                return 'refresh-value'

            def fake_write_env(path, updates):
                received['updates'] = updates

            with patch.object(oauth, 'exchange_code', fake_exchange), \
                    patch.object(oauth, 'write_env', fake_write_env):
                result = {}
                thread = threading.Thread(target=lambda: result.update(code=oauth.run_flow(
                    port=0, secrets_file=str(client), open_browser=False,
                    wait_seconds=60, status_path=str(status))), daemon=True)
                thread.start()
                for _ in range(250):
                    if status.exists():
                        break
                    time.sleep(0.02)
                self.assertTrue(status.exists(), 'helper must publish a waiting status')
                waiting = json.loads(status.read_text(encoding='utf-8'))
                self.assertEqual(waiting['status'], 'waiting_for_user')
                self.assertTrue(waiting['needsUserAction'])
                self.assertEqual(waiting['waitSeconds'], 60)
                self.assertEqual(waiting['callbackPort'], urllib.parse.urlparse(waiting['redirectUri']).port)
                self.assertEqual(stat.S_IMODE(status.stat().st_mode), 0o600)

                auth = urllib.parse.urlparse(waiting['authUrl'])
                query = urllib.parse.parse_qs(auth.query)
                callback = urllib.parse.urlparse(waiting['redirectUri'])
                conn = http.client.HTTPConnection(callback.hostname, callback.port, timeout=5)
                conn.request('GET', callback.path + '?code=one-time-code&state=' + query['state'][0])
                response = conn.getresponse()
                response.read()
                conn.close()

                thread.join(10)
                self.assertFalse(thread.is_alive(), 'helper should finish after loopback callback')
                self.assertEqual(result.get('code'), 0)
                finished = json.loads(status.read_text(encoding='utf-8'))
                self.assertEqual(finished['status'], 'authorized')
                self.assertFalse(finished['needsUserAction'])
                self.assertEqual(received.get('code'), 'one-time-code')
                self.assertEqual(received['updates']['GOOGLE_DRIVE_REFRESH_TOKEN'], 'refresh-value')
                text = status.read_text(encoding='utf-8')
                for secret in ('refresh-value', 'one-time-code', 'local-client-secret'):
                    self.assertNotIn(secret, text)


if __name__ == '__main__':
    unittest.main()
