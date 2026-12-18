# macOS 版 · 现状与跑法

这个目录是 `知识中枢 0.0.51` 从 NAS（`/vol2/@appdata/trim.knowledgehub/rag-stack`）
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

## 二点五、DMG 安装包（2026-12-13）

    ./mac/installer/build.sh          # → dist/知识中枢-0.0.51-macOS.dmg（24MB）

**为什么是原生 App，不是网页**（用户 2026-12-13 直接质疑过这一点）：

| 做法 | 能检测环境吗 | 体积 | 白屏风险 |
|---|---|---|---|
| 浏览器里的 HTML | 不能。JS 沙箱只给 UA / 语言 / CPU 核数 | 0 | 高（要先起本地服务，端口占用即白屏） |
| Electron 套壳 | 能 | +200MB | 中（启动竞态） |
| **DMG + 原生 App** | 能，直接 `Process` 起 shell | +1MB | 没有 |

冷启动时机器上连 Python 都没有，"用网页装"这条路本身不成立。
装完之后日常的「运行环境」页仍然是 HTML（`env_web.py` + `templates/env.html`）——
那时程序已经在跑，HTML 够用且好改。两边共用 `mac/install.sh` 一套逻辑，不重复。

**安装器的结构**（`mac/installer/Installer.swift`，约 900 行）：

- 6 项清单，**严格按序解锁**：前面没装好，后面的按钮是灰的，写「先完成上一步」
- 检测不自己实现，直接 `install.sh --json` 取；安装也不自己实现，逐项调 `install.sh --step X`
- 输出**流式**显示（`\r` 当"重画这一行"），所以 curl / pip 的进度条是真会动的
- 失败**就地展开**：三条处理办法 + 一行可直接复制的命令 + 「重试」，已装好的部分不重来
- 最后一项「知识中枢程序」本机生成 `~/Applications/知识中枢.app`，并跑一次 `--step verify` 真实验证编码
- 「安装遇到问题？」里有直达系统设置的按钮（`Privacy_FilesAndFolders`、隐私与安全性主页面，已在 macOS 27.0.1 实测能跳到位）

**装在哪**（全部在用户家目录，不动系统）：

    ~/Library/Application Support/知识中枢/      ← 就是 install.sh 的 $ROOT
      ├── 我们的代码（payload 展开）            35MB
      ├── runtime/  python/ venv/ models/       现下现装，约 350MB 下载 / 980MB 落地
      ├── data/ sources/ logs/ exports/         空库，首次建
      └── 安装日志.txt
    ~/Applications/知识中枢.app                  ← 安装器生成，双击即用

**图标**：`mac/installer/AppIcon.icns` 由 `./mac/installer/make_appicon.sh` 从
`static/icon-512.png`（网页同一个暖金图标）生成，和站点图标同源、不另画一份。`build.sh`
把它放进安装器 App 的 Resources，并写进 payload 的 `mac/AppIcon.icns`；`Installer.swift`
生成 `~/Applications/知识中枢.app` 时拷到 `Contents/Resources/AppIcon.icns` 并在
Info.plist 写 `CFBundleIconFile=AppIcon`（0.0.94 起，老版本安装的 App 没有图标是因为漏了这一步）。

**自动升级（0.0.94 起）**：安装包版没有 `.git`，不能走 git fast-forward。自升级器改成按
Gitee `vX.Y.Z` 标签下载源码归档、临时目录预检、只替换程序文件（data/runtime/models/venv 不动）、
`mac/kbctl restart` 验证，失败自动回滚旧程序并顺带刷新 `~/Applications/知识中枢.app` 的版本号与
图标。设计见 `docs/自动升级-设计.md` 的 archive 一节；回归在 `tests/test_archive_update.py`。

**签名**：本机 `security find-identity` 是 **0 个 Developer ID**，所以只能 ad-hoc 签名。
后果是首次双击会被 Gatekeeper 拦一次，要去「隐私与安全性 → 安全性 → 仍要打开」。
装完后生成的 `知识中枢.app` 是本机生成的、不带隔离标记，以后不会再拦。
要彻底消除这一步只有买 Developer ID（$99/年）做公证。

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
2. ~~**打包**~~ → **已做（2026-12-13）**：`dist/知识中枢-0.0.51-macOS.dmg`（**24MB**）。
   DMG 里只有两样：原生 Swift 安装器 + 安装说明。payload 只装我们自己的代码（35MB），
   Python 运行时 / 全部依赖 / 向量模型**现下现装**，不进包。
   构建：`./mac/installer/build.sh`，详见下面第 2.5 节。
3. **检索阈值要按小语料调**：`hybrid_search.MIN_BM25` 默认 8.0 是按 NAS 五万块的
   语料定的；个人机器上几十~几百份资料时，BM25 分数普遍偏低，混合检索会过滤得偏狠
   （向量那一列是准的）。可用 `RAG_MIN_BM25` 覆盖，等有真实语料再定默认值。
4. **BM25 自动重建**：NAS 靠 cron 在凌晨 2-7 点重建；桌面版需要在「入库完成后」或
   「空闲时」触发一次 `bm25_build.py`，否则关键词那一路会停在旧索引上。
5. **Windows**：先不动，等 Mac 版定稿再从同一个 `master` 基线开分支。
