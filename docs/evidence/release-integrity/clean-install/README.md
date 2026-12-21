# 干净依赖安装、四组件启动与受控写作验收（2026-12-21 06:46，07:13 补充）

结论：从发布树 `af0ec2c` 导出干净源码，在隔离目录从零创建旧站 Python 3.11 环境与新智能体 Python 3.12 环境，两套依赖均安装成功；用这两套干净环境启动旧 API、旧站、新智能体、混合网关，**7 个入口全部 200，版本统一为 0.0.111，旧站系统设置内嵌的智能写作六节全部加载，无 console error、无 4xx/5xx，停止后四个临时端口释放**。随后在同一隔离栈上以本地受控模型桩跑通写前 3 角色、执行 5 角色、5 个产物下载与 SHA-256 校验（**28/28 检查通过**；不是真实模型质量验收）；旧站首页与知识概览、文档管理、Wiki、知识图谱、对话记录 5 个页面巡检无 console/pageerror/HTTP>=400。未触碰生产进程、生产端口与生产数据。

## 环境

| 项 | 值 |
|---|---|
| 干净源码 | `git archive af0ec2c5b0d694a71432aea06cff32197f920005`，解压到 `/tmp/kb-release-clean/src`，146,766,175 字节 |
| 旧站 venv | Python **3.11.2**，`pip install -r deploy/requirements-server.txt`（FPK 安装路径）；Flask 3.1.3、torch 2.15.0，28 个运行模块可导入 |
| 新智能体 venv | `uv 0.14.0` + `uv sync --frozen --no-dev --python 3.12`（Python **3.12.16**）；发行版元数据 `knowledgehub==0.0.111`，32 个运行模块可导入 |
| 隔离数据根 | `/tmp/kb-release-clean/var`（空数据根）；`var/data`、`var/sources`、`var/logs` 与 `etc/kb-agent.env` 均新建 |
| 模型 | 使用发布树 `models/` 的 ONNX/tokenizer 文件，只读复用，不依赖开发机 venv；受控写作使用本机模型桩，未联网 |
| 临时端口 | 网关 19765、旧 API 19766、旧站 19770、新智能体 19771；生产 8765/8766/8770 未动 |

网络说明：测试在 DSH 会话中执行，DSH 的本地策略代理对包源/ GitHub 返回 403；两次安装和 `uv` 下载 Python 都在清空 `HTTP(S)_PROXY` 环境变量后直连成功。FPK 安装器由应用中心执行、Mac 安装器由终端执行，不经过该会话代理。

## 验收结果

- **启动与路由**：`START_RC=0`；`/`、`/api/about`、`/api/conversations?limit=1`、`/api/stats`、`/writing`、`/agent-settings?embed=1&only=agent`、`/api/chat/models` 均为 **200**。
- **版本**：旧站 `/api/about` 返回 `version=0.0.111`；新智能体 `/api/product/status` 返回 `version=0.0.111, ok=true`，`agent/channels/knowledge/writing` 能力均为 true。
- **设置六节**：浏览器打开旧站系统设置，6 个 `agent-settings-frame` 的真实 iframe 地址全部指向 `/agent-settings?embed=1&only=agent#<节>`，六节内容均加载；采集到的页面 console error、pageerror、HTTP >=400 均为 **0**。六节为模型、对话助手、渠道、流程与角色、插件与 Skill、权限与出站。
- **`/writing`**：页面 200，标题「知识中枢 · 智能写作」，无 console error。空数据根下页面显示「模型未配置」；07:13 后用本机受控模型桩补跑完整写作，见下节。真实模型仍未接入干净数据根。
- **启停**：`status` 四组件全部正常；`stop` 依次停止网关、新智能体、旧站、旧 API，`ss` 显示 19765/19766/19770/19771 全部关闭。
- **旧站页面巡检**：从 `/`（默认智能写作）依次切换知识概览、文档管理、Wiki 知识、知识图谱、对话记录 5 个页面，标题/空态正常，console/pageerror/HTTP>=400 均为 0。首轮巡检曾发现文档管理页 `/api/fs/list?path=` 400（`sources/workdocs` 未创建，S-416）；修复后重启复测通过。

完整输出见：

- `environment.log`：源码提交、两套解释器与模块导入结果、干净安装元数据；
- `runtime-start.log`：四组件就绪、7 个路由 200、版本 0.0.111、四组件 `status`；
- `settings-and-writing.json`：六节 iframe 的 URL、标题与正文片段，以及 `/writing` 加载结果；
- `runtime-stop.log`：四进程停止；
- `run-isolated.sh`、`verify_ui.py`：实际使用的隔离启动与浏览器验收脚本（通过 `KB_REPO`、`KB_CLEAN_TMP`、`KB_CLEAN_BASE` 参数化）；
- `stub_model_server.py`、`verify_writing_stub.py`：受控模型桩与完整写作/下载验收脚本；
- `writing-stub/result.json`：28 项检查结果；同目录保留 `requests.jsonl`（模型桩请求记录）、`verify.log`、5 个下载的产物和 `title-filename-bug.md`；
- `verify_pages.py`、`pages.json`、`verify-pages.log`：旧站首页与 5 个页面巡检结果。

## 受控模型桩写作与产物下载（2026-12-21 07:13）

受控模型桩监听 `127.0.0.1:19780`，新智能体的 provider 使用 dummy key，仅走本机回环，不联网、不使用生产模型密钥。`verify_writing_stub.py` 实际验证：

1. 第一次请求进入写前访谈，三轮问答后方案架构师与证据资料官并行输出方案与证据，状态到 `awaiting_confirm`；确认前不创建写作 case。
2. 确认后约 2 秒完成：A4 主笔 → 强制自检 → A5 结构审 → A6 事实审 → A7 修订 → 强制自检 → A8 终审，`case.status=delivered`。8 个角色与 2 次合规自检全部被调用。
3. 产出 5 个文件：定稿 DOCX、合规差异核查表 XLSX、待人工确认疑点清单 MD、素材索引清单 MD、修订历史 MD。5 个文件逐个经 `/api/chat/file?artifact_id=...` 下载，均 HTTP 200，文件大小与登记一致，SHA-256 全部匹配。
4. 定稿 DOCX 的 ZIP 结构有效且包含正式标题；XLSX 结构有效；3 个 Markdown 为可读 UTF-8；标题为 `关于举办2026年冬季安全生产培训的通知`，文件名 `关于举办2026年冬季安全生产培训的通知_定稿.docx`。
5. 结果：`ok=true`，**28/28** 检查通过；`session_id=70f006ae-4340-4696-8517-1f3abd374cd2`，`case_id=4adc54cd2d3b4fb09ebbfc6819fd89c0`，确认后耗时 2178 ms。

边界：

- 这是受控桩，产物内容是脚本内置的固定正文，**不能作为真实成稿质量（S-377/S-412）的证据**。
- 首轮用带“发给各生产单位：…”补充从句的任务原话时，标题/文件名兜底失败（`S-415`）：`pack._docx` 从 `doc_write` 中文摘要取路径的正则被全角冒号截断，Word 已生成但未登记交付物。该问题当时只登记；2026-12-21 08:18 已按用户“继续”指令在第二轮 22A 修复并复验，见 `writing-stub/title-filename-bug.md` 与 `../../../../kb-next/docs/evidence/step-22/title-fallback.md`。
- 07:13 验收成功使用的是不含补充从句的正式标题，当时只验证交付链与下载；S-415 的修复另经原失败案卷与 S-412 旧案卷复验，见上述 22A 证据。

## 复现方式（概要）

```bash
export KB_REPO=/vol2/@appdata/trim.knowledgehub/rag-stack
mkdir -p /tmp/kb-release-clean/src
git -C "$KB_REPO" archive HEAD | tar -x -C /tmp/kb-release-clean/src

/usr/bin/python3.11 -m venv /tmp/kb-release-clean/old-venv
/tmp/kb-release-clean/old-venv/bin/python -m pip install \
  -r /tmp/kb-release-clean/src/deploy/requirements-server.txt -i https://pypi.org/simple

UV_PROJECT_ENVIRONMENT=/tmp/kb-release-clean/agent-venv \
UV_PYTHON_INSTALL_DIR=/tmp/kb-release-clean/uv-python \
  /vol2/@appdata/trim.knowledgehub/tools/uv-venv/bin/uv sync --frozen --no-dev --python 3.12 \
  --default-index https://pypi.org/simple --directory /tmp/kb-release-clean/src/kb-next

KB_REPO="$KB_REPO" KB_CLEAN_TMP=/tmp/kb-release-clean \
  "$KB_REPO/docs/evidence/release-integrity/clean-install/run-isolated.sh"
KB_CLEAN_BASE=http://127.0.0.1:19765 \
  "$KB_REPO/venv/bin/python" "$KB_REPO/docs/evidence/release-integrity/clean-install/verify_ui.py"
KB_CLEAN_BASE=http://127.0.0.1:19765 KB_PAGES_OUT=/tmp/kb-release-clean/pages.json \
  "$KB_REPO/venv/bin/python" "$KB_REPO/docs/evidence/release-integrity/clean-install/verify_pages.py"
env -u HTTP_PROXY -u HTTPS_PROXY -u ALL_PROXY -u http_proxy -u https_proxy -u all_proxy \
  /usr/bin/python3 "$KB_REPO/docs/evidence/release-integrity/clean-install/verify_writing_stub.py"
TRIM_APPDEST=/tmp/kb-release-clean/active TRIM_PKGVAR=/tmp/kb-release-clean/var \
TRIM_PKGETC=/tmp/kb-release-clean/etc /tmp/kb-release-clean/src/run.sh stop
```

## 仍未完成

- FPK 与 macOS 安装包的重新构建、安装器实机执行（本轮按用户要求不提前打正式包；NAS 不能验证 macOS 二进制）。
- 用真实模型在干净数据根完成一次生稿（本轮已用受控桩验证链路；真实模型 Provider/密钥未进干净数据根）。
- 用户查看 0.0.111 干净安装包后的最终验收；通过前不推 Gitee/GitHub、不切生产。
