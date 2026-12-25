"""对话助手用的技能发现/安装 Host 工具（T1-6/T1-7/T5-1）。

只做参数转接：搜索复用现有联网检索，真正的下载、校验、发布、刷新和审计
都在 ``skill_install.SkillInstaller``。两个工具只加入默认对话助手工具表，
不进入 A1–A8 写作角色的工具白名单。
"""

from __future__ import annotations

from typing import Any

TOOL_NAME = 'skill_install_url'
SEARCH_TOOL_NAME = 'skill_search_candidates'
TOOL_NAMES = frozenset({TOOL_NAME, SEARCH_TOOL_NAME})
TOOL_DEFINITIONS: tuple[dict[str, Any], ...] = (
    {
        'name': SEARCH_TOOL_NAME,
        'description': (
            '按技能名称或用途搜索候选（复用现有联网检索），只列出候选，不安装。'
            '返回名称、来源、许可、更新时间、简介与可安装链接；缺许可、更新时间或'
            '来源时如实写“未核实/未声明”，不得编造。先向用户展示候选并等待用户'
            '确认选择，确认前不要调用 skill_install_url，不要自动安装；无外网、'
            '无结果或没有直链时提示用户提供公网 HTTPS 链接或上传本地 .zip。'
            '不要把找技能的请求当成写正文。'
        ),
        'parameters': {
            'type': 'object',
            'properties': {
                'query': {
                    'type': 'string',
                    'description': '技能名称或用途，例如“find-skills”“安全环保审核”',
                },
                'top_k': {
                    'type': 'integer',
                    'description': '最多返回几个候选（默认 6，最多 10）',
                },
            },
            'required': ['query'],
        },
    },
    {
        'name': TOOL_NAME,
        'description': (
            '按公网 HTTPS 链接安装一个纯文本技能包（zip 或 SKILL.md）。'
            '仅由对话助手在用户发来技能包链接并要求安装时调用；'
            '缺许可、含脚本/可执行文件、含凭据、内网链接、超限或非法包会返回具体原因。'
            '缺许可时先向用户说明，只有用户明确确认本地自用后才可用 confirm_local_use=true 重试；'
            '不得替用户确认，也不得伪造许可证。'
            '安装成功后立即生效，无需重启；不要用它处理写正文请求。'
        ),
        'parameters': {
            'type': 'object',
            'properties': {
                'url': {
                    'type': 'string',
                    'description': '公网 HTTPS 技能包链接（zip 或 SKILL.md）',
                },
                'confirm_local_use': {
                    'type': 'boolean',
                    'description': '是否已获得用户“仅本地自用”的明确确认；缺许可时才需要',
                },
            },
            'required': ['url'],
        },
    },
)


def definitions() -> list[dict[str, Any]]:
    return [
        {
            'name': item['name'],
            'description': item['description'],
            'parameters': dict(item['parameters']),
        }
        for item in TOOL_DEFINITIONS
    ]


def has_tool(name: str) -> bool:
    return name in TOOL_NAMES


async def invoke(ap, name: str, parameters: dict[str, Any] | None = None) -> str:
    if name not in TOOL_NAMES:
        raise ValueError(f'未知的技能工具：{name}')
    arguments = parameters if isinstance(parameters, dict) else {}
    if name == SEARCH_TOOL_NAME:
        from .skill_search import SkillSearchError, search_skill_candidates

        query = str(arguments.get('query') or '')
        raw_top = arguments.get('top_k', 6)
        top_k = raw_top if isinstance(raw_top, int) and not isinstance(raw_top, bool) else 6
        try:
            result = await search_skill_candidates(query, top_k=top_k)
        except SkillSearchError as exc:
            return (
                f'检索未完成（{exc.code}）：{exc}\n'
                '不得编造候选；请让用户提供公网 HTTPS 技能包链接或上传本地 .zip。'
            )
        rows = result.get('candidates') or []
        count = int(result.get('count') or 0)
        if not rows:
            return (
                str(result.get('message') or '没有找到候选。')
                + '\n不得编造候选；请让用户提供公网 HTTPS 技能包链接或上传本地 .zip。'
            )
        lines = [
            f"按名称检索到 {count} 个候选（只检索，未安装；搜索来源：{result.get('source') or '必应'}）。",
            '先将候选列给用户并请其确认选择；确认前不要调用 skill_install_url，不要自动安装。',
            '候选必须直接写进你给用户的最终回复正文，不要用 event_reply/send_message 代替正文，也不要只说“已列出”。',
        ]
        warnings = result.get('warnings') or []
        if warnings:
            lines.append('部分检索源失败：' + '；'.join(str(item) for item in warnings))
        for index, row in enumerate(rows[:10], 1):
            lines.append(f"{index}. {row.get('title') or row.get('page_url')}")
            license_source = str(row.get('license_source') or '未获取')
            if license_source == '仓库 LICENSE':
                license_source += '；安装仍按包内声明校验'
            license_note = '（无效的 SPDX 标识，安装可能拒绝）' if (
                row.get('license_valid') is False
                and row.get('license') not in {'未核实', '未声明', None, ''}
            ) else ''
            lines.append(
                f"   来源：{row.get('source') or '未核实'}；"
                f"许可：{row.get('license') or '未核实'}"
                f"（{license_source}）{license_note}；"
                f"更新时间：{row.get('updated_at') or '未核实'}"
            )
            lines.append(f"   简介：{row.get('summary') or '未提供'}")
            if row.get('installable'):
                lines.append(f"   安装链接：{row.get('install_url') or row.get('url')}")
            else:
                lines.append(
                    f"   页面：{row.get('page_url') or row.get('url')}"
                    '（非直链；请用户打开链接自行确认，不要自动安装）'
                )
        lines.append(
            '用户确认具体候选后再调用 skill_install_url；无直链或检索失败时请用户提供 HTTPS 链接或 .zip，不要编造。'
        )
        return '\n'.join(lines)
    url = arguments.get('url')
    confirm_local_use = arguments.get('confirm_local_use') is True
    from .skill_install import SkillInstallError, get_installer

    try:
        installer = get_installer(ap)
        if confirm_local_use:
            result = await installer.install_url(
                str(url or ''), actor='chat-assistant', confirm_local_use=True
            )
        else:
            result = await installer.install_url(str(url or ''), actor='chat-assistant')
    except SkillInstallError as exc:
        message = f'安装失败（{exc.code}）：{exc}'
        if exc.code == 'license_missing':
            message += ' 如你确认仅本地自用，请明确回复后再确认安装；不要写成已授权。'
        if exc.code == 'script_requires_confirm':
            plugin = (exc.details or {}).get('plugin_install') or {}
            if plugin:
                message += (
                    f" 需按插件安装（{plugin.get('settings')}），"
                    '不会自动执行脚本。'
                )
        return message
    skill = result.get('skill') or {}
    return (
        f"已安装技能「{skill.get('display_name') or skill.get('name')}」"
        f"（{skill.get('name')}），来源：{skill.get('source_url')}，"
        f"版本：{skill.get('version') or '0.0.0'}，"
        f"sha256：{str(skill.get('sha256') or '')[:12]}…。"
        + ('已按用户确认仅本地自用安装；许可未声明，未补写。' if confirm_local_use else '')
        + '无需重启，技能列表与写作路由已刷新；中文命名确认在后续步骤提供。'
    )


__all__ = [
    'SEARCH_TOOL_NAME',
    'TOOL_DEFINITIONS',
    'TOOL_NAME',
    'TOOL_NAMES',
    'definitions',
    'has_tool',
    'invoke',
]
