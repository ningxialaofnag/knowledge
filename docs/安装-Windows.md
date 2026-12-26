# 在 Windows 10 / 11 上安装知识中枢

> **当前状态（2.0.53）**：2.0.53 修安装自检（S-667：同一判断校验 Python 3.12 与 64 位）与状态退出码（S-668：服务异常时 `kbctl status` 返回非零，查看状态窗口会停住）；2.0.51 首次提供 **Windows 源码安装器**（`windows\安装知识中枢.cmd`）
> 与本地服务入口。它需要先装 64 位 Python 3.12，不包含 Windows 原生桌面壳、卸载器，
> 也**没有在 Windows 实机上验收**；因此 A-10 仍未关闭，不能把本节当作实机可用承诺。
> macOS 请看 [安装-macOS.md](安装-macOS.md)，飞牛 NAS 请看 [安装-飞牛NAS.md](安装-飞牛NAS.md)。

## 你需要准备

- Windows 10 / 11 **x64**；
- 64 位 **Python 3.12**（安装时勾选 “Add python.exe to PATH” 更方便）；
  - 官网：<https://www.python.org/downloads/windows/>
- 能访问模型站点与 PyPI 镜像的网络；
- 首次安装建议至少 5 GB 可用空间（两个 venv、依赖与模型；PaddleOCR 模型在第一次
  OCR 时另下）；
- 一个用来保存全部知识数据的文件夹（第一次安装会先问）。不要选桌面程序目录本身；
  可以是任意可写磁盘上的文件夹，例如 `D:\知识中枢资料`。

## 下载与首次安装

1. 从 [下载页](下载.md) 下载当前版本的 `知识中枢-<版本>-Windows-x64.zip`。
2. 解压到普通用户可写的位置（不要解压到 `C:\Windows`、`C:\Program Files` 或
   `C:\Program Files (x86)`）。
3. 双击解压目录里的 `windows\安装知识中枢.cmd`。
4. 安装器先问 **知识存储目录**，再依次：
   - 建 `runtime\venv`（旧站）与 `runtime\agent-venv`（新智能体）；
   - 装旧站依赖 `deploy\requirements-windows.txt`（含 ONNX 编码器与 PaddleOCR）
     和新智能体依赖 `deploy\requirements-agent.txt`；
   - 下载并校验 ONNX 向量模型与 tokenizer；
   - 做一次实际编码/导入自检；
   - 调 `windows\kbctl.py start` 启动四个本地服务，并打开 `http://127.0.0.1:8765/`。
5. 看到「安装完成」后即可使用；以后双击 `windows\启动知识中枢.cmd` 启动，
   `windows\停止知识中枢.cmd` 停止，`windows\查看状态.cmd` 看四个服务状态。

安装中途失败会保留已完成的步骤：重新双击 `安装知识中枢.cmd` 会跳过已完成项；
旧站和智能体的 pip 日志分别在 `runtime\cache\pip-win-旧站.log` 与
`runtime\cache\pip-win-新智能体.log`，四个服务的日志在所选知识根的 `日志\`（旧布局为
程序目录 `logs\`）。

## 数据放在哪里

- 首次安装选定的目录就是**唯一知识存储根**：原件库、整理库、对话记录、外部采集、
  系统数据、日志与导出都在它下面。
- 应用级指针是 `%APPDATA%\知识中枢\知识存储位置.txt`；服务通过
  `windows\kbctl.py` 读取它。
- 程序目录 `runtime\`（Python 虚拟环境）和 `runtime\models\`（向量模型）是可重建的
  运行环境，不是知识数据；升级只换程序文件，不覆盖它们。

## 当前边界

- **没有 Windows 桌面壳**：入口是命令行脚本 + 浏览器 `http://127.0.0.1:8765/`；
  没有安装/卸载向导弹窗，也不会自动开机启动。
- **需要 Python 3.12 x64**：安装器不会自动下载 Python；Python 不在时 `.cmd` 会给出
  python.org 下载地址。
- 自动升级（源码包模式）会使用 `windows\kbctl.py restart` 重启，并优先比对
  `deploy\requirements-windows.txt`；这条路径与安装器一样**尚未在 Windows 实机验证**。
- OCR 使用 PaddleOCR；首次识别扫描件时可能需要下载其模型。Windows 实机上的 Paddle
  安装体积、首次模型下载与识别效果未验收。
- Windows 实机上的启动、更新、文件权限、杀毒软件拦截、ARM64 与 32 位系统均未验收；
  ARM64 请暂时不要按本文安装。

## 故障排查

1. **提示需要 Python 3.12**：装 64 位 Python 3.12 后重开命令行；确认 `py -3.12 -V`
   或 `python -V` 可用。
2. **依赖安装失败**：看 `runtime\cache\pip-win-*.log` 的末尾；安装器会自动依次尝试
   清华、阿里云、PyPI 三个源。
3. **模型下载/校验失败**：重跑安装器会重下缺失或校验不一致的 `.part`；确认网络能打开
   `modelscope.cn`。
4. **启动失败**：先运行 `windows\查看状态.cmd`，再按上面的日志路径看对应服务日志；
   端口 8765 / 8766 / 8770 / 8771 不能被其他程序占用。
5. **知识存储目录没接上/不可写**：`windows\kbctl.py` 会拒绝启动，不会偷偷写程序目录或
   新建缺失的外接盘目录；把盘接好后重新启动即可。
