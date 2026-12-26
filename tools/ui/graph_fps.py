#!/usr/bin/env python3
"""知识图谱页实测（只读）：帧率、首屏时间、悬停 / 点击 / 收起 / 图例 / 换布局是否都管用、有没有报错。

和 audit.py 的区别：audit 查「界面越界、能不能点」，本工具量「画得快不快、图谱页自己的交互通不通」。
走浏览器打开页面，不写任何数据。

用法:
  venv/bin/python tools/ui/graph_fps.py <宽> <高> <标签> [nogl|all]
      nogl = 假装设备没有 WebGL2，验证页面退回原来的画法（force-graph）并且照常能用
      all  = 手机上也不限节点数（默认手机只画 2000 个；有显卡可用时不限）
      标签只用来给截图起名；截图写到 shots/graph-fps/<标签>_*.png
  环境变量 KB_URL   要测的地址，默认 http://127.0.0.1:8765/（线上）
  环境变量 KB_SHOTS 截图目录，默认 <项目>/shots/graph-fps
  环境变量 KB_CHROME 浏览器程序，默认 /usr/bin/chromium

帧率是无头浏览器量的：本机无头浏览器只有软件渲染（SwiftShader），数字比真实显卡的设备低很多，
只能用来比「同一台机器、同一份数据、新旧两个版本」。
"""
import json
import os
import sys
import time

# 本目录里可能有和标准库 / 第三方库重名的模块，不让它排在搜索路径最前面
_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:] = [p for p in sys.path if os.path.abspath(p or os.getcwd()) != _HERE]

from playwright.sync_api import sync_playwright  # noqa: E402

BASE = os.environ.get('KB_URL', 'http://127.0.0.1:8765/')
ROOT = os.path.dirname(os.path.dirname(_HERE))
OUT = os.environ.get('KB_SHOTS', os.path.join(ROOT, 'shots', 'graph-fps'))
NOGPU = ['--no-sandbox', '--disable-dev-shm-usage', '--use-gl=swiftshader', '--enable-unsafe-swiftshader']
FPS_JS = ("(ms)=>new Promise(res=>{let n=0,t0=0;function f(t){if(!t0)t0=t;n++;"
          "if(t-t0>ms)res(+(n/((t-t0)/1000)).toFixed(1));else requestAnimationFrame(f)}requestAnimationFrame(f)})")
CENTER = "()=>{const r=document.getElementById('graphCanvas').getBoundingClientRect();return [r.left+r.width/2,r.top+r.height/2];}"
GL = "typeof GL2D!=='undefined'&&!!GL2D"


def main():
    if len(sys.argv) < 4:
        sys.exit(__doc__)
    W, H, TAG = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
    MODE = sys.argv[4] if len(sys.argv) > 4 else ''
    NOGL = MODE == 'nogl'
    os.makedirs(OUT, exist_ok=True)
    shot = lambda name: os.path.join(OUT, '%s_%s.png' % (TAG, name))  # noqa: E731

    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=os.environ.get('KB_CHROME', '/usr/bin/chromium'), args=NOGPU)
        ctx = b.new_context(viewport={'width': W, 'height': H}, device_scale_factor=1)
        if NOGL:
            ctx.add_init_script("(()=>{const o=HTMLCanvasElement.prototype.getContext;"
                                "HTMLCanvasElement.prototype.getContext=function(t,...a){return t==='webgl2'?null:o.call(this,t,...a);};})();")
        pg = ctx.new_page()
        pg.set_default_timeout(180000)
        errs, logs = [], []
        pg.on('pageerror', lambda e: errs.append('pageerror: ' + str(e)[:300]))
        pg.on('console', lambda m: logs.append(m.type + ': ' + m.text[:200]) if m.type == 'error' else None)
        out = {'url': BASE, 'viewport': '%dx%d' % (W, H), 'mode': MODE or 'gl',
               'load': open('/proc/loadavg', encoding='utf-8').read().split()[0] if os.path.exists('/proc/loadavg') else None}

        t = time.time()
        pg.goto(BASE, wait_until='domcontentloaded', timeout=60000)
        if MODE == 'all':
            pg.evaluate("()=>{GRAPH_SCALE=0;}")
        pg.evaluate("()=>{try{go('graph');}catch(e){}}")
        pg.wait_for_function("()=>typeof GG!=='undefined'&&GG&&GG.graphData().nodes.length>50"
                             "&&typeof GU!=='undefined'&&GU.gal.length>0&&GU.z0!==0.5", timeout=180000)
        out['ready_ms'] = int((time.time() - t) * 1000)
        pg.evaluate("()=>{GS.scaleLock=1;}")      # 关掉「吃力就退回 2000 个点」的保护：这一轮要量的是当前规模
        out['gl2d'] = pg.evaluate("()=>%s" % GL)
        out['graph'] = pg.evaluate("()=>({nodes:GG.graphData().nodes.length,links:(GG.graphData().links||[]).length,"
                                   "scale:GRAPH_SCALE,gals:GU.gal.map(g=>g.name+':'+g.n).join(' ')})")
        pg.wait_for_timeout(10000)                # 等开场飞完、自适应画质量完，再看页面自己选了哪一档
        out['lite'] = pg.evaluate("()=>GS.lite")
        out['gl'] = pg.evaluate("()=>GG.stats?GG.stats():null")     # 旧画法没有这个接口，记 null

        def still():
            pg.evaluate("()=>{GU.cam.on=false;GU.idleT=performance.now()+1e9;}")   # 量的时候不让自动镜头自己飞走

        def zoom(notches):
            if notches == 0:                      # 回到「适配全图」再量（开场飞完几秒后自动镜头就接上了）
                pg.evaluate("()=>{GU.cam.on=false;GU.fly=null;guFit(false);GU.idleT=performance.now()+1e9;}")
                pg.wait_for_timeout(2500)
                still()
                return
            c = pg.evaluate(CENTER)
            pg.mouse.move(c[0], c[1])
            for _ in range(notches):
                pg.mouse.wheel(0, -240)
                pg.wait_for_timeout(120)
            pg.mouse.move(4, H - 4)
            pg.wait_for_timeout(2200)
            still()

        def snap(name):
            d = pg.evaluate("()=>({zr:+(GG.zoom()/GU.z0).toFixed(2),labels:GG.graphData().nodes.filter(n=>n.__lab).length})")
            d['fps'] = pg.evaluate(FPS_JS, 4000)
            if out['gl2d']:
                d['adapt'] = pg.evaluate("()=>GG.stats().adapt")
            pg.screenshot(path=shot(name))
            return d

        zoom(0); out['far'] = snap('00_far')
        zoom(2); out['near'] = snap('01_near')
        zoom(2); out['deep'] = snap('02_deep')

        # 自动巡航（没人操作，镜头自己在宇宙里飞）：用户日常看到的就是这个状态
        pg.evaluate("()=>{guFit(false);GU.cam.on=false;GU.idleT=performance.now()-1e9;}")
        cr = []
        for _ in range(6):
            pg.wait_for_timeout(1500)
            d = pg.evaluate("()=>({zr:+(GG.zoom()/GU.z0).toFixed(2),phase:GU.cam.on?GU.cam.phase:'off'})")
            d['fps'] = pg.evaluate(FPS_JS, 2500)
            cr.append(d)
        out['cruise'] = cr
        still()

        # 悬停、点击：先把指针放上去（盘在转，指着的点会几乎停下来），再按它此刻的位置点下去
        pos = None
        zoom(0)
        for _ in range(4):                      # 一档一档推近，直到画面里有出了名字的点（旧画法要推得深一些才有）
            zoom(2)
            pos = pg.evaluate("()=>{const el=document.getElementById('graphCanvas'),r=el.getBoundingClientRect();let best=null,bd=1e9;"
                          "const ns=GG.graphData().nodes,take=(ok)=>{for(const n of ns){if(!ok(n))continue;"
                          "const d=Math.hypot(n.__sx-r.width/2,n.__sy-r.height/2);if(d<bd){bd=d;best=n;}}};"
                          "take(n=>n.__lab);if(!best)take(n=>n.__sx!=null&&n.__a>=0.6&&n.__sx>=20&&n.__sy>=70&&n.__sx<=r.width-20&&n.__sy<=r.height-70);"
                                                    "return best?[r.left+best.__sx,r.top+best.__sy,String(best.label).slice(0,40)]:null;}")
            if pos:
                break
        out['hover'] = {'found': bool(pos), 'nearest_labelled': pos[2] if pos else None}
        if pos:
            pg.mouse.move(pos[0], pos[1], steps=6)
            pg.wait_for_timeout(600)
            out['hover'].update(pg.evaluate("()=>({hov:!!GU.hover,label:GU.hover?String(GU.hover.label).slice(0,40):null,"
                                            "tip:document.getElementById('gtip').classList.contains('show')})"))
            pg.screenshot(path=shot('03_hover'))
            pos = pg.evaluate("()=>{const r=document.getElementById('graphCanvas').getBoundingClientRect();"
                              "return GU.hover&&GU.hover.__sx!=null?[r.left+GU.hover.__sx,r.top+GU.hover.__sy]:null;}") or pos
            pg.mouse.click(pos[0], pos[1])
            pg.wait_for_timeout(1500)
            out['click'] = pg.evaluate("()=>({detail:document.getElementById('gDetail').classList.contains('show'),"
                                       "title:(document.getElementById('gdTitle').textContent||'').slice(0,40),focus:!!GF.focus,"
                                       "hovered:GU.hover?String(GU.hover.label).slice(0,40):null})")
            pg.screenshot(path=shot('04_focus'))

            # 收起：点一块真正的空白（最上面就是画布、26 像素内没有亮点）。
            # 手机上关联面板是盖住整块画布的一层，没有空白处可点，改点面板自己的关闭按钮
            blank = pg.evaluate("()=>{const el=document.getElementById('graphCanvas'),r=el.getBoundingClientRect(),ns=GG.graphData().nodes,"
                                "ggl=document.querySelector('#graphCanvas canvas.ggl-scene');"
                                "for(let ring=40;ring<600;ring+=18){for(let a=0;a<6.28;a+=0.5){"
                                "const x=r.width/2+Math.cos(a)*ring,y=r.height/2+Math.sin(a)*ring;"
                                "if(x<20||y<70||x>r.width-20||y>r.height-70)continue;"
                                "const tp=document.elementFromPoint(r.left+x,r.top+y);"
                                "const ok=tp&&(ggl?tp.classList.contains('ggl-scene'):(tp.tagName==='CANVAS'&&tp.closest('.force-graph-container')));"
                                "if(!ok)continue;let free=true;"
                                "for(const n of ns){if(n.__sx!=null&&n.__a>0.15&&Math.hypot(n.__sx-x,n.__sy-y)<26){free=false;break;}}"
                                "if(free)return [r.left+x,r.top+y];}}return null;}")
            if blank:
                pg.mouse.move(blank[0], blank[1], steps=4)
                pg.wait_for_timeout(300)
                pg.mouse.click(blank[0], blank[1])
                pg.wait_for_timeout(700)
                how = '点空白处'
            else:
                how = None
            out['close'] = pg.evaluate("()=>({detail:document.getElementById('gDetail').classList.contains('show'),focus:!!GF.focus,"
                                       "selOn:(%s)?GG.selOn:null})" % GL)
            if out['close']['detail'] or not how:      # 还开着（或者根本没点到画布）：点面板上的关闭按钮
                pg.click('#gDetail .gd-close')
                pg.wait_for_timeout(700)
                out['close'] = pg.evaluate("()=>({detail:document.getElementById('gDetail').classList.contains('show'),focus:!!GF.focus,"
                                           "selOn:(%s)?GG.selOn:null})" % GL)
                how = (how + ' 没关掉，改点') if how else ''
                how += '面板上的关闭按钮'
            out['close']['how'] = how
            # 「收起」只看面板关没关。点空白处收起的，聚焦同时清掉；点「✕」只藏面板、聚焦留着（原设计：关掉面板后还看得到那一圈高亮）
            out['close']['pass'] = not out['close']['detail']

        # 图例：点一个星系 → 镜头飞过去
        z0 = pg.evaluate("()=>GG.zoom()")
        pg.evaluate("()=>{guGoGalaxy(GU.gal[0].id);}")
        pg.wait_for_timeout(2500)
        out['legend'] = pg.evaluate("(z0)=>({zoom_before:+z0.toFixed(3),zoom_after:+GG.zoom().toFixed(3),zr:+(GG.zoom()/GU.z0).toFixed(2)})", z0)

        # 换布局：星云宇宙 ↔ 环形分层，再换回来
        pg.evaluate("()=>{setGraphLayout('radial');}")
        pg.wait_for_timeout(3000)
        out['radial'] = pg.evaluate("()=>({gl2d:%s,layout:GLAYOUT,old:document.querySelectorAll('.force-graph-container').length,"
                                    "glcv:document.querySelectorAll('#graphCanvas canvas.ggl-scene').length})" % GL)
        pg.screenshot(path=shot('05_radial'))
        pg.evaluate("()=>{setGraphLayout('galaxy');}")
        pg.wait_for_timeout(4500)
        out['back'] = pg.evaluate("()=>({gl2d:%s,layout:GLAYOUT,old:document.querySelectorAll('.force-graph-container').length,"
                                  "glcv:document.querySelectorAll('#graphCanvas canvas.ggl-scene').length,nodes:GG.graphData().nodes.length,"
                                  "zr:+(GG.zoom()/GU.z0).toFixed(2)})" % GL)
        pg.screenshot(path=shot('06_back'))
        out['errors'] = errs[:6]
        out['console'] = logs[:6]
        b.close()
    print(json.dumps(out, ensure_ascii=False))
    bad = out['errors'] or out['console']
    if out['hover'].get('found'):
        if not (out.get('click', {}).get('detail') and out.get('click', {}).get('focus')):
            bad = bad or '点击没打开关联面板'
        if not out['close'].get('pass'):
            bad = bad or '关联面板没收起'
    if out.get('back', {}).get('nodes') and out['radial'].get('layout') != 'radial':
        bad = bad or '换布局没换成'
    if bad:
        sys.exit('== 图谱页实测：有问题 ==\n%s' % bad)
    print('== 图谱页实测：交互都通、0 报错 ==')


if __name__ == '__main__':
    main()
