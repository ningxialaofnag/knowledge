"""对话助手用的技能安装 Host 工具（T1-6/T1-7）。

只做参数转接，真正的下载、校验、发布、刷新和审计都在
``skill_install.SkillInstaller``。安装工具只加入默认对话助手工具表，
不进入 A1–A8 写作角色的工具白名单。
"""

from __future__ import annotations

from typing import Any

TOOL_NAME = 'skill_install_url'
TOOL_NAMES = frozenset({TOOL_NAME})
TOOL_DEFINITIONS: tuple[dict[str, Any], ...] = (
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
    if name != TOOL_NAME:
        raise ValueError(f'未知的技能安装工具：{name}')
    arguments = parameters if isinstance(parameters, dict) else {}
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


__all__ = ['TOOL_DEFINITIONS', 'TOOL_NAME', 'TOOL_NAMES', 'definitions', 'has_tool', 'invoke']
