# Windows 标准非管理员用户首用验收（2.0.69）与 S-709 发现

时间：2026-12-27 15:24–15:37（Asia/Shanghai）。环境仍是 Windows 11 ARM64 的 x64
模拟层（无 AVX），不是真正 x86-64/Windows 10 验收。测试时安装目录临时覆盖了 S-709
的两份检索修复文件；该修复随后已随 **2.0.70** 正式发布并升级（见
[`../../release-2.0.70-20261227/README.md`](../../release-2.0.70-20261227/README.md)）。

## 临时账号与隔离知识根

- 用 SYSTEM 创建临时本地用户 `kbqa`，只属于 `Users`，`ADMIN_GROUP=False`、`ELEVATED=False`
  （`01-create-user.txt`）。
- `prlctl exec --user kbqa` 跑在会话 0、`USER_INTERACTIVE=False`、`USERPROFILE=C:\Users\Default`，
  不能代表桌面登录；因此改用当前会话的 `Start-Process -Credential ... -LoadUserProfile`
  启动 `kbqa` 的进程：`USER=KEVINFANG4787\kbqa`、`SESSION=1`、`USER_INTERACTIVE=True`、
  `USERPROFILE=C:\Users\kbqa`，`explorer` 也在会话 1（`03-logon-session.txt`、
  `04-standard-logon-probe.txt`）。
- `kbqa` 自己的 `%APPDATA%\知识中枢\知识存储位置.txt` 指向新建空目录
  `C:\Users\kbqa\kb-root-a10`（`05-prepare-root.txt`）；没有复用 kevin 的知识根
  `C:\kb-root60`，没有复制其文档、配置或凭据。
- 以该标准用户启动已经安装的 `C:\kb60\知识中枢-2.0.60`（`runtime\venv` 仍是同一份）。
  `kbshell.py` 在 `kevin` 实例占用 8766/8767/8770/8771 时，自动选到
  **http=8768 / legacy=8772 / api=8769 / agent=8773**（`08-kbqa-ports-and-owners.txt`）；
  WebView2 页面 `http://127.0.0.1:8768/?page=agent`，标题「知识中枢」，所有服务
  进程 owner 为 `kbqa`（`07-services-and-cdp.txt`、`08-*.txt`）。

## 2.0.69 修复前：空知识根首次上传与精确词失败

1. 首屏：`/api/about`=2.0.69 / `032c9d4a2239…`，版本 2.0.69 可见，文档 0、块 0、节点 0；
   10 个导航项正常，页面错误 `[]`（`09-home-probe.txt`、`10-api-probe-empty-root.txt`）。
2. 经真实 WebView2 文档管理的 iframe 上传 `kbqa-standard-user-a10.txt`（自建测试文本，
   root=230 字，含唯一词「青松九号」）：T+6s `pending`，**T+36s `completed`、
   `ingested=true`、可检索**；页面错误 `[]`（`11-upload.txt`）。空根未被污染，仍只有
   这一篇（`13-search-api.txt`）。为隔离，没有让该账号编译知识页/调用模型。
3. 搜原文精确词 `青松九号`：**网页与 `/api/search` 都返回 0 条**（`12-search.txt`、
   `13-search-api.txt`）；同一时刻长句「夜间巡检复核口令是什么」能命中同一 230 字块
   （`vec_score=0.4518`）。
4. 放宽阈值 `min_bm25=0&min_sim=-1` 后该块能被召回，但 **`exact=false`、`kw_score=0`**
   （`16-search-threshold-probe.txt`）；App 日志显示 BM25 已用 **1 块** 构建完成
   （`15-app-log-excerpt.txt`），不是索引未刷新。

根因与修复见 [`../s709-standard-user-single-chunk-exact/`](../s709-standard-user-single-chunk-exact/)：
单块语料的 BM25 IDF 全为负，`hybrid_search` 把负分候选过滤掉且只在那里计算 exact。

## 修复覆盖后复核

- 把主线 S-709 修复后的 `hybrid_search.py`、`kb-next/src/kb_core/retrieval.py` 覆盖到
  测试安装目录；两份 SHA-256 与主线一致（`../s709-standard-user-single-chunk-exact/installed-overlay.txt`、
  `host-hashes.txt`）。只替换这两个文件，没有改知识根或配置。
- 重启标准用户壳后（由于主用户窗口在关闭步骤中被一并关闭，空闲端口重新选为
  `8766/8767/8770/8771`），同一标准用户、同一 1 篇/1 块知识根：
  - 网页搜「青松九号」：**1 条结果、显示「原文命中」、包含「青松九号」**，
    `ERRORS []`（`21-search-after-fix.txt`）。
  - `/api/search`：`count=1`、**`exact=true`**、`kw_score=-0.55`、`vec_score=0.0133`、
    `matched=向量+关键词`；长句仍命中（`22-api-search-after-fix.txt`）。
  - 网页搜「蓝鲸七号」：0 条。`24-search-isolation-after-fix.png` 是这一隔离检查的
    截图（不是成功词截图；成功词由 `21`/`22` 的文本记录证明）；`23-home.png` 是上传后首屏。

## 收尾与操作注意

- 临时用户、整个 `C:\Users\kbqa`（含隔离知识根和指针）及 `C:\Users\Public\kbqa_*`
  已删除；复查 `LOCAL_USER_EXISTS=False`、`PROFILE_EXISTS=False`、`PUBLIC_LEFT=` 空
  （`26-cleanup-user.txt`）。
- **测试脚本失误**：关闭标准用户窗口的脚本按窗口标题遍历，当时两个用户各自都有一个
  「知识中枢」窗口，`17-close-before-patch.txt` 记录关了 3232 和 8316 两个窗口；
  两个实例的四服务随之停止，没有改数据。标准用户测试结束后已重新启动主用户窗口，
  8766/8767/8770/8771 四服务 200、`/api/about`=2.0.69 / `032c9d4a2239…`（`27-restore-kevin-app.txt`）。
- 测试账号只验证了“标准非管理员交互会话中可启动、上传、检索已安装的软件”，不是
  一次标准用户全新安装（当前无 AVX 环境会被安装器的真实 OCR 检查按设计拒绝），也不
  等于真正 x86-64/Windows 10/第三方杀毒/真实 PaddleOCR 验收。
- 复现脚本（不含任何临时账号密码）在 `scripts/`；测试启动器含临时口令，未入库。

## 原始文件索引

`01` 创建用户 · `03`/`04` 标准用户交互会话 · `05` 隔离根 · `06`/`07`/`08` 启动与端口 ·
`09`/`10` 首页与空库 · `11` 上传 · `12`/`13`/`15`/`16` 修复前检索 · `17` 关闭（含脚本误关主窗记录）·
`18` 覆盖后重启 · `21`/`22`/`23`/`24` 修复后检索与界面 · `25`/`26`/`27` 收尾恢复。
