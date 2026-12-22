# 知识中枢 Bug 台账（2026-12-23 最终审计）

> 审计基线：`dd265bb`，版本 1.5.4；审计时间 2026-12-23 00:30~01:4x。
> 本轮口径（用户 2026-12-23 00:29 指令）：**先完整审计并登记；审完后按计划一条一条改、改完一条验收一条，不交叉。** 全部收口后发 1.6.0。
> 严重等级：致命 / 严重 / 一般 / 轻微。当前状态：待处理 / 修复中 / 待验收 / 已关闭。
> 旧轮 A-01~A-52、Q-127、S-xxx 结果不重复登记；本轮只登记新发现。

| 编号 | 模块 | 问题描述 | 证据/复现 | 等级 | 状态 | 责任与处理记录 | 修复前后对比 | 证据路径 | 是否引入新问题 |
|---|---|---|---|---|---|---|---|---|---|
| B-01 | 门禁/代码质量 | kb-next `ruff` 5 项：classify.py 2 处 import 排序、2 处未用变量、test_classify 1 处未用变量；`scripts/check.sh` 在 ruff 处中止，后续测试未跑 | `/tmp/audit16-check.log`：Found 5 errors | 轻微 | 待处理 | | | | |
| B-02 | 版本/文档 | 内置扩展版本与 `kb-next/docs/UPSTREAM.md` 产品版本仍为 1.3.0，产品已 1.5.4；`test_version_records.py` 2 项失败 | pytest：2 failed（builtin-* versions 1.3.0；UPSTREAM 产品版本 1.3.0） | 一般 | 待处理 | | | | |
| B-03 | 测试隔离/数据 | `tests/test_upload_types.py` 调 process_inbox→doc_pipeline.ingest_file，把 `报告.docx`（hello）/`表.docx`（x）写进生产 `sources/2026-12/` 与向量库，造成 2 条孤儿来源和 test_index_reconciliation 连带失败 | 文件 mtime 随单独运行 test_upload_types 更新；向量库 sources 含 `2026-12/报告.docx`、`2026-12/表.docx` | 严重 | 已关闭（自验） | lead｜2026-12-23 测试用 mock 替换 doc_pipeline.ingest_file；清理 2 个假文件与 2 条向量来源；备份 `kb-backups/audit-20261223/` | 修复前：测试会写生产，vector_only_docs=2；修复后：单独运行 25 通过且生产无新文件，vector_only_docs=0、missing_files=0；仅剩 B-04 的 pending 筛选失败 | `docs/evidence/audit-20261223/B-03-cleanup.txt`、`B-03-test-upload-types.txt` | 否（B-04 另行修复） |
| B-04 | 旧站/接口 | `/api/docs?status=pending` 在旧站返回 filtered=0，但 inventory/counts 同一状态为 39；状态筛选只在 `wiki.all_sources()` 里筛，未入库的待处理文档列不出来 | 8770：filtered 0 counts.pending 39；8765 新壳 filtered 39；`tests/test_index_reconciliation.py` FAIL | 一般 | 已关闭（自验） | lead｜2026-12-23 旧站 `/api/docs` 状态筛选合并 inventory 中未进向量库的路径（含 q 过滤），不改变 completed 等口径 | 修复后 8770 `/api/docs?status=pending` 与 counts/inventory 一致；`test_index_reconciliation.py` all passed | `docs/evidence/audit-20261223/B-04.txt` | 否（只加未入库路径，去重） |
| B-05 | 入库/夜间编译 | `load_state()` 用 `_ingested_rel()` 清失败名单导致「已向量入库但没编成图谱」的 12 篇失败记录每轮被清除，attempts 永远=1；night_run 常驻循环每 ~20s 重试 12 篇并失败，`logs/night.log` 已 758 次 PRUNE/编译，doctor 报夜间编译 228 分钟无成功、图谱新鲜度 3.8h | `data/night_state.json` attempts 全 1；`grep -c PRUNE logs/night.log`=758；`doctor.py` 2 项警告 | 一般 | 待处理 | | | | |
| B-06 | 测试/时间依赖 | `tests/test_t42_stability.py` 用 `now-3600..now-1800` 造掉线窗口，跨午夜时无法让「最后一天」可用率 < 100，午夜后稳定失败 1 项 | `tests/test_t42_stability.py:1399`；单独运行 289 通过/1 失败 | 轻微 | 待处理 | | | | |
| B-07 | 测试/发版边界 | `tests/test_t39.py` 断言 `dist/*.fpk` 存在并跑安装生命周期；按用户口径不负责 FPK，测试未跳过，稳定 2 项失败 | 单独运行 12 通过/2 失败；旧台账已有说明 | 轻微 | 待处理 | | | | |
| B-08 | UI 巡检 | `tools/ui/theme_check.py` 仍按 1.5.2 之前的浅色/暖金选中态断言：`选中项悬停仍保持选中` 期望 rgb(50,91,127)、`390 侧栏抽屉无深色残留` 把当前页深色选中当残留；2 项失败 | `/tmp/audit16-theme.log` 2 FAIL | 轻微 | 待处理 | | | | |
| B-09 | 文档链接 | `docs/README.md` 第 58 行指向不存在的 `开源-发布清单.md`、`开源-Gitee仓库.md`（docs 下无这两个文件） | 链接检查 68 条中 2 条 missing | 轻微 | 待处理 | | | | |
| B-10 | WPS/同步 | `_scan_remote` 中目录 `_list_all` 的普通/限流/重复 token 错误被记为 `unreadable-folder` 后 continue，shortcuts 在 `_perform_sync` 完全未使用；该目录旧条目被当成远端删除从 manifest 抹掉，`last_status=ok`，恢复后按新增重建并产生 `-<fid8>` 副本 | `wps_sync.py:854-867, 976, 1202-1208`；子审计静态复现 | 严重 | 待处理 | | | | |
| B-11 | WPS/同步 | 新建 entry 不含 target；失败/空正文分支写入 new_files 时覆盖旧条目的 target，下轮 `_initial_claimed` 把磁盘旧文件映射为 ""，`_target_rel` 冲突后追加 `-<fid8>`，旧文件成孤儿、知识库出现重复 | `wps_sync.py:1006-1015, 1136-1140, 1164-1184` | 严重 | 待处理 | | | | |
| B-12 | WPS/同步 | `_safe_name` 按字符截 `name[:180]`，中文 3 字节/字，超 Linux NAME_MAX=255；`_target_rel` stem[:150] 同样按字符；长中文名永远 OSError 并每小时重试 | `wps_sync.py:82-91, 111-125, 890-892` | 一般 | 待处理 | | | | |
| B-13 | 分类/回滚 | rollback 保存当前版到 `rollback-<ts>.json`，候选只 glob `v*.json`，且被恢复的 vN.json 被 unlink；第一次回滚后只剩 rollback-*，再次回滚必失败 | `classify.py:805, 828, 838-843` | 一般 | 待处理 | | | | |
| B-14 | 分类/并发 | `_run_job` 写 draft.json 不持 `self._lock`，与 rename/restore/save_draft_names 的锁内读改写竞争，可覆盖用户改名或整份新聚类 | `classify.py:260-266, 870-898, 960-969` | 一般 | 待处理 | | | | |
| B-15 | 分类/并发 | `apply()` 在锁外读取草稿，并发/双击两个请求都拿到旧草稿，第二个把当前版再写一份 versions/vN.json；之后 rollback 取到同版快照成空操作；前端 apply 无 pending 防重 | `classify.py:797-817, 638`；`settings-classify.js:221-227` | 一般 | 待处理 | | | | |
| B-16 | 分类/状态 | run() 先持久化 status=running；线程异常/进程退出不回收；state() 只把 running 布尔置为线程存活，不改 status；重启后前端 1.5s 无限轮询，界面卡在“正在分类” | `classify.py:138-144, 252-253`；`settings-classify.js:95-103, 153-157` | 一般 | 待处理 | | | | |
| B-17 | 分类/接口 | 4 个写接口 `get_json(silent=True) or {}` 后直接 `.get`，数组/字符串请求体 500；`/rename`、`/restore` 对 draft 用 bool()，字符串 "false" 当 True，与 WPS 严格布尔口径不一致 | `routes_classify.py:78,126,144,162` | 轻微 | 待处理 | | | | |
| B-18 | 分类/接口 | `save_draft_names` 循环逐条 rename 并各自落盘；后面的名字非法时前面已保存，接口返回 400 但磁盘已部分修改 | `classify.py:960-969` | 轻微 | 待处理 | | | | |
| B-19 | 分类/性能 | `_load_texts` 把 documents 表所有 chunk 的完整 text 读进 Python 再按 source join 后截 180 字；文档大时内存/耗时高 | `classify.py:301-319, 585-588` | 一般 | 待处理 | | | | |
| B-20 | 产品设置/安全 | `/api/product/*` 写接口（扩展上传/安装/启停/删除、渠道、模型、chat-agent、workflow、policy）经 LAN 网关无写守卫；settings-agent.js 的 api 也不带 X-KB-Shell；LAN 浏览器跨站可装任意 .lbpkg（执行代码）或改设置 | `settings/extensions_api.py:43-59,103-116`；`kb_gateway.py:114-121`；`settings-agent.js:18-26` | 严重 | 待处理 | | | | |
| B-21 | 新壳/上传 | kb-next Quart 全局 MAX_CONTENT_LENGTH=30MB，只放宽 artifacts 与扩展上传；新壳 `/api/fs/upload` 35MB+ 文件被 413/400 拦截，旧站/`kb_core` 单文件 1024MB，两入口不一致 | `api/http/controller/main.py:19,25-35,76,85-101`；`routes_docs.py:108-140`；`docupload.py:73-78` | 一般 | 待处理 | | | | |
| B-22 | LangBot/MCP | `/mcp` 的 MCP_EXPOSURES 无 knowledge.*，tools/list 119 工具不含知识库工具；server INSTRUCTIONS 仍宣称管理 knowledge bases | `api/mcp/declarative.py:47-157`；`api/mcp/server.py:31-36`；子审计实测 | 一般 | 待处理 | | | | |
| B-23 | LangBot/插件SDK | SDK 暴露向量/解析器/知识文件流 action（enums.py:83-93）且权限表/默认授予含 knowledge.vector/parser，但 handler 只注册 6 个知识 action、CAPABILITY_ACTIONS 无映射；插件调用恒 permission_denied，Parser/KnowledgeEngine 组件可过准入但运行失败 | `plugin/handler.py:2266-2348`；`plugin_capabilities.py:25-27,47-49,77-79,109-114`；`extensions.py:67-72` | 一般 | 待处理 | | | | |
| B-24 | LangBot/渠道 | 保存设置时 webhook_prefix 按 PRODUCT_PORT 重算为 http://127.0.0.1:8765；生产 config.yaml 也是该值；页面显示 127.0.0.1 回调，Slack OAuth redirect_url 同源；LAN/外部平台无法回调 | `settings/generator.py:122-126`；`product/channels.py:934-943,974-990,1361-1366`；`data/product/config.yaml:9` | 一般 | 待处理 | | | | |
| B-25 | LangBot/鉴权 | 生产 `/api/v1`、`/mcp` 无可用 API key：未设 API__GLOBAL_API_KEY，global_api_key 为空，api_keys=0，设置页无密钥管理入口；只能取 recovery_key 重置隐藏 owner 密码后登录建 key | `deploy/systemd/kb-next.service:22-27`；`data/product/config.yaml:6`；`api/mcp/mount.py:88-97`；子审计查生产 DB | 轻微 | 待处理 | | | | |
| B-26 | 插件许可 | SPDX 准入只做正则，任意字符串都被视为有效（`NOT-A-REAL-LICENSE`、`Foo` 通过）；与 `EXTENSION-LICENSE-POLICY.md` 要求不一致 | `product/extensions.py:82,103-107`；子审计函数复现 | 轻微 | 待处理 | | | | |
| B-27 | 渠道/展示 | `channels.py:854` 展示只读 `allowlist.get(platform)`，不回退别名；旧键白名单门禁放行但页面显示 0 条 | `product/channels.py:854` 对照 `channels.py:473-488` | 轻微 | 待处理 | | | | |
| B-28 | 测试隔离 | `kb-next/tests/conftest.py` 固定 KB_* 与 RAG_*，但未固定 `LANGBOT_DATA_ROOT`；若外部 shell 带入生产值，少数 load_settings 未显式覆盖的用例可能写到生产 LangBot 数据根（潜在，未证实实际发生） | `kb-next/tests/conftest.py`；子审计观察 | 轻微 | 待处理 | | | | |
| B-29 | 旧站/对话记录 | **用户 2026-12-23 01:43 反馈**：手机上点左侧「对话记录」菜单报错、打不开 | 本机在 LAN 8765、飞牛应用入口 5666、390×844 真触控三路复测均能打开且无控制台错误；用户端具体报错文本未取得。原实现 `loadConvPage` 的 catch 只显示「加载失败」且无重试，`openConvDay` 并发时无请求序号保护；在接口瞬时失败/并发切换来源时页面会停在失败态。 | 一般 | 修复中（自验） | lead｜2026-12-23：`loadConvPage` 加自动重试一次+重试按钮+请求序号；`openConvDay` 加请求序号（旧响应不覆盖新日期）；失败显示错误原因+重试按钮 | 待验证：模拟第一次接口失败，自动重试后恢复；正常打开/换日/切来源回归；用户端待复测 | | |
