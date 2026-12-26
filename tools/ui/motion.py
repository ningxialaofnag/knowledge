#!/usr/bin/env python3
"""量「星云首页到底动不动」（只读）。

为什么要有这个工具：用户 2026-12-11 说「组成了以后它应该动起来，不是停在那儿」。
以前只靠静态截图验界面，静止的改动和活的改动在截图上一模一样 —— 必须有一条能报数字的门槛。

量三件事：
  1) 帧率 —— 页面自己数 requestAnimationFrame，够不够 60/30
  2) 动感 —— 隔一段时间连拍画布，算「有多少像素真的变了」（>8 灰度差才算变）
  3) 谁在拖帧 —— 把尘埃层临时摘掉再量一次帧率，对比就知道瓶颈

用法:
  venv/bin/python tools/ui/motion.py                 # 1440x900 + 390x844 各量一遍
  venv/bin/python tools/ui/motion.py --profiles 390x844
  末行打印 `== 动感: <数字> ==`，数字是每秒变化的像素占比（越大越活）
"""
import base64
import io
import json
import os
import sys
import argparse

import numpy as np
from PIL import Image
from playwright.sync_api import sync_playwright

BASE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(BASE, 'docs/shots/motion')
URL = 'http://127.0.0.1:8765/'
CHROME = os.environ.get('KB_CHROME', '/usr/bin/chromium')
ARGS = ['--no-sandbox', '--disable-dev-shm-usage', '--use-gl=swiftshader', '--enable-unsafe-swiftshader']

PROFILES = ['1440x900', '390x844']
FPS_JS = ("(ms)=>new Promise(res=>{let n=0,t0=0;function f(t){if(!t0)t0=t;n++;"
          "if(t-t0>ms)res(+(n/((t-t0)/1000)).toFixed(1));else requestAnimationFrame(f)}requestAnimationFrame(f)})")


def grab(pg):
    """把主画布当前这一帧拿回来（PNG 字节）"""
    d = pg.evaluate("()=>document.getElementById('links').toDataURL('image/png')")
    return base64.b64decode(d.split(',', 1)[1])


def diff(a, b):
    """两张图之间「变了多少像素」：逐像素最大通道差 >8 算变，返回占比 % 和均值差"""
    ia = np.asarray(Image.open(io.BytesIO(a)).convert('RGB'), dtype=np.int16)
    ib = np.asarray(Image.open(io.BytesIO(b)).convert('RGB'), dtype=np.int16)
    if ia.shape != ib.shape:
        return 0.0, 0.0
    d = np.abs(ia - ib).max(axis=2)
    return round(float((d > 8).mean() * 100), 2), round(float(d.mean()), 2)


def scene_diff(a, b):
    """同上，但只算「画面上有东西的地方」（任一帧亮度 >20 的像素）。

    整屏算占比会把大片黑底摊薄：星系只占 1/3 画布，动得再厉害也就 10%。
    用户看的是「那朵云那片星尘在不在动」，所以分母取发光区域。
    """
    ia = np.asarray(Image.open(io.BytesIO(a)).convert('RGB'), dtype=np.int16)
    ib = np.asarray(Image.open(io.BytesIO(b)).convert('RGB'), dtype=np.int16)
    d = np.abs(ia - ib).max(axis=2)
    lit = np.maximum(ia.max(axis=2), ib.max(axis=2)) > 20
    if not lit.any():
        return 0.0
    return round(float((d[lit] > 8).mean() * 100), 2)


def run(w, h, tag):
    out = {'profile': '%dx%d' % (w, h)}
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=CHROME, args=ARGS)
        ctx = b.new_context(viewport={'width': w, 'height': h}, device_scale_factor=1)
        pg = ctx.new_page()
        errs = []
        pg.on('pageerror', lambda e: errs.append(str(e)[:200]))
        pg.goto(URL + 'nebula/nexus', wait_until='domcontentloaded', timeout=90000)
        pg.wait_for_function("()=>typeof S!=='undefined'&&S&&S.clouds&&S.clouds.length>0", timeout=90000)
        pg.wait_for_timeout(2500)                      # 等云精灵生成、尘埃铺好
        out['scene'] = pg.evaluate("()=>({clouds:S.clouds.length,dust:S.galDust?S.galDust.list.length:0,"
                                   "view:S.view,w:S.W,h:S.H})")
        out['fps'] = pg.evaluate(FPS_JS, 3000)
        # 连拍：间隔 .25s 抓 5 帧 —— 相邻两帧看出「抖」，隔 1s 看出「走」
        shots = []
        for i in range(5):
            if i:
                pg.wait_for_timeout(250)
            shots.append(grab(pg))
        pairs = [(i, i + 1) for i in range(4)]
        out['drift_025s'] = round(float(np.mean([diff(shots[i], shots[j])[0] for i, j in pairs])), 2)
        out['drift_1s'] = diff(shots[0], shots[4])[0]
        out['drift_scene'] = scene_diff(shots[0], shots[4])
        out['drift_scene_025s'] = round(float(np.mean([scene_diff(shots[i], shots[j])
                                                       for i, j in pairs])), 2)
        out['mean_1s'] = diff(shots[0], shots[4])[1]
        out['mask_1s'] = diff(shots[0], shots[4])[0]
        # 瓶颈：尘埃层摘掉再量帧率
        dusty = pg.evaluate(FPS_JS, 2000)
        pg.evaluate("()=>{window.__dust=S.galDust;S.galDust=null;}")
        pg.wait_for_timeout(200)
        clean = pg.evaluate(FPS_JS, 2000)
        pg.evaluate("()=>{S.galDust=window.__dust;}")
        out['fps_dust'] = dusty
        out['fps_nodust'] = clean
        out['errors'] = errs[:4]
        os.makedirs(OUT, exist_ok=True)
        Image.open(io.BytesIO(shots[0])).save(os.path.join(OUT, tag + '_t0.png'))
        Image.open(io.BytesIO(shots[4])).save(os.path.join(OUT, tag + '_t1.png'))
        # 差异图：变白的像素就是这一秒里动过的地方，一眼看出「哪儿活的、哪儿死的」
        ia = np.asarray(Image.open(io.BytesIO(shots[0])).convert('RGB'), dtype=np.int16)
        ib = np.asarray(Image.open(io.BytesIO(shots[4])).convert('RGB'), dtype=np.int16)
        dm = (np.abs(ia - ib).max(axis=2) > 8)
        Image.fromarray((dm * 255).astype(np.uint8)).save(os.path.join(OUT, tag + '_diff.png'))
        b.close()
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--profiles', default=','.join(PROFILES))
    a = ap.parse_args()
    res = []
    for pr in a.profiles.split(','):
        w, h = (int(x) for x in pr.strip().lower().split('x'))
        r = run(w, h, pr.strip())
        res.append(r)
        print(json.dumps(r, ensure_ascii=False))
    os.makedirs(OUT, exist_ok=True)
    json.dump(res, open(os.path.join(OUT, 'motion.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    worst = min(r['drift_1s'] for r in res)
    print('== 动感: %.2f%% / 秒（最差档）==' % worst)
    bad = [r for r in res if r['errors']]
    if bad:
        sys.exit('== 有报错 ==\n%s' % json.dumps(bad, ensure_ascii=False))


if __name__ == '__main__':
    main()
