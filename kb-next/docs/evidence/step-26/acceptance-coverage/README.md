# 图谱验收补测：减少动效、标签 LOD、滚轮、触摸接管与手机关系联动（S-453）

2026-12-22 06:32 · 只补自动巡检，不改产品代码、不改配置、不重启服务。版本仍 **1.1.0**。

## 补测点

首轮自动巡检（`nebula_check` 159 项、`graph_touch_check` 8 项）已验证默认巡航、缩放按钮、双指捏合等待；
但没有自动断言以下验收点，此前依赖人工复测或只检查了源码：

- **减少动效**：系统 `prefers-reduced-motion` 和页面「减少动效」开关；开启后应停止巡航且不能再次启动；关闭后可恢复。
- **标签 LOD**：桌面 1440 Canvas 标签（按视口/度数增加）、手机 390 DOM 标签数量随放大增加。
- **真实滚轮**：桌面滚轮应改变镜头并立即接管巡航。
- **手机触摸接管**：390 正常打开应默认巡航；单指触摸应接管并停止巡航。
- **390 默认巡航**：手机端与桌面一致，首次进入自动开始。
- **手机关系联动**：点手机端节点标签进入直接关系，按「它指向 / 指向它 / 双向」分组，返回全图后标签恢复。

## 改动

- `tools/ui/nebula_check.py`：+20 项。补 1440 真实滚轮缩放/接管、`#reduce` 开启停巡航与拒绝启动、系统 `reduced_motion` 默认不巡航、桌面标签 LOD（只读拦截 `CanvasRenderingContext2D.fillText`，限 `#space` 且字体为 Noto Sans CJK SC）、390 默认巡航与手机标签 LOD。
- `tools/ui/graph_touch_check.py`：+5 项。另开正常页面（不带 `still=1`）验证手机默认巡航和单指触摸接管；另开 `still=1` 页面点节点标签，验证方向分组和返回全图。
- 不涉及产品代码、数据库、端口、systemd、版本号和镜像。

## 结果

| 入口 | `nebula_check` | `graph_touch_check` |
|---|---|---|
| 用户平时 LAN 入口（前台，`KB_WEB_BASE` 指定） | **185 ok / 0 FAIL** | **13 ok / 0 FAIL** |
| 核心直连（`127.0.0.1:8765`） | **179 ok / 0 FAIL** | **13 ok / 0 FAIL** |

- 相对首轮：核心直连 159 → 179（+20），真实入口 165 → 185（+20），触摸 8 → 13（+5）。
- `tools/pycheck.py`：**202 个文件，OK**。
- 复跑命令（真实入口的花括号内为主机执行侧环境变量，仓库不记内网地址）：
  - `KB_WEB_BASE=<平时入口> ./venv/bin/python tools/ui/nebula_check.py`
  - `KB_WEB_BASE=<平时入口> ./venv/bin/python tools/ui/graph_touch_check.py`
  - `./venv/bin/python tools/ui/nebula_check.py`（核心直连）
  - `./venv/bin/python tools/ui/graph_touch_check.py`（核心直连）

## 证据

- [real-entry-nebula-185.txt](real-entry-nebula-185.txt)
- [real-entry-touch-13.txt](real-entry-touch-13.txt)
- [core-nebula-179.txt](core-nebula-179.txt)
- [core-touch-13.txt](core-touch-13.txt)
- [pycheck.txt](pycheck.txt)

上一轮 10 项触摸输出保留为 [real-entry-touch-10.txt](real-entry-touch-10.txt) / [core-touch-10.txt](core-touch-10.txt)，本轮升级到 13 项。

## 说明

- 桌面标签计数是测试页注入的只读 `fillText` 拦截器，不改产品行为；后续若关系图更换 Canvas 实现或字体，需要同步更新该过滤条件。
- 产品仍未升版、未推镜像；生产/验收口径不变：图谱本轮验收后再收 **1.3**。
