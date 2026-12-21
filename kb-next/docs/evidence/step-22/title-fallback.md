# 22A 标题/文件名结构兜底（S-415，已修）

- 时间：2026-12-21 08:18
- 用户指令：2026-12-21 07:51 回复“继续”，按上一轮建议先修 0.0.111 出包阻断的 S-415；第二轮其余 22B/22C/22D/22F 继续暂停。
- 代码提交：`cbcbfa0`（22A）；测试夹具提交：`4d1a51c`（S-417）。
- 范围：`kb-next` 写作打包、产品层和 A4 提示词；旧站、微信渠道、进程、端口、镜像未动；版本仍为 **0.0.111**。

## 修法

- 标题优先级：已确认方案 `prep.plan.title` > 正文首个正式标题 > 任务原话兜底。
- `pack._title_of` 把“发给/发至/发送给/报给/报送/抄送”等作为要求从句，不再拼入标题；去掉“以…名义”引子。
- `pack._settle_title` 清除正文开头的任务原话、发文字号占位（如 `〔2026〕 号`）和重复标题；正式标题由 `doc_write` 在版心首行统一排一次。
- `pack._safe` 过滤全角冒号等非法文件名字符；`pack._output_path` 从工具中文摘要取产物路径时允许文件名含全角冒号。
- 产品层 `_pack_pass` 把 `case.prep` 传入 `legacy_pack.pack`；`prepare_case` 的预览标题也优先使用方案标题。
- `builtin/prompts/draft.md` 第 11 条要求 A4 正文第一行写方案正式标题；`builtin/workflows/writing.json` 已同步。

## 确定性回归

- `pytest tests/kb_core/test_writing_gongwen_pack.py -q`：**8 passed**。新增用例覆盖：方案标题优先、无方案时取正文标题并清任务原话/文号、S-415“发给”要求从句、全角冒号文件名安全化、`_docx` 读取含全角冒号的路径。
- 写作定向回归（`test_writing_gongwen_pack.py`、`test_writing_core.py`、`test_writing.py`、`test_writing_prep.py`）：**35 passed**。
- 全量等价回归（0.0.111 干净运行环境，pytest-asyncio 临时加载）：`compileall`、`ruff`、`check_no_flask`、`check_no_cloud` 通过；`tests/product tests/native_agent` **763 passed**；`tests/kb_core tests/legacy` **62 passed**，EXIT=0。
  - 说明：`./scripts/check.sh` 的 `uv sync` 在当前环境无法从 PyPI 解析 `setuptools>=68`/`wheel`，因此未直接跑完；以上是用同一锁文件依赖的 0.0.111 干净 venv，逐条执行脚本内相同命令的结果。日志保留在 `/tmp/kb-full-check-cleanvenv.log`。

## 真实失败案卷复验

- **S-415 案卷** `661ce0c5983b4248a9002f30ea542dec`（原状态 final_passed、打包失败）：方案标题 `关于举办2026年冬季安全生产培训的通知`；修复后 `record['title']` 与 DOCX 文件名均为该标题，正文首段为标题、第二段为 `各生产单位：`，`format_audit.pass=True`，正文无任务原话和 `〔2026〕` 文号占位。
- **S-412 旧案卷** `33c954fec48e468d85d5b60cf13cfe65`：方案标题 `华东公司关于举办2026年冬季安全生产培训的通知`；修复后标题和文件名一致，首段为标题，`format_audit.pass=True`，正文无“以华东公司名义…”任务原话和 `〔2026〕 号` 占位。

## 边界

- 安装包（FPK/macOS/DMG）由发布环节负责，本 agent 不制作；真实模型 3–5 稿质量验收未做；22B/22C/22D/22F 继续暂停。
- 未重启生产、未推 Gitee/GitHub 镜像。

## S-417：发布树缺少验收样张

- 现象：在 `rag-stack/kb-next` 发布树运行 `test_writing_gongwen_pack.py` 时，`test_format_audit_catches_the_accepted_sample_defects` 报“未找到可检查的 Word 文件”。
- 根因：测试依赖的 `docs/evidence/step-19/user-acceptance/notice/关于2026年冬季安全生产培训的通知_定稿.docx` 在原工作区存在，但 `.gitignore` 含 `*.docx`，subtree 合并时未纳入版本库。
- 修法：从原仓库原样补入并强制纳入版本库（sha256 `233859c14cf6bc20f6106a45c30846a362e6f528fea9f4cc17c5305b00b35657`）。
- 证据：`pytest tests/kb_core/test_writing_gongwen_pack.py -q` **8 passed**。
