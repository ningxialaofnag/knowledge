"""字段归属矩阵与六个设置节的数据契约（第 12B 步）。

这份数据是设置 API 与设置页的唯一合同：哪些字段可写、写到哪张表、谁读、
何时生效，都在这里声明。人工说明见 ``docs/FIELD-OWNERSHIP.md``；修改本文件
必须同步更新版本号与文档。
"""

from __future__ import annotations

from typing import Any

FIELD_OWNERSHIP_VERSION = '1.1.0'

# product_settings 唯一允许的键；值类型与范围在 validators 中定义。
PRODUCT_SETTING_KEYS: dict[str, dict[str, Any]] = {
    'outbound_allowlist_json': {
        'type': 'object',
        'description': '出站白名单：{platform: [peer_id, ...]}',
        'default': {},
        'section': 'policy',
    },
    'inbound_allowlist_json': {
        'type': 'object',
        'description': '入站白名单：{platform: [sender_id, ...]}',
        'default': {},
        'section': 'policy',
    },
    'feature_flags_json': {
        'type': 'object',
        'description': '产品开关：{attachment_only, group_allow, ...}',
        'default': {},
        'section': 'policy',
    },
    'writing_tool_grants_json': {
        'type': 'object',
        'description': '写作插件授权：{插件 id: [工具名, ...]}；与对话助手挂接分开',
        'default': {},
        'section': 'policy',
    },
    'product_name': {
        'type': 'string',
        'description': '产品显示名（默认知识中枢）',
        'default': '知识中枢',
        'section': 'policy',
    },
    'run_timeout_seconds': {
        'type': 'integer',
        'description': 'Workflow/写作单次运行超时（秒）',
        'default': 3600,
        'minimum': 1,
        'maximum': 7200,
        'section': 'workflow',
    },
    'max_audit_rounds': {
        'type': 'integer',
        'description': '写作质量链最多审改轮数',
        'default': 2,
        'minimum': 1,
        'maximum': 2,
        'section': 'workflow',
    },
    'prep_min_rounds': {
        'type': 'integer',
        'description': '写前需求访谈最少问答轮数（0 = 不强制，能直接写就直接写）',
        'default': 0,
        'minimum': 0,
        'maximum': 5,
        'section': 'workflow',
    },
    'prep_max_rounds': {
        'type': 'integer',
        'description': '写前需求访谈最多问答轮数',
        'default': 3,
        'minimum': 2,
        'maximum': 8,
        'section': 'workflow',
    },
}

# 每行对应手册 4.9 的一条；matrix_id 用于测试与文档对照。
FIELD_OWNERSHIP: list[dict[str, Any]] = [
    {
        'id': 1,
        'object': 'LLM provider、base URL、密钥',
        'owner': 'LangBot model_providers',
        'writer': '/api/product/settings/models/providers',
        'readers': ['Agent', 'Workflow', '模型桥'],
        'effect': '立即或按服务提示重启',
        'writable': True,
        'mode': 'service',
    },
    {
        'id': 2,
        'object': 'LLM 模型、可用/星标/备用',
        'owner': 'LangBot llm_models + workspace 默认',
        'writer': '/api/product/settings/models/llm、/default',
        'readers': ['模型桥', 'Agent', '对话/写作'],
        'effect': '立即',
        'writable': True,
        'mode': 'service',
    },
    {
        'id': 3,
        'object': '对话助手提示词/模型/工具/上下文/轮数/超时',
        'owner': 'LangBot agents（chat）',
        'writer': '/api/product/settings/chat-agent',
        'readers': ['对话 Agent runner'],
        'effect': '立即或下次 run',
        'writable': True,
        'mode': 'service',
    },
    {
        'id': 4,
        'object': '写作角色提示词/模型/工具权限',
        'owner': 'LangBot agents（角色）',
        'writer': '/api/product/settings/workflow',
        'readers': ['写作 Workflow'],
        'effect': '下次 run',
        'writable': True,
        'mode': 'service',
    },
    {
        'id': 5,
        'object': '固定写作骨架/步骤连接',
        'owner': 'LangBot workflows/版本',
        'writer': '仅安装/升级种子；设置页只读骨架',
        'readers': ['Workflow 引擎'],
        'effect': '重启/版本切换',
        'writable': False,
        'mode': 'readonly',
    },
    {
        'id': 6,
        'object': '渠道凭证、启停、状态',
        'owner': 'LangBot 渠道/bot 表',
        'writer': '/api/product/settings/channels',
        'readers': ['渠道适配器'],
        'effect': '按平台服务提示重启/立即',
        'writable': True,
        'mode': 'service',
    },
    {
        'id': 7,
        'object': '插件/技能安装、启用、版本',
        'owner': 'LangBot 插件/技能表',
        'writer': '/api/product/settings/extensions',
        'readers': ['Plugin Runtime/Skill/Box'],
        'effect': '立即或下次 run',
        'writable': True,
        'mode': 'service',
    },
    {
        'id': 8,
        'object': '入站/出站白名单、产品开关',
        'owner': 'product_settings',
        'writer': '/api/product/settings/policy',
        'readers': ['产品路由', '渠道/出站'],
        'effect': '立即',
        'writable': True,
        'mode': 'table',
        'keys': ['outbound_allowlist_json', 'inbound_allowlist_json', 'feature_flags_json'],
    },
    {
        'id': 9,
        'object': '产品名、运行超时、审改轮数',
        'owner': 'product_settings',
        'writer': '/api/product/settings/policy（仅允许键）',
        'readers': ['页面', 'Workflow', '质量链'],
        'effect': '重启/下次 run',
        'writable': True,
        'mode': 'table',
        'keys': ['product_name', 'run_timeout_seconds', 'max_audit_rounds', 'prep_min_rounds', 'prep_max_rounds'],
    },
    {
        'id': 10,
        'object': '知识维护/编译/同步调度',
        'owner': 'data/config/system.json（旧 worker）',
        'writer': '既有知识设置页//api/config',
        'readers': ['旧 worker', 'kb_core 读取'],
        'effect': '按旧逻辑（部分下次 cron）',
        'writable': True,
        'mode': 'legacy',
    },
    {
        'id': 11,
        'object': '旧 worker 的 LLM 配置',
        'owner': '由 LangBot 模型设置生成 models.json/ai.model',
        'writer': 'scripts/render_legacy_worker_cfg.py（单向）',
        'readers': ['旧 worker'],
        'effect': '下一轮 worker',
        'writable': False,
        'mode': 'generated',
    },
    {
        'id': 12,
        'object': 'LangBot config.yaml',
        'owner': '生成器',
        'writer': '无用户入口；启动/设置变更时生成',
        'readers': ['LangBot 启动'],
        'effect': '重启',
        'writable': False,
        'mode': 'generated',
    },
    {
        'id': 13,
        'object': '监听地址/端口/数据路径',
        'owner': '环境变量/启动清单',
        'writer': '部署层，不在设置页',
        'readers': ['进程/网关'],
        'effect': '重启',
        'writable': False,
        'mode': 'env',
    },
    {
        'id': 14,
        'object': '隐藏本地主体/工作区',
        'owner': 'LangBot users/workspaces',
        'writer': '启动/恢复时自动维护',
        'readers': ['内部服务'],
        'effect': '启动',
        'writable': False,
        'mode': 'system',
    },
    {
        'id': 15,
        'object': '模型/Agent/Workflow 运行记录',
        'owner': 'LangBot run/transcript 表',
        'writer': '运行时写',
        'readers': ['审计/设置页只读'],
        'effect': '立即',
        'writable': False,
        'mode': 'readonly',
    },
    {
        'id': 16,
        'object': '会话/任务模型覆盖',
        'owner': 'product_conversations.model_uuid / 本次 run metadata',
        'writer': '对话页（普通对话会话覆盖、写作本次统一模型）',
        'readers': ['Agent', 'Workflow'],
        'effect': '当前会话/任务',
        'writable': True,
        'mode': 'entity',
    },
    {
        'id': 17,
        'object': '插件写作授权（A3–A7，与对话挂接分开）',
        'owner': 'product_settings',
        'writer': '/api/product/settings/extensions/plugins/<id>/attach（role=writing）',
        'readers': ['写作运行时', '扩展中心'],
        'effect': '下次 run',
        'writable': True,
        'mode': 'table',
        'keys': ['writing_tool_grants_json'],
    },
]

# 六个设置节；第 17 步的 UI 与 /api/product/settings/schema 共用。
SETTINGS_SECTIONS: list[dict[str, Any]] = [
    {
        'id': 'models',
        'title': '模型',
        'order': 1,
        'description': '工作区默认模型、provider 与模型密钥。',
        'entries': [
            {'id': 'default_model', 'label': '默认模型', 'owner': 'workspace 默认', 'writable': True},
            {'id': 'providers', 'label': 'Provider 与密钥', 'owner': 'LangBot model_providers', 'writable': True},
            {'id': 'llm_models', 'label': '模型列表', 'owner': 'LangBot llm_models', 'writable': True},
        ],
    },
    {
        'id': 'chat',
        'title': '对话助手',
        'order': 2,
        'description': '对话 Agent 的提示词、模型、工具、上下文、轮数和超时。',
        'entries': [
            {'id': 'instructions', 'label': '提示词', 'owner': 'LangBot agents（chat）', 'writable': True},
            {'id': 'model', 'label': '模型', 'owner': 'LangBot agents（chat）', 'writable': True},
            {'id': 'tools', 'label': '工具', 'owner': 'LangBot agents（chat）', 'writable': True},
            {'id': 'context', 'label': '上下文与轮数', 'owner': 'LangBot agents（chat）', 'writable': True},
            {'id': 'timeout', 'label': '超时', 'owner': 'LangBot agents（chat）', 'writable': True},
        ],
    },
    {
        'id': 'channels',
        'title': '渠道',
        'order': 3,
        'description': '渠道凭证、启停、状态与日志。',
        'entries': [
            {'id': 'credentials', 'label': '凭证', 'owner': 'LangBot bot 表', 'writable': True},
            {'id': 'enabled', 'label': '启停', 'owner': 'LangBot bot 表', 'writable': True},
            {'id': 'status', 'label': '状态与日志', 'owner': '运行时', 'writable': False},
        ],
    },
    {
        'id': 'workflow',
        'title': '流程与角色',
        'order': 4,
        'description': '固定写作流程的八个角色、写前访谈轮数与可调高级参数。',
        'entries': [
            {'id': 'roles', 'label': '角色与模型', 'owner': 'LangBot agents（写作角色）', 'writable': True},
            {'id': 'skeleton', 'label': '固定骨架', 'owner': 'Workflow 种子', 'writable': False},
            {
                'id': 'run_timeout_seconds',
                'label': '运行超时',
                'owner': 'product_settings',
                'writable': True,
            },
            {'id': 'max_audit_rounds', 'label': '审改轮数', 'owner': 'product_settings', 'writable': True},
            {'id': 'prep_min_rounds', 'label': '写前访谈最少轮数', 'owner': 'product_settings', 'writable': True},
            {'id': 'prep_max_rounds', 'label': '写前访谈最多轮数', 'owner': 'product_settings', 'writable': True},
        ],
    },
    {
        'id': 'extensions',
        'title': '插件与技能',
        'order': 5,
        'description': '扩展中心：内置与静态目录、已安装扩展、启用状态、版本、来源、对话挂接与写作授权。',
        'entries': [
            {'id': 'installed', 'label': '已安装', 'owner': 'LangBot 插件/技能表', 'writable': True},
            {'id': 'enabled', 'label': '启用状态', 'owner': 'LangBot 插件表', 'writable': True},
            {'id': 'version', 'label': '版本', 'owner': 'LangBot 插件表', 'writable': True},
            {'id': 'roles', 'label': '角色挂接', 'owner': 'Agent/Workflow', 'writable': True},
            {'id': 'writing_tool_grants_json', 'label': '写作授权', 'owner': 'product_settings', 'writable': True},
        ],
    },
    {
        'id': 'policy',
        'title': '权限与出站',
        'order': 6,
        'description': '入站/出站白名单、产品开关与只读状态。',
        'entries': [
            {'id': 'inbound_allowlist_json', 'label': '入站白名单', 'owner': 'product_settings', 'writable': True},
            {'id': 'outbound_allowlist_json', 'label': '出站白名单', 'owner': 'product_settings', 'writable': True},
            {'id': 'feature_flags_json', 'label': '产品开关', 'owner': 'product_settings', 'writable': True},
            {'id': 'product_name', 'label': '产品名', 'owner': 'product_settings', 'writable': True},
        ],
    },
]


def public_schema() -> dict[str, Any]:
    """Return the read-only contract exposed to the settings page."""
    return {
        'version': FIELD_OWNERSHIP_VERSION,
        'owner': 'product_settings + LangBot entities',
        'allowed_setting_keys': PRODUCT_SETTING_KEYS,
        'field_ownership': FIELD_OWNERSHIP,
        'sections': SETTINGS_SECTIONS,
        'generated_artifacts': [
            {'path': '$LANGBOT_DATA_ROOT/config.yaml', 'generator': 'product.settings.generator'},
            {
                'path': 'data/config/models.json + data/config/system.json:ai.model',
                'generator': 'scripts/render_legacy_worker_cfg.py',
            },
        ],
    }
