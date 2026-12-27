"""WIN2065-S701：2.0.65 修复验证——五种新格式经真实搜索框可检索并带原文证据。"""
import json
import time

from cdp_lib import CDP

CASES = [
    ("重要告警几分钟内要电话通知值班长？", "s701-值班安排表.xlsx", ["5 分钟", "值班长"]),
    ("消防演练在哪里集合，到达后几分钟内清点人数？", "s701-消防演练方案.pptx", ["北门停车场", "10 分钟"]),
    ("外部人员进入核心机房有什么陪同要求？", "s701-机房出入管理办法.pdf", ["全程陪同", "接待人"]),
    ("紧急事件启动应急预案后提交书面报告", "s701-访客登记与升级规则.csv", ["一小时内提交书面报告"]),
    ("夜间发生停电时应先确认什么？", "s701-应急联络页.html", ["UPS", "续航"]),
]

c = CDP()
c.events.clear()
c.ev("go('search', document.querySelector('.nav-item[data-page=\"search\"]'))")
time.sleep(1)

ok_count = 0
for idx, (q, source, needles) in enumerate(CASES, 1):
    c.ev("(()=>{const el=document.getElementById('q'); el.value=%s; el.dispatchEvent(new Event('input',{bubbles:true})); doSearch(); return 'started'})()" % json.dumps(q, ensure_ascii=False))
    txt = ""
    for i in range(40):
        time.sleep(1)
        txt = c.ev("document.getElementById('sres').innerText")
        if txt and "混合检索中" not in txt and "检索失败" not in txt:
            break
    has_source = source in txt
    has_needles = all(n in txt for n in needles)
    ok = bool(has_source and has_needles)
    ok_count += int(ok)
    print("CASE %d q=%s" % (idx, q), flush=True)
    print("  source=%s needles=%s ok=%s" % (has_source, has_needles, ok), flush=True)
    print("  RESULT " + txt.replace("\n", " | ")[:650], flush=True)

print("SEARCH_OK %d/%d" % (ok_count, len(CASES)), flush=True)
print("ERRORS", c.errors()[-10:], flush=True)
c.screenshot(r"\\Mac\Home\kbwin-2064-gui\win2065-s701-search.png")
c.ws.close()
raise SystemExit(0 if ok_count == len(CASES) else 1)
