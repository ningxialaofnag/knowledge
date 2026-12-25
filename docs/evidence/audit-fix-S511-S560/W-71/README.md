# W-71 / S-585：写作输入框右侧「模型设置」做成明显可点的按钮

- 时间：2026-12-26 07:27–07:33（Asia/Shanghai）；分支 `sync-055`；基线 HEAD `2194f7cb`（W-70 之后）；版本 2.0.4（未升版本）。
- 依据：用户 2026-12-26 07:16 点名「写作那个文字录入框右边儿那个模型设置的点不动，那个地方也有问题」。ISSUES **S-585**；开工卡 [OPENING-CARD.md](OPENING-CARD.md)。
- 只改 `writing.html`（入口 markup/样式/点击/加载失败不禁用）、`agent-premium.css`（入口基础样式）、`test_step16_user_shell.py`（旧断言改名）、新增 `test_writing_model_manage.py`；不改模型设置页（W-70）、`/api/chat/models` 接口、会话/写作模型选择语义、旧壳、生产/版本。

## 1. 改了什么

- 入口从 `46×25px、10.5px 的纯文本链接「管理模型」` 改为 **34px 高、带齿轮图标 + 「模型设置」的文字胶囊按钮**（`font-size:13px; font-weight:600`、有边框、hover 反馈），`aria-label="模型设置"`；窄屏（≤560px）**不再隐藏**，只隐藏文字（保留 34×34 的齿轮按钮）。`#modelSelect` 增大到 34px 高 / 13px 字 / 宽屏 190–250px；≤560px 时 120px。
- 点击：新增 `#modelManage`（保留 `.model-manage` 类）；JS 用 `window.parent.KB_ROOT || window.KB_ROOT || '/'` 组合 `?page=settings#agent_model` 写回 href，点击时导航 parent（没有 parent 则自身），兼容旧壳 iframe、新产品壳与子路径部署。
- `/api/chat/models` 读取失败时：**不再把 select 设为 disabled**（保留「默认（继承系统设置）」并提示失败原因），避免「点不动」的第二条成因。
- 旧测试断言 `管理模型` → `模型设置`；新增静态回归锁定按钮、窄屏规则、KB_ROOT 点击、失败不禁用、大号样式。

## 2. 证据（本目录）

- [full-check.txt](full-check.txt)：`kb-next/scripts/check.sh` → **1461 passed + 173 passed，EXIT=0**（W-70 时 1460，本步 +1 新测试）。
- 定向：`test_writing_model_manage.py + test_model_scan_import.py + test_step16_user_shell.py` → **19 passed**；ruff 新测试 clean。
- 隔离实例（空数据根，gateway 18865 / 产品 18871）浏览器实跑，[ui-flow.txt](ui-flow.txt)：
  - 旧壳 1440×900 → 进入写作：`#modelManage` = **98×34px、字 13px、display:flex、elementFromPoint 命中自身**；`#modelSelect` = 34px 高、13px 字、可用。截图 [writing-1440.png](writing-1440.png)。
  - 点击「模型设置」→ 顶页 URL `http://127.0.0.1:18865/?page=settings#agent_model`，`.set-panel.on` = `["agent_model"]`，内嵌 iframe `src=/agent-settings?embed=1&only=agent#agent_model`（已 loaded）。
  - 宽度扫描（直接 `/agent?embed=1`）：1440 / 900 / 700：入口 98×34、文字显示、命中自身；560 / 390：入口 **34×34 图标按钮、仍显示、仍命中自身**，仅文字隐藏；`scrollWidth` 均等于 `innerWidth`（无横向溢出）。截图 [writing-560.png](writing-560.png)。
  - `loadModels` 失败（Playwright 拦截 `**/api/chat/models*` abort）：select **disabled=false**，仍有「默认（继承系统设置）」选项，title 说明「模型列表读取失败，仍可按系统默认使用：Failed to fetch」，入口仍可见。
  - 控制台 0 错误。
- UI 审计：`kb-next/tools/ui/audit.py --quick --pages agent,settings-agent_model`（390×844 / 1024×768 / 1440×900）→ **`== FAIL: 0 ==`**，rc=0（[ui-audit.txt](ui-audit.txt)）。
- 收尾：隔离实例已停（18865/18866/18870/18871 监听 0），临时根已删；**生产 8765–8771 未动**（仍 2.0.4 / cbcd177f、update check up_to_date）。

## 3. 边界与说明

- 本轮为工作区改动；**2.0.5 已发布并升级本机生产**（`docs/evidence/release-2.0.5-20261226/README.md`），生产 2.0.5 实测写作页 `#modelManage` 98×34、点击跳设置模型页、控制台 0 错误。S-585 状态：已修（2.0.5 已发布并升级）。
- 390px 宽度下 select 被 flex 压到约 56px（文字截断，但仍可点开原生下拉），旁边的 34px「模型设置」齿轮按钮完整可点；若后续要更宽敞，可在窄屏进一步把 select 挪到独立一行（本轮未扩）。
- 未动 S-580（旧站 PRESETS）、S-583（update 备份累积）以及待用户决定项 S-566 B / S-573 / S-561。
