"""S-740：单一用户界面（旧壳）回归——只保留旧壳，三处改动并入旧壳。

纯静态断言，不启动服务、不访问网络：防止新壳独立界面或重复视图被重新加回来。
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
LEGACY = ROOT / "templates" / "main.html"
COMPONENT = ROOT / "kb-next" / "src" / "langbot" / "templates_user" / "main.html"
ROUTES = ROOT / "kb-next" / "src" / "langbot" / "pkg" / "product" / "web_user" / "routes_shell.py"


def test_legacy_shell_is_the_only_shell():
    html = LEGACY.read_text(encoding="utf-8")
    # 旧壳原有入口全部保留（Wiki知识/对话记录/运行环境）
    for label in ("智能写作", "知识概览", "上传文章", "文档管理", "Wiki知识",
                  "知识图谱", "对话记录", "评估优化", "系统设置"):
        assert f'<span class="nav-label">{label}</span>' in html, label
    assert 'id="navEnv"' in html
    # 上传文章占原语义检索的菜单位置，语义检索不再占母菜单
    assert 'data-page="upload"' in html and 'aria-label="上传文章"' in html
    assert '<span class="nav-label">语义检索</span>' not in html
    assert 'data-page="search"' not in html.split('</aside>')[0]


def test_legacy_shell_embeds_upload_and_nebula_tabs():
    html = LEGACY.read_text(encoding="utf-8")
    assert 'id="v-upload"' in html and 'id="uploadFrame"' in html
    assert "agent-settings?embed=1&page=upload" in html
    # 知识图谱 / 语义检索二级切换
    assert "function nbTab(tab)" in html
    assert html.count('aria-label="知识图谱与语义检索"') == 2
    assert "go('search')" in html
    assert "APP_NB_VIEW='graph'" in html
    # 图谱页版式（S-738/S-739）仍在旧壳里
    assert "universe.js?v=20261229g" in html or "nebula/universe/?embed=1" in html
    # 组件跨页导航交主壳
    assert "function kbOpenUpload(" in html and "function kbOpenDocsDir(" in html
    assert "window.KB_UPLOAD_TARGET" in html


def test_new_shell_standalone_chrome_and_duplicate_views_are_gone():
    html = COMPONENT.read_text(encoding="utf-8")
    # 只保留旧壳内嵌的三块组件
    assert 'id="v-upload"' in html and 'id="v-docs"' in html and 'id="v-settings"' in html
    for gone in ('id="v-agent"', 'id="v-dash"', 'id="v-wiki"', 'id="v-nebula"',
                 'id="v-eval"', 'id="v-unavailable"', 'id="v-search"'):
        assert gone not in html, gone
    # 独立壳的侧栏/顶栏已删除
    assert '<aside class="side"' not in html
    assert 'id="sideMask"' not in html
    assert '<header class="topbar">' not in html
    assert 'class="nav-item"' not in html
    assert "EMBED = true" in html
    # 独立页死代码不再存在
    for dead in ('function loadDash', 'function loadKpages', 'function loadEval',
                 'function runSearch', 'function runAsk', 'function nebulaTab',
                 'function toggleSide', 'function health('):
        assert dead not in html, dead
    # 组件跨页动作交主壳
    assert 'window.parent.openWikiById' in html
    assert 'p.kbOpenUpload' in html
    assert 'p.kbOpenDocsDir' in html
    assert "p.go('settings')" in html


def test_product_root_route_removed_components_kept():
    py = ROUTES.read_text(encoding="utf-8")
    assert "@app.get('/')" not in py
    assert "@app.get('/agent-settings')" in py
    assert "@app.get('/writing')" in py


def test_legacy_nav_pages_have_views_and_environment_route():
    html = LEGACY.read_text(encoding="utf-8")
    nav_tags = re.findall(r'<button[^>]*class="nav-item[^"]*"[^>]*>', html)
    pages = []
    for tag in nav_tags:
        match = re.search(r'data-page="([^"]+)"', tag)
        if match:
            pages.append(match.group(1))
    assert pages == ['agent', 'dash', 'upload', 'docs', 'wiki', 'nebula',
                     'conv', 'eval', 'settings', 'env'], pages
    # 每个导航页都有对应视图；运行环境走旧站自己的 /env 页面。
    for page in pages:
        if page == 'env':
            assert "location.href=KB_BASE+'/env'" in html
        else:
            assert f'id="v-{page}"' in html, page
    env_web = (ROOT / "env_web.py").read_text(encoding="utf-8")
    app_py = (ROOT / "app.py").read_text(encoding="utf-8")
    assert "@bp.route('/env')" in env_web
    assert "env_web.register(app)" in app_py


def test_legacy_embedded_settings_sections_exist_in_component():
    legacy = LEGACY.read_text(encoding="utf-8")
    comp = COMPONENT.read_text(encoding="utf-8")
    # 旧壳设置页按 iframe 内嵌的智能写作/WPS/分类分节，组件里必须都有对应面板。
    for sec in ('agent_model', 'agent_chat', 'agent_channels', 'agent_flow',
                'agent_ext', 'agent_policy', 'wps', 'classify'):
        assert f'data-sec="{sec}"' in legacy, sec
        assert f'data-set="{sec}"' in comp, sec
        assert f'{sec}:' in comp, sec
    # 组件默认页与旧壳内嵌的 page 参数口径
    assert "page = params.get('page') || 'docs'" in comp
    for page in ('upload', 'docs', 'settings'):
        assert f"v-{page}" in comp
