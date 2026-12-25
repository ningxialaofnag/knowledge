"""第 7 步：意图路由（复用旧 writing_v2.intent 规则 + 产品级覆盖规则）。"""

from __future__ import annotations

import json

import pytest

from langbot.pkg.product.router import ProductRouter, RoutingConfigError

ROUTER = ProductRouter()


@pytest.mark.parametrize(
    ('text', 'kind', 'case_group'),
    [
        # 普通问答 5
        ('网络安全等级保护有哪些要求', 'chat', '问答'),
        ('公司差旅制度有哪些要求', 'chat', '问答'),
        ('信息安全等级保护测评周期是多久', 'chat', '问答'),
        ('怎么写请示', 'chat', '问答'),
        ('这份报告的结构是什么', 'chat', '问答'),
        # 资料检索 5
        ('搜一下网络安全的制度', 'chat', '检索'),
        ('帮我找一下差旅报销的标准', 'chat', '检索'),
        ('库里有没有关于数据分类分级的文件', 'chat', '检索'),
        ('查一下2024年审计报告', 'chat', '检索'),
        ('有没有关于等保的模板', 'chat', '检索'),
        # 成稿 5
        ('写一份关于举办培训的通知', 'writing', '成稿'),
        ('帮我起草一份请示', 'writing', '成稿'),
        ('给我生成一份技术方案', 'writing', '成稿'),
        ('拟一份会议纪要', 'writing', '成稿'),
        ('写一篇500字的总结', 'writing', '成稿'),
        # 改稿 3
        ('把这份通知改一下', 'writing', '改稿'),
        ('帮我润色这份报告', 'writing', '改稿'),
        ('校对一下这份制度', 'writing', '改稿'),
        # 闲聊/命令 2
        ('你好', 'chat', '闲聊'),
        ('/help', 'command', '命令'),
    ],
)
def test_twenty_routing_cases(text, kind, case_group):
    result = ROUTER.classify(text)
    assert result['kind'] == kind, (case_group, text)
    if kind == 'chat':
        assert result['is_task'] is False
    if kind == 'writing':
        assert result['is_task'] is True
        assert result['task_type'] in {'起草', '修改', '校对', '立项审核', '合规审查', '审查'} or result[
            'genre'
        ]


def test_ambiguous_stays_chat_with_writing_hint():
    result = ROUTER.classify('这份材料可以先帮我看看')
    assert result['kind'] == 'chat'
    assert result['hint'] == '可以按写作流程生成稿子'


def test_question_with_task_verb_is_not_writing():
    for text in ('写一篇总结怎么写', '怎么写一份通知', '写请示有什么要求', '有没有写报告的模板'):
        assert ROUTER.classify(text)['kind'] == 'chat', text


def test_command_is_not_misread_as_writing():
    result = ROUTER.classify('/写一份通知')
    assert result['kind'] == 'command'
    assert result['is_task'] is False


def test_attachments_alone_do_not_trigger_writing():
    result = ROUTER.classify('这份材料有哪些要求', attachments=[{'name': '材料.docx'}])
    assert result['kind'] == 'chat'
    assert result['attachments'] == 1
    assert result['is_task'] is False


def test_natural_write_one_phrase_routes_direct_intro_to_writing():
    text = '帮我给用户写一个知识中枢企业版的对外介绍，一两千字，发给客户看'
    result = ROUTER.classify(text)
    assert result['kind'] == 'writing'
    assert result['is_task'] is True
    assert result['genre'] in {'对外介绍', '产品介绍'}


def test_routing_config_can_override_without_code(tmp_path):
    path = tmp_path / 'routing.json'
    path.write_text(
        json.dumps(
            {
                'version': 1,
                'rules': [
                    {'kind': 'writing', 'reason': '单位专用', 'match': {'contains': ['立项材料']}},
                ],
            },
            ensure_ascii=False,
        ),
        encoding='utf-8',
    )
    router = ProductRouter(path)
    result = router.classify('看一下这份立项材料')
    assert result['kind'] == 'writing'
    assert result['is_task'] is True
    assert result['reason'] == '单位专用'


def test_ambiguous_config_must_not_be_writing(tmp_path):
    path = tmp_path / 'routing.json'
    path.write_text(json.dumps({'version': 1, 'ambiguous': 'writing'}), encoding='utf-8')
    with pytest.raises(RoutingConfigError):
        ProductRouter(path)


def test_invalid_rule_is_rejected(tmp_path):
    path = tmp_path / 'routing.json'
    path.write_text(
        json.dumps({'version': 1, 'rules': [{'kind': 'ask', 'match': {'contains': ['x']}}]}),
        encoding='utf-8',
    )
    with pytest.raises(RoutingConfigError):
        ProductRouter(path)
