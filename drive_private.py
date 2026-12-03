"""Read-only adapter for privately shared Google Drive outfit references.

The browser never talks to Google Drive directly and never receives credentials.
Only records in the committed allow-list are served. File IDs come from that
allow-list or from an exact filename match inside the configured private folder;
the API never accepts a caller-supplied URL or arbitrary file ID.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parent
DEFAULT_FOLDER_ID = '1Q7-fgXDQbP4JAjC9E14rNW1e7PF4N40r'
DRIVE_API = 'https://www.googleapis.com/drive/v3'
TOKEN_URL = 'https://oauth2.googleapis.com/token'
MAX_DRIVE_IMAGE = 15 * 1024 * 1024
MAX_JSON = 2 * 1024 * 1024
ALLOWED_MIME = {'image/jpeg', 'image/png', 'image/webp'}
IDENT = re.compile(r'^[a-z0-9][a-z0-9:_-]{2,140}$')
FILE_ID = re.compile(r'^[A-Za-z0-9_-]{10,200}$')


class DriveError(Exception):
    def __init__(self, message, status=502, code='drive_error'):
        super().__init__(message)
        self.status = status
        self.code = code


class _SafeRedirect(urllib.request.HTTPRedirectHandler):
    """Follow only Google API/content redirects, never an arbitrary host."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parsed = urllib.parse.urlparse(newurl)
        host = (parsed.hostname or '').lower()
        exact = {'www.googleapis.com', 'oauth2.googleapis.com', 'content.googleapis.com',
                 'drive.usercontent.google.com'}
        allowed = host in exact or host.endswith('.googleusercontent.com')
        if parsed.scheme != 'https' or not allowed:
            raise DriveError('Google Drive 返回了不允许的跳转。', 502, 'drive_redirect')
        redirected = super().redirect_request(req, fp, code, msg, headers, newurl)
        if redirected is not None and host != (urllib.parse.urlparse(req.full_url).hostname or '').lower():
            redirected.remove_header('Authorization')
        return redirected


def _read_limited(response, limit):
    chunks = []
    total = 0
    while True:
        chunk = response.read(min(65536, limit - total + 1))
        if not chunk:
            break
        total += len(chunk)
        if total > limit:
            raise DriveError('Google Drive 返回的数据超过本机限制。', 413, 'drive_too_large')
        chunks.append(chunk)
    return b''.join(chunks)


def _mime(data):
    if data.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'image/png'
    if data.startswith(b'\xff\xd8\xff'):
        return 'image/jpeg'
    if data.startswith(b'RIFF') and data[8:12] == b'WEBP':
        return 'image/webp'
    return ''


class DrivePrivate:
    def __init__(self, records_path=None, folder_id=None, env=None, http=None):
        self.records_path = Path(records_path or (ROOT / 'data/curated-outfits/drive-private.json'))
        self.folder_id = (folder_id or (env or os.environ).get('GOOGLE_DRIVE_OUTFIT_FOLDER_ID')
                          or DEFAULT_FOLDER_ID)
        self.env = env
        self.http = http or urllib.request.build_opener(_SafeRedirect())
        self._token_value = ''
        self._token_expiry = 0.0
        self._files = []
        self._files_at = 0.0
        try:
            data = json.loads(self.records_path.read_text(encoding='utf-8'))
            self.records = [r for r in data.get('items', []) if isinstance(r, dict) and IDENT.fullmatch(str(r.get('id', '')))]
        except (OSError, ValueError):
            self.records = []

    def _env(self, key):
        return ((self.env or os.environ).get(key) or '').strip()

    def configured(self):
        return bool(self._env('GOOGLE_DRIVE_ACCESS_TOKEN') or (
            self._env('GOOGLE_DRIVE_CLIENT_ID') and self._env('GOOGLE_DRIVE_CLIENT_SECRET')
            and self._env('GOOGLE_DRIVE_REFRESH_TOKEN')))

    def _access_token(self):
        direct = self._env('GOOGLE_DRIVE_ACCESS_TOKEN')
        if direct:
            return direct
        if self._token_value and time.time() < self._token_expiry:
            return self._token_value
        client = self._env('GOOGLE_DRIVE_CLIENT_ID')
        secret = self._env('GOOGLE_DRIVE_CLIENT_SECRET')
        refresh = self._env('GOOGLE_DRIVE_REFRESH_TOKEN')
        if not (client and secret and refresh):
            raise DriveError('私人 Drive 图片需在本机配置只读 Google Drive 凭据。', 503, 'drive_not_configured')
        body = urllib.parse.urlencode({
            'client_id': client,
            'client_secret': secret,
            'refresh_token': refresh,
            'grant_type': 'refresh_token',
        }).encode()
        req = urllib.request.Request(TOKEN_URL, data=body, method='POST', headers={
            'Content-Type': 'application/x-www-form-urlencoded',
            'Accept': 'application/json',
        })
        try:
            with self.http.open(req, timeout=20) as response:
                payload = json.loads(_read_limited(response, 256 * 1024).decode('utf-8'))
        except urllib.error.HTTPError as exc:
            if exc.code in (400, 401, 403):
                raise DriveError('Google Drive 只读授权失效，请在本机更新凭据。', 503, 'drive_auth') from None
            raise DriveError('Google Drive 授权服务暂时不可用。', 502, 'drive_auth') from None
        except DriveError:
            raise
        except Exception:
            raise DriveError('无法连接 Google Drive 授权服务。', 502, 'drive_auth') from None
        token = payload.get('access_token')
        if not isinstance(token, str) or not token:
            raise DriveError('Google Drive 未返回有效只读凭据。', 503, 'drive_auth')
        try:
            expires = int(payload.get('expires_in') or 3000)
        except (TypeError, ValueError):
            expires = 3000
        self._token_value = token
        self._token_expiry = time.time() + max(60, expires - 60)
        return token

    def _request(self, url, limit=MAX_JSON):
        req = urllib.request.Request(url, headers={
            'Authorization': 'Bearer ' + self._access_token(),
            'Accept': 'application/json',
        })
        try:
            with self.http.open(req, timeout=20) as response:
                return _read_limited(response, limit)
        except DriveError:
            raise
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                raise DriveError('私人 Drive 文件夹无读取权限或授权已失效；未更改任何分享设置。', 503, 'drive_forbidden') from None
            if exc.code == 404:
                raise DriveError('私人 Drive 文件或文件夹不存在。', 404, 'drive_missing') from None
            raise DriveError('Google Drive 读取失败。', 502, 'drive_error') from None
        except Exception:
            raise DriveError('无法连接 Google Drive。', 502, 'drive_error') from None

    def _json(self, url):
        raw = self._request(url)
        try:
            return json.loads(raw.decode('utf-8'))
        except (ValueError, UnicodeDecodeError):
            raise DriveError('Google Drive 返回了无法解析的数据。', 502, 'drive_error') from None

    def _list_files(self, force=False):
        if self._files and not force and time.time() - self._files_at < 20:
            return self._files
        q = "'%s' in parents and trashed=false" % self.folder_id.replace("'", "")
        url = DRIVE_API + '/files?' + urllib.parse.urlencode({
            'q': q,
            'fields': 'files(id,name,mimeType,size,parents,imageMediaMetadata(width,height),modifiedTime)',
            'pageSize': '1000',
            'supportsAllDrives': 'true',
            'includeItemsFromAllDrives': 'true',
        })
        payload = self._json(url)
        files = payload.get('files')
        if not isinstance(files, list):
            raise DriveError('Google Drive 文件夹列表格式不正确。', 502, 'drive_error')
        self._files = [f for f in files if isinstance(f, dict)]
        self._files_at = time.time()
        return self._files

    def _match(self, record, files):
        wanted = str(record.get('driveFileId') or '').strip()
        if wanted and FILE_ID.fullmatch(wanted):
            for item in files:
                if item.get('id') == wanted:
                    return item
        name = str(record.get('driveFileName') or '').strip()
        if name:
            matches = [x for x in files if x.get('name') == name]
            if len(matches) == 1:
                return matches[0]
            if len(matches) > 1:
                raise DriveError('私人 Drive 中存在同名文件，无法确定要读取哪一张。', 409, 'drive_ambiguous')
        return None

    def _public(self, record):
        keys = ('id', 'title', 'originalTitle', 'author', 'authorType', 'platform', 'sourceUrl',
                'sourceKey', 'batchId', 'status', 'domains', 'types', 'styles', 'tags', 'private',
                'localOnly', 'driveFileName', 'driveFileId', 'originalImageUrl', 'mime', 'bytes',
                'width', 'height', 'sha256', 'rights', 'review')
        return {k: record[k] for k in keys if k in record}

    def browser(self):
        items = [self._public(r) for r in self.records if r.get('status') == 'active']
        result = {
            'configured': self.configured(),
            'authorized': False,
            'folderId': self.folder_id,
            'batchId': '2026-12-02-private-drive',
            'count': len(items),
            'available': 0,
            'items': items,
        }
        if not self.configured():
            result['notice'] = '私人 Drive 图片需在本机服务中配置只读 Google Drive 授权；静态 GitHub Pages 不读取私人图片。'
            return result
        try:
            files = self._list_files(force=True)
        except DriveError as exc:
            result['notice'] = exc.args[0] if exc.args else '私人 Drive 暂时不可读取。'
            result['code'] = exc.code
            return result
        result['authorized'] = True
        for item, record in zip(items, [r for r in self.records if r.get('status') == 'active']):
            try:
                matched = self._match(record, files)
            except DriveError as exc:
                result['notice'] = exc.args[0] if exc.args else '私人 Drive 文件无法匹配。'
                continue
            if not matched:
                continue
            if matched.get('mimeType') not in ALLOWED_MIME:
                continue
            item['driveFileId'] = matched.get('id')
            item['image'] = '/api/private-outfits/media/' + urllib.parse.quote(item['id'], safe='')
            item['thumb'] = item['image']
            item['available'] = True
            result['available'] += 1
        if not result.get('notice'):
            result['notice'] = ('私人 Drive 已授权读取；图片仅在本机显示，不公开分享、不传入 AI。'
                                if result['available'] else '已连接私人 Drive，但文件夹中没有匹配的 12 张图片；请先上传。')
        return result

    def media(self, ident):
        if not IDENT.fullmatch(ident or ''):
            raise DriveError('找不到私人参考图片。', 404, 'drive_missing')
        record = next((r for r in self.records if r.get('id') == ident and r.get('status') == 'active'), None)
        if not record:
            raise DriveError('找不到私人参考图片。', 404, 'drive_missing')
        if not self.configured():
            raise DriveError('私人 Drive 图片需在本机配置只读授权。', 503, 'drive_not_configured')
        matched = self._match(record, self._list_files(force=True))
        if not matched or matched.get('mimeType') not in ALLOWED_MIME:
            raise DriveError('私人 Drive 中没有这张已登记的图片。', 404, 'drive_missing')
        size = int(matched.get('size') or 0)
        if size and size > MAX_DRIVE_IMAGE:
            raise DriveError('私人参考图片超过本机 15 MB 限制。', 413, 'drive_too_large')
        url = DRIVE_API + '/files/' + urllib.parse.quote(str(matched['id']), safe='') + '?' + urllib.parse.urlencode({
            'alt': 'media', 'supportsAllDrives': 'true',
        })
        data = self._request(url, limit=MAX_DRIVE_IMAGE + 1)
        if len(data) > MAX_DRIVE_IMAGE:
            raise DriveError('私人参考图片超过本机 15 MB 限制。', 413, 'drive_too_large')
        mime = _mime(data)
        if mime not in ALLOWED_MIME or mime != matched.get('mimeType'):
            raise DriveError('私人 Drive 文件不是受支持的图片，未返回。', 415, 'drive_type')
        expected = str(record.get('sha256') or '').lower()
        if expected and hashlib.sha256(data).hexdigest() != expected:
            raise DriveError('私人 Drive 文件与登记清单的 SHA-256 不一致，未返回图片。', 502, 'drive_hash')
        return data, mime
