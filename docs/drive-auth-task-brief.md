# 本机 Drive 授权与真实验收委托

- 负责人：DeepSeek Harness（配置、后端、复杂逻辑、真实测试）；Codex（审核、独立浏览器验收、提交）；本次不改 UI，无需 Cursor。
- 工作树：`/tmp/character-curated-outfit-main`，基线 `d84fc0e`。你不是唯一工作者，不回退他人修改；不得修改原始脏工作区。
- 共享库版本：`12617fef22c5e51ba4c7a3e0fdae61ccd77caa26`。
- Skills：`/Users/doudou/Documents/codex/codex-shared-workflows/.agents/skills/task-brief/SKILL.md` 和 `/Users/doudou/Documents/codex/codex-shared-workflows/.agents/skills/browser-acceptance/SKILL.md`。本项目未发现专用 Skill。

## 已有素材与配置

用户已在 Google Cloud 项目 `united-reason-516503-r1` 启用 Drive API，创建桌面应用客户端，并将客户端 JSON 下载至 `/Users/doudou/Downloads/`。只寻找包含 installed.client_id / installed.client_secret 的 JSON，不能输出文件内容或凭据。12 张实际私人图片及 fileId 已在 `data/curated-outfits/drive-private.json`，文件夹 `1Q7-fgXDQbP4JAjC9E14rNW1e7PF4N40r`。

## 执行范围与接口

1. 将该 JSON 安全复制至 `.local-data/google-oauth-client.json`，权限 0600，确认 Git 排除，保留原文件。
2. 审查并运行 `scripts/drive_oauth_helper.py --client-secrets .local-data/google-oauth-client.json --no-browser`。用户亲自完成 Google 登录及同意。输出安全授权 URL 和本机等待状态给 Codex，绝不输出 code/token/secret。请确保助手保持运行，等待用户授权的最长时间不要仅为 5 分钟，必要时修复可配置等待时间。
3. 如必须等待用户操作，写 `.local-data/deepseek-drive-auth-status.json`，包括安全授权 URL、回调端口和下一步；不得伪造成功，不要绕过 Google 安全警告。
4. OAuth scope 仅 `drive.readonly`；程序仍限制登记的 12 张图片。凭据仅本机 `.env.local`（0600），不读浏览器 cookies 或连接器令牌、不改变 Drive 分享权限、不上传私人原图至 Git。
5. 授权后实际启动服务在隔离端口 4201，确认 `/api/private-outfits` 返回 configured=true / authorized=true / available=12。逐张真实 media 下载核对 SHA256、字节数和 MIME；不能使用 route、fake/mock、本地候选缓存替代真实联网读取。
6. 必要修复仅限授权助手、Drive 后端、验收脚本及对应测试；如发现前端问题先报告接口和复现，由 Codex 决定是否委派 Cursor。

## 验收命令与真实路径

- `npm test`
- `npm run test:server`
- `npm run build`
- `node scripts/verify-drive-private.cjs`
- `node scripts/accept-drive-live.cjs`
- `PLAYWRIGHT_PATH=/tmp/pw/node_modules/playwright node scripts/accept-drive-browser.cjs`

真实浏览器必须使用新 context，保护 localhost:4173 原草稿：确认 12 张图片加载、放大与关闭、看图选择及选中保留、类型 onepiece + 风格 traditional = 3、跨库搜索“私人参考” = 12、无页面错误。当前选择为服装标签，不能冒称原图 AI 提炼已支持。记录真实效果与限制。

## 交付

更新 `docs/2026-12-02-drive-live-acceptance.md`，列出变更、命令结果、真实下载报告、浏览器证据和未完成项。详细凭据及 URL 回调 code 不入日志或 Git。不要提交、push、merge 或部署，Codex 审查后提交。保持服务器供 Codex 最终验收，并回报进程与预览地址。
