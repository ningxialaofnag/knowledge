# W-24 / S-530 证据说明：无依据句占比统一句/句，终审使用真实 ungrounded

范围：仅 **W-24 / S-530**。未改其他审计项、NAS、生产服务、配置、版本或发布；未推送；未真实调用模型。

- 开工 HEAD：`40b8cac8`（W-23 / S-529，`sync-055`），工作区干净。
- 根因：`workflows.draft_gate` 的 `ratio = unsupported / max(len(去空白正文字符数),1)`，把“未依据句数”除以“字数”，400 字 5 句仅为1%，35% 阈值基本不触发；`agents._det_items` 调 `draft_gate(text, preset, 0)` 固定传0，终审即使 audit 有 ungrounded 也显示0。

## 修法

- `workflows`：
  - 新增 `_SENT_SPLIT` 与 `_sentence_count(text)`：按 `。！？` 句末标点切句、按行分段，非空句计数、至少1；与 `mark_unsupported` 的句子切分口径一致。
  - `draft_gate` 把 `unsupported` 规整为非负整数，`ratio = min(1.0, unsupported_count / _sentence_count(text))`；阈值仍取 `preset.max_marked_ratio` 默认0.35；仍为 `blocking=False` 的 warn，不把“标记多”误当硬失败。
- `agents._det_items`：
  - 先读 `audit['ungrounded']`；旧 audit 没该字段时回退统计 `rows` 中 `无依据` 行数；规整为整数后传给 `W.draft_gate`。
  - 终审确定性项 `det-grounded` 名称里的“实际 XX%”现在反映真实 audit 未依据占比；`det-high` 等原有逻辑不变。
- 未改 `mark_unsupported`、审核阈值、工作流节点或提示词。

## 先红后绿

- `test-red.txt`：隔离旧 HEAD 工作树运行新测试 → **2 failed**，exit 1；4句有2句无依据在旧口径仅约8%不告警、`_det_items` 传0不显示真实50%两项先红。
- `targeted-green.txt`：`tests/kb_core/test_grounded_ratio.py tests/kb_core/test_writing_core.py` → **9 passed**，exit 0。
- `writing-regression.txt`：`tests/product/test_writing*.py tests/product/test_core_writing_packages.py` → **311 passed, 14 warnings**，exit 0。
- `ruff.txt`：`ruff check src/kb_core/writing/workflows.py src/kb_core/writing/agents.py tests/kb_core/test_grounded_ratio.py` → **All checks passed!**，exit 0。
- `full-check.txt`：`UV_NO_SYNC=1 bash kb-next/scripts/check.sh` → **1350 passed + 156 passed**，compileall/ruff/no_flask/no_cloud 全过，**exit 0**（上一项 1350+154，本项新增 2 个用例即 1350+156）。

## 行为边界

- 量纲固定为“未依据句数 / 句数”；不按字符计，不改变 `mark_unsupported` 产出。句数按句末标点与换行切分，至少1；标题/无标点短行也可能计为1句，分母略保守，不会无故放大到误硬阻断。
- 35% 阈值仍是非阻断 warn；超过时 `gate['warns']` 出现“素材支撑不足”，`pass` 不被该 warn 单独改为 false；改硬阻断需另行批准，不在本步。
- `_det_items` 未提供 `audit.ungrounded` 时兼容旧 audit 的 rows 统计，不把缺失当0强行放过。
- 未改 W-18 依据词、W-20 模型严重度、W-21 章节、W-23 检索异常。计划外发现：无。

## 工作区核对

改动仅 `kb-next/src/kb_core/writing/workflows.py`、`agents.py`、新增 `kb-next/tests/kb_core/test_grounded_ratio.py` 与本证据目录；`git diff --check` 通过；隔离 worktree 已清理。按任务清单更新台账、HANDOFF 与检查清单后单条提交。
