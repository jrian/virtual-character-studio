#!/usr/bin/env python3
"""Local-only Google Drive OAuth helper.

Prints a safe authorization URL and stores the refresh token directly in
.env.local (0600). It never prints the OAuth code, access token, refresh token,
client secret, or browser cookies.
"""
from __future__ import annotations

import argparse
import base64
from datetime import datetime, timezone
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import shutil
import signal
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser

ROOT = Path(__file__).resolve().parent.parent
ENV_PATH = ROOT / '.env.local'
SCOPE = 'https://www.googleapis.com/auth/drive.readonly'
AUTH_ENDPOINT = 'https://accounts.google.com/o/oauth2/v2/auth'
TOKEN_ENDPOINT = 'https://oauth2.googleapis.com/token'
CONSOLE_CREDENTIALS = 'https://console.cloud.google.com/apis/credentials'
CONSOLE_DRIVE_API = 'https://console.cloud.google.com/apis/library/drive.googleapis.com'
DEFAULT_FOLDER_ID = '1Q7-fgXDQbP4JAjC9E14rNW1e7PF4N40r'
STATUS_PATH = ROOT / '.local-data/deepseek-drive-auth-status.json'
DEFAULT_WAIT_SECONDS = 1800
MANAGED = ('GOOGLE_DRIVE_CLIENT_ID', 'GOOGLE_DRIVE_CLIENT_SECRET', 'GOOGLE_DRIVE_REFRESH_TOKEN',
           'GOOGLE_DRIVE_OUTFIT_FOLDER_ID')


class OAuthError(Exception):
    pass


def read_env(path=ENV_PATH):
    values = {}
    if not path.exists():
        return values
    for line in path.read_text(encoding='utf-8').splitlines():
        if '=' not in line or line.lstrip().startswith('#'):
            continue
        key, value = line.split('=', 1)
        values.setdefault(key.strip(), value.strip().strip('"\''))
    return values


def client_credentials(secrets_file=None):
    """Return (client_id, client_secret) from env, .env.local, or a client JSON."""
    env = read_env()
    client_id = (os.environ.get('GOOGLE_DRIVE_CLIENT_ID') or env.get('GOOGLE_DRIVE_CLIENT_ID') or '').strip()
    client_secret = (os.environ.get('GOOGLE_DRIVE_CLIENT_SECRET') or env.get('GOOGLE_DRIVE_CLIENT_SECRET') or '').strip()
    if secrets_file:
        try:
            data = json.loads(Path(secrets_file).read_text(encoding='utf-8'))
        except (OSError, ValueError):
            raise OAuthError('无法读取 OAuth Client JSON；未输出文件内容。') from None
        block = data.get('installed') or data.get('web') or {}
        client_id = str(block.get('client_id') or client_id).strip()
        client_secret = str(block.get('client_secret') or client_secret).strip()
    return client_id, client_secret


def build_auth_url(client_id, redirect_uri, state, challenge, scope=SCOPE):
    return AUTH_ENDPOINT + '?' + urllib.parse.urlencode({
        'client_id': client_id,
        'redirect_uri': redirect_uri,
        'response_type': 'code',
        'scope': scope,
        'access_type': 'offline',
        'prompt': 'consent',
        'state': state,
        'code_challenge': challenge,
        'code_challenge_method': 'S256',
    })


def pkce_pair():
    verifier = base64.urlsafe_b64encode(secrets.token_bytes(64)).rstrip(b'=').decode('ascii')
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode('ascii')).digest()).rstrip(b'=').decode('ascii')
    return verifier, challenge


def write_env(path, updates):
    """Update only managed keys, preserve other lines, back up existing file, mode 0600."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        backup = path.with_name(path.name + '.bak-' + time.strftime('%Y%m%d-%H%M%S'))
        suffix = 0
        while backup.exists():
            suffix += 1
            backup = path.with_name(path.name + '.bak-' + time.strftime('%Y%m%d-%H%M%S') + '-' + str(suffix))
        shutil.copy2(path, backup)
        os.chmod(backup, 0o600)
    old = path.read_text(encoding='utf-8').splitlines() if path.exists() else []
    kept = [line for line in old if not any(line.strip().startswith(k + '=') for k in updates)]
    kept.extend(f'{key}={value}' for key, value in updates.items() if value)
    data = '\n'.join(kept).rstrip() + '\n'
    tmp = path.with_name(path.name + '.tmp-' + secrets.token_hex(6))
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
        os.chmod(path, 0o600)
    finally:
        try:
            tmp.unlink()
        except FileNotFoundError:
            pass


def write_status(path, payload):
    """Atomically write a 0600 status file. The caller supplies only safe fields."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp-' + secrets.token_hex(6))
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.write('\n')
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
        os.chmod(path, 0o600)
    finally:
        try:
            tmp.unlink()
        except FileNotFoundError:
            pass


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def auth_status(**fields):
    """Build a status document that can never contain OAuth codes or tokens."""
    base = {
        'checkedAt': now_iso(),
        'folderId': DEFAULT_FOLDER_ID,
        'requiredScope': SCOPE,
        'authHelper': 'scripts/drive_oauth_helper.py',
        'security': [
            '未读取浏览器 cookies、连接器令牌或其他应用令牌。',
            '未修改 Drive 分享设置。',
            '不写入 OAuth code、access token、refresh token 或 client secret。',
        ],
    }
    base.update(fields)
    return base


def exchange_code(client_id, client_secret, code, redirect_uri, verifier, opener=None):
    opener = opener or urllib.request.urlopen
    body = urllib.parse.urlencode({
        'client_id': client_id,
        'client_secret': client_secret,
        'code': code,
        'code_verifier': verifier,
        'grant_type': 'authorization_code',
        'redirect_uri': redirect_uri,
    }).encode()
    req = urllib.request.Request(TOKEN_ENDPOINT, data=body, method='POST', headers={
        'Content-Type': 'application/x-www-form-urlencoded',
        'Accept': 'application/json',
    })
    try:
        with opener(req, timeout=20) as response:
            raw = response.read(256 * 1024)
        payload = json.loads(raw.decode('utf-8'))
    except (urllib.error.HTTPError, urllib.error.URLError, ValueError, UnicodeDecodeError, OSError):
        raise OAuthError('Google OAuth 令牌交换失败；未输出响应正文。') from None
    refresh = payload.get('refresh_token')
    granted = set(str(payload.get('scope') or '').split())
    if not isinstance(refresh, str) or not refresh:
        raise OAuthError('Google 未返回 refresh token；请确认使用 Desktop OAuth client 并重新同意。')
    if granted != {SCOPE}:
        raise OAuthError('授权 scope 不是最小只读范围，未保存凭据。请只勾选 Google Drive 只读权限。')
    return refresh


class CallbackHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path != '/oauth2callback':
            self.send_response(404)
            self.end_headers()
            return
        params = urllib.parse.parse_qs(parsed.query)
        if params.get('state', [''])[0] != self.server.expected_state:
            self.server.error = 'state mismatch'
        elif params.get('error'):
            self.server.error = 'authorization denied'
        elif not params.get('code'):
            self.server.error = 'missing code'
        else:
            self.server.code = params['code'][0]
        self.send_response(200)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.end_headers()
        message = '授权已返回，可以关闭此页面。' if not self.server.error else '授权未完成，请回到终端查看说明。'
        self.wfile.write(('<html><meta charset="utf-8"><body><h1>角色工坊</h1><p>' + message + '</p></body></html>').encode())
        self.server.done.set()


class CallbackServer(ThreadingHTTPServer):
    daemon_threads = True
    expected_state = ''
    code = ''
    error = ''
    done = None


def _try_status(path, payload):
    try:
        write_status(path, payload)
        print('授权状态已写入本机 0600 文件：' + str(path))
        return True
    except OSError:
        print('警告：无法写入本机授权状态文件；授权流程继续，但请以终端输出为准。')
        return False


def run_flow(port=8765, secrets_file=None, open_browser=True,
             wait_seconds=DEFAULT_WAIT_SECONDS, status_path=None):
    status_path = Path(status_path or STATUS_PATH)
    client_id, client_secret = client_credentials(secrets_file)
    if not client_id or not client_secret:
        _try_status(status_path, auth_status(
            status='needs_user_action',
            needsUserAction=True,
            reason='缺少本机 Google OAuth Client ID/Secret，未生成授权 URL。',
            nextSteps=[
                '把桌面应用 client JSON 放到本机 .local-data/google-oauth-client.json（0600），不要发到聊天或提交 Git。',
                '重新运行：python3 scripts/drive_oauth_helper.py --client-secrets .local-data/google-oauth-client.json --no-browser',
            ],
        ))
        print('缺少本机 Google OAuth Client ID/Secret。')
        print('请在 Google Cloud Console 创建/选择一个项目，启用 Google Drive API，并创建 OAuth Client ID（类型：桌面应用）：')
        print(CONSOLE_DRIVE_API)
        print(CONSOLE_CREDENTIALS)
        print('不要创建新项目或修改账号权限；把 client JSON 下载到本机，或把 Client ID/Secret 写入 .env.local（0600），不要发到聊天。')
        print('然后重新运行：python3 scripts/drive_oauth_helper.py --client-secrets /path/to/client_secret.json')
        return 2
    wait_seconds = max(60, int(wait_seconds))
    state = secrets.token_urlsafe(32)
    verifier, challenge = pkce_pair()
    server = CallbackServer(('127.0.0.1', int(port)), CallbackHandler)
    server.expected_state = state
    server.done = threading.Event()
    actual_port = server.server_port
    redirect_uri = f'http://127.0.0.1:{actual_port}/oauth2callback'
    url = build_auth_url(client_id, redirect_uri, state, challenge)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    print('在浏览器打开以下授权 URL，并只同意 Google Drive 只读权限：')
    print(url)
    print('等待本机回调；不会打印 code 或 token。最长等待 %d 秒，可用 --wait-seconds 调整。' % wait_seconds)
    _try_status(status_path, auth_status(
        status='waiting_for_user',
        needsUserAction=True,
        authUrl=url,
        callbackPort=actual_port,
        redirectUri=redirect_uri,
        waitSeconds=wait_seconds,
        waitUntil=datetime.fromtimestamp(time.time() + wait_seconds, timezone.utc).isoformat(),
        helperPid=os.getpid(),
        nextSteps=[
            '在浏览器打开 authUrl，亲自完成 Google 登录，并只同意 Google Drive 只读权限。',
            '不要绕过 Google 的安全警告；如出现“未验证应用”，由用户自行决定是否继续。',
            '授权成功后助手会把 refresh token 只写入本机 .env.local（0600），不会显示 token。',
        ],
    ))
    if open_browser:
        webbrowser.open(url)
    try:
        ok = server.done.wait(wait_seconds)
    except KeyboardInterrupt:
        _try_status(status_path, auth_status(
            status='stopped',
            needsUserAction=True,
            reason='授权助手被停止，未保存任何凭据。',
            nextSteps=['重新运行助手获取新的授权 URL。'],
        ))
        print('授权助手已停止，未保存任何凭据。')
        return 130
    finally:
        server.shutdown()
        server.server_close()
    if not ok:
        _try_status(status_path, auth_status(
            status='timed_out',
            needsUserAction=True,
            reason='等待授权超过 %d 秒，未保存任何凭据。' % wait_seconds,
            nextSteps=['重新运行助手获取新的授权 URL，或用 --wait-seconds 延长等待时间。'],
        ))
        print('等待授权超时，未保存任何凭据。')
        return 3
    if server.error:
        _try_status(status_path, auth_status(
            status='callback_error',
            needsUserAction=True,
            reason='Google 回调未完成：' + server.error + '；未保存任何凭据。',
            nextSteps=['重新运行助手并重新同意只读授权。'],
        ))
        print('授权未完成：' + server.error + '；未保存任何凭据。')
        return 4
    try:
        refresh = exchange_code(client_id, client_secret, server.code, redirect_uri, verifier)
    except OAuthError as exc:
        _try_status(status_path, auth_status(
            status='exchange_failed',
            needsUserAction=True,
            reason=str(exc) + ' 未保存任何凭据。',
            nextSteps=['确认 OAuth client 类型是桌面应用、scope 只有 drive.readonly，然后重新授权。'],
        ))
        print(str(exc) + ' 未保存任何凭据。')
        return 5
    updates = {'GOOGLE_DRIVE_CLIENT_ID': client_id, 'GOOGLE_DRIVE_CLIENT_SECRET': client_secret,
               'GOOGLE_DRIVE_REFRESH_TOKEN': refresh, 'GOOGLE_DRIVE_OUTFIT_FOLDER_ID': DEFAULT_FOLDER_ID}
    write_env(ENV_PATH, updates)
    _try_status(status_path, auth_status(
        status='authorized',
        needsUserAction=False,
        authorizedAt=now_iso(),
        envLocal='.env.local',
        envMode='0600',
        nextSteps=[
            '启动本机服务：python3 studio_server.py --port 4201 --data-dir .local-data',
            '真实联网验收：node scripts/accept-drive-live.cjs',
            '真实浏览器验收：PLAYWRIGHT_PATH=/tmp/pw/node_modules/playwright node scripts/accept-drive-browser.cjs',
        ],
    ))
    print('授权完成：只读 refresh token 已写入 .env.local（0600），未在终端显示。')
    print('下一步：python3 studio_server.py --port 4201 --data-dir .local-data')
    return 0


def check(secrets_file=None):
    client_id, client_secret = client_credentials(secrets_file)
    print('OAuth client id: ' + ('found' if client_id else 'missing'))
    print('OAuth client secret: ' + ('found' if client_secret else 'missing'))
    print('Refresh token: ' + ('found' if read_env().get('GOOGLE_DRIVE_REFRESH_TOKEN') else 'missing'))
    print('Scope required: ' + SCOPE)
    return 0 if client_id and client_secret else 2


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--check', action='store_true', help='only report whether local OAuth values exist')
    parser.add_argument('--port', type=int, default=8765, help='loopback callback port (Desktop client)')
    parser.add_argument('--client-secrets', default='', help='local OAuth client JSON path; never printed')
    parser.add_argument('--no-browser', action='store_true', help='print the URL without opening a browser')
    parser.add_argument('--wait-seconds', type=int, default=DEFAULT_WAIT_SECONDS,
                        help='seconds to wait for the loopback callback (default: %d)' % DEFAULT_WAIT_SECONDS)
    args = parser.parse_args()
    if args.check:
        return check(args.client_secrets or None)

    def stop(signum, frame):
        raise KeyboardInterrupt

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, stop)
        except (ValueError, OSError):
            pass
    try:
        return run_flow(args.port, args.client_secrets or None, not args.no_browser,
                        wait_seconds=args.wait_seconds)
    except OAuthError as exc:
        print(str(exc) + ' 未输出凭据。')
        return 2
    except OSError:
        print('无法启动本机回环授权服务；端口可能被占用。未保存任何凭据。')
        return 6


if __name__ == '__main__':
    sys.exit(main())
