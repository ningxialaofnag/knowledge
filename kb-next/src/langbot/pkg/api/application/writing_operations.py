"""产品写作 Workflow 的 operation：准备、自检、门禁、修订收集、打包。"""

from __future__ import annotations

from typing import Any

from pydantic import Field

from ...product.writing import ProductWritingError, ProductWritingService
from ..authz import Permission
from .contracts import Input, Operation


def _service(ap) -> ProductWritingService:
    service = getattr(ap, 'product_writing', None)
    if service is None:
        raise ValueError('产品写作服务尚未初始化')
    return service


async def _call(ap, method: str, payload: dict[str, Any]) -> dict[str, Any]:
    service = _service(ap)
    try:
        return await getattr(service, method)(payload)
    except ProductWritingError as exc:
        raise ValueError(str(exc)) from exc


class WritingPrepareInput(Input):
    text: str = Field(default='', max_length=100_000)
    profile: str = Field(default='', max_length=64)
    materials: list[dict[str, Any]] = Field(default_factory=list)
    attachments: list[dict[str, Any]] = Field(default_factory=list)
    conversation_id: str = Field(default='', max_length=255)
    model_uuid: str = Field(default='', max_length=64)
    retrieval: bool = True
    skill: str = Field(default='', max_length=64)
    prep: dict[str, Any] = Field(default_factory=dict)


class WritingCaseInput(Input):
    case_id: str = Field(min_length=1, max_length=64)


class WritingSelfcheckInput(WritingCaseInput):
    draft: str = Field(default='', max_length=200_000)


class WritingGateDraftInput(WritingCaseInput):
    text: str = Field(default='', max_length=200_000)
    unsupported: int = 0


class WritingGateReviewInput(WritingCaseInput):
    stage: str = 'initial'
    round: int = 1
    text: str = Field(default='', max_length=100_000)
    draft: str = Field(default='', max_length=200_000)
    task: str = Field(default='write', max_length=16)


class WritingReviewParallelInput(WritingCaseInput):
    round: int = 1
    initial_input: str = Field(default='', max_length=200_000)
    detailed_input: str = Field(default='', max_length=200_000)


class WritingReviseCollectInput(WritingCaseInput):
    round: int = 2
    text: str = Field(default='', max_length=100_000)
    task: str = Field(default='write', max_length=16)


class WritingGateFinalInput(WritingCaseInput):
    round: int = 1
    items: str = Field(default='', max_length=100_000)
    draft: str = Field(default='', max_length=200_000)
    ignore_reviews: bool = False
    task: str = Field(default='write', max_length=16)
    allow_revise: bool = True


class WritingTaskCaptureInput(WritingCaseInput):
    text: str = Field(default='', max_length=200_000)


class WritingTaskPackInput(WritingCaseInput):
    task: str = Field(default='', max_length=16)


async def prepare(ap, context, payload: WritingPrepareInput) -> dict[str, Any]:
    return await _call(ap, 'prepare_case', payload.model_dump())


async def selfcheck(ap, context, payload: WritingSelfcheckInput) -> dict[str, Any]:
    return await _call(ap, 'selfcheck_case', payload.model_dump())


async def gate_draft(ap, context, payload: WritingGateDraftInput) -> dict[str, Any]:
    return await _call(ap, 'gate_draft_case', payload.model_dump())


async def gate_review(ap, context, payload: WritingGateReviewInput) -> dict[str, Any]:
    return await _call(ap, 'gate_review_case', payload.model_dump())


async def review_parallel(ap, context, payload: WritingReviewParallelInput) -> dict[str, Any]:
    from .workflow_context import current_workflow

    service = _service(ap)
    workflow = current_workflow()
    runtime = getattr(context, 'runtime', None) or getattr(workflow, 'runtime', None)
    message = getattr(context, 'message', None) or getattr(workflow, 'message', None)
    try:
        return await service.parallel_review_case(
            payload.model_dump(),
            runtime=runtime,
            message=message,
        )
    except ProductWritingError as exc:
        raise ValueError(str(exc)) from exc


async def revise_collect(ap, context, payload: WritingReviseCollectInput) -> dict[str, Any]:
    return await _call(ap, 'collect_revision', payload.model_dump())


async def task_capture(ap, context, payload: WritingTaskCaptureInput) -> dict[str, Any]:
    return await _call(ap, 'capture_task_draft', payload.model_dump())


async def gate_final(ap, context, payload: WritingGateFinalInput) -> dict[str, Any]:
    return await _call(ap, 'gate_final_case', payload.model_dump())


async def pack_pass(ap, context, payload: WritingCaseInput) -> dict[str, Any]:
    return await _call(ap, 'pack_case', {**payload.model_dump(), 'success': True})


async def pack_fail(ap, context, payload: WritingCaseInput) -> dict[str, Any]:
    return await _call(ap, 'pack_case', {**payload.model_dump(), 'success': False})


async def task_pack_pass(ap, context, payload: WritingCaseInput) -> dict[str, Any]:
    return await _call(ap, 'pack_task_case', {**payload.model_dump(), 'success': True})


async def task_pack_fail(ap, context, payload: WritingCaseInput) -> dict[str, Any]:
    return await _call(ap, 'pack_task_case', {**payload.model_dump(), 'success': False})


def operations() -> list[Operation]:
    specs = [
        ('product.writing.prepare', prepare, WritingPrepareInput, True),
        ('product.writing.selfcheck', selfcheck, WritingSelfcheckInput, True),
        ('product.writing.gate.draft', gate_draft, WritingGateDraftInput, True),
        ('product.writing.gate.review', gate_review, WritingGateReviewInput, True),
        ('product.writing.review.parallel', review_parallel, WritingReviewParallelInput, True),
        ('product.writing.revise.collect', revise_collect, WritingReviseCollectInput, True),
        ('product.writing.task.capture', task_capture, WritingTaskCaptureInput, True),
        ('product.writing.gate.final', gate_final, WritingGateFinalInput, True),
        ('product.writing.pack.pass', pack_pass, WritingCaseInput, True),
        ('product.writing.pack.fail', pack_fail, WritingCaseInput, True),
        ('product.writing.task.pack', task_pack_pass, WritingTaskPackInput, True),
        ('product.writing.task.pack.fail', task_pack_fail, WritingTaskPackInput, True),
    ]
    return [
        Operation(operation_id, Permission.RUNTIME_OPERATE, handler, input_type, dict[str, Any], side_effect=side)
        for operation_id, handler, input_type, side in specs
    ]


__all__ = ['operations']
