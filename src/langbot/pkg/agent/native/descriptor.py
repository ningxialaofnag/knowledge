"""Descriptor for the built-in LocalAgent Runner.

The built-in Runner is part of the product rather than a plugin: its
configuration schema, labels, capabilities and permissions are copied from the
vendored LocalAgent 0.2.22 ``components/runner/default.yaml`` so the existing
Agent/Chat forms keep the same settings, but it is always available even when
the Plugin Runtime is disabled.
"""

from __future__ import annotations

import copy
import typing
from functools import lru_cache
from pathlib import Path

import yaml
from langbot_plugin.api.entities.builtin.runner.manifest import (
    RunnerCapabilities,
    RunnerPermissions,
)

from ..runner.descriptor import RunnerDescriptor
from ..runner.id import (
    BUILTIN_LOCAL_AGENT_RUNNER_ID,
    BUILTIN_RUNNER_ALIASES,
    canonical_runner_id,
)

BUILTIN_PLUGIN_AUTHOR = 'knowledgehub'
BUILTIN_PLUGIN_NAME = 'LocalAgent'
BUILTIN_RUNNER_NAME = 'default'
BUILTIN_RUNNER_SOURCE = 'builtin'

_LOCAL_AGENT_MANIFEST = Path(__file__).resolve().parent / 'localagent' / 'components' / 'runner' / 'default.yaml'

__all__ = [
    'BUILTIN_LOCAL_AGENT_RUNNER_ID',
    'BUILTIN_PLUGIN_AUTHOR',
    'BUILTIN_PLUGIN_NAME',
    'BUILTIN_RUNNER_NAME',
    'BUILTIN_RUNNER_SOURCE',
    'BUILTIN_RUNNER_ALIASES',
    'build_builtin_local_agent_descriptor',
    'builtin_runner_descriptors',
    'canonical_runner_id',
    'get_builtin_local_agent_descriptor',
]


def _load_local_agent_config() -> dict[str, typing.Any]:
    with _LOCAL_AGENT_MANIFEST.open('r', encoding='utf-8') as stream:
        manifest = yaml.safe_load(stream)
    if not isinstance(manifest, dict):
        raise ValueError(f'Invalid LocalAgent Runner manifest: {_LOCAL_AGENT_MANIFEST}')
    return manifest


@lru_cache(maxsize=1)
def _builtin_descriptor_template() -> RunnerDescriptor:
    manifest = _load_local_agent_config()
    spec = manifest.get('spec') or {}
    metadata = manifest.get('metadata') or {}

    permissions = RunnerPermissions.model_validate(spec.get('permissions') or {})
    capabilities = RunnerCapabilities.model_validate(spec.get('capabilities') or {})
    # The built-in runner runs in the Host process; it never receives Plugin
    # Runtime workspace-operation or MCP grants, only the resources it needs:
    # Host models, tools, knowledge bases, history and structured interactions.
    permissions = RunnerPermissions(
        models=list(permissions.models),
        tools=list(permissions.tools),
        knowledge_bases=list(permissions.knowledge_bases),
        history=list(permissions.history),
        events=[],
        storage=[],
        interactions=list(permissions.interactions),
    )

    return RunnerDescriptor(
        id=BUILTIN_LOCAL_AGENT_RUNNER_ID,
        source=BUILTIN_RUNNER_SOURCE,
        label=copy.deepcopy(metadata.get('label') or {}),
        description=copy.deepcopy(metadata.get('description') or {}),
        plugin_author=BUILTIN_PLUGIN_AUTHOR,
        plugin_name=BUILTIN_PLUGIN_NAME,
        runner_name=BUILTIN_RUNNER_NAME,
        plugin_version=str(metadata.get('version') or '') or None,
        config_schema=copy.deepcopy(spec.get('config') or []),
        capabilities=capabilities,
        permissions=permissions,
        raw_manifest={'metadata': {'supports_resume': bool(spec.get('resume'))}},
        usages=list(spec.get('usages') or ['agent']),
    )


def build_builtin_local_agent_descriptor() -> RunnerDescriptor:
    """Return a fresh copy of the built-in LocalAgent descriptor."""
    return _builtin_descriptor_template().model_copy(deep=True)


def get_builtin_local_agent_descriptor() -> RunnerDescriptor:
    """Return the built-in LocalAgent descriptor."""
    return build_builtin_local_agent_descriptor()


def builtin_runner_descriptors() -> list[RunnerDescriptor]:
    """Return every Runner descriptor built into the product."""
    return [build_builtin_local_agent_descriptor()]
