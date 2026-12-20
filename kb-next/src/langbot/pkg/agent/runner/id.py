"""Agent runner ID parsing and formatting."""

from __future__ import annotations

import dataclasses

BUILTIN_LOCAL_AGENT_RUNNER_ID = 'builtin:knowledgehub/LocalAgent/default'
"""Runner ID of the built-in LocalAgent shipped with the product."""

LEGACY_LOCAL_AGENT_RUNNER_ID = 'plugin:langbot-team/LocalAgent/default'
"""Pre-builtin LocalAgent Runner ID, kept only as a migration-compatible alias."""

BUILTIN_RUNNER_ALIASES = {LEGACY_LOCAL_AGENT_RUNNER_ID: BUILTIN_LOCAL_AGENT_RUNNER_ID}


def canonical_runner_id(runner_id: str) -> str:
    """Map a migration-compatible Runner alias to its current Runner ID."""
    return BUILTIN_RUNNER_ALIASES.get(runner_id, runner_id)


@dataclasses.dataclass(frozen=True)
class RunnerIdParts:
    """Parsed runner ID components."""

    source: str  # 'plugin' or 'builtin'
    plugin_author: str
    plugin_name: str
    runner_name: str

    def to_plugin_id(self) -> str:
        """Return plugin identifier as author/name."""
        return f'{self.plugin_author}/{self.plugin_name}'


def parse_runner_id(runner_id: str) -> RunnerIdParts:
    """Parse runner ID string into components.

    Args:
        runner_id: Runner ID in format '<source>:author/plugin_name/runner_name',
            where source is 'plugin' or 'builtin'

    Returns:
        RunnerIdParts with parsed components

    Raises:
        ValueError: If runner_id format is invalid
    """
    source, separator, value = runner_id.partition(':')
    if separator and source in ('plugin', 'builtin'):
        parts = value.split('/')
        if len(parts) != 3:
            raise ValueError(
                f'Invalid {source} runner ID format: {runner_id}. '
                f'Expected: {source}:author/plugin_name/runner_name'
            )
        plugin_author, plugin_name, runner_name = parts
        if not plugin_author or not plugin_name or not runner_name:
            raise ValueError(
                f'Invalid {source} runner ID: {runner_id}. author, plugin_name, and runner_name must be non-empty'
            )
        return RunnerIdParts(
            source=source,
            plugin_author=plugin_author,
            plugin_name=plugin_name,
            runner_name=runner_name,
        )
    # Only built-in and plugin runner IDs are valid at the protocol boundary.
    raise ValueError(
        f'Invalid runner ID format: {runner_id}. '
        'Expected: plugin:author/plugin_name/runner_name or builtin:author/plugin_name/runner_name'
    )


def format_runner_id(
    source: str,
    plugin_author: str,
    plugin_name: str,
    runner_name: str,
) -> str:
    """Format runner ID from components.

    Args:
        source: Runner source ('plugin' or 'builtin')
        plugin_author: Plugin author
        plugin_name: Plugin name
        runner_name: Runner component name

    Returns:
        Runner ID string
    """
    if source in ('plugin', 'builtin'):
        return f'{source}:{plugin_author}/{plugin_name}/{runner_name}'
    else:
        raise ValueError(f'Invalid runner source: {source}. Expected: plugin or builtin')


def is_plugin_runner_id(runner_id: str) -> bool:
    """Check if runner ID is a plugin runner.

    Args:
        runner_id: Runner ID string

    Returns:
        True if runner ID starts with 'plugin:'
    """
    return runner_id.startswith('plugin:')


def is_builtin_runner_id(runner_id: str) -> bool:
    """Check if runner ID is a built-in runner.

    Args:
        runner_id: Runner ID string

    Returns:
        True if runner ID starts with 'builtin:'
    """
    return runner_id.startswith('builtin:')
