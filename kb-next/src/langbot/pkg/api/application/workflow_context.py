"""Expose the running workflow to product operations.

Application operations receive a :class:`RequestContext` (the authorization
boundary), not the :class:`WorkflowExecutionContext`.  A few product
operations still need the running workflow's runtime and message, for example
the writing workflow's parallel review operation, which invokes two Agent
roles through the workflow runtime.  The workflow adapter sets this context
variable only for the duration of one application operation call.
"""

from __future__ import annotations

from contextvars import ContextVar, Token
from typing import Any

_CURRENT_WORKFLOW: ContextVar[Any] = ContextVar('langbot_current_workflow', default=None)


def current_workflow() -> Any:
    return _CURRENT_WORKFLOW.get()


def set_workflow(context: Any) -> Token:
    return _CURRENT_WORKFLOW.set(context)


def reset_workflow(token: Token) -> None:
    _CURRENT_WORKFLOW.reset(token)


__all__ = ['current_workflow', 'reset_workflow', 'set_workflow']
