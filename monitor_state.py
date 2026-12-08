import json
import urllib.request

import kb_env  # 与 env.sh 同一套配置口径（端口/数据目录）

# 显式绕过 HTTP_PROXY：本机端口走代理会得到 502
_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

try:
    with _opener.open(kb_env.web_base() + '/api/stats', timeout=25) as r:
        d = json.load(r)
    s = d.get('doc_status') or {}
    print('docs=%s chunks=%s done=%s pending=%s proc=%s failed=%s' % (
        d.get('docs'), d.get('chunks'), s.get('completed'), s.get('pending'),
        s.get('processing'), s.get('failed')))
except Exception as e:  # 服务重启/忙时不要让监控断掉
    print('stats=NA (%s)' % e)
