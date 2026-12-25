# W-33 / S-542 证据说明：仅有 LICENSE 文件的包许可识别/记录并落库展示

范围：仅 **W-33 / S-542**。未改其他审计项、NAS、生产服务、配置、版本或发布；未推送；未真实调用模型。

- 开工 HEAD：`2bd44538`（W-32 / S-541，`sync-055`），工作区干净。
- 根因：`_validate_package_meta` 在无 frontmatter license 但 `license_files` 非空时只设 `license_declared=True`，`license_name` 保持空；`_install_analysis` 响应/manifest/sync 都用 `analysis['license']`，导致只有 LICENSE 的合法包许可字段为空，落库/展示无许可。

## 修法

- `skill_install._analyze_archive` 为每个 `LICENSE*` 文件解码文本（UTF-8，失败 latin-1，最多 256 KiB）传入 `_validate_package_meta(..., license_texts=...)`。
- `_validate_package_meta`：frontmatter 有 license 时保持原样和 `license_source='frontmatter'`；否则有 LICENSE 文件时调用 `_detect_license_from_texts`：
  - 可识别则用 SPDX（含 MIT/Apache-2.0/BSD-3-Clause/BSD-2-Clause/GPL-3.0-only/GPL-2.0-only/LGPL-3.0-only/MPL-2.0/ISC/Unlicense/CC0-1.0/CC-BY-4.0），`license_source='license_file_spdx'`。
  - 无法识别则 `license='包内 LICENSE（未识别 SPDX）'`、`license_source='license_file_unrecognized'`，仍 `license_declared=True`；不伪造 SPDX 标识。
- `_install_analysis` 安装响应新增透出 `skill.license_source`；原 sync/install 元数据走 `analysis['license']`，因此 `kbx_skill_install` 等落库许可非空；UI/API 同一响应显示该值。无 LICENSE 且无 frontmatter 仍走 `license_missing` 拒绝/本地自用确认原逻辑，不改变。
- 未新增依赖；未改外部 URL 安全、frontmatter 无效许可规则、本地自用不补许可行为；未改 W-34 excludes 等后续项。

## 先红后绿

- `test-red.txt`：隔离旧 HEAD 工作树运行更新后的两个许可文件用例 → **2 failed, 42 deselected**，exit 1；MIT LICENSE 包仍返回空许可、无法识别 LICENSE 包仍空许可为先红。
- `targeted-green.txt`：`test_skill_install.py -k license` → **3 passed**（MIT 文件、无法识别回退、缺许可拒绝路径），exit 0。
- `skill-regression.txt`：`tests/product/test_skill_install.py tests/product/test_skill_auto_install.py` → **57 passed, 10 warnings**，exit 0。
- `ruff.txt`：`ruff check src/langbot/pkg/product/skill_install.py tests/product/test_skill_install.py` → **All checks passed!**，exit 0。
- `full-check.txt`：`UV_NO_SYNC=1 bash kb-next/scripts/check.sh` → **1382 passed + 168 passed**，compileall/ruff/no_flask/no_cloud 全过，**exit 0**（上一项 1381+168，本项新增 1 个用例即 1382+168）。

## 行为边界

- 仅 LICENSE 文件：MIT 文本识别为 `MIT`（响应与 meta.get_install 落库均断言），未知自定义许可文本记录 `包内 LICENSE（未识别 SPDX）` 且 `license_declared=True`、`license_source=license_file_unrecognized`；不补写文件、不改原包。
- 无 LICENSE/frontmatter 包仍拒绝/需确认本地自用，原测试通过；frontmatter license 路径不变；响应与 catalog/安装记录一致。
- 未改 W-02 信任校验、W-33 之外的许可相关流程、其他审计项；未动服务/NAS/配置/版本/发布。
- 计划外发现：无新增待修。

## 工作区核对

改动仅 `kb-next/src/langbot/pkg/product/skill_install.py`、`kb-next/tests/product/test_skill_install.py` 与本证据目录；`git diff --check` 通过；隔离 worktree 已清理。按任务清单更新台账、HANDOFF 与检查清单后单条提交。
