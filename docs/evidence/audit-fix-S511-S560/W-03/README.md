# W-03 / S-543：安装 URL 落库、审计、响应统一脱敏

- 结论：**已修**（先红后绿；主代理复核定向 72 passed、ruff clean、全量 1200+103 passed、CHECK_RC=0；未改服务/NAS/配置/版本/发布）。
- 改动：
  - `kb-next/src/langbot/pkg/product/skill_meta.py`
  - `kb-next/src/langbot/pkg/product/skill_install.py`
  - `kb-next/tests/product/test_skill_install.py`
  - `kb-next/tests/product/test_skill_auto_install.py`

## 现象与根因

- 旧 `SkillInstaller._audit_url` 已经能去掉 query/fragment，但主安装链路 `install_url` / `auto_install_url` / `preview_transform_url` 把 `original_url` 原样传给 `_install_analysis` 和 `_save_transform`。
- `_install_analysis` 将原 URL 写入 `sync_skill`（`kbx_skill_install.source_url`、`kbx_skill_version.source_url`、`kbx_audit_log.detail.source_url`）、本地自用确认审计、验收审计，并在响应 `skill.source_url` / `skill.final_url` 返回；自动安装的改造预览还会把带 query/fragment 的 `source_url` 写进 manifest 和审计，`install_transform` 再从 manifest 原样读回。
- `_audit_url` 对无 scheme/host 的非法输入回退为 `text[:200]`，仍会把 `?token=...` / `#...` 带进拒绝审计；fallback 也没有去除无 scheme 的 userinfo。

## 修法

1. **单一脱敏 helper**：在 `skill_meta.py` 新增 `sanitize_source_url`：合法 URL 仅保留 `scheme://host[:port]path`，去掉 userinfo、query、fragment；IPv6 host 加括号；空路径沿用原 `_audit_url` 口径（不额外补 `/`，原有 `/` 保留）；非法/相对 URL 的 fallback 也先去掉 `#...`、`?...` 和 `userinfo@`，再截断 200 字符。`SkillInstaller._audit_url` 改为直接委托该 helper，避免多套口径。
2. **响应与落库统一边界**：
   - `_install_analysis` 入口计算 `safe_original_url`、`safe_final_url`，统一用于 `sync_installed_skill_metadata`、`skill.license.local_use_confirmed` 审计、`_record_acceptance` 以及响应 `skill.source_url` / `skill.final_url`（重定向后的 `final_url` 同样脱敏）。
   - `sync_installed_skill_metadata` 在调用 `store.sync_skill` 前再脱敏一次；`_save_transform` 的 manifest `source_url` 与 `skill.transform.preview` 审计改为脱敏值；`_install_transform_impl` 读取 manifest 时脱敏后再交给 `_install_analysis`（兼容修复前已存在的旧 manifest）。
   - `_record_rejection` / `_record_branch` 继续使用统一的 `_audit_url`，非法 URL 的拒绝审计也已覆盖。
3. **存储与审计层兜底**：`SkillMetaStore._install_desired` 对最终 `source_url` 脱敏，确保 `kbx_skill_install.source_url`、`kbx_skill_version.source_url` 及 `sync_skill` 的审计详情干净；`SkillMetaStore._audit` 对顶层 `detail.source_url` 再脱敏。未改数据库 schema，未改迁移/旧数据。
4. **功能不回归**：`_download` 与重定向请求继续使用原始 URL（含正确 query/fragment 处理），仅落库/审计/响应脱敏；上传通道 `source_url=''` 的既有行为未变；W-01 的 DNS 固定与 W-02 的上传共享校验未改。

## 先红 → 后绿

- 先红（旧实现 + 新增回归，`test-red.txt`）：**6 failed, 50 passed**：
  - `test_install_url_redacts_query_and_fragment_from_storage_audit_and_response`：响应 `skill.source_url` 仍带 `?token=...`。
  - `test_install_url_redirect_final_url_is_redacted_but_requests_keep_query`：响应仍带原始 query。
  - `test_audit_url_strips_userinfo_query_fragment_and_keeps_path_shape`：无 scheme fallback 仍带 `?token=...#frag`。
  - `test_rejected_install_url_audit_does_not_leak_query_fragment_or_userinfo`：拒绝审计 `source_url` 仍带 query/fragment。
  - `test_transform_preview_and_install_redact_url_query_and_fragment`：manifest `source_url` 仍带 query。
  - `test_direct_transform_preview_redacts_url_query_and_fragment`：直接预览 manifest 仍带 query。
- 修复后新增/覆盖的回归（共 7 条新测试）：
  - 带 token/query/fragment 的成功安装：实际下载请求的 query 完整保留（含重定向每一跳），同时响应、`kbx_skill_install`、`kbx_skill_version`、`kbx_audit_log` 直查均只出现 `https://example.com/skill.zip`；
  - 重定向最终 URL 脱敏、拒绝路径（含无 scheme/userinfo）不泄漏；
  - 自动安装关闭分支、自动改造预览、`preview_transform_url` 直接预览、`install_transform` 落库/审计/响应均不含敏感 query/fragment；
  - 空路径与 `/` 保留口径、userinfo 处理；上传无 URL 既有断言（`install['source_url'] == ''`）保留。
- 定向（`targeted-green.txt`）：
  `cd kb-next && UV_NO_SYNC=1 .venv/bin/python -m pytest tests/product/test_skill_install.py tests/product/test_skill_auto_install.py tests/product/test_skill_route_install_chain.py tests/product/test_skill_naming.py tests/product/test_skill_management.py -q`
  → **72 passed, 10 warnings in 5.37s**（`PYTEST_RC=0`）。
- Lint（`ruff.txt`）：
  `cd kb-next && .venv/bin/ruff check src/langbot/pkg/product/skill_install.py src/langbot/pkg/product/skill_meta.py tests/product/test_skill_install.py tests/product/test_skill_auto_install.py`
  → **All checks passed!**
- 全量（`full-check.txt`）：
  `cd /Users/kevin/知识中枢 && UV_NO_SYNC=1 bash kb-next/scripts/check.sh`
  → **1200 passed + 103 passed，CHECK_RC=0**（W-02 后基线 1193+103，本次新增 7 条）。

## 边界与未决

- 未真实访问外部网络（回归使用内存 `MockTransport` + DNS patch）；未写生产数据；测试均使用临时根目录与临时 SQLite。
- 未执行 `git commit/push`；未改 `docs/HANDOFF.md`、`docs/ISSUES.md`、`docs/修复任务清单-审计S511-S560.md`，待主代理复核后统一更新。
- 未改 W-01 / W-02 已提交行为；未改服务、端口、进程、NAS、配置、版本或发布；未开始 W-04。
- **遗留风险**：本次按最小修复只保证新写入与新响应脱敏，未迁移修复前已存在于 `kbx_skill_version` / `kbx_audit_log` / 旧 manifest 中的历史原始 URL；旧 manifest 在 `install_transform` 读取时会被脱敏，但旧数据库行本身需另行评估是否要做数据清理迁移（不在 W-03 批准范围）。
