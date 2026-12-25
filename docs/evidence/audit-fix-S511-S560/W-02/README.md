# W-02 / S-527：旧 zip 上传统一安全校验并补全安装元数据

- 结论：**已修**（先红后绿；主代理复核定向 65 passed、全量 1193+103 passed、ruff clean；未改服务/NAS/配置/发布）。
- 改动：
  - `kb-next/src/langbot/pkg/product/extensions.py`
  - `kb-next/src/langbot/pkg/product/skill_install.py`
  - `kb-next/tests/product/test_skill_install.py`

## 现象与根因

- 旧 `ExtensionCenter.install_skill_zip(prepared=False)` 只做 `.zip`、解包和许可/名称检查，直接 `repository.import_skill_zip`，没有经过 URL 通道的 `analyze_skill_package`：脚本、疑似凭据、符号链接、嵌入压缩包、正文/条目预算与完整元数据规则都可绕过。
- 上传成功后从未写 `kbx_skill_*`：`skill_meta.get_meta/get_install` 无记录，设置页改名/启停走 `SkillNamingService` 时因 `install is None` 报 `skill_not_found`。
- `repository.import_skill_zip` 的返回可能是 dict，也可能是 database 后端的 list；旧代码直接 `dict(...)` / `.get('revision')`，list 形态会失败或丢字段。

## 修法

1. **上传共用同一校验**：`install_skill_zip` 的 `prepared=False` 路径先调用 `analyze_skill_package(file_bytes, content_type='application/zip', filename=filename)`，覆盖路径越界/绝对路径/空段、符号链接、条目数、单文件/解压总量、压缩比、正文 100k 预算、脚本后缀与可执行位/`#!`、凭据扫描、嵌入压缩包、许可与必需的 name/description 等规则；通过后再走原有 `_prepare_skill_zip` 重写 `source=user` 与许可处理（许可/脚本语义不变）。保留 `.zip` 文件名限制与 `extension_skill_invalid` / `extension_license_missing` / `extension_archive_invalid` 等既有 `ExtensionError` 语义；新规则保留 `script_requires_confirm` / `credential_detected` 语义码。
2. **共用元数据同步 helper**：从 URL 的 `_install_analysis` 抽出 `sync_installed_skill_metadata`，上传统一写入 `SkillMetaStore.sync_skill`（meta/install/alias/version/audit），并使用相同 `get_installer(...)._meta_store_for(context)` 仓库口径；上传写入 `action=skill.install.upload`、`origin=install_zip`、`source_kind=upload`、`source=user`，URL 仍写 `skill.install.url`/`install_url`/`url`/`external`，输出字段不变。上传元数据写入失败时回滚已发布技能，不伪报成功。
3. **返回形态兼容**：`published_skill_record` 统一兼容 dict/list（及含 `skill`/`published` 的包装），URL 与上传都先归一为 dict 再取 `revision`/`metadata`；URL 响应字段未增删。
4. **`prepared=True` 保持原行为**：URL 经过分析后在中心内部发布，不重复 `analyze_skill_package`，也不额外写上传元数据（由 `SkillInstaller` 自己同步 URL 元数据）。

## 先红 → 后绿

- 先红（旧实现，新增回归）：`test-red.txt`，**3 failed**：
  - 上传合法 zip 后 `meta.get_meta('ext-demo')` 为 `None`（无元数据，改名/启停不可用）；
  - 上传含脚本/凭据/越界/无 description 等包未按共享规则拒绝（`DID NOT RAISE ExtensionError`）；
  - `published_skill_record` 尚未实现（`ImportError`）。
- 修复后补充的边界回归：符号链接、正文超预算、缺许可、`.txt` 文件拒绝、`prepared=True` 不重复分析与不写上传元数据、list 返回形态下 URL 与上传均可用。
- 定向：
  `cd kb-next && UV_NO_SYNC=1 .venv/bin/python -m pytest tests/product/test_skill_install.py tests/product/test_skill_auto_install.py tests/product/test_skill_route_install_chain.py tests/product/test_skill_naming.py tests/product/test_skill_management.py -q`
  → **65 passed**（`targeted-green.txt`；其中 `test_skill_install.py` 单独 39 passed）。
- Lint：`ruff check src/langbot/pkg/product/extensions.py src/langbot/pkg/product/skill_install.py tests/product/test_skill_install.py` → **All checks passed!**（`ruff.txt`）。
- 全量：`UV_NO_SYNC=1 bash kb-next/scripts/check.sh` → **1193 passed + 103 passed，CHECK_RC=0**（`full-check.txt`；W-01 后基线 1188+103，新增 5 条）。

## 边界与未决

- 未真实访问外部网络（URL 回归继续用内存 `MockTransport` + DNS patch）；未写生产数据（测试由 `tests/conftest.py` 指向临时根，`_service` 使用 `tmp_path` 的 meta 库）。
- 未改 W-01 DNS 修复、UI、服务/配置/端口、NAS；未 `git commit/push`；按主代理要求未改 `docs/修复任务清单-审计S511-S560.md`、`docs/ISSUES.md`、`docs/HANDOFF.md` 状态，待主代理复核。
- 未发现未决阻塞；兼容风险仅在极端返回形态（非 dict/list）会按空记录处理并在安装失败时回滚。
