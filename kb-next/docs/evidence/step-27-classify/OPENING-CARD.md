# 开工卡 · 分类设置（S-27/S-28/S-29）

2026-12-22 20:50

## ① 当前步骤 / 门禁

- 事项：用户 20:39 回复「我都同意，通过，继续把没开工的开工，把没搞完的搞完」，批准开工知识图谱分类方案 S-27/S-28/S-29（此前「方案已改（未开工）」）。
- 依据：`docs/PLAN-分类设置.md` §4（界面）、§4.4 命名、§4.5 两级结构、§5 数据模型、§6 稳定性、S-27~S-29 行长；用户 2026-12-11 三句话（星系数不固定 / 名字可改重名不拦 / 对话记录分层）。
- 版本：当前 1.5.0，未升版；本轮不升版、不推镜像、不打 FPK。

## ② 本步允许范围

1. `kb-next/src/langbot/pkg/product/classify.py`：分类服务——自动星系数 k=round(√(n/30))（6–40，候选 ±2 用轮廓系数选）、手动 8–40、单星系 >2000 自动分层、k 变化按质心余弦 ≥0.90 继承旧名、对话记录独立顶层星系+子类（parent_id/level、值守默认折叠）、name_ai/name 单向别名、重名只提示不拦、空名拒绝、草稿→命名→应用→回滚与变更记录。
2. `kb-next/src/langbot/pkg/product/web_user/routes_classify.py` + `__init__.py` 注册；`kb-next/gateway/kb_gateway.py` 接管 `/api/classify*` 与新设置 JS。
3. `kb-next/src/langbot/templates_user/main.html` 系统设置新增「分类设置」页签与面板；`static_user/ui-v2/settings-classify.js`：机制卡片、星系数自动/手动、开始分类、草稿命名/应用/放弃、改名/恢复 AI 原名/重复名淡提示、体检与回滚。
4. `kb-next/src/langbot/pkg/product/web_user/nebula_tree.py`：应用后的分类（current.json）供知识图谱层级视图使用，旧离线文件继续兜底。
5. 测试 `kb-next/tests/product/test_classify.py`；UI 巡检（matrix/audit/settings_check 相关）与证据写入 `kb-next/docs/evidence/step-27-classify/`。

## ③ 明确不做

- 不做关系层（§10）、不做 C 自定义目录 / D 按规则两种机制（本轮先落 A 快速聚类 / B AI 精分；计划里保留，后续开工）。
- 不改旧站 UI/菜单；不新增进程/端口/服务；不改采集/WPS/写作；不在生产数据上做破坏性分类（只写 `data/classify/` 新文件，旧离线文件保留）。
- 不自动应用草稿（必须人工命名后点应用）；不自动改夜批调度（本轮先支持手动一键分类）。

## ④ 验收

- `test_classify.py`：自动 k、继承旧名、重名不拦、空名拒绝、name_ai 不被覆盖、对话记录顶层星系+值守折叠、apply/rollback、API。
- `check.sh` / 定向 pytest 通过；`matrix.py --pages settings` 0 问题、`audit.py --pages settings --quick` FAIL:0（如 CI 可用）。
- 证据与台账回填，提交四行说明，更新 HANDOFF。
