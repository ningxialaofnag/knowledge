from langbot.pkg.product.writing import task_from_prep, task_from_route_plan
from langbot.pkg.product.writing_prep import ProductWritingPrepService


def _plan(tasks):
    return {
        'route_version': 'route-v2',
        'skills': [{
            'id': 'multi-task', 'role': 'task', 'task': tasks,
            'roles': ['A1', 'A2', 'A3', 'A4', 'A5', 'A6', 'A7', 'A8'],
        }],
    }


def test_multi_task_package_keeps_a1_preferred_task():
    plan = _plan(['write', 'review', 'revise'])
    task, row = task_from_route_plan(plan, preferred='review')
    assert task == 'review' and row['id'] == 'multi-task'
    task, row = task_from_route_plan(plan, preferred='revise')
    assert task == 'revise' and row['id'] == 'multi-task'
    task, _ = task_from_route_plan(plan, preferred='polish')
    assert task == 'polish'


def test_single_task_package_and_no_preference_keep_compat():
    assert task_from_route_plan(_plan(['write']), preferred='review')[0] == 'write'
    assert task_from_route_plan(_plan(['write', 'review']))[0] == 'write'
    prep = {'task_type': 'review', 'route_plan': _plan(['write', 'review'])}
    assert task_from_prep(prep)[0] == 'review'


def test_route_task_fields_preserve_a1_review_judgement():
    state = {
        'task_type': 'review',
        'need_brief': {'task': {'id': 'review', 'name': '审校'}},
        'brief': {'task': '审校这份稿子'},
    }
    updated = ProductWritingPrepService._apply_route_task_fields(
        state, _plan(['write', 'review'])
    )
    assert updated['task_type'] == 'review'
    assert updated['task_package'] == 'multi-task'
    assert updated['need_brief']['task']['id'] == 'review'
