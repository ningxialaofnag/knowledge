# 2.0.87 工程记录（2026-12-29）：外部采集不限条数 / 默认 24 小时 / 相关性 / 知识库分类目录

## 现象（用户反馈）

- 点「立即采集」，四个外部库合计只有 13 条左右；来源里“应该有很多”，实际采得极少。
- 「系统设置 → 采集设置 → 定时与频率」默认是“每周日 01:00”，不是用户要求的默认 24 小时一次。
- 不相关内容混进库：`std` 里有 `roylee0704/react-flexbox-grid`、`moumen-soliman/uitripled` 前端组件库；`law` 有《消耗臭氧层物质进出口管理办法》《新化学物质环境管理登记办法》；`spec` 有《医疗机构水污染物排放标准》《非道路移动机械环保信息公开技术规范》。
- 采集内容只在 `外部采集/files/<库英文key>/<源>/` 归档和 `整理库` 自动分类里，知识库目录（`我的文档`）下没有按采集库建立的分类目录。

## 根因

1. 知识库卡片「立即采集」走 `/api/libraries/refresh`，`app.py` 的 `LIB_REFRESH` 写死 `limit_per_source=3`，把“每源每次”设置完全忽略；定时采集默认 20 也低于期望。
2. `extlib/config.py` `DEFAULT_SCHEDULE` 为 `weekly`（周日 01:00）；`templates/extlib.html`、`templates/main.html` 的默认常量同样是 weekly。
3. 各源限制过死：国标接口只取 `pageNumber=1` 且 `pageSize<=20`（实测「电力」total=629）；arXiv `max_results<=50` 且查询写死包含通用 “cyber security”；GitHub 8 个仓库 × 3 篇；静态列表页（能源局法规 93 锚点、生态环境部法规 223 锚点、标准发布 181 锚点）只取 `limit` 条。
4. 默认关键词含「办法 / 条例 / 规定 / 意见 / 决定」等文体词，任何法规都会命中；`relevance_reject` 只在 `must_include` 有值时过滤，默认不设防。
5. 采集成品只调 `organizer.organize_file` 写 `整理库`，没有在 `我的文档` 下按采集库分类建目录。

## 修法

- `extlib/config.py`：`DEFAULT_SCHEDULE = interval/24h`；`DEFAULT_CAT_SETTINGS.max_per_source = 0`（0=不限）；`DEFAULT_KEYWORDS` 只保留电力/能源/电网/储能/新能源/安全/数据安全/网络安全/工控/数字化等领域词（学术库用英文领域词）；`_merge_state` 旧状态迁移（`settings_rev<2`：旧默认每周日 01:00 → 每 24 小时、旧默认每源 20 → 0、旧默认关键词 → 新领域词；用户自定值不动），保存后写 `settings_rev=2`；`relevance_reject` 英文不区分大小写。
- `extlib/collector.py`：`limit_per_source=None` 时按各库设置（0=不限，采集源给 1000 安全上限防站点异常无限翻页）；未填 `must_include` 时把「采什么（关键词）」当作相关性条件（中文站点按标题判，arXiv/GitHub 可看摘要/正文，避免页脚“国家能源局”链接把环保/医疗文件误放行）；run 开始时建知识库分类目录；入库/归档后 `kbdirs.mirror_file` 同步知识库目录。
- `extlib/sources.py`：国标接口按 `pageNumber` 翻页直到 `total` 取尽（上限 200 页/词）；arXiv 用领域关键词拼查询并翻页（每页 50，最多 20 页）；GitHub 扩到 15 仓 × 5 篇、`per_page=8`；静态列表页在 limit 很大时取完当页所有命中的链接。
- `app.py`：`LIB_REFRESH` 去掉 `limit_per_source=3`，改为 `c.run(trigger="manual", categories=[...])`，跟随设置。
- `web_ext.py`：设置接口允许 `max_per_source` 0..100000；fallback schedule 改 interval/24h。
- `extlib/kbdirs.py`（新增）：`我的文档/外部采集/<行业标准|学术文献|法律法规|技术规范>/<来源显示名>/<原归档文件名>`，硬链接优先、失败复制；每类 `_来源台账.json` 记录标题、source_url、发布机构、归档时间；没有归档原件的元数据/摘要条目生成 `<标题>__<sha8>.txt`（正文含标题、来源 URL、发布机构、发布日期、采集时间）放进同一分类目录；`mirror_existing()` 可把已有归档与库内条目补同步进知识库目录（跳过不相关、按来源 URL 去重）。
- 前端：`templates/main.html`、`templates/extlib.html` 默认定时改 interval/24h，每源每次输入允许 0..100000 并提示 0=不限。

## 验证

- 本地回归：`tests/test_extlib.py` **240 项全过**（含新增：默认 24 小时 + 旧状态迁移、每源 0=不限且相关全部入库、不相关 1 条被过滤、显式上限 2 生效、知识库 4 个中文分类目录创建、重复同步幂等、来源台账记录 URL/标题/发布机构）；`test_extlib_kpage.py` 67 项、`test_extlib_zh.py` 77 项、`test_web_ext.py` 30 项全过；`tests/test_legacy_formats.py` 97 项、`tests/test_ocr_backend.py` 9 项全过；`py_compile` 通过。
- 飞牛 2.0.87 实机验证：`/api/extlib/settings` 返回 schedule `{freq: interval, interval_hours: 24}`、`next_run=2026-12-30T12:39`；四库 `max_per_source=0`；关键词迁移为新领域词（law 无 办法/条例/规定）。通过 `/api/libraries/refresh`（用户点的知识库卡片「立即采集」）触发 law：extlib 日志 `run=20261229_125440_162bdb trigger=manual categories=law limit=None`，`fetched=67 ingested=64 skipped=3 filtered=0 failed=0`；`/api/extlib/stats` law docs 6 → 70。`我的文档/外部采集/` 建出 行业标准/学术文献/法律法规/技术规范 四个目录，`法律法规/` 下同步 64 份原件（另有 `_来源台账.json`）。
