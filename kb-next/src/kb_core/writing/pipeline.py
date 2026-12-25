#!/usr/bin/env python3
"""旧 writing_v2 六步流水线已归档（2026-12-26，S-551）。

当前产品的唯一写作流程是 ``langbot.pkg.product.writing`` 的 A1–A8 主流程
（短稿走快速通道），由工作流门禁、写前 prep 与写作 case 驱动。
本模块不再接入生产；保留 ``run_task`` 这个名字只为让误调用明确失败，
绝不继续执行旧 ``pack``/自检/建议替换逻辑，也不提供 fail-open 结果。
"""
from __future__ import annotations


class LegacyWritingPipelineError(RuntimeError):
    """旧六步入口已归档，不能再作为生产写作流程执行。"""


def run_task(*_args, **_kwargs):
    raise LegacyWritingPipelineError(
        '旧 writing_v2 六步流水线已归档，不再接入生产；'
        '当前唯一写作流程是 A1–A8（langbot.pkg.product.writing），'
        '短稿走快速通道。请使用产品写作接口，不要把修改建议当正文替换。'
    )


__all__ = ['LegacyWritingPipelineError', 'run_task']
