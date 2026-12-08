# 第三阶段报告：系统设置页完善与真实生效验证

生成时间：2026-12-03 18:30  
项目目录：`/vol2/@appdata/trim.openclaw/rag-stack`  
服务：`http://127.0.0.1:8765`（app.py，当前 PID 见 `logs/app.pid`）

---

## 一、交付概览

本阶段完成了系统设置页的模型服务管理、缺失控件补齐、设置项真实生效改造、状态标签与视觉分组。

| 交付项 | 状态 |
|---|---|
| 模型服务多服务商管理（DeepSeek/OpenAI/Google/自定义） | ✅ 完成 |
| API Key 密码输入、`••••••••` 回显、清除按钮 | ✅ 完成 |
| 真实连接测试（成功/失败 + 耗时 + 可用模型） | ✅ 完成 |
| 连接状态颜色区分（已连接/未配置/连接失败/未测试/已禁用） | ✅ 完成 |
| 新增 `GET/POST/DELETE /api/models`、`POST /api/models/test` | ✅ 完成 |
| API Key 安全存储（OpenClaw 引用优先 + 本地加密 + 0600） | ✅ 完成 |
| 补齐 `schedule.doc_batch`、`upload.inbox_dir/doc_dir` | ✅ 完成 |
| 逐项验证 22 个设置项真实生效 | ✅ 21/21 后端隔离测试 + 19/19 UI 测试 |
| 设置页状态标签（已生效/需重启/仅显示/未生效） | ✅ 完成 |
| 分组、保存全部、最后保存时间 | ✅ 完成 |
| 前端截图 | ✅ `shots/settings_phase3_final.png` 等 |

### 修改前备份

备份目录：`backups/phase3_20261203_181527/`

包含：`app.py`、`config_manager.py`、`llm_client.py`、`knowledge_evolve.py`、`auto_worker.py`、`conv_graph.py`、`upload_handler.py`、`insights.py`、`night_run.sh`、`templates/main.html`、`templates/main.unminified.html`、`data/config/system.json`。

### 文件变更

| 文件 | 变更 |
|---|---|
| `model_manager.py` | **新增**。多服务商配置、密钥加密、真实连通性测试 |
| `app.py` | 新增 4 个模型服务 API；设置状态返回 22 项 effects 与保存时间 |
| `config_manager.py` | 新增 `EFFECTS` 生效注册表、`_saved_at`、0600 权限 |
| `llm_client.py` | 按 `ai.model` 选择启用的服务商；支持 Google/OpenAI 兼容；禁用后不回退 |
| `insights.py` | 模型状态改为读取 models.json；支持缓存失效 |
| `knowledge_evolve.py` | 读取 `graph.auto_link` / `graph.link_threshold`，新增相似知识页关联 |
| `auto_worker.py` | 新增同步间隔判断；原有窗口/批大小/开关继续使用 |
| `conv_graph.py` | 按 `extract_decisions/ideas` 过滤决策/想法节点 |
| `upload_handler.py` | `keep_original` 设置真正传入 `doc_pipeline.ingest_file` |
| `night_run.sh` | 窗口、批大小、夜间开关、知识页开关全部改为读取配置 |
| `templates/main.html` | 设置页重构：6 个分组、模型服务卡片、22 个状态标签、保存全部、最后保存时间 |
| `verify_phase3.py` | **新增**。隔离配置的 21 项后端生效验证 |
| `verify_phase3_ui.py` | **新增**。Playwright 19 项 UI 端到端验证 |

---

## 二、模型服务配置

### 2.1 存储格式

`data/config/models.json`（权限 `0600`）：

```json
{
  "version": 1,
  "providers": {
    "deepseek": {
      "name": "DeepSeek",
      "type": "deepseek",
      "enabled": true,
      "baseUrl": "https://api.deepseek.com",
      "apiKeyRef": "file:../openclaw/openclaw.json#models.providers.deepseek.apiKey",
      "models": ["deepseek-v4-flash"],
      "lastTested": "2026-12-03 18:27:12",
      "testResult": "ok",
      "latency_ms": 279,
      "testedModels": ["deepseek-flash", "deepseek-v4-pro", "deepseek-v4-flash"],
      "testError": ""
    }
  },
  "updatedAt": "2026-12-03 18:27:28"
}
```

### 2.2 API Key 安全策略

1. **优先 OpenClaw 引用**：默认 DeepSeek 使用
   `file:../openclaw/openclaw.json#models.providers.deepseek.apiKey`，不复制明文。
2. **本地 Key 加密**：直接填写的 Key 以 `enc:v1:` 存储，使用随机 nonce + SHA256 密钥流 + HMAC 完整性校验；加密密钥在 `data/config/.models_secret`（`0600`）。
3. **文件权限**：`models.json` 与 `.models_secret` 均为 `0600`。
4. **脱敏输出**：`GET /api/models` 永远不返回明文，仅返回 `apiKeySet`、`apiKeyMask: "••••••••"`、`apiKeySource`。
5. **引用路径限制**：`apiKeyRef` 仅允许 `file:`/`env:`，且文件必须位于项目目录或 OpenClaw 目录内，防止任意文件读取。

> 注意：备份/迁移时需同时保留 `data/config/.models_secret`，否则本地 Key 无法解密（可重新填写 Key 恢复）。

### 2.3 新增 API 与 curl 实测

#### `GET /api/models`

```bash
curl -s http://127.0.0.1:8765/api/models
```

返回 `providers`、`active`、`presets`、`configFile`、`savedAt`。实测 DeepSeek：

```json
{
  "id": "deepseek",
  "enabled": true,
  "baseUrl": "https://api.deepseek.com",
  "models": ["deepseek-v4-flash"],
  "apiKeySet": true,
  "apiKeyMask": "••••••••",
  "apiKeySource": "ref",
  "apiKeySourceLabel": "OpenClaw 配置引用",
  "status": "connected",
  "lastTested": "2026-12-03 18:27:12",
  "latency_ms": 279
}
```

#### `POST /api/models`

新增/更新服务商。实测：

```bash
curl -s -X POST http://127.0.0.1:8765/api/models \
  -H 'Content-Type: application/json' \
  -d '{"id":"phase3-test","name":"阶段三测试","type":"custom",
       "baseUrl":"https://api.deepseek.com",
       "models":["deepseek-v4-flash"],
       "apiKey":"sk-phase3-secret-123456","enabled":true}'
```

结果：

- 返回 `apiKeySet: true`、`apiKeyMask: "••••••••"`、`apiKeySource: "local"`；
- `models.json` 中出现 `enc:v1:...`；
- 文件中搜索不到明文 `sk-phase3-secret-123456`。

更新名称时留空 Key：Key 保留；`clearKey:true` 后变为 `apiKeySet:false`、`status:"unconfigured"`。

#### `DELETE /api/models/{id}`

```bash
curl -s -X DELETE http://127.0.0.1:8765/api/models/phase3-test
```

返回 `ok:true`，剩余服务商列表不含被删项。删除不存在项返回 HTTP 404：

```json
{"ok": false, "error": "模型服务不存在"}
```

#### `POST /api/models/test`

```bash
curl -s -X POST http://127.0.0.1:8765/api/models/test \
  -H 'Content-Type: application/json' -d '{"id":"deepseek"}'
```

真实请求 DeepSeek 成功：

```json
{
  "ok": true,
  "connected": true,
  "status": "connected",
  "latency_ms": 180,
  "model": "deepseek-v4-flash",
  "baseUrl": "https://api.deepseek.com",
  "models": ["deepseek-flash", "deepseek-v4-pro", "deepseek-v4-flash"],
  "error": "",
  "testedAt": "2026-12-03 18:16:20"
}
```

错误 Key 实测：

```json
{
  "ok": true,
  "connected": false,
  "status": "failed",
  "latency_ms": 428,
  "error": "HTTP 401: Authentication Fails, Your api key: ****3456 is invalid ..."
}
```

Key 已在服务端与前端双重脱敏；返回中不包含完整 Key。

非法 `apiKeyRef` 实测 HTTP 400：

```json
{"ok": false, "error": "apiKeyRef 路径越界(仅允许项目目录/OpenClaw 目录)"}
```

### 2.4 前端模型服务卡片

- 每个服务商独立卡片：状态圆点、名称、类型、当前使用标记、启用开关、测试连接、编辑、删除。
- 卡片展示：Base URL、Key 脱敏、Key 来源、模型数量、上次测试时间。
- 连接状态颜色：`● 已连接`（绿）、`● 连接失败`（红）、`○ 未配置`（黄）、`◌ 未测试`（黄）、`○ 已禁用`（灰）。
- 编辑弹窗：
  - API Key 为 `type="password"`；
  - 已保存时 placeholder 为 `已保存 •••••••• · 留空不修改`；
  - 提供“清除”按钮，调用 `clearKey:true`；
  - 支持 `apiKeyRef`、模型列表（逗号分隔）、启用开关；
  - 弹窗内“测试连接”可测试未保存的表单值。
- 当前生成模型下拉从启用服务商的 `models` 动态生成。

实测结果：添加临时服务商 → 测试失败（401）→ 保存后卡片显示 `••••••••` → 删除成功；启用/禁用开关切换成功；清除 Key 后状态变为“未配置”。

---

## 三、设置页视觉与控件

### 3.1 分组

设置页按 6 个编号分组：

1. **模型服务**：多服务商、密钥、真实连通性
2. **生成参数**：温度、max_tokens、每页要点、doc_batch、kpage_batch
3. **自动任务**：夜间开关/窗口、知识页开关、对话同步/间隔/决策/想法
4. **图谱与关联**：自动关联、阈值、展示上限、刷新间隔
5. **上传与文档**：上传区、自动入库、保留原件、收件箱/文档目录
6. **手动执行**：同步对话、处理收件箱、生成知识页、编译文档、刷新
7. 附加：知识库状态、服务健康

### 3.2 状态标签

顶部图例：`✅ 已生效` / `⚠️ 需重启` / `ℹ️ 仅显示` / `❌ 未生效`。  
页面共 22 个 `data-fx` 状态标签，全部由 `/api/settings/status` 的 `effects` 动态渲染。鼠标悬停显示：

- 消费方（哪个文件/函数读取）
- 生效说明
- 当前值

### 3.3 保存全部与最后保存时间

- 顶栏（仅设置页显示）和设置页工具栏均提供“💾 保存全部”。
- 保存后写入 `_saved_at`，顶部与底部同步显示“最后保存：YYYY-MM-DD HH:MM:SS”。
- 单项修改仍会自动保存（`onchange`），保存全部用于一次性提交所有控件。

### 3.4 补齐的缺失控件

| 配置项 | 实现 |
|---|---|
| `schedule.doc_batch` | “文档批大小”数字输入，1~1000 |
| `upload.inbox_dir` | 上传卡片显示完整路径 + “打开提示” |
| `upload.doc_dir` | 上传卡片显示完整路径 + “打开提示” |

“打开提示”弹窗展示路径，并给出 Linux `xdg-open`、macOS `open`、`cd` 命令，提供“复制路径”。

---

## 四、22 个设置项真实生效矩阵

验证脚本：`./venv/bin/python verify_phase3.py`  
结果：**21/21 通过**（`data/phase3_verify.json`）

| 设置项 | 消费方（真实代码） | 验证方式 | 结果 |
|---|---|---|---|
| `ai.model` | `llm_client._provider` → `model_manager.credentials` | 构造两个服务商，切换 ai.model，确认选中 p1/p2 | ✅ 已生效 |
| `ai.temperature` | `knot.gen_page` / `night_worker.compile_one` | monkeypatch `llm_client.chat` 捕获实参，设置 0.77 实际传 0.77 | ✅ 已生效 |
| `ai.max_tokens` | 同上 | 设置 1234 实际传 1234 | ✅ 已生效 |
| `ai.points_per_page` | `knot.gen_page` | LLM 返回 10 个要点，设置 3 后知识页仅 3 个 | ✅ 已生效 |
| `schedule.night_start` | `auto_worker.in_window` / `insights.scheduler_status` | 窗口设为当前时间 ±1 分钟→true；设为 +2~3 小时→false | ✅ 已生效 |
| `schedule.night_end` | 同上 | 同上，窗口结束时间参与判断 | ✅ 已生效 |
| `schedule.doc_batch` | `auto_worker._main` → `night_worker.py 7 120` | 捕获启动命令，参数为 7 | ✅ 已生效 |
| `schedule.kpage_batch` | `auto_worker._main` → `knot.py 9` | 捕获启动命令，参数为 9 | ✅ 已生效 |
| `schedule.enable_night` | `auto_worker._main` / `night_run.sh` | 关闭后不启动 `night_worker.py` | ✅ 已生效 |
| `schedule.enable_kpage` | `auto_worker._main` / `night_run.sh` | 关闭后仍编译文档，但不启动 `knot.py` | ✅ 已生效 |
| `graph.auto_link` | `knowledge_evolve._main` | `link_settings()` 返回 False 时跳过跨页/相似/LLM 关联 | ✅ 已生效 |
| `graph.link_threshold` | `knowledge_evolve.find_similar_page_links` | 同一对页面相似度 0.606：阈值 0.9→0 条，阈值 0.5→1 条 | ✅ 已生效 |
| `graph.max_nodes_display` | `templates/main.html:loadGraph/renderGraph` | 设为 50，图谱页 GDATA 节点=50，页面显示 `50/4,226` | ✅ 已生效 |
| `graph.refresh_interval` | `templates/main.html:graphPoll` | 设为 4000ms，10 秒内捕获 3 次 `/api/graph` 请求 | ✅ 已生效 |
| `upload.inbox_dir` | `upload_handler._inbox` | 设置新目录后 `_inbox()` 返回该目录 | ✅ 已生效 |
| `upload.doc_dir` | `upload_handler._docdir` | 设置新目录后 `_docdir()` 返回该目录 | ✅ 已生效 |
| `upload.auto_ingest` | `upload_handler.process_inbox` | 关闭时 ingest 调用 0 次；开启时 1 次 | ✅ 已生效 |
| `upload.keep_original` | `upload_handler.process_inbox` → `doc_pipeline.ingest_file` | 捕获参数：False/True 与设置一致 | ✅ 已生效 |
| `conversation.auto_sync` | `auto_worker._main` | 开启时启动 `conv_realtime.py sync`，关闭时不启动 | ✅ 已生效 |
| `conversation.sync_interval_min` | `auto_worker.sync_due` | 刚同步过→跳过（剩余 1799s）；2 小时前→放行 | ✅ 已生效 |
| `conversation.extract_decisions` | `conv_graph.extraction_kinds` | 关闭后仅返回 ideas | ✅ 已生效 |
| `conversation.extract_ideas` | `conv_graph.extraction_kinds` | 关闭后仅返回 decisions | ✅ 已生效 |

附加测试：禁用唯一服务商后，`llm_client._provider()` 明确抛出“没有启用且已配置 API Key 的模型服务”，**不会偷偷回退 OpenClaw**，保证启用/禁用真实生效（21/21 中的 `model.enabled_disable`）。

### 结论：没有“仅显示”或“未生效”的设置项

本阶段不是“把界面补上”，而是逐项接通消费方：

- `upload.keep_original`：原代码固定 `keep_original=False`，现已传入设置值。
- `conversation.sync_interval_min` / `extract_decisions` / `extract_ideas`：原界面有控件但无消费方，现已接入 `auto_worker` / `conv_graph`。
- `graph.auto_link` / `graph.link_threshold`：原界面有控件但知识优化未读取，现已接入 `knowledge_evolve`。
- `graph.max_nodes_display` / `graph.refresh_interval`：原界面有控件但图谱页未读取，现已接入 `renderGraph` 与轮询。
- `night_run.sh`：原来硬编码 18:00-08:30、批大小 50，现在全部读取配置。
- `schedule.doc_batch`：原来配置存在但界面缺失，现在补齐并验证。

因此页面上 22 个标签全部为 `✅ 已生效`，`ℹ️ 仅显示` 数量为 **0**，`❌ 未生效` 数量为 **0**。

---

## 五、夜间调度脚本验证

由于测试时已有一个真实夜间编译在运行（`night_run.sh` 持锁，PID 1490112），为避免干扰生产任务，使用**仅替换锁文件/日志路径**的等价副本来验证同一段配置读取逻辑：

### 用例 A：`enable_night=false`

```text
2026-12-03 18:23:26 [SKIP] 夜间编译已在设置页关闭
```

### 用例 B：窗口设为 20:00-21:00（当前 18:23，窗口外）

`bash -x` 捕获到：

```text
NIGHT_START=20:00
NIGHT_END=21:00
DOC_BATCH=7
KPAGE_BATCH=9
+ echo '... [SKIP] 不在夜间窗口(20:00-21:00)'
```

说明 `night_run.sh` 已真实读取 `night_start/night_end/doc_batch/kpage_batch/enable_night/enable_kpage`。  
测试后已恢复 `system.json` 为 18:00-08:30、doc_batch=50、kpage_batch=100、两个开关均为 true。

> 说明：关闭 `enable_night` 只阻止“下一轮”启动，不会杀掉已经运行中的编译进程；这是调度器的合理行为。

---

## 六、UI 端到端验证

脚本：`TMPDIR=$PWD/data/tmp ./venv/bin/python verify_phase3_ui.py`  
结果：**19/19 通过**（`data/phase3_ui_verify.json`）

| 检查 | 结果 |
|---|---|
| 设置页模型服务卡片 | ✅ 1 个 |
| 22 个生效标签 | ✅ 22 |
| 标签 tooltip 含“消费方” | ✅ |
| 模型下拉有选项 | ✅ `deepseek-v4-flash` |
| 最后保存时间显示 | ✅ |
| 卡片“测试连接”真实请求 | ✅ 成功 · 279ms · 3 个模型 |
| 添加服务商弹窗 | ✅ |
| API Key 为 `type=password` | ✅ |
| 弹窗内测试失败（假 Key） | ✅ 401 · 169ms |
| 保存后 Key 脱敏 | ✅ `••••••••` |
| 删除服务商 | ✅ |
| 保存全部写入 doc_batch=61 | ✅ |
| 保存全部更新时间 | ✅ |
| 上传路径“打开提示” | ✅ 显示 xdg-open/open/cd |
| 图谱展示上限 50 | ✅ `50/4,226` |
| 图谱刷新 4000ms | ✅ 10 秒内 3 次请求 |
| 浏览器控制台错误 | ✅ 0 |

附加 UI 测试（手动脚本）：

- 启用/禁用开关：关闭后 API 返回 `enabled:false, status:"disabled"`；再开启恢复。
- 编辑弹窗“清除”Key：清除后 `apiKeySet:false, status:"unconfigured"`，卡片显示“未配置”。

### 布局检查

在 1680×1050、1366×900、1100×900 三种视口下：

- 页面 `scrollWidth == innerWidth`，无横向溢出；
- 6 个分组标题完整；
- 22 个状态标签存在；
- 设置工具栏与顶栏“保存全部”可见；
- 控制台无错误。

### 截图

- `shots/settings_phase3_final.png`：设置页完整截图（1680×1100）
- `shots/settings_phase3_check.png`：首次加载截图
- `shots/graph_limit_phase3.png`：图谱展示上限 50 的截图

---

## 七、API 测试汇总

| 接口 | 方法 | 实测结果 |
|---|---|---|
| `/api/models` | GET | 200，返回服务商列表，Key 脱敏 |
| `/api/models` | POST | 200，新增/更新/保留 Key/clearKey 均正确 |
| `/api/models/{id}` | DELETE | 200；不存在返回 404 |
| `/api/models/test` | POST | 200，DeepSeek 成功（180~389ms，3 个模型）；假 Key 失败并脱敏 |
| `/api/model/status` | GET | 200，返回 provider/connected/latency/base_url/models |
| `/api/settings/status` | GET | 200，返回 22 项 effects + `config_saved_at` |
| `/api/config` | POST | 200，类型/范围校验；非法值返回 400 |

### 安全测试

- 明文 Key 搜索：`grep sk-phase3-secret-123456 data/config/models.json` → 无结果。
- `models.json` / `.models_secret` 权限：`-rw-------`。
- 非法 `apiKeyRef`（`file:/etc/passwd#foo`）→ HTTP 400。
- 错误 Key 的 401 响应中完整 Key 已被替换。

---

## 八、已知限制与说明

1. **生效时机**：所有设置在保存后，下一次生成/任务/页面刷新时读取，无需重启服务。  
   例外：已经启动的夜间编译进程在启动时读取配置快照，修改不会影响当前这一轮。
2. **OpenAI / Google 真实连接**：代码已实现 OpenAI `/models`+`/chat/completions` 与 Google `/models?key=`+`generateContent`，但当前环境只有 DeepSeek Key，因此只有 DeepSeek 做了真实成功测试；OpenAI/Google 仅完成代码路径与错误处理验证。
3. **图谱展示上限**：只限制前端渲染节点数，`/api/graph` 仍返回完整图数据；这是为了避免影响搜索/评估等后端逻辑。
4. **本地 Key 加密**：使用 `data/config/.models_secret` 作为本机密钥；迁移/备份时需一并保留，否则需重新填写 Key。OpenClaw `apiKeyRef` 不受影响。
5. **`night_run.sh` 验证方式**：测试时生产夜间任务正在运行并持锁，因此用等价副本验证配置读取；脚本主体逻辑逐行相同，仅锁文件/日志路径不同。
6. **API Key 优先级**：默认 DeepSeek 使用 `apiKeyRef`；一旦在 UI 中填写本地 Key，则本地 Key 优先并清空 ref。界面上会显示 Key 来源（OpenClaw 配置引用 / 本地加密存储 / 环境变量 / 未配置）。

---

## 九、复现命令

```bash
cd /vol2/@appdata/trim.openclaw/rag-stack

# 1) 后端逐项生效验证（隔离临时配置，不修改线上）
./venv/bin/python verify_phase3.py

# 2) UI 端到端验证（需要服务已启动）
TMPDIR=$PWD/data/tmp ./venv/bin/python verify_phase3_ui.py

# 3) 模型 API
curl -s http://127.0.0.1:8765/api/models
curl -s -X POST http://127.0.0.1:8765/api/models/test \
  -H 'Content-Type: application/json' -d '{"id":"deepseek"}'
curl -s http://127.0.0.1:8765/api/settings/status

# 4) 重启服务（仅后端改动需要；模板修改按 mtime 自动生效）
kill $(cat logs/app.pid); ./run_app.sh
```

---

## 十、验收结论

- 模型服务：多服务商、密钥安全、真实测试、状态显示、清除/删除全部可用。
- 缺失控件：`doc_batch`、`inbox_dir`、`doc_dir` 已补齐。
- 真实生效：22 项设置全部接入消费方，后端 21/21、UI 19/19 通过；无“仅显示/未生效”项。
- 视觉：6 组分区、22 个状态标签、顶部/工具栏保存全部、底部最后保存时间、响应式无横向溢出。
- 现有功能未删除；修改前备份完整。
