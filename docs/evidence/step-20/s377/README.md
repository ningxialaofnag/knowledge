# S-377 第一轮：公文版式、标题与流程自动校验

日期：2026-12-20；用户 18:12 指令“先继续做、把闭环做完；界面后面再详细商量”。

## 本轮修了什么

旧验收样张的缺陷（`docs/evidence/step-19/user-acceptance/notice/`）：

1. `pack` 对通知也调用 `doc_write(style='default')`，生成的是微软雅黑 11pt、1.5 倍行距，而仓库已有 `gongwen` 版式（仿宋_GB2312 三号、固定 28 磅、公文版心、2 号小标宋标题）没有被用上。
2. `_title_of(spec)` 只能从任务原话得到“关于2026年冬季安全生产培训的通知”，正文首行实际是“安全环保部关于2026年冬季安全生产培训的通知”；`doc_write` 又加一遍标题，结果标题缺发文机关、正文重复标题。
3. 主送机关和落款/成文日期作为普通正文段落出现，主送机关带首行缩进、落款没有右对齐。

修法：

- `pack` 按文种选择版式：通知、报告、请示、批复、函、意见、会议纪要、决定、公告等正式公文走 `gongwen`。
- 标题取正文首行的正式标题（机关 + 关于…… + 文种），并从正文移除重复标题行。
- 提取“标题后第一行主送机关”和文末“落款单位 + 成文日期”；`doc_write` 新增 `recipient` 参数，主送机关顶格、落款/成文日期右对齐；`gongwen` 标题改为 2 号小标宋、不加粗，一级标题按公文规则左对齐。
- 新增 `pending_md` 中的“公文版式自动校验”，逐项核对标题唯一、标题字体字号、正文仿宋三号、固定 28 磅、页边距、主送顶格、落款右对齐；结果写入 run JSON 的 `format_audit`。
- `tools/smoke_writing.py` 新增真实冒烟的 `docx_gongwen_style` / `docx_format_audit` / `docx_formal_title` 检查。

## 验证

| 项 | 结果 | 证据 |
|---|---|---|
| 新增单测 | 3 passed | `tests/kb_core/test_writing_gongwen_pack.py` |
| 定向 kb_core/legacy | 57 passed | 命令输出随本轮记录 |
| 全量 `./scripts/check.sh` | **747 passed + 57 passed**，EXIT=0 | `check.log` |
| 真实模型写作 pass 冒烟 | **RESULT PASS**，5 个模型调用，五个交付物；新增格式三项检查均 true | `S377-smoke-pass.log`、`notice-pass-transcript.json` |
| 真实模型 fail 冒烟 | **RESULT PASS**，终审不通过不假通过 | `S377-smoke-fail.log`、`notice-fail-transcript.json` |
| 新样张版式复检 | `{"pass": true, "issues": []}` | `format-check.json` |

新样张：`安全环保部关于2026年冬季安全生产培训的通知_定稿.docx`。标题已含发文机关且正文不再重复；版式为 gongwen：标题方正小标宋简体 22pt、正文仿宋_GB2312 16pt、固定 28 磅、页边距 3.7/3.5/2.8/2.6cm；主送顶格，落款和成文日期右对齐。

## 仍未完成（不能写成 S-377 闭环）

- 真实知识库检索：本目录的真实冒烟沿用 `smoke_writing.py` 的 `retrieval=False`；18:48 又通过生产 API `retrieval=true` 跑通首稿（`prod-kb/`：libs_used=用户提供资料+内部私有库、素材 17 条、format_audit pass）。**但这不代表内容已校准**：终审仍有 4 条 warn，召回素材含历史对话/历史成稿，3–5 稿内容细抠与用户验收仍未做。
- 模板约束、五角色门禁的进一步强化（本轮只补了打包后的确定性版式校验）。
- 3–5 稿真实任务与用户验收；G5 用户侧仍是有条件通过。
- S-400 界面观感重做：按用户 18:12 指令待详细商量，本轮不改 UI。
