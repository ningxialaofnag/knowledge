#!/usr/bin/env python3
"""办公助手页（/agent）多档巡检。

为什么单独一个：`tools/ui/audit.py` 查的是主站 SPA 的「知识问答」页，
而用户每天真正打开的是独立页 `/agent`（办公助手 + 技能）。这页不做断点
巡检，手机/平板上「输入框被顶出屏幕、技能面板盖住发送键、侧栏关不掉」
这类问题没人会发现。

查什么（每档）：
  1. 页面无横向溢出；侧栏 / 消息列 / 输入卡都在屏内
  2. 输入框、发送键、附件、技能按钮可见且够大（≥24px）
  3. 手机/平板：菜单键可见，侧栏默认收起；点开能关（关闭键 + 蒙层）
  4. 技能面板：点开在屏内、有技能项、有「安装 / 管理技能」入口
  5. 空状态 6 张快捷卡都点得到，点一下能把话填进输入框
  6. 控制台 0 报错

用法:
  venv/bin/python tools/ui/office_audit.py
  venv/bin/python tools/ui/office_audit.py --profiles 375x667,1440x900
输出:
  docs/shots/ui-audit/<w>x<h>_office.png / _office_skill.png
  末行 `== FAIL: N ==`，必须为 0
"""
import argparse
import json
import os
import sys
from playwright.sync_api import sync_playwright

BASE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(BASE, 'docs/shots/ui-audit')
URL = 'http://127.0.0.1:8765/agent'

PROFILES = [(375, 667, '手机'), (390, 844, '手机大'), (768, 1024, '平板竖'),
            (1024, 768, '窄笔记本'), (1440, 900, '桌面')]

MEASURE = r"""() => {
  const W = innerWidth, H = innerHeight;
  const box = el => {
    if (!el) return null;
    const r = el.getBoundingClientRect(), s = getComputedStyle(el);
    return {shown: s.display !== 'none' && s.visibility !== 'hidden' && parseFloat(s.opacity) > .05,
            w: Math.round(r.width), h: Math.round(r.height),
            left: Math.round(r.left), right: Math.round(r.right),
            top: Math.round(r.top), bottom: Math.round(r.bottom)};
  };
  const inX = b => !!b && b.left >= -1 && b.right <= W + 1 && b.w > 0;
  const inY = b => !!b && b.top >= -1 && b.bottom <= H + 1 && b.h > 0;
  const side = document.getElementById('side');
  const sideBox = side.getBoundingClientRect();
  return {
    W, H,
    docOverflow: Math.max(0, document.documentElement.scrollWidth - W),
    vOverflow: Math.max(0, document.documentElement.scrollHeight - H),
    input: box(document.getElementById('input')),
    send: box(document.getElementById('sendBtn')),
    file: box(document.getElementById('fileBtn')),
    skill: box(document.getElementById('skillBtn')),
    menu: box(document.getElementById('menuBtn')),
    sideClose: box(document.getElementById('sideClose')),
    sideOpen: side.classList.contains('on'),
    sideVisible: sideBox.left > -1 && sideBox.width > 40,
    composer: box(document.getElementById('box')),
    cards: [...document.querySelectorAll('#welcome .qcard')].map(c => box(c)),
    hero: box(document.querySelector('#welcome .hero')),
    top: box(document.getElementById('top')),
    panel: box(document.getElementById('skillPanel')),
    panelShown: document.getElementById('skillPanel').classList.contains('show'),
    helpShown: document.getElementById('helpSheet').classList.contains('show'),
    inputFont: parseFloat(getComputedStyle(document.getElementById('input')).fontSize),
    appH: parseInt(getComputedStyle(document.body).height, 10),
    skRows: document.querySelectorAll('#skillPanel .sk-row[data-id]').length,
  };
}"""


def run(a):
    profiles = PROFILES if not a.profiles else [
        (int(p.split('x')[0]), int(p.split('x')[1]), '自定义') for p in a.profiles.split(',')]
    os.makedirs(OUT, exist_ok=True)
    fails, report = [], {}

    def bad(tag, why, extra=None):
        fails.append({'at': tag, 'why': why, 'extra': extra})

    with sync_playwright() as p:
        b = p.chromium.launch(executable_path='/usr/bin/chromium',
                              args=['--no-sandbox', '--disable-dev-shm-usage'])
        for w, h, label in profiles:
            tag = f'{w}x{h}'
            ctx = b.new_context(viewport={'width': w, 'height': h})
            pg = ctx.new_page()
            errors = []
            pg.on('console', lambda m: errors.append(m.text[:160]) if m.type == 'error' else None)
            pg.on('pageerror', lambda e: errors.append('PAGEERROR ' + str(e)[:150]))
            pg.goto(URL, wait_until='domcontentloaded', timeout=90000)
            pg.wait_for_timeout(1800)
            pg.screenshot(path=f'{OUT}/{tag}_office.png')
            m = pg.evaluate(MEASURE)
            report[tag] = {'label': label, 'measure': m}

            # 1) 溢出与关键件
            if m['docOverflow'] > 1:
                bad(tag, f'页面横向溢出 {m["docOverflow"]}px')
            if m['vOverflow'] > 1:
                bad(tag, f'页面纵向溢出 {m["vOverflow"]}px（应为内部滚动）')
            for nm, key in (('输入框', 'input'), ('发送键', 'send'), ('附件', 'file'), ('技能按钮', 'skill')):
                bx = m[key]
                if not bx or not bx['shown'] or not bx.get('w'):
                    bad(tag, f'{nm}不可见', bx)
                elif not (m['W'] >= bx['left'] >= -1 and bx['right'] <= m['W'] + 1):
                    bad(tag, f'{nm}横向越界', bx)
                elif bx['w'] < 24 or bx['h'] < 24:
                    bad(tag, f'{nm}太小 {bx["w"]}x{bx["h"]}', bx)
            cb = m['composer']
            if not cb or cb['bottom'] > h + 1 or cb['top'] < 0:
                bad(tag, '输入卡不在屏内', cb)
            if w <= 900 and m['inputFont'] < 16:
                bad(tag, f'输入框字号 {m["inputFont"]}px（<16px，iOS 会放大整页）')
            if abs(m['appH'] - h) > 2:
                bad(tag, f'页面高度 {m["appH"]} != 视口 {h}（键盘/地址栏会飘）')
            if m['cards']:
                for i, c in enumerate(m['cards']):
                    if not c or c['right'] > w + 1 or c['left'] < -1:
                        bad(tag, f'快捷卡 #{i+1} 越界', c)
                if len(m['cards']) != 6:
                    bad(tag, f'快捷卡只有 {len(m["cards"])} 张（应为 6）')

            # 2) 手机/平板：侧栏抽屉
            if w <= 900:
                if not m['menu'] or not m['menu']['shown'] or m['menu']['w'] < 24:
                    bad(tag, '菜单键不可见', m['menu'])
                if m['sideVisible']:
                    bad(tag, '侧栏默认没收起', {'left': m['sideOpen']})
                try:
                    pg.click('#menuBtn', timeout=3000)
                    pg.wait_for_timeout(400)
                    m2 = pg.evaluate(MEASURE)
                    if not m2['sideVisible']:
                        bad(tag, '点菜单后侧栏没出来')
                    pg.screenshot(path=f'{OUT}/{tag}_office_side.png')
                    pg.click('#sideClose', timeout=3000)
                    pg.wait_for_timeout(400)
                    if pg.evaluate(MEASURE)['sideVisible']:
                        bad(tag, '关闭键关不掉侧栏')
                    # 蒙层也要能关
                    pg.click('#menuBtn', timeout=3000)
                    pg.wait_for_timeout(400)
                    pg.mouse.click(w - 16, min(h // 2, 300))
                    pg.wait_for_timeout(400)
                    if pg.evaluate(MEASURE)['sideVisible']:
                        bad(tag, '点蒙层关不掉侧栏')
                except Exception as e:
                    bad(tag, '抽屉交互失败', str(e)[:120])

            # 3) 技能面板（选技能 + 页内导入说明）
            try:
                pg.click('#skillBtn', timeout=3000)
                pg.wait_for_timeout(500)
                pm = pg.evaluate(MEASURE)
                panel = pm['panel']
                pg.screenshot(path=f'{OUT}/{tag}_office_skill.png')
                if not pm['panelShown'] or not panel or panel['w'] < 100:
                    bad(tag, '技能面板没弹出', panel)
                else:
                    if panel['left'] < -1 or panel['right'] > w + 1:
                        bad(tag, '技能面板横向越界', panel)
                    if panel['top'] < -1 or panel['bottom'] > h + 1:
                        bad(tag, '技能面板纵向越界', panel)
                if pm['skRows'] < 2:
                    bad(tag, f'技能面板只有 {pm["skRows"]} 项可选')
                # 每个技能行要够高，手机上才点得准
                small = pg.evaluate(
                    "()=>[...document.querySelectorAll('#skillPanel .sk-row')]"
                    ".map(e=>Math.round(e.getBoundingClientRect().height)).filter(h=>h<40)")
                if small:
                    bad(tag, f'技能行太矮 {small[:3]}')
                # 导入说明：页内弹出，不再跳走；里面要有「去技能库」的入口
                pg.click('#skillPanel [data-act="help"]', timeout=3000)
                pg.wait_for_timeout(400)
                hm = pg.evaluate(MEASURE)
                pg.screenshot(path=f'{OUT}/{tag}_office_help.png')
                if not hm['helpShown']:
                    bad(tag, '导入说明没弹出')
                items = pg.evaluate("()=>document.querySelectorAll('#helpSheet .help-item').length")
                if items < 3:
                    bad(tag, f'导入说明只有 {items} 种方式（应为 3）')
                href = pg.evaluate(
                    "()=>{const a=document.querySelector('#helpSheet a[data-path]');"
                    "return a?a.getAttribute('href'):''}")
                if 'page=settings' not in (href or ''):
                    bad(tag, '导入说明缺「去技能库」入口', href)
                pg.mouse.click(w - 8, 26)   # 点浮层外的空白处
                pg.wait_for_timeout(350)
                after = pg.evaluate(MEASURE)
                if after['helpShown'] or after['panelShown']:
                    bad(tag, '点蒙层关不掉浮层')
            except Exception as e:
                bad(tag, '技能面板打不开', str(e)[:120])

            # 4) 快捷卡填词
            try:
                if pg.locator('#welcome .qcard').count():
                    pg.locator('#welcome .qcard').first.click()
                    pg.wait_for_timeout(250)
                    v = pg.input_value('#input')
                    if not v.strip():
                        bad(tag, '点快捷卡没把话填进输入框')
                    pg.fill('#input', '')
            except Exception as e:
                bad(tag, '快捷卡点击失败', str(e)[:120])

            report[tag]['consoleErrors'] = errors
            if errors:
                bad(tag, f'{len(errors)} 条 console 报错', errors[:3])
            pg.close()
            ctx.close()

    with open(os.path.join(OUT, 'office_audit.json'), 'w') as f:
        json.dump({'profiles': [f'{w}x{h}' for w, h, _ in profiles],
                   'fails': fails, 'report': report}, f, ensure_ascii=False, indent=1)
    print(f'\n== FAIL: {len(fails)} ==')
    for x in fails[:40]:
        print(f'  {x["at"]:<10} {x["why"]}  {str(x["extra"])[:160]}')
    return 1 if fails else 0


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--profiles', default='')
    sys.exit(run(ap.parse_args()))
