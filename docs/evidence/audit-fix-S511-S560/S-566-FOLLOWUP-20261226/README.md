# S-566 后续只读复核：当前公开树仍有 4 处真实内网部署地址，`secret_scan` 未拦

- 时间：2026-12-26 03:25 CST；分支 `sync-055`；HEAD `92b63a77`；版本 2.0.0；工作区（本证据目录外）干净。
- 性质：**只读复核 + 登记**。不改任何地址、不改 `secret_scan.sh`、不改产品代码/测试/版本；未推送、未打包、未动服务。按铁律新发现只登记 [`docs/ISSUES.md`](../../../../ISSUES.md)（新增 **S-567**），是否修待用户决定。
- 原始输出：[followup.txt](followup.txt)（只输出文件与计数，**不含**地址原文）。

## 1. 事实

- 在受跟踪文件中按「内网 IP」规则做全树 `git grep`（**不经过** `secret_scan.sh` 的占位豁免）：共 4 个文件命中 RFC1918 网段。
- 其中属于**本机真实 LAN 部署地址**（与已发布生产配置同一地址）的共 **4 行 / 2 个文件**：
  - `docs/audit/2026-12-23-bug-ledger.md` 第 33 行 1 处：B-24 修复记录里的生产 `webhook_prefix` 地址（含端口）；引入提交 `c58287ce`。
  - `kb-next/tests/product/test_webhook_prefix.py` 第 15/17/22 行 3 处：测试夹具直接写同一个真实 LAN 地址；引入提交 `b3de502a`。
- 两处**都已在公开 `gitee/main` 树中**：`git show gitee/main:<file> | grep -c` 分别为 1 与 3。
- 其余 RFC1918 命中均为通用测试占位地址（如 `test_skill_install_url_safety.py`、`test_skill_install.py` 里的 10.x / 172.16.x / 192.168.x 测试值），不是真实部署信息。
- `./scripts/secret_scan.sh` 现在仍报 **阻断项 0 / 提示项 2**：脚本第 38 行的 `PLACEHOLDER_RE`（`test|fake|dummy|example|...`）按**行**过滤，上述文档行/测试文件的内容含 `test_webhook_prefix` 或路径含 `test`，4 处命中全被当作占位值放过。
- 其余敏感模式未豁免命中：`privkey/ghp_/AKIA/xox` 0 文件；`sk-` 样式 5 文件（测试/示例/上游文档占位，`secret_scan` 的占位豁免本意）；不是本次发现的对象。

## 2. 判断

- 这是 **S-566 A 的范围外残留 / `secret_scan` 漏判**，不是 A 的回归（A 点名的 `measure-gateway.txt` 4 处已改为 `192.0.2.18`，扫描与 `--rev HEAD` 均为阻断 0）。
- 影响：公开仓库「内网 IP 不进库」的口径（`scripts/secret_scan.sh` 顶部）与当前树实际不一致；公开 `gitee/main` 已含这 4 行。属内网部署信息（LAN 地址 + 端口），**不含凭据或密钥**。
- 此前文档写「当前树已无阻断项」「当前代码树已干净」是按扫描器口径；按 IP 规则全树复核并不彻底。

## 3. 建议最小修法（仅建议，**未做**）

1. **改值**：文档行换 RFC 5737 文档保留地址（如 `192.0.2.x`）；测试 3 处换占位地址（只做等值往返断言，不影响语义），改后跑 `pytest kb-next/tests/product/test_webhook_prefix.py` 复核。
2. **堵漏**：收紧 `secret_scan.sh` 的占位豁免——对内网 IP 规则不因路径/行内含 `test` 字样而豁免（或只认明确的占位符写法），并补「测试夹具含真实 LAN 地址必须被拦」的回归；改扫描器前要先跑现有 `secret_scan` 检查避免误伤。
3. **历史**：这 4 行已进公开历史；是否顺带处理公开历史仍归 **S-566 方案 B** 的用户决定。

## 4. 未做 / 待用户决定

- 未改 `docs/audit/2026-12-23-bug-ledger.md`、未改 `test_webhook_prefix.py`、未改 `scripts/secret_scan.sh`；只在 `docs/ISSUES.md` 登记 **S-567** 并在 HANDOFF 记一笔。
- 待用户决定：**是否把 S-567 排入修复**（小改 4 处 + 收紧扫描器回归）；以及是否做 S-566 B 历史重写。
- 其它待决不变：是否发布（[RELEASE-PREFLIGHT-20261226](../RELEASE-PREFLIGHT-20261226/README.md) 只读预检全绿）；W-54 / S-561 其它部署清洗（NAS 当前不可达）。

## 5. 补充只读复核（2026-12-26 03:27）：关闭占位豁免后的全规则原始命中

- 对 `secret_scan.sh` 全部 BLOCK 规则关闭占位豁免做只读全树复核（只统计行数与逐值分类，**不把命中原文写进仓库**）：除本文件已登记的 **4 处真实内网地址**外，其余原始命中全部是测试占位值/文档示例/代码拼接（`sk-proj-1234…` 固定串、`test-api-key`、`*secret-543`、`<DATABASE_PASSWORD>`），无真实 key/令牌/私钥/个人号码；手机号 1 处是既有的 dmsetup 扇区数误报。
- 受跟踪文件里没有真实 `.env`/`.pem`/`.key`（只有 3 个 `.env.example`）；`Bearer` 长串非占位命中 0。
- 结论：**S-567 的最小修法范围就是 4 处换占位 + 收紧内网 IP 规则豁免并补回归**，不需要扩大到其它规则/其它文件。原始统计见 [scanner-audit.txt](scanner-audit.txt)。
- 仍为只读：未改那 4 处、未改 `secret_scan.sh`，扫描器当前输出仍为「阻断项 0 / 提示项 2」。待用户决定是否修 S-567。

## 6. 收紧占位豁免的约束核对（2026-12-26 03:28，只读）

- 9 处原始内网 IP 命中里有 5 处是通用测试占位，位于 `kb-next/tests/kb_core/test_skill_install_url_safety.py` 第 33/34/35/48 行与 `kb-next/tests/product/test_skill_install.py` 第 168 行（用于验证「私有网段地址被拒」分支的 RFC1918 示例值）；它们被豁免同样来自**文件路径含 `test`**，行内容本身没有 `test/example/...` 关键字。
- 因此**不能简单把路径豁免去掉**：那样这 5 行会被新规则拦下。可行的最小设计是——IP 规则只在**行内容**出现明确占位标记（example/placeholder/fake/dummy/test 等，不按路径判定）时豁免，或由扫描器维护一份「已知通用测试地址」清单；同时给上面 5 行加明确占位标记（或改为带标记的常量）。
- 注意：`test_skill_install_url_safety.py` 这几行用来验证「私有网段被拒」，**不能**换成 RFC 5737 的 `192.0.2.x`（不在 RFC1918 内，会让测试失去原意）——所以是「加标记/入清单」，不是换值。4 处真实值则换 `192.0.2.18`（文档）与 `https://kb.example.com:8765`（测试，等值往返断言不受影响）。
- 影响：S-567 修复范围 = 4 处换占位 + 扫描器 IP 规则豁免收紧（含上述 5 行加占位标记的连带改动）+ 回归测试；仍待用户决定是否修。
