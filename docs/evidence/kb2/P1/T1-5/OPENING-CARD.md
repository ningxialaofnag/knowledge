# T1-5 开工卡

- 任务：P1 / T1-5 技能扩展数据与审计读写
- 看板：`6bbfadd9-5a4a-434f-9500-78294e67fc36`
- 开工时间：2026-12-24 18:20 CST
- 前置：T1-4 已验收（`docs/evidence/kb2/P1/T1-4/ACCEPTANCE.md`）。

## 硬闸门

1. **当前门禁**：P1 门禁内的 T1-5；T1-4 已验收，T1-5 可以开工。
2. **依据条款**：
   - `docs/执行计划-知识中枢2.0-个人版.md` §3 P1 表第 5 行：复用六张 `kbx_*` 表；补读取/写入/同步/重建、revision/digest 校验和审计；`kbx_writing_state` 不迁移、不删除。
   - `docs/任务级执行计划-知识中枢2.0-个人版.md` §T1-5：`skill_meta.py` 作用域读写层；字段不足先在 `meta_json`/`detail` 扩展；旧 revision 拒绝回写；同步/重建入口；当前库副本与全新库验证；当前 22 条与既有 audit 保留。
   - `docs/规范-通用技能包兼容规范.md` §14（SK-15）与 §15/SK-16：revision/digest 写入、拒绝旧 revision、历史只增不删、写审计。
   - `docs/开发手册-知识中枢2.0-个人版.md` §5.2：技能正文是内容源；`kbx_*` 是索引与审计资产；不删不改旧表。
   - 根 `AGENTS.md` 铁律与 `kb-next/AGENTS.md` 开工硬闸门。
3. **本步允许范围**：新增 `kb-next/src/langbot/pkg/product/skill_meta.py`、`kb-next/tests/product/test_skill_meta.py`、`docs/evidence/kb2/P1/T1-5/` 下的证据与只读验证脚本；必要时只做幂等建表，不新增服务/端口。
4. **本步明确不做**：
   - 不删除、不重命名、不迁移任何 `kbx_*` 表；不迁移、不删除 `kbx_writing_state` 的行。
   - 不写生产数据；所有写入只在生产库一致性临时副本、全新临时库和单元测试临时库执行。
   - 不实现 T1-6 URL 安装与安全校验、T1-7 自动安装/改造器、T1-8 改名/别名接口、T1-9 设置页、T1-10 兼容回归；不接 API/UI，不重启服务。
   - 不改技能正文、种子、既有 22 条元数据、既有 audit；不修存量 S-474、S-483。
   - 不加列/表以外的结构；不新增依赖、服务、端口；不推镜像。
5. **验收方法**：
   - 定向测试 `tests/product/test_skill_meta.py`：读写、作用域隔离、并发 revision/digest 冲突、历史保留、审计、全新库建表、settings/alias。
   - `verify_t1_5.py`：只读生产库计数/行哈希；临时一致性副本运行幂等建表与 22 条 rebuild，确认 22 条、旧 52 条 audit、`kbx_writing_state` 5 行保留；全新库建 6 表；旧 revision/digest 冲突。
   - 全量 `check.sh`、kb_core+legacy 回归、ruff/compileall/no_flask/no_cloud；登记 S-474 等存量。
6. **计划外/待确认事项**：无新增计划外事项。T1-2 留下的 `kbx_skill_install.license` 14 条空值由本层同步能力补齐（副本验证 8→21，`capital-21c` 许可仍不编造），生产落库仍按任务边界留到后续接入步骤；S-474（版本测试漂移）与 S-483（git 私有 ref 损坏）保留不修。

## 当前回退点

- 提交前 HEAD：`f47de2e`（T1-4 验收与交接），标签 `handoff-lead-20261224-1817`。
- 本任务只新增数据层、测试、证据；副作用在临时副本，不依赖生产写回。代码回退按本次提交整体回退即可；生产数据与旧表未改。
