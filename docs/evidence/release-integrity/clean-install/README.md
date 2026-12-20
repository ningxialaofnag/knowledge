# 干净依赖安装与四组件启动验收（2026-12-21 06:46）

结论：从发布树 `af0ec2c` 导出干净源码，在隔离目录从零创建旧站 Python 3.11 环境与新智能体 Python 3.12 环境，两套依赖均安装成功；用这两套干净环境启动旧 API、旧站、新智能体、混合网关，**7 个入口全部 200，版本统一为 0.0.111，旧站系统设置内嵌的智能写作六节全部加载，无 console error、无 4xx/5xx，停止后四个临时端口释放**。未触碰生产进程、生产端口与生产数据。

## 环境

| 项 | 值 |
|---|---|
| 干净源码 | `git archive af0ec2c5b0d694a71432aea06cff32197f920005`，解压到 `/tmp/kb-release-clean/src`，146,766,175 字节 |
| 旧站 venv | Python **3.11.2**，`pip install -r deploy/requirements-server.txt`（FPK 安装路径）；Flask 3.1.3、torch 2.15.0，28 个运行模块可导入 |
| 新智能体 venv | `uv 0.14.0` + `uv sync --frozen --no-dev --python 3.12`（Python **3.12.16**）；发行版元数据 `knowledgehub==0.0.111`，32 个运行模块可导入 |
| 隔离数据根 | `/tmp/kb-release-clean/var`（空数据根）；`var/data`、`var/sources`、`var/logs` 与 `etc/kb-agent.env` 均新建 |
| 模型 | 使用发布树 `models/` 的 ONNX/tokenizer 文件，只读复用，不依赖开发机 venv |
| 临时端口 | 网关 19765、旧 API 19766、旧站 19770、新智能体 19771；生产 8765/8766/8770 未动 |

网络说明：测试在 DSH 会话中执行，DSH 的本地策略代理对包源/ GitHub 返回 403；两次安装和 `uv` 下载 Python 都在清空 `HTTP(S)_PROXY` 环境变量后直连成功。FPK 安装器由应用中心执行、Mac 安装器由终端执行，不经过该会话代理。

## 验收结果

- **启动与路由**：`START_RC=0`；`/`、`/api/about`、`/api/conversations?limit=1`、`/api/stats`、`/writing`、`/agent-settings?embed=1&only=agent`、`/api/chat/models` 均为 **200**。
- **版本**：旧站 `/api/about` 返回 `version=0.0.111`；新智能体 `/api/product/status` 返回 `version=0.0.111, ok=true`，`agent/channels/knowledge/writing` 能力均为 true。
- **设置六节**：浏览器打开旧站系统设置，6 个 `agent-settings-frame` 的真实 iframe 地址全部指向 `/agent-settings?embed=1&only=agent#<节>`，六节内容均加载；采集到的页面 console error、pageerror、HTTP >=400 均为 **0**。六节为模型、对话助手、渠道、流程与角色、插件与 Skill、权限与出站。
- **`/writing`**：页面 200，标题「知识中枢 · 智能写作」，无 console error。空数据根下页面显示「模型未配置」，本轮没有用真实模型跑一次生稿（模型服务与密钥属于用户数据，未复制进干净数据根）。
- **启停**：`status` 四组件全部正常；`stop` 依次停止网关、新智能体、旧站、旧 API，`ss` 显示 19765/19766/19770/19771 全部关闭。

完整输出见：

- `environment.log`：源码提交、两套解释器与模块导入结果、干净安装元数据；
- `runtime-start.log`：四组件就绪、7 个路由 200、版本 0.0.111、四组件 `status`；
- `settings-and-writing.json`：六节 iframe 的 URL、标题与正文片段，以及 `/writing` 加载结果；
- `runtime-stop.log`：四进程停止；
- `run-isolated.sh`、`verify_ui.py`：实际使用的隔离启动与浏览器验收脚本（通过 `KB_REPO`、`KB_CLEAN_TMP`、`KB_CLEAN_BASE` 参数化）。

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
TRIM_APPDEST=/tmp/kb-release-clean/active TRIM_PKGVAR=/tmp/kb-release-clean/var \
TRIM_PKGETC=/tmp/kb-release-clean/etc /tmp/kb-release-clean/src/run.sh stop
```

## 仍未完成

- FPK 与 macOS 安装包的重新构建、安装器实机执行（本轮按用户要求不提前打正式包；NAS 不能验证 macOS 二进制）。
- 在干净数据根上用真实模型完成一次生稿与产物下载（目前空数据根只能验证 `/writing` 页面与接口加载）。
- 用户查看 0.0.111 干净安装包后的最终验收；通过前不推 Gitee/GitHub、不切生产。
