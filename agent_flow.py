#!/usr/bin/env python3
"""agent_flow.py — 智能体的工作流程（给前端展示用的一份「说明书 + 实测口径」）。

为什么把流程写进代码里而不是写在文档里：用户在页面上问「你这智能体到底是怎么干的」，
如果只能贴一段散文，没人能验证。这里的每一步都对应一个真实函数，页面上的步骤条
回填的也是同一套名字（qa_engine 的 trace / writing_v2 的 steps），
所以「说明」和「实际跑的」永远是同一件事，不会各说各话。

两种任务、两条链，由 writing_v2.intent 自动分流：
  提问「技术要求有哪些」      → 问答链（检索 + 证据合成，10 秒内）
  派活「写一份关于××的通知」  → 成稿链（六步强制流水线，不许跳步）
"""
from __future__ import annotations

ASK_STEPS = [
    {
        'no': 1, 'name': '问题理解',
        'what': '判断这是问知识还是派活；多轮时把「这个项目」这类指代补全成可独立检索的查询。',
        'rule': '改写失败就退回原句检索，不因为一句改写把问题弄丢。',
        'code': 'qa_engine.rewrite_query',
    },
    {
        'no': 2, 'name': '多库检索',
        'what': '向量检索与 BM25 关键词检索各跑一遍再融合，候选取 max(2k,16) 条；'
                '按你选的文档类型 / 路径过滤。',
        'rule': '选中的类型查不到时，退回不限类型并把「这是不限类型的结果」写在回答里，'
                '不让你误以为库里没有。',
        'code': 'qa_engine.retrieve → hybrid_search.search_hybrid',
    },
    {
        'no': 3, 'name': '重排精选',
        'what': '把候选交给模型按相关性排序，只留最相关的 k 条进上下文。',
        'rule': '重排失败就保持原顺序，宁可留几条噪声，也不把可能对的那条扔掉。',
        'code': 'qa_engine.rerank',
    },
    {
        'no': 4, 'name': '证据装配',
        'what': '「你提供的资料」排最前，知识库证据接在后面，统一编号 [1][2]…；'
                '长段落按问句里出现的词取窗口，而不是一律砍前 700 字。',
        'rule': '截断位置决定答对答不对：有实测「596 万」正好落在第 730 个字，'
                '砍前 700 字就答成「没有相关信息」。',
        'code': 'qa_engine._clip_to_query / _evidence_block',
    },
    {
        'no': 5, 'name': '生成回答',
        'what': '只依据证据作答，每条结论后标 [n]；要成文时按体裁判式，'
                '以你提供的资料为主干、知识库为补充。',
        'rule': '模型调用失败降级为原文抽取（只摘录、不生成），不会因此编一段话给你。',
        'code': 'qa_engine.answer → llm_client.chat',
    },
    {
        'no': 6, 'name': '引用核对',
        'what': '校验正文里出现的每个 [n] 是否真的在证据范围内，把实际引用列给你。',
        'rule': '出现不存在的编号会明确标出来，不假装「已核对」。',
        'code': 'qa_engine.answer 末尾',
    },
]

WRITE_STEPS = [
    {
        'no': 1, 'name': '需求解析',
        'what': '从一句话里抽出体裁、受众、章节骨架、关键词、必含要素；同时挑出这套文种该走哪条流程。',
        'rule': '解析不出来就停在这一步，不带着模糊需求往下写。',
        'code': 'writing_v2.spec.parse → workflow_config.flow_for_write',
    },
    {
        'no': 2, 'name': '多库路由检索',
        'what': '内部库优先，按需调用行业标准库 / 学术文献库；你给的材料排第一位。',
        'rule': '一条素材都没有就拒绝成稿；口径冲突记进清单，不替你选一个。',
        'code': 'writing_v2.router.route',
    },
    {
        'no': 3, 'name': '起草（起草智能体）',
        'what': '按配置的章节骨架成文，每条依据挂来源。',
        'rule': '起草门禁（代码判定）：章节齐 / 无占位符 / 篇幅 / 必含要素；'
                '不过就打回补写一次，仍不过则停在原地不出稿。',
        'code': 'writing_v2.agents → writing_v2.workflows.draft_gate',
    },
    {
        'no': 4, 'name': '强制自检（核查表）',
        'what': '逐句对照素材查：条款被简化、标准号过期、要素缺失、数据不一致，产出合规差异核查表。',
        'rule': '这一步不可省略——早期「生成和自检混在一次调用」时，模型说自己核对过了，'
                '用户拿到手才发现条款被砍。',
        'code': 'writing_v2.audit.audit',
    },
    {
        'no': 5, 'name': '审核修改润色（审稿智能体）',
        'what': '对照素材与文种规范出问题清单，再逐条改；改动留痕，改不了的进「待人工确认」。',
        'rule': '审稿门禁：高风险问题必须闭环；改稿丢了章节就整段回退，不许越审越少。',
        'code': 'writing_v2.agents.review_agent → workflows.review_gate',
    },
    {
        'no': 6, 'name': '终审校核审计（终审智能体）',
        'what': '只判定不改稿：要素、可执行性、数据一致、标准时效、引用可核，逐项 pass / fail / warn。',
        'rule': '任一项判不合规就**打回审稿再改一轮**（默认最多 2 轮）；仍不通过则出稿但明确标'
                '「终审未通过」，未闭环项全部写进待确认清单——绝不假装通过。',
        'code': 'writing_v2.agents.final_agent → workflows.final_gate',
    },
    {
        'no': 7, 'name': '输出打包',
        'what': '定稿 docx、合规差异核查表 xlsx、待确认疑点清单 md、素材索引 md。',
        'rule': '交付物落到磁盘并给出路径，不是只在对话里回你一段文字。',
        'code': 'writing_v2.pack.pack',
    },
]

DESIGN = {
    'updated': '2026-12-06',
    'title': '智能体工作流程',
    'summary': '两种任务两条链，自动分流：问知识走「问答链」；派活走「成稿链」——'
               '起草 → 审核修改润色 → 终审校核审计，三道门禁由代码判定，不通过就打回或不出稿。'
               '每条链的阶段、开关与阈值都在页面上可配置；右侧「资料提供区」给的材料排第一位。',
    'routing': [
        {'match': '「××的技术要求有哪些」「库里有几篇关于××的」', 'to': 'ask',
         'label': '问答链'},
        {'match': '「写一份关于××的通知」「把这份纪要改一遍」', 'to': 'write',
         'label': '成稿链'},
    ],
    'ask': {
        'id': 'ask', 'name': '问答链 · 证据驱动回答',
        'when': '提问、查资料、问数据、问规范要求',
        'why': '提问要的是「快且准」，所以只做检索 + 证据合成，不让模型自由发挥；'
               '每条结论都能点回原文。',
        'steps': ASK_STEPS,
        'turns': '一般 6-15 秒（含 1 次查询改写、1 次重排、1 次生成；都在关思考链模式下）',
        'guards': ['证据不足直接说「没有足够信息」，不猜',
                   '正文每个 [n] 都可核对，编号越界会标出来',
                   '模型失败降级原文抽取，绝不生成未在库中出现的内容'],
    },
    'write': {
        'id': 'write', 'name': '成稿链 · 六步强制流水线',
        'when': '起草、修改、审查、校对类任务',
        'why': '成稿的坑是「偷工减料」：条款被简化、标准号是旧的、该有的考核指标没写。'
               '所以三个角色分开跑（起草 / 审稿 / 终审），阶段之间是代码判定的门禁：'
               '起草不合格不出稿，审稿丢章节就回退，终审不过就打回重改。',
        'steps': WRITE_STEPS,
        'turns': '按篇幅 1-5 分钟，比问答慢，但产出的是 4 件可交付文件',
        'guards': ['不许跳步：起草门禁、审稿门禁、终审门禁逐道过',
                   '终审判不合规 → 打回审稿重改（默认最多 2 轮），不会假装通过',
                   '无素材拒稿，不凭空写',
                   '口径冲突 / 需人判断的一律列成清单，不替你拍板'],
    },
}


def describe() -> dict:
    return DESIGN


def writing_trace(report: dict) -> list:
    """把 writing_v2 的运行报告转成和问答链一样的步骤条结构。"""
    out = []
    import re
    for i, s in enumerate(report.get('steps') or [], 1):
        st = s.get('status') or 'ok'
        # 流水线的步骤名是「1/6 需求解析」，步骤条上不需要再重复一遍序号
        nm = re.sub(r'^\s*\d+[a-z]?\s*/\s*\d+\s*', '', str(s.get('name') or ('%d' % i)))
        out.append({
            'name': nm, 
            'status': 'ok' if st == 'ok' else ('blocked' if st == 'blocked' else 'failed'),
            'ms': int(s.get('ms') or 0),
            'detail': str(s.get('detail') or '')[:200],
        })
    if not out:
        out = [{'name': '未执行', 'status': 'failed', 'ms': 0,
                'detail': str(report.get('reason') or '流水线没有返回步骤记录')}]
    return out
