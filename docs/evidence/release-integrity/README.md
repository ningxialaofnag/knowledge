# 发版完整性修复证据（2026-12-21）

## 问题

旧仓库 `rag-stack` 在 0.0.110 中把旧站“系统设置”的六个“智能写作”分节改成了内嵌
`/agent-settings?embed=1&only=agent#…`，该路由只存在于 `kb-next`；但旧 FPK 和 macOS
打包脚本只打旧仓，不带 `kb-next`、混合网关和旧站的混合路由。结果是：

- NAS 生产（旧站 8770 + 旧 API 8766 + 新智能体 8765 + 网关）+ 网关拼接时一切正常；
- 按旧脚本单独安装 0.0.110 时，旧站首页还能开，但六个智能写作设置节全部 404；
- 新智能体本身也不在包内。

另一端的独立复核与此一致，因此在推镜像前停止发布。生产没有被破坏，问题在**交付物不完整**。

## 本轮做了什么

| 提交 | 工作 |
|---|---|
| `fd5e6bc` | 停发 0.0.110；写《发版完整性修复计划》和开工卡 |
| `e1f71da` | 保留第二轮智能写作计划/开工卡（已标记暂停） |
| `c89dd12` | 用 `git subtree` 把 kb-next 全部历史导入 `rag-stack/kb-next/`；双亲合并，不重写任一仓历史 |
| `0684d43` | 新智能体设置/文件服务去掉 NAS 绝对路径硬编码；输出目录与旧站共用一套解析；新增可移植输出目录用例 |
| `829100d` | FPK 安装/启动改造：安装新智能体运行环境；启动顺序为旧 API、旧站、新智能体、混合网关；旧 Node 通道停用；新增 `deploy/requirements-agent.txt` |
| `0d80e09` | 自动快照提交了 Mac 侧 `env.mac.sh`、`AppShell.swift`、`kbctl`（旧站+新智能体+网关四进程、动态端口） |
| `dd1f3dd` | macOS 安装器纳入新智能体 venv/依赖；FPK/Mac 构建前后调用 `deploy/check_release_integrity.sh`，缺件拒绝出包 |
| `85c355b` | 启动器支持隔离路径覆盖；保存四组件隔离启动验收证据 |

## 已完成验证

- 方向：新智能体设置/文件服务定向测试：`29 passed`（`tests/product/test_dev_core.py`、`tests/product/test_product_files.py`，在合并后源码上用现有 3.12 运行环境、隔离数据根执行）。
- 版本统一：`kb_ver.sh --check` 一致；根仓 `config.py`、新智能体 `pyproject.toml`/`version.py`/`kb_core/__init__.py`/`uv.lock` 全为 **0.0.111**；版本相关测试 `35 passed`；干净安装后的发行版元数据实测为 `knowledgehub==0.0.111`（`clean-install/environment.log`）。日志：`version-unification.log`。
- 完整性门禁：`bash deploy/check_release_integrity.sh "$PWD" source` → `OK`。
- 完整启动器验收（`fpk-launcher-isolated.log`）：用 `git archive HEAD` 生成完整代码树，临时数据根
  `/tmp/kb-runsh-check2.*`，临时端口 18765/18770/18766/18771，不触碰生产 8765/8766/8770：
  - `start` 0；旧 API、旧站、新智能体、混合网关全部就绪；
  - `/`、`/api/about`、`/api/conversations?limit=1`、`/api/stats`、`/writing`、
    `/agent-settings?embed=1&only=agent`、`/api/chat/models` 全部 **200**；
  - `status` 0；`stop` 后四个端口全部释放。
- 语法：`bash -n` 覆盖 `deploy/fpk/payload/run.sh`、`deploy/fpk/cmd/package`、
  `deploy/build_fpk.sh`、`deploy/check_release_integrity.sh`、`mac/install.sh`、`mac/kbctl`、
  `mac/env.mac.sh`、`mac/installer/build.sh`；全部通过。
- 之前另用现有 3.12 环境、隔离数据根与 18765/18770/18771 跑过旧站+新智能体+网关三组件，
  验证 `KB_PROFILE=prod` 下自定义输出目录可用（在此修复前该启动会因 `/vol2/1000/…` 校验失败）。
- **干净依赖安装与四组件启动（2026-12-21 06:46，已过）**：从提交 `af0ec2c` 导出干净源码，在
  `/tmp/kb-release-clean` 从零创建旧站 Python 3.11 venv（`requirements-server.txt`，28 个运行模块）
  和新智能体 Python 3.12.16 venv（`uv sync --frozen --no-dev`，`knowledgehub==0.0.111`，32 个运行模块）；
  用这两套干净 venv 在空数据根与临时端口启动四组件：
  - 7 个入口全部 200；`/api/about` 与 `/api/product/status` 均为 **0.0.111**；
  - 旧站系统设置内嵌的 6 个 iframe 全部加载，浏览器 console/pageerror/HTTP>=400 为 **0**；`/writing` 200；
  - `status` 四组件正常，停止后 19765/19766/19770/19771 全部释放；
  - 证据与复现脚本：`clean-install/`。

## 尚未完成（不能写成发版通过）

- **FPK 与 macOS 安装包尚未重新构建/实机安装**：macOS 二进制只能在 Mac 上编译；正式包按用户要求
  未提前打。打包端须按 0.0.111 重打并执行安装器验证。
- **干净数据根没有模型 Provider**：本轮干净安装只验证了 `/writing` 页面与接口加载；用真实模型跑一次
  生稿与产物下载仍需在打包端或接入模型后补验。
- 生产仍运行原来的四服务混合路径（旧站、旧 API、新智能体、网关），**没有切换路径、没有重启**；
  0.0.110 没有推送、没有打新包。
- 版本已按用户 2026-12-21 指令统一：本次发版完整性修复为 **0.0.111**（根仓 config.py 与新智能体 version/pyproject/uv.lock 同步）；第二轮完善完成后为 **0.0.112**。
- 第二轮智能写作优化（S-377/S-400/S-410/S-412）继续暂停。

## 交接要求（给打包端）

1. 先停发旧 0.0.110；本次重打 **0.0.111**；不要用只含旧仓的脚本出包。
2. 拉取本发布树后，以 `rag-stack` 为主仓库；`kb-next/` 是保留历史的同仓子树，不再单独发布。
3. 用 `deploy/build_fpk.sh` 和 `mac/installer/build.sh` 重打；脚本会先跑完整性检查，失败就停。
4. 干净环境验证：NAS 已从干净源码、全新两套 venv、空数据根验证四组件启动、版本 0.0.111、
   旧站设置六节与 `/writing` 加载、启停（`clean-install/`）；打包端还需重打 FPK/DMG 后实测安装器，
   并在接入模型后验证一次真实/受控生稿与产物下载。任何一项失败都不推送、不出正式包。
5. 旧站页面仍在 rag-stack；不能只打 kb-next，不能恢复已否决的整站新壳。

## 主线与标签

- 2026-12-21 03:17 `fix/release-integrity` 快进合入本地 `master`；源码修复点 `5f3fa8a`，本交接 tag `handoff-lead-20261221-0330`（版本统一为 0.0.111）。
- 未推送 Gitee/GitHub；打包端需从 NAS 主线拉取后再构建。打包端请确认 `mac/installer/build.sh` 的载荷不含 `kb-next/.venv`（若其本地树有该目录）。
