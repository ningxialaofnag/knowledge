"""每日消息配额：第 12 步清退云端计费后，本地部署不设云端配额。"""

from __future__ import annotations

from .. import entities, stage


@stage.stage_class('RequireDailyMessageQuota')
class DailyMessageQuota(stage.PipelineStage):
    async def process(self, query, stage_inst_name):
        del stage_inst_name
        return entities.StageProcessResult(result_type=entities.ResultType.CONTINUE, new_query=query)
