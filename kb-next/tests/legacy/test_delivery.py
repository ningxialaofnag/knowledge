from __future__ import annotations

import os
import tempfile
import time

from kb_core import delivery as DL

MD = """# 网络安全管理细则

## 一、总则

为规范公司网络安全管理，依据《网络安全法》制定本细则。

## 二、职责分工

网络安全管理由信息安全办公室归口负责，各部门配合。

| 主体 | 职责 | 责任岗位 | 对应条款 |
|---|---|---|---|
| 信息安全办公室 | 统筹制度建设与检查 | 安全专责 | 第二条 |
| 各部门 | 落实本部门措施 | 部门负责人 | 第三条 |
| 运维班组 | 设备配置与巡检 | 班组长 | 第四条 |

## 三、账号管理

账号实行一人一号，由系统管理员在 2 个工作日内开通。离职人员账号由人力资源部
在办结离职手续当日通知停用，停用记录留存 3 年。

## 四、数据备份

生产数据每日 24:00 前完成增量备份，备份文件异地保存。每月 5 日前核对一次
可恢复性并记录结果，核对记录报信息安全办公室备案。

## 五、考核

每年 12 月组织一次考核，考核结果纳入部门年度绩效。

| 指标 | 计算口径 | 目标值 | 权重 |
|---|---|---|---|
| 账号合规率 | 合规账号数/账号总数 | 100% | 30 |
| 备份成功率 | 成功次数/应备份次数 | 99.5% | 30 |
| 隐患整改率 | 按期整改数/发现数 | 100% | 40 |
"""


def test_detect_and_contract():
    cases = [
        ("帮我写一份公司网络安全管理制度，要覆盖账号、数据、应急", "docx", "zhidu"),
        ("起草一份 2026 年迎峰度夏保供电实施方案", "docx", "fangan"),
        ("出一份 10 页的年度工作汇报 PPT", "pptx", ""),
        ("把这些设备做成 excel 台账", "xlsx", ""),
        ("编一份招标文件，含资格条件和评分办法", "docx", "zhaobiao"),
        ("写一份关于召开安全生产会议的通知", "docx", "gongwen"),
        ("这个制度怎么理解？", "chat", ""),
        ("我们有哪些管理制度？", "chat", ""),
        ("写一份巡检方案，进度表和人员表都要有", "docx", "fangan"),
        ("把这份制度整理成表格", "xlsx", ""),
    ]
    for text, kind, doctype in cases:
        c = DL.detect(text)
        assert c["kind"] == kind, (text, c)
        if doctype:
            assert c["doctype"] == doctype, (text, c)
    c = DL.detect("帮我写一份信息安全管理制度")
    note = DL.contract_note(c)
    assert ".docx" in note and "doc_long_write" in note and "Markdown" in note
    assert DL.contract_note({"kind": "chat"}) == ""


def test_materialize_docx_and_verify():
    path = DL.materialize_docx(MD)
    assert path and os.path.isfile(path)
    c = {"kind": "docx", "doctype": "zhidu", "min_chars": 800, "min_tables": 1}
    v = DL.verify(c, path)
    assert v["facts"]["chars"] > 300
    assert v["facts"]["tables"] >= 2
    assert v["facts"]["headings"] >= 4
    assert v["ok"], v["problems"]
    assert (v.get("quality") or {}).get("professional", {}).get("score")


def test_materialize_xlsx_and_pptx():
    x = DL.materialize_xlsx(MD, "考核指标")
    assert x and os.path.isfile(x)
    assert DL.verify({"kind": "xlsx"}, x)["ok"]

    md = ("# 年度工作汇报\n\n## 一、总体情况\n\n- 完成检修 128 项\n- 供电可靠率 99.98%\n\n"
          "## 二、下一步\n\n- 推进配网自动化\n- 完成 3 座变电站改造\n")
    p = DL.materialize_pptx(md, "年度工作汇报")
    assert p and os.path.isfile(p)
    v = DL.verify({"kind": "pptx"}, p)
    assert v["facts"]["slides"] >= 3
    assert v["ok"], v["problems"]


def test_enforce_fallback_and_empty_delivery():
    c = DL.detect("帮我写一份信息安全管理制度")
    r = DL.enforce(c, [], MD)
    assert r["materialized"] and r["ok"] and os.path.isfile(r["path"])

    c = {"kind": "docx", "doctype": "", "min_chars": 800, "min_tables": 0}
    r = DL.enforce(c, [], "好的，我马上为您生成。")
    assert not r["ok"]
    assert "没有产出文件" in r["note"] or "没生成文件" in r["note"]


def test_verify_broken_file():
    fd, path = tempfile.mkstemp(suffix=".docx")
    os.write(fd, b"not a zip")
    os.close(fd)
    try:
        v = DL.verify({"kind": "docx"}, path)
        assert not v["ok"]
        assert "Office" in v["problems"][0]["text"]
    finally:
        os.unlink(path)


def test_byproduct_is_not_main_delivery():
    d = tempfile.mkdtemp(prefix="byp-")
    main = os.path.join(d, "某细则_改稿_1.docx")
    diff = os.path.join(d, "某细则_对比稿_1.docx")
    for p in (main, diff):
        open(p, "w").close()
    now = time.time()
    os.utime(main, (now - 2, now - 2))
    os.utime(diff, (now, now))
    assert DL.is_byproduct(diff) and not DL.is_byproduct(main)
    assert DL.pick_file([main, diff], "docx") == main
    assert DL.pick_file([diff], "docx") == diff
