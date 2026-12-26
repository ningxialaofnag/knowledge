"""S-600：资料目录只在用户点「立即同步」时才复制，保存/启动不自动扫。"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
OLD_MAIN = ROOT / 'templates' / 'main.html'
NEW_MAIN = ROOT / 'kb-next' / 'src' / 'langbot' / 'templates_user' / 'main.html'
ENV = ROOT / 'mac' / 'env.mac.sh'
APP = ROOT / 'app.py'


def _block(text: str, start_marker: str) -> str:
    start = text.index(start_marker)
    # 两个模板的函数体都以顶格 '}' 结束。
    end = text.index('\n}', start)
    return text[start:end]


def test_saving_a_source_does_not_start_a_sync():
    for path in (OLD_MAIN, NEW_MAIN):
        block = _block(path.read_text(encoding='utf-8'), 'async function dsSave(){')
        assert '/api/dirsync/add' in block
        assert '/api/dirsync/scan' not in block
        assert 'dsScan(' not in block
        assert '已保存；需要时点「立即同步」才开始复制' in block
        assert 'recheck_min:0' in block


def test_source_forms_do_not_promise_automatic_copying():
    for path in (OLD_MAIN, NEW_MAIN):
        text = path.read_text(encoding='utf-8')
        assert '保存只登记目录，不会自动复制' in text
        assert '多久检查一次' not in text
        assert '仅手动同步' in text
        assert '保存并开始同步' not in text
        assert '已添加，正在扫第一遍' not in text


def test_old_shell_dirsync_copy_does_not_promise_automatic_sync():
    # S-602：卡片表单已改手动，但旧壳卡片标题/说明还残留“自动复制/按频率自动扫/
    # 等自动重试”的旧口径，会和真实行为自相矛盾。
    text = OLD_MAIN.read_text(encoding='utf-8')
    for stale in ('自动复制进知识库', '按频率自动扫', '等自动重试', '先复制再自动入库'):
        assert stale not in text
    assert '点「立即同步」才复制进知识库' in text
    assert '重新接上后再点「立即同步」继续' in text


def test_workdir_has_one_edit_entry_in_new_shell():
    # S-603 / A-08：新产品壳的“目录与存储”不再放第二套更换工作目录按钮，
    # 只保留一条跳回主界面「系统设置 → 资料目录」的入口。
    old = OLD_MAIN.read_text(encoding='utf-8')
    new = NEW_MAIN.read_text(encoding='utf-8')
    assert 'id="wdPath"' in old and 'id="wdBtn"' in old
    assert 'id="wdPath"' not in new and 'id="wdBtn"' not in new
    assert 'id="wdOpenMain"' in new
    assert 'function openMainDirsyncSettings()' in new
    assert 'window.top' in _block(new, 'function openMainDirsyncSettings(){')
    assert '目录与存储' not in new
    assert '资料目录与工作目录' in new


def test_mac_app_scheduler_is_off_by_default():
    text = ENV.read_text(encoding='utf-8')
    # 不能是 :-0：自升级重启时旧 app 进程会把 1 继承给 kbctl；必须无条件写 0。
    assert 'export KB_DIRSYNC_IN_APP=0' in text
    assert 'threading.Thread(target=_dirsync_auto_loop' not in APP.read_text(encoding='utf-8')


def test_expansion_of_fixed_templates_does_not_edit_sync_frequency_ui():
    # 确保旧壳里添加按钮也是“保存”，而不是“保存并开始同步”。
    old = OLD_MAIN.read_text(encoding='utf-8')
    assert "{t:'保存',cls:'primary',fn:()=>dsSave()}" in old
