# S-593：旧主壳系统设置补上「分类设置」入口（审计 A-02）

日期：2026-12-26。范围：仅主线旧壳设置导航/内嵌入口；不改分类算法、接口、数据；不改生产/NAS。

## 改动

- `templates/main.html`
  - 系统设置导航「知识生产」下新增「分类设置」（`data-sec="classify"`）。
  - 设置面板新增 iframe，内容来自现有产品设置页：
    `agent-settings?embed=1&only=classify#classify`。
  - `SET_SECS` / `SET_GROUPS` 加入 `classify`；`loadAgentSettingsFrame` 支持按节懒加载；
    该节使用自己的操作按钮，因此隐藏顶部「保存全部」。
- `tools/ui/settings_check.py`：旧壳设置巡检期望从 16 节更新为 17 节，并把「目录同步」旧名改为「资料目录」。

## 证据

隔离实例：`/private/tmp/kb-s593-old`，旧壳经网关 `http://127.0.0.1:18865/`，产品页 `18871`。

- 旧壳设置页 200，HTML 含 `data-sec="classify"`、分类 iframe、导航「分类设置」。
- 分类嵌入页 `GET /agent-settings?embed=1&only=classify` = 200，含 `data-set="classify"` 与 `settings-classify.js`。
- `GET /api/classify/status` = 200（返回 current/draft/机制数据）。
- 旧壳设置页 1440x900、390x844 界面巡检：见同目录 `ui-audit-settings.log` 末行 **`== FAIL: 0 ==`**，峰值 CPU 118%（未超过 150% 线）。
- 定向测试：`test_wps_sync.py` + `test_classify.py` → **28 passed**；旧站相关 pytest → **3 passed**。
- 内联 JS：`node --check` 全部通过；`templates/main.html` 的 `SET_SECS` 与 DOM 面板数量均为 17。

## 边界与未完成

- 本轮没有删除旧壳现有入口，也没有把旧壳整体切到新产品壳；A-01/A-06 仍需用户拍板。
- `tools/ui/settings_check.py` 已更新到 17 节期望，但在本轮隔离实例上因 `#kbStats .kb-stat` 就绪条件等待超时（实例老壳统计接口与隔离数据不一致），未作为通过证据；不要据此宣称它全绿，需在发布前用完整实例重跑。
- 未升版、未发布本机安装版、未改 NAS。
