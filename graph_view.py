#!/usr/bin/env python3
"""知识图谱可视化 - 生成交互式HTML"""
import os, sys, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wiki_compiler as wc
import config

def build_html(g, out='wiki_graph.html'):
    nodes = list(g['nodes'].values())
    edges = g['edges']
    colors = {'source':'#e74c3c','entity':'#3498db','concept':'#2ecc71'}
    sizes = {'source':28,'entity':22,'concept':18}
    color_json = json.dumps(colors, ensure_ascii=False)
    html = f'''<!DOCTYPE html><html><head><meta charset="utf-8">
<title>知识图谱 - RAG+Wiki</title>
<script src="https://cdn.jsdelivr.net/npm/vis-network@9.1.9/standalone/umd/vis-network.min.js"></script>
<style>
body{{margin:0;font-family:-apple-system,"PingFang SC",sans-serif;background:#1a1a2e}}
#graph{{width:100vw;height:100vh}}
#panel{{position:absolute;top:15px;left:15px;background:rgba(255,255,255,.96);padding:15px 20px;border-radius:10px;box-shadow:0 4px 20px rgba(0,0,0,.3);max-width:340px}}
h2{{margin:0 0 12px;font-size:17px;color:#2c3e50}}
.stat{{display:flex;gap:14px;margin-bottom:12px;font-size:13px}}
.stat div{{padding:6px 12px;border-radius:6px;color:#fff;font-weight:bold}}
.legend{{font-size:12px;color:#555;line-height:2}}
.dot{{display:inline-block;width:11px;height:11px;border-radius:50%;margin-right:6px}}
#info{{position:absolute;bottom:20px;left:15px;background:rgba(255,255,255,.96);padding:14px 18px;border-radius:10px;max-width:380px;font-size:13px;display:none;box-shadow:0 4px 20px rgba(0,0,0,.3)}}
#refresh{{position:absolute;top:15px;right:15px;padding:10px 18px;background:#3498db;color:#fff;border:none;border-radius:8px;cursor:pointer;font-size:14px;font-weight:bold}}
#refresh:hover{{background:#2980b9}}
</style></head><body>
<div id="graph"></div>
<div id="panel">
<h2>🕸️ 知识图谱</h2>
<div class="stat">
<div style="background:#e74c3c">文档 {sum(1 for n in nodes if n["type"]=="source")}</div>
<div style="background:#3498db">实体 {sum(1 for n in nodes if n["type"]=="entity")}</div>
<div style="background:#2ecc71">概念 {sum(1 for n in nodes if n["type"]=="concept")}</div>
</div>
<div class="legend">
<div><span class="dot" style="background:#e74c3c"></span>源文档（证据层）</div>
<div><span class="dot" style="background:#3498db"></span>实体（组织/项目/系统）</div>
<div><span class="dot" style="background:#2ecc71"></span>概念（技术/管理）</div>
</div>
<div style="margin-top:12px;font-size:12px;color:#888">点击节点查看详情 · 滚轮缩放 · 拖拽移动</div>
</div>
<button id="refresh" onclick="location.reload()">🔄 刷新</button>
<div id="info"></div>
<script>
const rawNodes = {json.dumps([{'id':n['id'],'label':n['label'],'type':n['type'],'desc':n.get('meta',{}).get('desc','')} for n in nodes], ensure_ascii=False)};
const rawEdges = {json.dumps([{'from':e['from'],'to':e['to'],'label':e['type'],'w':e.get('weight',1)} for e in edges], ensure_ascii=False)};
const colors = {color_json};
const nodes = new vis.DataSet(rawNodes.map(n=>({{
  id:n.id, label:n.label, title:n.desc,
  color:{{background:colors[n.type],border:colors[n.type]+'cc',highlight:{{background:'#f39c12',border:'#e67e22'}}}},
  size:n.type==='source'?28:(n.type==='entity'?22:18),
  font:{{color:'#fff',size:14,face:'PingFang SC'}},
  borderWidth:2
}})));
const edges = new vis.DataSet(rawEdges.map(e=>({{
  from:e.from, to:e.to, label:e.label,
  color:{{color:'#5a6b8c',opacity:.6,highlight:'#f39c12'}},
  width:Math.min(1+e.w*0.5,4), arrows:'to',
  font:{{size:10,color:'#9aa8c0',strokeWidth:0}}
}})));
const container=document.getElementById('graph');
const network=new vis.Network(container,{{nodes,edges}},{{
  physics:{{barnesHut:{{gravitationalConstant:-8000,springLength:150,springConstant:0.04,damping:0.5}},stabilization:{{iterations:200}}}},
  interaction:{{hover:true,multiselect:true}}
}});
network.on('click',p=>{{
  const info=document.getElementById('info');
  if(p.nodes.length){{
    const n=rawNodes.find(x=>x.id===p.nodes[0]);
    const esc=s=>String(s==null?'':s).replace(/[&<>"']/g,c=>({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}}[c]));
    info.style.display='block';
    info.innerHTML='<b style="font-size:15px">'+esc(n.label||'')+'</b><br><span style="color:#888;font-size:12px">类型: '+esc(n.type)+'</span><br><br>'+esc(n.desc||'无描述');
  }} else info.style.display='none';
}});
</script></body></html>'''
    path = os.path.join(config.BASE, out)
    with open(path,'w',encoding='utf-8') as f:
        f.write(html)
    return path

if __name__ == '__main__':
    g = wc.load_graph()
    p = build_html(g)
    print('生成:', p)
    print('节点:', len(g['nodes']), '边:', len(g['edges']))
