# 知识图谱真实入口路由补齐（S-451）

2026-12-22 05:00 · 验收前复核发现：LAN / 飞牛入口的图谱仍加载旧页，随后修复并生产验证。05:40 补测真实入口全量巡检（S-452，见文末）。版本仍 **1.1.0**，待用户验收。

## 发现

- 用户平时从 LAN（`192.168.1.18:8765`）或飞牛子路径入口进入；两者都先到 `kb-next-gw`。
- 网关的混合模式（`KB_LEGACY_PORT=8770`）只把智能体、新壳文档接口交给新核心，`/nebula`、`/nebula/universe/`、`/api/nebula*` 继续走旧站。
- 旧 `/nebula/universe/` 为 **13904 字节**（12-18），没有 `embed-light.css`、缩放控件和自动巡航；只有 `127.0.0.1:8765` 核心直连是新的 **15360 字节**页面。
- 此前 `nebula_check.py` / `graph_touch_check.py` 都直连核心，未覆盖真实入口，所以一直显示通过。

改前记录：`before-after.txt` 的“改前”段（备份 `backups/kb-next-graph-gateway-pre-20261222-0500/`）。

## 修法

- `kb-next/gateway/kb_gateway.py` 的 `is_agent_path` 接管：
  - `/nebula`、`/nebula/`、`/nebula/*`
  - `/api/nebula`、`/api/nebula.js`、`/api/nebula/*`
- 共享的 `/api/stats`、`/api/topics`、`/api/conversations` 等仍走旧站，不改旧壳页面。
- 网关单测 `kb-next/tests/product/test_gateway.py` 增加上述路由断言与共享接口反例。
- 提交 **`569b692`**，备份后重启 `kb-next-gw`。

## 验证

| 项目 | 结果 | 证据 |
|---|---|---|
| 网关路由单测 | **4 passed** | `pytest-gateway.txt` |
| `kb-next/scripts/check.sh` | **820 + 73 passed，EXIT=0** | `check.txt` |
| `tools/pycheck.py` | 202 文件 OK | `pycheck.txt` |
| LAN 入口图谱页 | 13904 → **15360 字节**，含 `embed-light.css`、`data-rel-zoom`、`rel-cruise` | `before-after.txt` |
| 飞牛子路径（Unix socket） | 图谱页 **15360 字节** | `before-after.txt` |
| 真实入口 1440（旧壳内 iframe） | 节点 **1231** / 关系 **4200**；缩放 1→1.25；默认巡航；手动缩放接管；console 0 错误、HTTP 异常 0 | `desktop-1440.txt` |
| 真实入口 390 手机 | 节点 1231 / 关系 4200；无横向溢出；放大/巡航按钮生效；console 0 错误、HTTP 异常 0 | `mobile-390.txt` |
| 真实入口全量巡检（05:36 补测） | `nebula_check` **165 ok / 0 FAIL**；`graph_touch_check` **8 ok / 0 FAIL**（前台、经 LAN 网关） | `real-entry-nebula-165.txt`、`real-entry-touch-8.txt` |
| 核心直连对照（05:32 补测） | `nebula_check` **159 ok / 0 FAIL**（同脚本，仅换入口） | `core-nebula-159-20261222-0532.txt` |
| 网关重启后核心复核 | `nebula_check` **159 ok**、`graph_touch_check` **8 ok**、`docs_check` **63 ok**；四服务 active | `final-recheck.txt`、`*-check-after.txt` |

截图：`docs/screenshots/graph-entry-20261222-desktop-1440.jpg`、`graph-entry-20261222-mobile-390.jpg`。

## 补测：真实入口全量巡检兼容旧壳（S-452，2026-12-22 05:40）

- 现象：把 `nebula_check.py` 指到用户真实 LAN 入口时，9 个视口全部返回「图谱视图与 iframe 存在 missing」。
- 根因：脚本只按新壳的 `.iframe-wrap` 找 iframe 容器；经网关的旧壳直接用 `#v-nebula` 包 iframe（`.iframe-wrap` 0 个），且 `src` 是相对属性 `nebula/universe/?embed=1`。
- 修法：容器在 `.iframe-wrap` 不存在时回退到 iframe 父元素；`src` 改读浏览器解析后的 `f.src`，同时兼容新壳与旧壳。只改测试脚本，不改产品。
- 结果：LAN 入口前台重跑 `nebula_check` **165 ok / 0 FAIL**、`graph_touch_check` **8 ok / 0 FAIL**；核心直连同脚本 **159 ok / 0 FAIL**。旧壳在 1024 视口按桌面布局断言，所以真实入口比核心多 6 项。
- 执行环境：后台作业访问 LAN 入口会被本机网络策略 403 拦下（页面无 `#nebulaFrame`），需在前台会话执行；403 与产品无关。

## 备份与回退

- 改前网关：`backups/kb-next-graph-gateway-pre-20261222-0500/kb_gateway.py`
- 改前状态：同目录 `state-before.txt`
- 回退：拷回网关文件后 `sudo -n systemctl restart kb-next-gw`。

## 版本与验收

- 核心 `/api/version` 版本 = **1.1.0**（功能提交 `569b692`；commit 字段随证据提交前移）；`kb-next`、`kb-next-gw`、`kb-app-legacy`、`dsh-web` 均 active。
- 未升版、未推镜像、未打 FPK。按用户口径：文档管理验收后 **1.2**，图谱本轮验收后 **1.3**。
- 用户从平时入口验收缩放、双指与自动巡航后，再按口径收版本。
