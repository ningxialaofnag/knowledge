#!/usr/bin/env python3
"""统一知识库控制台 - 一个页面三个视图"""
import os, sys, json, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault('HF_HUB_OFFLINE','1')
os.environ['OMP_NUM_THREADS'] = '8'

import config
import wiki_engine as wiki
import wiki_compiler as wc
import rag_utils as ru
from flask import Flask, request, jsonify, render_template_string, Response

BASE = os.path.dirname(os.path.abspath(__file__))
app = Flask(__name__)
_cors = os.environ.get('RAG_CORS_ORIGINS', '').strip()
ru.secure_flask_app(app, service='rag-unified', open_paths=('/health',),
                    cors_origins=[x.strip() for x in _cors.split(',') if x.strip()] or None)

# 预热
print("[unified] warming up...", flush=True)
_t=time.time(); wiki.get_model(); wiki.get_db()
print(f"[unified] ready {time.time()-_t:.1f}s", flush=True)

PAGE = r'''<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>知识库控制台</title>
<script src="/static/vis-network.min.js"></script>
<style>
*{margin:0;padding:0;box-sizing:border-box}
body{font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif;background:#0f1626;color:#e8eef7;height:100vh;overflow:hidden}
.topbar{height:62px;background:linear-gradient(90deg,#1a2744,#243a5e);display:flex;align-items:center;padding:0 24px;gap:20px;box-shadow:0 2px 14px rgba(0,0,0,.45);position:relative;z-index:100}
.logo{font-size:19px;font-weight:700;color:#fff;display:flex;align-items:center;gap:9px;white-space:nowrap}
.logo span{font-size:21px}
.tabs{display:flex;gap:8px;margin-left:16px}
.tab{padding:9px 22px;border-radius:9px;background:rgba(255,255,255,.09);color:#c3d2e8;cursor:pointer;font-size:14.5px;font-weight:500;transition:.18s;border:1px solid transparent;white-space:nowrap}
.tab:hover{background:rgba(255,255,255,.17);color:#fff}
.tab.active{background:#3b82f6;color:#fff;border-color:#60a5fa;box-shadow:0 3px 12px rgba(59,130,246,.45)}
.spacer{flex:1}
.stats-mini{display:flex;gap:16px;font-size:13px;color:#9fb3cc}
.stats-mini b{color:#60a5fa;font-size:15px}
.view{display:none;height:calc(100vh - 62px);overflow:auto}
.view.active{display:block}

/* 图谱 */
#graphWrap{position:relative;height:100%}
#graph{width:100%;height:100%}
.gpanel{position:absolute;top:16px;left:16px;background:rgba(22,32,52,.94);padding:16px 19px;border-radius:13px;border:1px solid rgba(96,165,250,.28);box-shadow:0 6px 26px rgba(0,0,0,.5);backdrop-filter:blur(10px);min-width:210px}
.gpanel h3{font-size:14px;color:#93b4dc;margin-bottom:12px;font-weight:600;letter-spacing:.5px}
.gstat{display:flex;justify-content:space-between;padding:6px 0;font-size:13.5px;border-bottom:1px solid rgba(255,255,255,.06)}
.gstat:last-child{border:none}
.gstat b{font-size:15px}
.c-red{color:#f87171}.c-blue{color:#60a5fa}.c-green{color:#34d399}
.legend{margin-top:14px;padding-top:12px;border-top:1px solid rgba(255,255,255,.09);font-size:12.5px;line-height:2.1;color:#9fb3cc}
.dot{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:8px;vertical-align:middle}
#ginfo{position:absolute;bottom:18px;left:16px;background:rgba(22,32,52,.96);padding:16px 20px;border-radius:13px;max-width:400px;border:1px solid rgba(96,165,250,.3);display:none;box-shadow:0 6px 26px rgba(0,0,0,.5);backdrop-filter:blur(10px)}
#ginfo h4{color:#60a5fa;margin-bottom:9px;font-size:16px}
#ginfo .meta{font-size:12.5px;color:#7d93ad;margin-bottom:10px}
#ginfo .desc{font-size:13.5px;line-height:1.75;color:#c8d6e8}
.gbtn{position:absolute;top:16px;right:16px;display:flex;gap:9px}
.livebadge{display:flex;align-items:center;gap:8px;padding:9px 17px;background:rgba(16,185,129,.16);border:1px solid rgba(52,211,153,.45);border-radius:9px;font-size:13px;color:#34d399;font-weight:600}
.livedot{width:8px;height:8px;border-radius:50%;background:#34d399;animation:pulse 1.4s ease-in-out infinite}
@keyframes pulse{0%,100%{opacity:1;transform:scale(1);box-shadow:0 0 0 0 rgba(52,211,153,.7)}50%{opacity:.65;transform:scale(1.25);box-shadow:0 0 0 7px rgba(52,211,153,0)}}
.gbtn button{padding:9px 17px;background:rgba(59,130,246,.9);color:#fff;border:none;border-radius:9px;cursor:pointer;font-size:13.5px;font-weight:500;transition:.18s}
.gbtn button:hover{background:#2563eb;transform:translateY(-1px)}

/* 检索 */
.searchbox{padding:30px 34px;max-width:1080px;margin:0 auto}
.sbar{display:flex;gap:12px;margin-bottom:26px}
.sbar input{flex:1;padding:15px 20px;border-radius:12px;border:1px solid rgba(96,165,250,.35);background:rgba(22,32,52,.9);color:#e8eef7;font-size:15px;outline:none;transition:.2s}
.sbar input:focus{border-color:#60a5fa;box-shadow:0 0 0 3px rgba(59,130,246,.18)}
.sbar button{padding:15px 32px;background:#3b82f6;color:#fff;border:none;border-radius:12px;cursor:pointer;font-size:15px;font-weight:600;transition:.18s}
.sbar button:hover{background:#2563eb}
.sres{display:flex;flex-direction:column;gap:14px}
.card{background:rgba(22,32,52,.85);border-left:4px solid #3b82f6;border-radius:11px;padding:17px 21px;transition:.18s}
.card:hover{background:rgba(30,44,70,.95);transform:translateX(3px)}
.card .cmeta{font-size:12.5px;color:#7d93ad;margin-bottom:9px;display:flex;justify-content:space-between;gap:12px}
.card .cname{color:#60a5fa;font-weight:600}
.card .cscore{color:#fbbf24;white-space:nowrap}
.card .ctext{font-size:13.8px;line-height:1.8;color:#c8d6e8}
.empty{text-align:center;padding:70px 20px;color:#5c7characters}
.empty{color:#5c728a;font-size:15px}

/* 文档 */
.docsbox{padding:30px 34px;max-width:1200px;margin:0 auto}
.docsbox h2{font-size:18px;margin-bottom:20px;color:#93b4dc;font-weight:600}
table{width:100%;border-collapse:collapse;background:rgba(22,32,52,.85);border-radius:12px;overflow:hidden}
th{background:rgba(59,130,246,.18);padding:14px 18px;text-align:left;font-size:13px;color:#93b4dc;font-weight:600;letter-spacing:.4px}
td{padding:13px 18px;border-top:1px solid rgba(255,255,255,.055);font-size:13.5px;color:#c8d6e8}
tr:hover td{background:rgba(59,130,246,.08)}
.tag{display:inline-block;padding:3px 10px;border-radius:6px;font-size:11.5px;font-weight:600;background:rgba(52,211,153,.17);color:#34d399}
.loading{text-align:center;padding:50px;color:#7d93ad;font-size:15px}
.spin{display:inline-block;width:19px;height:19px;border:2.5px solid rgba(96,165,250,.28);border-top-color:#60a5fa;border-radius:50%;animation:sp .8s linear infinite;vertical-align:middle;margin-right:9px}
@keyframes sp{to{transform:rotate(360deg)}}
</style></head><body>

<div class="topbar">
  <div class="logo"><span>🧠</span>知识库控制台</div>
  <div class="tabs">
    <div class="tab active" onclick="switchTab('graph',this)">🕸️ 知识图谱</div>
    <div class="tab" onclick="switchTab('search',this)">🔍 语义检索</div>
    <div class="tab" onclick="switchTab('docs',this)">📄 文档库</div>
  </div>
  <div class="spacer"></div>
  <div class="stats-mini" id="miniStats"></div>
</div>

<!-- 图谱视图 -->
<div class="view active" id="view-graph">
  <div id="graphWrap">
    <div id="graph"></div>
    <div class="gpanel">
      <h3>图谱概览</h3>
      <div class="gstat"><span>文档节点</span><b class="c-red" id="nSrc">-</b></div>
      <div class="gstat"><span>实体节点</span><b class="c-blue" id="nEnt">-</b></div>
      <div class="gstat"><span>概念节点</span><b class="c-green" id="nCon">-</b></div>
      <div class="gstat"><span>关联边</span><b style="color:#fbbf24" id="nEdge">-</b></div>
      <div class="legend">
        <div><span class="dot" style="background:#f87171"></span>源文档</div>
        <div><span class="dot" style="background:#60a5fa"></span>实体</div>
        <div><span class="dot" style="background:#34d399"></span>概念</div>
      </div>
    </div>
    <div class="gbtn">
      <div class="livebadge"><span class="livedot"></span>实时更新中</div>
    </div>
    <div id="ginfo"></div>
  </div>
</div>

<!-- 检索视图 -->
<div class="view" id="view-search">
  <div class="searchbox">
    <div class="sbar">
      <input type="text" id="q" placeholder="输入问题或关键词，如：全量数据贯通的技术要求" onkeypress="if(event.key==='Enter')doSearch()">
      <button onclick="doSearch()">检索</button>
    </div>
    <div class="sres" id="sres"><div class="empty">输入关键词开始检索知识库</div></div>
  </div>
</div>

<!-- 文档视图 -->
<div class="view" id="view-docs">
  <div class="docsbox">
    <h2>已入库文档</h2>
    <div id="doclist"><div class="loading"><span class="spin"></span>加载中...</div></div>
  </div>
</div>

<script>
const COLORS={source:'#f87171',entity:'#60a5fa',concept:'#34d399'};
let network=null;

function switchTab(name,el){
  document.querySelectorAll('.view').forEach(v=>v.classList.remove('active'));
  document.querySelectorAll('.tab').forEach(t=>t.classList.remove('active'));
  document.getElementById('view-'+name).classList.add('active');
  el.classList.add('active');
  if(name==='graph'&&!network) loadGraph();
  if(name==='docs') loadDocs();
}

async function loadMiniStats(){
  try{
    const [g,s]=await Promise.all([fetch('/api/graph').then(r=>r.json()),fetch('/api/stats').then(r=>r.json())]);
    document.getElementById('miniStats').innerHTML=
      `<span>文档 <b>${s.sources||0}</b></span><span>知识块 <b>${s.chunks||0}</b></span><span>图谱节点 <b>${Object.keys(g.nodes||{}).length}</b></span>`;
  }catch(e){}
}

let lastGraphSig='';
async function syncGraph(){
  try{
    const res=await fetch('/api/graph').then(r=>r.json());
    const nodes=Object.values(res.nodes||{}), edges=res.edges||[];
    const sig=Object.keys(res.nodes||{}).length+'_'+edges.length;
    if(sig===lastGraphSig) return;   // 无变化不重绘
    lastGraphSig=sig;
    if(!network){ initGraph(nodes,edges); }
    else { diffUpdate(nodes,edges); }
    updateStats(nodes,edges);
  }catch(e){}
}

function updateStats(nodes,edges){
  let ns=0,ne=0,nc=0;
  nodes.forEach(n=>{if(n.type==='source')ns++;else if(n.type==='entity')ne++;else nc++;});
  document.getElementById('nSrc').textContent=ns;
  document.getElementById('nEnt').textContent=ne;
  document.getElementById('nCon').textContent=nc;
  document.getElementById('nEdge').textContent=edges.length;
}

function nodeStyle(n,deg){
  const d=deg||1;
  const base = n.type==='source'?7:(n.type==='entity'?5:4.5);
  const sz = Math.min(base + Math.sqrt(d)*1.9, 30);
  const show = d>=8;   // 只有重要节点显示文字
  return {
    id:n.id,
    label: show ? n.label : '',
    title:(n.meta&&n.meta.desc)||n.label,
    color:{background:COLORS[n.type]||'#888',border:'rgba(15,22,38,.9)',highlight:{background:'#fbbf24',border:'#f59e0b'}},
    size:sz,
    font:{color:'#e2ecf8',size:Math.min(9+Math.sqrt(d)*0.8,16),face:'PingFang SC',strokeWidth:3,strokeColor:'#0f1626'},
    borderWidth:1
  };
}

function edgeStyle(e){
  return {
    id:e.from+'>'+e.to+'>'+e.type,
    from:e.from,to:e.to,label:e.type,
    color:{color:'rgba(110,140,180,.13)',highlight:'rgba(251,191,36,.9)',hover:'rgba(96,165,250,.7)'},
    width:0.6,
    smooth:{type:false}
  };
}

let allNodes=[], allEdges=[], degMap={}, loadedIds=new Set(), layerPtr=0;
let loadingTimer=null;

function computeDeg(edges){
  const d={};
  edges.forEach(e=>{d[e.from]=(d[e.from]||0)+1;d[e.to]=(d[e.to]||0)+1;});
  return d;
}

function initGraph(nodes,edges){
  allNodes=nodes.slice(); allEdges=edges.slice();
  degMap=computeDeg(edges);
  loadedIds=new Set(); layerPtr=0;

  // 第一层: 只加载核心主干(度数最高的)
  const sorted=[...allNodes].sort((a,b)=>(degMap[b.id]||0)-(degMap[a.id]||0));
  const first=sorted.slice(0, LAYER_SIZE);
  first.forEach(n=>loadedIds.add(n.id));

  const nData=first.map(n=>nodeStyle(n,degMap[n.id]||0));
  const eData=allEdges.filter(e=>loadedIds.has(e.from)&&loadedIds.has(e.to)).map(edgeStyle);
  layerPtr=LAYER_SIZE;
  const container=document.getElementById('graph');
  network=new vis.Network(container,{nodes:new vis.DataSet(nData),edges:new vis.DataSet(eData)},{
    physics:{barnesHut:{gravitationalConstant:-11000,centralGravity:.35,springLength:175,springConstant:.035,damping:.55,avoidOverlap:.18},
             stabilization:{iterations:220,updateInterval:25}},
    interaction:{hover:true,tooltipDelay:120,multiselect:true},
    background:{color:'#0f1626'}
  });
  network.on('click',p=>{
    const info=document.getElementById('ginfo');
    if(p.nodes.length){
      const n=nodes.find(x=>x.id===p.nodes[0]);
      if(n){ info.style.display='block';
        info.innerHTML=`<h4>${n.label||''}</h4><div class="meta">类型：${n.type}</div><div class="desc">${(n.meta&&n.meta.desc)||'暂无描述'}</div>`; }
    } else info.style.display='none';
  });
  // 稳定后仍保持微动
  startLayerLoading();
  network.once('stabilizationIterationsDone',()=>{
    network.setOptions({physics:{enabled:true,barnesHut:{gravitationalConstant:-11000,springLength:175,springConstant:.03,damping:.6},minVelocity:0.35}});
  });
}

function startLayerLoading(){
  if(loadingTimer) clearInterval(loadingTimer);
  loadingTimer=setInterval(()=>{
    if(layerPtr>=allNodes.length){ clearInterval(loadingTimer); loadingTimer=null; return; }
    const sorted=[...allNodes].sort((a,b)=>(degMap[b.id]||0)-(degMap[a.id]||0));
    const batch=sorted.slice(layerPtr, layerPtr+LAYER_SIZE);
    layerPtr+=LAYER_SIZE;
    const nSet=network.body.data.nodes, eSet=network.body.data.edges;
    const addN=batch.filter(n=>!loadedIds.has(n.id));
    if(!addN.length) return;
    addN.forEach(n=>loadedIds.add(n.id));
    nSet.add(addN.map(n=>{
      const st=nodeStyle(n,degMap[n.id]||0);
      st.x=(Math.random()-0.5)*400; st.y=(Math.random()-0.5)*400;
      return st;
    }));
    const newE=allEdges.filter(e=>loadedIds.has(e.from)&&loadedIds.has(e.to)&&!eSet.get(e.from+'>'+e.to+'>'+e.type)).map(edgeStyle);
    if(newE.length) eSet.add(newE);
    updateStats(allNodes.filter(n=>loadedIds.has(n.id)), newE);
  }, 1200);   // 每1.2秒加一层
}

function diffUpdate(nodes,edges){
  if(!network) return;
  const nSet=network.body.data.nodes, eSet=network.body.data.edges;
  const existN=new Set(nSet.getIds()), existE=new Set(eSet.getIds());
  const newNode=nodes.filter(n=>!existN.has(n.id)).map(n=>({...nodeStyle(n),_isNew:true}));
  const newEdge=edges.map(edgeStyle).filter(e=>!existE.has(e.id));
  if(newNode.length){
    // 新节点先挂在中心附近再弹开，形成"生长"动画
    newNode.forEach(n=>{ n.x=(Math.random()-0.5)*180; n.y=(Math.random()-0.5)*180; });
    nSet.add(newNode);
    newNode.forEach(n=>setTimeout(()=>nSet.update({id:n.id,_isNew:false}),50));
  }
  if(newEdge.length) eSet.add(newEdge);
}

async function loadGraph(){ await syncGraph(); }
async function refreshLoop(){ await syncGraph(); }

async function syncGraph(){
  try{
    const res=await fetch('/api/graph').then(r=>r.json());
    const nodes=Object.values(res.nodes||{}), edges=res.edges||[];
    const sig=Object.keys(res.nodes||{}).length+'_'+edges.length;
    if(sig===lastGraphSig) return;
    lastGraphSig=sig;
    updateStats(nodes,edges);
    if(!network) initGraph(nodes,edges); else diffUpdate(nodes,edges);
  }catch(e){}
}

async function doSearch(){
  const q=document.getElementById('q').value.trim();
  if(!q)return;
  const box=document.getElementById('sres');
  box.innerHTML='<div class="loading"><span class="spin"></span>检索中...</div>';
  try{
    const d=await fetch('/api/search?q='+encodeURIComponent(q)+'&k=8').then(r=>r.json());
    const rs=d.results||[];
    if(!rs.length){box.innerHTML='<div class="empty">没有找到相关内容</div>';return;}
    box.innerHTML=rs.map(r=>`<div class="card">
      <div class="cmeta"><span class="cname">📎 ${r.source||'未知'}</span><span class="cscore">相似度 ${(1-(r.score||0)).toFixed(3)}</span></div>
      <div class="ctext">${(r.text||'').substring(0,450).replace(/</g,'&lt;')}</div></div>`).join('')
      +`<div style="text-align:center;padding:14px;color:#5c728a;font-size:12.5px">共 ${rs.length} 条 · 耗时 ${d.elapsed_ms||'-'}ms</div>`;
  }catch(e){box.innerHTML='<div class="empty">检索失败：'+e.message+'</div>';}
}

async function loadDocs(){
  const box=document.getElementById('doclist');
  try{
    const d=await fetch('/api/stats').then(r=>r.json());
    const list=d.source_list||[];
    if(!list.length){box.innerHTML='<div class="empty">还没有入库文档</div>';return;}
    box.innerHTML=`<table><thead><tr><th style="width:60px">#</th><th>文档路径</th></tr></thead><tbody>`
      +list.map((s,i)=>`<tr><td style="color:#5c728a">${i+1}</td><td>${s}</td></tr>`).join('')
      +`</tbody></table><div style="text-align:center;padding:16px;color:#5c728a;font-size:12.5px">共 ${d.sources||0} 份文档 · ${d.chunks||0} 个知识块</div>`;
  }catch(e){box.innerHTML='<div class="empty">加载失败</div>';}
}

loadMiniStats();
syncGraph();
setInterval(syncGraph, 5000);      // 每5秒拉取图谱变化
setInterval(loadMiniStats, 20000); // 每20秒更新统计
document.addEventListener('visibilitychange',()=>{ if(!document.hidden) syncGraph(); });
</script></body></html>'''

@app.route('/graph')
def graph_page():
    from flask import send_file
    return send_file(os.path.join(BASE,'graph_page.html'))

@app.route('/')
def index():
    return render_template_string(PAGE)

@app.route('/api/graph')
def api_graph():
    return jsonify(wc.load_graph())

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
        k = int(request.args.get('k', 8))
    except (TypeError, ValueError):
        return jsonify({'ok': False, 'error': 'k 必须是整数'}), 400
    if not q:
        return jsonify({'results': []})
    if len(q) > 200 or not (1 <= k <= 50):
        return jsonify({'ok': False, 'error': '参数非法'}), 400
    t = time.time()
    r = wiki.search(q, k)
    return jsonify({'query': q, 'results': r, 'elapsed_ms': round((time.time()-t)*1000, 1)})

if __name__=='__main__':
    app.run(host=config.HOST, port=config.PORT, threaded=True)
