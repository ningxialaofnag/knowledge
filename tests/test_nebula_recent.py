#!/usr/bin/env python3
"""tests/test_nebula_recent.py — 图谱抽样必须把「最近创建的节点」带进来。

否则新知识只在全库数字里涨，画布上还是那批老 hub，用户看到的就是一张死图。
跑法：./venv/bin/python tests/test_nebula_recent.py
"""
import os
import sys
import unittest
from unittest import mock

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import app  # noqa: E402
import nebula_data  # noqa: E402
import wiki_compiler as wc  # noqa: E402


def node(nid, created):
    return {'id': nid, 'type': 'concept', 'label': nid.split(':', 1)[-1], 'created': created}


class RecentNodesTest(unittest.TestCase):
    def setUp(self):
        self.nodes = {}
        for i, created in enumerate(['2026-01-01', '2026-01-02', '2026-01-03', '2026-01-04', '2026-01-05'], 1):
            self.nodes['con:old%d' % i] = node('con:old%d' % i, created)
        # 给老节点做出度数，让按度数选的配额落在 old1/old2 上
        edges = []
        for a, b in [('old1', 'old2'), ('old1', 'old3'), ('old1', 'old4'),
                     ('old2', 'old3'), ('old2', 'old4'), ('old3', 'old4'),
                     ('old1', 'old5')]:
            edges.append({'from': 'con:' + a, 'to': 'con:' + b, 'type': 'related', 'weight': 10})
        for nid, created in [('new1', '2026-12-16'), ('new2', '2026-12-15')]:
            self.nodes['con:' + nid] = node('con:' + nid, created)
        edges.append({'from': 'con:new1', 'to': 'con:old1', 'type': 'mentions', 'weight': 1})
        edges.append({'from': 'con:new2', 'to': 'con:old2', 'type': 'mentions', 'weight': 1})
        edges.append({'from': 'con:new1', 'to': 'con:new2', 'type': '支撑', 'weight': 1,
                      'created': '2026-12-16T12:00:00', 'updated': '2026-12-16T12:00:00'})
        self.graph = {'nodes': self.nodes, 'edges': edges}

    def test_recent_nodes_are_shown_and_linked(self):
        with mock.patch.object(app, 'get_graph', return_value=self.graph), \
             mock.patch.object(app, 'get_all_stats', return_value={}), \
             mock.patch.object(nebula_data, 'CLUSTERS', [('concept', '概念', '#A78BFA', 2)]), \
             mock.patch.object(nebula_data, 'RECENT_QUOTA', 2), \
             mock.patch.object(nebula_data, 'RECENT_LINKS', 2):
            d = nebula_data._build()
        shown = {n['id'] for n in d['nodes']}
        self.assertIn('con:new1', shown)
        self.assertIn('con:new2', shown)
        self.assertTrue(all(n.get('r') for n in d['nodes'] if n['id'].startswith('con:new')))
        links = {(l['from'], l['to']) for l in d['links']}
        self.assertTrue(('con:new1', 'con:old1') in links or ('con:old1', 'con:new1') in links)
        self.assertTrue(('con:new2', 'con:old2') in links or ('con:old2', 'con:new2') in links)
        # 关系类型必须进 payload；最近边（权重 1 的 LLM 逻辑关系）也要被强制保留
        typed = [l for l in d['links'] if l.get('t') == '支撑']
        self.assertTrue(typed, d['links'])
        self.assertEqual(d['meta']['shown_nodes'], len(d['nodes']))

    def test_add_edge_timestamps(self):
        g = {'nodes': {}, 'edges': []}
        wc.add_edge(g, 'a', 'b', '支撑', 1)
        e = g['edges'][0]
        self.assertEqual(e['type'], '支撑')
        self.assertTrue(e.get('created') and e.get('updated'))
        old_created = e['created']
        wc.add_edge(g, 'a', 'b', '支撑', 1)
        self.assertEqual(g['edges'][0]['weight'], 2)
        self.assertEqual(g['edges'][0]['created'], old_created)
        self.assertTrue(g['edges'][0].get('updated'))


if __name__ == '__main__':
    unittest.main(verbosity=2)
