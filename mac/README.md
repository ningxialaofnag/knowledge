# macOS 版 · 现状与跑法

这个目录是 `知识中枢 0.0.51` 从 NAS（`192.168.1.18:/vol2/@appdata/trim.knowledgehub/rag-stack`）
拉过来的副本，在这一分支（`macos`）上改造成能在苹果电脑上安装使用的版本。

NAS 那边照旧用它的 `master`，两边的差异只落在 `mac/` 与后面新增的平台兼容层里；
`master` 分支保持与 NAS 一致，方便对照和把修复回灌过去。

## 一、现在能做什么（2026-12-13 首次跑通）

| 能力 | 状态 |
|---|---|
| 主站 `app.py`（http://127.0.0.1:8765） | ✅ 起得来，`/health` 返回 `status=ok` |
| 检索 API `api_server.py`（:8766） | ✅ 起得来 |
| 首页 / 星云页 / 九页面 UI | ✅ HTTP 200，API 全通；`/`（办公助手）与 `/neural`（知识神经图）截图确认渲染正常 |
| 文本类入库（md/txt/docx 文字层） | ✅ 解析 → ONNX 出向量 → 写 LanceDB，检索 top-1 命中 |
| 扫描件 / 图片 OCR | ✅ 换用系统 **Vision** 框架（`ocr_mac.py`），扫描 PDF 排队 → 识别 → 入库 → 可检索 |
| 业务代码改动 | 只动 3 处平台分派：`bulk_ingest` 的 /proc 收口与 OCR 分派、`ocr_engine.ocr_image` 分派 |

注意：**库是空的**。从 NAS 只搬了程序与模型，`sources/`、`data/` 里的索引没搬
（用户定的：数据不用带，装机的人自己入库）。

## 二、怎么跑

```bash
# ① 一次性：装第三方运行环境（Python 3.12 + 依赖 + 模型，约 350MB 下载 / 47 秒）
./mac/install.sh
# 也可以双击项目根目录的「安装知识中枢.command」，或只看还缺什么：
./mac/install.sh --check

# ② 起服务（主站 + 检索 API）
./mac/kbctl start

# ③ 看状态 / 看日志 / 重启
./mac/kbctl status
./mac/kbctl logs app
./mac/kbctl restart

# ④ 打开
open http://127.0.0.1:8765/
```

`venv/` 是 Linux 带不过来的（NAS 上那份是 x86_64），必须在 Mac 上重建。
重建**不再要求用户自己装 Python**：`install.sh` 会下 python-build-standalone 的
3.12 运行时到 `runtime/python/`，解压即用，不动系统 Python（系统自带的是 3.9.6，
装不了这些依赖）。第三方组件的来源、体积、镜像与故障处理见 `mac/安装说明.md`。

## 三、与 NAS 版的差异（就这些，别再加）

| 项 | NAS | macOS |
|---|---|---|
| 环境变量 | `env.sh`（读 `.env`、`kb-agent.env`、OpenVINO、paddle 缓存） | `mac/env.mac.sh`（绑 127.0.0.1、温度闸置 0、去代理、固定 CPU 推理） |
| 进程管理 | `start.sh` / `run_app.sh` / `restart_app.sh`，靠 `flock` + `ss` + `fuser` + systemd | `mac/kbctl`，靠 `mkdir` 锁 + `lsof` 认端口 + 健康检查轮询 |
| 监听 | `::`（双栈，公网 IPv6） | `127.0.0.1`（桌面应用，不外露） |
| 交付目录 | 共享盘 `/vol2/1000/输出文件/知识中枢输出文件` | 项目内 `exports/`（`config.py` 的四级降级自动落到这里） |
| 推理设备 | CPU / OpenVINO iGPU 可切 | 一律 CPU（onnxruntime arm64） |
| OCR | paddleocr（paddle + paddlex，约 1.1GB 常驻） | 系统 **Vision** 框架（离线、零模型下载、硬件加速） |

`config.py` 本来就靠环境变量，所以路径不用改代码，改 `mac/env.mac.sh` 即可。

## 四、还没做（按顺序）

1. **守护与自启**：NAS 用 cron + systemd；Mac 要用 `launchd`（登录自启、崩溃拉起）。
   现在 `./mac/kbctl start` 起的进程在重启电脑后就没了。
2. **打包**：`.app` + DMG，含模型（468MB）、不含数据、首次运行建空库。
   还需要决定 Python 运行时怎么带（PyInstaller 还是内嵌 venv）。
3. **检索阈值要按小语料调**：`hybrid_search.MIN_BM25` 默认 8.0 是按 NAS 五万块的
   语料定的；个人机器上几十~几百份资料时，BM25 分数普遍偏低，混合检索会过滤得偏狠
   （向量那一列是准的）。可用 `RAG_MIN_BM25` 覆盖，等有真实语料再定默认值。
4. **BM25 自动重建**：NAS 靠 cron 在凌晨 2-7 点重建；桌面版需要在「入库完成后」或
   「空闲时」触发一次 `bm25_build.py`，否则关键词那一路会停在旧索引上。
5. **Windows**：先不动，等 Mac 版定稿再从同一个 `master` 基线开分支。
