# 2026-12-02 私人 Drive 真实读取验收

> **2026-12-03 更新：** 前端已改为收藏夹图片直接加载，不再加载 `drive-private.js`；本页的 OAuth/Drive 验收保留为历史。当前实现见 [收藏夹直接参考](2026-12-03-收藏夹直接参考.md)。

## 当前状态：`needs_user_action`（授权助手已停止，尚未获得 token）

本机已找到并安全安装桌面应用 OAuth client JSON，但等待用户完成 Google 同意期间助手已停止/超时；**当前没有 refresh token，因此真实 Drive API 读取、12 张真实 media 下载和真实 Drive 浏览器验收均未执行。没有把本地缓存、route、fake 或 mock 当作真实结果。**

2026-12-03 13:35（Asia/Shanghai）复查：`.local-data/deepseek-drive-auth-status.json` 为 `status=stopped`、`needsUserAction=true`，没有 `authUrl`；`.env.local` 不存在；没有 `drive_oauth_helper.py` 进程；上次回调端口 8765 已被无关的 `workbench-local/server.mjs` 占用。授权 URL 已失效，需要重新运行助手生成新的 URL。

| 项目 | 当前值 |
|---|---|
| 授权状态 | `needs_user_action`（`stopped`，无 token） |
| 上次回调地址 | `http://127.0.0.1:8765/oauth2callback`（当前未监听） |
| 最长等待 | 上次 3600 秒（可用 `--wait-seconds` 调整） |
| 等待截止（UTC） | `2026-12-02T08:21:04Z` 左右（已过期） |
| 授权助手 PID | 无运行进程；状态文件已标记停止 |
| `.env.local` | 不存在（授权成功后才会写入 refresh token） |

## 本轮变更

- `scripts/drive_oauth_helper.py`
  - 等待时间从固定 300 秒改为可配置：`--wait-seconds`，默认 **1800 秒**。
  - 启动后原子写入 `.local-data/deepseek-drive-auth-status.json`（0600），包含安全授权 URL、回调端口、等待截止、下一步；不写 code/token/secret。
  - 授权成功、超时、回调错误、令牌交换失败、被停止时分别更新状态；不伪造成功。
  - `--check --client-secrets <file>` 现在会读取本机 client JSON，仅输出 `found/missing`。
  - 保留最小只读 scope、loopback + PKCE + `state`、scope 精确校验、`.env.local` 0600 原子写入与旧配置备份。
- `drive_private.py`
  - 修正真实 Drive `alt=media` 下载的 302 跳转白名单：允许 Google 官方媒体主机 `drive.usercontent.google.com`；仍只允许 HTTPS、Google 域，并在跨主机跳转时移除 `Authorization`。
  - 该修复不改变 12 条白名单、MIME/字节数/SHA-256 校验、15 MB 上限或只读范围。
- `scripts/accept-drive-browser.cjs`
  - 12 张图片必须**全部** `naturalWidth > 0`，不再只检查第一张。
  - 修正 “Pinterest” 查询会被 49 条公开 Pinterest 记录放大的问题；改用 `私人参考 Pinterest` 精确定位 6 条私人 Pinterest 记录。
  - 选择后先关闭再重新打开图库，正确验证选中状态保留；此前在 modal dialog 仍打开时点击背景 `#visual-start` 会无法操作。
  - 增加 12 图、放大弹窗、最终截图证据和每张图的 `naturalWidth/naturalHeight` 报告。
- `tests/test_drive_oauth.py`
  - 新增 `--check` client JSON、默认等待时长、状态文件 0600/不含凭据、完整 loopback 回调状态流转测试。
- `tests/test_drive_private.py`
  - 新增 `drive.usercontent.google.com` 媒体跳转允许与 Authorization 移除测试。

## 本机 OAuth client 安装

- 仅在 `/Users/doudou/Downloads/` 找到 1 个含 `installed.client_id` / `installed.client_secret` 的 JSON。
- 已原样复制到 `.local-data/google-oauth-client.json`，权限 **0600**；原文件保留，未修改。
- `git check-ignore` 确认 `.local-data/google-oauth-client.json` 被 `.gitignore` 的 `.local-data/` 排除；`git ls-files` 确认未被跟踪。
- 未输出 client JSON 内容、client_secret、code、access token 或 refresh token。
- 授权 scope 仍只有 `https://www.googleapis.com/auth/drive.readonly`；程序仍只服务登记的 12 个 fileId。

## 命令结果（授权前，2026-12-03 复跑）

| 命令 | 结果 |
|---|---|
| `npm test` | **31 passed, 0 failed** |
| `npm run test:server` | **29 passed**（含授权助手/状态/回调与 Drive 媒体跳转断言） |
| `npm run build` | 通过；`dist/` 不包含 `.local-data`、client JSON 或 token |
| `node scripts/verify-drive-private.cjs` | **PASS**：12 条记录、12 个唯一 fileId、本地缓存哈希与上传结果 ID 均一致 |
| `node scripts/accept-drive-live.cjs` | **FAIL（符合预期）**：`server must be configured`；未写成功报告 |
| `PLAYWRIGHT_PATH=/tmp/pw/node_modules/playwright node scripts/accept-drive-browser.cjs` | **未执行**：需先获得真实图片，避免产生“已通过”的假报告 |

### 授权前本机 API 诚实状态

隔离端口 `4201`（`python3 studio_server.py --port 4201 --data-dir .local-data`）：

```text
configured=false
authorized=false
available=0
count=12
media: HTTP 503
```

`notice` 明确说明“私人 Drive 图片需在本机服务中配置只读 Google Drive 授权；静态 GitHub Pages 不读取私人图片”。没有伪造 12 张可看图片。

### 授权前浏览器预检（不是最终验收）

使用全新 Playwright context、只访问 `127.0.0.1:4201`，未使用 `page.route`、fake 或缓存夹具：

- 图库提示“本机可看 0 张”，符合未授权状态。
- 搜索“私人参考”得到 **12 条元数据卡片**（无图片）。
- 类型 `onepiece` + 风格 `traditional` 得到 **3 条**。
- 跨库搜索“私人参考”得到 **12 条**，首屏 6 张卡片。
- 页面错误：**0**。
- 证据：`.local-data/drive-outfits/unauthed-ui.png`（本机，Git 忽略）。

该预检只证明筛选、计数和页面没有脚本错误，**不证明** Drive 图片可读、可下载或可放大；不能替代真实联网验收。

### 2026-12-03 公共 Met 图片浏览器验收（真实，独立于 Drive）

为在无 OAuth 的情况下仍验证“可看图片、类型/风格筛选、跨库搜索、放大和选择后恢复”，使用隔离端口 `4210`、临时 `--data-dir`、全新 Playwright context、未使用 `page.route`/mock，只加载仓库内 24 张已核验 CC0 图片：

- “可看图片”共 24 条，点击“加载更多”后 24 张图片全部 `naturalWidth > 0`（逐张尺寸写入本机 JSON）。
- 24 个“查看原作品”链接均指向 `https://www.metmuseum.org/art/collection/search/<id>`。
- 类型 `armor` + 风格 `traditional` = **6**；搜索“CC0 和服” = **6**。
- 放大弹窗显示图片、The Metropolitan Museum of Art 署名和 CC0 许可链接。
- 选择“CC0 金龙纹”后关闭并重新打开图库，显示“已选参考”。
- 跨库搜索“CC0 和服” = **6 张**，放大/Escape 正常。
- 页面错误 **0**；对 Pinterest/Behance/Drive 域的外站请求 **0**。
- 证据（Git 忽略）：`.local-data/met-browser-acceptance.json`、`met-browser.png`、`met-browser-modal.png`。

该验收证明公共图片功能和旧来源链接仍可用；**不证明** 12 张私人 Drive 图片可读。

## 真实下载报告

**未生成。** 原因：授权助手已停止/超时，当前没有 refresh token。未使用 `.local-data/drive-outfits/images/` 本地候选缓存、route、fake 或 mock 冒充真实 Drive 下载。

授权成功后的真实报告应写入 `.local-data/drive-outfits/live-acceptance.json`，并由 `scripts/accept-drive-live.cjs` 逐张核对：

- `/api/private-outfits` 必须 `configured=true`、`authorized=true`、`available=12`。
- 逐张请求 `/api/private-outfits/media/<id>`，校验真实 HTTP 200、JPEG/PNG/WebP magic、`Content-Type`、字节数、SHA-256 和 12 个不同哈希。
- 不允许用本地缓存或静态索引替代真实联网读取。

## 浏览器证据

**最终真实浏览器证据未生成。** 授权成功后运行：

```bash
PLAYWRIGHT_PATH=/tmp/pw/node_modules/playwright node scripts/accept-drive-browser.cjs
```

脚本会写入本机（Git 忽略）：

- `.local-data/drive-outfits/live-browser-acceptance.json`
- `.local-data/drive-outfits/live-browser-12.png`
- `.local-data/drive-outfits/live-browser-modal.png`
- `.local-data/drive-outfits/live-browser.png`

检查项固定为：12 张真实图片全部加载、放大与关闭、看图选择及选中保留、`onepiece + traditional = 3`、跨库搜索“私人参考”= 12、无 page error。选择路径仍是**服装标签**（`使用服装标签（原图不传 AI）`），不是原图 AI 提炼。

## 下一步（用户操作）

1. 重新运行助手生成新的授权 URL（8765 已被无关本机服务占用，改用 8766）：

```bash
python3 scripts/drive_oauth_helper.py \
  --client-secrets .local-data/google-oauth-client.json \
  --no-browser --port 8766 --wait-seconds 3600
```

2. 打开助手打印的授权 URL，亲自完成 Google 登录，只同意 Google Drive 只读；不要绕过 Google 的安全警告。若出现“未验证应用”，由用户自行决定是否继续。
3. 助手收到 loopback 回调后，只把 refresh token 写入 `.env.local`（0600），不显示 code/token/secret。
4. 授权成功后重启 4201 服务以加载 `.env.local`，再运行上述 live/browser 验收命令。

## 安全边界

- 未读取或输出浏览器 cookies、Codex/其他应用连接器令牌、OAuth code、access token、refresh token、client secret。
- 未修改 Drive 分享设置；12 张图继续保持私有。
- 未创建 Cloud 项目、未接受新协议、未修改账户权限。
- `.env.local`、`.local-data/`、client JSON、token 和真实授权 URL 均不提交 Git。
