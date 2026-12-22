"""MCP 资源工具常量。

单独放在不依赖 ``langbot.pkg.core`` 的模块里，避免
``resource_builder -> mcp -> core.app -> ... -> resource_builder`` 循环导入。
"""

# Synthesized LLM tools for MCP resources (not from server tools/list).
# Dispatched in MCPLoader.invoke_tool; placeholder func on LLMTool is never used.
# Prefixed with langbot_ to avoid clashing with MCP server tool names.
MCP_TOOL_LIST_RESOURCES = 'langbot_mcp_list_resources'
MCP_TOOL_READ_RESOURCE = 'langbot_mcp_read_resource'
