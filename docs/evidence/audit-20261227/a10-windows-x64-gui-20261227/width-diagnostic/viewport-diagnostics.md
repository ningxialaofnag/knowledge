# 1024 屏幕 → 1028 视口：应用切到 901–1180 平板布局（诊断，非产品缺陷）

来源：本机 Windows 11 **ARM64** 主机上的 x64 模拟环境（不是 GitHub 的 x64 CI），已安装的
2.0.72 安装副本（`C:\kb60\知识中枢-2.0.60`）。用**隔离的空知识根** `C:\kbdiag\root` 与
隔离的 AppData `C:\kbdiag\appdata` 起第二个 `windows\kbshell.py`（相同 2.0.72 代码），
WebView2 CDP 9224；用 `Emulation.setDeviceMetricsOverride` 改视口宽度，检查布局差异。
诊断结束后已 `kbctl stop`、终止该 shell、删除 `C:\kbdiag`；未碰主实例 `C:\kb-root60`。

| 视口（CDP `innerWidth`×`innerHeight`） | `.side` 宽度 | `document.body.innerText` 长度 | `.nav-item` 数量 | 页面异常 |
|---|---:|---:|---:|---|
| 1267×734（默认窗口，宽） | 232px | 176 字（含 v2.0.72） | 10 | 无 |
| **1028×749（模拟 CI 的 1024×768 屏）** | **76px** | **53 字**（不含版本页脚） | **10** | 无 |
| 1028×749，`Page.reload` 后 | 76px | 53 字 | 10 | 无 |
| 1280×800 | 232px | 176 字 | 10 | 无 |
| 1280×800，`Page.reload` 后 | 232px | 176 字 | 10 | 无 |

`templates/main.html` 第 9690 行注释写明「平板（901–1180）：侧栏收成 76px 图标栏；样式在
`static/ui-v2/shell.css`」。所以 1028 宽时版本页脚、侧栏文字标签、导航 label 被响应式隐藏是
**设计行为**；DOM 中 10 个 `.nav-item` 仍在，`onclick` 仍可用。GitHub 托管的 1024×768
`windows-2022` 屏把 1280×840 的窗口约束到 **1028×749**（`outerW=1028`），于是前两次 CI
把「body.innerText 里找不到 2.0.72」误判为失败——是验收脚本的断言错，不是产品问题。
`viewport_emulation_diag.py` 是所用的只读 CDP 诊断脚本；`wide-1267.png` 是 1267 宽时的
WebView2 截图（可见 232px 侧栏与版本页脚）。
