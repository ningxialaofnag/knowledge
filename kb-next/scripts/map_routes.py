# ruff: noqa: E501
#!/usr/bin/env python3
"""从旧站 197 条路由清单生成第 16 步最终去向地图。

输入：docs/legacy-routes.json（第 1 步基线机器清单）
输出：docs/ROUTE-MAP.md

这张表是第 16 步的**最终**去向，不再沿用第 1 步初稿里的“保留”占位：
列表中「保留/替换/删除/迁入设置/暂缓」都以本仓库当前代码为准。
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
ROUTES = BASE / 'docs' / 'legacy-routes.json'
OUTPUT = BASE / 'docs' / 'ROUTE-MAP.md'

# 本仓库用户壳与兼容接口实际挂载的旧路径。
IMPLEMENTED = {
    ('GET', '/'): ('保留', 'product/web_user/routes_shell.py', '用户壳首页（Quart）'),
    ('GET', '/api/health'): ('保留', 'routes_shell.py', '健康检查'),
    ('GET', '/health'): ('保留', 'routes_shell.py', '健康检查'),
    ('GET', '/api/about'): ('保留', 'routes_shell.py', '版本/版权'),
    ('GET', '/api/version'): ('保留', 'routes_shell.py', '版本'),
    ('GET', '/manifest.webmanifest'): ('保留', 'routes_shell.py', 'PWA 清单'),
    ('GET', '/favicon.ico'): ('保留', 'routes_shell.py', '图标'),
    ('GET', '/static/<path:fn>'): ('保留', 'Quart static', '用户壳静态资源'),
    ('GET', '/donate/<path:fn>'): ('保留', 'routes_shell.py', '打赏入口（资源缺失时 404）'),
    ('GET', '/api/stats'): ('保留', 'routes_shell.py', '概览兼容字段'),
    ('GET', '/api/knowledge/overview'): ('新增', 'routes_shell.py', '新壳概览'),
    ('GET', '/api/ingest/progress'): ('保留', 'routes_shell.py', '入库进度兼容'),
    ('GET', '/api/model/status'): ('保留', 'routes_shell.py', '默认模型配置探针'),
    ('GET', '/api/config'): ('保留', 'routes_shell.py + knowledge_settings.py', '知识参数读写（白名单）'),
    ('POST', '/api/config'): ('保留', 'routes_shell.py + knowledge_settings.py', '知识参数保存（无模型密钥）'),
    ('GET', '/api/settings/status'): ('保留', 'routes_shell.py', '知识运行状态'),
    ('GET', '/api/skills'): ('保留', 'routes_shell.py', '只读技能列表'),
    ('GET', '/api/skills/get'): ('保留', 'routes_shell.py', '只读技能详情'),
    ('GET', '/api/search'): ('保留', 'routes_knowledge.py', '知识检索'),
    ('GET', '/api/get'): ('保留', 'routes_knowledge.py', '取原文'),
    ('POST', '/api/ask'): ('保留', 'routes_knowledge.py', '基于证据问答'),
    ('GET', '/api/search/stats'): ('保留', 'routes_knowledge.py', '检索统计'),
    ('GET', '/api/docs'): ('保留', 'routes_knowledge.py', '文档清单（只读）'),
    ('GET', '/api/conversations'): ('保留（空汇总）', 'routes_knowledge.py', '旧对话归档未迁入'),
    ('GET', '/api/topics'): ('保留', 'routes_knowledge.py', '主题概念'),
    ('GET', '/api/kpages'): ('保留', 'routes_knowledge.py', '知识页列表'),
    ('GET', '/api/kpages/<path:page_id>'): ('保留', 'routes_knowledge.py', '知识页详情'),
    ('GET', '/api/eval'): ('保留（基础版）', 'routes_knowledge.py', '质量指标；完整评估器后续'),
    ('GET', '/api/doc_inventory'): ('保留', 'routes_knowledge.py', '文档清单与业务域'),
    ('GET', '/api/graph'): ('保留', 'routes_knowledge.py', '图谱数据'),
    ('GET', '/api/system/doctor'): ('暂缓', '—', '运行诊断在后续步骤接入'),
    ('GET', '/api/docs/unlisted'): ('保留', 'routes_docs.py', '已下架文档清单'),
    ('GET', '/api/fs/list'): ('保留', 'routes_docs.py', '文档管理文件列表'),
    ('GET', '/api/fs/queue'): ('保留', 'routes_docs.py', '上传/入库队列'),
    ('GET', '/api/fs/tree'): ('保留', 'routes_docs.py', '目录树'),
    ('POST', '/api/fs/upload'): ('保留', 'routes_docs.py', '上传文章'),
    ('GET', '/api/fs/dupes'): ('保留', 'routes_docs.py', '按内容查重'),
    ('POST', '/api/fs/mkdir'): ('保留', 'routes_docs.py', '新建目录'),
    ('POST', '/api/fs/rename'): ('保留', 'routes_docs.py', '重命名目录/文章'),
    ('POST', '/api/fs/move'): ('保留', 'routes_docs.py', '移动目录/文章'),
    ('POST', '/api/docs/reindex'): ('保留', 'routes_docs.py', '重新入库'),
    ('POST', '/api/docs/delete'): ('保留', 'routes_docs.py', '下架/删除文档'),
    ('POST', '/api/docs/restore'): ('保留', 'routes_docs.py', '恢复已下架文档'),
    ('POST', '/api/reprocess'): ('保留', 'routes_docs.py', '重新处理文档'),
    ('GET', '/api/dirsync'): ('保留', 'routes_dirsync.py', '目录同步列表'),
    ('GET', '/api/dirsync/browse'): ('保留', 'routes_dirsync.py', '目录浏览'),
    ('POST', '/api/dirsync/add'): ('保留', 'routes_dirsync.py', '添加同步目录'),
    ('POST', '/api/dirsync/update'): ('保留', 'routes_dirsync.py', '更新同步目录'),
    ('POST', '/api/dirsync/remove'): ('保留', 'routes_dirsync.py', '移除同步目录'),
    ('POST', '/api/dirsync/scan'): ('保留', 'routes_dirsync.py', '手动扫描'),
    ('GET', '/api/dirsync/status'): ('保留', 'routes_dirsync.py', '同步状态'),
    ('POST', '/mcp'): ('保留', 'pkg/api/mcp（A-07 恢复）', 'LangBot 原生 MCP，带 API key 鉴权'),
    ('GET', '/mcp'): ('保留', 'pkg/api/mcp（A-07 恢复）', 'LangBot 原生 MCP，带 API key 鉴权'),
    ('DELETE', '/mcp'): ('保留', 'pkg/api/mcp（A-07 恢复）', 'LangBot 原生 MCP，带 API key 鉴权'),
    ('POST', '/api/chat/session'): ('保留', 'product/webchat.py', '产品会话'),
    ('GET', '/api/chat/sessions'): ('保留', 'product/webchat.py', '产品会话列表'),
    ('GET', '/api/chat/history'): ('保留', 'product/webchat.py', '产品会话历史'),
    ('POST', '/api/chat/stream'): ('保留', 'product/webchat.py', '产品对话/写作 SSE'),
    ('POST', '/api/chat/upload'): ('保留', 'product/webchat.py', '附件上传'),
    ('GET', '/api/chat/file'): ('保留', 'product/webchat.py', '附件/产物下载'),
    ('POST', '/api/agent/materials'): ('保留', 'routes_materials.py', '资料区'),
    ('GET', '/api/agent/materials'): ('保留', 'routes_materials.py', '资料区列表'),
    ('POST', '/api/agent/materials/text'): ('保留', 'routes_materials.py', '资料区文本'),
    ('POST', '/api/agent/materials/upload'): ('保留', 'routes_materials.py', '资料区上传'),
    ('POST', '/api/agent/materials/remove'): ('保留', 'routes_materials.py', '资料区移除'),
    ('POST', '/api/agent/materials/toggle'): ('保留', 'routes_materials.py', '资料区启停'),
    ('POST', '/api/agent/materials/clear'): ('保留', 'routes_materials.py', '资料区清空'),
    ('GET', '/api/agent/materials/archive'): ('保留', 'routes_materials.py', '资料档案'),
    ('POST', '/api/agent/materials/archive/add'): ('保留', 'routes_materials.py', '资料档案挂回'),
    ('POST', '/api/agent/materials/archive/remove'): ('保留', 'routes_materials.py', '资料档案移除'),
    ('POST', '/api/agent/materials/adopt'): ('保留', 'routes_materials.py', '草稿资料转正'),
    ('GET', '/api/agent/workflow'): ('替换', '/api/writing/roles（第8步已接入）', '固定写作角色只读'),
    ('GET', '/api/agent/workflows'): ('替换', '/api/writing/roles', '固定写作角色只读'),
    ('POST', '/api/agent/workflows/save'): ('删除', '—', '不做通用 Workflow 编辑器'),
    ('POST', '/api/agent/workflows/delete'): ('删除', '—', '不做通用 Workflow 编辑器'),
    ('POST', '/api/agent/workflows/reset'): ('删除', '—', '不做通用 Workflow 编辑器'),
    ('POST', '/api/writing/run'): ('替换', '/api/chat/stream（写作分支）', '写作 Workflow v2'),
    ('GET', '/api/writing/last'): ('替换', '/api/chat/sessions + 会话历史', '旧同步报告接口不保留'),
    ('GET', '/api/writing/runs/<run_id>'): ('替换', '会话历史/运行记录', '旧运行目录不保留'),
    ('GET', '/api/dl'): ('替换', '/api/chat/file', '交付物下载走统一 artifact'),
    ('GET', '/api/out'): ('替换', '/api/chat/file', '不再保留旧运行目录预览'),
    ('GET', '/api/ask_result'): ('替换', '/api/ask', '问答改为直接返回'),
    ('POST', '/api/agent/ask'): ('替换', '/api/ask', '问答走产品知识接口'),
    ('GET', '/agent'): ('替换', '/writing（302）', '不保留旧 agent.html 为活动页'),
    ('GET', '/nebula'): ('保留', '/nebula/universe/（302）', '保留深色知识星图'),
    ('GET', '/nebula/mock'): ('替换', '/nebula/universe/（302）', '旧样张下线'),
    ('GET', '/nebula/nexus'): ('替换', '/nebula/universe/（302）', '旧云图下线'),
    ('GET', '/neural'): ('替换', '/nebula/universe/（302）', '旧神经图下线'),
    ('GET', '/api/neural'): ('暂缓', '—', '旧神经图数据接口；深色星图走 /api/nebula'),
}


def _nebula_implemented(path: str) -> bool:
    return path.startswith('/api/nebula') or path.startswith('/nebula/')


def classify(route: dict) -> tuple[str, str, str]:
    path = route['path']
    method = route['method']
    module = route['module']
    key = (method, path)

    if key in IMPLEMENTED:
        return IMPLEMENTED[key]
    if _nebula_implemented(path):
        return '保留', 'routes_graph.py', '深色星图/星云数据（旧 universe 页面）'

    # MCP 已在 A-07 按「只替换 RAG」口径恢复；其余旧控制面清退。
    if module == 'mcp_http.py':
        if path == '/mcp':
            return '保留', 'pkg/api/mcp（A-07 恢复）', 'LangBot 原生 MCP，带 API key 鉴权'
        return '删除', '—', '旧 SSE MCP 端点在 A-07 未恢复'
    if module == 'update_web.py':
        return '删除', '—', '第 12 步清退自动更新'
    if path.startswith('/api/im/'):
        return '删除', '—', '旧 IM 通道协议，由产品渠道服务替代'
    if path.startswith('/api/models') or path.startswith('/api/model/'):
        return '迁入设置', 'product/settings/models_api.py（第17步页面）', '模型服务统一走产品设置'
    if path.startswith('/api/mobile'):
        return '删除', '—', '旧手机配对；渠道走产品设置'
    if path.startswith('/api/skills/') or path in ('/api/skills/job',):
        return '迁入设置', 'product/settings（第17/18步）', '聊天页不再写技能'
    if path.startswith('/api/env') or path == '/env':
        return '暂缓', '—', '运行环境页后续处理；当前只保留产品健康'
    if path.startswith('/api/conv/sync'):
        return '暂缓', '—', '旧对话同步不在本步'
    if path.startswith('/api/extlib') or path == '/extlib':
        return '暂缓', '—', '外部采集库后续接入'
    if path.startswith('/api/dirsync'):
        return '暂缓', '—', '目录同步后续接入'
    if path.startswith('/api/update'):
        return '删除', '—', '第 12 步清退自动更新'

    # 文件管理（用户明确暂缓的第三步）。
    file_paths = (
        '/api/upload', '/api/fs/', '/api/docs/reindex', '/api/docs/delete',
        '/api/docs/restore', '/api/inbox', '/api/ingest/trigger',
        '/api/task_status', '/api/reprocess', '/api/run_task', '/api/fs',
    )
    if path in file_paths or any(path.startswith(prefix) for prefix in file_paths if prefix.endswith('/')):
        return '暂缓', '—', '旧文件接口未挂载（文档管理已改走 /api/fs/* 与 /api/docs/*）'
    if path == '/api/ingest/status':
        return '替换', '/api/ingest/progress', '状态只读化'
    if path in ('/api/doc_inventory/refresh', '/api/graph/node', '/api/graph/node/<path:node_id>'):
        return '暂缓', '—', '知识维护/图谱节点详情后续接入'
    if path in ('/api/libraries', '/api/libraries/refresh', '/api/library/ext_doc',
                '/api/conversations/<day>', '/convfile/<path:rel>', '/api/consistency',
                '/api/task_status', '/api/reprocess', '/api/run_task'):
        return '暂缓', '—', '旧知识管理页相关接口不在本步'
    if path in ('/api/worklib/docs', '/api/worklib/doc', '/api/materials',
                '/api/materials/docx'):
        return '暂缓', '—', '旧成稿/资料库入口不作为本步用户壳'
    if path == '/api/chat/quota':
        return '暂缓', '—', '对话配额当前未启用'

    # 未归类的旧接口一律明示，不能被误读成“保留”。
    return '暂缓', '—', f'旧 {module} 接口，未纳入本步用户壳'


def generate() -> str:
    payload = json.loads(ROUTES.read_text(encoding='utf-8'))
    rows = payload['routes']
    out = [
        '# 旧系统路由去向地图（第 16 步最终版）',
        '',
        '> 基线：rag-stack 0.0.109；数据源：`docs/legacy-routes.json`（第 1 步机器清单，197 条路径+方法行）。',
        '> 本文件由 `scripts/map_routes.py` 生成；第 16 步的「保留/替换/删除/迁入设置/暂缓」以本仓库当前代码为准。',
        '',
        '## 1. 口径',
        '',
        '- 旧 store 主站共 **197 个路径+方法行**（app.py 125 装饰器/126 行 + 注册蓝图 71 装饰器；另有旧 8766 的 5 条检索 API，随 8766 退役）。',
        '- 当前（1.3.0）落地的是 **用户壳 + 文档管理 + 目录同步**：首页、知识概览、语义检索、文章/目录/上传三分区的文档管理、深色知识星图、智能写作 `/writing`、知识设置六节。',
        '- **文件管理与目录同步已落地**：`/api/fs/*`、`/api/docs/*`、`/api/reprocess`、`/api/dirsync*` 保留；外部采集库（`/api/extlib`、`/extlib`）、旧对话同步（`/api/conv/sync`）、运行环境页（`/env`）当前未挂载（404），对应旧路径仍标「暂缓」。',
        '- 旧智能体管理入口（模型服务/技能库/手机与配对）按计划移除；模型/渠道/流程/扩展六节已接入系统设置，不保留旧后台。',
        '- A-07 按「只替换 RAG」口径恢复了 LangBot 原生控制面：完整 boot 挂载 `/mcp`、`/api/v1`、`/admin`、`/llms.txt`；最小产品壳不挂 `/api/v1` 与 `/mcp`。旧 `/api/im/*`、`/api/update/*` 仍删除。',
        '',
    ]
    counts = Counter(row[0] for row in (classify(r) for r in rows))
    out.append('## 2. 汇总')
    out.append('')
    out.append('| 处置 | 数量 |')
    out.append('|---|---:|')
    for key in ('保留', '保留（基础版）', '保留（空汇总）', '保留（空清单占位）', '替换', '删除', '迁入设置', '暂缓', '新增'):
        if counts.get(key):
            out.append(f'| {key} | {counts[key]} |')
    out.append(f'| **合计** | **{len(rows)}** |')
    out.append('')
    out.append('## 3. 全量路由')
    out.append('')
    out.append('| # | 来源 | 旧路径 | 方法 | 类型 | 处置 | 新处理位置 | 说明 |')
    out.append('|---:|---|---|---|---|---|---|---|')
    for index, route in enumerate(rows, 1):
        disposition, location, note = classify(route)
        out.append(
            '| {index} | {module} | `{path}` | {method} | {kind} | **{disposition}** | `{location}` | {note} |'.format(
                index=index,
                module=route.get('module', ''),
                path=route.get('path', ''),
                method=route.get('method', ''),
                kind=route.get('type', ''),
                disposition=disposition,
                location=location,
                note=note,
            )
        )
    out.append('')
    out.append('## 4. 本步实际落地清单')
    out.append('')
    out.append('- `product/web_user/routes_shell.py`：`/`、`/writing`、`/agent` 302、静态、概览/设置状态、`/api/config`、只读技能。')
    out.append('- `product/web_user/routes_knowledge.py`：检索/问答/文档/知识页/主题/图谱/基础评估。')
    out.append('- `product/web_user/routes_docs.py`：文档管理 `/api/fs/*`、`/api/docs/*`、`/api/reprocess`、`/api/upload` 队列。')
    out.append('- `product/web_user/routes_dirsync.py`：目录同步 `/api/dirsync*`。')
    out.append('- `product/web_user/routes_graph.py`：`/nebula/universe/` 与 `/api/nebula*` 数据。')
    out.append('- `product/web_user/routes_materials.py`：`/api/agent/materials*` 兼容到 `kb_core.materials` + `ProductFileService`。')
    out.append('- 产品入口 `main.py` 已按手册 3.3 改为环境装配后调用 `langbot.__main__.main()`；完整 boot 注册同一套用户壳，并额外挂载 `/mcp`、`/api/v1`、`/admin`、`/llms.txt`（A-07）。')
    out.append('')
    out.append('## 5. 明确差异（不藏）')
    out.append('')
    out.append('- 文件管理与目录同步已落地；文章/目录/上传分区与接口在 `routes_docs.py` / `routes_dirsync.py`。')
    out.append('- 外部采集库、旧对话记录同步、运行环境页、完整评估器与图谱节点详情未迁入（当前 404）；对应路径已在上表逐条标记「暂缓」。')
    out.append('- 旧模型/技能写/手机配对入口当前 404，不冒充新设置页；智能体六节由产品设置承接。')
    out.append('- 完整 boot 额外挂载 `/mcp`、`/api/v1`、`/admin`、`/llms.txt`（A-07）；`tools/check_routes.py` 枚举最小产品壳并核对本表，完整 boot 由 `tools/smoke_a07_mcp.py`/`smoke_a07_backend.py` 验证。')
    out.append('')
    return '\n'.join(out) + '\n'


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', default=str(OUTPUT))
    args = parser.parse_args()
    text = generate()
    Path(args.out).write_text(text, encoding='utf-8')
    print('wrote', args.out, 'routes=197')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
