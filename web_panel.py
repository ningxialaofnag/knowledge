#!/usr/bin/env python3
"""memory-wiki 可视化控制面板"""
import os, sys, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config
import wiki_engine as wiki
import rag_utils as ru
from flask import Flask, request, jsonify, render_template_string

app = Flask(__name__)
_cors = os.environ.get('RAG_CORS_ORIGINS', '').strip()
ru.secure_flask_app(app, service='rag-panel', open_paths=('/health',),
                    cors_origins=[x.strip() for x in _cors.split(',') if x.strip()] or None)

PAGE = '''<!DOCTYPE html><html><head><meta charset="utf-8">
<title>memory-wiki 知识库</title>
<style>
body{font-family:-apple-system,"PingFang SC",sans-serif;max-width:1200px;margin:0 auto;padding:20px;background:#f5f6fa}
h1{color:#2c3e50;border-bottom:3px solid #3498db;padding-bottom:10px}
.card{background:#fff;border-radius:8px;padding:20px;margin:15px 0;box-shadow:0 2px 8px rgba(0,0,0,.08)}
.stats{display:flex;gap:20px;flex-wrap:wrap}
.stat{flex:1;min-width:150px;background:#3498db;color:#fff;padding:15px;border-radius:8px;text-align:center}
.stat .num{font-size:32px;font-weight:bold}
.stat .lbl{font-size:13px;opacity:.9}
input[type=text]{width:70%;padding:10px;border:1px solid #ddd;border-radius:6px;font-size:15px}
button{padding:10px 20px;background:#3498db;color:#fff;border:none;border-radius:6px;cursor:pointer;font-size:15px}
button:hover{background:#2980b9}
.result{background:#f8f9fa;border-left:4px solid #3498db;padding:12px;margin:10px 0;border-radius:4px}
.score{color:#e74c3c;font-weight:bold;font-size:12px}
.src{color:#7f8c8d;font-size:12px;margin-bottom:6px}
table{width:100%;border-collapse:collapse}th,td{padding:8px;text-align:left;border-bottom:1px solid #eee}
th{background:#ecf0f1}
</style></head><body>
<h1>📚 memory-wiki 知识库</h1>
<div class="stats" id="stats"></div>

<div class="card">
<h3>🔍 知识检索</h3>
<input type="text" id="q" placeholder="输入查询内容，如：新能源电站运维要求" onkeypress="if(event.key==='Enter')doSearch()">
<button onclick="doSearch()">检索</button>
<div id="results"></div>
</div>

<div class="card">
<h3>📄 已入库文档</h3>
<div id="sources"></div>
</div>

<script>
fetch('/api/stats').then(r=>r.json()).then(d=>{
  document.getElementById('stats').innerHTML=
    `<div class="stat"><div class="num">${d.sources}</div><div class="lbl">文档数</div></div>
     <div class="stat"><div class="num">${d.chunks}</div><div class="lbl">知识块</div></div>`;
  if(d.source_list&&d.source_list.length){
    let h='<table><tr><th>文档</th></tr>';
    d.source_list.forEach(s=>h+=`<tr><td>${s}</td></tr>`);
    document.getElementById('sources').innerHTML=h+'</table>';
  } else document.getElementById('sources').innerHTML='<p>暂无文档，请先入库</p>';
});
function doSearch(){
  const q=document.getElementById('q').value.trim();
  if(!q)return;
  document.getElementById('results').innerHTML='检索中...';
  fetch('/api/search?q='+encodeURIComponent(q)+'&k=5').then(r=>r.json()).then(d=>{
    if(!d.results||!d.results.length){document.getElementById('results').innerHTML='<p>无匹配结果</p>';return;}
    document.getElementById('results').innerHTML=d.results.map(r=>
      `<div class="result"><div class="src">📎 ${r.source} <span class="score">相似度 ${(1-r.score).toFixed(3)}</span></div>${r.text.substring(0,400).replace(/</g,'&lt;')}</div>`
    ).join('');
  });
}
</script></body></html>'''

@app.route('/')
def index():
    return render_template_string(PAGE)

@app.route('/api/stats')
def api_stats():
    return jsonify(wiki.stats())

@app.route('/health')
def health():
    s = wiki.stats()
    return jsonify({'status': 'ok', 'sources': s['sources'], 'chunks': s['chunks']})


@app.route('/api/search')
def api_search():
    q = (request.args.get('q') or '').strip()
    try:
        k = int(request.args.get('k', 5))
    except (TypeError, ValueError):
        return jsonify({'ok': False, 'error': 'k 必须是整数'}), 400
    if len(q) > 200 or not (1 <= k <= 50):
        return jsonify({'ok': False, 'error': '参数非法'}), 400
    return jsonify({'query': q, 'results': wiki.search(q, k)})


@app.route('/api/ingest', methods=['POST'])
def api_ingest():
    d = request.get_json(silent=True) or {}
    path = d.get('path')
    if not path:
        return jsonify({'ok': False, 'error': '缺少path'}), 400
    import wiki_tools
    try:
        return jsonify(wiki_tools.wiki_ingest(path))
    except ValueError as e:
        return jsonify({'ok': False, 'error': str(e)}), 403


if __name__ == '__main__':
    app.run(host=config.HOST, port=config.PORT, debug=False)
