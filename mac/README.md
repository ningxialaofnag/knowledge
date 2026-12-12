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
| 首页 / 星云页 / 九页面 UI | ✅ HTTP 200，API 全通（空库） |
| 现有代码改动 | ✅ 零改动（没动业务代码，只加了 `mac/`） |

注意：**库是空的**。从 NAS 只搬了程序与模型，`sources/`、`data/` 里的索引没搬
（用户定的：数据不用带，装机的人自己入库）。

## 二、怎么跑

```bash
# ① 一次性：建 arm64 环境（约 5 分钟，1.7GB）
python3 -m venv venv
./venv/bin/pip install -i https://pypi.tuna.tsinghua.edu.cn/simple \
  -r deploy/requirements-server.txt

# ② 起服务（主站 + 检索 API）
./mac/kbctl start

# ③ 看状态 / 看日志 / 重启
./mac/kbctl status
./mac/kbctl logs app
./mac/kbctl restart

# ④ 打开
open http://127.0.0.1:8765/
```

`venv/` 是 Linux 带不过来的（NAS 上那份是 x86_64），必须在 Mac 上重建；
版本按 `deploy/requirements-server.txt` 逐个钉死，Apple 芯片都有 arm64 轮子。

## 三、与 NAS 版的差异（就这些，别再加）

| 项 | NAS | macOS |
|---|---|---|
| 环境变量 | `env.sh`（读 `.env`、`kb-agent.env`、OpenVINO、paddle 缓存） | `mac/env.mac.sh`（绑 127.0.0.1、温度闸置 0、去代理、固定 CPU 推理） |
| 进程管理 | `start.sh` / `run_app.sh` / `restart_app.sh`，靠 `flock` + `ss` + `fuser` + systemd | `mac/kbctl`，靠 `mkdir` 锁 + `lsof` 认端口 + 健康检查轮询 |
| 监听 | `::`（双栈，公网 IPv6） | `127.0.0.1`（桌面应用，不外露） |
| 交付目录 | 共享盘 `/vol2/1000/输出文件/知识中枢输出文件` | 项目内 `exports/`（`config.py` 的四级降级自动落到这里） |
| 推理设备 | CPU / OpenVINO iGPU 可切 | 一律 CPU（onnxruntime arm64） |

`config.py` 本来就靠环境变量，所以路径不用改代码，改 `mac/env.mac.sh` 即可。

## 四、还没做（按顺序）

1. **入库链路**：`bulk_ingest.py` 里有 `os.sched_setaffinity()`（绑核）和
   `/sys/class/thermal/thermal_zone1/temp`（温度），macOS 上都没有；`night_worker.py`、
   `doctor.py`、`shard_probe.py` 也读温度。现在只是没跑到，跑到就报错。
2. **OCR**：`ocr_engine.py` 依赖 paddle + paddleocr，官方没有 macOS arm64 轮子。
   计划换 macOS 自带的 Vision 框架做识别（影响面：扫描件/图片入库）。
3. **守护与自启**：NAS 用 cron + systemd；Mac 要用 `launchd`（登录自启、崩溃拉起）。
4. **打包**：`.app` + DMG，含模型（468MB）、不含数据、首次运行建空库。
5. **Windows**：先不动，等 Mac 版定稿再从同一个 `master` 基线开分支。
