# S-592：界面审计 rAF 限帧（仅审计脚本）

## 改动

- `kb-next/tools/ui/audit.py`：每个新页面在加载前注入 `THROTTLE_RAF_JS`，
  把 `requestAnimationFrame` 的回调排到 500ms 后（约 2 帧/秒），并同步改 `cancelAnimationFrame`。
  页面初始化仍会跑完，只把长驻星云/粒子循环降速。
- 只改审计工具，不改产品页面、不启动额外服务；未改默认的关 GPU 与冻结 CSS。
- `AGENTS.md` §9 同步记录为三层降载（关 GPU、冻结 CSS、rAF 限帧）。

## 实测（2026-12-26，M4 Pro；记录于 AGENTS.md §9）

| 配置 | 耗时 | Chromium 合计 CPU 峰值 |
|---|---|---|
| 关 GPU + 冻结 CSS | 130s | 641% |
| 关 GPU + 冻结 CSS + rAF 限帧 | 132s | **86%** |

峰值约降到 1/7.5，耗时基本不变。瓶颈是页面自己的 `requestAnimationFrame` 循环。

## 验证

- `python3 -m py_compile kb-next/tools/ui/audit.py`：通过（rc=0）。
- 2026-12-26 10:39 复跑 `--quick`（目标 `http://127.0.0.1:18871/`，Chromium 1208）：
  总耗时仍在分钟级，页面 checks 中除 docs 外均通过；**docs 三档报 `no_console_errors`（一个资源 400），
  该轮 FAIL=3，不是全绿**。该 18871 实例的数据目录不完整，docs 页面读取目录返回 400，属环境问题；
  不把这一轮当作产品验收结论。审计前须确认服务可正常读写其测试数据目录。
