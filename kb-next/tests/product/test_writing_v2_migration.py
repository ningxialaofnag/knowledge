from __future__ import annotations

import asyncio
import copy
from types import SimpleNamespace

from langbot.pkg.product.writing import (
    WRITING_WORKFLOW_DESCRIPTION,
    WRITING_WORKFLOW_NAME,
    ProductWritingService,
    WritingCaseStore,
    build_writing_graph,
)

OLD_INPUT = (
    '【任务、文种配置与素材】\n{{ prepare.result.brief }}\n\n'
    '{gate}'
    '【强制自检核查表】\n{{ selfcheck.result.summary }}\n\n'
    '{selfcheck}'
    '{draft}只输出 JSON issues。'
)


def _real_v2_graph() -> dict:
    graph = copy.deepcopy(build_writing_graph())
    graph['nodes'] = [
        node for node in graph['nodes']
        if node['id'] not in ('review_parallel', 'review_parallel2')
    ]
    old_edges = [
        {'from': 'draft_short', 'branch': 'ok', 'to': 'review_initial'},
        {'from': 'review_initial', 'to': 'gate_initial'},
        {'from': 'gate_initial', 'to': 'review_detailed'},
        {'from': 'review_detailed', 'to': 'gate_detailed'},
        {'from': 'gate_draft2', 'to': 'review_initial2'},
        {'from': 'review_initial2', 'to': 'gate_initial2'},
        {'from': 'gate_initial2', 'to': 'review_detailed2'},
        {'from': 'review_detailed2', 'to': 'gate_detailed2'},
    ]
    graph['edges'] = [
        edge for edge in graph['edges']
        if edge.get('to') not in ('review_parallel', 'review_parallel2')
        and edge.get('from') not in (
            'review_parallel', 'review_parallel2',
            'review_initial', 'review_detailed', 'review_initial2', 'review_detailed2',
        )
    ] + old_edges
    for node in graph['nodes']:
        node_id = node['id']
        if node_id == 'prepare':
            node['config']['params'].pop('skill', None)
            node['config']['params'].pop('prep', None)
        if node_id == 'review_initial':
            node['config']['input'] = OLD_INPUT.format(
                gate='【起草门禁】\n{{ gate_draft.result.summary }}\n\n',
                selfcheck='', draft='【待审稿】\n{{ selfcheck.result.text }}\n\n',
            )
        if node_id == 'review_detailed':
            node['config']['input'] = OLD_INPUT.format(
                gate='【起草门禁】\n{{ gate_draft.result.summary }}\n\n',
                selfcheck='', draft='【待审稿】\n{{ selfcheck.result.text }}\n\n',
            )
        if node_id == 'review_initial2':
            node['config']['input'] = OLD_INPUT.format(
                gate='【第二轮起草门禁】\n{{ gate_draft2.result.summary }}\n\n',
                selfcheck='', draft='【待审稿】\n{{ selfcheck2.result.text }}\n\n',
            )
        if node_id == 'review_detailed2':
            node['config']['input'] = OLD_INPUT.format(
                gate='【第二轮起草门禁】\n{{ gate_draft2.result.summary }}\n\n',
                selfcheck='', draft='【待审稿】\n{{ selfcheck2.result.text }}\n\n',
            )
        if node_id in ('gate_final', 'gate_final2'):
            node['config']['params']['ignore_reviews'] = True
    return graph


def test_real_v2_graph_migrates_checklist_inputs_and_prepare_params(tmp_path):
    old = _real_v2_graph()
    old_nodes = {node['id']: node for node in old['nodes']}
    assert 'review_parallel' not in old_nodes
    assert 'review_checklist' not in old_nodes['review_initial']['config']['input']
    assert 'skill' not in old_nodes['prepare']['config']['params']

    class _WorkflowService:
        def __init__(self):
            self.updated = None

        async def get_workflows(self, context):
            return [{'uuid': 'wf-v2-real', 'name': WRITING_WORKFLOW_NAME}]

        async def get_workflow(self, context, workflow_uuid):
            return {'description': '固定骨架 writing=v2', 'graph': old}

        async def validate_graph(self, context, graph):
            return []

        async def update_workflow(self, context, workflow_uuid, payload):
            self.updated = payload

    workflows = _WorkflowService()

    async def request_context():
        return None

    async def default_model():
        return ''

    service = ProductWritingService(
        SimpleNamespace(workflow_service=workflows),
        SimpleNamespace(_request_context=request_context),
        cases=WritingCaseStore(tmp_path / 'cases'),
    )
    service._default_model = default_model

    assert asyncio.run(service.ensure_workflow()) == 'wf-v2-real'
    assert workflows.updated is not None
    assert workflows.updated['description'] == WRITING_WORKFLOW_DESCRIPTION
    updated = {node['id']: node for node in workflows.updated['graph']['nodes']}
    defaults = {node['id']: node for node in build_writing_graph()['nodes']}
    for node_id in ('review_initial', 'review_detailed', 'review_initial2', 'review_detailed2'):
        assert updated[node_id]['config']['input'] == defaults[node_id]['config']['input']
    for key in ('skill', 'prep'):
        assert updated['prepare']['config']['params'][key] == defaults['prepare']['config']['params'][key]
    assert 'review_parallel' in updated and 'review_parallel2' in updated
    assert 'ignore_reviews' not in updated['gate_final']['config']['params']
    assert 'ignore_reviews' not in updated['gate_final2']['config']['params']
    assert (tmp_path / 'writing-workflow-v2-backup.json').is_file()
