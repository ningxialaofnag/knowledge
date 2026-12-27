import json, time
from cdp_lib import CDP

c = CDP()
print('TITLE', c.ev('document.title'), flush=True)
print('URL', c.ev('location.href'), flush=True)
pages = c.ev("Array.from(document.querySelectorAll('.nav-item[data-page]')).map(e=>e.dataset.page)")
print('NAV_PAGES', pages, flush=True)
for page in ['dash', 'docs', 'kpages', 'wiki', 'search', 'settings']:
    ok = c.ev("(()=>{const el=document.querySelector('.nav-item[data-page=\"%s\"]'); if(!el) return false; go('%s', el); return true})()" % (page, page))
    time.sleep(4)
    body = c.ev('document.body.innerText') or ''
    page_err = c.errors()
    print('PAGE', page, 'clicked=' + str(ok), 'chars=' + str(len(body)), 'errors=' + str(len(page_err)), flush=True)
    if page == 'dash':
        print('DASH_HAS_2_0_67', '2.0.67' in body, 'DASH_HAS_8KP', ('8' in body and '知识页' in body), flush=True)
    if page == 'wiki':
        print('WIKI_TEXT', body[:700].replace('\n', ' | '), flush=True)
    if page == 'settings':
        print('SETTINGS_TEXT', body[:300].replace('\n', ' | '), flush=True)
        break
print('FINAL_ERRORS', c.errors()[-10:], flush=True)
c.screenshot(r'\\Mac\Home\kbwin-2067-gui\s705-reopen-settings.png')
c.ws.close()
print('DONE', flush=True)
