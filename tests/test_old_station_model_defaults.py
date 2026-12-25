#!/usr/bin/env python3
"""tests/test_old_station_model_defaults.py — S-586 旧站其它模块默认模型。

W-73 已把旧站预设/旧壳模板改为当前模型；这里覆盖其余旧站模块的兜底默认值：
config_manager.DEFAULT['ai']['model']、llm_client._openclaw_provider() 无模型时的
兜底，以及 conv_graph / fast_compile / night_worker / insights / knot 的默认字符串。
不改 kb-next、历史夹具/证据或注释里的旧模型名。
跑法：./venv/bin/python tests/test_old_station_model_defaults.py -v
"""
import json
import os
import sys
import tempfile
import tokenize
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import config_manager as cm  # noqa: E402
import llm_client  # noqa: E402

STALE = 'deepseek-v4-flash'
CURRENT = 'deepseek-flash'
OLD_STATION_FILES = [
    'config_manager.py',
    'conv_graph.py',
    'fast_compile.py',
    'night_worker.py',
    'llm_client.py',
    'insights.py',
    'knot.py',
]


def _string_literals(path):
    """返回文件里真正的字符串字面量（不含注释）：[(行号, 原文)]。"""
    out = []
    with open(path, 'rb') as f:
        for tok in tokenize.tokenize(f.readline):
            if tok.type == tokenize.STRING:
                out.append((tok.start[0], tok.string))
    return out


class OldStationModelDefaultsTest(unittest.TestCase):
    def test_config_manager_default_ai_model_is_current(self):
        self.assertEqual(cm.DEFAULT['ai']['model'], CURRENT)

    def test_no_retired_model_literal_in_old_station_code(self):
        for name in OLD_STATION_FILES:
            lits = _string_literals(os.path.join(BASE, name))
            stale = [(ln, s) for ln, s in lits if STALE in s]
            self.assertEqual(stale, [], f'{name} 仍含旧默认模型字面量: {stale}')
            self.assertTrue(any(s == repr(CURRENT) or s == '"' + CURRENT + '"'
                                for _, s in lits),
                            f'{name} 没有当前默认模型字面量 {CURRENT}')

    def test_openclaw_fallback_without_model_uses_current(self):
        tmp = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False,
                                          encoding='utf-8')
        json.dump({'models': {'providers': {'deepseek': {
            'baseUrl': 'https://api.deepseek.com',
            'apiKey': 'sk-test-placeholder'}}}}, tmp)
        tmp.close()
        orig = llm_client.CFG
        llm_client.CFG = tmp.name
        try:
            p = llm_client._openclaw_provider()
            explicit = llm_client._openclaw_provider('deepseek-v4-pro')
        finally:
            llm_client.CFG = orig
            os.unlink(tmp.name)
        self.assertEqual(p['model'], CURRENT)
        self.assertEqual(explicit['model'], 'deepseek-v4-pro')


if __name__ == '__main__':
    unittest.main()
