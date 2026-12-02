# 2026-12-02 私人 Drive 真实读取验收

## 当前状态：`needs_user_action`（未完成真实联网验收）

本机**没有可复用的 Google OAuth 配置**，因此本轮不能完成真实 Drive 读取、真实图片下载和真实浏览器联网验收。没有伪造 client ID、token 或成功结果。

已检查本机合法配置，未读取浏览器 cookies、Codex/其他应用连接器令牌，未输出任何凭据：

| 检查项 | 结果 |
|---|---|
| `.env.local` | 不存在 |
| `GOOGLE_DRIVE_*` 环境变量 | 无 |
| `gcloud` / `gsutil` / `gdrive` / `rclone` | 均未安装 |
| Google Python 客户端库 | 未安装 |
| 可复用 refresh token / OAuth client | 无 |

Google Drive connector 授权不等同于本机 Python 服务授权；本次没有读取 connector 令牌。按用户要求，没有自行创建 Cloud 项目、接受新协议或修改账号/Drive 权限。

## 已实现的本机 OAuth 助手

`scripts/drive_oauth_helper.py`：

- 只申请最小只读 scope：`https://www.googleapis.com/auth/drive.readonly`。
- 使用 loopback + PKCE + `state`；不申请 `drive` 写入、分享或权限修改。
- 校验 Google 返回的 scope 必须**恰好**是上述只读 scope；不通过则不保存 refresh token。
- 授权 URL 只包含公开的 client_id、PKCE challenge、state；不包含 client secret。
- 授权完成后只把 refresh token 写入 `.env.local`（0600），不会打印 code、access token、refresh token 或 client secret。
- 若 `.env.local` 已存在，先备份为 `.env.local.bak-*`（0600），保留其他配置，再原子替换。
- 支持本机 client JSON：`--client-secrets /path/to/client_secret.json`，文件内容不在终端输出。

当前没有 client ID/secret，无法生成有效授权 URL；运行助手会明确停止：

```bash
python3 scripts/drive_oauth_helper.py --check
# OAuth client id: missing
# OAuth client secret: missing
# Refresh token: missing
```

## 需要用户/Codex 配合的具体步骤

安全入口（不需要把 secret 发到聊天）：

- 启用 Google Drive API：<https://console.cloud.google.com/apis/library/drive.googleapis.com>
- 创建/查看 OAuth Client ID：<https://console.cloud.google.com/apis/credentials>
- OAuth consent screen：<https://console.cloud.google.com/apis/credentials/consent>

1. 由用户/Codex 选择**已有** Google Cloud 项目；不要自行新建项目。
2. 启用 Google Drive API。
3. 配置 OAuth consent screen；scope 只加 Google Drive 只读。若为 External/Testing，把使用者本人加入 test users。
4. 创建 OAuth Client ID，类型选 **桌面应用**。把下载的 client JSON 放到本机私有路径，例如：
   ```bash
   install -m 600 /path/to/client_secret.json .local-data/google-oauth-client.json
   ```
   不要粘贴到聊天，不要提交 Git。
5. 在本机运行并打开助手打印的授权 URL：
   ```bash
   python3 scripts/drive_oauth_helper.py --client-secrets .local-data/google-oauth-client.json --no-browser
   ```
6. 完成 Google 登录并只同意 Drive 只读；助手会写 `.env.local`（0600），不输出 token。
7. 返回本会话继续；或由用户在本机执行：
   ```bash
   python3 studio_server.py --port 4201 --data-dir .local-data
   node scripts/accept-drive-live.cjs
   PLAYWRIGHT_PATH=/tmp/pw/node_modules/playwright node scripts/accept-drive-browser.cjs
   ```

如果 OAuth Client 类型只能是 Web application，需要把 `http://127.0.0.1:8765/oauth2callback` 加入 Authorized redirect URIs；但优先使用 Desktop app，避免额外配置。

## 已完成的非实时测试

- `npm test`：**31 passed, 0 failed**。
- `npm run test:server`：**26 passed**。新增 5 项 OAuth 助手测试：最小 scope、PKCE、`.env.local` 0600/备份/保留旧配置、scope 超范围拒绝、client JSON 读取。
- `npm run build`：通过；`dist/` 不含 `.local-data` 或 12 张私人图片。
- `node scripts/verify-drive-private.cjs`：PASS；12 条记录、12 个唯一 fileId、本地缓存哈希和上传结果 ID 一致。
- 真实 Drive API、真实 media 下载、真实浏览器测试：**未执行**。

## 授权后的验收标准（脚本已就绪）

`scripts/accept-drive-live.cjs` 会真实请求本机 `4201`：

- `/api/private-outfits` 必须 `configured=true`、`authorized=true`、`available=12`。
- 逐张请求 `/api/private-outfits/media/<id>`，校验 JPEG/PNG/WebP magic、Content-Type、字节数、SHA-256 和 12 个不同哈希；不读取本地候选缓存冒充 Drive。
- 结果写入 `.local-data/drive-outfits/live-acceptance.json`（本地，不提交）。

`scripts/accept-drive-browser.cjs` 使用全新浏览器 context、只访问 `127.0.0.1:4201`，不使用 `page.route`、fake 或缓存夹具；检查：

- 12 张真实 Drive 图片加载；
- `onepiece + traditional` 得到 3 条；
- Pinterest 显示“收藏者/来源账号（原作者未确认）”；
- 独立放大弹窗打开、Esc 关闭；
- 选择路径仍是“仅服装标签，原图不传 AI”，不是原图提炼；
- 重新打开图库后已选状态保留；
- 跨库搜索“私人参考”得到 12 条；
- 无 page error。

## 安全边界

- 未读取或输出浏览器 cookie、Codex 连接器令牌、OAuth code、access token、refresh token、client secret。
- 未修改 Drive 分享设置；12 张图继续保持私有。
- 未创建 Cloud 项目、未接受新协议、未修改账户权限。
- `.env.local`、`.local-data`、client JSON 和 token 均不提交 Git。
