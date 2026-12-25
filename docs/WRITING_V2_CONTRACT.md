# 【已归档】文稿智能体 v2 + 外部采集库 接口契约（仅历史参考）

> **2026-12-26 归档（S-551 / W-41）：本文件记录的是旧 writing_v2 六步流水线，已无生产调用，不得作为当前实现依据。**
>
> **当前唯一写作流程：`kb-next/src/langbot/pkg/product/writing.py` 的 A1–A8 主流程（短稿/推广档走 `build_fast_writing_graph` 快速通道），由产品工作流门禁、写前 prep（`writing_prep.py`）与写作 case 驱动。**
> 旧 `kb-next/src/kb_core/writing/pipeline.py` 的 `run_task` 已 tombstone：调用即抛 `LegacyWritingPipelineError`，不再执行旧六步、自带 fail-open 打包或“修改建议直接替换正文”逻辑；旧模块只保留历史参考/共享纯函数，不得重新接入生产。
> 下列旧接口与目录说明仅为历史记录；实际现行契约见 `kb-next/docs/施工计划-智能写作第二轮完善.md`、`kb-next/docs/施工计划-智能写作多智能体改版.md` 及产品代码/测试。

> 本文件原为旧 writing_v2 并行开发接口约定，现仅作为历史参考保留。
> 历史硬约束（不再约束当前流程）：**禁止修改** `wiki_engine.py`、`hybrid_search.py`、`qa_engine.py`、`insights.py`、`bulk_ingest.py`、`tools/kb_*` 这些原有检索/向量库/Wiki 索引代码。

## 0. 目录与职责

```
extlib/                 外部采集库（分类隔离，独立表，不碰私有 documents 表）
  __init__.py
  config.py             分类定义、开关状态、定时策略、目录
  store.py              两张新表 ext_std / ext_lit 的写入、检索、列表、删除、版本管理
  sources.py            5 个预置采集源（每个源一个 fetcher 函数）
  fetcher.py            HTTP 抓取（allowlist、超时、重试、去付费/登录墙、ghproxy 加速）
  collector.py          采集调度（周任务/手动、增量、失败重试、日志）
  review.py             审核用：列表、通过、删除、质量标记
  tests_*.py            放在 tests/ 下

writing_v2/             文稿对话智能体强制流水线（6 步，不许跳步）
  __init__.py
  spec.py               步骤1 需求解析
  router.py             步骤2 多库路由检索（内部优先）
  draft.py              步骤3 初稿生成（无依据必须打标）
  audit.py              步骤4 合规差异核查表
  revise.py             步骤5 修订迭代（保留痕迹）
  pack.py               步骤6 最终打包（4 件交付物）
  pipeline.py           串联 + 运行记录
  intent.py             判断一句话是不是写作/修改/审查需求

web_ext.py              采集库的前端页面与 API（蓝图式注册，供 app.py 调用一次）
```

复用（只调用，不修改）：
- 私有库检索：`qa_engine.retrieve(query, k=8, filters=None)`
- 切块：`wiki_engine.chunk_text(text, max_len, overlap)`
- 向量模型：`wiki_engine.get_model()`（`SentenceTransformer`）、`wiki_engine.get_db()`（LanceDB 连接）
- 大模型：`llm_client.chat(messages, ...)`
- 日志：`rag_utils.log`

---

## 1. `extlib/config.py`

```python
CATEGORIES = {
    'std': {'name': '行业标准库', 'table': 'ext_std'},
    'lit': {'name': '学术文献库', 'table': 'ext_lit'},
}
EXT_DIR = <config.DATA_DIR>/extlib          # 状态、日志、runs.json 都放这里
def load_state() -> dict      # 缺省 {'std': {'enabled': True}, 'lit': {'enabled': True}, 'schedule': {'weekday': 6, 'hour': 1, 'minute': 0}, 'last_run': None}
def save_state(state: dict) -> None          # 原子写（tmp + os.replace）
def is_enabled(cat: str) -> bool
def set_enabled(cat: str, enabled: bool) -> dict
```

`enabled=False` 时，`router` 与前端都不得再检索该库。

---

## 2. `extlib/store.py`

```python
def ingest_doc(cat: str, *,
               title: str, source_url: str, publisher: str, text: str,
               std_no: str = '', pub_date: str = '', impl_date: str = '',
               doc_type: str = 'pdf', version: str = '', source_name: str = '',
               meta: dict | None = None) -> dict
```
- 返回 `{'ok': bool, 'id': str, 'chunks': int, 'duplicate': bool, 'superseded': [ids]}`
- 去重：`source_url` 相同且 `content_hash` 相同 → `duplicate=True`，不重复入库。
- 版本：同 `std_no` 时，若新文档 `impl_date` 更新 → 旧行 `status='superseded'`，新行 `status='current'`；无 `std_no` 的文献按 `source_url` 覆盖。
- 落表字段：`id, cat, title, std_no, publisher, source_url, source_name, pub_date, impl_date, version, status, chunk_idx, chunk_total, text, vector, content_hash, ingested_at, meta`
- `status` 取值：`current` / `superseded` / `pending`（待人工审核）。

```python
def search(cat: str, query: str, top_k: int = 8) -> list[dict]
```
- 返回 `[{'lib': cat, 'title', 'std_no', 'publisher', 'source_url', 'impl_date', 'status', 'text', 'anchor', 'score'}]`
- `anchor` 形如 `#chunk=3`，供最终素材索引可追溯。
- 只返回 `status in ('current', 'pending')`；`superseded` 不外露（但 `search(include_superseded=True)` 可查）。

```python
def list_docs(cat: str | None = None, status: str | None = None, limit: int = 200) -> list[dict]
def delete_doc(doc_id: str) -> dict          # 删除该文档所有块
def set_status(doc_id: str, status: str) -> dict
def stats() -> dict                          # {'std': {'docs': n, 'chunks': n, 'current': n, 'superseded': n}, 'lit': {...}}
```

---

## 3. `extlib/sources.py`

每个源一个函数，签名统一：

```python
def fetch_<name>(limit: int = 20) -> list[dict]
# 返回候选：[{'title','source_url','publisher','text','std_no','pub_date','impl_date','doc_type','source_name'}]
```

预置 5 个（名字固定，前端/报告里要显示）：

| key | 名称 | 说明 |
|---|---|---|
| `openstd` | 全国标准信息公共服务平台 | 电力/新能源/网络安全公开国标、行标 |
| `nea` | 国家能源局 | 政策文件、技术导则、监管规范、新能源并网 |
| `sgcc` | 国网/南网公开技术白皮书 | 数字化、工控安全、电力监控系统安全 |
| `github` | GitHub 开源电力项目文档 | 经 ghproxy 镜像，仅 doc/pdf/md，不登录不推送 |
| `arxiv` | arXiv / 开放获取论文 | 电力能源、电力 cyber security |

```python
SOURCE_REGISTRY = {'openstd': {'name': '全国标准信息公共服务平台', 'category': 'std', 'fetch': fetch_openstd}, ...}
```

**抓取失败必须如实返回 `[]` 并写日志，不许抛异常中断整轮采集、不许编造文档。**

---

## 4. `extlib/collector.py`

```python
def run(*, trigger: str = 'manual', categories: list[str] | None = None,
        limit_per_source: int = 20, retries: int = 3) -> dict
# 返回 {'run_id','started','ended','trigger','sources': [{'key','name','category','fetched','ingested','skipped','failed','errors':[...] }], 'totals': {...}}
```
- 增量：已入库（`source_url` + `content_hash`）直接 `skipped`。
- 失败重试 `retries` 次（指数退避 1s/2s/4s），仍失败记 `errors` 并继续下一个。
- 落盘：`<EXT_DIR>/runs.json`（保留最近 200 次）+ `<EXT_DIR>/logs/collect_YYYYMMDD.log`。
- 命令行：`python -m extlib.collector --once --trigger manual [--limit 20] [--categories std,lit]`
- 定时：`extlib/collect_cron.sh`（crontab 一行，默认每周日 01:00），**独立进程，不占 DSH 主进程**。

---

## 5. `writing_v2/*` 契约

```python
# spec.py
def parse(task_text: str, hints: dict | None = None) -> dict
# {'task_type': '起草|修改|校对|合规审查|立项审核', 'genre': '请示|报告|通知|函|纪要|立项建议书|审查意见|技术方案|制度|其他',
#  'scenario': str, 'audience': str, 'constraints': [str], 'keywords': [str], 'sections': [str]}

# router.py
def route(spec: dict, *, k_internal: int = 8, k_std: int = 5, k_lit: int = 3) -> dict
# {'materials': [{'lib': '内部私有库'|'行业标准库'|'学术文献库', 'title', 'source', 'anchor',
#                 'text', 'score', 'std_no', 'impl_date'}],
#  'libs_used': ['内部私有库', ...], 'libs_disabled': [...], 'conflicts': [{'internal','external','reason'}]}

# draft.py
def draft(spec: dict, materials: list[dict]) -> dict
# {'text': str, 'unsupported': [{'sentence','reason'}], 'materials_used': [idx...]}

# audit.py
def audit(text: str, materials: list[dict]) -> dict
# {'rows': [{'原文片段','规范原文','不符合点','修改建议','来源库'}], 'score': int, 'checked': int}

# revise.py
def revise(text: str, audit_result: dict) -> dict
# {'text': str, 'changes': [{'before','after','reason','row_index'}], 'diff_md': str}

# pack.py
def pack(run_id: str, spec, materials, draft, audit_result, revised) -> dict
# {'docx': path, 'audit_xlsx': path, 'pending_md': path, 'materials_md': path, 'run_json': path}

# pipeline.py
def run_task(task_text: str, *, hints: dict | None = None, out_dir: str | None = None) -> dict
# {'run_id','ok','steps': [{'name','status','ms','detail'}], 'outputs': {...}, 'spec','materials_summary','audit_summary','pending'}
```

流水线规则（写进代码，不靠提示词）：
1. 六步顺序固定，任一步失败 → 记录失败原因并中止，**不允许跳过自检直接出稿**；
2. 素材必须带库标识；内部库与外部标准冲突时以内部为准，并在 `conflicts` 里留证据；
3. 初稿里凡无素材支撑的句子，必须出现 `【无检索依据，属于推演内容，需人工确认】` 标记；
4. 核查表必须有「来源库」列；
5. 每次运行把全过程落到 `<DATA_DIR>/writing_v2/runs/<run_id>.json`。

---

## 6. `web_ext.py`

```python
def register(app) -> None      # 只注册，不改原有路由
```
需要的路由（前缀 `/api/extlib`）：
- `GET  /api/extlib/stats` → `{'ok':True,'stats':store.stats(),'state':cfg.load_state()}`
- `GET  /api/extlib/docs?cat=&status=&limit=` → 文档列表
- `POST /api/extlib/toggle` `{'cat':'std','enabled':false}` → 开关
- `POST /api/extlib/run` → 触发采集（后台线程，立即返回 run_id）
- `POST /api/extlib/delete` `{'id':...}`
- `POST /api/extlib/approve` `{'id':...}` → `pending` → `current`
- `GET  /extlib` → 页面 `templates/extlib.html`：库开关、统计、采集记录、文档列表（查看/通过/删除）、手动采集按钮

页面是给人审核用的：**不满意就能一键删掉**，删掉的不再被检索。

---

## 7. 实现后补充（与初版契约的差异，均已在代码里）

1. **采集时间可配**（用户要求）：`state['schedule'] = {'enabled','weekday','hour','minute'}`，`weekday` 0=周一…6=周日；新增 `config.set_schedule(**kw)`、`collector.is_due(now)`、`collector.run_if_due()`；`collect_cron.sh` 改为每 10 分钟 `--if-due`，改页面即生效。
2. **前端额外接口**：`GET /api/extlib/schedule`、`POST /api/extlib/schedule`、`GET /api/extlib/run_status`、`GET /api/extlib/runs`。
3. **`store.stats()` 多返回 `pending`**（审核页要用）。
4. **路由器相关度门槛**：`router.MIN_EXT_SCORE`（默认 0.45，`RAG_EXT_MIN_SCORE` 可调）——低于门槛的外部素材直接丢弃，避免噪音混进核查表。
5. **审查类任务多一步 4b**：送审稿本身也逐句比对，核查表行以「（送审稿）」开头；此时章节检查用空骨架（不能拿审查意见的章节去卡送审稿）。
6. **合规得分口径**：高=6 / 中=3 / 低=1，总扣分封顶 90（避免「几处问题」和「几十处问题」都是 0 分）。
7. **BM25 刷新位置**：请求路径保持夜间才刷新；白天由服务端每 30 分钟线程调 `hybrid_search.maybe_refresh()`（`tokens` 缓存存在才增量、负载高跳过）。
8. **准出条件**：一条素材都召回不到时，第 3 步直接 `blocked` 并拒稿，不产出「纯编」的稿子。
