# 第 16 步复核修复证据（needs_revision 后）

日期：2026-12-20。复核对象：第 16 步施工提交 `cabf977`；独立复核报告见
`docs/evidence/step-16/review.md`（结论 needs_revision：2 blocker / 2 high / 7 medium / 5 low）。
本轮只改 `kb-next`，未触碰生产 `rag-stack`、未打 fpk、未推镜像。

## 修复清单

| 复核项 | 修复 |
|---|---|
| B1 | `/writing` 前端消费写作分支 `text` 与 `role_progress`；`failed` 显示“未通过”；不再丢最终稿/五步进度。 |
| B2 | 前缀只保留服务端 `X-Forwarded-Prefix` 改写；去掉 `agent.html` 的 `B/API` 与 `universe.js` 的 `appBase()` 运行时拼接；真实网关下无双重前缀。 |
| H1 | 写作分支按会话 `material_sid` 读取 `kb_core.materials.context_block`，与请求 materials 合并。 |
| H2 | 移除聊天页技能选择/导入 DOM、JS 与 `/api/skills/import*` 调用；移除 `?page=extlib`、`settings#dirsync` 死链。只读技能 GET 保留。 |
| M1 | `/api/config` GET/POST 都按 `SPEC` 知识侧白名单投影，不回传 `ai.model`、旧绝对路径或未知键。 |
| M2 | docx 预览在缺 mammoth 时用 python-docx 降级渲染，不再必 500。 |
| M3 | 完整 boot 全局上传上限提到 30MB（与会话附件一致），资料区保留 20MB 单份校验，超限文案改中文。 |
| M4 | 共享用户壳补 `/api/product/status`、`/api/about` 的 third_party/commit、`/api/version` 字段与 404 JSON。 |
| M5 | 移除通配 CORS；用户壳补 `X-Content-Type-Options`、`Referrer-Policy`、`X-Frame-Options`、`Permissions-Policy`。 |
| M6 | 系统设置增加“采集与同步”节，明确目录同步/外部采集随文件管理暂缓、历史 `data/dirsync/` 保留；ROUTE-MAP 同步记录。 |
| M7 | 未知 `?page=` 显示明确的“入口暂缓/未接入”页；UI 两套巡检加入该页。 |
| L1–L5 | 搜索参数/响应与最小壳对齐；`has_rule` 按 POST；补齐包数据；补 B1/B2/M1/docx/上传/安全头/404 测试；修正帮助/文档/会话 source/配置写锁；前缀改写限定用户壳页面与静态资源，不误伤文档预览。 |

## 最终验证（2026-12-20，拔除故障 8T 盘后）

- `tools/smoke_step16.py`：真实 LangBot boot + Quart test client，**44/44 checks pass**（`smoke_step16.json`）。
- 定向测试：`test_step16_user_shell.py`、`test_dev_core.py`、`test_webchat.py` 共 **36 passed**。
- `./scripts/check.sh`：EXIT=0，**715 passed + 54 passed**（`check.log`）。
- UI 巡检：`tools/ui/matrix.py` 5 档 × 14 页 = **70 项 FAIL:0**；`tools/ui/audit.py` 5 档 × 14 页 = **70 页 FAIL:0**（`ui-matrix/`、`ui-audit/`、对应 `.log`）。审计实际注入 `text`、`role_progress` 事件并检查可见文本/“未通过”，也检查技能选择器已移除。
- 真实网关：临时 `gateway/kb_gateway.py`（unix socket, prefix `/app/trim.knowledgehub`, 上游 dev 18765）下 `/writing` 返回 `fetch('/app/trim.knowledgehub/api/chat/stream'`、`/api/chat/session` 200、`universe.js` 返回带前缀的 `/api/nebula/meta` 调用；无 `/prefix/prefix`。
- 环境说明：2026-12-20 用户已关机拔除六块故障 8T 盘（原 `/vol1`）；当前系统、`/vol2`、开发与生产 `8765` 都在 sdb 单盘上，启动后无 sdd/ata5 I/O error。

## 证据文件

- `check.log`、`smoke_step16.json`
- `ui-audit/audit.json`、`ui-audit.log`、`ui-audit/*.png`
- `ui-matrix/matrix.json`、`ui-matrix.log`、`ui-matrix/*.png`
- `docs/ISSUES.md` 第 16 步复核修复 S-322–S-337

第 2 轮独立复核（`../step-16/review-2.md`）：**pass**（0 blocker / 0 high / 0 medium / 4 low）。此后仅做低风险收尾：清理 agent.html 死 CSS/data-path/旧注释，并把 `settings-dirsync` 页纳入两套 UI 巡检（13 → 14 页）；复跑 check 715+54、UI 70 项×2 FAIL:0。
