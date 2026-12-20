# 第 16 步证据：用户壳迁移与 /writing

> 复核结论（2026-12-20）：首轮 needs_revision → 修复后第 2 轮 **pass**（0 blocker / 0 high / 0 medium / 4 low）。最终结果：smoke 44/44、定向 36 passed、check 715+54、UI matrix/audit 各 70 项 FAIL:0（补入 settings-dirsync 页）；证据与逐项修法见 [`../step-16-rework/README.md`](../step-16-rework/README.md)，独立结论见 [`review.md`](review.md) 与 [`review-2.md`](review-2.md)。

日期：2026-12-20。真实 boot 使用临时 LangBot 根与只读 dev 知识根；生产 `rag-stack` 0.0.109 未改动，也未打 fpk、未推镜像。

## 复跑命令

```bash
cd /vol2/@appdata/trim.knowledgehub/kb-next

# 1) 真实 boot 用户壳冒烟（临时根）
.venv/bin/python tools/smoke_step16.py --json --out docs/evidence/step-16/smoke.json

# 2) 第 16 步用户壳测试与 Webchat/知识/设置回归
.venv/bin/python -m pytest tests/product/test_step16_user_shell.py \
  tests/product/test_webchat.py tests/product/test_knowledge_api.py \
  tests/product/test_step12b_settings.py -q

# 3) 全量检查
./scripts/check.sh

# 4) UI 巡检（需要临时开发服务；playwright 在 rag-stack/venv）
/vol2/@appdata/trim.knowledgehub/rag-stack/venv/bin/python tools/ui/matrix.py
/vol2/@appdata/trim.knowledgehub/rag-stack/venv/bin/python tools/ui/audit.py
```

## 交付内容

- 新增 `src/langbot/pkg/product/web_user/` 用户壳包：
  - `routes_shell.py`：首页 `/`、`/writing`、旧 `/agent` 302、静态资源、概览/设置状态、只读技能与知识参数；
  - `routes_knowledge.py`：检索/问答/文档/知识页/主题/图谱概览兼容接口；
  - `routes_graph.py`：深色知识星图 `/nebula/universe/` 与星云数据接口，复用旧 `universe` 静态页；
  - `routes_materials.py`：会话资料区旧路径兼容，落到 `kb_core.materials` 与 `ProductFileService`；
  - `prefix.py`：`X-Forwarded-Prefix` 对 HTML/JS/CSS 中根绝对路径的改写。
- 用户壳模板：`src/langbot/templates_user/main.html`、`agent.html`；静态资源：`src/langbot/static_user/`。
- 主壳页面：智能写作、知识概览、语义检索、只读文档库、知识页（Wiki 读数）、深色知识星图、评估优化（基础口径）、系统设置六个知识节。
- 产品知识服务新增 `overview()` / `inventory()` / `kpages()` / `graph()`，供用户壳在同进程线程池中调用。
- 知识侧设置：`src/langbot/pkg/product/knowledge_settings.py`；旧 `data/config/system.json` 路径，只允许知识侧白名单字段，不含 `ai.model`/模型密钥。
- 最小开发核心与完整 LangBot boot 都注册同一套用户壳；完整 boot 在 `BuildAppStage` 挂载，旧 `/admin/`、`/api/v1`、`/mcp`、`/api/im/*`、`/api/update/*` 不挂载。
- 产品入口：`main.py` 按手册 3.3 装配 `KB_*`/`LANGBOT_DATA_ROOT`/`API__HOST/PORT` 后调用 `langbot.__main__.main()`；开发启动门禁只检查核心运行时依赖，可选渠道依赖缺失不阻断主站。
- `tools/ui/matrix.py` 与 `tools/ui/audit.py`：迁移到新壳，覆盖 320/390/768/1024/1440 与 14 个页面（含智能写作、知识页、评估优化、设置六个知识节与“入口暂缓”页）。

## 范围与边界

- 文件管理（第三步）按用户要求暂缓：文档库本次为只读清单；上传/新建/改名/移动/删除/目录树等旧文件管理接口和页面未迁入。
- 外部采集、目录同步、旧对话记录同步、运行环境、完整评估器不在本次用户壳迁移中，统一标记为暂缓；不把它们伪装成已完成。
- 第 17 步的智能体六节尚未接入；旧“模型服务/技能库/手机与配对”入口已从新壳移除，模型/渠道/流程等统一在第 17 步接入。
- 知识图谱保持深色，样式不改；只替换数据接入为 `kb_core`。
- 启停：`./scripts/kbp.sh up` 成功（`docs/evidence/step-16/kbp-start.txt`）；脚本默认复用旧仓库只读模型路径，检索返回 200。
- 验证摘要（复核修复后）：`tools/smoke_step16.py` 44/44；`test_step16_user_shell.py` 等定向 36 passed；`./scripts/check.sh` 全绿（715 product + 54 kb_core/legacy）；UI 矩阵 5 档 70 项 FAIL 0，审计 5 档 70 页 FAIL 0；`main.py --profile dev --port 18766` 启动 `/healthz` 200。
- 生产切换仍需用户确认；真实微信扫码仍归第 20 步。
