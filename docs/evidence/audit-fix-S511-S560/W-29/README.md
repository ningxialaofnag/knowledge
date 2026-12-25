# W-29 / S-538 证据说明：写后 rewrite 到审校/修订/润色不得把请求句当原稿

范围：仅 **W-29 / S-538**。未改其他审计项、NAS、生产服务、配置、版本或发布；未推送；未真实调用模型。

- 开工 HEAD：`35d0a1b4`（W-28 / S-537，`sync-055`），工作区干净。
- 根因：`decide_switch` 在 rewrite 时把 `base_draft=''`；`confirm` 对 `task != write` 且 base_draft 空一律 `extract_pasted_draft(state.original_text)`。写后切到 review/revise/polish 且按新包重写时，`original_text` 仍是首条写作请求（如“写一份关于冬季培训的通知”），没有“原稿如下”标记时 `extract_pasted_draft` 原样返回请求句，A4/A7/A5/A6 拿到错误原稿。

## 修法

- `decide_switch`：在确认 `new_task` 后，若 `clean_action == 'rewrite'` 且 `new_task != 'write'`，直接抛 `ProductWritingPrepError`：
  “按新包重写为审校/修订/润色需要先提供新的原稿；当前没有新原稿，不能把旧写作请求句当作原文；请提供原稿，或选择‘保留已写继续’使用旧稿正文”。
  - 此时不持久化任何状态：旧版本、当前状态、`switch_pending` 原样保留，用户可改选 keep/cancel 或带新原稿重新发起；不把旧正文偷偷塞给 rewrite。
  - rewrite 到 `write`（新写一版）仍允许（不需要旧稿）。
- `confirm` 防御旧已落盘 rewrite 状态：`task != write`、base_draft 空且 `switch_action == 'rewrite'` 时同样抛错，绝不回退 `original_text`；状态保持 awaiting_confirm，不进入 writing。
- keep 路径不变：`decide_switch(keep)` 从 `_body_for_version` 取真实旧稿正文放入 `base_draft`；confirm 直接用该正文，不取首条请求。直接贴稿（带“原稿如下”/已有 base_draft）及既有预确认切任务测试保持。
- 未新增换包页上传新原稿的 UI/字段——本步按审计允许的“明确拒绝/要求提供”处理；用户提供新原稿应从新任务发起（或后续独立需求）。

## 先红后绿

- `test-red.txt`：隔离旧 HEAD 工作树运行 3 个新用例 → **2 failed, 1 passed**，exit 1；rewrite→review 未拒绝且把请求句当原稿、旧 rewrite 状态 confirm 同上两项先红；keep 用旧稿正文的回归旧代码已通过（保留守护）。
- `targeted-green.txt`：上述 3 个用例 → **3 passed**，exit 0；`test_writing_switch.py` 全套 **14 passed**。
- `writing-regression.txt`：`tests/product/test_writing*.py tests/product/test_core_writing_packages.py` → **337 passed, 14 warnings**，exit 0。
- `ruff.txt`：`ruff check src/langbot/pkg/product/writing_prep.py tests/product/test_writing_switch.py` → **All checks passed!**，exit 0。
- `full-check.txt`：`UV_NO_SYNC=1 bash kb-next/scripts/check.sh` → **1377 passed + 162 passed**，compileall/ruff/no_flask/no_cloud 全过，**exit 0**（上一项 1374+162，本项新增 3 个用例即 1377+162）。

## 行为边界

- 写后 rewrite 到 review/revise/polish：拒绝，旧 `switch_pending` 保留，状态不变；旧正文仅 keep 路径可作 base_draft。用户需提供新原稿（重新发起）或改选 keep。
- 写后 rewrite 到 write（重新起草）仍允许，`base_draft=''` 正确；直接贴稿修改/审校/润色与预确认切换任务的旧路径未改（既有测试通过）。
- 未新增 UI 上传原稿控件、未改路由/任务包/归档/门禁，未改 W-28 pipeline、W-27 skills 等。
- 计划外发现：无。

## 工作区核对

改动仅 `kb-next/src/langbot/pkg/product/writing_prep.py`、`kb-next/tests/product/test_writing_switch.py` 与本证据目录；`git diff --check` 通过；隔离 worktree 已清理。按任务清单更新台账、HANDOFF 与检查清单后单条提交。
