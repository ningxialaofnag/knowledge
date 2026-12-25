# W-18 / S-519 证据说明：逐句依据检查、收窄引用剥离、自检重算未依据集合

范围：仅 **W-18 / S-519**。未改其他审计项、NAS、生产服务、配置、版本或发布；未推送；未真实调用模型（jieba 为本地分词依赖）。

- 开工 HEAD：`01fca350`（W-17 / S-524，`sync-055`），工作区干净。
- 根因：`mark_unsupported` 仅在数字/标准号或少数 `CLAIM_RE` 断言词命中时检查，普通编造陈述直接漏标；`REF_RE` 的 `/...` 过宽把 `A/BC架构承载1000台设备` 整段摘掉；产品 `selfcheck_case` 只调 `audit`（从已有 MARK 反推），不重新运行 `mark_unsupported`。

## 修法

- `draft.REF_RE`：URL 止于中文标点/括号；路径只匹配真正多段路径（需至少两个 `/` 段且斜杠前不是 ASCII 字母数字），`A/BC`、`安全/环保`、`GB/T` 不再当路径；保留正文 `1000` 等数字与 `A/BC架构`。日期/IP/文件名/arXiv 既有剥离保留。
- `draft.mark_unsupported`：
  - 新增本地实词级依据检查：jieba 实词去停用词/套话，核对素材+support_text 实词覆盖；覆盖 <60% 且有缺失实词时标 `【无检索依据，属于推演内容，需人工确认】`；不再只有 `CLAIM_RE` 才查，普通编造事实句可检出。
  - 标题/称谓/落款/无句末标点的短标题、无实词句、套话及“见有关事项/如下/特此通知”等公式句不误判为核心事实断言；极短指令（如“请按时参加。”）不标。
  - 先清掉旧 MARK 再重算，已删除或已改好的句子不会保留旧标记；`unsupported` 每条输出 `sentence`/`reason`/`kind`（number/standard/ungrounded），依据不足项另带 `coverage`、`missing_terms` 结构化疑点。
- `langbot.pkg.product.writing.selfcheck_case`：先对入参原文调用 `legacy_draft.mark_unsupported(text, case.materials, route.support_text)` 重算并回写 `text`，再跑 audit/model rows；`audit.ungrounded`、返回 `ungrounded`、case.draft.unsupported、case.audit 均本次重算结果，`draft_history` 也保存补标后的正文。route_result 保留 `support_text`，避免对话全量支撑原文丢失。
- `tests/product/test_writing.py` 的 `MATERIAL`：原夹具缺“各生产单位负责人带队参加”“名单报送安全环保部”“报名邮箱”三项，却断言 PASS_TEXT `ungrounded==0`；按新契约这三句确实是未落地事实，故补齐素材夹具（不改断言、不放宽阈值），使 PASS 夹具真实可支撑。

## 先红后绿

- `test-red.txt`：隔离旧 HEAD 工作树运行两个新测试文件 → **3 failed, 3 passed**，exit 1；普通编造句未标、`A/BC...1000` 被吞、自检不重算三项均先红。
- `targeted-green.txt`：`tests/kb_core/test_ungrounded_claims.py tests/product/test_writing_selfcheck_recomputes.py` → **6 passed**，exit 0。
- `writing-regression.txt`：`tests/product/test_writing*.py tests/product/test_core_writing_packages.py` → **308 passed, 14 warnings**，exit 0。
- `ruff.txt`：变更的 2 个 Python 源文件 + 3 个测试文件 → **All checks passed!**，exit 0。
- `full-check.txt`：`UV_NO_SYNC=1 bash kb-next/scripts/check.sh` → **1347 passed + 123 passed**，compileall/ruff/no_flask/no_cloud 全过，**exit 0**（上一项 1346+118，本项新增 6 个用例即 1347+123；另有既有测试夹具补齐不新增用例）。

## 行为边界

- 确定性依据判定是实词级代理，不等同于大模型语义蕴含：宁可多标交人工确认，不放过普通编造；改写/同义词可能导致保守多标，真正语义判断仍由 A5/A6/A8 与人工复核。
- 未改 W-19 多素材句数字核对、W-24 无依据占比量纲（当前门禁仍用旧统计口径），未改模型自检严重度和章节完整性。
- 未改数字/标准号/日期引用识别之外的正则规则；未新增外部依赖（jieba 已在项目依赖）。
- 既有产品测试夹具补齐 3 项实际被断言为已支撑的素材事实，未改测试断言或产品阈值。
- 计划外发现：无。

## 工作区核对

改动仅 `kb-next/src/kb_core/writing/draft.py`、`kb-next/src/langbot/pkg/product/writing.py`、`kb-next/tests/product/test_writing.py` 及 2 个新测试文件、本证据目录；`git diff --check` 通过；隔离 worktree 已清理。按任务清单更新台账、HANDOFF 与检查清单后单条提交。
