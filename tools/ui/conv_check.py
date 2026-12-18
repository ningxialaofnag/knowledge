#!/usr/bin/env python3
"""P4-T4 对话记录断言：浅色列表 + 正文、月份分组、长消息内部滚动。

用法:
    ./venv/bin/python tools/ui/conv_check.py
前置: 知识中枢在 127.0.0.1:8765 上跑着（改完先提交再 ./restart_app.sh）。
只管呈现：来源筛选、日期切换、消息内容与同步入口保留；接口未改字段。
"""
from __future__ import annotations

import json
import os
import re
import urllib.request

from playwright.sync_api import sync_playwright

BASE = os.environ.get('KB_WEB_BASE', 'http://127.0.0.1:8765')
FAILS: list[str] = []


def check(name: str, ok: bool, detail: str = '') -> None:
    print(('  ok   ' if ok else '  FAIL ') + name + ('' if ok else f'  {detail}'))
    if not ok:
        FAILS.append(name)


def _chromium() -> str:
    cands = [
        os.environ.get('KB_CHROMIUM'),
        '/usr/bin/chromium',
        '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
    ]
    return next((c for c in cands if c and os.path.exists(c)), '/usr/bin/chromium')


def api_json(path: str) -> dict:
    with urllib.request.urlopen(BASE + path, timeout=90) as r:
        return json.load(r)


def is_light(color: str) -> bool:
    m = re.findall(r'\d+', str(color or ''))
    if len(m) < 3:
        return False
    r, g, b = (int(x) for x in m[:3])
    return 0.299 * r + 0.587 * g + 0.114 * b > 200


def open_conv(pg) -> None:
    pg.goto(BASE + '/?page=conv', wait_until='domcontentloaded', timeout=90000)
    pg.wait_for_selector('#convDayList .conv-day', timeout=45000)
    pg.wait_for_selector('#convThread .conv-msg', timeout=45000)
    pg.wait_for_timeout(900)


def metrics(pg) -> dict:
    return pg.evaluate("""() => {
      const q = s => document.querySelector(s);
      const cs = e => getComputedStyle(e);
      const box = s => {
        const e = q(s);
        if (!e) return null;
        const b = e.getBoundingClientRect();
        return {w: Math.round(b.width), h: Math.round(b.height),
                l: Math.round(b.left), r: Math.round(b.right),
                t: Math.round(b.top), b: Math.round(b.bottom),
                top: Math.round(b.top), bottom: Math.round(b.bottom)};
      };
      const tabs = [...document.querySelectorAll('#convTabs .conv-tab')].map(e => {
        const b = e.getBoundingClientRect();
        return {src: e.dataset.src, active: e.classList.contains('active'),
                count: (e.querySelector('.n') || {}).textContent || '',
                text: e.textContent.replace(/\\s+/g, ' ').trim(),
                h: Math.round(b.height), t: Math.round(b.top)};
      });
      const longs = [...document.querySelectorAll('#convThread .cm-body.conv-long')].map(e => {
        const hint = e.parentElement.querySelector('.conv-scroll-hint');
        const c = cs(e);
        return {sh: e.scrollHeight, ch: e.clientHeight, ov: c.overflowY,
                maxh: c.maxHeight, tab: e.getAttribute('tabindex'),
                hintHidden: hint ? hint.hidden : null,
                hintText: hint ? hint.textContent.trim() : ''};
      });
      const days = [...document.querySelectorAll('#convDayList .conv-day')];
      return {
        pageBg: cs(document.body).backgroundColor,
        contentBg: cs(q('.content')).backgroundColor,
        docOverflow: document.documentElement.scrollWidth - innerWidth,
        contentScrollH: q('.content').scrollHeight,
        hero: box('.conv-hero'), toolbar: box('.conv-toolbar'),
        tabsBox: box('.conv-tabs'), layout: box('.conv-layout'),
        daysBox: box('.conv-days'), dayList: box('.conv-day-list'),
        reader: box('.conv-reader'), msgs: box('.conv-msgs'), thread: box('.conv-thread'),
        readerHd: box('.conv-reader-hd'), total: box('.conv-total'),
        heroCopy: q('.conv-hero-copy') ? cs(q('.conv-hero-copy')).display : 'none',
        heroStats: q('.conv-hero-stats') ? cs(q('.conv-hero-stats')).display : 'none',
        syncBtn: box('#convSyncBtn'),
        months: [...document.querySelectorAll('#convDayList .conv-month')].map(e => e.getAttribute('aria-label')),
        monthHdPos: q('.conv-month-hd') ? cs(q('.conv-month-hd')).position : '',
        days: days.map(e => ({day: e.dataset.day, n: (e.querySelector('.n') || {}).textContent || '',
                              h: Math.round(e.getBoundingClientRect().height)})),
        activeDay: q('.conv-day.active') ? q('.conv-day.active').dataset.day : '',
        dayEmpty: !!q('#convDayList .conv-empty'),
        threadEmpty: !!q('#convThread .conv-empty'),
        title: (q('#convTitle') || {}).textContent || '',
        meta: (q('#convMeta') || {}).textContent || '',
        totalText: (q('#convTotal') || {}).textContent || '',
        monthCount: document.querySelectorAll('#convDayList .conv-month').length,
        monthRows: document.querySelectorAll('#convDayList .conv-day').length,
        tabRows: tabs.map(x => x.t).length ? Math.max(...tabs.map(x => x.t)) - Math.min(...tabs.map(x => x.t)) : 0,
        tabs,
        dayListScrollable: q('.conv-day-list') ? q('.conv-day-list').scrollHeight > q('.conv-day-list').clientHeight + 2 : false,
        msgsScrollable: q('.conv-msgs') ? q('.conv-msgs').scrollHeight > q('.conv-msgs').clientHeight + 2 : false,
        msgsOverflowY: q('.conv-msgs') ? cs(q('.conv-msgs')).overflowY : '',
        msgsMaxH: q('.conv-msgs') ? cs(q('.conv-msgs')).maxHeight : '',
        msgsH: q('.conv-msgs') ? Math.round(q('.conv-msgs').getBoundingClientRect().height) : 0,
        msgCount: document.querySelectorAll('#convThread .conv-msg').length,
        longCount: longs.length,
        longs,
        hintsVisible: [...document.querySelectorAll('#convThread .conv-scroll-hint')].filter(e => !e.hidden).length,
        userBodyBg: q('.conv-msg.user .cm-body') ? cs(q('.conv-msg.user .cm-body')).backgroundColor : '',
        assistantBodyBg: q('.conv-msg.assistant .cm-body') ? cs(q('.conv-msg.assistant .cm-body')).backgroundColor : '',
        srcText: [...document.querySelectorAll('#convThread .conv-src')].slice(0, 3).map(e => e.textContent.trim()),
        bodyTextColor: q('.conv-msg .cm-body') ? cs(q('.conv-msg .cm-body')).color : '',
        bodyFont: q('.conv-msg .cm-body') ? cs(q('.conv-msg .cm-body')).fontSize : '',
        heroTitles: [...document.querySelectorAll('.conv-hero h2')].map(e => e.textContent.trim()),
      };
    }""")


def main() -> int:
    listing = api_json('/api/conversations')
    all_total = int(listing.get('total') or 0)
    days = listing.get('days') or []
    sources = listing.get('sources') or []
    first_day = days[0]['day'] if days else ''
    first_detail = api_json('/api/conversations/' + first_day) if first_day else {'messages': [], 'count': 0}
    expected_month_count = len({x['day'][:7] for x in days})
    expected_months = []
    for x in days:
        ym = x['day'][:7]
        if ym not in expected_months:
            expected_months.append(ym)
    active_sources = sum(1 for x in sources if int(x.get('count') or 0) > 0)
    doubao = api_json('/api/conversations?source=doubao')
    zero_src = next((x for x in sources if int(x.get('count') or 0) == 0), None)

    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=_chromium(), args=['--no-sandbox'])

        # ---------- 1440：桌面主体 ----------
        ctx = browser.new_context(viewport={'width': 1440, 'height': 900})
        pg = ctx.new_page()
        errs: list[str] = []
        pg.on('console', lambda m: errs.append(m.text[:160]) if m.type == 'error' else None)
        pg.on('pageerror', lambda e: errs.append('PAGEERROR ' + str(e)[:160]))
        open_conv(pg)
        m = metrics(pg)
        check('1440 页面底为浅色', is_light(m['pageBg']), f"{m['pageBg']} / {m['contentBg']}")
        check('1440 归档摘要保留标题', m['heroTitles'] == ['历史对话'], str(m['heroTitles']))
        check('1440 摘要头与来源条在正文上方',
              m['hero']['b'] < m['toolbar']['t'] + 2 and m['toolbar']['b'] < m['layout']['t'] + 2)
        check('1440 归档数字与接口一致',
              pg.locator('#convHeroTotal').inner_text() == f'{all_total:,}'
              and pg.locator('#convHeroDays').inner_text() == f'{len(days):,}'
              and pg.locator('#convHeroSources').inner_text() == str(active_sources)
              and pg.locator('#convHeroLatest').inner_text() == first_day,
              f"{pg.locator('#convHeroTotal').inner_text()} / {pg.locator('#convHeroDays').inner_text()}"
              f" / {pg.locator('#convHeroSources').inner_text()} / {pg.locator('#convHeroLatest').inner_text()}")
        check('1440 来源标签保留（全部 + 4 来源）',
              len(m['tabs']) == len(sources) + 1
              and [x['src'] for x in m['tabs']] == [''] + [x['key'] for x in sources]
              and m['tabs'][0]['active'],
              str([(x['src'], x['text']) for x in m['tabs']]))
        check('1440 全部来源计数与接口一致',
              m['tabs'][0]['count'].replace(',', '') == str(all_total),
              f"{m['tabs'][0]['count']} vs {all_total}")
        check('1440 日期按月份分组（标题与行数）',
              m['monthCount'] == expected_month_count and m['monthRows'] == len(days)
              and len(m['months']) == expected_month_count and m['months'][0] == '2026年12月'
              and m['monthHdPos'] == 'sticky',
              f"{m['monthCount']} / {len(days)} / {m['months'][:3]} / {m['monthHdPos']}")
        check('1440 日期列表可独立滚动', m['dayListScrollable'], str(m['dayList']))
        check('1440 默认选中最新日期', m['activeDay'] == first_day and m['title'] == '对话 ' + first_day,
              f"{m['activeDay']} / {m['title']}")
        check('1440 正文条数与接口一致',
              m['msgCount'] == int(first_detail.get('count') or 0) and str(int(first_detail.get('count') or 0)) in m['meta'].replace(',', ''),
              f"{m['msgCount']} / {first_detail.get('count')} / {m['meta']}")
        check('1440 正文两栏：左目录 268、右阅读栏',
              abs(m['daysBox']['w'] - 268) <= 2 and m['reader']['l'] > m['daysBox']['r'] - 2,
              f"{m['daysBox']} / {m['reader']}")
        check('1440 阅读栏限宽 760', abs(m['thread']['w'] - 760) <= 3, str(m['thread']))
        check('1440 阅读区在视口内且消息区独立滚动',
              m['layout']['bottom'] <= 902 and m['msgsOverflowY'] == 'auto' and m['msgsScrollable'],
              f"bottom={m['layout']['bottom']} ov={m['msgsOverflowY']} scroll={m['msgsScrollable']}")
        check('1440 消息气泡为浅色、墨色字',
              is_light(m['userBodyBg']) and is_light(m['assistantBodyBg']) and not is_light(m['bodyTextColor']),
              f"{m['userBodyBg']} / {m['assistantBodyBg']} / {m['bodyTextColor']}")
        check('1440 来源标签仍在每条消息上', m['srcText'] and all(m['srcText']), str(m['srcText']))
        check('1440 长消息在消息框内滚动并带提示',
              m['longCount'] > 0 and all(
                  x['ov'] == 'auto' and x['sh'] > x['ch'] + 2 and x['tab'] == '0'
                  and x['hintHidden'] is False and x['hintText']
                  for x in m['longs']),
              str(m['longs'][:3]))
        check('1440 控制台无报错', not errs, str(errs[:3]))

        # 切换日期
        if len(days) > 1:
            second = days[1]['day']
            pg.locator(f'#convDayList .conv-day[data-day="{second}"]').click()
            pg.wait_for_function(
                f"() => document.querySelector('#convTitle')?.textContent === '对话 {second}'",
                timeout=30000,
            )
            pg.wait_for_timeout(500)
            mm = metrics(pg)
            sec = api_json('/api/conversations/' + second)
            check('1440 点日期后标题、active 与消息条数更新',
                  mm['activeDay'] == second and mm['msgCount'] == int(sec.get('count') or 0),
                  f"{mm['activeDay']} / {mm['msgCount']} / {sec.get('count')}")
            check('1440 换日后仍保留长消息滚动',
                  mm['longCount'] > 0 and all(x['ov'] == 'auto' and x['sh'] > x['ch'] + 2 for x in mm['longs']),
                  str(mm['longs'][:2]))

        # 来源筛选
        pg.locator('#convTabs .conv-tab[data-src="doubao"]').click()
        pg.wait_for_function(
            "() => document.querySelector('#convTabs .conv-tab.active')?.dataset.src === 'doubao'"
            f" && document.querySelector('#convTotal')?.textContent === '{int(doubao.get('total') or 0):,} 条'",
            timeout=45000,
        )
        pg.wait_for_timeout(700)
        dm = metrics(pg)
        check('1440 来源筛选切换后总数与 active 更新',
              dm['totalText'] == f"{int(doubao.get('total') or 0):,} 条"
              and [x['src'] for x in dm['tabs'] if x['active']] == ['doubao'],
              f"{dm['totalText']} / {[(x['src'], x['active']) for x in dm['tabs']]}")
        check('1440 来源筛选后日期仍按月份分组',
              dm['monthCount'] > 0 and dm['monthRows'] == len(doubao.get('days') or []),
              f"{dm['monthCount']} / {dm['monthRows']} / {len(doubao.get('days') or [])}")
        check('1440 来源筛选后仍能读正文', dm['msgCount'] > 0 and is_light(dm['assistantBodyBg']),
              str(dm['msgCount']))

        if zero_src:
            pg.locator(f"#convTabs .conv-tab[data-src=\"{zero_src['key']}\"]").click()
            pg.wait_for_function(
                "() => document.querySelectorAll('#convDayList .conv-day').length === 0"
                " && !!document.querySelector('#convDayList .conv-empty')",
                timeout=45000,
            )
            pg.wait_for_timeout(500)
            zm = metrics(pg)
            check('1440 零归档来源给出空状态，不残留旧日期/正文',
                  zm['dayEmpty'] and zm['threadEmpty'] and zm['totalText'] == '0 条'
                  and zm['activeDay'] == '' and zm['title'] == '对话详情',
                  f"{zm['totalText']} / {zm['title']} / {zm['activeDay']}")
        else:
            print('  skip 当前没有 0 条归档的来源')

        pg.locator('#convTabs .conv-tab[data-src=""]').click()
        pg.wait_for_function(
            "() => document.querySelector('#convTabs .conv-tab.active')?.dataset.src === ''"
            f" && document.querySelector('#convTotal')?.textContent === '{all_total:,} 条'",
            timeout=45000,
        )
        pg.wait_for_timeout(500)
        check('1440 筛选返回全部后恢复日期列表',
              pg.locator('#convDayList .conv-day').count() == len(days)
              and pg.locator('#convThread .conv-msg').count() > 0, '')
        ctx.close()

        # ---------- 1024 ----------
        ctx = browser.new_context(viewport={'width': 1024, 'height': 768})
        pg = ctx.new_page()
        errs = []
        pg.on('console', lambda m: errs.append(m.text[:160]) if m.type == 'error' else None)
        pg.on('pageerror', lambda e: errs.append('PAGEERROR ' + str(e)[:160]))
        open_conv(pg)
        m = metrics(pg)
        check('1024 无横向溢出', m['docOverflow'] <= 0, str(m['docOverflow']))
        check('1024 摘要头单行、来源条不换行',
              m['hero']['h'] <= 160 and m['tabRows'] <= 4, f"hero={m['hero']} rows={m['tabRows']}")
        check('1024 两栏正文与视口内高度',
              m['reader']['l'] > m['daysBox']['r'] - 2 and m['layout']['bottom'] <= 770
              and m['msgsScrollable'],
              f"layout={m['layout']} reader={m['reader']}")
        check('1024 控制台无报错', not errs, str(errs[:3]))
        ctx.close()

        # ---------- 768：平板竖屏 ----------
        ctx = browser.new_context(viewport={'width': 768, 'height': 1024})
        pg = ctx.new_page()
        errs = []
        pg.on('console', lambda m: errs.append(m.text[:160]) if m.type == 'error' else None)
        pg.on('pageerror', lambda e: errs.append('PAGEERROR ' + str(e)[:160]))
        open_conv(pg)
        m = metrics(pg)
        check('768 无横向溢出', m['docOverflow'] <= 0, str(m['docOverflow']))
        check('768 摘要头仍为单行', m['hero']['h'] <= 160, str(m['hero']))
        check('768 目录与正文上下排列',
              m['reader']['t'] >= m['daysBox']['b'] - 2 and m['daysBox']['h'] <= 212,
              f"{m['daysBox']} / {m['reader']}")
        check('768 控制台无报错', not errs, str(errs[:3]))
        ctx.close()

        # ---------- 390：手机 ----------
        ctx = browser.new_context(viewport={'width': 390, 'height': 844})
        pg = ctx.new_page()
        errs = []
        pg.on('console', lambda m: errs.append(m.text[:160]) if m.type == 'error' else None)
        pg.on('pageerror', lambda e: errs.append('PAGEERROR ' + str(e)[:160]))
        open_conv(pg)
        m = metrics(pg)
        check('390 无横向溢出', m['docOverflow'] <= 0, str(m['docOverflow']))
        check('390 摘要头收成同步栏，把首屏留给日期和正文',
              m['hero']['h'] <= 80 and m['heroCopy'] == 'none' and m['heroStats'] == 'none',
              f"{m['hero']} copy={m['heroCopy']} stats={m['heroStats']}")
        check('390 来源胶囊单行且触控高 44',
              m['tabsBox']['h'] <= 56 and m['tabRows'] <= 4
              and all(x['h'] >= 44 for x in m['tabs']),
              f"{m['tabsBox']} rows={m['tabRows']} h={[x['h'] for x in m['tabs']]}")
        check('390 来源条与总数不重叠',
              m['tabsBox']['r'] <= m['total']['l'] + 1, f"{m['tabsBox']} / {m['total']}")
        check('390 日期行触控高 44',
              m['days'] and all(x['h'] >= 44 for x in m['days']),
              str([x['h'] for x in m['days'][:5]]))
        check('390 目录与正文上下排列',
              m['reader']['t'] >= m['daysBox']['b'] - 2 and m['daysBox']['h'] <= 212,
              f"{m['daysBox']} / {m['reader']}")
        check('390 整页不再被长内容撑高', m['contentScrollH'] < 2000,
              str(m['contentScrollH']))
        check('390 正文区上限与内部滚动',
              m['msgsOverflowY'] == 'auto' and m['msgsH'] <= 526
              and m['msgsScrollable'] and abs(m['msgsH'] - 523) <= 4,
              f"{m['msgs']} / {m['msgsMaxH']} / {m['msgsScrollable']}")
        check('390 长消息自身也在框内滚动，有提示',
              m['longCount'] > 0 and all(
                  x['ov'] == 'auto' and x['sh'] > x['ch'] + 2 and x['tab'] == '0'
                  and x['hintHidden'] is False
                  for x in m['longs']),
              str(m['longs'][:3]))
        check('390 消息气泡不越界', m['msgCount'] > 0 and m['thread']['r'] <= m['msgs']['r'],
              f"{m['thread']} / {m['msgs']}")
        check('390 同步按钮触控高 44', m['syncBtn']['h'] >= 44, str(m['syncBtn']))
        check('390 控制台无报错', not errs, str(errs[:3]))
        ctx.close()

        # ---------- 320：极限宽度 ----------
        ctx = browser.new_context(viewport={'width': 320, 'height': 700})
        pg = ctx.new_page()
        errs = []
        pg.on('console', lambda m: errs.append(m.text[:160]) if m.type == 'error' else None)
        pg.on('pageerror', lambda e: errs.append('PAGEERROR ' + str(e)[:160]))
        open_conv(pg)
        m = metrics(pg)
        check('320 无横向溢出', m['docOverflow'] <= 0, str(m['docOverflow']))
        check('320 来源胶囊仍单行，总数不压住标签',
              m['tabRows'] <= 4 and m['tabsBox']['r'] <= m['total']['l'] + 1,
              f"{m['tabsBox']} / {m['total']} rows={m['tabRows']}")
        check('320 阅读栏标题不溢出',
              m['readerHd']['w'] <= m['reader']['w'] and m['readerHd']['h'] <= 90,
              f"{m['readerHd']} / {m['reader']}")
        check('320 日期行与来源胶囊可点', 
              all(x['h'] >= 44 for x in m['tabs']) and m['days']
              and all(x['h'] >= 44 for x in m['days']),
              f"{[x['h'] for x in m['tabs']]} / {[x['h'] for x in m['days'][:3]]}")
        check('320 控制台无报错', not errs, str(errs[:3]))
        ctx.close()

        browser.close()

    print()
    print('== CONV: ' + ('OK ==' if not FAILS else f'FAIL ({len(FAILS)}) =='))
    return 0 if not FAILS else 1


if __name__ == '__main__':
    raise SystemExit(main())
