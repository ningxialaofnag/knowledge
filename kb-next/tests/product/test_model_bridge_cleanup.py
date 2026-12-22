"""A-47：bridge 在事件循环线程误同步调用时不得遗留未 await 的协程。"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from langbot.pkg.product.model_bridge import LangBotModelBridge, ModelBridgeError


async def test_submit_closes_coroutine_when_called_on_event_loop():
    bridge = LangBotModelBridge(
        SimpleNamespace(),
        loop=asyncio.get_running_loop(),
        context_factory=None,
    )

    async def _noop():
        return 1

    coro = _noop()
    assert coro.cr_frame is not None
    with pytest.raises(ModelBridgeError):
        bridge._submit(coro)
    assert coro.cr_frame is None
