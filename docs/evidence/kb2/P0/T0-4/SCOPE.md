# T0-4 个人版范围、测试隔离与验收基线

- 任务：P0 / T0-4（2026-12-24 15:35）
- 运行态：四服务 `active`；8765 `/api/version` = `1.6.6`，`commit=122e272`，`profile=prod`；stage=`step-16-user-shell`；库迁移 `0081_restore_workflow_is_enabled`。
- 性质：只读盘点，不写数据、不改代码、不重启服务。

## 1. 2.0 范围清单

### 1.1 保留并改代码（本次 2.0 核心）

| 模块 | 2.0 内处理 | 对应任务 |
|---|---|---|
| 智能写作 | 需求理解（need_brief）、技能路由与组合、确认卡、多技能注入、四类任务角色子集、插件工具按权限接入写作角色、审校清单与领域包 | P2、P3、P4 |
| 技能/插件资产 | 通用技能包规范、存量元数据补齐、任务包/领域包、目录体检、URL 安装与安全校验、自动安装/改造/中文命名/审计 | P1、P5 |
| 对话助手 | 保留现有主链路；共享技能仓库；只增加技能安装/候选搜索 Host 工具，不改写作角色工具白名单 | T1-6、T1-7、T2-5 |
| 系统设置「插件与技能」 | 局部增强：中文名、用途、来源、许可、版本、启停；URL 安装、候选搜索、改名、启停、卸载；不重画设置页 | T1-9、T2-4、T3-6 |
| 写作页（嵌入主站） | 技能入口从单选扩展为自动/手动多选；确认卡展示理由与集合；已写正文后的切换确认 | T2-4、T2-5、T2-6 |

### 1.2 只读回归（保持现状，不改业务代码）

| 模块 | 验收要求 |
|---|---|
| 知识库/检索/入库/统计 | 现有数据与接口不回归；P4/P6 做数量与查询对照 |
| 知识图谱 | 展示与数据保持；P4/P6 截图回归 |
| 文档管理（文章/目录/WPS 文档/上传） | 保持现有四分区、贴底与数据逻辑 |
| WPS 同步 | 保持持续同步与现有授权链路 |
| 分类设置 | 保持当前 AI 分类与版本 |
| 用户壳/嵌入页 | 保持现有个人版入口与菜单；不切另一套前端壳 |
| 渠道 | 保持当前个人使用渠道；不扩企业渠道（P4/P6 回归） |
| 模型/供应商 | 保持现有；不新增供应商 |
| 模板/Word/公文版式 | 8 套模板与现有版式链路回归 |

### 1.3 不纳入 2.0（个人版不做）

- 企业多租户、企业权限/组织、企业管理、企业渠道与已转交的企业路线。
- 引入 ES、PostgreSQL、多层检索栈等重型架构；不新建数据源、不迁库。
- 上游平台整包替换、跟随上游升级、重建运行副本、新前端壳。
- 自建技能市场/后台；不推 Gitee/GitHub 镜像、不打安装包。
- 不在本计划内的语音转写、自动升级等能力（只登记，不顺手做）。
- 不删除已有未使用能力；如需删除，另列清单并等用户确认。

## 2. 菜单与模块现状

UI 巡检覆盖的八个主菜单（`tools/ui/audit.py` PAGES）：
知识概览（dash）、智能写作（agent）、语义检索（search）、文档库（docs）、知识页（wiki）、知识图谱（nebula）、评估优化（eval）、系统设置（settings）。

当前个人版入口沿用飞牛网关/局域网 8765；不新增独立页面、不新增进程/端口。

## 3. 技能与现有扩展资产

当前 `/api/skills` 返回 22 个技能；数据库 `kbx_skill_meta` 22、`kbx_skill_install` 22、`kbx_skill_version` 22、`kbx_skill_alias` 22。**全部保留，不删除、不覆盖 id/显示名/触发词/别名。**

- 13 个 1.6.6 种子技能（`builtin/skills` 12 个 + `builtin/user_skills` 1 个）：
  `biaoshu`、`capital-21c`、`excel`、`fangan`、`gongwen`、`grilling`、`guifan`、`jiancha`、`jishu-wendang`、`lunwen`、`ppt`、`zhaobiao`、`zhidu`。
- `kbx_skill_meta` 中另有 9 个当前已存在的扩展包：
  `writing-task`、`revise-task`、`review-task`、`polish-task`、`ehs-expert`、`computer-expert`、`legal-finance-expert`、`xiaoshuo`、`shige`。
- 其中 4 个任务包（写作/修改/审校/润色）+ 3 个样板领域包（安全环保/计算机/法律财务）**已在数据中存在**；T1-3 先核对内容/元数据/样例并按规范补齐，**不重复造同名 id**。
- 种子 `grilling`、`jiancha` 在 `kbx_skill_meta` 中 kind 记为 `task`；T1-2 只做规范核对/补字段，不改 id、显示名、触发词、别名。
- 详细逐项对照见 `skill-map.txt`；22 条记录与 `seed_not_in_meta=无`、`meta_not_in_seed=9` 已核对。

## 4. 渠道现状

产品库 `bots` 表只有 1 个渠道机器人：名称「知识中枢 · 微信」，adapter `openclaw-weixin`，enable=1；未盘点/未改动其他渠道，不新增企业渠道。渠道配置含凭据，本证据不记录 token。

## 5. 测试与数据隔离

- 自动化测试（`kb-next/tests/conftest.py`）：任何 pytest 进程把 `KB_ROOT/KB_DATA_DIR/KB_SOURCES_DIR/KB_LOG_DIR/KB_OUTPUT_DIR/LANGBOT_DATA_ROOT` 等全部覆盖到 `KB_TEST_ROOT`（未设置时为 `tempfile.mkdtemp`）；同时清空旧 `RAG_*` 环境变量，避免读生产数据根。
- 手工开发验证：`kb-next/scripts/kbp.sh` 强制 `KB_PROFILE=dev`，默认端口 18765，数据根在 `KB_DEV_ROOT`（默认 `../kb-next-dev`），不写生产 `rag-stack/data`；生产数据只做只读 GET 核对。
- 生产写操作（服务、systemd、数据迁移、重启）必须先在计划/用户批准范围内，并先备份；本任务不执行。
- 隔离验证：`pytest -q tests/kb_core/test_conftest_isolation.py tests/kb_core/test_model_port.py tests/product/test_test_isolation_root.py`；结果见 `isolation.txt`。

## 6. 1.6.6 UI 基线

- 命令：`venv/bin/python tools/ui/audit.py --quick`
- 档位：320x568、375x667、390x844、768x1024、1024x768、1440x900；八页。
- 结果：保存于 `ui-baseline.txt`、`audit-baseline.json`、`ui-baseline-*.png`；末行须 `FAIL: 0`。

## 7. 数据基线（只读）

- `/api/stats`：docs=6548、workdocs=6548、chunks=152805。
- `kbx_skill_meta/install/version/alias` 各 22，`kbx_skill_settings=0`，`kbx_audit_log=52`，`kbx_writing_state=5`。
- 迁移头：`0081_restore_workflow_is_enabled`。
- 本任务前后不做数据写入；T0-1 回退点仍为 `/vol2/@appdata/trim.knowledgehub/kb-backups/kb2-p0-20261224-142424`。

## 8. 结论

个人版 2.0 的代码边界固定为「写作 + 技能/插件资产 + 系统设置/对话助手局部增强」，其他模块只回归；当前 22 个技能资产保留并作为 P1 起点；测试写入与生产数据已隔离；1.6.6 UI 基线作为后续对照。
