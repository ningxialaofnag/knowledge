#!/usr/bin/env python3
"""tests/test_old_station_model_presets.py — S-580 旧站 DeepSeek 预设/默认模型。

旧站（8770 旧壳）的 model_manager.PRESETS 与模板默认值仍写着已经不可用的
deepseek-v4-flash / deepseek-chat / deepseek-reasoner；应改为当前 API 实际可用的
deepseek-flash / deepseek-v4-pro。不改产品设置页与 kb-next 迁移夹具。
跑法：./venv/bin/python tests/test_old_station_model_presets.py -v
"""
import json
import os
import sys
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import model_manager as mm  # noqa: E402

CURRENT = ['deepseek-flash', 'deepseek-v4-pro']
STALE = ('deepseek-v4-flash', 'deepseek-chat', 'deepseek-reasoner')


class OldStationModelPresetsTest(unittest.TestCase):
    def test_deepseek_preset_lists_current_models(self):
        self.assertEqual(mm.PRESETS['deepseek']['models'], CURRENT)
        for name in STALE:
            self.assertNotIn(name, mm.PRESETS['deepseek']['models'])

    def test_old_shell_template_has_no_retired_deepseek_model_names(self):
        with open(os.path.join(BASE, 'templates', 'main.html'), encoding='utf-8') as f:
            html = f.read()
        for name in STALE:
            self.assertFalse(name in html, '旧模型名仍出现在旧壳模板: ' + name)
        self.assertIn("'deepseek-flash'", html)

    def test_test_provider_default_model_uses_current_deepseek_model(self):
        # 不联网：打桩 /models 返回 200 和当前模型清单，看无模型时兜底 model。
        orig = mm._http
        seen = {}

        def fake_http(url, headers=None, body=None, method=None, timeout=None):
            seen['url'] = url
            return 200, json.dumps({'data': [{'id': 'deepseek-flash'},
                                              {'id': 'deepseek-v4-pro'}]}).encode('utf-8')

        mm._http = fake_http
        try:
            out = mm.test_provider({
                'type': 'deepseek',
                'baseUrl': 'https://api.deepseek.com',
                'apiKey': 'sk-test-placeholder',
            })
        finally:
            mm._http = orig
        self.assertTrue(out['connected'], out)
        self.assertEqual(out['model'], 'deepseek-flash')
        self.assertEqual(out['models'], CURRENT)
        self.assertTrue(seen['url'].endswith('/models'))


if __name__ == '__main__':
    unittest.main()
