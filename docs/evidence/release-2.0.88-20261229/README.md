# 2.0.88 工程记录（2026-12-29）：文档管理与系统设置归位，采集文档与对话分门别类

## 现象（用户反馈）

- 文档管理里“乱七八糟”：外部采集 2405 份文件套在 `我的文档/外部采集/<类别>/<来源>/<标题>__hash.ext`，与用户自己的文档混在一起；
- 文档管理「上传文章」下面的“入库进度与资料目录”（含 2.0.81 新增的暂停/恢复/立即检查）与系统设置 → 资料目录打架；
- 对话记录只有 豆包/巴比/DSH 之类来源，DSH 的对话不区分来自看谱软件、知识中枢、Apple Music 等哪个软件，没法按软件找。

## 修法

1. `kb-next/src/langbot/templates_user/main.html`：文档管理「上传文章」只保留上传；移除重复的入库进度/资料目录面板及其加载调用；系统设置里的资料目录提示改为“入库进度与暂停/恢复/立即检查在系统设置 → 资料目录”。
2. `templates/main.html`：旧壳「系统设置 → 资料目录」新增入库状态徽标与 暂停入库 / 恢复入库 / 立即检查入库 三个按钮（沿用 `/api/ingest/control|pause|resume|kick`），旧壳新增 `dsIpLoad/dsIpAct/dsIpPause/dsIpResume/dsIpKick`。
3. `extlib/kbdirs.py`：文档库根直接建 `学术文献/技术规范/行业标准/法律法规/政策/制度` 六个分类文件夹；法律法规库按标题性质再分 `法律法规/政策/制度`；文件名去掉末尾 `__<8位sha>`；台账写到各分类目录；新增 `migrate_legacy_layout()` 迁移旧 `外部采集/<类>/<来源>/<文件>`（同名同内容核验 SHA-256 后去的重复，不同内容加哈希后缀，不丢文件）。
4. `dsh_conv_sync.py`：`app_label_from_session_path()` 解码 DSH 的 `sessions/--Users-kevin-~XXXX--` 工作目录名（`~XXXX` 是 Unicode 码点）得到所属项目；Aria Music Server→Apple Music、wenya→文砚、knowledge-hub→知识中枢；新消息写 `app_label`，`backfill_app_labels()` 给既有归档补 `app_label`。
5. `conv_origins.message_origin()` 把 `app_label` 附在来源显示里（如“本机 Mac · DSH · 看谱软件”）；`organizer.organize_conversations()` 输出到 `整理库/对话记录/<软件>/<年份>/`，旧副本在没有改自定义名时自动迁入新文件夹；manifest 记 `app_label`。
6. `tests/test_conv_labels.py`：修复旧测试只 monkeypatch `read_session_events` 导致 2.0.79 流式读取后失败的问题（同时 patch `iter_session_events`），并更新来源显示断言。

## 验证（本地，2026-12-29 15:20 前后）

- `venv/bin/python tests/test_extlib.py`：250 项全过（含 6 个分类目录、法律三分类、旧布局迁移）。
- `venv/bin/python tests/test_organizer.py`：28 passed, 0 failed。
- `venv/bin/python tests/test_organizer_manage.py`：35 passed, 0 failed。
- `venv/bin/python tests/test_conv_labels.py`：50 passed, 0 failed。
- `venv/bin/python tests/test_conv_sources.py`：ALL PASS。
- `app_label_from_session_path` 单测：看谱软件 / 看谱软件-guitar-score / 知识中枢 / Apple Music / 文砚 全部识别正确；组织器输出 `整理库/对话记录/看谱软件/2026/...md`。
- 两壳 inline JS 用 node --check 全部通过（旧壳 4 块、新壳 2 块）。
