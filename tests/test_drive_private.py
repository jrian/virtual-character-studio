import base64
import email.message
import hashlib
import json
from pathlib import Path
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from unittest.mock import patch

from drive_private import DriveError, DrivePrivate, _SafeRedirect
import studio_server as server

PNG = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aY9sAAAAASUVORK5CYII=')
FOLDER = '1Q7-fgXDQbP4JAjC9E14rNW1e7PF4N40r'
FILE_ID = '1AbCdEfGhIjKlMnOpQrStUvWxYz012345'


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


class FakeHttp:
    def __init__(self, files, payloads):
        self.files = files
        self.payloads = payloads
        self.requests = []

    def open(self, req, timeout=None):
        url = req.full_url
        self.requests.append((req.get_method(), url, req.data))
        if '/files?' in url:
            return FakeResponse(json.dumps({'files': self.files}).encode())
        if '/files/' in url and 'alt=media' in url:
            for name, data in self.payloads.items():
                if name in url:
                    return FakeResponse(data)
            raise AssertionError('unexpected media URL ' + url)
        raise AssertionError('unexpected URL ' + url)


class DrivePrivateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.records = [
            {
                'id': 'pinterest:testfile001',
                'title': '测试裙装',
                'author': '测试作者',
                'platform': 'pinterest',
                'sourceUrl': 'https://www.pinterest.com/example/board/',
                'sourceKey': 'pinterest:testfile001',
                'batchId': '2026-12-02-private-drive',
                'status': 'active',
                'domains': ['daily'],
                'types': ['onepiece'],
                'styles': ['minimal'],
                'tags': ['测试'],
                'private': True,
                'localOnly': True,
                'driveFileName': 'a.png',
                'driveFileId': FILE_ID,
                'originalImageUrl': 'https://i.pinimg.com/example/a.png',
                'mime': 'image/png',
                'bytes': len(PNG),
                'width': 1,
                'height': 1,
                'sha256': hashlib.sha256(PNG).hexdigest(),
                'rights': {'display': 'private-local', 'aiAllowed': False, 'license': 'unverified', 'note': 'private only'},
                'review': {'status': 'image-reviewed', 'date': '2026-12-02', 'composition': 'single', 'note': 'test'},
            }
        ]
        self.records_path = Path(self.tmp.name) / 'records.json'
        self.records_path.write_text(json.dumps({'folderId': FOLDER, 'items': self.records}), encoding='utf-8')
        self.files = [{
            'id': FILE_ID, 'name': 'a.png', 'mimeType': 'image/png', 'size': str(len(PNG)),
            'parents': [FOLDER], 'imageMediaMetadata': {'width': 1, 'height': 1},
        }]
        self.http = FakeHttp(self.files, {FILE_ID: PNG})

    def tearDown(self):
        self.tmp.cleanup()

    def test_authorized_listing_and_private_media_without_permissions_or_url_input(self):
        drive = DrivePrivate(self.records_path, folder_id=FOLDER,
                             env={'GOOGLE_DRIVE_ACCESS_TOKEN': 'test-token'}, http=self.http)
        out = drive.browser()
        self.assertTrue(out['configured'])
        self.assertTrue(out['authorized'])
        self.assertEqual(out['available'], 1)
        self.assertEqual(out['items'][0]['driveFileId'], FILE_ID)
        self.assertEqual(out['items'][0]['image'], '/api/private-outfits/media/pinterest%3Atestfile001')
        data, mime = drive.media('pinterest:testfile001')
        self.assertEqual(data, PNG)
        self.assertEqual(mime, 'image/png')
        self.assertTrue(all(method == 'GET' for method, _, _ in self.http.requests))
        self.assertFalse(any('/permissions' in url for _, url, _ in self.http.requests))

    def test_name_fallback_and_ambiguous_or_hash_mismatch_are_rejected(self):
        self.records[0]['driveFileId'] = None
        self.records_path.write_text(json.dumps({'folderId': FOLDER, 'items': self.records}), encoding='utf-8')
        drive = DrivePrivate(self.records_path, folder_id=FOLDER,
                             env={'GOOGLE_DRIVE_ACCESS_TOKEN': 'test-token'}, http=self.http)
        self.assertEqual(drive.browser()['available'], 1)
        self.records[0]['sha256'] = '0' * 64
        self.records_path.write_text(json.dumps({'folderId': FOLDER, 'items': self.records}), encoding='utf-8')
        drive = DrivePrivate(self.records_path, folder_id=FOLDER,
                             env={'GOOGLE_DRIVE_ACCESS_TOKEN': 'test-token'}, http=self.http)
        with self.assertRaises(DriveError) as error:
            drive.media('pinterest:testfile001')
        self.assertEqual(error.exception.code, 'drive_hash')
        self.files.append({**self.files[0], 'id': '1DuplicateFileName000000000000000000'})
        drive = DrivePrivate(self.records_path, folder_id=FOLDER,
                             env={'GOOGLE_DRIVE_ACCESS_TOKEN': 'test-token'}, http=self.http)
        with self.assertRaises(DriveError) as error:
            drive.media('pinterest:testfile001')
        self.assertEqual(error.exception.code, 'drive_ambiguous')

    def test_not_configured_and_path_traversal_never_read_private_data(self):
        drive = DrivePrivate(self.records_path, folder_id=FOLDER, env={}, http=self.http)
        out = drive.browser()
        self.assertFalse(out['configured'])
        self.assertFalse(out['authorized'])
        self.assertEqual(out['available'], 0)
        self.assertIn('静态 GitHub Pages', out['notice'])
        with self.assertRaises(DriveError) as error:
            drive.media('pinterest:testfile001')
        self.assertEqual(error.exception.status, 503)
        with self.assertRaises(DriveError) as error:
            drive.media('../../etc/passwd')
        self.assertEqual(error.exception.status, 404)

    def test_redirect_only_allows_google_and_strips_auth_across_hosts(self):
        handler = _SafeRedirect()
        req = urllib.request.Request('https://www.googleapis.com/drive/v3/files',
                                     headers={'Authorization': 'Bearer private-token'})
        headers = email.message.Message()
        allowed = handler.redirect_request(req, None, 302, 'Found', headers,
                                           'https://content.googleapis.com/drive/v3/files')
        self.assertIsNotNone(allowed)
        self.assertIsNone(allowed.get_header('Authorization'))
        same = handler.redirect_request(req, None, 302, 'Found', headers,
                                        'https://www.googleapis.com/drive/v3/files/other')
        self.assertEqual(same.get_header('Authorization'), 'Bearer private-token')
        media = handler.redirect_request(req, None, 302, 'Found', headers,
                                         'https://drive.usercontent.google.com/download?id=abc&export=download')
        self.assertIsNotNone(media)
        self.assertIsNone(media.get_header('Authorization'))
        for url in ('http://www.googleapis.com/x', 'https://evil.googleapis.com/x', 'https://evil.example/x'):
            with self.assertRaises(DriveError) as error:
                handler.redirect_request(req, None, 302, 'Found', headers, url)
            self.assertEqual(error.exception.code, 'drive_redirect')

    def test_media_read_is_bounded_before_size_check(self):
        class BoundedResponse(FakeResponse):
            def __init__(self, body):
                super().__init__(body)
                self.read_sizes = []

            def read(self, n=None):
                self.read_sizes.append(n)
                return super().read(n)

        payload = b'\x89PNG\r\n\x1a\n' + b'x' * 100
        response = BoundedResponse(payload)
        class OneFileHttp(FakeHttp):
            def open(self, req, timeout=None):
                if '/files?' in req.full_url:
                    return FakeResponse(json.dumps({'files': [{
                        'id': FILE_ID, 'name': 'a.png', 'mimeType': 'image/png', 'size': '0',
                        'parents': [FOLDER],
                    }]}).encode())
                return response

        drive = DrivePrivate(self.records_path, folder_id=FOLDER,
                             env={'GOOGLE_DRIVE_ACCESS_TOKEN': 'test-token'}, http=OneFileHttp([], {}))
        with patch('drive_private.MAX_DRIVE_IMAGE', 4):
            with self.assertRaises(DriveError) as error:
                drive.media('pinterest:testfile001')
        self.assertEqual(error.exception.code, 'drive_too_large')
        self.assertTrue(response.read_sizes)
        self.assertLessEqual(max(response.read_sizes), 6)
        self.assertLessEqual(sum(response.read_sizes), 6)

    def test_server_route_uses_private_adapter_only(self):
        class FakePrivate:
            def browser(self):
                return {'configured': True, 'authorized': True, 'available': 1, 'count': 1,
                        'items': [{'id': 'pinterest:testfile001', 'image': '/api/private-outfits/media/pinterest%3Atestfile001'}]}

            def media(self, ident):
                if ident != 'pinterest:testfile001':
                    raise DriveError('找不到私人参考图片。', 404, 'drive_missing')
                return PNG, 'image/png'

        studio = server.Studio(self.tmp.name)
        httpd = server.ThreadingHTTPServer(('127.0.0.1', 0), server.handler_for(studio, private=FakePrivate()))
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        origin = 'http://127.0.0.1:' + str(httpd.server_port)
        try:
            listing = json.loads(urllib.request.urlopen(origin + '/api/private-outfits').read())
            self.assertTrue(listing['authorized'])
            response = urllib.request.urlopen(origin + '/api/private-outfits/media/' + urllib.parse.quote('pinterest:testfile001', safe=''))
            self.assertEqual(response.headers['Content-Type'], 'image/png')
            self.assertEqual(response.read(), PNG)
            with self.assertRaises(urllib.error.HTTPError) as error:
                urllib.request.urlopen(origin + '/api/private-outfits/media/not-a-record')
            self.assertEqual(error.exception.code, 404)
        finally:
            httpd.shutdown()
            httpd.server_close()


if __name__ == '__main__':
    unittest.main()
