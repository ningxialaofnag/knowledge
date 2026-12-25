# W-20 / S-521 证据说明：模型自检严重度契约化、强制遗漏阻断、未知 fail-closed

范围：仅 **W-20 / S-521**。未改其他审计项、NAS、生产服务、配置、版本或发布；未推送；未真实调用模型。

- 开工 HEAD：`d2f00cff`（W-19 / S-520，`sync-055`），工作区干净。
- 根因：`audit._llm_rows` 与产品 `_model_audit_rows` 都把每条模型行固定写 `严重程度='中'`；`agents._det_items` 只有高风险才进 `det-high` fail，模型发现的强制遗漏被降为中后绕过终审硬门禁。

## 修法

- `audit.AUDIT_SYS`：输出契约增加 `"严重程度"`（高/中/低，兼容 blocker|high|medium|low）与 `"类型"`（强制遗漏/越权表述/其他）；明确违反禁止或遗漏“应/须/不得/不低于/不超过”等强制要求必须为高/强制遗漏，只有措辞或一般建议可中/低。
- 新增 `_normalize_model_severity`：
  - 中文/英文/常见等级别名归一：高/高风险/high/blocker/critical/P0/严重 → 高；中/medium/moderate/P1 → 中；低/low/minor/P2/P3 → 低；混合等级取更严，无法识别或缺失 → 高（fail-closed）。
- 新增 `_is_forced_omission`：识别 `类型=强制遗漏/ mandatory`、`强制性/强制=True`，或`不符合点`含未写/漏写/缺失/未覆盖等且有 `规范原文/不符合点` 的强制/必须/应当/应/须/不得/不低于/不超过等规范语气；命中即强制升为高。
- 新增 `_model_row`：统一模型项→核查行；核心 `_llm_rows` 与产品 `_model_audit_rows` 共用，两个入口都不再硬编码中。强制遗漏即使模型写“中”仍标准化为高，进入 `agents._det_items` 的 `det-high` fail，A8/门禁不会被绕过；合法中/低非强制项保留原级，只记录/评分，不误杀。
- 未改 `_json_array`/解析（仍属 W-26），未改现有 W-13 闭环门禁、角色/公式、模型调用次数。

## 先红后绿

- `test-red.txt`：隔离旧 HEAD 工作树运行新测试 → **18 failed**，exit 1；严重度别名/未知、强制遗漏阻断、合法中低、核心/产品模型行全部先红。
- `targeted-green.txt`：`tests/kb_core/test_model_audit_severity.py tests/product/test_writing_model_audit_severity.py` → **18 passed**，exit 0。
- `writing-regression.txt`：`tests/product/test_writing*.py tests/product/test_core_writing_packages.py` → **309 passed, 14 warnings**，exit 0。
- `ruff.txt`：变更的 2 个 Python 源文件 + 2 个测试文件 → **All checks passed!**，exit 0。
- `full-check.txt`：`UV_NO_SYNC=1 bash kb-next/scripts/check.sh` → **1348 passed + 145 passed**，compileall/ruff/no_flask/no_cloud 全过，**exit 0**（上一项 1347+128，本项新增 18 个用例即 1348+145）。

## 行为边界

- 严重度缺失/未知一律按高风险 fail-closed：可能把老模型的未声明严重度问题升级，宁可人工复核，不放过强制遗漏；当模型合法返回高中低时按契约保留（强制遗漏仍升级为高）。
- 强制遗漏识别是确定性关键词/类型启发式；极端隐晦表述或模型完全漏掉某条强制要求仍由 A5/A6 审校与人工复核兜底，本步不声称模型自检召回率。
- 未改 W-26 严格 JSON 根对象/回显噪声解析、W-13 改稿闭环、W-21 章节、W-24 占比、W-18/19 既有规则。
- 计划外发现：无。

## 工作区核对

改动仅 `kb-next/src/kb_core/writing/audit.py`、`kb-next/src/langbot/pkg/product/writing.py` 及 2 个新测试文件、本证据目录；`git diff --check` 通过；隔离 worktree 已清理。按任务清单更新台账、HANDOFF 与检查清单后单条提交。
