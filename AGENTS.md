# AGENTS.md — kb-next 施工协议

本仓库是知识中枢第二步智能体改版的**唯一新产品源码树**。旧 `rag-stack` 0.0.109 在切换前继续运行，除计划/证据/交接外不改旧业务代码。

## 开工前

1. 读 `docs/HANDOFF.md`、`docs/施工计划-第二步智能体改版.md` 当前步骤。
2. `git log --oneline -10`、`git status --short`、`git tag --sort=-creatordate | head -5`。
3. 有未提交改动先问清楚是谁的；禁止 `git reset --hard` / `git checkout -- <文件>`。
4. 读 `docs/UPSTREAM.md`，确认本次改动没有越过第 2 步导入的上游边界。

## 做事

- 一件事一次提交；提交正文必须有 **现象 / 根因 / 修法 / 证据** 四行。
- 证据必须指到命令输出或日志；指不到就不写“已修复”。
- 每一步：先定验收 → 改代码 → 跑验收 → 存 `docs/evidence/step-<n>/` → 提交 → 更新 HANDOFF。
- 一条门没过，停在原地并登记阻塞，不口头“差不多完成”。
- 改界面跑 UI 审计（新仓库的用户壳在第 16 步才迁入；管理端不构建）。
- 数据写入只进 `../kb-next-dev`；`rag-stack/data` 只读。
- 不提前打 fpk；不推外部镜像；不在生产数据上做破坏性测试。
- 必做/禁做清单：不得绕过 NativeHostAPI 用 Plugin Runtime/MCP/HTTP 调知识；不得把 `/admin/` 或 LangBot React 重新引入。

## 收工

```bash
git status --short
git tag handoff-<名字>-$(date +%Y%m%d-%H%M)
```

- 更新 `docs/HANDOFF.md`（当前状态、改了什么、剩余、下一步）。
- tag 前确认 `git status` 干净。
- 版本号只认真实值：`pyproject.toml`、`src/langbot/pkg/product/version.py` 与 git 历史。

## 第 2 步边界

- 允许：导入上游、最小开发核心、V0A 原型/证据迁入、许可/品牌/外链清单。
- 不允许：`kb_core` 抽离（第 3 步）、真实主 Agent 接管（第 6 步）、用户壳/管理设置（第 16/17 步）、删除 LangBot RAG/MCP/云功能（第 10–12 步）。

