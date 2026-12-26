# S-595：旧主壳界面巡检脚本也默认三层降载

日期：2026-12-26。范围：仅根目录 `tools/ui/audit.py`（旧主壳巡检），不改产品页面/接口/服务。

## 问题

AGENTS §9 要求界面审计默认关 GPU、冻结 CSS、限制 `requestAnimationFrame`。S-592 只改了新产品壳脚本
`kb-next/tools/ui/audit.py`，旧主壳日常使用的根 `tools/ui/audit.py` 仍是无降载启动；
旧壳系统设置等页面同样会加载动画/iframe。

## 改动

- 启动 Chromium 默认加 `--disable-gpu` 等参数（与新产品壳脚本一致）；
- `new_page()` 后注入 `AUDIT_QUIET_JS`：在 `DOMContentLoaded` 前注入冻结 CSS，并把 rAF 回调延迟 500ms；
- 仅在 `KB_AUDIT_GPU=1` 时保留真渲染模式；
- 其他检查项、输出 JSON、截图流程不改；也不改 `tools/ui/settings_check.py`（它是另一份设置断言脚本，需要单独治理）。

## 验证（隔离旧壳经网关 127.0.0.1:18865，产品页 18871）

| 命令 | 结果 | 峰值 CPU | 日志 |
|---|---|---|---|
| `tools/ui/audit.py --pages settings --profiles 1440x900,390x844` | **FAIL: 0**，15s | 118% | [settings-audit-1440-390.log](settings-audit-1440-390.log) |
| `tools/ui/audit.py --pages dash --profiles 1440x900` | **FAIL: 0**，6s | 4% | [dash-audit-1440.log](dash-audit-1440.log) |

两次都用 `hv` 运行（内存空闲 74%～76%，均未超过 150% CPU 线）；`python3 -m py_compile tools/ui/audit.py` 通过。

## 未做/边界

- 未对根脚本跑全部 8 页 × 全部视口；本轮只验证改动的降载逻辑在设置页、首页可用且不误报。
- `tools/ui/settings_check.py` 单独运行时本轮仍出现高 CPU（706%）并因隔离实例 `#kbStats .kb-stat`
  未就绪而超时，未作为通过证据；发布前需要再治理/在完整实例重跑。
- 未改生产/NAS；审计未重启生产服务。
