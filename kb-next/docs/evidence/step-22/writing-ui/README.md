# 22D/22F 写作页界面证据

- 时间：2026-12-21 11:07（本轮收口）
- 环境：隔离开发实例 `http://127.0.0.1:18765`，真实产品页面；浏览器 Playwright（`rag-stack/venv/bin/python`）。
- 命令：

```bash
/vol2/@appdata/trim.knowledgehub/rag-stack/venv/bin/python \
  tools/ui/check_writing_round2.py --url http://127.0.0.1:18765 \
  --out docs/evidence/step-22/writing-ui
```

- 结果：`cases=62`，`failures=[]`，`pass=true`；末行 `== FAIL: 0 ==`。`report.json` 已入库。
- 同机补充巡检：`tools/ui/audit.py --url http://127.0.0.1:18765/ --quick` 末行 `== FAIL: 0 ==`（390/1024/1440 三档，20 个页面/设置场景全 PASS）。

## 覆盖

- 五档宽度：320、390、768、1024、1440。
- 独立页与嵌入态各一份。
- 六个页面状态：
  - `empty`：空态（无会话、无流水线、6 条示例）；
  - `prep`：A1 访谈进行中（`interviewing`）；
  - `confirm`：方案就绪、等待用户确认（`awaiting_confirm`）；
  - `active`：A5 结构审 + A6 事实审并发执行中；
  - `done`：八角色完成、5 个交付物；
  - `failed`：终审未通过、3 个未通过文件。
- 静态场景共 60 个；另有 2 个真实 `send()` 路径（SSE 桩）场景 `live-prep`、`live-writing`，合计 62 个。
- 静态场景通过 `page.route` 注入历史/流水线/输出物；页面本身、模板、样式和脚本均为真实产品文件。两个 live 场景走真实发送路径，只把上游 SSE 响应替换为桩，验证“确认后步骤/输出物随事件出现”。
- 所有场景检查：无横向溢出、输入条/发送按钮可见、8 个流水线角色、流水线不压住输入条、摘要与状态匹配、输出物链接格式、console 无 error。

## 本次针对的缺陷

- **S-421**：访谈尚未结束（`prep`）时，确认并开始写作按钮必须隐藏；只有 `confirm`（`awaiting_confirm`）才出现。用例分别断言：
  - `prep`：`prepConfirmVisible=false`；
  - `confirm`：`prepBarVisible=true`、`prepConfirmVisible=true`。
  对应截图 `prep-*`、`confirm-*`。
- **S-423**：终审失败不能显示“全部完成”。`failed` 态断言流水线摘要为 `未通过 · 已完成 8/8`、输出物为 3 个未通过文件；对应截图 `failed-*`。
- **22F 流水线与输出物**：
  - `prep`：`等你回答 · 已完成 0/8`，不显示输出物；
  - `confirm`：`方案已备好 · 等你确认`；
  - `active`：`当前：A5 结构审、A6 事实审 · 已完成 4/8`；
  - `done`：`全部完成 · 8/8`，5 个输出物链接；
  - 刷新恢复由历史接口返回的 `pipeline`/`outputs` 直接回放。

## 文件

- `report.json`：完整结果、62 项用例和两个 live 场景。
- `*.png`：62 张真实浏览器截图（5 宽度 × 独立/嵌入 × 6 状态，以及 live 场景在 1440 的截图）。

> 说明：仓库根 `.gitignore` 默认忽略 `*.png`；本轮 62 张当前证据截图已显式加入版本库（与 step-20/21 的当前证据图做法一致），不是运行截图目录 `docs/shots`。旧步骤截图未恢复。
