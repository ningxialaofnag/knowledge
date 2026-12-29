/* 知识中枢 · 连续聚焦知识宇宙（2026-12-15 v2.1）
 *
 * 参考视频不是「一个页面里堆满所有星团与连梁」，而是同一个宇宙的三档焦距：
 *   L0 深空总览：中心核、多层引力轨道、五个沿轨道运行的星团；连梁只留 .10 弱提示，
 *                  星团标签默认收起，悬停/聚焦星团时才浮出。
 *   L1 星团引力场：一个星团被拉离轨道并放大，一根连梁点亮，扇形光丝从星团根节点展开。
 *   L2 星团内部：文档星团成为局部中心，文档星体沿局部轨道排布，超过上限自动聚合。
 *
 * 三档不是三张独立页面：所有星团和核心共用一份 state，位置、比例、透明度连续插值；
 * 页面切换时轨道/星团/光丝/核心同帧形变。图例/统计/分析/问答默认收在观测侧栏里。
 *
 * 运行方式：
 *   ?view=overview|focus|library  直接落在一帧
 *   ?cluster=topics               聚焦页默认选中星团（文档库固定进入 documents 内部）
 *   ?quality=high|mid|low         锁画质（默认自适应降级）
 *   ?paused=1                     进场即暂停
 * 控制台 API：window.__KHUniverse
 */
(function () {
  'use strict';
  var K = window.KHMotion;
  var W = 1440, H = 900;
  var TAU = Math.PI * 2;

  var stage = document.getElementById('stage');
  var canvas = document.getElementById('space');
  var ctx = canvas.getContext('2d');
  var STAGE_SCALE = 1;
  var EMBED_LAYOUT = null;
  var dpr = Math.min(window.devicePixelRatio || 1, 1.5);
  canvas.width = W * dpr; canvas.height = H * dpr;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

  /* 运行页要嵌进主站内容区（宽度/高度都小于设计稿 1440×900）。舞台本身仍按
    设计稿的 1440×900 画，统一用一个 transform 等比缩到能完整放下；这样所有
     手绘坐标、命中圈和光丝锚点都不用重算（指针坐标按同一比例还原）。 */
  function fitStage() {
    var embed = document.documentElement.classList.contains('embed');
    var scale;
    if (embed && window.innerWidth > 900) {
      /* S-739：桌面嵌入改成「等比铺满」内容区（cover），不再为了完整放下
         1440×900 而在顶部/底部留下上百像素空白。铺满后只会裁到舞台两侧的
         空白边，左栏/图卡/右栏的几何仍按可见区域由 layoutEmbedStage 计算。 */
      scale = Math.max(window.innerWidth / W, window.innerHeight / H);
    } else {
      scale = Math.min(window.innerWidth / W, window.innerHeight / H);
    }
    if (!isFinite(scale) || scale <= 0) scale = 1;
    STAGE_SCALE = scale;
    stage.style.transformOrigin = '50% 50%';
    stage.style.transform = 'scale(' + scale + ')';
    /* 只给界面文字用：CSS 按同一比例反向放大菜单字号，舞台和图形坐标不变。 */
    stage.style.setProperty('--ui-scale', String(scale));
    layoutEmbedStage();
  }

  /* S-738/S-739：嵌入浅色外壳时，舞台按 1440×900 等比铺满内容区（cover），
     右侧面板/左栏/图卡几何按可见内容区的「真实 CSS 像素」重算并写进 CSS 变量：
       - 右栏宽度 272~336 CSS px（随内容区宽度伸缩）；
       - 图卡占据左栏与右栏之间剩余空间，高度用满内容区（上下只留导航与底栏位置）；
       - 面板/左栏文字用 --ui-scale 反比例放大，落到屏幕上是正常 12~13px；
       - 舞台被裁边时（offX/offY 为负），顶部导航、面包屑、底部按钮按可见边缘换算，
         不会跑到视口外或被图框压住。 */
  function layoutEmbedStage() {
    var de = document.documentElement;
    if (!de.classList.contains('embed')) { EMBED_LAYOUT = null; return; }
    var w = window.innerWidth, h = window.innerHeight;
    if (w <= 900) { EMBED_LAYOUT = null; return; }
    var s = STAGE_SCALE || 1;
    var offX = (w - W * s) / 2, offY = (h - H * s) / 2;
    var pad = 16, gap = 14;
    var leftW = Math.max(196, Math.min(246, w * 0.19));
    var rightW = Math.max(272, Math.min(336, w * 0.29));
    /* 以下 topCss/bottomCss/crumbCss/navCss/footCss 都是「可见内容区里的 CSS 像素」，
       再按 (x - offX) / s 换算回 1440×900 舞台坐标写进变量。 */
    var xInset = Math.max(pad, offX + 6);
    var topCss = 100;
    var bottomCss = 62;
    var navCss = 12, crumbCss = 60, footCss = 24;
    var frameL = (xInset - offX + leftW + gap) / s;
    var frameR = (xInset - offX + rightW + gap) / s;
    var frameT = Math.max(6, (topCss - offY) / s);
    var frameB = Math.max(6, (bottomCss - offY) / s);
    if (frameL < 6) frameL = 6;
    if (frameR < 6) frameR = 6;
    if (W - frameL - frameR < 200) {
      frameL = Math.max(6, Math.min(frameL, W * 0.32));
      frameR = Math.max(6, Math.min(frameR, W * 0.36));
    }
    EMBED_LAYOUT = {
      scale: s,
      frame: { x: frameL, y: frameT, w: Math.max(120, W - frameL - frameR), h: Math.max(120, H - frameT - frameB) }
    };
    function v(name, val) { stage.style.setProperty(name, val.toFixed(2) + 'px'); }
    v('--frame-left', frameL);
    v('--frame-right', frameR);
    v('--frame-top', frameT);
    v('--frame-bottom', frameB);
    v('--left-x', Math.max(4, (xInset - offX) / s));
    v('--left-w', leftW / s);
    v('--panel-w', rightW / s);
    v('--panel-r', Math.max(4, (xInset - offX) / s));
    v('--panel-t', frameT);
    v('--panel-b', frameB);
    v('--tools-r', (xInset - offX + rightW + gap + 12) / s);
    v('--tools-t', frameT + 12 / s);
    v('--foot-l', frameL);
    v('--foot-b', Math.max(4, (footCss - offY) / s));
    v('--crumb-t', Math.max(4, (crumbCss - offY) / s));
    v('--nav-t', Math.max(4, (navCss - offY) / s));
  }

  var CLUSTERS = window.KH_CLUSTERS;
  var BY_ID = window.KH_BY_ID;
  /* 在设计稿的假星座之上不再直接开场：先把每团缩成一个等待点，等真实
     /api/nebula 节点到了再换成本地真实子图。避免用户先看到一轮假星星。 */
  function relPlaceholderGraph() {
    return { nodes: [[0, 0]], edges: [], root: 0, meta: [] };
  }
  CLUSTERS.forEach(function (c) { c.graph = relPlaceholderGraph(); });
  var scene = K.createScene(W, H, CLUSTERS);
  var body = document.body;
  var CARD_IDS = CLUSTERS.map(function (c) { return c.id; });

  /* 真实关系图谱的数据（/api/nebula）。L1 不再画手绘星座：每一颗星是真实节点，
     每一条线是带类型的真实关系。 */
  var REL = {
    loaded: false, loading: false, error: '',
    nodes: [], byId: {}, links: [], adj: {}, types: [], counts: {}, meta: {},
    maxDeg: 1, maxW: 1, minX: 0, maxX: 0, minY: 0, maxY: 0,
    display: { desktop: null, mobile: null },
    cam: { desktop: null, mobile: null },
    hubs: { desktop: [], mobile: [] },
    selectedId: null, hoverId: null, outside: null,
    typeFocus: null, edgeFocus: null, routeCluster: null, note: '',
    search: { q: '', items: [], total: 0, loading: false, error: '', done: false },
    docs: {}, readerOpen: false, revealAt: 0,
    sig: '', ts: 0, lastSync: 0, pollTimer: null, kpagesTimer: null,
    byDegree: [], cruise: false, cruiseStops: null, cruiseIdx: 0, cruisePhase: 'hold',
    cruiseT: 0, cruiseCur: null, cruiseFrom: null, cruiseTo: null, cruiseIdx2: 0,
    growth: null, pendingSelect: null, pendingSelectMobile: false,
    kpagesRaw: [], kpagesSig: '',
    displayLimit: 150, displayLimitMobile: 90
  };
  /* S-738：默认只画可读的小子图（约 150 节点 / 300 线），不再把 800+ 点全摊上来；
     其余节点经搜索、点邻居或「显示更多节点」查看。 */
  var REL_DEFAULT_NODES = 150;
  var REL_MORE_STEP = 150;
  var REL_DEFAULT_LINKS = 300;
  var REL_DEFAULT_NODES_MOBILE = 90;
  var REL_MORE_STEP_MOBILE = 90;
  var REL_DEFAULT_LINKS_MOBILE = 150;
  /* 总览 / 文档星团也有自己的镜头：浅色外壳里的深色图卡、缩放、平移和巡航。
     切换页签时重置，避免回到关系图时停在上一处缩放。 */
  var STAR = {
    view: 'overview',
    cam: { desktop: null, mobile: null },
    cruise: false, stops: null, idx: 0, phase: 'hold', t: 0,
    cur: null, from: null, to: null, idx2: 0,
    drag: null, suppressClickUntil: 0
  };
  var STAR_HOVER = null;
  /* 五团是信息架构，不是图谱类型；点进星团时高亮对应类型的真实节点。 */
  var REL_CLUSTER_TYPES = {
    topics: ['concept'],
    sources: ['source'],
    documents: ['source'],
    conversations: ['conversation', 'idea', 'decision']
  };
  var REL_TYPE_NAMES = {
    entity: '实体', concept: '概念', source: '文档',
    conversation: '对话', idea: '想法', decision: '决策'
  };
  var REL_EDGE_NAMES = {
    mentions: '提到', co_occur: '共现', related: '相关', same_as: '同义',
    decided: '决定', proposed: '提议', contains: '包含'
  };
  var REL_EDGE_COLORS = {
    mentions: '#8fb6ee', co_occur: '#b7c2d2', related: '#c7b2ff', same_as: '#8fdcf0',
    '包含': '#f2d18a', '属于': '#f2d18a', '负责': '#f0a8be', '依据': '#c9beff',
    '实施': '#9bd28f', '引用': '#86d6d0', '产生': '#e2b18a', '依赖': '#f2d18a',
    '支撑': '#f2d18a', '演进': '#9bd28f', '对立': '#f08a8a', '涉及': '#c2b8ff',
    '建设': '#f2d18a', '提交': '#c9beff'
  };
  /* 对称关系不画单向箭头；其余关系按数据里的 from → to 画方向。
     这些类型来自图谱构建：共现/相关/同义/对立没有“谁指向谁”的本体方向。 */
  var REL_SYMMETRIC_EDGES = {
    co_occur: 1, related: 1, same_as: 1,
    '共现': 1, '相关': 1, '同义': 1, '对立': 1
  };

  function searchParams() { try { return new URLSearchParams(location.search); } catch (e) { return { get: function () { return null; } }; } }
  function parseLocation() {
    var p = searchParams();
    var v = p.get('view');
    if (!v) {
      var h = (location.hash || '').replace(/^#/, '');
      v = (h === 'overview' || h === 'focus' || h === 'library') ? h : 'focus';
    }
    if (v !== 'overview' && v !== 'focus' && v !== 'library') v = 'overview';
    var c = p.get('cluster');
    if (!BY_ID[c]) c = null;
    return { view: v, cluster: c };
  }

  /* 子路径前缀由服务端按 X-Forwarded-Prefix 统一改写，前端只写根路径；
     这样不会和已改写的 '/prefix/api/...' 再叠加一次。同源 fetch 保留 Cookie。 */
  function apiGet(path) {
    return fetch(path, { cache: 'no-store', credentials: 'same-origin' })
      .then(function (r) {
        if (!r.ok) throw new Error('HTTP ' + r.status);
        return r.json();
      });
  }

  var loc = parseLocation();
  var currentView = loc.view;
  /* 文库在这个稿子里就是「文档星团内部」，不是另一张全局页面。 */
  var selected = currentView === 'library' ? 'documents' : (loc.cluster || 'topics');
  if (currentView === 'focus' && loc.cluster) {
    REL.routeCluster = loc.cluster;
    REL.typeFocus = relTypesForCluster(loc.cluster);
    REL.note = relNoteForCluster(loc.cluster);
  }

  var qOverride = searchParams().get('quality');
  var qualityLocked = qOverride === 'high' || qOverride === 'mid' || qOverride === 'low';
  var quality = qualityLocked ? qOverride : 'high';
  document.documentElement.dataset.quality = quality;

  /* 减少动效是显式开关：开启后运动时间降到 0.24x、尾迹/光丝脉冲简化，
   * 但镜头插值仍按统一时长走完，需要冻结画面时另用「暂停」。 */
  var osReduced = !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  var reducedMotion = osReduced || searchParams().get('reduce') === '1';
  var paused = searchParams().get('paused') === '1';
  var liveStats = null;
  var TRANSITION_MS = 1150;
  var motionTime = 0;
  var coreFlare = 0;
  var needsRedraw = true;
  var readySignaled = false;
  var lastFrameTime = performance.now();
  var bootTime = lastFrameTime;
  var transition = null;
  var state = null;

  /* 手机竖屏星图：固定 360×500 设计坐标，不缩放桌面 1440×900 舞台。
     位置、核心、轨道都用同一套 scene 绘制，手机和电脑看到的是同一批星团。 */
  var MW = 360, MH = 500;
  var M_CORE = { x: 180, y: 238 };
  var M_POS = {
    documents:     { x: 76,  y: 112, labelY: 148 },
    conversations: { x: 284, y: 112, labelY: 148 },
    sources:       { x: 66,  y: 305, labelY: 341 },
    topics:        { x: 294, y: 305, labelY: 341 },
    knowledge:     { x: 180, y: 405, labelY: 445 }
  };
  var mCanvas = null, mCtx = null, mDpr = 1;
  var mScene = null, mState = null, mTransition = null;
  var mMobileKey = '', mMobileDraws = 0;

  function cssRgb(c) { return 'rgb(' + c[0] + ',' + c[1] + ',' + c[2] + ')'; }
  function rgba(c, a) { return 'rgba(' + c[0] + ',' + c[1] + ',' + c[2] + ',' + a + ')'; }

  /* ── 引力轨道 ─────────────────────────────────────────────────────
   * 五个星团不是任意摆位，各自挂在一条椭圆轨道上；核心固定，轨道缓慢进动，
   * 星团沿轨道做小幅、不同周期的缓慢漂移（内外轨速度不同）。
   */
  var CORE = { x: 760, y: 500 };
  var TRACKS = {
    documents:     { rx: 470, ry: 170, rot: -.14, angle: 3.02, swing: .20, speed: .082, phase: .30 },
    conversations: { rx: 470, ry: 205, rot: -.22, angle: -1.42, swing: .14, speed: .098, phase: 1.20 },
    knowledge:     { rx: 520, ry: 230, rot: -.10, angle: -.28, swing: .13, speed: .068, phase: 2.10 },
    topics:        { rx: 430, ry: 205, rot: -.18, angle: .60, swing: .16, speed: .090, phase: 4.00 },
    sources:       { rx: 510, ry: 205, rot: -.08, angle: 2.18, swing: .15, speed: .074, phase: 5.10 }
  };
  /* 标签落在星团外侧，避开上方标题和彼此重叠 */
  var TAG_OFFSET = {
    documents: [76, 74], conversations: [82, -62], knowledge: [-92, 64],
    topics: [72, 76], sources: [-78, 70]
  };
  var BEAM_BEND = { documents: -20, conversations: 11, knowledge: 8, sources: -14, topics: 18 };
  /* 总览时连梁只做弱提示；进入 L1 聚焦后才把选中那根提到 .84。 */
  var BEAM_BASE = .10;
  var BEAM_HOVER = .22;
  /* L2 文档星体：挂在文档星团的外层局部轨道上，超过上限自动聚合。 */
  var DOC_ORBIT = { cx: 330, cy: 500, rx: 595, ry: 173, rot: -.12, start: -1.12, end: 1.06 };
  var DOC_LIMIT = { high: 6, mid: 6, low: 4 };

  function trackPos(id, t) {
    var tr = TRACKS[id];
    if (!tr) return { x: CORE.x, y: CORE.y };
    var a = tr.angle + Math.sin(t * tr.speed + tr.phase) * tr.swing;
    var ex = Math.cos(a) * tr.rx, ey = Math.sin(a) * tr.ry;
    var cr = Math.cos(tr.rot), sr = Math.sin(tr.rot);
    return { x: CORE.x + ex * cr - ey * sr, y: CORE.y + ex * sr + ey * cr };
  }

  /* ── 场景状态 ─────────────────────────────────────────────────────
   * 一次镜头切换只改这一份 state；canvas 上的核心、轨道、星团、连梁、光丝
   * 都从这份状态里取坐标，所以它们一起放大、一起收拢，而不是页面叠加。
   */
  function makeTarget(view, sel) {
    var t = {
      core: { x: 760, y: 500, scale: 1, opacity: 1 },
      orbitAlpha: 1, beam: 0, fanAlpha: 0, localOrbit: 0, clusters: {}
    };
    if (view === 'overview') {
      t.beam = 1;
      CLUSTERS.forEach(function (c) {
        var p = trackPos(c.id, motionTime);
        t.clusters[c.id] = {
          x: p.x, y: p.y, scale: .82, opacity: 1, highlight: 0,
          bend: BEAM_BEND[c.id] || 0, strength: BEAM_BASE, weight: scene.modelFor(c.id).weight
        };
      });
    } else if (view === 'focus') {
      t.core = { x: 96, y: 470, scale: .84, opacity: .96 };
      t.orbitAlpha = .64;
      t.beam = 1; t.fanAlpha = 1;
      CLUSTERS.forEach(function (c) {
        var chosen = c.id === sel;
        if (chosen) {
          t.clusters[c.id] = {
            x: 360, y: 470, scale: 1.58, opacity: 1, highlight: 1,
            bend: -6, strength: .84, weight: scene.modelFor(c.id).weight
          };
        } else {
          /* 其它星团退回自己的轨道并淡出：这一档只留一个星团的引力场。 */
          var p = trackPos(c.id, motionTime);
          t.clusters[c.id] = {
            x: p.x, y: p.y, scale: .12, opacity: 0, highlight: 0,
            bend: 0, strength: 0, weight: scene.modelFor(c.id).weight
          };
        }
      });
    } else {
      /* 文档星团内部：共享核心退到画面外，文档星团本身成为局部中心。 */
      t.core = { x: -560, y: 470, scale: .96, opacity: 0 };
      t.orbitAlpha = 0; t.beam = 0; t.fanAlpha = 0; t.localOrbit = .86;
      CLUSTERS.forEach(function (c) {
        if (c.id === 'documents') {
          t.clusters[c.id] = {
            x: 330, y: 500, scale: 2.10, opacity: 1, highlight: .52,
            bend: 0, strength: 0, weight: scene.modelFor(c.id).weight
          };
        } else {
          t.clusters[c.id] = {
            x: 720, y: 470, scale: .12, opacity: 0, highlight: 0,
            bend: 0, strength: 0, weight: scene.modelFor(c.id).weight
          };
        }
      });
    }
    return t;
  }

  function cloneState(s) {
    var out = {
      core: { x: s.core.x, y: s.core.y, scale: s.core.scale, opacity: s.core.opacity },
      orbitAlpha: s.orbitAlpha, beam: s.beam, fanAlpha: s.fanAlpha,
      localOrbit: s.localOrbit, clusters: {}
    };
    CARD_IDS.forEach(function (id) {
      var c = s.clusters[id];
      out.clusters[id] = {
        x: c.x, y: c.y, scale: c.scale, opacity: c.opacity, highlight: c.highlight,
        bend: c.bend, strength: c.strength, weight: c.weight
      };
    });
    return out;
  }
  function lerpState(a, b, t) {
    /* 离场比入场更快：光丝/连梁/局部轨道先收，回到总览时不会压在新镜头上。 */
    var beamT = b.beam < a.beam ? t * t : t;
    var fanT = b.fanAlpha < a.fanAlpha ? t * t : t;
    var localT = b.localOrbit < a.localOrbit ? t * t : t;
    var out = {
      core: {
        x: K.lerp(a.core.x, b.core.x, t), y: K.lerp(a.core.y, b.core.y, t),
        scale: K.lerp(a.core.scale, b.core.scale, t), opacity: K.lerp(a.core.opacity, b.core.opacity, t)
      },
      orbitAlpha: K.lerp(a.orbitAlpha, b.orbitAlpha, t),
      beam: K.lerp(a.beam, b.beam, beamT), fanAlpha: K.lerp(a.fanAlpha, b.fanAlpha, fanT),
      localOrbit: K.lerp(a.localOrbit, b.localOrbit, localT), clusters: {}
    };
    CARD_IDS.forEach(function (id) {
      var p = a.clusters[id], q = b.clusters[id];
      out.clusters[id] = {
        x: K.lerp(p.x, q.x, t), y: K.lerp(p.y, q.y, t), scale: K.lerp(p.scale, q.scale, t),
        opacity: K.lerp(p.opacity, q.opacity, t), highlight: K.lerp(p.highlight, q.highlight, t),
        bend: K.lerp(p.bend, q.bend, t), strength: K.lerp(p.strength, q.strength, t),
        weight: q.weight
      };
    });
    return out;
  }

  function startTransition(target, duration) {
    var from = cloneState(state);
    var to = cloneState(target);
    transition = { from: from, to: to, start: performance.now(), duration: duration || TRANSITION_MS };
    state = from;
    needsRedraw = true;
  }
  function updateTransition(now) {
    if (!transition) return;
    var t = Math.max(0, Math.min(1, (now - transition.start) / transition.duration));
    var e = t < .5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
    if (t >= 1) {
      state = transition.to;
      transition = null;
      needsRedraw = true;
    } else {
      state = lerpState(transition.from, transition.to, e);
    }
  }

  /* 总览下星团沿自己的轨道缓慢漂移；切换镜头时不干预插值。 */
  function applyAmbientDrift() {
    if (!state || currentView !== 'overview' || transition) return;
    CLUSTERS.forEach(function (c) {
      var p = trackPos(c.id, motionTime);
      var s = state.clusters[c.id];
      s.x = p.x; s.y = p.y;
      s.scale = .82; s.opacity = 1;
      s.highlight = 0; s.bend = BEAM_BEND[c.id] || 0; s.strength = BEAM_BASE;
    });
  }

  /* 每个星团脚下自己的引力轨道：整圈极暗，星团身后一段渐亮的运动尾迹。
   * 这层只属于总览，让「星团在轨道上」不再靠装饰圆环暗示。 */
  function drawClusterTracks(s) {
    if (!s || s.orbitAlpha <= .02) return;
    ctx.save();
    ctx.globalCompositeOperation = 'lighter';
    ctx.lineCap = 'round';
    CARD_IDS.forEach(function (id) {
      var tr = TRACKS[id], cs = s.clusters[id];
      if (!tr || cs.opacity <= .01) return;
      var c = BY_ID[id].climate ? BY_ID[id].climate.halo : [255, 215, 145];
      var ang = tr.angle + Math.sin(motionTime * tr.speed + tr.phase) * tr.swing;
      var op = cs.opacity * s.orbitAlpha;
      ctx.strokeStyle = rgba(c, .050 * op);
      ctx.lineWidth = .58;
      ctx.beginPath(); ctx.ellipse(CORE.x, CORE.y, tr.rx, tr.ry, tr.rot, 0, TAU); ctx.stroke();
      /* 减少动效：只留整圈静态提示，不再画跟随星团的亮尾迹。 */
      if (!reducedMotion) {
        ctx.strokeStyle = rgba(c, .19 * op);
        ctx.lineWidth = 1.0;
        ctx.beginPath(); ctx.ellipse(CORE.x, CORE.y, tr.rx, tr.ry, tr.rot, ang - .36, ang + .04); ctx.stroke();
        ctx.strokeStyle = rgba([255, 246, 224], .19 * op);
        ctx.lineWidth = .45;
        ctx.beginPath(); ctx.ellipse(CORE.x, CORE.y, tr.rx, tr.ry, tr.rot, ang - .12, ang + .03); ctx.stroke();
      }
    });
    ctx.restore();
  }

  /* ── DOM：星团标签、聚焦导轨、聚焦列表 ─────────────────────────── */
  var hoverVals = {};
  CARD_IDS.forEach(function (id) { hoverVals[id] = 0; });
  var hoveredCluster = null;
  var hoverSource = null;
  var hoveredDocKey = null;

  function setHover(source, id) {
    if (!BY_ID[id]) return;
    var prev = hoveredCluster;
    if (!source || source.indexOf('doc-') !== 0) hoveredDocKey = null;
    hoverSource = source;
    hoveredCluster = id;
    if (prev !== id && prev && tagEls[prev]) tagEls[prev].classList.remove('is-hovered');
    if (tagEls[id]) tagEls[id].classList.add('is-hovered');
    updateDocLinked();
    needsRedraw = true;
  }
  function clearHover(source) {
    if (hoverSource !== source) return;
    if (source && source.indexOf('doc-') === 0) hoveredDocKey = null;
    if (hoveredCluster && tagEls[hoveredCluster]) tagEls[hoveredCluster].classList.remove('is-hovered');
    hoverSource = null;
    hoveredCluster = null;
    updateDocLinked();
    needsRedraw = true;
  }
  function updateDocLinked() {
    Array.prototype.forEach.call(document.querySelectorAll('.doc-node'), function (el) {
      el.classList.toggle('is-linked', !!hoveredDocKey && el.getAttribute('data-doc-key') === hoveredDocKey);
    });
  }

  var tagsRoot = document.getElementById('cluster-tags');
  tagsRoot.innerHTML = CLUSTERS.map(function (c) {
    var root = c.climate ? c.climate.root : [242, 209, 138];
    return '<button class="cluster-tag" type="button" data-cluster="' + c.id + '" style="--cc:' + cssRgb(root) + '" ' +
      'aria-label="聚焦 ' + c.name + '，' + c.countText + ' ' + c.unit + '">' +
      '<i class="ct-dot"></i><span class="ct-name">' + c.name + '</span><span class="ct-count">' + c.countText + '</span></button>';
  }).join('');
  var tagEls = {};
  CARD_IDS.forEach(function (id) { tagEls[id] = tagsRoot.querySelector('.cluster-tag[data-cluster="' + id + '"]'); });

  var railRoot = document.getElementById('cluster-rail');
  var railEls = {};
  if (railRoot) {
    railRoot.innerHTML = CLUSTERS.map(function (c) {
      var root = c.climate ? c.climate.root : [242, 209, 138];
      return '<button class="rail-item" type="button" data-cluster="' + c.id + '" style="--cc:' + cssRgb(root) + '" aria-pressed="false">' +
        '<i class="rail-dot"></i><span class="rail-name">' + c.name + '</span><span class="rail-count">' + c.countText + '</span></button>';
    }).join('');
    CARD_IDS.forEach(function (id) { railEls[id] = railRoot.querySelector('.rail-item[data-cluster="' + id + '"]'); });
  }

  function updateFocusCopy() {
    var c = BY_ID[selected] || BY_ID.topics;
    var crumbName = document.getElementById('focus-crumb-name');
    var crumbEn = document.getElementById('focus-crumb-en');
    if (currentView === 'focus') {
      if (crumbName) crumbName.textContent = '关系图谱';
      if (crumbEn) crumbEn.textContent = 'L1 · 真实关系';
    } else {
      if (crumbName) crumbName.textContent = c.name;
      if (crumbEn) crumbEn.textContent = 'L1 · ' + c.en;
    }
    document.title = currentView === 'overview' ? '知识中枢 · 知识星图' :
      currentView === 'focus' ? '关系图谱 · 知识中枢' : '文档库 · 星团内部 · 知识中枢';
  }
  function updateRailUI() {
    CARD_IDS.forEach(function (id) {
      var el = railEls[id];
      if (!el) return;
      var on = id === selected;
      el.classList.toggle('is-selected', on);
      el.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
  }
  CARD_IDS.forEach(function (id) {
    var el = railEls[id];
    if (!el) return;
    el.addEventListener('click', function () {
      if (currentView === 'overview') openCluster(id, 'push');
      else selectCluster(id);
    });
  });

  function seedOf(str) {
    var h = 2166136261;
    for (var i = 0; i < str.length; i++) { h ^= str.charCodeAt(i); h = Math.imul(h, 16777619); }
    return h >>> 0;
  }

  var fanList = document.getElementById('fan-list');
  var fanItemsFor = null;
  var fanTargets = [];
  var fanBends = [];
  var fanBendFrom = null, fanBendTo = null, fanBendStart = 0;
  var fanBendDur = 700;
  var fanSeed = 0;
  var fanBulletsCache = [];
  var fanGhost = null;
  var fanSwitchStart = 0;
  var clusterSwitchFrom = null;

  /* 聚焦内切换星团时，旧光丝先按原锚点干净淡出，再让新光丝从新星团起身；
   * 两段不重叠，避免旧线残留或新线瞬移。 */
  function captureFanGhost() {
    if (!fanTargets.length || !fanItemsFor || fanItemsFor !== selected) return;
    fanGhost = {
      id: selected, targets: fanTargets.slice(), bends: fanBends.slice(),
      seed: fanSeed, start: performance.now()
    };
    fanSwitchStart = performance.now();
  }

  function buildFanItems(id) {
    var items = window.KH_FOCUS_ITEMS[id] || window.KH_TOPICS;
    var by = BY_ID[id] || BY_ID.topics;
    if (!fanList) {
      fanItemsFor = id;
      fanBulletsCache = [];
      fanTargets = [];
      return;
    }
    fanList.innerHTML = '<div class="fan-list-head"><b>' + by.name + '</b> 的引力场<em>TOP 9 · SELECT A RELATION</em></div>' +
      items.map(function (t) {
        return '<div class="fan-row"><i class="fan-bullet"></i><div class="fan-copy"><div class="fan-title">' + t.title + '</div><div class="fan-meta">' + t.meta + '</div></div></div>';
      }).join('');
    fanList.setAttribute('aria-label', by.name + '下的内容');
    fanItemsFor = id;
    fanBulletsCache = Array.prototype.slice.call(fanList.querySelectorAll('.fan-bullet'));
    if (fanBulletsCache.length && fanBulletsCache[0].animate) {
      fanBulletsCache.forEach(function (b, i) {
        var row = b.parentNode;
        row.animate([
          { opacity: 0, transform: 'translateX(10px)' },
          { opacity: 1, transform: 'translateX(0)' }
        ], { duration: 360, delay: i * 32, easing: 'cubic-bezier(.22,.8,.22,1)', fill: 'backwards' });
      });
    }
  }

  function fanBendTargets(id) {
    var r = K.rng(seedOf(id) || 3);
    var out = [];
    for (var i = 0; i < 9; i++) out.push((r() * 2 - 1) * 9);
    return out;
  }

  function measureFanTargets() {
    if (!stage) return;
    var sr = stage.getBoundingClientRect();
    if (!sr.width || !fanBulletsCache.length) return;
    var sx = sr.width / W, sy = sr.height / H;
    fanTargets = fanBulletsCache.map(function (el) {
      var r = el.getBoundingClientRect();
      return { x: (r.left - sr.left + r.width / 2) / sx,
               y: (r.top - sr.top + r.height / 2) / sy };
    });
  }

  function materializeSelection(id) {
    if (!BY_ID[id]) return;
    selected = id;
    updateRailUI();
    updateFocusCopy();
    if (fanItemsFor !== id) {
      var fromBends = fanBends.length ? fanBends.slice() : null;
      buildFanItems(id);
      measureFanTargets();
      fanBendFrom = fromBends;
      fanBendTo = fanBendTargets(id);
      fanBendStart = performance.now();
      if (!fromBends) {
        fanBendFrom = fanBendTo.slice();
        fanBendStart = 0;
        fanBends = fanBendTo.slice();
      }
    }
    fanSeed = seedOf(id) % 997;
    needsRedraw = true;
  }

  function selectCluster(id) {
    if (!BY_ID[id] || id === selected) return;
    if (currentView === 'focus') {
      applyView('focus', { cluster: id, history: 'replace' });
    } else {
      materializeSelection(id);
    }
    needsRedraw = true;
  }

  function updateFanBends(now) {
    if (!fanBendTo) return;
    if (!fanBendFrom || !fanBendStart || now <= fanBendStart) {
      fanBends = fanBendTo.slice();
    } else {
      var t = Math.max(0, Math.min(1, (now - fanBendStart) / fanBendDur));
      var e = 1 - Math.pow(1 - t, 3);
      fanBends = fanBendTo.map(function (v, i) { return K.lerp(fanBendFrom[i], v, e); });
    }
  }

  /* ── 标签跟随星团 ───────────────────────────────────────────────── */
  function syncTags() {
    if (!state) return;
    CARD_IDS.forEach(function (id) {
      var el = tagEls[id];
      if (!el) return;
      var s = state.clusters[id];
      var off = TAG_OFFSET[id] || [0, 72];
      el.style.left = (s.x + off[0]) + 'px';
      el.style.top = (s.y + off[1]) + 'px';
    });
  }
  CARD_IDS.forEach(function (id) {
    var el = tagEls[id];
    el.addEventListener('pointerenter', function () { setHover('tag', id); });
    el.addEventListener('pointerleave', function () { clearHover('tag'); });
    el.addEventListener('focus', function () { setHover('tag', id); });
    el.addEventListener('blur', function () { clearHover('tag'); });
    el.addEventListener('click', function () { openCluster(id, 'push'); });
  });

  /* ── 画布命中：总览点星团进聚焦，聚焦里点星团切星团 ─────────────── */
  function clusterAt(x, y) {
    if (!state || currentView === 'library') return null;
    var best = null, bestD = 1e9;
    CARD_IDS.forEach(function (id) {
      var c = state.clusters[id];
      if (c.opacity < .25) return;
      var rad = Math.max(48, 124 * c.scale);
      var dx = x - c.x, dy = y - c.y;
      var d = Math.sqrt(dx * dx + dy * dy);
      if (d < rad && d < bestD) { bestD = d; best = id; }
    });
    return best;
  }
  function pointerPos(evt) {
    var r = stage.getBoundingClientRect();
    var sx = r.width / W, sy = r.height / H;
    return { x: (evt.clientX - r.left) / sx, y: (evt.clientY - r.top) / sy };
  }
  var relDrag = null;
  var relSuppressClickUntil = 0;
  canvas.addEventListener('pointerdown', function (evt) {
    if (evt.button != null && evt.button !== 0) return;
    if (currentView === 'focus') {
      if (!REL.loaded) return;
      relStopCruise();
      var p = pointerPos(evt), cam = relCameraFor(false);
      relDrag = { id: evt.pointerId, sx: p.x, sy: p.y, cx: cam.cx, cy: cam.cy, moved: false };
      try { canvas.setPointerCapture(evt.pointerId); } catch (e) { /* 老浏览器 */ }
      return;
    }
    if (!starCameraEnabled()) return;
    starStopCruise();
    var sp = pointerPos(evt), sc = starCameraFor(currentView, false);
    STAR.drag = {
      id: evt.pointerId, sx: sp.x, sy: sp.y, cx: sc.cx, cy: sc.cy,
      eff: sc.base * sc.zoom, moved: false
    };
    try { canvas.setPointerCapture(evt.pointerId); } catch (e) { /* 老浏览器 */ }
  });
  canvas.addEventListener('pointermove', function (evt) {
    if (currentView === 'focus') {
      var p = pointerPos(evt);
      if (relDrag) {
        var dx = p.x - relDrag.sx, dy = p.y - relDrag.sy;
        if (Math.abs(dx) + Math.abs(dy) > 5) relDrag.moved = true;
        if (relDrag.moved) {
          var cam = relCameraFor(false), eff = cam.base * cam.zoom;
          cam.cx = relDrag.cx - dx / eff;
          cam.cy = relDrag.cy - dy / eff;
          REL.hoverId = null;
          hideRelTip();
          canvas.style.cursor = 'grabbing';
          needsRedraw = true;
          return;
        }
      }
      var node = relNodeAt(p.x, p.y, false);
      var newId = node ? node.id : null;
      if (newId !== REL.hoverId) {
        REL.hoverId = newId;
        needsRedraw = true;
      }
      if (newId) showRelTip(node, p); else hideRelTip();
      canvas.style.cursor = newId ? 'pointer' : 'grab';
      return;
    }
    if (STAR.drag) {
      var gp = pointerPos(evt);
      var gdx = gp.x - STAR.drag.sx, gdy = gp.y - STAR.drag.sy;
      if (Math.abs(gdx) + Math.abs(gdy) > 5) STAR.drag.moved = true;
      if (STAR.drag.moved) {
        var gcam = starCameraFor(currentView, false);
        gcam.cx = STAR.drag.cx - gdx / STAR.drag.eff;
        gcam.cy = STAR.drag.cy - gdy / STAR.drag.eff;
        STAR_HOVER = null;
        hideRelTip();
        canvas.style.cursor = 'grabbing';
        starApplyCamera();
        needsRedraw = true;
        return;
      }
    }
    if (currentView === 'library') return;
    var pp = pointerPos(evt);
    if (currentView === 'overview') {
      var raw = pp;
      if (starCameraEnabled()) pp = starScreenToWorld(raw.x, raw.y, false);
      var star = starNodeAt(pp.x, pp.y, false);
      if (star) {
        STAR_HOVER = star;
        setHover('canvas', star.cluster);
        showRelTip(star.meta, raw);
        canvas.style.cursor = 'pointer';
        needsRedraw = true;
        return;
      }
      if (STAR_HOVER) {
        STAR_HOVER = null;
        hideRelTip();
        needsRedraw = true;
      }
    }
    var id = clusterAt(pp.x, pp.y);
    canvas.style.cursor = id ? 'pointer' : '';
    if (id) setHover('canvas', id);
    else if (hoverSource === 'canvas') clearHover('canvas');
  });
  canvas.addEventListener('pointerleave', function () {
    if (currentView === 'focus') {
      REL.hoverId = null;
      hideRelTip();
      if (!relDrag) canvas.style.cursor = '';
      needsRedraw = true;
      return;
    }
    if (currentView === 'overview' && STAR_HOVER) {
      STAR_HOVER = null;
      hideRelTip();
      needsRedraw = true;
    }
    canvas.style.cursor = '';
    if (hoverSource === 'canvas') clearHover('canvas');
  });
  canvas.addEventListener('pointerup', function (evt) {
    if (currentView === 'focus') {
      if (!relDrag || relDrag.id !== evt.pointerId) return;
      var moved = relDrag.moved;
      relDrag = null;
      canvas.style.cursor = 'grab';
      if (moved) relSuppressClickUntil = performance.now() + 140;
      return;
    }
    if (!STAR.drag || STAR.drag.id !== evt.pointerId) return;
    var movedStar = STAR.drag.moved;
    STAR.drag = null;
    canvas.style.cursor = '';
    if (movedStar) STAR.suppressClickUntil = performance.now() + 140;
  });
  canvas.addEventListener('pointercancel', function () {
    if (currentView === 'focus') relDrag = null; else STAR.drag = null;
  });
  canvas.addEventListener('click', function (evt) {
    if (currentView === 'focus') {
      if (performance.now() < relSuppressClickUntil) { relSuppressClickUntil = 0; return; }
      var p = pointerPos(evt);
      var node = relNodeAt(p.x, p.y, false);
      if (node) relSelectNode(node.id, { center: false });
      return;
    }
    if (currentView === 'library') return;
    if (starCameraEnabled() && performance.now() < STAR.suppressClickUntil) {
      STAR.suppressClickUntil = 0;
      return;
    }
    var p2 = pointerPos(evt);
    if (currentView === 'overview') {
      if (starCameraEnabled()) p2 = starScreenToWorld(p2.x, p2.y, false);
      var starHit = starNodeAt(p2.x, p2.y, false);
      if (starHit) {
        if (starHit.meta.kind === 'kpage') starCardOpen(starHit.meta);
        else openGraphNode(starHit.meta.id, false);
        return;
      }
    }
    var id = clusterAt(p2.x, p2.y);
    if (!id) return;
    if (currentView === 'overview') openCluster(id, 'push');
  });
  canvas.addEventListener('wheel', function (evt) {
    if (starCameraEnabled()) {
      evt.preventDefault();
      var sp = pointerPos(evt), sv = starViewport(false), sc = starCameraFor(currentView, false);
      var seff = sc.base * sc.zoom;
      var swx = sc.cx + (sp.x - (sv.x + sv.w / 2)) / seff;
      var swy = sc.cy + (sp.y - (sv.y + sv.h / 2)) / seff;
      var snz = Math.max(.6, Math.min(6, sc.zoom * (evt.deltaY < 0 ? 1.12 : 1 / 1.12)));
      starStopCruise();
      if (snz === sc.zoom) return;
      sc.zoom = snz;
      var sneff = sc.base * snz;
      sc.cx = swx - (sp.x - (sv.x + sv.w / 2)) / sneff;
      sc.cy = swy - (sp.y - (sv.y + sv.h / 2)) / sneff;
      starApplyCamera();
      relUpdateZoomUI();
      needsRedraw = true;
      return;
    }
    if (currentView !== 'focus' || !REL.loaded) return;
    evt.preventDefault();
    var p = pointerPos(evt), v = relViewport(false), cam = relCameraFor(false);
    var eff = cam.base * cam.zoom;
    var wx = cam.cx + (p.x - (v.x + v.w / 2)) / eff;
    var wy = cam.cy + (p.y - (v.y + v.h / 2)) / eff;
    var nz = Math.max(.6, Math.min(6, cam.zoom * (evt.deltaY < 0 ? 1.12 : 1 / 1.12)));
    relStopCruise();
    if (nz === cam.zoom) return;
    cam.zoom = nz;
    var neff = cam.base * nz;
    cam.cx = wx - (p.x - (v.x + v.w / 2)) / neff;
    cam.cy = wy - (p.y - (v.y + v.h / 2)) / neff;
    relUpdateZoomUI();
    relSyncMobileLabels(true);
    REL.hoverId = null;
    hideRelTip();
    needsRedraw = true;
  }, { passive: false });

  /* ── 指标与图表 ─────────────────────────────────────────────────── */
  var chartCanvas = document.getElementById('chart');
  var chartCtx = chartCanvas.getContext('2d');
  var chartW = 336, chartH = 70;
  var chartPoints = [];
  var chartState = null;
  /* 真数据接入后由 setLiveData() 填入最近 30 天每日活跃；为空才退回静态样稿曲线。 */
  var chartRaw = null;

  function sizeChart() {
    var wrap = document.querySelector('.ap-chart-wrap');
    if (!wrap) return;
    chartW = Math.max(1, wrap.clientWidth); chartH = Math.max(1, wrap.clientHeight);
    chartCanvas.width = chartW * dpr; chartCanvas.height = chartH * dpr;
    chartCtx.setTransform(dpr, 0, 0, dpr, 0, 0);
    buildChartPoints();
    drawChart(1);
  }
  function buildChartPoints() {
    if (chartRaw && chartRaw.length >= 2) {
      var max = 0;
      chartRaw.forEach(function (v) { if (v > max) max = v; });
      var n = chartRaw.length;
      chartPoints = chartRaw.map(function (v, i) {
        var ratio = max ? v / max : 0;
        return [i / (n - 1) * chartW,
                chartH - 8 - (0.08 + ratio * 0.82) * (chartH - 18)];
      });
      return;
    }
    var rand = K.rng(7788);
    chartPoints = [];
    for (var i = 0; i <= 32; i++) {
      var val = .11 + .38 * Math.pow(Math.abs(Math.sin(i * .43 + .8)), 1.8) +
        .24 * Math.pow(Math.abs(Math.sin(i * 1.17 + 2.1)), 2.6) + (rand() - .5) * .10;
      if (i > 21 && i < 27) val *= .50;
      val = Math.max(.08, Math.min(.90, val));
      chartPoints.push([i / 32 * chartW, chartH - 8 - val * (chartH - 18)]);
    }
  }
  function drawChart(progress) {
    progress = Math.max(0, Math.min(1, progress == null ? 1 : progress));
    var g = chartCtx, w = chartW, h = chartH;
    g.clearRect(0, 0, w, h);
    g.strokeStyle = 'rgba(255,255,255,.055)'; g.lineWidth = .6;
    [.25, .5, .75].forEach(function (t) { g.beginPath(); g.moveTo(0, h * t); g.lineTo(w, h * t); g.stroke(); });
    g.save();
    g.beginPath(); g.rect(0, 0, w * progress, h); g.clip();
    g.beginPath(); g.moveTo(chartPoints[0][0], h);
    chartPoints.forEach(function (p) { g.lineTo(p[0], p[1]); });
    g.lineTo(w, h); g.closePath();
    var fill = g.createLinearGradient(0, 0, 0, h);
    fill.addColorStop(0, 'rgba(255,237,199,.19)'); fill.addColorStop(.6, 'rgba(255,224,172,.05)'); fill.addColorStop(1, 'rgba(255,224,172,0)');
    g.fillStyle = fill; g.fill();
    g.beginPath(); chartPoints.forEach(function (p, i) { i ? g.lineTo(p[0], p[1]) : g.moveTo(p[0], p[1]); });
    g.strokeStyle = 'rgba(255,243,218,.85)'; g.lineWidth = 1.0; g.shadowColor = 'rgba(255,228,177,.35)'; g.shadowBlur = 6; g.stroke();
    g.shadowBlur = 0;
    var last = chartPoints.length - 1;
    [[3, 1.5], [9, 2.0], [18, 3.1], [25, 4.2], [last, 5.6]].forEach(function (m) {
      if (m[0] < 0 || m[0] > last) return;
      g.fillStyle = 'rgba(255,242,211,.72)';
      g.beginPath(); g.arc(m[0] / last * w, chartPoints[m[0]][1], m[1], 0, TAU); g.fill();
    });
    g.restore();
    if (progress < 1) {
      g.fillStyle = 'rgba(255,246,220,.8)';
      g.beginPath(); g.arc(w * progress, 35, 2.2, 0, TAU); g.fill();
    }
  }
  function startChart(now) {
    if (reducedMotion) { drawChart(1); chartState = null; return; }
    chartState = { start: now || performance.now(), dur: 1700 };
  }
  function updateChart(now) {
    if (!chartState) return;
    var t = Math.max(0, Math.min(1, (now - chartState.start) / chartState.dur));
    drawChart(1 - Math.pow(1 - t, 3));
    if (t >= 1) chartState = null;
  }

  var metricEls = Array.prototype.slice.call(document.querySelectorAll('.metric-value'));
  var metricTargets = metricEls.map(function (el) { return parseInt(el.getAttribute('data-target'), 10) || 0; });
  var metricsState = null;
  function fmtN(n) { n = Number(n) || 0; return String(Math.round(n)).replace(/\B(?=(\d{3})+(?!\d))/g, ','); }
  function setMetricsFinal() {
    metricEls.forEach(function (el, i) { el.textContent = fmtN(metricTargets[i]); });
  }
  function startMetrics(now) {
    if (reducedMotion) { metricsState = null; setMetricsFinal(); return; }
    metricsState = { start: now || performance.now(), dur: 1650, stage: 105 };
    metricEls.forEach(function (el) { el.textContent = '0'; });
  }
  function updateMetrics(now) {
    if (!metricsState) return;
    var done = true;
    metricEls.forEach(function (el, i) {
      var t = (now - metricsState.start - i * metricsState.stage) / metricsState.dur;
      if (t < 1) done = false;
      var tt = Math.max(0, Math.min(1, t));
      el.textContent = fmtN(metricTargets[i] * (1 - Math.pow(1 - tt, 3)));
    });
    if (done) { metricsState = null; setMetricsFinal(); }
  }

  /* ── L2 文档星体：沿局部轨道排布 + 节点上限聚合 ──────────────────── */
  var docField = document.getElementById('doc-field');
  var docSummary = document.getElementById('doc-summary');
  var docData = (window.KH_DOCS || []).slice();
  var docNodes = [];
  var docSelectedKey = null;

  function docLimit() { return DOC_LIMIT[quality] || 8; }
  function escHtml(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  /* ── L1 · 真实关系图谱 ─────────────────────────────────────────────
   * 数据是 /api/nebula：1,151 个节点、4,200 条关系（全库 31,612 / 163,122）。
   * 这里不伪造节点、不伪造连线；点一颗星看它的邻居和关联文档，点一条
   * 邻居可以继续走过去。手机端只画关联最多的 200 个节点，避免 360px 糊成一团。
   */
  function relTypesForCluster(id) {
    var t = REL_CLUSTER_TYPES[id];
    return t ? t.slice() : null;
  }
  function relNoteForCluster(id) {
    return id === 'knowledge'
      ? '知识页按分类归档，没有实体关系；这张图画的是全库关系图谱。'
      : '';
  }
  function relSameTypes(a, b) {
    a = a || null; b = b || null;
    if (!a && !b) return true;
    if (!a || !b || a.length !== b.length) return false;
    for (var i = 0; i < a.length; i++) if (a[i] !== b[i]) return false;
    return true;
  }
  function relTypeName(id) { return REL_TYPE_NAMES[id] || id; }
  function relTypeColor(id) {
    for (var i = 0; i < REL.types.length; i++) if (REL.types[i].id === id) return REL.types[i].color;
    return '#9fb3c8';
  }
  function relEdgeName(t) { return REL_EDGE_NAMES[t] || t || '关联'; }
  function relEdgeColor(t) { return REL_EDGE_COLORS[t] || '#b7c2d2'; }
  function relEdgeSymmetric(t) { return !!REL_SYMMETRIC_EDGES[String(t || '').trim()]; }
  function relEdgeFocusOn(t) {
    return !(REL.edgeFocus && REL.edgeFocus.length) || REL.edgeFocus.indexOf(String(t || '')) >= 0;
  }
  function relSelectedNode() {
    return REL.selectedId && REL.byId[REL.selectedId] ? REL.byId[REL.selectedId] : null;
  }
  function relVisibleAdj(id) {
    var a = REL.adj[id] || [];
    if (!(REL.edgeFocus && REL.edgeFocus.length)) return a;
    return a.filter(function (e) { return relEdgeFocusOn(e.t); });
  }
  function relShort(s, n) {
    s = String(s == null ? '' : s);
    return s.length > n ? s.slice(0, n - 1) + '…' : s;
  }
  function relHexA(hex, alpha) {
    var h = String(hex || '').replace('#', '');
    if (h.length === 3) h = h[0] + h[0] + h[1] + h[1] + h[2] + h[2];
    var v = parseInt(h, 16);
    if (!isFinite(v)) return 'rgba(200,214,232,' + alpha + ')';
    return 'rgba(' + ((v >> 16) & 255) + ',' + ((v >> 8) & 255) + ',' + (v & 255) + ',' + alpha + ')';
  }
  function embedDesktopFrame() {
    /* 嵌入浅色外壳的固定图框（1440×900 设计坐标）：四档共用同一位置与大小，
       左右分别是文字信息列与详情/观测面板，框本身不再被面板遮住。 */
    if (EMBED_LAYOUT && EMBED_LAYOUT.frame) return EMBED_LAYOUT.frame;
    return { x: 344, y: 150, w: 730, h: 580 };
  }
  function relViewport(mobile) {
    if (mobile) return { x: 0, y: 0, w: MW, h: MH };
    if (document.documentElement.classList.contains('embed')) {
      return embedDesktopFrame();
    }
    /* 顶部标题/说明区在 y<344，右侧是 336px 的关系面板；图只排进剩下的区域。 */
    return { x: 18, y: 344, w: 1030, h: 494 };
  }
  function relDisplayNodes(mobile) {
    var sel = relSelectedNode();
    if (sel) {
      /* 聚焦关系图：只留选中节点与它的直接邻居（关系类型筛选会进一步收窄）。 */
      var set = {};
      set[sel.id] = 1;
      for (var i = 0; i < REL.links.length; i++) {
        var e = REL.links[i];
        if (e.from !== sel.id && e.to !== sel.id) continue;
        if (!relEdgeFocusOn(e.t)) continue;
        set[e.from] = 1; set[e.to] = 1;
      }
      return REL.nodes.filter(function (n) { return !!set[n.id]; });
    }
    var d = mobile ? REL.display.mobile : REL.display.desktop;
    if (!d) return [];
    if (!(REL.edgeFocus && REL.edgeFocus.length)) return d.nodes;
    var keep = {};
    d.links.forEach(function (e) {
      if (!relEdgeFocusOn(e.t)) return;
      keep[e.from] = 1; keep[e.to] = 1;
    });
    return d.nodes.filter(function (n) { return !!keep[n.id]; });
  }
  function relDisplayLinks(mobile) {
    var sel = relSelectedNode();
    if (sel) {
      /* 聚焦时只画选中节点发出的边，方向才不会被邻居之间的线淹没。 */
      return REL.links.filter(function (e) {
        return (e.from === sel.id || e.to === sel.id) && relEdgeFocusOn(e.t);
      });
    }
    var d = mobile ? REL.display.mobile : REL.display.desktop;
    if (!d) return [];
    if (!(REL.edgeFocus && REL.edgeFocus.length)) return d.links;
    return d.links.filter(function (e) { return relEdgeFocusOn(e.t); });
  }
  function relDisplayPulses(mobile) {
    if (relSelectedNode()) return [];
    var d = mobile ? REL.display.mobile : REL.display.desktop;
    var pulses = d && d.pulses ? d.pulses : [];
    if (!(REL.edgeFocus && REL.edgeFocus.length)) return pulses;
    return pulses.filter(function (e) { return relEdgeFocusOn(e.t); });
  }
  function relExtent(nodes) {
    var minX = 1e9, maxX = -1e9, minY = 1e9, maxY = -1e9;
    nodes.forEach(function (n) {
      minX = Math.min(minX, n.x); maxX = Math.max(maxX, n.x);
      minY = Math.min(minY, n.y); maxY = Math.max(maxY, n.y);
    });
    if (minX > maxX) return { minX: -1, maxX: 1, minY: -1, maxY: 1 };
    return { minX: minX, maxX: maxX, minY: minY, maxY: maxY };
  }
  function relFitCamera(mobile) {
    var v = relViewport(mobile), nodes = relDisplayNodes(mobile), e = relExtent(nodes);
    var padX = mobile ? 16 : 38, padY = mobile ? 18 : 26;
    var base = Math.min(
      (v.w - padX * 2) / Math.max(1, e.maxX - e.minX),
      (v.h - padY * 2) / Math.max(1, e.maxY - e.minY)
    );
    if (!isFinite(base) || base <= 0) base = .5;
    var sel = relSelectedNode();
    if (sel) {
      /* 聚焦邻居时把选中节点放在图区中心，按最远的直接邻居定镜头；再限制一次放大，
         避免只有一个近邻的节点把画面放得过大。 */
      var maxdx = 1, maxdy = 1;
      nodes.forEach(function (n) {
        if (n.id === sel.id) return;
        maxdx = Math.max(maxdx, Math.abs(n.x - sel.x));
        maxdy = Math.max(maxdy, Math.abs(n.y - sel.y));
      });
      var px = mobile ? 20 : 46, py = mobile ? 22 : 40;
      var fit = Math.min((v.w / 2 - px) / maxdx, (v.h / 2 - py) / maxdy);
      if (!isFinite(fit) || fit <= 0) fit = base;
      var cap = base * (mobile ? 2.4 : 3.2);
      if (fit > cap) fit = cap;
      return { cx: sel.x, cy: sel.y, base: fit, zoom: 1 };
    }
    return { cx: (e.minX + e.maxX) / 2, cy: (e.minY + e.maxY) / 2, base: base, zoom: 1 };
  }
  function relCameraFor(mobile) {
    var k = mobile ? 'mobile' : 'desktop';
    if (!REL.cam[k]) REL.cam[k] = relFitCamera(mobile);
    return REL.cam[k];
  }

  /* ── 总览 / 文档星团镜头 ─────────────────────────────────────────
   * 这两个视图原本直接铺满整块星图。嵌入时和非关系图一样收进深色图卡：
   * 用相机把星团/文档星体装进图卡，缩放和平移只改这一层，不改画布布局。 */
  function starIsActive(view) {
    view = view || currentView;
    return view === 'overview' || view === 'library';
  }
  function starCameraEnabled() {
    return starIsActive() && document.documentElement.classList.contains('embed');
  }
  function starViewport(mobile) {
    if (mobile) return { x: 0, y: 0, w: MW, h: MH };
    if (document.documentElement.classList.contains('embed')) {
      /* 嵌入时四档共用同一个固定图框；只有图内镜头内容随视图变化。 */
      return embedDesktopFrame();
    }
    /* 总览/文档没有常驻的右侧关系面板，图卡用满整宽（左右各留 18/22px）。 */
    return { x: 18, y: 344, w: 1400, h: 494 };
  }
  function starExtent(view) {
    var t = makeTarget(view, selected);
    var minX = 1e9, maxX = -1e9, minY = 1e9, maxY = -1e9;
    function add(x, y) {
      if (!isFinite(x) || !isFinite(y)) return;
      minX = Math.min(minX, x); maxX = Math.max(maxX, x);
      minY = Math.min(minY, y); maxY = Math.max(maxY, y);
    }
    if (view === 'overview') {
      CARD_IDS.forEach(function (id) {
        var c = t.clusters[id];
        if (!c || c.opacity < .2) return;
        add(c.x, c.y);
        var off = TAG_OFFSET[id] || [0, 72];
        add(c.x + off[0], c.y + off[1]);
      });
      if (t.core && t.core.opacity > .2) add(t.core.x, t.core.y);
    } else if (view === 'library') {
      var dc = t.clusters.documents;
      if (dc && dc.opacity > .2) add(dc.x, dc.y);
      if (docNodes && docNodes.length) {
        docNodes.forEach(function (n, i) {
          var p = docOrbitPos(i, docNodes.length);
          add(p.x, p.y);
        });
      }
    }
    if (minX > maxX) return { minX: 0, maxX: W, minY: 0, maxY: H };
    return { minX: minX, maxX: maxX, minY: minY, maxY: maxY };
  }
  function starFitCamera(view, mobile) {
    var v = starViewport(mobile);
    /* 手机端原本的 360×500 构图已经把五团/文档星团放进图卡，保持 1:1 更稳。 */
    if (mobile) return { cx: MW / 2, cy: MH / 2, base: 1, zoom: 1 };
    var embed = document.documentElement.classList.contains('embed');
    /* 文档星团里的卡片比坐标点宽，嵌入固定图框后多留边，避免卡片贴边被裁。 */
    var e = starExtent(view),
      padX = view === 'overview' ? (embed ? 64 : 48) : (embed ? 150 : 40),
      padY = view === 'library' ? (embed ? 70 : 48) : (embed ? 36 : 30);
    var base = Math.min(
      (v.w - padX * 2) / Math.max(1, e.maxX - e.minX),
      (v.h - padY * 2) / Math.max(1, e.maxY - e.minY)
    );
    if (!isFinite(base) || base <= 0) base = 1;
    base = Math.max(.42, Math.min(1.55, base));
    return { cx: (e.minX + e.maxX) / 2, cy: (e.minY + e.maxY) / 2, base: base, zoom: 1 };
  }
  function starCameraFor(view, mobile) {
    var k = mobile ? 'mobile' : 'desktop';
    if (!STAR.cam[k]) STAR.cam[k] = starFitCamera(view, mobile);
    return STAR.cam[k];
  }
  function starScreenToWorld(x, y, mobile) {
    var v = starViewport(mobile), cam = starCameraFor(currentView, mobile), eff = cam.base * cam.zoom;
    return {
      x: cam.cx + (x - (v.x + v.w / 2)) / eff,
      y: cam.cy + (y - (v.y + v.h / 2)) / eff
    };
  }
  function starApplyCamera() {
    var embed = document.documentElement.classList.contains('embed');
    var on = embed && starIsActive();
    var mTags = document.getElementById('m-tags');
    if (!on) {
      if (canvas) canvas.style.transform = '';
      if (mCanvas) mCanvas.style.transform = '';
      if (tagsRoot) tagsRoot.style.transform = '';
      if (docField) docField.style.transform = '';
      if (mTags) mTags.style.transform = '';
      return;
    }
    STAR.view = currentView;
    var mobile = mobileGraphActive();
    var cam = starCameraFor(currentView, mobile), v = starViewport(mobile), eff = cam.base * cam.zoom;
    var tf = 'translate(' + (v.x + v.w / 2 - cam.cx * eff).toFixed(3) + 'px,' +
      (v.y + v.h / 2 - cam.cy * eff).toFixed(3) + 'px) scale(' + eff.toFixed(6) + ')';
    /* 手机画布在 drawMobile 里用 ctx 走同一台相机（画布自身不缩放，指针命中才不偏）。 */
    if (canvas) canvas.style.transform = '';
    if (mCanvas) mCanvas.style.transform = '';
    if (mobile) {
      if (mTags) { mTags.style.transformOrigin = '0 0'; mTags.style.transform = tf; }
    } else {
      if (canvas) { canvas.style.transformOrigin = '0 0'; canvas.style.transform = tf; }
      if (currentView === 'overview' && tagsRoot) {
        tagsRoot.style.transformOrigin = '0 0'; tagsRoot.style.transform = tf;
      }
      if (currentView === 'library' && docField) {
        docField.style.transformOrigin = '0 0'; docField.style.transform = tf;
      }
    }
  }
  function starUpdateZoomUI() {
    relUpdateZoomUI();
  }
  function starStopCruise() {
    if (!STAR.cruise) return;
    STAR.cruise = false; STAR.stops = null;
    STAR.from = null; STAR.to = null; STAR.cur = null;
    relUpdateCruiseUI();
    needsRedraw = true;
  }
  function starSetCruiseCam(pos) {
    ['desktop', 'mobile'].forEach(function (k) {
      var cam = STAR.cam[k];
      if (!cam || !pos[k]) return;
      cam.cx = pos[k].cx; cam.cy = pos[k].cy; cam.zoom = pos[k].zoom;
    });
    starApplyCamera();
  }
  function starZoomBy(factor) {
    if (!starIsActive()) return;
    starStopCruise();
    var mobile = mobileGraphActive(), cam = starCameraFor(currentView, mobile);
    cam.zoom = Math.max(.6, Math.min(6, cam.zoom * factor));
    starApplyCamera();
    relUpdateZoomUI();
    needsRedraw = true;
  }
  function starFitView() {
    if (!starIsActive()) return;
    STAR.cam.desktop = null; STAR.cam.mobile = null;
    starStopCruise();
    starApplyCamera();
    relUpdateZoomUI();
    needsRedraw = true;
  }
  function starBuildCruiseStops() {
    var fitD = starCameraFor(currentView, false), fitM = starCameraFor(currentView, true);
    var tD = makeTarget(currentView, selected), tM = makeMobileTarget(currentView, selected);
    var dStops = [{ cx: fitD.cx, cy: fitD.cy, zoom: 1 }];
    var mStops = [{ cx: fitM.cx, cy: fitM.cy, zoom: 1 }];
    if (currentView === 'overview') {
      CARD_IDS.forEach(function (id) {
        var d = tD.clusters[id], m = tM.clusters[id];
        if (!d || d.opacity < .2) return;
        dStops.push({ cx: d.x, cy: d.y, zoom: 1.55 });
        mStops.push({ cx: m.x, cy: m.y, zoom: 1.35 });
      });
    } else {
      var dcD = tD.clusters.documents, dcM = tM.clusters.documents;
      if (dcD && dcD.opacity > .2) {
        dStops.push({ cx: dcD.x, cy: dcD.y, zoom: 1.58 });
        mStops.push({ cx: dcM.x, cy: dcM.y, zoom: 1.38 });
      }
      if (docNodes && docNodes.length) {
        var mx = 0, my = 0, dxs = 0, dys = 0;
        docNodes.forEach(function (n, i) {
          var p = docOrbitPos(i, docNodes.length);
          dxs += p.x; dys += p.y;
        });
        mx = dxs / docNodes.length; my = dys / docNodes.length;
        dStops.push({ cx: mx, cy: my, zoom: 1.72 });
        /* 手机文档视图的星体没有独立的 x/y 世界坐标，用同心的轻微偏移表现镜头扫过。 */
        mStops.push({ cx: dcM ? dcM.x + 26 : MW / 2 + 26, cy: dcM ? dcM.y - 18 : MH / 2 - 18, zoom: 1.38 });
      }
    }
    if (dStops.length < 2) return null;
    return { desktop: dStops, mobile: mStops };
  }
  function starStartCruise(silent) {
    if (!starIsActive() || reducedMotion || !document.documentElement.classList.contains('embed')) return;
    if (searchParams().get('still') === '1') return;
    starStopCruise();
    STAR.cam.desktop = starFitCamera(currentView, false);
    STAR.cam.mobile = starFitCamera(currentView, true);
    var stops = starBuildCruiseStops();
    if (!stops) return;
    if (paused) setPaused(false);
    STAR.stops = stops;
    STAR.idx = 0; STAR.idx2 = 0;
    STAR.phase = 'hold'; STAR.t = 0;
    STAR.cur = { desktop: stops.desktop[0], mobile: stops.mobile[0] };
    STAR.from = null; STAR.to = null;
    STAR.cruise = true;
    starSetCruiseCam(STAR.cur);
    relUpdateCruiseUI();
    relUpdateZoomUI();
    needsRedraw = true;
    if (!silent) relToast('自动巡航已开启；拖动、缩放或选择星团会接管镜头');
  }
  function starToggleCruise() {
    if (STAR.cruise) starStopCruise(); else starStartCruise();
  }
  function starCruiseTick(dt) {
    if (!STAR.cruise || paused || reducedMotion || !starIsActive()) return;
    var stops = STAR.stops;
    if (!stops || !stops.desktop || stops.desktop.length < 2) return;
    STAR.t += dt;
    var stopD = stops.desktop[STAR.idx], stopM = stops.mobile[STAR.idx];
    if (STAR.phase === 'hold') {
      /* 停留时也保留很小的呼吸，镜头不会看起来完全卡住。 */
      var dx = Math.sin(STAR.t * 1.35) * 1.2;
      var dy = Math.cos(STAR.t * 1.1) * 1.0;
      starSetCruiseCam({
        desktop: { cx: stopD.cx + dx, cy: stopD.cy + dy, zoom: stopD.zoom },
        mobile: { cx: stopM.cx + dx, cy: stopM.cy + dy, zoom: stopM.zoom }
      });
      if (STAR.t < 2.8) return;
      var next = (STAR.idx + 1) % stops.desktop.length;
      STAR.from = {
        desktop: { cx: stopD.cx, cy: stopD.cy, zoom: stopD.zoom },
        mobile: { cx: stopM.cx, cy: stopM.cy, zoom: stopM.zoom }
      };
      STAR.to = { desktop: stops.desktop[next], mobile: stops.mobile[next] };
      STAR.idx2 = next;
      STAR.phase = 'move'; STAR.t = 0;
      return;
    }
    var dur = 4.6, u = Math.min(1, STAR.t / dur), e = u * u * (3 - 2 * u);
    function mix(a, b) { return { cx: a.cx + (b.cx - a.cx) * e, cy: a.cy + (b.cy - a.cy) * e, zoom: a.zoom + (b.zoom - a.zoom) * e }; }
    STAR.cur = { desktop: mix(STAR.from.desktop, STAR.to.desktop), mobile: mix(STAR.from.mobile, STAR.to.mobile) };
    starSetCruiseCam(STAR.cur);
    relUpdateZoomUI();
    if (u >= 1) { STAR.idx = STAR.idx2; STAR.phase = 'hold'; STAR.t = 0; }
    needsRedraw = true;
  }

  function relUpdateZoomUI() {
    var dz = 1, mz = 1;
    if (currentView === 'focus') {
      if (REL.loaded) {
        try { dz = relCameraFor(false).zoom; } catch (e) { /* 初始化中 */ }
        try { mz = relCameraFor(true).zoom; } catch (e) { /* 初始化中 */ }
      }
    } else if (starIsActive()) {
      try { dz = starCameraFor(currentView, false).zoom; } catch (e) { /* 初始化中 */ }
      try { mz = starCameraFor(currentView, true).zoom; } catch (e) { /* 初始化中 */ }
    }
    var dtext = Math.round(dz * 100) + '%', mtext = Math.round(mz * 100) + '%';
    Array.prototype.forEach.call(document.querySelectorAll('.rel-tools [data-rel-zoom-val]'), function (el) { el.textContent = dtext; });
    Array.prototype.forEach.call(document.querySelectorAll('.m-graph-tools [data-rel-zoom-val]'), function (el) { el.textContent = mtext; });
  }
  function relSyncMobileLabels(force) {
    if (!mobileGraphActive() || currentView !== 'focus' || !REL.loaded) return;
    var now = performance.now();
    if (!force && now - (relSyncMobileLabels._last || 0) < 80) return;
    relSyncMobileLabels._last = now;
    var tags = document.getElementById('m-tags');
    if (tags) tags.innerHTML = relMobileLabelsHTML();
  }
  function relZoomBy(factor) {
    if (!REL.loaded) return;
    relStopCruise();
    var mobile = mobileGraphActive();
    var cam = relCameraFor(mobile);
    cam.zoom = Math.max(.6, Math.min(6, cam.zoom * factor));
    relUpdateZoomUI();
    relSyncMobileLabels(true);
    needsRedraw = true;
  }
  function relFitView() {
    if (!REL.loaded) return;
    relStopCruise();
    var mobile = mobileGraphActive(), k = mobile ? 'mobile' : 'desktop';
    REL.cam[k] = relFitCamera(mobile);
    relUpdateZoomUI();
    relSyncMobileLabels(true);
    needsRedraw = true;
  }
  function relBuildCruiseStops() {
    if (!REL.loaded || !REL.nodes.length) return null;
    var sorted = REL.byDegree && REL.byDegree.length
      ? REL.byDegree : REL.nodes.slice().sort(function (a, b) { return b.degree - a.degree; });
    /* 巡航只走当前可见的那部分图：在「对话」页签或手动类型筛选里，
       不要飞到被筛掉的节点上，更不要把筛选清掉。 */
    var visible = {};
    relDisplayNodes(false).forEach(function (n) { visible[n.id] = 1; });
    sorted = sorted.filter(function (n) { return visible[n.id]; });
    var picked = [], seen = {};
    sorted.forEach(function (n) {
      if (picked.length >= 3 || seen[n.type]) return;
      if (!isFinite(n.x) || !isFinite(n.y)) return;
      seen[n.type] = 1;
      picked.push(n);
    });
    if (!picked.length) return null;
    var cx = (REL.minX + REL.maxX) / 2, cy = (REL.minY + REL.maxY) / 2;
    var stops = [{ cx: cx, cy: cy, zoom: 1, hold: 2.4 }];
    picked.forEach(function (n, i) {
      stops.push({ cx: n.x, cy: n.y, zoom: i === 0 ? 2.15 : 1.9, hold: 3.2 });
    });
    return stops;
  }
  function relCanAutoCruise() {
    return !!(REL.loaded && currentView === 'focus' && !reducedMotion && !paused &&
      document.documentElement.classList.contains('embed') &&
      searchParams().get('still') !== '1' &&
      !REL.selectedId && !REL.outside && !REL.search.q && !REL.search.done);
  }
  function relSetCruiseCam(pos) {
    ['desktop', 'mobile'].forEach(function (k) {
      var cam = REL.cam[k];
      if (!cam) return;
      cam.cx = pos.cx; cam.cy = pos.cy; cam.zoom = pos.zoom;
    });
  }
  var relToastTimer = 0;
  function relToast(text) {
    var el = document.getElementById('rel-toast');
    if (!el) return;
    el.textContent = text;
    el.classList.add('is-show');
    clearTimeout(relToastTimer);
    relToastTimer = setTimeout(function () { el.classList.remove('is-show'); }, 3200);
  }
  function relUpdateCruiseUI() {
    var on = currentView === 'focus' ? !!REL.cruise : (starIsActive() ? !!STAR.cruise : false);
    Array.prototype.forEach.call(document.querySelectorAll('[data-rel-cruise]'), function (b) {
      b.classList.toggle('is-on', on);
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
      b.textContent = on ? '巡航中' : '巡航';
      b.title = on ? '自动巡航中，点击停止' : '自动巡航';
    });
  }
  function relStopCruise() {
    if (!REL.cruise) return;
    REL.cruise = false; REL.cruiseStops = null;
    REL.cruiseFrom = null; REL.cruiseTo = null; REL.cruiseCur = null;
    relUpdateCruiseUI();
    needsRedraw = true;
  }
  function relStartCruise(silent) {
    if (!REL.loaded || currentView !== 'focus') return;
    if (!document.documentElement.classList.contains('embed')) return;
    if (reducedMotion) { relToast('已开启减少动效，先关闭再巡航'); return; }
    /* 只清掉选中和检索，保留「对话」页签/手动类型筛选。 */
    REL.selectedId = null; REL.outside = null; REL.hoverId = null;
    REL.search = { q: '', items: [], total: 0, loading: false, error: '', done: false };
    hideRelTip();
    relRenderPanel();
    renderMobile();
    REL.cam.desktop = relFitCamera(false);
    REL.cam.mobile = relFitCamera(true);
    var stops = relBuildCruiseStops();
    if (!stops) return;
    if (paused) setPaused(false);
    REL.cruiseStops = stops;
    REL.cruiseIdx = 0; REL.cruiseIdx2 = 0;
    REL.cruisePhase = 'hold'; REL.cruiseT = 0;
    REL.cruiseCur = { cx: stops[0].cx, cy: stops[0].cy, zoom: stops[0].zoom };
    REL.cruiseFrom = null; REL.cruiseTo = null;
    REL.cruise = true;
    relSetCruiseCam(REL.cruiseCur);
    relUpdateCruiseUI();
    relUpdateZoomUI();
    relSyncMobileLabels(true);
    needsRedraw = true;
    if (!silent) relToast('自动巡航已开启；拖动、缩放或选择节点会接管镜头');
  }
  function relToggleCruise() {
    if (REL.cruise) relStopCruise(); else relStartCruise();
  }
  function relCruiseTick(dt) {
    if (!REL.cruise || paused || reducedMotion || currentView !== 'focus') return;
    var stops = REL.cruiseStops;
    if (!stops || stops.length < 2) return;
    REL.cruiseT += dt;
    var stop = stops[REL.cruiseIdx];
    if (REL.cruisePhase === 'hold') {
      if (REL.cruiseT < (stop.hold || 2.4)) return;
      var next = (REL.cruiseIdx + 1) % stops.length;
      REL.cruiseFrom = { cx: stop.cx, cy: stop.cy, zoom: stop.zoom };
      REL.cruiseTo = stops[next];
      REL.cruiseIdx2 = next;
      REL.cruisePhase = 'move';
      REL.cruiseT = 0;
      return;
    }
    var dur = 4.8;
    var u = Math.min(1, REL.cruiseT / dur);
    var e = u * u * (3 - 2 * u);
    var from = REL.cruiseFrom, to = REL.cruiseTo;
    var pos = {
      cx: from.cx + (to.cx - from.cx) * e,
      cy: from.cy + (to.cy - from.cy) * e,
      zoom: from.zoom + (to.zoom - from.zoom) * e
    };
    REL.cruiseCur = pos;
    relSetCruiseCam(pos);
    relUpdateZoomUI();
    relSyncMobileLabels();
    if (u >= 1) {
      REL.cruiseIdx = REL.cruiseIdx2;
      REL.cruisePhase = 'hold';
      REL.cruiseT = 0;
    }
    needsRedraw = true;
  }
  function relScreenPos(node, mobile, cam) {
    var v = relViewport(mobile);
    cam = cam || relCameraFor(mobile);
    var eff = cam.base * cam.zoom;
    return {
      x: v.x + v.w / 2 + (node.x - cam.cx) * eff,
      y: v.y + v.h / 2 + (node.y - cam.cy) * eff
    };
  }
  function relNodeRadius(node, mobile) {
    var r = (mobile ? 1.0 : 1.35) + (mobile ? 2.15 : 3.65) * Math.sqrt(Math.max(0, node.degree) / REL.maxDeg);
    return Math.max(mobile ? .9 : 1.1, Math.min(mobile ? 4.1 : 6.4, r));
  }
  function relNodeAt(px, py, mobile) {
    if (!REL.loaded) return null;
    var nodes = relDisplayNodes(mobile), best = null, bestD = 1e9;
    var nearest = null, nearestD = 1e9;
    var cam = relCameraFor(mobile);
    for (var i = 0; i < nodes.length; i++) {
      var n = nodes[i], p = relScreenPos(n, mobile, cam);
      var r = relNodeRadius(n, mobile) + (mobile ? 14 : 8.5);
      var dx = px - p.x, dy = py - p.y, d = dx * dx + dy * dy;
      if (d <= r * r && d < bestD) { bestD = d; best = n; }
      if (d < nearestD) { nearestD = d; nearest = n; }
    }
    /* 手指比星点大得多：点在星点旁边的空白也算点中最近的星，避免「点了没反应」。 */
    var fallback = mobile ? 34 : 18;
    if (!best && nearest && nearestD <= fallback * fallback) best = nearest;
    return best;
  }
  function relHubNodes(mobile, limit, includeId) {
    var nodes = relDisplayNodes(mobile), cam = relCameraFor(mobile);
    var v = relViewport(mobile);
    var shown = {};
    nodes.forEach(function (n) { shown[n.id] = 1; });
    var ids = REL.hubs[mobile ? 'mobile' : 'desktop'] || [];
    if (relSelectedNode()) {
      /* 聚焦邻居时，按直接邻居的度数选标签，而不是继续沿用全图 hub 名单。 */
      ids = nodes.slice().sort(function (a, b) { return b.degree - a.degree; })
        .map(function (n) { return n.id; });
    } else if (cam.zoom > 1.25) {
      /* 放大后只从当前视口里的节点按度数取标签，缩放才有信息增量。 */
      ids = (REL.byDegree || []).map(function (n) { return n.id; });
    }
    var out = [], pos = [];
    var minGap = mobile ? 86 : 104;
    function inView(p) {
      return p.x > v.x + 18 && p.x < v.x + v.w - 18 && p.y > v.y + 22 && p.y < v.y + v.h - 18;
    }
    if (includeId && REL.byId[includeId]) {
      var inc = REL.byId[includeId], ip = relScreenPos(inc, mobile, cam);
      if (inView(ip)) { out.push(inc); pos.push(ip); }
    }
    for (var i = 0; i < ids.length && out.length < limit; i++) {
      var n = REL.byId[ids[i]];
      if (!n || !shown[n.id] || (includeId && n.id === includeId)) continue;
      if (!includeId && REL.typeFocus && REL.typeFocus.length && REL.typeFocus.indexOf(n.type) < 0) continue;
      var p = relScreenPos(n, mobile, cam);
      if (!inView(p)) continue;
      var ok = true;
      for (var j = 0; j < pos.length; j++) {
        if (Math.abs(pos[j].x - p.x) < minGap && Math.abs(pos[j].y - p.y) < (mobile ? 34 : 30)) { ok = false; break; }
      }
      if (!ok) continue;
      out.push(n); pos.push(p);
    }
    return out;
  }
  function relCenterOn(node, mobile) {
    if (!node) return;
    var cam = relCameraFor(mobile);
    cam.cx = node.x; cam.cy = node.y;
  }
  function relUpdateSummary() {
    var el = document.getElementById('rel-summary');
    if (!el) return;
    if (REL.error) { el.textContent = '关系图谱读取失败：' + REL.error; placeLeftControls(); return; }
    if (!REL.loaded) { el.textContent = '正在读取知识图谱…'; placeLeftControls(); return; }
    var m = REL.meta || {}, sel = relSelectedNode();
    var nodes = relDisplayNodes(false), links = relDisplayLinks(false);
    var filtered = !!(REL.edgeFocus && REL.edgeFocus.length);
    var filt = filtered
      ? '（只看 ' + escHtml(REL.edgeFocus.map(relEdgeName).join('、')) + '）' : '';
    if (sel) {
      var allAdj = (REL.adj[sel.id] || []).length, showAdj = relVisibleAdj(sel.id).length;
      var scope = filtered
        ? '当前只看 ' + escHtml(REL.edgeFocus.map(relEdgeName).join('、')) + '：显示 ' + fmtN(showAdj) +
          ' 条（直接关系共 ' + fmtN(allAdj) + ' 条）'
        : fmtN(showAdj) + ' 条直接关系';
      el.innerHTML = '聚焦 <b>' + escHtml(sel.label) + '</b>：' + scope +
        '。箭头 = 有向关系；没有箭头的线为双向关系；点邻居可继续走，点「全图」回到整张网络。<br>全库 <b>' +
        fmtN(m.total_nodes || 0) + '</b> 个节点 / <b>' + fmtN(m.total_edges || 0) + '</b> 条关系。';
    } else {
      if (document.documentElement.classList.contains('embed') && window.innerWidth > 900) {
        /* S-739：嵌入桌面版左栏较窄，说明压成两段短句，避免 196px 宽时堆成八九行。 */
        el.innerHTML = '图中 <b>' + fmtN(nodes.length) + '</b> 节点 / <b>' + fmtN(links.length) +
          '</b> 关系' + filt + '；<br>全库 <b>' + fmtN(m.total_nodes || 0) + '</b> 节点 / <b>' +
          fmtN(m.total_edges || 0) + '</b> 关系。<br>点节点看直接关系；其余可检索或「显示更多节点」。';
      } else {
        el.innerHTML = '图中 <b>' + fmtN(nodes.length) + '</b> 个节点 / <b>' + fmtN(links.length) +
          '</b> 条关系' + filt + '（抽样自 ' + fmtN(REL.nodes.length) + ' 个节点）；全库 <b>' +
          fmtN(m.total_nodes || 0) + '</b> 个节点 / <b>' + fmtN(m.total_edges || 0) +
          '</b> 条关系。<br>箭头 = 有向关系，没有箭头的线是双向关系；越粗权重越高；点节点看它的直接关系，可搜索或「显示更多节点」。';
      }
    }
    placeLeftControls();
  }
  function relEnsureDocs(id) {
    if (!id || REL.docs[id]) return;
    REL.docs[id] = { loading: true, items: [], total: 0 };
    apiGet('/api/nebula/entity?id=' + encodeURIComponent(id)).then(function (d) {
      var items = (d && d.items) || [];
      REL.docs[id] = { loading: false, items: items.slice(0, 8), total: Number(d && d.total) || items.length };
      if (REL.selectedId === id) { relRenderPanel(); renderMobile(); }
    }).catch(function () {
      REL.docs[id] = { loading: false, error: true, items: [], total: 0 };
      if (REL.selectedId === id) { relRenderPanel(); renderMobile(); }
    });
  }
  function relDocPreviewable(path) {
    return /\.(docx|md|xlsx|xlsm|txt)$/i.test(String(path || ''));
  }
  function relSelectNode(id, opts) {
    relStopCruise();
    opts = opts || {};
    if (!REL.byId[id]) return;
    REL.selectedId = id;
    REL.outside = null;
    REL.search.done = false;
    REL.cam.desktop = null;
    REL.cam.mobile = null;
    if (opts.center) relCenterOn(REL.byId[id], opts.mobile);
    if (REL.byId[id].type !== 'source') relEnsureDocs(id);
    relRenderPanel();
    renderMobile();
    needsRedraw = true;
    if (opts.mobileScroll) {
      setTimeout(function () {
        if (mobileContent) mobileContent.scrollIntoView({ behavior: reducedMotion ? 'auto' : 'smooth', block: 'start' });
      }, 30);
    }
  }
  function relClearSelection(opts) {
    relStopCruise();
    opts = opts || {};
    REL.selectedId = null; REL.outside = null; REL.hoverId = null;
    REL.search.done = false;
    REL.search.error = '';
    REL.cam.desktop = null;
    REL.cam.mobile = null;
    hideRelTip();
    relRenderPanel();
    renderMobile();
    needsRedraw = true;
    if (opts.scrollTop && mobileGraphActive()) {
      setTimeout(function () {
        if (mobileRoot) mobileRoot.scrollTo({ top: 0, behavior: reducedMotion ? 'auto' : 'smooth' });
      }, 20);
    }
  }
  function relSetTypeFocus(types, opts) {
    relStopCruise();
    types = types && types.length ? types.slice() : null;
    REL.typeFocus = types;
    if (!opts || !opts.keepRoute) { REL.routeCluster = null; REL.note = ''; }
    REL.selectedId = null; REL.outside = null; REL.search.done = false;
    REL.cam.desktop = null;
    REL.cam.mobile = null;
    if (!opts || !opts.noUrl) {
      try { if (typeof syncURL === 'function') syncURL(false); } catch (e) { /* 早期初始化 */ }
    }
    relRenderPanel();
    renderMobile();
    needsRedraw = true;
  }
  function relToggleType(type) {
    if (!type || type === '__all') { relSetTypeFocus(null); return; }
    var cur = (REL.typeFocus || []).slice();
    var idx = cur.indexOf(type);
    if (idx >= 0) cur.splice(idx, 1); else cur.push(type);
    relSetTypeFocus(cur);
  }
  function relToggleEdgeType(type) {
    relStopCruise();
    if (!type || type === '__all') {
      REL.edgeFocus = null;
    } else {
      var cur = (REL.edgeFocus || []).slice();
      var idx = cur.indexOf(type);
      if (idx >= 0) cur.splice(idx, 1); else cur.push(type);
      REL.edgeFocus = cur.length ? cur : null;
    }
    REL.cam.desktop = null;
    REL.cam.mobile = null;
    relRenderPanel();
    renderMobile();
    needsRedraw = true;
  }
  function relResetAll() {
    relStopCruise();
    REL.selectedId = null; REL.outside = null; REL.hoverId = null;
    REL.typeFocus = null; REL.edgeFocus = null; REL.routeCluster = null; REL.note = '';
    REL.search = { q: '', items: [], total: 0, loading: false, error: '', done: false };
    REL.cam.desktop = null; REL.cam.mobile = null;
    var qel = document.getElementById('rel-q');
    if (qel) qel.value = '';
    hideRelTip();
    relRenderPanel();
    renderMobile();
    needsRedraw = true;
    try { if (typeof syncURL === 'function') syncURL(false); } catch (e) { /* 早期初始化 */ }
  }
  function relDoSearch(q) {
    relStopCruise();
    q = String(q == null ? '' : q).trim();
    if (!q) return;
    REL.search = { q: q, items: [], total: 0, loading: true, error: '', done: true };
    REL.selectedId = null; REL.outside = null;
    relRenderPanel();
    renderMobile();
    needsRedraw = true;
    apiGet('/api/nebula/search?q=' + encodeURIComponent(q) + '&limit=12').then(function (d) {
      REL.search.loading = false;
      REL.search.items = (d && d.items) || [];
      REL.search.total = Number(d && d.total) || REL.search.items.length;
      relRenderPanel();
      renderMobile();
    }).catch(function () {
      REL.search.loading = false;
      REL.search.error = '检索失败，请稍后再试';
      relRenderPanel();
      renderMobile();
    });
  }
  function relChooseHit(idx) {
    relStopCruise();
    var it = REL.search.items[idx];
    if (!it) return;
    REL.search.done = false;
    if (REL.byId[it.id]) {
      relSelectNode(it.id, {
        center: !mobileGraphActive(), mobile: mobileGraphActive(), mobileScroll: mobileGraphActive()
      });
    } else {
      REL.selectedId = null;
      REL.outside = it;
      relRenderPanel();
      renderMobile();
      needsRedraw = true;
      if (mobileGraphActive() && mobileContent) {
        setTimeout(function () { mobileContent.scrollIntoView({ behavior: reducedMotion ? 'auto' : 'smooth', block: 'start' }); }, 30);
      }
    }
  }
  function relTypeChips(mobile) {
    var cls = mobile ? 'm-rel-chip' : 'rel-chip';
    var on = REL.typeFocus || [];
    var h = '<button type="button" class="' + cls + (on.length ? '' : ' is-on') + '" data-rel-type="__all">全部</button>';
    REL.types.forEach(function (t) {
      var active = on.indexOf(t.id) >= 0;
      h += '<button type="button" class="' + cls + (active ? ' is-on' : '') + '" data-rel-type="' + escHtml(t.id) + '">' +
        '<i class="rel-dot" style="color:' + t.color + ';background:' + t.color + '"></i>' +
        escHtml(t.name) + '</button>';
    });
    return h;
  }
  function relNeighborsHTML(node, mobile) {
    var adj = relVisibleAdj(node.id).slice().sort(function (a, b) { return b.w - a.w; });
    if (!adj.length) return '<div class="' + (mobile ? 'm-rel-empty' : 'rel-empty') + '">这个节点没有直接相连的关系。</div>';
    var maxW = REL.maxW || 1, h = '', shown = 0;
    var groups = [
      { key: 'out', mark: '→', label: '它指向' },
      { key: 'in', mark: '←', label: '指向它' },
      { key: 'both', mark: '↔', label: '双向关联' }
    ];
    var perGroup = mobile ? 7 : 6;
    groups.forEach(function (g) {
      var items = adj.filter(function (e) { return (e.dir || 'both') === g.key; });
      if (!items.length) return;
      h += '<div class="' + (mobile ? 'm-rel-dir' : 'rel-dir') + '">' +
        g.mark + ' ' + g.label + '<em>' + fmtN(items.length) + '</em></div>';
      items.slice(0, perGroup).forEach(function (e) {
        var n = REL.byId[e.id];
        if (!n) return;
        shown++;
        var w = Math.max(7, Math.min(100, Math.log(1 + e.w) / Math.log(1 + maxW) * 100));
        if (mobile) {
          h += '<button type="button" class="m-rel-row" data-rel-node="' + escHtml(n.id) + '">' +
            '<b>' + escHtml(n.label) + '</b><span>' + escHtml(relTypeName(n.type)) +
            ' · ' + escHtml(relEdgeName(e.t)) + ' · 权重 ' + fmtN(e.w) + '</span></button>';
        } else {
          h += '<button type="button" class="rel-node" data-rel-node="' + escHtml(n.id) + '">' +
            '<span class="rel-node-name">' + escHtml(n.label) + '</span>' +
            '<span class="rel-node-sub"><span class="rel-tag">' + escHtml(relTypeName(n.type)) + '</span>' +
            '<span class="rel-tag" style="color:' + relEdgeColor(e.t) + '">' + escHtml(relEdgeName(e.t)) + '</span>' +
            '<span class="rel-bar" style="color:' + relTypeColor(n.type) + '"><i style="width:' + w.toFixed(0) + '%"></i></span>' +
            '<span>权重 ' + fmtN(e.w) + '</span></span></button>';
        }
      });
    });
    if (shown < adj.length) {
      h += '<div class="' + (mobile ? 'm-rel-empty' : 'rel-empty') + '">另有 ' + fmtN(adj.length - shown) + ' 个次要关系未列出。</div>';
    }
    return h;
  }
  function relDocsHTML(node, mobile) {
    if (node.type === 'source') {
      var sh = '<div class="' + (mobile ? 'm-rel-empty' : 'rel-empty') + '">这是一篇文档节点，本身属于文档库；可以继续看它连着的实体和主题。</div>';
      if (node.path) {
        var sp = relDocPreviewable(node.path);
        if (mobile) {
          sh += '<button type="button" class="m-rel-row" data-rel-doc="' + escHtml(node.path) +
            '" data-rel-doc-name="' + escHtml(node.label) + '"><b>打开这篇文档</b><span>' +
            (sp ? '可阅读' : '不支持网页预览') + '</span></button>';
        } else {
          sh += '<button type="button" class="rel-doc" data-rel-doc="' + escHtml(node.path) +
            '" data-rel-doc-name="' + escHtml(node.label) + '"><span class="rel-doc-name">' +
            escHtml(node.label) + '</span><span class="rel-doc-go">' + (sp ? '阅读 ↗' : '不支持预览') +
            '</span></button>';
        }
      }
      return sh;
    }
    var d = REL.docs[node.id];
    if (!d || d.loading) return '<div class="' + (mobile ? 'm-rel-empty' : 'rel-empty') + '">正在找这篇节点挂着的文档…</div>';
    if (d.error) return '<div class="' + (mobile ? 'm-rel-empty' : 'rel-empty') + '">相关文档读取失败。</div>';
    if (!d.items.length) return '<div class="' + (mobile ? 'm-rel-empty' : 'rel-empty') + '">图谱里没有直接挂在这个节点上的文档。</div>';
    var h = '';
    d.items.slice(0, mobile ? 6 : 6).forEach(function (it) {
      if (mobile) {
        var mp = relDocPreviewable(it.path);
        h += '<button type="button" class="m-rel-row" data-rel-doc="' + escHtml(it.path) + '" data-rel-doc-name="' + escHtml(it.name || it.path) + '">' +
          '<b>' + escHtml(it.name || it.path) + '</b><span>' + (it.exists ? (mp ? '可阅读' : '不支持网页预览') : '仅索引') + '</span></button>';
      } else {
        var dp = relDocPreviewable(it.path);
        h += '<button type="button" class="rel-doc" data-rel-doc="' + escHtml(it.path) + '" data-rel-doc-name="' + escHtml(it.name || it.path) + '">' +
          '<span class="rel-doc-name">' + escHtml(it.name || it.path) + '</span>' +
          '<span class="rel-doc-go">' + (it.exists ? (dp ? '阅读 ↗' : '不支持预览') : '仅索引') + '</span></button>';
      }
    });
    if (d.total > d.items.length) h += '<div class="' + (mobile ? 'm-rel-empty' : 'rel-empty') + '">共 ' + fmtN(d.total) + ' 篇，先列最相关的 ' + d.items.length + ' 篇。</div>';
    return h;
  }
  function relDetailHTML(node, mobile) {
    var color = relTypeColor(node.type);
    var adj = relVisibleAdj(node.id);
    var dirs = { out: 0, in: 0, both: 0 };
    adj.forEach(function (e) { dirs[e.dir || 'both'] = (dirs[e.dir || 'both'] || 0) + 1; });
    var dirLine = '它指向 ' + fmtN(dirs.out) + ' · 指向它 ' + fmtN(dirs.in) + ' · 双向 ' + fmtN(dirs.both);
    var fnote = (REL.edgeFocus && REL.edgeFocus.length)
      ? '当前只看「' + escHtml(REL.edgeFocus.map(relEdgeName).join('、')) + '」关系；返回全图后可点「全部」看完整关系。' : '';
    var h = '';
    if (mobile) {
      h += '<div class="m-rel-card"><div class="m-rel-actions" style="margin-top:0;margin-bottom:8px">' +
        '<button type="button" class="m-rel-btn" data-rel-reset="1">‹ 返回全图</button></div>' +
        '<h2>' + escHtml(node.label) + '</h2>' +
        '<div class="m-rel-sub"><span class="rel-dot" style="color:' + color + ';background:' + color + '"></span>' +
        escHtml(relTypeName(node.type)) + ' · 全库关联 ' + fmtN(node.degree) + '</div>';
      h += '<div class="m-rel-note">本图内 ' + fmtN(adj.length) + ' 条直接关系（' + dirLine + '）</div>';
      if (fnote) h += '<div class="m-rel-note">' + fnote + '</div>';
      h += '<div class="m-rel-sec">它连着的节点</div>' + relNeighborsHTML(node, true);
      h += '<div class="m-rel-sec">相关文档</div>' + relDocsHTML(node, true);
      h += '<div class="m-rel-actions"><button type="button" class="m-rel-btn" data-rel-reset="1">‹ 返回全图</button></div></div>';
    } else {
      h += '<div class="rel-kicker">NODE<em>节点</em></div>' +
        '<h2 class="rel-title">' + escHtml(node.label) + '</h2>' +
        '<div><span class="rel-type"><i class="rel-dot" style="color:' + color + ';background:' + color + '"></i>' +
        escHtml(relTypeName(node.type)) + ' · 全库关联 ' + fmtN(node.degree) + '</span></div>' +
        '<div class="rel-meta">本图内 ' + fmtN(adj.length) + ' 条直接关系（' + dirLine + '）</div>';
      if (fnote) h += '<div class="rel-note">' + fnote + '</div>';
      h += '<div class="rel-sec">它连着的节点<em>RELATIONS</em></div>' + relNeighborsHTML(node, false);
      h += '<div class="rel-sec">相关文档<em>DOCUMENTS</em></div>' + relDocsHTML(node, false);
      h += '<div class="rel-actions"><button type="button" class="rel-btn" data-rel-reset="1">‹ 返回全图</button>' +
        '<button type="button" class="rel-btn" data-rel-center="' + escHtml(node.id) + '">重新居中</button></div>';
    }
    return h;
  }
  function relOutsideHTML(item, mobile) {
    var nbs = item.nb || [];
    if (mobile) {
      var h = '<div class="m-rel-card"><h2>' + escHtml(item.full || item.label || item.id) + '</h2>' +
        '<div class="m-rel-sub">' + escHtml(relTypeName(item.type)) + ' · 全库关联 ' + fmtN(item.deg || 0) + '</div>' +
        '<div class="m-rel-note">这个节点不在当前展示的 ' + fmtN(REL.nodes.length) + ' 个节点里，下面是它在全库里的直接邻居。</div>';
      if (nbs.length) {
        h += '<div class="m-rel-sec">它连着的节点</div>';
        nbs.forEach(function (nb) {
          h += '<div class="m-rel-row"><b>' + escHtml(nb.l || '') + '</b><span>' + escHtml(relTypeName(nb.t)) + '</span></div>';
        });
      }
      h += '<div class="m-rel-actions"><button type="button" class="m-rel-btn" data-rel-clear="1">‹ 返回图谱</button></div></div>';
      return h;
    }
    var out = '<div class="rel-kicker">OUTSIDE THE SAMPLE<em>未画进这张图</em></div>' +
      '<h2 class="rel-title">' + escHtml(item.full || item.label || item.id) + '</h2>' +
      '<div><span class="rel-type">' + escHtml(relTypeName(item.type)) + ' · 全库关联 ' + fmtN(item.deg || 0) + '</span></div>' +
      '<div class="rel-note">这个节点不在当前展示的 ' + fmtN(REL.nodes.length) + ' 个节点里；下面是它在全库里的直接邻居。</div>';
    if (nbs.length) {
      out += '<div class="rel-sec">它连着的节点<em>RELATIONS</em></div>';
      nbs.forEach(function (nb) {
        out += '<div class="rel-node"><span class="rel-node-name">' + escHtml(nb.l || '') + '</span>' +
          '<span class="rel-node-sub"><span class="rel-tag">' + escHtml(relTypeName(nb.t)) + '</span></span></div>';
      });
    }
    out += '<div class="rel-actions"><button type="button" class="rel-btn" data-rel-clear="1">‹ 返回</button></div>';
    return out;
  }
  function relSearchHTML(mobile) {
    var s = REL.search;
    var cls = mobile ? 'm-rel-card' : '';
    var wrap = mobile ? '<div class="m-rel-card">' : '';
    var closeWrap = mobile ? '</div>' : '';
    var h = wrap;
    h += (mobile ? '' : '<div class="rel-kicker">SEARCH<em>检索</em></div>') +
      '<h2 class="' + (mobile ? '' : 'rel-title') + '">「' + escHtml(s.q) + '」</h2>';
    if (s.loading) h += '<div class="' + (mobile ? 'm-rel-empty' : 'rel-empty') + '">正在检索全库节点…</div>';
    else if (s.error) h += '<div class="' + (mobile ? 'm-rel-empty' : 'rel-empty') + '">' + escHtml(s.error) + '</div>';
    else if (!s.items.length) h += '<div class="' + (mobile ? 'm-rel-empty' : 'rel-empty') + '">全库没有命中「' + escHtml(s.q) + '」。</div>';
    else {
      h += '<div class="' + (mobile ? 'm-rel-note' : 'rel-drop') + '">命中 ' + fmtN(s.total) + ' 个；点一条看它在图里的关系。</div>';
      s.items.forEach(function (it, idx) {
        var inside = !!REL.byId[it.id];
        if (mobile) {
          h += '<button type="button" class="m-rel-row" data-rel-hit="' + idx + '"><b>' + escHtml(it.full || it.label) + '</b>' +
            '<span>' + escHtml(relTypeName(it.type)) + ' · 关联 ' + fmtN(it.deg || 0) + (inside ? ' · 在图里' : ' · 不在本图') + '</span></button>';
        } else {
          h += '<button type="button" class="rel-node" data-rel-hit="' + idx + '">' +
            '<span class="rel-node-name">' + escHtml(it.full || it.label) + '</span>' +
            '<span class="rel-node-sub"><span class="rel-tag">' + escHtml(relTypeName(it.type)) + '</span>' +
            '<span>关联 ' + fmtN(it.deg || 0) + '</span><span>' + (inside ? '在图里' : '不在本图') + '</span></span></button>';
        }
      });
    }
    h += '<div class="rel-actions"><button type="button" class="' + (mobile ? 'm-rel-btn' : 'rel-btn') + '" data-rel-search-clear="1">清除检索</button></div>' + closeWrap;
    return h;
  }
  function relClusterListHTML(mobile) {
    var id = REL.routeCluster;
    if (!id || id === 'documents') return '';
    var items = (window.KH_FOCUS_ITEMS && window.KH_FOCUS_ITEMS[id]) ||
      (id === 'topics' ? (window.KH_TOPICS || []) : []);
    if (!items || !items.length) return '';
    var c = BY_ID[id] || { name: id };
    var h = '<div class="' + (mobile ? 'm-rel-sec' : 'rel-sec') + '">' + escHtml(c.name) +
      '的内容<em>目录，不一定都画进图谱</em></div>';
    items.slice(0, 9).forEach(function (it) {
      if (mobile) {
        h += '<div class="m-rel-row"><b>' + escHtml(it.title) + '</b><span>' + escHtml(it.meta) + '</span></div>';
      } else {
        h += '<div class="rel-node"><span class="rel-node-name">' + escHtml(it.title) + '</span>' +
          '<span class="rel-node-sub"><span>' + escHtml(it.meta) + '</span></span></div>';
      }
    });
    return h;
  }
  function relLinkTypesHTML(mobile) {
    var map = {};
    relDisplayLinks(mobile).forEach(function (e) { map[e.t] = (map[e.t] || 0) + 1; });
    var keys = Object.keys(map);
    if (!keys.length) return '';
    keys.sort(function (a, b) { return map[b] - map[a]; });
    var top = keys.slice(0, mobile ? 6 : 6);
    (REL.edgeFocus || []).forEach(function (t) { if (map[t] && top.indexOf(t) < 0) top.push(t); });
    var cls = mobile ? 'm-reltype' : 'rel-reltype';
    var active = !!(REL.edgeFocus && REL.edgeFocus.length);
    var h = '<div class="' + (mobile ? 'm-rel-sec' : 'rel-sec') + '">关系类型<em>LINES</em></div>' +
      '<div class="' + (mobile ? 'm-reltypes' : 'rel-reltypes') + '">';
    h += '<button type="button" class="' + cls + (active ? '' : ' is-on') +
      '" data-rel-edge="__all" aria-pressed="' + (active ? 'false' : 'true') + '" title="显示全部关系类型">全部</button>';
    top.forEach(function (t) {
      var on = active && REL.edgeFocus.indexOf(t) >= 0;
      h += '<button type="button" class="' + cls + (on ? ' is-on' : '') +
        '" data-rel-edge="' + escHtml(t) + '" aria-pressed="' + (on ? 'true' : 'false') +
        '" title="只看「' + escHtml(relEdgeName(t)) + '」关系">' +
        '<i class="rel-edot" style="background:' + relEdgeColor(t) + '"></i>' +
        escHtml(relEdgeName(t)) + ' <em>' + fmtN(map[t]) + '</em></button>';
    });
    h += '</div>';
    return h;
  }
  function relMoreHTML(mobile) {
    var limit = mobile ? REL.displayLimitMobile : REL.displayLimit;
    if (!limit) limit = mobile ? REL_DEFAULT_NODES_MOBILE : REL_DEFAULT_NODES;
    limit = Math.min(REL.nodes.length, limit);
    var shown = relDisplayNodes(mobile).length;
    var h = '<div class="' + (mobile ? 'm-rel-more' : 'rel-more') + '">';
    if (limit < REL.nodes.length) {
      h += '<button type="button" class="' + (mobile ? 'm-rel-btn warm' : 'rel-btn is-warm') +
        '" data-rel-more="' + (mobile ? 'mobile' : 'desktop') + '">显示更多节点</button>' +
        '<span>已显示 ' + fmtN(shown) + ' / ' + fmtN(REL.nodes.length) + ' 个抽样节点</span>';
    } else {
      h += '<span>已显示全部 ' + fmtN(shown) + ' 个抽样节点；全库其余节点可在上方检索</span>';
    }
    return h + '</div>';
  }
  function relDefaultHTML(mobile) {
    var h = '';
    var nodes = relDisplayNodes(mobile), links = relDisplayLinks(mobile);
    var meta = REL.meta || {};
    if (mobile) {
      h += '<div class="m-rel-card"><div class="m-rel-count">图中 ' + fmtN(nodes.length) +
        ' 个节点 / ' + fmtN(links.length) +
        ' 条关系<br>全库 ' + fmtN(meta.total_nodes || 0) + ' 个节点 / ' +
        fmtN(meta.total_edges || 0) + ' 条关系</div>' +
        '<div class="m-rel-note"><b>点 = 一个知识节点</b>，<b>线 = 两个节点之间的真实关系</b>；颜色区分类型，越粗权重越高，箭头表示方向。</div>' +
        '<div class="m-rel-sec">节点类型</div><div class="m-rel-chips">' + relTypeChips(true) + '</div>' +
        (REL.note ? '<div class="m-rel-note">' + escHtml(REL.note) + '</div>' : '') +
        relLinkTypesHTML(true) +
        relClusterListHTML(true) +
        relMoreHTML(true) +
        '<div class="m-rel-note">默认只画关联最多的一批节点和最近新增；点一颗星，图上只留下它和直接邻居，可继续点邻居。每 30 秒检查新知识。</div></div>';
      return h;
    }
    h += '<div class="rel-default"><h2 class="rel-title">知识关系网络</h2>' +
      '<div class="rel-stat-line">图中 <b>' + fmtN(nodes.length) + '</b> 个节点 · <b>' +
      fmtN(links.length) + '</b> 条关系</div>' +
      '<div class="rel-sec">节点类型<em>LEGEND</em></div><div class="rel-chips">' + relTypeChips(false) + '</div>' +
      (REL.note ? '<div class="rel-note">' + escHtml(REL.note) + '</div>' : '') +
      relLinkTypesHTML(false) +
      relClusterListHTML(false) +
      relMoreHTML(false) +
      '</div>';
    return h;
  }
  function relRenderPanel() {
    relUpdateSummary();
    var body = document.getElementById('rel-body');
    if (!body) return;
    var h;
    if (REL.error) {
      h = '<div class="rel-empty">关系图谱读取失败：' + escHtml(REL.error) + '。请刷新页面重试。</div>';
    } else if (REL.loading || !REL.loaded) {
      h = '<div class="rel-empty">正在读取知识图谱…</div>';
    } else if (REL.outside) {
      h = relOutsideHTML(REL.outside, false);
    } else if (REL.selectedId && REL.byId[REL.selectedId]) {
      h = relDetailHTML(REL.byId[REL.selectedId], false);
    } else if (REL.search.done) {
      h = relSearchHTML(false);
    } else {
      h = relDefaultHTML(false);
    }
    body.innerHTML = h;
    body.scrollTop = 0;
    relUpdateZoomUI();
  }
  function relMobileHTML() {
    var s = liveStats || {};
    var h = '<button type="button" class="m-back" data-mview="overview">‹ 回到总览</button>' +
      '<div class="m-hero"><div class="m-kicker">L1 · 关系图谱</div>' +
      '<h1>每一条线，<br>都有来处。</h1>' +
      '<p>点 = 一个知识节点；线 = 两个节点之间的真实知识关系（提到/共现/属于/负责/支撑…），越粗权重越高；箭头表示方向。点节点进入它的关联网络。</p></div>';
    if (!REL.loaded) {
      h += REL.error ? '<div class="m-rel-empty">关系图谱读取失败：' + escHtml(REL.error) + '。</div>'
        : '<div class="m-rel-empty">正在读取知识图谱…</div>';
      return h;
    }
    h += '<div class="m-rel-live' + (REL.growth ? ' is-new' : '') + '" id="m-rel-live">' +
      escHtml(relLiveText()) + '</div>';
    var cards = '';
    if (REL.outside) cards = relOutsideHTML(REL.outside, true);
    else if (REL.selectedId && REL.byId[REL.selectedId]) cards = relDetailHTML(REL.byId[REL.selectedId], true);
    h += '<div class="m-rel-search"><input id="m-rel-q" type="search" autocomplete="off" value="' +
      escHtml(REL.search.q || '') + '" placeholder="找节点：数字化转型、国电电力…" aria-label="检索节点">' +
      '<button type="button" id="m-rel-go">查找</button></div>';
    if (cards) return h + cards;
    if (REL.search.done) return h + relSearchHTML(true);
    h += relDefaultHTML(true);
    return h;
  }
  function relMobileLabelsHTML() {
    if (!REL.loaded) {
      var c = BY_ID[selected] || BY_ID.topics;
      return mobileClusterLabel(c, 'm-gtag-focus', 50, 86);
    }
    var mzoom = relCameraFor(true).zoom;
    var hubs = relHubNodes(true, mzoom > 2.1 ? 10 : (mzoom > 1.35 ? 8 : 7), REL.selectedId);
    var h = '';
    hubs.forEach(function (n) {
      var p = relScreenPos(n, true);
      h += '<button type="button" class="m-gtag m-gtag-rel" data-rel-node="' + escHtml(n.id) + '" ' +
        'style="left:' + (p.x / MW * 100).toFixed(2) + '%;top:' + (p.y / MH * 100).toFixed(2) + '%" ' +
        'title="' + escHtml(n.label + ' · ' + relTypeName(n.type) + ' · 关联 ' + fmtN(n.degree)) + '">' +
        '<i class="m-cdot" style="--cc:' + relTypeColor(n.type) + '"></i>' +
        '<b>' + escHtml(relShort(n.label, 9)) + '</b></button>';
    });
    return h;
  }
  /* 把 /api/nebula 的原始数据装进 REL。首次叫是加载，之后叫是实时更新：
     记录新增的节点/关系，给它们一段「长出来」的高亮动画。 */
  function relLinkKey(e) {
    var a = String(e.from || ''), b = String(e.to || '');
    var lo = a < b ? a : b, hi = a < b ? b : a;
    return lo + '|' + hi + '|' + String(e.t || 'related');
  }
  /* S-738：从已拿到的抽样图里再取一份「画得清楚」的默认子图。
     优先高度数节点（保留少量最近新增），边先保证每个点至少有一条，再按权重补满预算。 */
  function relPickSubset(limit, linkLimit, recentQuota) {
    var sorted = REL.byDegree || [];
    var chosen = [], picked = {};
    function addNode(n) {
      if (!n || picked[n.id]) return;
      picked[n.id] = 1; chosen.push(n);
    }
    var i;
    if (recentQuota) {
      var recentN = 0;
      for (i = 0; i < sorted.length && recentN < recentQuota; i++) {
        if (sorted[i].recent && !picked[sorted[i].id]) { addNode(sorted[i]); recentN++; }
      }
    }
    for (i = 0; i < sorted.length && chosen.length < limit; i++) addNode(sorted[i]);
    var cand = REL.links.filter(function (e) { return picked[e.from] && picked[e.to]; });
    cand.sort(function (a, b) { return b.w - a.w; });
    var gotEdge = {}, outLinks = [], has = {};
    function addEdge(e) {
      var k = relLinkKey(e);
      if (gotEdge[k]) return false;
      gotEdge[k] = 1; outLinks.push(e);
      has[e.from] = 1; has[e.to] = 1;
      return true;
    }
    var byNode = {};
    cand.forEach(function (e) {
      (byNode[e.from] = byNode[e.from] || []).push(e);
      (byNode[e.to] = byNode[e.to] || []).push(e);
    });
    /* 每个点先保住一条边：避免出现没有关系的孤星。 */
    var byDeg = chosen.slice().sort(function (a, b) { return b.degree - a.degree; });
    byDeg.forEach(function (n) {
      if (has[n.id] || outLinks.length >= linkLimit) return;
      var list = byNode[n.id] || [];
      for (var j = 0; j < list.length; j++) {
        if (addEdge(list[j])) break;
      }
    });
    for (i = 0; i < cand.length && outLinks.length < linkLimit; i++) {
      if (!gotEdge[relLinkKey(cand[i])]) addEdge(cand[i]);
    }
    var nodes = chosen.filter(function (n) { return has[n.id] || !cand.length; });
    var keep = {};
    nodes.forEach(function (n) { keep[n.id] = 1; });
    var links = outLinks.filter(function (e) { return keep[e.from] && keep[e.to]; });
    var pulses = links.slice().sort(function (a, b) { return b.w - a.w; }).slice(0, 60);
    return { nodes: nodes, links: links, pulses: pulses };
  }
  function relRebuildDisplay() {
    var total = REL.nodes.length;
    var dLimit = Math.max(1, Math.min(total || 1, REL.displayLimit || REL_DEFAULT_NODES));
    var mLimit = Math.max(1, Math.min(total || 1, REL.displayLimitMobile || REL_DEFAULT_NODES_MOBILE));
    var dLinks = Math.max(REL_DEFAULT_LINKS, Math.round(REL_DEFAULT_LINKS * dLimit / REL_DEFAULT_NODES));
    var mLinks = Math.max(REL_DEFAULT_LINKS_MOBILE, Math.round(REL_DEFAULT_LINKS_MOBILE * mLimit / REL_DEFAULT_NODES_MOBILE));
    REL.display = {
      desktop: relPickSubset(dLimit, Math.min(REL.links.length, dLinks), 8),
      mobile: relPickSubset(mLimit, Math.min(REL.links.length, mLinks), 6)
    };
    var glow = {};
    REL.display.desktop.nodes.forEach(function (n) { glow[n.id] = 1; });
    REL.display.mobile.nodes.forEach(function (n) { glow[n.id] = 1; });
    REL.glowSet = glow;
    REL.hubs.desktop = REL.display.desktop.nodes.slice(0, 48).map(function (n) { return n.id; });
    REL.hubs.mobile = REL.display.mobile.nodes.slice(0, 36).map(function (n) { return n.id; });
  }
  function relShowMore(mobile) {
    relStopCruise();
    var key = mobile ? 'displayLimitMobile' : 'displayLimit';
    var step = mobile ? REL_MORE_STEP_MOBILE : REL_MORE_STEP;
    var cur = REL[key] || (mobile ? REL_DEFAULT_NODES_MOBILE : REL_DEFAULT_NODES);
    if (cur >= REL.nodes.length) return;
    REL[key] = Math.min(REL.nodes.length, cur + step);
    relRebuildDisplay();
    REL.cam[mobile ? 'mobile' : 'desktop'] = null;
    hideRelTip();
    relRenderPanel();
    renderMobile();
    needsRedraw = true;
    relUpdateZoomUI();
  }
  function relApplyGraphData(d) {
    var first = !REL.loaded;
    var oldNodesById = {}, oldLinksByKey = {};
    if (!first) {
      REL.nodes.forEach(function (n) { oldNodesById[n.id] = n; });
      REL.links.forEach(function (e) { oldLinksByKey[relLinkKey(e)] = e; });
    }
    var defs = { entity: '#38BDF8', concept: '#A78BFA', source: '#4C8DFF', conversation: '#34D399', idea: '#F472B6', decision: '#FBBF24' };
    var types = (d.clusters || []).map(function (c) {
      return { id: c.id, name: c.name || relTypeName(c.id), color: c.color || defs[c.id] || '#9fb3c8' };
    });
    if (!types.length) {
      Object.keys(defs).forEach(function (id) { types.push({ id: id, name: relTypeName(id), color: defs[id] }); });
    }
    var colorMap = {};
    types.forEach(function (t) { colorMap[t.id] = t.color; });
    var counts = {};
    var byId = {};
    var nodes = (d.nodes || []).map(function (n, i) {
      var lab = String(n.label == null ? n.id : n.label).trim() || n.id;
      var x = Number(n.x), y = Number(n.y);
      if (!isFinite(x) || !isFinite(y)) {
        var a = i * 2.399 + 0.7;
        x = Math.cos(a) * 420; y = Math.sin(a) * 420;
      }
      var node = {
        id: String(n.id), label: lab, full: lab, type: n.cluster || n.type || '',
        degree: Number(n.d) || 0, color: colorMap[n.cluster] || defs[n.cluster] || '#9fb3c8',
        x: x, y: y, recent: !!(n.r || n.recent), path: n.p || ''
      };
      counts[node.type] = (counts[node.type] || 0) + 1;
      byId[node.id] = node;
      return node;
    });
    var links = [], adj = {}, maxW = 1, linkTypes = {};
    (d.links || []).forEach(function (l) {
      var a = byId[l.from], b = byId[l.to];
      if (!a || !b || a === b) return;
      var w = Number(l.w) || 1;
      var t = String(l.t || l.type || 'related');
      var sym = relEdgeSymmetric(t);
      var e = { from: l.from, to: l.to, w: w, t: t, sym: sym, a: a, b: b };
      links.push(e);
      if (w > maxW) maxW = w;
      linkTypes[t] = (linkTypes[t] || 0) + 1;
      (adj[l.from] = adj[l.from] || []).push({ id: l.to, w: w, t: t, dir: sym ? 'both' : 'out' });
      (adj[l.to] = adj[l.to] || []).push({ id: l.from, w: w, t: t, dir: sym ? 'both' : 'in' });
    });
    var sorted = nodes.slice().sort(function (a, b) { return b.degree - a.degree; });
    var maxDeg = 1;
    nodes.forEach(function (n) { if (n.degree > maxDeg) maxDeg = n.degree; });
    var ext = relExtent(nodes);
    var newNodes = [], removedNodes = [], newLinks = [], removedLinks = [], changedLinks = [];
    if (!first) {
      nodes.forEach(function (n) { if (!oldNodesById[n.id]) newNodes.push(n.id); });
      var newKeys = {};
      links.forEach(function (e) {
        var k = relLinkKey(e);
        newKeys[k] = 1;
        var old = oldLinksByKey[k];
        if (!old) newLinks.push(k);
        else if (Math.abs(Number(old.w) - e.w) > 1e-9) changedLinks.push(k);
      });
      Object.keys(oldNodesById).forEach(function (id) { if (!byId[id]) removedNodes.push(oldNodesById[id]); });
      Object.keys(oldLinksByKey).forEach(function (k) { if (!newKeys[k]) removedLinks.push(oldLinksByKey[k]); });
    }
    var prevSelected = REL.selectedId;
    REL.nodes = nodes; REL.byId = byId; REL.links = links; REL.adj = adj; REL.byDegree = sorted;
    REL.linkTypes = linkTypes;
    if (REL.edgeFocus && REL.edgeFocus.length) {
      REL.edgeFocus = REL.edgeFocus.filter(function (t) { return !!linkTypes[t]; });
      if (!REL.edgeFocus.length) REL.edgeFocus = null;
    }
    REL.types = types; REL.counts = counts; REL.meta = d.meta || {};
    REL.maxDeg = maxDeg; REL.maxW = maxW;
    REL.minX = ext.minX; REL.maxX = ext.maxX; REL.minY = ext.minY; REL.maxY = ext.maxY;
    relRebuildDisplay();
    if (first || !REL.cam.desktop) REL.cam.desktop = null;
    if (first || !REL.cam.mobile) REL.cam.mobile = null;
    if (!first) {
      if (prevSelected && !byId[prevSelected]) {
        REL.selectedId = null; REL.outside = null;
        REL.cam.desktop = null; REL.cam.mobile = null;
      }
      if (REL.outside && !byId[REL.outside.id]) REL.outside = null;
      REL.growth = (newNodes.length || removedNodes.length || newLinks.length ||
        removedLinks.length || changedLinks.length)
        ? { nodes: newNodes, removedNodes: removedNodes, links: newLinks,
            removedLinks: removedLinks, changedLinks: changedLinks, start: performance.now() }
        : null;
    }
    REL.loaded = true; REL.loading = false; REL.error = '';
    REL.sig = String(d.sig || d.ts || '');
    REL.ts = Number(d.ts) || 0;
    REL.lastSync = Date.now();
    if (first) {
      REL.cam.desktop = null; REL.cam.mobile = null;
      REL.revealAt = performance.now();
      REL.growth = null;
    }
    relUpdateZoomUI();
    /* 默认停在「适应全图」，不自动扎进高倍局部；手机端保留既有的轻巡航。 */
    if (first && REL.nodes.length && mobileGraphActive() && relCanAutoCruise()) {
      relStartCruise(true);
    }
    return { first: first, nodes: newNodes.length, links: newLinks.length,
             removedNodes: removedNodes.length, removedLinks: removedLinks.length,
             changedLinks: changedLinks.length };
  }
  function relLiveText() {
    if (!REL.loaded && !REL.lastSync) return '';
    var t = REL.lastSync ? new Date(REL.lastSync) : null;
    var hhmmss = t ? two(t.getHours()) + ':' + two(t.getMinutes()) + ':' + two(t.getSeconds()) : '--:--:--';
    var g = REL.growth;
    if (g) {
      var bits = [];
      if (g.nodes.length) bits.push('节点 +' + fmtN(g.nodes.length));
      if (g.removedNodes.length) bits.push('节点 -' + fmtN(g.removedNodes.length));
      if (g.links.length) bits.push('关系 +' + fmtN(g.links.length));
      if (g.removedLinks.length) bits.push('关系 -' + fmtN(g.removedLinks.length));
      if (g.changedLinks.length) bits.push('权重变化 ' + fmtN(g.changedLinks.length));
      if (bits.length) return '图谱刚刚更新：' + bits.join(' / ') + ' · 同步 ' + hhmmss;
    }
    return '实时 · 上次同步 ' + hhmmss;
  }
  function relUpdateLiveLine() {
    var el = document.getElementById('rel-live');
    var txt = relLiveText();
    if (el) {
      el.textContent = txt;
      el.classList.toggle('is-new', !!REL.growth);
    }
    var mel = document.getElementById('m-rel-live');
    if (mel) {
      mel.textContent = txt;
      mel.classList.toggle('is-new', !!REL.growth);
    }
  }
  function relAfterGraphUpdate(res) {
    if (REL.pendingSelect && REL.byId[REL.pendingSelect]) {
      var pid = REL.pendingSelect, pm = REL.pendingSelectMobile;
      REL.pendingSelect = null;
      relSelectNode(pid, { center: !pm, mobile: pm, mobileScroll: pm });
    }
    relApplyOverviewGraphs();
    relRenderPanel();
    renderMobile();
    relUpdateLiveLine();
    needsRedraw = true;
    if (REL.growth) {
      var gAt = REL.growth;
      setTimeout(function () {
        if (REL.growth !== gAt) return;
        REL.growth = null;
        relUpdateLiveLine();
        needsRedraw = true;
      }, 8000);
    }
  }
  function relSchedulePoll() {
    if (REL.pollTimer) clearTimeout(REL.pollTimer);
    REL.pollTimer = setTimeout(relPoll, 30000);
  }
  function relPoll() {
    if (REL.pollTimer) { clearTimeout(REL.pollTimer); REL.pollTimer = null; }
    REL.pollTimer = null;
    if (document.hidden) { relSchedulePoll(); return; }
    if (!REL.loaded) { relEnsureGraph(); return; }
    /* 每 30 秒只看一次很小的 meta；数字变了才去拉 1.2MB 的完整图。
       这样既能发现知识/关系增长，又不会每半分钟下载一遍全图。 */
    apiGet('/api/nebula/meta').then(function (m) {
      var cur = REL.meta || {};
      var changed = !!(m && m.sig && REL.sig && m.sig !== REL.sig);
      changed = changed || ['docs', 'shown_nodes', 'shown_links', 'total_nodes', 'total_edges']
        .some(function (k) { return Number(m && m[k] || 0) !== Number(cur[k] || 0); });
      if (!changed) {
        REL.lastSync = Date.now();
        relUpdateLiveLine();
        return null;
      }
      return apiGet('/api/nebula').then(function (d) {
        var sig = String(d.sig || d.ts || '');
        if (sig && REL.sig && sig !== REL.sig) {
          var res = relApplyGraphData(d);
          relAfterGraphUpdate(res);
        } else {
          REL.lastSync = Date.now();
          REL.ts = Number(d.ts) || REL.ts;
          REL.meta = d.meta || REL.meta;
          relUpdateLiveLine();
        }
        return null;
      });
    }).catch(function () {
      /* 单次失败不打断；下一轮继续 */
    }).then(function () {
      relSchedulePoll();
    });
  }
  function relScheduleKpagesPoll() {
    if (REL.kpagesTimer) clearTimeout(REL.kpagesTimer);
    REL.kpagesTimer = setTimeout(relPollKpages, 300000);
  }
  function relPollKpages() {
    if (REL.kpagesTimer) { clearTimeout(REL.kpagesTimer); REL.kpagesTimer = null; }
    REL.kpagesTimer = null;
    if (document.hidden) { relScheduleKpagesPoll(); return; }
    apiGet('/api/kpages?limit=9').then(function (d) {
      var pages = (d && d.pages) || [];
      var sig = pages.map(function (p) { return String(p.id || p.title || ''); }).join('|') + '|' +
        pages.map(function (p) { return (p.tags || []).join(','); }).join('|');
      if (sig !== REL.kpagesSig) {
        REL.kpagesSig = sig;
        REL.kpagesRaw = pages;
        relApplyOverviewGraphs();
        relRenderPanel();
        renderMobile();
        relUpdateLiveLine();
        needsRedraw = true;
      }
      relScheduleKpagesPoll();
    }).catch(function () {
      relScheduleKpagesPoll();
    });
  }
  function relEnsureGraph() {
    if (REL.loaded || REL.loading) return;
    REL.loading = true;
    REL.error = '';
    relRenderPanel();
    apiGet('/api/nebula').then(function (d) {
      var res = relApplyGraphData(d);
      if (currentView === 'focus' && loc.cluster && !REL.typeFocus && !REL.note) {
        REL.typeFocus = relTypesForCluster(loc.cluster);
        REL.note = relNoteForCluster(loc.cluster);
      }
      relAfterGraphUpdate(res);
      relSchedulePoll();
      relScheduleKpagesPoll();
    }).catch(function (err) {
      REL.loading = false;
      REL.error = (err && err.message) || '读取失败';
      relRenderPanel();
      renderMobile();
      needsRedraw = true;
      relSchedulePoll();
    });
  }
  /* ── 概览五团：每团也画真实节点（不再用手绘星座） ────────────────────
   * 从 REL 里按类型取真实节点、真实关系，按真实坐标压进星团大小；
   * hover/点星点直接看名字与关系，图上每颗星都能追到数据。 */
  function relBuildGraphMini(seedTypes, seedN, ctxN) {
    if (!REL.loaded || !REL.nodes.length) return null;
    var seeds = REL.nodes.filter(function (n) { return seedTypes.indexOf(n.type) >= 0; })
      .sort(function (a, b) { return b.degree - a.degree; }).slice(0, seedN);
    if (!seeds.length) return null;
    var chosen = {};
    seeds.forEach(function (n) { chosen[n.id] = 1; });
    if (ctxN) {
      var cand = {};
      seeds.forEach(function (n) {
        (REL.adj[n.id] || []).forEach(function (e) {
          if (!chosen[e.id] && REL.byId[e.id]) cand[e.id] = Math.max(cand[e.id] || 0, e.w);
        });
      });
      Object.keys(cand).sort(function (a, b) { return cand[b] - cand[a]; }).slice(0, ctxN)
        .forEach(function (id) { chosen[id] = 1; });
    }
    var arr = Object.keys(chosen).map(function (id) { return REL.byId[id]; }).filter(Boolean);
    if (arr.length < 2) return null;
    var links = REL.links.filter(function (l) { return chosen[l.from] && chosen[l.to]; });
    if (links.length > 48) links = links.slice().sort(function (a, b) { return b.w - a.w; }).slice(0, 48);
    var ext = relExtent(arr);
    var w = Math.max(1, ext.maxX - ext.minX), h = Math.max(1, ext.maxY - ext.minY);
    var s = Math.min(3, Math.min(218 / w, 190 / h));
    var cx = (ext.minX + ext.maxX) / 2, cy = (ext.minY + ext.maxY) / 2;
    var idx = {}, local = [], meta = [], root = 0;
    arr.forEach(function (n, i) {
      idx[n.id] = i;
      local.push([(n.x - cx) * s, (n.y - cy) * s]);
      meta.push({ kind: 'graph', id: n.id, label: n.label, type: n.type, degree: n.degree, color: n.color });
      if (n.degree > arr[root].degree) root = i;
    });
    var edges = [];
    links.forEach(function (l) {
      if (idx[l.from] == null || idx[l.to] == null) return;
      edges.push([idx[l.from], idx[l.to]]);
    });
    return { nodes: local, edges: edges, root: root, meta: meta };
  }
  function relBuildKpageMini() {
    var pages = (REL.kpagesRaw || []).slice(0, 9);
    if (!pages.length) return null;
    var n = pages.length, nodes = [], meta = [];
    for (var i = 0; i < n; i++) {
      var p = pages[i], a = -Math.PI / 2 + i * TAU / n;
      var rad = 64 + ((i * 37) % 46);
      nodes.push([Math.cos(a) * rad, Math.sin(a) * rad * .88]);
      meta.push({
        kind: 'kpage', id: p.id || ('kp' + i), label: p.title || '未命名知识页',
        type: '知识页', degree: 0, category: p.category || '其他',
        chars: Number(p.chars) || 0, summary: p.summary || '',
        tags: (p.tags || []).slice(), related: []
      });
    }
    var pairs = [];
    for (var x = 0; x < n; x++) {
      for (var y = x + 1; y < n; y++) {
        var ta = meta[x].tags, tb = meta[y].tags, shared = [];
        ta.forEach(function (t) { if (tb.indexOf(t) >= 0) shared.push(t); });
        var sameCat = meta[x].category === meta[y].category;
        if (!shared.length && !sameCat) continue;
        var w = shared.length * 2 + (sameCat ? 1 : 0);
        pairs.push({ i: x, j: y, w: w, shared: shared, sameCat: sameCat });
        meta[x].degree++; meta[y].degree++;
        meta[x].related.push({ title: meta[y].label, w: w, shared: shared, sameCat: sameCat });
        meta[y].related.push({ title: meta[x].label, w: w, shared: shared, sameCat: sameCat });
      }
    }
    meta.forEach(function (m) {
      m.related.sort(function (a, b) { return b.w - a.w; });
      m.related = m.related.slice(0, 5);
    });
    pairs.sort(function (a, b) { return b.w - a.w; });
    var root = 0;
    meta.forEach(function (m, i) { if (m.degree > meta[root].degree) root = i; });
    return {
      nodes: nodes,
      edges: pairs.slice(0, 28).map(function (e) { return [e.i, e.j]; }),
      root: root, meta: meta
    };
  }
  function relApplyOverviewGraphs() {
    if (!REL.loaded) return;
    var g;
    if ((g = relBuildGraphMini(['concept'], 14, 6))) BY_ID.topics.graph = g;
    if ((g = relBuildGraphMini(['source'], 16, 0))) BY_ID.documents.graph = g;
    if ((g = relBuildGraphMini(['source'], 10, 10))) BY_ID.sources.graph = g;
    if ((g = relBuildGraphMini(['conversation', 'idea', 'decision'], 12, 4))) BY_ID.conversations.graph = g;
    if ((g = relBuildKpageMini())) BY_ID.knowledge.graph = g;
    else BY_ID.knowledge.graph = relPlaceholderGraph();
    scene = K.createScene(W, H, CLUSTERS);
    window.__KHUniverse && (window.__KHUniverse.scene = scene);
    if (mScene || mCanvas) {
      mScene = null;
      if (mCanvas) ensureMobileScene();
    }
    CARD_IDS.forEach(function (id) {
      var w = scene.modelFor(id).weight;
      if (state && state.clusters[id]) state.clusters[id].weight = w;
      if (mState && mState.clusters[id]) mState.clusters[id].weight = w;
    });
    STAR_HOVER = null;
    hideRelTip();
    needsRedraw = true;
  }
  function starNodeAt(x, y, mobile) {
    var st = mobile ? mState : state;
    if (!st) return null;
    var best = null, bestD = 1e9, reach = mobile ? 16 : 10;
    CARD_IDS.forEach(function (id) {
      var c = st.clusters[id], cl = BY_ID[id];
      if (!c || c.opacity < .25 || !cl || !cl.graph || !cl.graph.meta || !cl.graph.meta.length) return;
      var nodes = cl.graph.nodes;
      for (var i = 0; i < nodes.length && i < cl.graph.meta.length; i++) {
        var nx = c.x + nodes[i][0] * c.scale, ny = c.y + nodes[i][1] * c.scale;
        var dx = x - nx, dy = y - ny, d = dx * dx + dy * dy;
        if (d <= reach * reach && d < bestD) {
          bestD = d;
          best = { cluster: id, index: i, meta: cl.graph.meta[i], x: nx, y: ny };
        }
      }
    });
    return best;
  }
  function openGraphNode(id, mobile) {
    if (!REL.byId[id]) return;
    if (currentView !== 'focus') applyView('focus', { history: 'push' });
    if (REL.loaded) relSelectNode(id, { center: !mobile, mobile: !!mobile, mobileScroll: false });
    else { REL.pendingSelect = id; REL.pendingSelectMobile = !!mobile; }
  }
  function starCardOpen(meta) {
    var el = document.getElementById('star-card');
    if (!el || !meta) return;
    var title = document.getElementById('star-card-title');
    var body = document.getElementById('star-card-body');
    if (title) title.textContent = meta.label || '知识页';
    var h = '<div class="sc-meta">' + escHtml(meta.category || '其他') +
      (meta.chars ? ' · ' + fmtN(meta.chars) + ' 字' : '') +
      (meta.degree != null ? ' · 同批关联 ' + fmtN(meta.degree) + ' 页' : '') + '</div>';
    if (meta.summary) h += '<p class="sc-sum">' + escHtml(meta.summary) + '</p>';
    if (meta.tags && meta.tags.length) {
      h += '<div class="sc-sec">标签<em> TAGS</em></div><div class="sc-tags">' +
        meta.tags.map(function (t) { return '<span class="sc-tag">' + escHtml(t) + '</span>'; }).join('') + '</div>';
    }
    h += '<div class="sc-sec">同批知识页里和它相连的<em>RELATIONS</em></div>';
    if (!meta.related || !meta.related.length) {
      h += '<div class="sc-meta">最新这批知识页里没有共享标签/同分类的邻居。</div>';
    } else {
      meta.related.forEach(function (r) {
        var why = r.shared && r.shared.length ? '共享：' + r.shared.join('、') : '同分类';
        h += '<div class="sc-row"><b>' + escHtml(r.title) + '</b><em>' + escHtml(why) + '</em></div>';
      });
    }
    h += '<div class="sc-sec">说明</div><div class="sc-meta">这里展示的是概览里从最新 9 篇知识页抽样出来的关系；' +
      '不是知识页全文索引，也没有把分类目录伪装成图谱节点。</div>';
    if (body) body.innerHTML = h;
    el.hidden = false;
  }
  function starCardClose() {
    var el = document.getElementById('star-card');
    if (el) el.hidden = true;
  }
  function hideRelTip() {
    var t = document.getElementById('rel-tip');
    if (t) t.hidden = true;
  }
  function showRelTip(node, p) {
    var t = document.getElementById('rel-tip');
    if (!t || !node) return;
    t.innerHTML = '<b>' + escHtml(node.label) + '</b><span>' + escHtml(relTypeName(node.type)) +
      ' · 全库关联 ' + fmtN(node.degree) + '</span>';
    t.style.left = Math.max(8, Math.min(W - 240, p.x + 16)) + 'px';
    t.style.top = Math.max(8, Math.min(H - 72, p.y + 16)) + 'px';
    t.hidden = false;
  }
  function relDrawLabel(g, node, strong, rects) {
    var text = relShort(node.label, strong ? 22 : 16);
    /* 舞台在 iframe 里会整体缩小；标签按反比例放大，落到屏幕上仍是
       约 10~11px，否则 0.82 倍舞台上只有 7px，等于没有字。 */
    var ui = Math.max(.7, STAGE_SCALE || 1);
    var fs = (strong ? 11 : 10) / ui;
    g.font = (strong ? '500 ' : '400 ') + fs + 'px "Noto Sans CJK SC","PingFang SC","Microsoft YaHei",sans-serif';
    var tw = g.measureText(text).width;
    var bw = tw + fs * 0.9, bh = fs * 1.55;
    var r = relNodeRadius(node, false);
    var cand = [
      { x: node._sx + r + 6, y: node._sy - bh / 2 },
      { x: node._sx - r - 6 - bw, y: node._sy - bh / 2 },
      { x: node._sx - bw / 2, y: node._sy - r - bh - 5 },
      { x: node._sx - bw / 2, y: node._sy + r + 5 }
    ];
    var pick = null;
    for (var i = 0; i < cand.length; i++) {
      var x = cand[i].x, y = cand[i].y, ok = true;
      if (x < 4 || y < 4 || x + bw > W - 4 || y + bh > H - 4) continue;
      for (var j = 0; j < rects.length; j++) {
        var q = rects[j];
        if (x < q.x + q.w + 3 && x + bw + 3 > q.x && y < q.y + q.h + 3 && y + bh + 3 > q.y) { ok = false; break; }
      }
      if (ok) { pick = { x: x, y: y, w: bw, h: bh }; break; }
    }
    if (!pick) {
      if (!strong) return;
      pick = { x: cand[0].x, y: cand[0].y, w: bw, h: bh };
    }
    g.fillStyle = strong ? 'rgba(5,6,8,.86)' : 'rgba(3,4,6,.72)';
    g.fillRect(pick.x, pick.y, pick.w, pick.h);
    g.fillStyle = strong ? 'rgba(255,247,228,.98)' : 'rgba(247,243,233,.88)';
    g.textAlign = 'left';
    g.textBaseline = 'middle';
    g.fillText(text, pick.x + fs * 0.45, pick.y + pick.h / 2 + .5);
    rects.push(pick);
  }
  var REL_GLOW = {};
  function relGlowSprite(color) {
    if (REL_GLOW[color]) return REL_GLOW[color];
    var c = document.createElement('canvas');
    c.width = c.height = 64;
    var x = c.getContext('2d');
    var gr = x.createRadialGradient(32, 32, 0, 32, 32, 32);
    gr.addColorStop(0, relHexA(color, .95));
    gr.addColorStop(.22, relHexA(color, .55));
    gr.addColorStop(.58, relHexA(color, .14));
    gr.addColorStop(1, relHexA(color, 0));
    x.fillStyle = gr;
    x.fillRect(0, 0, 64, 64);
    REL_GLOW[color] = c;
    return c;
  }
  function relDrawArrowHead(g, e, size, alpha) {
    if (!e || !e.a || !e.b) return;
    var ax = e.a._sx, ay = e.a._sy, bx = e.b._sx, by = e.b._sy;
    if (ax == null || ay == null || bx == null || by == null) return;
    var dx = bx - ax, dy = by - ay, len = Math.sqrt(dx * dx + dy * dy);
    if (len < 10) return;
    var ux = dx / len, uy = dy / len, t = .76;
    var x = ax + dx * t, y = ay + dy * t, half = size * .55;
    g.globalAlpha = alpha;
    g.fillStyle = relEdgeColor(e.t);
    g.beginPath();
    g.moveTo(x + ux * size, y + uy * size);
    g.lineTo(x - ux * size * .55 - uy * half, y - uy * size * .55 + ux * half);
    g.lineTo(x - ux * size * .55 + uy * half, y - uy * size * .55 - ux * half);
    g.closePath();
    g.fill();
  }
  function drawRelationGraph(g, now, mobile) {
    if (!REL.loaded) {
      g.save();
      g.fillStyle = 'rgba(240,236,226,.36)';
      g.font = '12px "Noto Sans CJK SC","PingFang SC",sans-serif';
      g.textAlign = 'center';
      g.fillText(REL.error ? ('关系图谱读取失败：' + REL.error) : '正在读取知识图谱…', W / 2, H / 2);
      g.restore();
      return;
    }
    var nodes = relDisplayNodes(mobile), links = relDisplayLinks(mobile);
    var cam = relCameraFor(mobile);
    var focusId = REL.selectedId || REL.hoverId;
    var focusNode = focusId ? REL.byId[focusId] : null;
    if (focusNode && !REL.byId[focusId]) focusNode = null;
    var nbr = {};
    if (focusNode) {
      (REL.adj[focusId] || []).forEach(function (e) { nbr[e.id] = 1; });
    }
    var hasTypeFocus = !!(REL.typeFocus && REL.typeFocus.length);
    nodes.forEach(function (n) {
      var p = relScreenPos(n, mobile, cam);
      n._sx = p.x; n._sy = p.y;
    });
    var reveal = 1;
    if (REL.revealAt && !reducedMotion) {
      reveal = Math.max(0, Math.min(1, (now - REL.revealAt) / 420));
      reveal = 1 - Math.pow(1 - reveal, 3);
    }
    var growth = REL.growth && (now - REL.growth.start) < 8000 ? REL.growth : null;
    var growthNodes = {}, growthLinks = {}, growthChanged = {};
    if (growth) {
      growth.nodes.forEach(function (id) { growthNodes[id] = 1; });
      growth.links.forEach(function (k) { growthLinks[k] = 1; });
      growth.changedLinks.forEach(function (k) { growthChanged[k] = 1; });
    }
    g.save();
    g.lineCap = 'round';
    /* 一层很淡的星云底光，让关系线不再浮在纯黑上；只是氛围，不代表数据。 */
    var vp = relViewport(mobile);
    var bgx = vp.x + vp.w / 2, bgy = vp.y + vp.h / 2;
    var bgr = Math.max(vp.w, vp.h) * .62;
    var bgg = g.createRadialGradient(bgx, bgy, 0, bgx, bgy, bgr);
    bgg.addColorStop(0, 'rgba(72,104,170,.11)');
    bgg.addColorStop(.52, 'rgba(60,84,140,.045)');
    bgg.addColorStop(1, 'rgba(0,0,0,0)');
    g.fillStyle = bgg;
    g.fillRect(vp.x, vp.y, vp.w, vp.h);

    /* 先画所有普通关系；按权重分 4 档，线越粗越亮，权重越高。
       选中/悬停一个节点时，它的关系最后用暖金色提亮。 */
    g.globalCompositeOperation = 'lighter';
    g.globalAlpha = reveal;
    var relMaxW = Math.max(1, REL.maxW);
    var baseAlphas = focusNode ? [.034, .030, .026, .022] : [.13, .18, .25, .34];
    var baseWidths = mobile ? [.42, .60, .88, 1.22] : [.50, .72, 1.06, 1.52];
    for (var wi = 0; wi < 4; wi++) {
      g.beginPath();
      for (var li = 0; li < links.length; li++) {
        var le = links[li];
        if (focusNode && (le.from === focusId || le.to === focusId)) continue;
        var ratio = Math.sqrt(Math.max(0, le.w) / relMaxW);
        var bucket = ratio < .18 ? 0 : ratio < .36 ? 1 : ratio < .58 ? 2 : 3;
        if (bucket !== wi) continue;
        g.moveTo(le.a._sx, le.a._sy);
        g.lineTo(le.b._sx, le.b._sy);
      }
      g.strokeStyle = 'rgba(158,184,220,' + baseAlphas[wi] + ')';
      g.lineWidth = baseWidths[wi];
      g.stroke();
    }
    if (growth && growth.links.length) {
      var gt = Math.max(0, Math.min(1, (now - growth.start) / 8000));
      g.beginPath();
      for (var gi = 0; gi < links.length; gi++) {
        var ge = links[gi];
        if (!growthLinks[relLinkKey(ge)]) continue;
        g.moveTo(ge.a._sx, ge.a._sy);
        g.lineTo(ge.b._sx, ge.b._sy);
      }
      g.strokeStyle = 'rgba(255,226,168,' + (.80 * (1 - gt)).toFixed(3) + ')';
      g.lineWidth = 2.0;
      g.stroke();
    }
    if (growth && growth.changedLinks.length) {
      var ct = Math.max(0, Math.min(1, (now - growth.start) / 8000));
      g.beginPath();
      for (var ci = 0; ci < links.length; ci++) {
        var ce = links[ci];
        if (!growthChanged[relLinkKey(ce)]) continue;
        g.moveTo(ce.a._sx, ce.a._sy);
        g.lineTo(ce.b._sx, ce.b._sy);
      }
      g.strokeStyle = 'rgba(120,220,255,' + (.82 * (1 - ct)).toFixed(3) + ')';
      g.lineWidth = 2.2;
      g.stroke();
    }
    if (growth && growth.removedLinks.length) {
      var rt = Math.max(0, Math.min(1, (now - growth.start) / 8000));
      g.beginPath();
      growth.removedLinks.forEach(function (re) {
        if (!re.a || !re.b) return;
        var pa = relScreenPos(re.a, mobile, cam), pb = relScreenPos(re.b, mobile, cam);
        g.moveTo(pa.x, pa.y);
        g.lineTo(pb.x, pb.y);
      });
      g.strokeStyle = 'rgba(255,116,116,' + (.72 * (1 - rt)).toFixed(3) + ')';
      g.lineWidth = 1.6;
      g.stroke();
    }

    /* 强关系上缓慢游走的流光：只是给星空一点呼吸感，节点/关系本身仍来自真实数据。 */
    var pulses = relDisplayPulses(mobile);
    if (pulses.length) {
      for (var pi = 0; pi < pulses.length; pi++) {
        var pe = pulses[pi];
        if (pe.a._sx == null || pe.b._sx == null) continue;
        if (focusNode && pe.from !== focusId && pe.to !== focusId) continue;
        var pt = ((now * .000042 + pi * .137) % 1 + 1) % 1;
        var px = pe.a._sx + (pe.b._sx - pe.a._sx) * pt;
        var py = pe.a._sy + (pe.b._sy - pe.a._sy) * pt;
        var pcol = relEdgeColor(pe.t);
        var psprite = relGlowSprite(pcol);
        g.globalAlpha = reveal * (focusNode ? .55 : .42);
        g.drawImage(psprite, px - 7, py - 7, 14, 14);
        g.globalAlpha = reveal * (focusNode ? .95 : .72);
        g.fillStyle = pcol;
        g.beginPath();
        g.arc(px, py, mobile ? 1.15 : 1.4, 0, TAU);
        g.fill();
      }
      g.globalAlpha = reveal;
    }

    if (focusNode) {
      var hotWidths = mobile ? [.55, .80, 1.20, 1.65] : [.65, .95, 1.40, 1.95];
      var hotGroups = {};
      for (var fi = 0; fi < links.length; fi++) {
        var e2 = links[fi];
        if (e2.from !== focusId && e2.to !== focusId) continue;
        var r2 = Math.sqrt(Math.max(0, e2.w) / relMaxW);
        var b2 = r2 < .18 ? 0 : r2 < .36 ? 1 : r2 < .58 ? 2 : 3;
        var hk = (e2.t || 'related') + '|' + b2;
        (hotGroups[hk] = hotGroups[hk] || []).push(e2);
      }
      Object.keys(hotGroups).forEach(function (hk) {
        var parts = hk.split('|'), ht = parts.slice(0, -1).join('|') || 'related';
        var hi = parseInt(parts[parts.length - 1], 10) || 0;
        g.beginPath();
        hotGroups[hk].forEach(function (he) {
          g.moveTo(he.a._sx, he.a._sy);
          g.lineTo(he.b._sx, he.b._sy);
        });
        g.strokeStyle = relHexA(relEdgeColor(ht), hi < 2 ? .62 : .82);
        g.lineWidth = hotWidths[hi];
        g.stroke();
      });
    }

    /* 有向关系画箭头：同一条线既是真实关系，也要看得出方向。
       对称关系（共现/相关/同义/对立）不画箭头；全图约 555 条有向边，箭头不会淹没网络。
       选中/悬停时把关联边箭头加粗提亮，关系类型筛选时给筛选结果。 */
    g.save();
    g.globalCompositeOperation = 'source-over';
    var arrowSize = mobile ? (focusNode ? 3.6 : 2.8) : (focusNode ? 4.4 : 3.4);
    var arrowAlpha = focusNode ? .9 : ((REL.edgeFocus && REL.edgeFocus.length) ? .72 : .56);
    for (var ai = 0; ai < links.length; ai++) {
      var ae = links[ai];
      if (ae.sym) continue;
      if (focusNode && ae.from !== focusId && ae.to !== focusId) continue;
      relDrawArrowHead(g, ae, arrowSize, arrowAlpha);
    }
    g.restore();

    /* 节点先铺一层柔光，再画实心星核。颜色 = 真实类型；半径按全库关联数。 */
    g.globalCompositeOperation = 'lighter';
    for (var gi2 = 0; gi2 < nodes.length; gi2++) {
      var gn = nodes[gi2];
      var ga = .88;
      if (focusNode) ga = (gn.id === focusId || nbr[gn.id]) ? 1 : .085;
      else if (hasTypeFocus) ga = REL.typeFocus.indexOf(gn.type) >= 0 ? 1 : .13;
      if (ga < .32) continue;
      if (!mobile && !focusNode && !hasTypeFocus && REL.glowSet && !REL.glowSet[gn.id]) continue;
      var grr = relNodeRadius(gn, mobile);
      var gcol = relTypeColor(gn.type);
      var gspr = relGlowSprite(gcol);
      var gs = grr * (mobile ? 5.2 : 5.6);
      g.globalAlpha = reveal * ga * (mobile ? .72 : .64);
      g.drawImage(gspr, gn._sx - gs, gn._sy - gs, gs * 2, gs * 2);
    }
    g.globalAlpha = reveal;
    g.globalCompositeOperation = 'source-over';
    for (var ni = 0; ni < nodes.length; ni++) {
      var n = nodes[ni];
      var alpha = .88;
      if (focusNode) alpha = (n.id === focusId || nbr[n.id]) ? 1 : .085;
      else if (hasTypeFocus) alpha = REL.typeFocus.indexOf(n.type) >= 0 ? 1 : .13;
      var rr = relNodeRadius(n, mobile);
      var col = relTypeColor(n.type);
      g.globalAlpha = reveal * alpha;
      g.fillStyle = col;
      g.beginPath();
      g.arc(n._sx, n._sy, rr, 0, TAU);
      g.fill();
      if (n.id === focusId) {
        g.globalAlpha = reveal;
        g.strokeStyle = 'rgba(255,234,190,.92)';
        g.lineWidth = 1.1;
        g.beginPath();
        g.arc(n._sx, n._sy, rr + 3.2, 0, TAU);
        g.stroke();
      }
      if (growthNodes[n.id]) {
        var gp = 1 - Math.max(0, Math.min(1, (now - growth.start) / 8000));
        g.globalAlpha = reveal;
        g.strokeStyle = 'rgba(255,236,190,' + (.85 * gp).toFixed(3) + ')';
        g.lineWidth = 1.4;
        g.beginPath();
        g.arc(n._sx, n._sy, rr + 5 + 7 * (1 - gp), 0, TAU);
        g.stroke();
      }
    }
    if (growth && growth.removedNodes.length) {
      var rnT = Math.max(0, Math.min(1, (now - growth.start) / 8000));
      g.globalCompositeOperation = 'lighter';
      growth.removedNodes.forEach(function (rn) {
        var rp = relScreenPos(rn, mobile, cam);
        g.globalAlpha = reveal * (.75 * (1 - rnT));
        g.strokeStyle = 'rgba(255,120,120,.9)';
        g.lineWidth = 1.3;
        g.beginPath();
        g.arc(rp.x, rp.y, 6 + 5 * (1 - rnT), 0, TAU);
        g.stroke();
      });
      g.globalCompositeOperation = 'source-over';
    }
    g.globalAlpha = reveal;
    g.globalCompositeOperation = 'source-over';

    /* 桌面常驻标签：按屏幕距离挑出不重叠的枢纽；手机用 DOM 标签（可点）。 */
    if (!mobile) {
      var gzoom = relCameraFor(false).zoom;
      var labelLimit;
      if (REL.selectedId) labelLimit = 8;
      else if (gzoom <= 1.05) labelLimit = 6;
      else if (gzoom <= 1.4) labelLimit = 10;
      else if (gzoom <= 1.9) labelLimit = 14;
      else if (gzoom <= 2.6) labelLimit = 20;
      else labelLimit = 30;
      var hubs = relHubNodes(false, labelLimit, focusId);
      var rects = [];
      hubs.forEach(function (hn) {
        if (hn._sx == null) return;
        relDrawLabel(g, hn, hn.id === focusId, rects);
      });
    }
    g.restore();
  }
  function nodeCount(d) { return Math.max(1, Number(d.count) || 1); }

  /* 规则：原始文档不超过上限时逐篇展示；超过上限时按 category 聚合，
   * 聚合后仍超过上限就只保留前 limit-1 组，其余合并成「其他 N 类」。
   * 这条规则只依赖输入长度，不依赖接口，接入实时数据后节点数仍有硬上限。 */
  function aggregateDocuments(items, limit) {
    var arr = (items || []).filter(Boolean);
    if (!arr.length) return [];
    limit = Math.max(1, limit || 8);
    if (arr.length <= limit) {
      return arr.map(function (d, i) {
        return {
          key: d.key || ('doc-' + i), title: d.title || '未命名文档',
          count: nodeCount(d), kind: d.kind || 'doc', type: d.type || 'DOC',
          category: d.category || '', meta: d.meta || '', aggregated: false
        };
      });
    }
    var buckets = {}, order = [];
    arr.forEach(function (d) {
      var cat = d.category || d.type || '未分类';
      if (!buckets[cat]) {
        buckets[cat] = { key: 'group:' + cat, title: cat, count: 0, children: 0, kind: 'group', type: '文档域', category: cat, meta: '', aggregated: true };
        order.push(cat);
      }
      buckets[cat].count += nodeCount(d);
      buckets[cat].children += 1;
    });
    var groups = order.map(function (k) { return buckets[k]; }).sort(function (a, b) { return b.count - a.count; });
    if (groups.length <= limit) return groups;
    var kept = groups.slice(0, limit - 1), rest = groups.slice(limit - 1);
    var restCount = 0, restChildren = 0;
    rest.forEach(function (g) { restCount += g.count; restChildren += g.children; });
    kept.push({
      key: 'group:rest', title: '其他 ' + rest.length + ' 类', count: restCount, children: restChildren,
      kind: 'group', type: '聚合', category: '聚合', meta: '', aggregated: true
    });
    return kept;
  }

  function docOrbitPos(i, n) {
    var frac = n <= 1 ? .45 : i / (n - 1);
    var a = DOC_ORBIT.start + (DOC_ORBIT.end - DOC_ORBIT.start) * frac;
    var x = Math.cos(a) * DOC_ORBIT.rx, y = Math.sin(a) * DOC_ORBIT.ry;
    var cr = Math.cos(DOC_ORBIT.rot), sr = Math.sin(DOC_ORBIT.rot);
    return { x: DOC_ORBIT.cx + x * cr - y * sr, y: DOC_ORBIT.cy + x * sr + y * cr };
  }

  function updateDocSummary(nodes) {
    if (!docSummary) return;
    var total = docData.reduce(function (n, d) { return n + nodeCount(d); }, 0);
    if (docData.length <= docLimit()) {
      docSummary.textContent = '独立展示：' + fmtN(total) + ' 篇文档 · ' + nodes.length + ' 个星体';
    } else if (docData.every(function (d) { return d.kind === 'group'; })) {
      docSummary.textContent = '自动聚合：' + docData.length + ' 个分类 · ' + fmtN(total) + ' 篇 → ' + nodes.length + ' 个星体';
    } else {
      docSummary.textContent = '自动聚合：' + fmtN(docData.length) + ' 篇文档 → ' + nodes.length + ' 个星体';
    }
  }

  function updateDocNodesSelected() {
    Array.prototype.forEach.call(document.querySelectorAll('.doc-node'), function (el) {
      el.classList.toggle('is-selected', el.getAttribute('data-doc-key') === docSelectedKey);
      el.setAttribute('aria-pressed', el.getAttribute('data-doc-key') === docSelectedKey ? 'true' : 'false');
    });
  }

  function updateDocDetail(node) {
    if (!node) return;
    var headline = document.getElementById('ap-headline');
    var copy = document.getElementById('ap-copy');
    var tags = document.getElementById('ap-tags');
    var foot = document.getElementById('ap-foot');
    if (headline) headline.textContent = node.title;
    if (copy) {
      copy.textContent = node.kind === 'group' || node.aggregated
        ? '当前聚合 ' + node.children + ' 类，共 ' + fmtN(node.count) + ' 篇文档；星体沿文档星团的局部轨道排布。'
        : (node.meta || ('文档 · ' + node.type + ' · ' + fmtN(node.count) + ' 篇'));
    }
    if (tags) {
      tags.innerHTML = '<span class="ap-tag"># ' + escHtml(node.category || node.type || '文档') + '</span>' +
        '<span class="ap-tag"># ' + (node.aggregated ? '聚合星体' : '文档星体') + '</span>' +
        '<span class="ap-tag"># L2 文档</span>';
    }
    if (foot) foot.textContent = fmtN(node.count) + ' DOCS';
  }

  function renderDocNodes() {
    if (!docField) return;
    var limit = docLimit();
    docNodes = aggregateDocuments(docData, limit);
    docField.innerHTML = docNodes.map(function (node, i) {
      var p = docOrbitPos(i, docNodes.length);
      var isGroup = node.kind === 'group' || node.aggregated;
      var meta = isGroup
        ? (node.children > 1 ? '合并 ' + node.children + ' 类 · ' + fmtN(node.count) + ' 篇'
                             : '文档域 · ' + fmtN(node.count) + ' 篇')
        : (node.meta || (node.type + ' · 独立文档'));
      var count = isGroup ? '<span class="doc-count">' + fmtN(node.count) + '<em>篇</em></span>' : '';
      var label = '打开文档星体：' + node.title + '，' + fmtN(node.count) + ' 篇';
      return '<button class="doc-node' + (isGroup ? ' is-aggregate' : '') + '" type="button" ' +
        'data-doc-key="' + escHtml(node.key) + '" data-cluster="documents" ' +
        'style="left:' + p.x.toFixed(1) + 'px;top:' + p.y.toFixed(1) + 'px" aria-label="' + escHtml(label) + '">' +
        '<i class="doc-star" aria-hidden="true"></i>' +
        '<span class="doc-copy"><span class="doc-title">' + escHtml(node.title) + '</span>' +
        '<span class="doc-meta">' + escHtml(meta) + '</span></span>' + count + '</button>';
    }).join('');
    Array.prototype.forEach.call(docField.querySelectorAll('.doc-node'), function (el, i) {
      var node = docNodes[i];
      var src = 'doc-documents';
      el.addEventListener('pointerenter', function () { hoveredDocKey = node.key; setHover(src, 'documents'); });
      el.addEventListener('pointerleave', function () { clearHover(src); });
      el.addEventListener('focus', function () { hoveredDocKey = node.key; setHover(src, 'documents'); });
      el.addEventListener('blur', function () { clearHover(src); });
      el.addEventListener('click', function () {
        docSelectedKey = node.key;
        updateDocNodesSelected();
        updateDocDetail(node);
        setPanel(true);
      });
    });
    updateDocSummary(docNodes);
    updateDocNodesSelected();
    if (docSelectedKey) {
      var current = docNodes.filter(function (n) { return n.key === docSelectedKey; })[0];
      updateDocDetail(current || docNodes[0]);
    } else if (docNodes[0]) {
      updateDocDetail(docNodes[0]);
    }
  }

  function docStats() {
    return {
      source: docData.length,
      sourceTotal: docData.reduce(function (n, d) { return n + nodeCount(d); }, 0),
      limit: docLimit(),
      nodes: docNodes.length,
      aggregated: docNodes.filter(function (n) { return n.kind === 'group' || n.aggregated; }).length
    };
  }

  function setDocData(items) {
    docData = Array.isArray(items) ? items.slice() : [];
    docSelectedKey = null;
    renderDocNodes();
    return docStats();
  }

  /* ── 实时数据接入 ──────────────────────────────────────────────────
   * 首屏仍用 clusters.js 的快照兜底；/nebula/universe/ 一打开就并行拉取
   * /api/stats、/api/topics、/api/nebula/tree、/api/doc_inventory、/api/conversations、
   * /api/kpages?limit=9，把可见的节点计数、L1 样本、L2 业务域、图例、
   * 指标、30 天对话曲线和问答口径一次性换成真实值。 */
  function setLiveData(live) {
    if (!live) return;
    liveStats = live.stats || liveStats;
    var i, id;
    if (live.kpagesRaw) {
      REL.kpagesRaw = live.kpagesRaw.slice();
      REL.kpagesSig = REL.kpagesRaw.map(function (p) { return String(p.id || p.title || ''); }).join('|') + '|' +
        REL.kpagesRaw.map(function (p) { return (p.tags || []).join(','); }).join('|');
      if (REL.loaded) relApplyOverviewGraphs();
    }

    if (live.clusters) {
      CARD_IDS.forEach(function (cid) {
        var c = BY_ID[cid], patch = live.clusters[cid];
        if (!c || !patch) return;
        if (patch.countText != null) c.countText = patch.countText;
        if (patch.meta != null) c.meta = patch.meta;
        if (patch.unit != null) c.unit = patch.unit;
      });
      CARD_IDS.forEach(function (cid) {
        var c = BY_ID[cid];
        var tag = tagEls[cid];
        if (tag) {
          var tc = tag.querySelector('.ct-count');
          if (tc) tc.textContent = c.countText;
          tag.setAttribute('aria-label', '聚焦 ' + c.name + '，' + c.countText + ' ' + c.unit);
        }
        var rail = railEls[cid];
        if (rail) {
          var rc = rail.querySelector('.rail-count');
          if (rc) rc.textContent = c.countText;
        }
      });
    }

    if (live.hero) {
      var hb = document.querySelectorAll('.hero-counts b');
      var hv = [live.hero.clusters, live.hero.nodes, live.hero.edges];
      for (i = 0; i < hb.length && i < hv.length; i++) {
        if (hv[i] != null) hb[i].textContent = hv[i];
      }
    }

    if (live.metrics) {
      var mv = [live.metrics.docs, live.metrics.nodes, live.metrics.edges, live.metrics.topics];
      metricTargets = metricEls.map(function (el, idx) {
        var v = Number(mv[idx]);
        return isFinite(v) ? v : (parseInt(el.getAttribute('data-target'), 10) || 0);
      });
      metricEls.forEach(function (el, idx) { el.setAttribute('data-target', metricTargets[idx]); });
      setMetricsFinal();
    }

    if (live.legend && window.KH_LEGEND) {
      window.KH_NODE_TYPES = live.legend;
      if (legendList) legendList.innerHTML = window.KH_LEGEND();
    }

    if (live.focus) {
      window.KH_FOCUS_ITEMS = live.focus;
      if (live.topics) window.KH_TOPICS = live.topics;
      if (fanItemsFor === selected) {
        buildFanItems(selected);
        measureFanTargets();
      }
    }

    if (live.docs) setDocData(live.docs);

    if (live.activity && live.activity.length >= 2) {
      chartRaw = live.activity.slice();
      buildChartPoints();
      drawChart(1);
    }
    if (live.activityLabels) {
      var spans = document.querySelectorAll('#chart-dates span');
      for (i = 0; i < spans.length && i < live.activityLabels.length; i++) {
        spans[i].textContent = live.activityLabels[i];
      }
    }
    var chartMeta = document.getElementById('chart-meta');
    if (chartMeta && live.activityTotal != null) {
      chartMeta.textContent = '最近 30 天 · ' + fmtN(live.activityTotal) + ' 条';
    }

    var kicker = document.getElementById('panel-kicker-meta');
    if (kicker) kicker.textContent = '实时数据' + (live.updatedAt ? ' · ' + live.updatedAt : '');

    var cap = document.getElementById('library-caption-meta');
    if (cap && live.libraryLabel) cap.textContent = live.libraryLabel;

    if (askAnswer && /^正在读取实时数据/.test(askAnswer.textContent || '')) {
      var top = live.topTopic;
      askAnswer.textContent = '实时数据已接入：文档 ' + fmtN(liveStats.docs) + ' 篇、节点 ' +
        fmtN(liveStats.nodes) + ' 个、关系 ' + fmtN(liveStats.edges) + ' 条' +
        (top ? '；主题关联最多的是「' + top.name + '」（' + fmtN(top.count) + ' 条）。' : '。');
    }

    var st = liveStats || {};
    window.KH_METRICS = {
      nodes: fmtN(st.nodes), edges: fmtN(st.edges), clusters: '5',
      topics: String(live.topicCount != null ? live.topicCount : (st.topicCount || '')),
      docs: fmtN(st.docs), kpages: fmtN(st.kpages),
      conversations: fmtN(st.conv_msgs), sources: fmtN((st.types || {}).source)
    };
    document.title = currentView === 'overview' ? '知识中枢 · 知识星图' :
      currentView === 'focus' ? '关系图谱 · 知识中枢' : '文档库 · 星团内部 · 知识中枢';
    relRenderPanel();
    renderMobile();
  }

  /* 手机 / 竖屏平板：同一套星团数据，单独画一张 360×500 的竖屏星图。
     列表仍在星图下方，作为可读的明细入口；数据与桌面共用 clusters / liveStats / docData。 */
  var mobileRoot = document.getElementById('mobile-universe');
  var mobileTabs = document.getElementById('m-tabs');
  var mobileTags = document.getElementById('m-tags');
  var mobileKicker = document.getElementById('m-graph-kicker');
  var mobileContent = document.getElementById('m-content');

  function mobileKickerText(view) {
    var c = BY_ID[selected] || BY_ID.topics;
    if (view === 'overview') return 'L0 · 知识宇宙';
    if (view === 'focus') {
      if (!REL.loaded) return 'L1 · 关系图谱 · 读取中';
      var f = (REL.edgeFocus && REL.edgeFocus.length)
        ? ' · 只看 ' + REL.edgeFocus.map(relEdgeName).join('、') : '';
      return 'L1 · 关系图谱 · ' + (REL.selectedId ? '聚焦 ' + fmtN(relDisplayNodes(true).length) + ' 节点'
        : '抽样 ' + fmtN(REL.display.mobile.nodes.length) + ' 节点') + f;
    }
    return 'L2 · 文档星团内部';
  }

  /* 手机星图上的文字：总览是五团标签，聚焦是选中星团的名称/数量，
     文档页是六个文档业务域星体。没有这些字，画布上的星座只是抽象线条。 */
  function mobileClusterLabel(c, className, x, y) {
    var root = c.climate ? c.climate.root : [242, 209, 138];
    return '<div class="m-gtag ' + className + '" style="left:' + x + '%;top:' + y + '%">' +
      '<i class="m-cdot" style="--cc:' + cssRgb(root) + '"></i>' +
      '<b>' + escHtml(c.name) + '</b><em>' + escHtml(c.countText) + ' ' + escHtml(c.unit) + '</em></div>';
  }

  function mobileLibraryLabels() {
    var docs = BY_ID.documents || BY_ID.topics;
    var nodes = aggregateDocuments(docData, 6);
    var slots = [
      [20, 21], [50, 17], [80, 21],
      [20, 79], [50, 83], [80, 79]
    ];
    var html = '';
    nodes.slice(0, slots.length).forEach(function (n, i) {
      html += '<div class="m-gtag m-gtag-doc" style="left:' + slots[i][0] + '%;top:' + slots[i][1] + '%" ' +
        'title="' + escHtml(n.title + ' · ' + fmtN(n.count) + ' 篇') + '">' +
        '<b>' + escHtml(n.title) + '</b><em>' + escHtml(fmtN(n.count)) + ' 篇</em></div>';
    });
    html += mobileClusterLabel(docs, 'm-gtag-cluster', 50, 92);
    return html;
  }

  function mobileTagHTML(view) {
    if (view === 'overview') {
      return CLUSTERS.map(function (c) {
        var p = M_POS[c.id];
        var root = c.climate ? c.climate.root : [242, 209, 138];
        return '<button type="button" class="m-ctag" data-mfocus="' + c.id + '" ' +
          'style="left:' + (p.x / MW * 100).toFixed(2) + '%;top:' +
          (p.labelY / MH * 100).toFixed(2) + '%" ' +
          'aria-label="聚焦 ' + c.name + '，' + c.countText + ' ' + c.unit + '">' +
          '<i class="m-cdot" style="--cc:' + cssRgb(root) + '"></i>' +
          escHtml(c.name) + '<em>' + escHtml(c.countText) + '</em></button>';
      }).join('');
    }
    if (view === 'focus') {
      return relMobileLabelsHTML();
    }
    return mobileLibraryLabels();
  }

  /* 手机三档焦距：总览五团绕核，聚焦单团放大，文档直接进入文档星团。
     坐标是独立的 360×500 设计坐标，不缩放 1440×900 桌面舞台。 */
  function makeMobileTarget(view, sel) {
    var t = {
      core: { x: M_CORE.x, y: M_CORE.y, scale: .44, opacity: 1 },
      orbitAlpha: 1, beam: 1, fanAlpha: 0, localOrbit: 0, clusters: {}
    };
    if (view === 'focus') {
      t.core = { x: 54, y: 82, scale: .30, opacity: .82 };
      t.orbitAlpha = .34;
    } else if (view === 'library') {
      t.core = { x: -120, y: 250, scale: .30, opacity: 0 };
      t.orbitAlpha = 0; t.beam = 0; t.localOrbit = .9;
    }
    CARD_IDS.forEach(function (id) {
      var weight = scene.modelFor(id).weight;
      if (view === 'overview') {
        var p = M_POS[id];
        t.clusters[id] = {
          x: p.x, y: p.y, scale: .44, opacity: 1, highlight: 0,
          bend: (BEAM_BEND[id] || 0) * .35, strength: .20, weight: weight
        };
      } else if (view === 'focus') {
        if (id === sel) {
          t.clusters[id] = {
            x: 180, y: 235, scale: 1.32, opacity: 1, highlight: .35,
            bend: 0, strength: .28, weight: weight
          };
        } else {
          t.clusters[id] = {
            x: 180, y: 235, scale: .10, opacity: 0, highlight: 0,
            bend: 0, strength: 0, weight: weight
          };
        }
      } else if (id === 'documents') {
        t.clusters[id] = {
          x: 180, y: 250, scale: 1.05, opacity: 1, highlight: .45,
          bend: 0, strength: 0, weight: weight
        };
      } else {
        t.clusters[id] = {
          x: 180, y: 250, scale: .10, opacity: 0, highlight: 0,
          bend: 0, strength: 0, weight: weight
        };
      }
    });
    return t;
  }

  function syncMobileView(force) {
    var key = currentView + '|' + selected;
    if (!mState || force) {
      mState = cloneState(makeMobileTarget(currentView, selected));
      mTransition = null;
      mMobileKey = key;
    } else if (key !== mMobileKey) {
      mTransition = {
        from: cloneState(mState),
        to: cloneState(makeMobileTarget(currentView, selected)),
        start: performance.now(), duration: TRANSITION_MS
      };
      mMobileKey = key;
    }
    needsRedraw = true;
  }

  function updateMobileTransition(now) {
    if (!mTransition) return;
    var t = Math.max(0, Math.min(1, (now - mTransition.start) / mTransition.duration));
    var e = t < .5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
    mState = t >= 1 ? mTransition.to : lerpState(mTransition.from, mTransition.to, e);
    if (t >= 1) mTransition = null;
    needsRedraw = true;
  }

  function ensureMobileScene() {
    if (!mScene) mScene = K.createScene(MW, MH, CLUSTERS);
  }

  function setupMobileCanvas() {
    if (!mobileRoot) return;
    mCanvas = document.getElementById('m-space');
    if (!mCanvas) { mCtx = null; return; }
    mCtx = mCanvas.getContext('2d');
    var dpr = Math.min(window.devicePixelRatio || 1, 2);
    var nw = Math.round(MW * dpr), nh = Math.round(MH * dpr);
    if (mCanvas.width !== nw || mCanvas.height !== nh || mDpr !== dpr) {
      mCanvas.width = nw; mCanvas.height = nh; mDpr = dpr;
    }
    if (mCtx) mCtx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ensureMobileScene();
    setupMobileGraphGestures();
  }

  function mobileGraphActive() {
    return !!(mobileRoot && mCanvas && mobileRoot.offsetParent !== null);
  }

  function mobileClusterAt(x, y) {
    if (!mState) return null;
    var best = null, bestD = 1e9;
    CARD_IDS.forEach(function (id) {
      var c = mState.clusters[id];
      if (c.opacity < .25) return;
      var rad = Math.max(48, 110 * c.scale);
      var dx = x - c.x, dy = y - c.y;
      var d = Math.sqrt(dx * dx + dy * dy);
      if (d < rad && d < bestD) { bestD = d; best = id; }
    });
    return best;
  }

  function drawMobile(now) {
    if (!mCtx || !mScene || !mState) return;
    if (currentView === 'focus') {
      mScene.drawBackground(mCtx, motionTime, [], { quality: quality });
      drawRelationGraph(mCtx, now, true);
      mMobileDraws++;
      return;
    }
    var s = mState;
    var clustersArr = CARD_IDS.map(function (id) {
      var c = s.clusters[id];
      return { id: id, x: c.x, y: c.y, scale: c.scale, opacity: c.opacity, weight: c.weight };
    });
    mCtx.save();
    if (starCameraEnabled()) {
      var mcam = starCameraFor(currentView, true), meff = mcam.base * mcam.zoom;
      mCtx.translate(MW / 2 - mcam.cx * meff, MH / 2 - mcam.cy * meff);
      mCtx.scale(meff, meff);
    }
    mScene.drawBackground(mCtx, motionTime, clustersArr, { quality: quality });
    mScene.drawOrbit(mCtx, s.core.x, s.core.y, s.core.scale, motionTime, s.orbitAlpha, {
      quality: quality, maxRings: currentView === 'overview' ? 0 : 9
    });
    if (s.localOrbit > .01) {
      var dc = s.clusters.documents;
      mScene.drawOrbit(mCtx, dc.x, dc.y, .50, motionTime, s.localOrbit, {
        quality: quality, maxRings: 4, detail: .42
      });
    }
    CARD_IDS.forEach(function (id, idx) {
      var c = s.clusters[id];
      var strength = c.strength * s.beam;
      if (strength <= .004) return;
      var cluster = BY_ID[id];
      var root = cluster.graph.nodes[cluster.graph.root];
      var tx = c.x + root[0] * c.scale;
      var ty = c.y + root[1] * c.scale;
      mScene.drawBeam(mCtx, s.core.x, s.core.y, tx, ty, c.bend, strength, motionTime,
        30 + idx * 7, { quality: quality, reduced: reducedMotion });
    });
    CARD_IDS.forEach(function (id) {
      mScene.drawCluster(mCtx, BY_ID[id], s.clusters[id], motionTime, { quality: quality });
    });
    mScene.drawCore(mCtx, s.core.x, s.core.y, s.core.scale, motionTime, s.core.opacity, coreFlare);
    mCtx.restore();
    mMobileDraws++;
  }

  function mobileGraphInfo() {
    if (!mCanvas) return null;
    var r = mCanvas.getBoundingClientRect();
    return {
      shown: !!(mobileRoot && mobileRoot.offsetParent !== null && r.width > 0 && r.height > 0),
      w: Math.round(r.width), h: Math.round(r.height),
      view: currentView, selected: selected, drawn: mMobileDraws,
      labels: mobileTags ? mobileTags.querySelectorAll('.m-ctag, .m-gtag').length : 0,
      labelText: mobileTags ? (mobileTags.textContent || '').replace(/\s+/g, ' ').trim() : '',
      clusters: CARD_IDS.filter(function (id) {
        return mState && mState.clusters[id] && mState.clusters[id].opacity > .1;
      }).length
    };
  }

  /* 手机聚焦图里的即时节点卡：手指点一颗星，先在图上看到它叫什么、连着谁，
     不用先滚到下面的大列表。 */
  function relRenderMobileNodeCard() {
    var el = document.getElementById('m-nodecard');
    if (!el) return;
    var n = REL.selectedId && REL.byId[REL.selectedId];
    if (currentView !== 'focus' || !REL.loaded || !n || !mobileGraphActive()) {
      el.hidden = true;
      el.innerHTML = '';
      return;
    }
    var adj = relVisibleAdj(n.id).slice().sort(function (a, b) { return b.w - a.w; });
    var h = '<div class="m-nodecard-head"><b>' + escHtml(n.label) + '</b>' +
      '<button type="button" data-rel-clear="1" aria-label="关闭节点卡片">×</button></div>' +
      '<div class="m-nodecard-sub"><i class="rel-dot" style="color:' + relTypeColor(n.type) +
      ';background:' + relTypeColor(n.type) + '"></i>' + escHtml(relTypeName(n.type)) +
      ' · 全库关联 ' + fmtN(n.degree) + '</div>';
    if (adj.length) {
      h += '<div class="m-nodecard-sec">它连着的节点 · 方向</div>';
      adj.slice(0, 3).forEach(function (e) {
        var o = REL.byId[e.id];
        if (!o) return;
        var mark = e.dir === 'out' ? '→' : e.dir === 'in' ? '←' : '↔';
        h += '<button type="button" class="m-nodecard-row" data-rel-node="' + escHtml(o.id) + '">' +
          escHtml(o.label) + ' <em>' + mark + ' ' + escHtml(relTypeName(o.type)) +
          (e.t ? ' · ' + escHtml(relEdgeName(e.t)) : '') + '</em></button>';
      });
    }
    h += '<button type="button" class="m-nodecard-more" data-rel-scroll-detail="1">看全部关系和文档 ↓</button>';
    el.innerHTML = h;
    el.hidden = false;
  }

  function renderMobile() {
    if (!mobileRoot) return;
    var view = currentView;
    var s = liveStats || {};
    var tabs =
      '<button type="button" class="m-tab' + (view === 'overview' ? ' on' : '') + '" data-mview="overview">总览</button>' +
      '<button type="button" class="m-tab' + (view === 'focus' ? ' on' : '') + '" data-mview="focus">图谱</button>' +
      '<button type="button" class="m-tab' + (view === 'library' ? ' on' : '') + '" data-mview="library">文档</button>' +
      '<button type="button" class="m-tab" data-mfocus="conversations">对话</button>';
    if (mobileTabs) mobileTabs.innerHTML = tabs;
    if (mobileKicker) mobileKicker.textContent = mobileKickerText(view);
    if (mobileTags) mobileTags.innerHTML = mobileTagHTML(view);
    if (mCanvas) {
      var canvasLabel = view === 'overview'
        ? '五个星团围绕核心的知识星图'
        : view === 'focus'
          ? ((BY_ID[selected] || BY_ID.topics).name + '星团引力场')
          : '文档星团内部星图';
      mCanvas.setAttribute('aria-label', canvasLabel);
    }
    var html = '';

    if (view === 'overview') {
      var m = window.KH_METRICS || {};
      html += '<div class="m-hero"><div class="m-kicker">L0 · 知识宇宙</div>' +
        '<h1>让每一条链接，<br>双向生长。</h1>' +
        '<p>五个真实星团：文档库、对话记录、知识页、数据来源、主题星系。</p></div>' +
        '<div class="m-kpis">' +
        '<div class="m-kpi"><b>' + fmtN(s.docs != null ? s.docs : m.docs) + '</b><span>文档 DOCS</span></div>' +
        '<div class="m-kpi"><b>' + fmtN(s.nodes != null ? s.nodes : m.nodes) + '</b><span>节点 NODES</span></div>' +
        '<div class="m-kpi"><b>' + fmtN(s.edges != null ? s.edges : m.edges) + '</b><span>关系 LINKS</span></div>' +
        '<div class="m-kpi"><b>' + fmtN((window.KH_TOPICS || []).length) + '</b><span>热门主题 TOPICS</span></div>' +
        '</div>' +
        '<div class="m-title">五个星团</div>';
      CLUSTERS.forEach(function (c) {
        var root = c.climate ? c.climate.root : [242, 209, 138];
        html += '<button type="button" class="m-cluster" data-mfocus="' + c.id + '">' +
          '<span class="m-cname"><i class="m-cdot" style="--cc:' + cssRgb(root) + '"></i>' + escHtml(c.name) + '</span>' +
          '<span class="m-ccount">' + escHtml(c.countText) + ' ' + escHtml(c.unit) + '</span>' +
          '<span class="m-cmeta">' + escHtml(c.meta) + '</span></button>';
      });
      html += '<p class="m-note">点星图里的星团或下方列表进入；横屏 / 电脑宽度自动切回完整舞台。</p>';
    } else if (view === 'focus') {
      html += relMobileHTML();
    } else {
      var docsNodes = aggregateDocuments(docData, 6);
      var total = docData.reduce(function (n, d) { return n + nodeCount(d); }, 0);
      html += '<button type="button" class="m-back" data-mview="overview">‹ 回到总览</button>' +
        '<div class="m-hero"><div class="m-kicker">L2 · 星团内部</div>' +
        '<h1>每一篇，都留下回响。</h1><p>文档星团放大后的真实业务域分布。</p></div>' +
        '<div class="m-doc-sum">' + docData.length + ' 个分类 · ' + fmtN(total) + ' 篇文档 → ' + docsNodes.length + ' 个聚合星体</div>' +
        '<div class="m-items">';
      docsNodes.forEach(function (n) {
        html += '<div class="m-item"><b>' + escHtml(n.title) + ' · ' + fmtN(n.count) + ' 篇</b><span>' +
          escHtml(n.kind === 'group' || n.aggregated
            ? (n.children > 1 ? '合并 ' + n.children + ' 类' : '业务域') : (n.meta || '')) + '</span></div>';
      });
      html += '</div>';
    }
    if (mobileContent) mobileContent.innerHTML = html;
    var mhint = document.getElementById('m-taphint');
    if (mhint) {
      mhint.hidden = !(currentView === 'focus' && REL.loaded && !REL.selectedId &&
        !REL.outside && !REL.search.done);
    }
    relRenderMobileNodeCard();
    needsRedraw = true;
  }
  if (mobileRoot) {
    mobileRoot.addEventListener('click', function (evt) {
      var b = evt.target.closest ? evt.target.closest('button') : null;
      if (b) {
        if (b.hasAttribute('data-mview')) {
          evt.preventDefault();
          applyView(b.getAttribute('data-mview'), { history: 'push' });
        } else if (b.hasAttribute('data-mfocus')) {
          evt.preventDefault();
          openCluster(b.getAttribute('data-mfocus'), 'push');
        }
        return;
      }
      if (evt.target && evt.target.id === 'm-space' && mCanvas) {
        if (performance.now() < relSuppressClickUntil) { relSuppressClickUntil = 0; return; }
        var r = mCanvas.getBoundingClientRect();
        var x = (evt.clientX - r.left) / r.width * MW;
        var y = (evt.clientY - r.top) / r.height * MH;
        if (currentView === 'focus') {
          var hit = relNodeAt(x, y, true);
          if (hit) relSelectNode(hit.id, { mobileScroll: false });
          return;
        }
        if (currentView !== 'overview') return;
        if (starCameraEnabled()) {
          var world = starScreenToWorld(x, y, true);
          x = world.x; y = world.y;
        }
        var starHit = starNodeAt(x, y, true);
        if (starHit) {
          if (starHit.meta.kind === 'kpage') starCardOpen(starHit.meta);
          else openGraphNode(starHit.meta.id, true);
          return;
        }
        var id = mobileClusterAt(x, y);
        if (id) openCluster(id, 'push');
      }
    });
  }

  /* 手机聚焦星图：单指拖动平移，双指捏合缩放（聚焦页才接管 touch-action）。 */
  var mPointers = {}, mGesture = null;
  function mClientPos(pt, rect) {
    return {
      x: (pt.x - rect.left) / rect.width * MW,
      y: (pt.y - rect.top) / rect.height * MH
    };
  }
  function mMidpoint(a, b, rect) {
    return {
      x: ((a.x + b.x) / 2 - rect.left) / rect.width * MW,
      y: ((a.y + b.y) / 2 - rect.top) / rect.height * MH
    };
  }
  function setupMobileGraphGestures() {
    if (!mCanvas || mCanvas.__relGestures) return;
    mCanvas.__relGestures = true;
    mCanvas.addEventListener('pointerdown', function (evt) {
      if (currentView === 'focus') {
        if (!REL.loaded) return;
      } else if (!starCameraEnabled()) {
        return;
      }
      if (evt.pointerType === 'mouse' && evt.button !== 0) return;
      if (currentView === 'focus') relStopCruise(); else starStopCruise();
      mPointers[evt.pointerId] = { x: evt.clientX, y: evt.clientY };
      try { mCanvas.setPointerCapture(evt.pointerId); } catch (e) { /* 老浏览器 */ }
      var ids = Object.keys(mPointers);
      var cam = currentView === 'focus' ? relCameraFor(true) : starCameraFor(currentView, true);
      var rect = mCanvas.getBoundingClientRect();
      if (ids.length === 1) {
        var p = mClientPos(mPointers[ids[0]], rect);
        mGesture = { type: 'pan', id: ids[0], px: p.x, py: p.y, cx: cam.cx, cy: cam.cy, moved: false, rect: rect };
      } else if (ids.length === 2) {
        var a = mPointers[ids[0]], b = mPointers[ids[1]];
        var mid = mMidpoint(a, b, rect);
        var dist = Math.hypot(a.x - b.x, a.y - b.y);
        var eff = cam.base * cam.zoom;
        mGesture = {
          type: 'pinch', dist: Math.max(1, dist), mid: mid, zoom: cam.zoom,
          wx: cam.cx + (mid.x - MW / 2) / eff,
          wy: cam.cy + (mid.y - MH / 2) / eff,
          moved: true, rect: rect
        };
      }
    });
    mCanvas.addEventListener('pointermove', function (evt) {
      if (!mPointers[evt.pointerId] || !mGesture) return;
      if (currentView !== 'focus' && !starCameraEnabled()) return;
      mPointers[evt.pointerId] = { x: evt.clientX, y: evt.clientY };
      var cam = currentView === 'focus' ? relCameraFor(true) : starCameraFor(currentView, true);
      var rect = mGesture.rect;
      if (mGesture.type === 'pan' && mPointers[mGesture.id]) {
        var p = mClientPos(mPointers[mGesture.id], rect);
        var dx = p.x - mGesture.px, dy = p.y - mGesture.py;
        if (Math.abs(dx) + Math.abs(dy) > 5) mGesture.moved = true;
        if (mGesture.moved) {
          var eff = cam.base * cam.zoom;
          cam.cx = mGesture.cx - dx / eff;
          cam.cy = mGesture.cy - dy / eff;
          if (currentView === 'focus') relSyncMobileLabels(); else starApplyCamera();
          relUpdateZoomUI();
          needsRedraw = true;
        }
      } else if (mGesture.type === 'pinch') {
        var ids = Object.keys(mPointers);
        if (ids.length >= 2) {
          var a = mPointers[ids[0]], b = mPointers[ids[1]];
          var mid = mMidpoint(a, b, rect);
          var dist = Math.max(1, Math.hypot(a.x - b.x, a.y - b.y));
          var nz = Math.max(.6, Math.min(6, mGesture.zoom * dist / mGesture.dist));
          var neff = cam.base * nz;
          cam.zoom = nz;
          cam.cx = mGesture.wx - (mid.x - MW / 2) / neff;
          cam.cy = mGesture.wy - (mid.y - MH / 2) / neff;
          if (currentView === 'focus') relSyncMobileLabels(); else starApplyCamera();
          relUpdateZoomUI();
          needsRedraw = true;
        }
      }
    });
    function mEnd(evt) {
      if (!mPointers[evt.pointerId]) return;
      delete mPointers[evt.pointerId];
      if (mGesture && mGesture.moved) relSuppressClickUntil = performance.now() + 180;
      if (!Object.keys(mPointers).length) {
        mGesture = null;
        if (currentView === 'focus') relSyncMobileLabels(true); else starApplyCamera();
      } else if (mGesture && mGesture.type === 'pinch') {
        mGesture = null;
      }
      needsRedraw = true;
    }
    mCanvas.addEventListener('pointerup', mEnd);
    mCanvas.addEventListener('pointercancel', mEnd);
  }

  /* 关系图谱：检索、类型高亮、邻居跳转、相关文档阅读。全部用事件委托，
     手机和桌面共用；重新渲染面板/内容不会丢监听。 */
  var relReaderEl = document.getElementById('rel-reader');
  var relReaderFrame = document.getElementById('rel-reader-frame');
  var relReaderTitle = document.getElementById('rel-reader-title');
  var relReaderMsg = document.getElementById('rel-reader-msg');
  function relOpenReader(path, name) {
    relStopCruise();
    REL.readerOpen = true;
    if (relReaderTitle) relReaderTitle.textContent = name || path;
    var supported = /\.(docx|md|xlsx|xlsm|txt)$/i.test(String(path || ''));
    if (supported) {
      if (relReaderMsg) relReaderMsg.hidden = true;
      if (relReaderFrame) {
        relReaderFrame.hidden = false;
        relReaderFrame.src = '/api/nebula/doc/view?src=' + encodeURIComponent(path);
      }
    } else {
      if (relReaderFrame) { relReaderFrame.src = 'about:blank'; relReaderFrame.hidden = true; }
      if (relReaderMsg) {
        relReaderMsg.hidden = false;
        relReaderMsg.textContent = '这种格式（' + (String(path).split('.').pop() || '').toUpperCase() +
          '）暂不支持网页预览。文件名：' + (name || path);
      }
    }
    if (relReaderEl) relReaderEl.hidden = false;
    setTimeout(function () {
      var c = document.getElementById('rel-reader-close');
      if (c) { try { c.focus(); } catch (e) { /* ignore */ } }
    }, 30);
  }
  function relCloseReader() {
    REL.readerOpen = false;
    if (relReaderEl) relReaderEl.hidden = true;
    if (relReaderFrame) relReaderFrame.src = 'about:blank';
    if (relReaderMsg) relReaderMsg.hidden = true;
  }
  if (relReaderEl) {
    relReaderEl.addEventListener('click', function (evt) {
      if (evt.target === relReaderEl) relCloseReader();
    });
    var relReaderClose = document.getElementById('rel-reader-close');
    if (relReaderClose) relReaderClose.addEventListener('click', relCloseReader);
  }
  var starCardEl = document.getElementById('star-card');
  if (starCardEl) {
    starCardEl.addEventListener('click', function (evt) {
      if (evt.target === starCardEl) starCardClose();
    });
    var starCardCloseBtn = document.getElementById('star-card-close');
    if (starCardCloseBtn) starCardCloseBtn.addEventListener('click', starCardClose);
  }
  document.addEventListener('click', function (evt) {
    var t = evt.target;
    if (!t || !t.closest) return;
    var go = t.closest('#rel-go, #m-rel-go');
    if (go) {
      evt.preventDefault();
      var inp = document.getElementById(go.id === 'rel-go' ? 'rel-q' : 'm-rel-q');
      relDoSearch(inp ? inp.value : '');
      return;
    }
    var zoomBtn = t.closest('[data-rel-zoom]');
    if (zoomBtn) {
      evt.preventDefault();
      var za = zoomBtn.getAttribute('data-rel-zoom');
      if (currentView === 'focus') {
        if (za === 'in') relZoomBy(1.25);
        else if (za === 'out') relZoomBy(.8);
        else relFitView();
      } else if (starIsActive()) {
        if (za === 'in') starZoomBy(1.25);
        else if (za === 'out') starZoomBy(.8);
        else starFitView();
      }
      return;
    }
    var cruiseBtn = t.closest('[data-rel-cruise]');
    if (cruiseBtn) {
      evt.preventDefault();
      if (currentView === 'focus') relToggleCruise();
      else if (starIsActive()) starToggleCruise();
      return;
    }
    var allBtn = t.closest('#rel-all');
    if (allBtn) {
      evt.preventDefault();
      relResetAll();
      return;
    }
    var nodeBtn = t.closest('[data-rel-node]');
    if (nodeBtn) {
      evt.preventDefault();
      relSelectNode(nodeBtn.getAttribute('data-rel-node'), {
        center: false, mobile: mobileGraphActive(), mobileScroll: false
      });
      return;
    }
    var detailBtn = t.closest('[data-rel-scroll-detail]');
    if (detailBtn) {
      evt.preventDefault();
      if (mobileContent) mobileContent.scrollIntoView({ behavior: reducedMotion ? 'auto' : 'smooth', block: 'start' });
      return;
    }
    var typeBtn = t.closest('[data-rel-type]');
    if (typeBtn) {
      evt.preventDefault();
      relToggleType(typeBtn.getAttribute('data-rel-type'));
      return;
    }
    var edgeBtn = t.closest('[data-rel-edge]');
    if (edgeBtn) {
      evt.preventDefault();
      relToggleEdgeType(edgeBtn.getAttribute('data-rel-edge'));
      return;
    }
    var moreBtn = t.closest('[data-rel-more]');
    if (moreBtn) {
      evt.preventDefault();
      relShowMore(moreBtn.getAttribute('data-rel-more') === 'mobile');
      return;
    }
    var hitBtn = t.closest('[data-rel-hit]');
    if (hitBtn) {
      evt.preventDefault();
      relChooseHit(parseInt(hitBtn.getAttribute('data-rel-hit'), 10) || 0);
      return;
    }
    var resetSel = t.closest('[data-rel-reset]');
    if (resetSel) {
      evt.preventDefault();
      relResetAll();
      return;
    }
    var clearBtn = t.closest('[data-rel-clear]');
    if (clearBtn) {
      evt.preventDefault();
      relClearSelection({ scrollTop: true });
      return;
    }
    var searchClear = t.closest('[data-rel-search-clear]');
    if (searchClear) {
      evt.preventDefault();
      relStopCruise();
      REL.search = { q: '', items: [], total: 0, loading: false, error: '', done: false };
      var qel = document.getElementById('rel-q');
      if (qel) qel.value = '';
      relRenderPanel();
      renderMobile();
      needsRedraw = true;
      return;
    }
    var docBtn = t.closest('[data-rel-doc]');
    if (docBtn) {
      evt.preventDefault();
      relOpenReader(docBtn.getAttribute('data-rel-doc'), docBtn.getAttribute('data-rel-doc-name') || docBtn.getAttribute('data-rel-doc'));
      return;
    }
    var centerBtn = t.closest('[data-rel-center]');
    if (centerBtn) {
      evt.preventDefault();
      var cid = centerBtn.getAttribute('data-rel-center');
      if (REL.byId[cid]) {
        relCenterOn(REL.byId[cid], mobileGraphActive());
        relSelectNode(cid, { center: false });
      }
      return;
    }
  });
  document.addEventListener('keydown', function (evt) {
    var t = evt.target;
    if (t && (t.id === 'rel-q' || t.id === 'm-rel-q') && evt.key === 'Enter') {
      evt.preventDefault();
      relDoSearch(t.value);
      return;
    }
    if (evt.key === 'Escape') {
      if (REL.readerOpen) relCloseReader();
      else if (starCardEl && !starCardEl.hidden) starCardClose();
      else if (REL.selectedId || REL.outside) relClearSelection({ scrollTop: true });
    }
  });

  /* ── 镜头切换 / 路由 ──────────────────────────────────────────────── */
  function setViewUI(view) {
    ['view-overview', 'view-focus', 'view-library'].forEach(function (c) { body.classList.remove(c); });
    body.classList.add('view-' + view);
    body.dataset.view = view;
    Array.prototype.forEach.call(document.querySelectorAll('.nav-tab[data-nav]'), function (a) {
      var on = a.getAttribute('data-nav') === view;
      a.classList.toggle('active', on);
      if (on) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
    });
    updateRailUI();
    updateFocusCopy();
    placeLeftControls();
  }

  /* 左栏控制卡：放在当前视图左列（总览 hero / 图谱 rel-head / 文档 library-hero）
     的实际底部之下，避免窄舞台时字号按比例放大后与说明文字重叠。 */
  function placeLeftControls() {
    var c = document.querySelector('.controls');
    if (!c) return;
    if (!document.documentElement.classList.contains('embed') || window.innerWidth <= 900
        || window.innerHeight < 620) {
      c.style.top = '';
      return;
    }
    var view = body.dataset.view || 'focus';
    var el = view === 'focus' ? document.querySelector('.rel-head')
      : view === 'library' ? document.querySelector('.library-hero')
      : document.querySelector('.hero.hero-min');
    if (!el || !el.offsetHeight) return;
    var sr = stage.getBoundingClientRect(), er = el.getBoundingClientRect();
    var top = (er.bottom - sr.top) / (STAGE_SCALE || 1) + 26;
    c.style.top = Math.round(top) + 'px';
  }

  function syncURL(push) {
    var params = new URLSearchParams(location.search);
    params.set('view', currentView);
    if (currentView === 'focus') {
      if (REL.routeCluster) params.set('cluster', REL.routeCluster);
      else params.delete('cluster');
    } else params.delete('cluster');
    var q = '?' + params.toString();
    try {
      if (push) history.pushState({ view: currentView, cluster: REL.routeCluster || null }, '', q);
      else history.replaceState({ view: currentView, cluster: REL.routeCluster || null }, '', q);
    } catch (e) {
      try { if (push) location.hash = currentView; } catch (e2) { /* file:// */ }
    }
  }

  /* 星团点击：文档库直接进文档星团内部；其余进关系图谱并高亮对应类型。 */
  function openCluster(id, historyMode) {
    relStopCruise();
    if (!BY_ID[id]) return;
    if (id === 'documents') {
      applyView('library', { history: historyMode || 'push' });
      return;
    }
    applyView('focus', { cluster: id, history: historyMode || 'push' });
  }

  function applyView(view, opts) {
    if (view !== "focus") relStopCruise();
    opts = opts || {};
    if (view !== 'overview' && view !== 'focus' && view !== 'library') return;
    var nextCluster = selected;
    if (view === 'library') nextCluster = 'documents';
    else if (view === 'focus' && opts.cluster && BY_ID[opts.cluster]) nextCluster = opts.cluster;
    var nextTypes = null, nextNote = '', nextRoute = null;
    if (view === 'focus' && opts.cluster && BY_ID[opts.cluster]) {
      nextRoute = opts.cluster;
      nextTypes = relTypesForCluster(opts.cluster);
      nextNote = relNoteForCluster(opts.cluster);
    }
    var viewChanged = view !== currentView;
    var clusterChanged = view === 'focus' && currentView === 'focus' && nextCluster !== selected;
    var relChanged = view === 'focus' && (!relSameTypes(REL.typeFocus, nextTypes) || REL.routeCluster !== nextRoute);
    var leavingFocus = view !== 'focus' && (REL.typeFocus || REL.routeCluster || REL.note);
    if (!viewChanged && !clusterChanged && !relChanged && !leavingFocus) return;
    relStopCruise();
    starStopCruise();
    if (clusterChanged) {
      clusterSwitchFrom = selected;
      captureFanGhost();
    }
    if (nextCluster !== selected) materializeSelection(nextCluster);
    var resetFocusCam = view === 'focus' && (viewChanged || relChanged || clusterChanged);
    var resetStarCam = starIsActive(view) && viewChanged;
    if (resetFocusCam) { REL.cam.desktop = null; REL.cam.mobile = null; }
    if (resetStarCam) { STAR.cam.desktop = null; STAR.cam.mobile = null; STAR.view = view; }
    currentView = view;
    if (view === 'focus') {
      REL.typeFocus = nextTypes;
      REL.routeCluster = nextRoute;
      REL.note = nextNote;
      REL.selectedId = null;
      REL.outside = null;
      REL.hoverId = null;
      REL.search.done = false;
      REL.revealAt = performance.now();
      hideRelTip();
      relEnsureGraph();
    } else {
      REL.typeFocus = null;
      REL.routeCluster = null;
      REL.note = '';
    }
    if (hoveredCluster && tagEls[hoveredCluster]) tagEls[hoveredCluster].classList.remove('is-hovered');
    hoverSource = null; hoveredCluster = null; hoveredDocKey = null;
    STAR_HOVER = null;
    hideRelTip();
    starCardClose();
    if (view !== 'focus') { fanGhost = null; fanSwitchStart = 0; clusterSwitchFrom = null; }
    updateDocLinked();
    canvas.style.cursor = view === 'focus' ? 'grab' : '';
    setViewUI(view);
    if (document.documentElement.classList.contains('embed') && window.innerWidth > 900) {
      /* 总览/文档的右侧信息列由观测侧栏补位，图谱/对话由关系详情面板补位；两者同一位置 */
      setPanel(view === 'overview' || view === 'library');
    }
    /* 所有进出档与同档换星团共用同一个插值时长，镜头不会忽快忽慢。 */
    startTransition(makeTarget(view, selected), TRANSITION_MS);
    needsRedraw = true;
    if (view === 'focus') {
      measureFanTargets();
      relRenderPanel();
    }
    if (opts.history === 'push') syncURL(true);
    if (opts.history === 'replace') syncURL(false);
    document.documentElement.dataset.view = view;
    syncMobileView(false);
    if (mobileRoot) mobileRoot.scrollTop = 0;
    renderMobile();
    /* 切页签必须重开镜头：回关系图时不再停在上次的 215%；总览/文档进来就巡航。 */
    starApplyCamera();
    if (view === 'focus') {
      if (relCanAutoCruise()) relStartCruise(true);
    } else if (starIsActive(view) && viewChanged) {
      starStartCruise(true);
    }
    relUpdateZoomUI();
    relUpdateCruiseUI();
  }

  Array.prototype.forEach.call(document.querySelectorAll('.nav-tab[data-nav]'), function (a) {
    a.addEventListener('click', function (evt) {
      evt.preventDefault();
      applyView(a.getAttribute('data-nav'), { history: 'push' });
    });
  });
  var chatsTab = document.getElementById('nav-chats');
  if (chatsTab) chatsTab.addEventListener('click', function (evt) {
    evt.preventDefault();
    applyView('focus', { cluster: 'conversations', history: 'push' });
  });
  var newPage = document.getElementById('new-page');
  if (newPage) {
    function openWiki() { location.href = '/?page=wiki'; }
    newPage.addEventListener('click', openWiki);
    newPage.addEventListener('keydown', function (evt) {
      if (evt.key === 'Enter' || evt.key === ' ') { evt.preventDefault(); openWiki(); }
    });
  }
  Array.prototype.forEach.call(document.querySelectorAll('[data-crumb]'), function (a) {
    a.addEventListener('click', function (evt) {
      evt.preventDefault();
      var href = a.getAttribute('href') || '';
      var q = href.indexOf('?') >= 0 ? new URLSearchParams(href.slice(href.indexOf('?') + 1)) : new URLSearchParams();
      var view = q.get('view') || 'overview';
      applyView(view, { cluster: q.get('cluster'), history: 'push' });
    });
  });
  window.addEventListener('popstate', function () {
    var p = parseLocation();
    if (p.view === 'focus') {
      if (currentView === 'focus' && p.cluster === REL.routeCluster) return;
      applyView('focus', { cluster: p.cluster, history: 'none' });
      return;
    }
    if (p.view === currentView) return;
    applyView(p.view, { cluster: p.cluster, history: 'none' });
  });
  window.addEventListener('hashchange', function () {
    var h = (location.hash || '').replace(/^#/, '');
    if ((h === 'focus' || h === 'library' || h === 'overview') && h !== currentView) applyView(h, { history: 'none' });
  });
  window.addEventListener('resize', function () {
    fitStage();
    if (document.documentElement.classList.contains('embed') && window.innerWidth > 900) {
      REL.cam.desktop = null;
      if (REL.loaded) relFitView();
      /* 图框尺寸随内容区变化，总览/文档的星团镜头也要按新图框重新适应。 */
      STAR.cam.desktop = null;
      STAR.cam.mobile = null;
    }
    placeLeftControls();
    setupMobileCanvas();
    measureFanTargets();
    sizeChart();
    starApplyCamera();
    needsRedraw = true;
  });
  document.addEventListener('visibilitychange', function () {
    if (!document.hidden && REL.loaded) relPoll();
  });

  /* ── 控件 ─────────────────────────────────────────────────────────── */
  var pauseBtn = document.getElementById('pause');
  var pauseLabel = document.getElementById('pause-label');
  var replayBtn = document.getElementById('replay');
  var reduceBtn = document.getElementById('reduce');
  var reduceLabel = document.getElementById('reduce-label');
  var panelToggle = document.getElementById('panel-toggle');
  var panel = document.getElementById('insight-panel');
  var panelClose = document.getElementById('panel-close');
  var legendList = document.getElementById('legend-list');
  var askInput = document.getElementById('ask-input');
  var askSend = document.getElementById('ask-send');
  var askAnswer = document.getElementById('ask-answer');
  var sourceBtn = document.getElementById('sources');
  var panelOpen = false;
  if (legendList && window.KH_LEGEND) legendList.innerHTML = window.KH_LEGEND();

  function refreshPauseUI() {
    pauseBtn.setAttribute('aria-pressed', paused ? 'true' : 'false');
    pauseLabel.textContent = paused ? '继续 Resume' : '暂停 Pause';
    body.classList.toggle('is-paused', paused);
  }
  function setPaused(v) {
    paused = !!v;
    refreshPauseUI();
    needsRedraw = true;
  }
  function refreshReduceUI() {
    if (reduceBtn) reduceBtn.setAttribute('aria-pressed', reducedMotion ? 'true' : 'false');
    if (reduceLabel) reduceLabel.textContent = reducedMotion ? '减少动效 On' : '减少动效 Reduce';
    body.classList.toggle('is-reduced', reducedMotion);
    document.documentElement.dataset.reduced = reducedMotion ? '1' : '0';
  }
  function setReduced(v) {
    if (v) relStopCruise();
    reducedMotion = !!v;
    refreshReduceUI();
    needsRedraw = true;
  }

  function setPanel(open) {
    var next = !!open;
    if (next === panelOpen) return;
    panelOpen = next;
    body.classList.toggle('is-panel-open', panelOpen);
    if (panel) {
      panel.setAttribute('aria-hidden', panelOpen ? 'false' : 'true');
      panel.inert = !panelOpen;
    }
    if (panelToggle) {
      panelToggle.setAttribute('aria-expanded', panelOpen ? 'true' : 'false');
      panelToggle.classList.toggle('is-active', panelOpen);
    }
    if (panelOpen) {
      sizeChart();
      var now = performance.now();
      if (reducedMotion) { setMetricsFinal(); drawChart(1); }
      else { startMetrics(now); startChart(now); }
    } else if (panel && document.activeElement && panel.contains(document.activeElement)) {
      if (panelToggle) panelToggle.focus();
    }
  }

  function askKnowledge() {
    if (!askInput) return;
    var q = (askInput.value || '').trim();
    if (!q) return;
    askInput.value = '';
    if (!askAnswer) return;
    var s = liveStats;
    if (!s) {
      askAnswer.textContent = '实时数据还在加载，稍等一下再问；或直接点「数据来源 Sources」看当前星团。';
      return;
    }
    askAnswer.textContent = '正在回答…';

    function statsAnswer() {
      if (/文档|篇|doc/i.test(q)) {
        return '实时：文档 ' + fmtN(s.docs) + ' 篇（已编译 ' + fmtN(s.compiled) + '），知识页 ' +
          fmtN(s.kpages) + ' 页、覆盖 ' + fmtN(s.kpage_covered) + ' 篇文档；L2 当前按 ' +
          docData.length + ' 个分类聚合成 ' + docNodes.length + ' 个文档星体。';
      }
      if (/知识页|wiki|页面/i.test(q)) {
        return '实时：知识页 ' + fmtN(s.kpages) + ' 页，其中 ' + fmtN(s.kpage_covered) +
          ' 篇文档已有对应知识页；L1 的「知识页」星团可看到最新 9 页样本。';
      }
      if (/节点|关系|边|link/i.test(q)) {
        return '实时：图谱节点 ' + fmtN(s.nodes) + ' 个、关系 ' + fmtN(s.edges) +
          ' 条；图中只画聚合后的星团，细关系留在检索与知识页里。';
      }
      if (/主题|领域|topic/i.test(q)) {
        var top = (window.KH_TOPICS || [])[0];
        return '实时：主题 ' + fmtN((window.KH_TOPICS || []).length) + ' 个（取关联度前 20）；' +
          (top ? '关联最多的是「' + top.name + '」（' + fmtN(top.count) + ' 条）。' : '');
      }
      if (/来源|source/i.test(q)) {
        var ty = s.types || {};
        return '实时：来源节点 ' + fmtN(ty.source) + ' 个，索引来源 ' + fmtN(s.index_sources) +
          ' 个；点顶部「数据来源 Sources」可聚焦来源星团。';
      }
      return null;
    }

    var local = statsAnswer();
    if (local) {
      askAnswer.textContent = local;
      return;
    }
    if (q.length > 200) {
      askAnswer.textContent = '问题太长了，检索接口最多 200 字；请缩短后再问。';
      return;
    }
    apiGet('/api/search?q=' + encodeURIComponent(q) + '&k=3&slim=1').then(function (d) {
      var rows = (d && d.results) || [];
      if (!rows.length) {
        askAnswer.textContent = '知识库里没有找到与「' + q + '」直接相关的证据。可以换个词，或先到「文档管理」确认资料已入库。';
        return;
      }
      var parts = rows.slice(0, 2).map(function (r, i) {
        var src = String(r.source || '未知来源').split('/').slice(-1)[0];
        var txt = String(r.text || '').replace(/\s+/g, ' ').trim().slice(0, 150);
        return '[' + (i + 1) + '] ' + src + '：' + txt + (String(r.text || '').length > 150 ? '…' : '');
      });
      askAnswer.textContent = '检索到 ' + fmtN(d.count) + ' 条证据（' +
        (d.mode === 'hybrid' ? '向量 + 关键词混合检索' : '向量检索') + '）：\n' + parts.join('\n');
    }).catch(function () {
      askAnswer.textContent = '检索请求失败，稍后重试；星图的统计数字仍是已加载的实时数据。';
    });
  }

  pauseBtn.addEventListener('click', function (evt) { evt.preventDefault(); setPaused(!paused); });
  if (reduceBtn) reduceBtn.addEventListener('click', function (evt) { evt.preventDefault(); setReduced(!reducedMotion); });
  if (panelToggle) panelToggle.addEventListener('click', function (evt) { evt.preventDefault(); setPanel(!panelOpen); });
  if (panelClose) panelClose.addEventListener('click', function (evt) { evt.preventDefault(); setPanel(false); });
  if (askSend) askSend.addEventListener('click', function (evt) { evt.preventDefault(); askKnowledge(); });
  if (askInput) askInput.addEventListener('keydown', function (evt) {
    if (evt.key === 'Enter') { evt.preventDefault(); askKnowledge(); }
  });
  window.addEventListener('keydown', function (evt) {
    if (evt.key === 'Escape' && panelOpen) setPanel(false);
  });
  replayBtn.addEventListener('click', function (evt) {
    evt.preventDefault();
    motionTime = 0;
    coreFlare = 1;
    setPaused(false);
    if (panelOpen) {
      var now = performance.now();
      startMetrics(now); startChart(now);
    }
    needsRedraw = true;
  });
  sourceBtn.addEventListener('click', function (evt) {
    evt.preventDefault();
    applyView('focus', { cluster: 'sources', history: 'push' });
  });

  /* ── 画 ───────────────────────────────────────────────────────────── */
  function drawMain(now) {
    if (currentView === 'focus') {
      /* L1 是真实关系图谱：星场背景仍在，但星团/核心/光丝全部让位，
         画布上的每个点和每条线都来自 /api/nebula。 */
      scene.drawBackground(ctx, motionTime, [], { quality: quality });
      drawRelationGraph(ctx, now, false);
      return;
    }
    var s = state;
    if (!s) return;
    var q = scene.quality[quality];
    var clustersArr = CARD_IDS.map(function (id) {
      var c = s.clusters[id];
      return { id: id, x: c.x, y: c.y, scale: c.scale, opacity: c.opacity, weight: c.weight };
    });

    scene.drawBackground(ctx, motionTime, clustersArr, { quality: quality });

    /* 总览时轨道全部展开；聚焦时只留核心周围的近轨；文库时改画文档星团自己的局部轨道。 */
    scene.drawOrbit(ctx, s.core.x, s.core.y, s.core.scale, motionTime, s.orbitAlpha, {
      quality: quality, maxRings: currentView === 'overview' ? 0 : 9
    });
    if (currentView === 'overview') drawClusterTracks(s);

    if (s.localOrbit > .01) {
      var lc = s.clusters.documents;
      scene.drawOrbit(ctx, lc.x, lc.y, 1.70, motionTime, s.localOrbit, {
        quality: quality, maxRings: 4, detail: .42
      });
    }

    /* 连梁：总览只有压低的弱提示，悬停再略提；聚焦只把选中那根提到 .84。 */
    CARD_IDS.forEach(function (id, idx) {
      var c = s.clusters[id];
      var hoverBoost = currentView === 'overview' ? (hoverVals[id] || 0) * BEAM_HOVER : 0;
      var strength = c.strength * s.beam;
      /* 同档换星团：旧梁在前 36% 内淡尽，新梁 46% 后才起身，中间不叠两层。 */
      if (currentView === 'focus' && clusterSwitchFrom) {
        var sp = Math.max(0, Math.min(1, (now - fanSwitchStart) / TRANSITION_MS));
        if (id === clusterSwitchFrom) strength *= 1 - K.smoothstep(0, .36, sp);
        else if (id === selected) strength *= K.smoothstep(.46, .96, sp);
      }
      strength += hoverBoost;
      if (strength <= .004) return;
      var cluster = BY_ID[id];
      var root = cluster.graph.nodes[cluster.graph.root];
      var tx = c.x + root[0] * c.scale, ty = c.y + root[1] * c.scale;
      scene.drawBeam(ctx, s.core.x, s.core.y, tx, ty, c.bend, strength, motionTime, 30 + idx * 7, {
        quality: quality, reduced: reducedMotion
      });
    });

    /* 旧光丝淡出：只持续前 34% 的镜头时间，之后不再绘制。 */
    if (fanGhost && currentView === 'focus' && s.fanAlpha > .01) {
      var gp = Math.max(0, Math.min(1, (now - fanGhost.start) / TRANSITION_MS));
      var ghostAlpha = s.fanAlpha * (1 - K.smoothstep(0, .34, gp));
      if (ghostAlpha > .01) {
        var gsc = s.clusters[fanGhost.id];
        var gcluster = BY_ID[fanGhost.id];
        if (gsc && gcluster && gsc.opacity > .01) {
          var groot = gcluster.graph.nodes[gcluster.graph.root];
          scene.drawFan(ctx, {
            x: gsc.x + groot[0] * gsc.scale, y: gsc.y + groot[1] * gsc.scale
          }, fanGhost.targets, {
            alpha: ghostAlpha, quality: quality, time: motionTime,
            seed: fanGhost.seed, bends: fanGhost.bends, reduced: reducedMotion
          });
        }
      }
      if (gp >= .34) fanGhost = null;
    }

    /* 新光丝从被放大的星团本身（根节点）出发；同档换团时错开旧线淡出， 46% 后才起身。 */
    var fanAlphaNow = s.fanAlpha;
    if (fanSwitchStart && currentView === 'focus') {
      var fp = Math.max(0, Math.min(1, (now - fanSwitchStart) / TRANSITION_MS));
      fanAlphaNow *= K.smoothstep(.46, .96, fp);
      if (fp >= 1) fanSwitchStart = 0;
    }
    if (fanAlphaNow > .01 && fanTargets.length) {
      var sc = s.clusters[selected];
      var cluster = BY_ID[selected];
      var root = cluster.graph.nodes[cluster.graph.root];
      var anchor = {
        x: sc.x + root[0] * sc.scale,
        y: sc.y + root[1] * sc.scale
      };
      scene.drawFan(ctx, anchor, fanTargets, {
        alpha: fanAlphaNow, quality: quality, time: motionTime,
        seed: fanSeed, bends: fanBends, reduced: reducedMotion
      });
    }

    CARD_IDS.forEach(function (id) {
      scene.drawCluster(ctx, BY_ID[id], s.clusters[id], motionTime, {
        quality: quality, hover: hoverVals[id] || 0
      });
    });
    if (STAR_HOVER && currentView === 'overview') {
      var hc = s.clusters[STAR_HOVER.cluster], hg = BY_ID[STAR_HOVER.cluster].graph;
      var hn = hg && hg.nodes && hg.nodes[STAR_HOVER.index];
      if (hc && hn) {
        var hx = hc.x + hn[0] * hc.scale, hy = hc.y + hn[1] * hc.scale;
        ctx.save();
        ctx.strokeStyle = 'rgba(255,235,190,.92)';
        ctx.lineWidth = 1.2;
        ctx.beginPath();
        ctx.arc(hx, hy, 8 + 2.2 * Math.sin(motionTime * 4.2), 0, TAU);
        ctx.stroke();
        ctx.fillStyle = 'rgba(255,238,199,.22)';
        ctx.beginPath();
        ctx.arc(hx, hy, 15, 0, TAU);
        ctx.fill();
        ctx.restore();
      }
    }

    scene.drawCore(ctx, s.core.x, s.core.y, s.core.scale, motionTime, s.core.opacity, coreFlare);
  }

  /* ── 实时数据加载 ─────────────────────────────────────────────────── */
  function two(n) { n = Number(n) || 0; return n < 10 ? '0' + n : String(n); }
  function liveFailed(err) {
    if (window.console && console.warn) console.warn('knowledge universe live data failed', err);
    var k = document.getElementById('panel-kicker-meta');
    if (k) k.textContent = '实时数据读取失败 · 显示最近快照';
    if (askAnswer) {
      askAnswer.textContent = '实时数据读取失败，当前星图显示的是最近快照；请刷新页面重试。';
    }
  }

  function loadLive() {
    Promise.all([
      apiGet('/api/stats'),
      apiGet('/api/topics').catch(function () { return null; }),
      apiGet('/api/doc_inventory?page_size=1').catch(function () { return null; }),
      apiGet('/api/conversations').catch(function () { return null; }),
      apiGet('/api/kpages?limit=9').catch(function () { return null; }),
      apiGet('/api/nebula/tree').catch(function () { return null; })
    ]).then(function (res) {
      var stats = res[0];
      if (!stats || stats.docs == null) throw new Error('stats unavailable');
      var topicRows = (res[1] && res[1].topics) || [];
      var inv = res[2] || {};
      var convs = res[3] || {};
      var kp = res[4] || {};
      var tree = res[5] || {};
      var ty = stats.types || {};
      var docs = Number(stats.docs) || 0;
      var kpN = Number(stats.kpages) || 0;
      var convN = Number(stats.conv_msgs) || 0;
      var srcN = Number(ty.source) || 0;
      var domains = (inv.by_domain || []).map(function (x) {
        return { name: x[0], count: Number(x[1]) || 0 };
      });
      var domainCount = domains.length;
      var domainTotal = domains.reduce(function (n, d) { return n + d.count; }, 0);
      if (domainTotal < docs) {
        /* /api/doc_inventory 的 by_domain 只汇总有业务域的文档；差额是尚未归类的
           文档，不能让它从 L2 的总数里消失（否则 5,818 会显示成 5,762）。 */
        domains.push({ name: '未归类', count: docs - domainTotal });
      }
      /* 五团里的「主题星系」是 /api/nebula/tree 的两个域下的 23 个星系
         （对话来源 9 + 业务主题 14），不是 /api/topics 截断后的 20 个热门概念。
         这两个数原先混用，手机总览把 23 显示成了 20。 */
      var galaxies = [];
      var galaxyDomains = (tree.domains || []).length;
      (tree.domains || []).forEach(function (dom) {
        (dom.children || []).forEach(function (gal) {
          galaxies.push({
            title: gal.name || '未命名主题',
            n: Number(gal.n) || 0,
            meta: (dom.id === 'conv' ? '对话来源' : '业务主题') + ' · ' +
              fmtN(gal.n) + (dom.id === 'conv' ? ' 个会话' : ' 篇文档')
          });
        });
      });
      galaxies.sort(function (a, b) { return b.n - a.n; });
      var galaxyN = galaxies.length;
      var domainName = domainCount ? (domainCount + ' 个业务域') : '业务域';

      var clusters = {
        documents: {
          countText: fmtN(docs), unit: '篇',
          meta: fmtN(docs) + ' 篇 · ' + domainName
        },
        conversations: {
          countText: fmtN(convN), unit: '条',
          meta: fmtN(stats.conv_days) + ' 天 · ' + fmtN(convN) + ' 条'
        },
        knowledge: {
          countText: fmtN(kpN), unit: '页',
          meta: fmtN(kpN) + ' 页 · ' + fmtN(stats.kpage_covered) + ' 覆盖'
        },
        sources: {
          countText: fmtN(srcN), unit: '个',
          meta: fmtN(srcN) + ' 个 · ' + fmtN(stats.index_sources) + ' 索引'
        },
        topics: {
          countText: fmtN(galaxyN || topicRows.length), unit: '个',
          meta: fmtN(galaxyN || topicRows.length) + ' 个 · ' + (galaxyDomains || 2) + ' 个域'
        }
      };

      var focus = {};
      if (domains.length) {
        focus.documents = domains.slice(0, 9).map(function (d) {
          return { title: d.name, meta: '业务文档 · ' + fmtN(d.count) + ' 篇' };
        });
      }
      if ((convs.days || []).length) {
        var names = {};
        (convs.sources || []).forEach(function (s) { names[s.key] = s.name; });
        focus.conversations = convs.days.slice(0, 9).map(function (day) {
          var counts = day.counts || {};
          var keys = Object.keys(counts).filter(function (k) { return counts[k] > 0; })
            .sort(function (a, b) { return counts[b] - counts[a]; }).slice(0, 3);
          var detail = keys.map(function (k) { return (names[k] || k) + ' ' + fmtN(counts[k]); }).join(' / ');
          return {
            title: Number(day.day.slice(5, 7)) + ' 月 ' + Number(day.day.slice(8, 10)) + ' 日对话',
            meta: '对话记录 · ' + fmtN(day.count) + ' 条' + (detail ? ' · ' + detail : '')
          };
        });
      }
      if ((kp.pages || []).length) {
        focus.knowledge = kp.pages.slice(0, 9).map(function (p) {
          return { title: p.title || '未命名知识页',
                   meta: '知识页 · ' + (p.category || '其他') + ' · ' + fmtN(p.chars) + ' 字' };
        });
      }
      focus.sources = [
        { title: '业务文档', meta: '数据来源 · ' + fmtN(docs) + ' 篇' },
        { title: '知识页', meta: '数据来源 · ' + fmtN(kpN) + ' 页' },
        { title: '对话记录', meta: '数据来源 · ' + fmtN(convN) + ' 条' },
        { title: '索引来源', meta: '数据来源 · ' + fmtN(stats.index_sources) + ' 个' },
        { title: '来源节点', meta: '数据来源 · ' + fmtN(ty.source) + ' 个' },
        { title: '概念节点', meta: '数据来源 · ' + fmtN(ty.concept) + ' 个' },
        { title: '实体节点', meta: '数据来源 · ' + fmtN(ty.entity) + ' 个' },
        { title: '决策节点', meta: '数据来源 · ' + fmtN(ty.decision) + ' 个' },
        { title: '灵感节点', meta: '数据来源 · ' + fmtN(ty.idea) + ' 个' }
      ];
      if (galaxies.length) {
        focus.topics = galaxies.slice(0, 9).map(function (g) {
          return { title: g.title, meta: g.meta };
        });
      } else if (topicRows.length) {
        /* 星系树为空（空库 / 还没构建树）时退回 /api/topics 的热门主题，
           否则焦点列表会落到原始 {name,count} 行，界面显示 undefined。 */
        focus.topics = topicRows.slice(0, 9).map(function (t) {
          return { title: t.name, meta: '知识图谱主题 · 关联 ' + fmtN(t.count) };
        });
      }

      var docData = domains.map(function (d) {
        return { title: d.name, category: d.name, count: d.count, type: '文档域',
                 kind: 'group', meta: '业务文档 · ' + fmtN(d.count) + ' 篇' };
      });

      var oldTypes = window.KH_NODE_TYPES || [];
      function colorFor(name, fallback) {
        for (var i = 0; i < oldTypes.length; i++) {
          if (oldTypes[i].name === name) return oldTypes[i].color;
        }
        return fallback;
      }
      var legend = [
        { name: '来源节点', en: 'Source', count: fmtN(ty.source), color: colorFor('来源', '#a999e2') },
        { name: '概念', en: 'Concept', count: fmtN(ty.concept), color: colorFor('概念', '#86d6d0') },
        { name: '实体', en: 'Entity', count: fmtN(ty.entity), color: colorFor('实体', '#9bd28f') },
        { name: '对话', en: 'Conversation', count: fmtN(ty.conversation), color: colorFor('对话', '#e0a2b6') },
        { name: '决策', en: 'Decision', count: fmtN(ty.decision), color: colorFor('决策', '#e2b18a') },
        { name: '灵感', en: 'Idea', count: fmtN(ty.idea), color: colorFor('灵感', '#9eb1d8') }
      ];

      var activity = [], activityTotal = 0;
      if ((convs.days || []).length) {
        var byDay = {};
        convs.days.forEach(function (d) { byDay[d.day] = Number(d.count) || 0; });
        var now = new Date();
        for (var back = 29; back >= 0; back--) {
          var dd = new Date(now.getFullYear(), now.getMonth(), now.getDate() - back);
          var key = dd.getFullYear() + '-' + two(dd.getMonth() + 1) + '-' + two(dd.getDate());
          var v = byDay[key] || 0;
          activity.push(v);
          activityTotal += v;
        }
      }
      var activityLabels = [];
      if (activity.length) {
        var labelsAt = [0, 5, 10, 15, 20, 25, 29];
        var end = new Date();
        labelsAt.forEach(function (idx) {
          if (idx >= activity.length) return;
          var t = new Date(end.getFullYear(), end.getMonth(), end.getDate() - (29 - idx));
          activityLabels.push(two(t.getMonth() + 1) + '-' + two(t.getDate()));
        });
      }

      var now2 = new Date();
      setLiveData({
        stats: stats,
        clusters: clusters,
        hero: { clusters: '5', nodes: fmtN(stats.nodes), edges: fmtN(stats.edges) },
        metrics: { docs: docs, nodes: Number(stats.nodes) || 0,
                   edges: Number(stats.edges) || 0, topics: galaxyN || topicRows.length },
        topicCount: galaxyN || topicRows.length,
        topTopic: topicRows[0] || null,
        legend: legend,
        focus: focus,
        topics: topicRows,
        kpagesRaw: (kp.pages || []).slice(),
        docs: docData,
        activity: activity,
        activityLabels: activityLabels,
        activityTotal: activityTotal,
        libraryLabel: 'DOCUMENTS · ' + fmtN(docs) + ' 篇 · 星团内部',
        updatedAt: two(now2.getHours()) + ':' + two(now2.getMinutes())
      });
    }).catch(liveFailed);
  }

  /* ── 画质自适应 ───────────────────────────────────────────────────── */
  var perf = { sum: 0, n: 0, start: performance.now(), warm: performance.now() };
  function setQuality(q) {
    if (!scene.quality[q] || q === quality) return;
    quality = q;
    document.documentElement.dataset.quality = q;
    renderDocNodes();
    needsRedraw = true;
  }
  function monitorQuality(now, rawDt) {
    if (qualityLocked || paused || document.hidden) { perf.sum = 0; perf.n = 0; perf.start = now; return; }
    if (now - perf.warm < 2600) { perf.sum = 0; perf.n = 0; perf.start = now; return; }
    if (rawDt > 4000) { perf.sum = 0; perf.n = 0; perf.start = now; return; }
    perf.sum += rawDt; perf.n++;
    if (now - perf.start >= 1900 && perf.n >= 3) {
      var avg = perf.sum / perf.n;
      if (quality === 'high' && avg > 26.5) setQuality('mid');
      else if (quality === 'mid' && avg > 33) setQuality('low');
      perf.sum = 0; perf.n = 0; perf.start = now;
    }
  }

  /* ── 帧循环 ───────────────────────────────────────────────────────── */
  function markReady() {
    if (readySignaled) return;
    readySignaled = true;
    document.documentElement.dataset.ready = '1';
  }
  function frame(now) {
    requestAnimationFrame(frame);
    var rawDt = now - lastFrameTime;
    lastFrameTime = now;
    var dt = Math.max(0, Math.min(.1, rawDt / 1000));
    if (!paused) motionTime += dt * (reducedMotion ? .24 : 1);

    updateTransition(now);
    if (!transition) clusterSwitchFrom = null;
    updateFanBends(now);
    relCruiseTick(dt);
    starCruiseTick(dt);
    if (coreFlare > 0.001) coreFlare *= Math.pow(.5, dt / .65); else coreFlare = 0;

    var k = paused ? 1 : Math.min(1, dt * 6.2);
    CARD_IDS.forEach(function (id) {
      var target = hoveredCluster === id ? 1 : 0;
      hoverVals[id] += (target - hoverVals[id]) * k;
      if (Math.abs(hoverVals[id] - target) < .001) hoverVals[id] = target;
    });

    applyAmbientDrift();
    updateMobileTransition(now);
    if (currentView === 'overview') syncTags();

    if (panelOpen) {
      updateMetrics(now);
      updateChart(now);
    }
    monitorQuality(now, rawDt);

    if (mobileGraphActive()) {
      if (!paused || mTransition || needsRedraw) {
        drawMobile(now);
        needsRedraw = false;
      }
    } else if (!paused || transition || needsRedraw) {
      drawMain(now);
      needsRedraw = false;
    }
    if (!readySignaled && now - bootTime > 500) markReady();
  }

  /* ── 初始化 ───────────────────────────────────────────────────────── */
  function init() {
    fitStage();
    refreshPauseUI();
    refreshReduceUI();
    currentView = loc.view;
    if (currentView === 'library') selected = 'documents';
    var initialBends = fanBendTargets(selected);
    fanBends = initialBends.slice();
    fanBendTo = initialBends.slice();
    fanBendFrom = initialBends.slice();
    fanBendStart = 0;
    buildFanItems(selected);
    updateRailUI();
    updateFocusCopy();
    setViewUI(currentView);
    renderDocNodes();
    sizeChart();
    setMetricsFinal();
    drawChart(1);
    measureFanTargets();
    state = cloneState(makeTarget(currentView, selected));
    setupMobileCanvas();
    syncMobileView(true);
    document.documentElement.dataset.view = currentView;
    syncURL(false);
    body.classList.remove('is-booting');
    needsRedraw = true;
    renderMobile();
    relRenderPanel();
    relEnsureGraph();
    starApplyCamera();
    if (starIsActive() && currentView !== 'focus') starStartCruise(true);
    relUpdateZoomUI();
    relUpdateCruiseUI();
    if (document.documentElement.classList.contains('embed') && window.innerWidth > 900
        && (currentView === 'overview' || currentView === 'library')) {
      setPanel(true);
    }
    requestAnimationFrame(frame);
    loadLive();
  }

  window.__KHUniverse = {
    go: function (view, cluster) { applyView(view, { cluster: cluster, history: 'push' }); },
    select: function (cluster) { if (currentView === 'focus') selectCluster(cluster); else materializeSelection(cluster); },
    setView: function (view) { applyView(view, { history: 'none' }); },
    pause: function () { setPaused(true); },
    play: function () { setPaused(false); },
    freezeAt: function (t) { motionTime = t; setPaused(true); needsRedraw = true; },
    quality: function () { return quality; },
    time: function () { return motionTime; },
    state: function () { return cloneState(state); },
    transitions: function () { return transition ? 1 : 0; },
    transitionDuration: function () { return TRANSITION_MS; },
    beams: function () {
      if (!state) return [];
      return CARD_IDS.map(function (id) { return state.clusters[id].strength * state.beam; });
    },
    hovered: function () { return hoveredCluster; },
    fanAnchor: function () {
      if (!state || !fanTargets.length) return null;
      var sc = state.clusters[selected], cluster = BY_ID[selected];
      var root = cluster.graph.nodes[cluster.graph.root];
      return { x: sc.x + root[0] * sc.scale, y: sc.y + root[1] * sc.scale };
    },
    track: function (id) { return trackPos(id, motionTime); },
    view: function () { return currentView; },
    selected: function () { return selected; },
    reduced: function () { return reducedMotion; },
    setReduced: function (v) { setReduced(v); },
    panelOpen: function () { return panelOpen; },
    setPanel: function (v) { setPanel(v); },
    docs: function () { return docNodes.slice(); },
    docStats: docStats,
    setDocData: setDocData,
    setLiveData: setLiveData,
    liveStats: function () { return liveStats; },
    fan: function () {
      return { ghost: !!fanGhost, switching: !!fanSwitchStart, alpha: state ? state.fanAlpha : 0 };
    },
    mobileGraph: mobileGraphInfo,
    rel: function () {
      return {
        loaded: REL.loaded, loading: REL.loading, error: REL.error,
        nodes: REL.nodes.length, links: REL.links.length,
        displayNodes: REL.display.desktop ? REL.display.desktop.nodes.length : 0,
        displayLinks: REL.display.desktop ? REL.display.desktop.links.length : 0,
        displayLimit: REL.displayLimit,
        shownNodes: relDisplayNodes(false).length, shownLinks: relDisplayLinks(false).length,
        selected: REL.selectedId, hover: REL.hoverId,
        typeFocus: REL.typeFocus ? REL.typeFocus.slice() : null,
        edgeFocus: REL.edgeFocus ? REL.edgeFocus.slice() : null,
        routeCluster: REL.routeCluster, note: REL.note,
        search: { q: REL.search.q, done: REL.search.done, loading: REL.search.loading,
                  total: REL.search.total, items: REL.search.items.length, error: REL.search.error },
        outside: REL.outside ? REL.outside.id : null,
        docs: Object.keys(REL.docs).length,
        mobileLimit: REL.display.mobile ? REL.display.mobile.nodes.length : 0,
        sig: REL.sig, lastSync: REL.lastSync,
        zoom: (function () { try { return mobileGraphActive() ? relCameraFor(true).zoom : relCameraFor(false).zoom; } catch (e) { return 1; } })(),
        cam: (function () { try { var c = mobileGraphActive() ? relCameraFor(true) : relCameraFor(false); return { cx: c.cx, cy: c.cy, zoom: c.zoom }; } catch (e) { return null; } })(),
        cruise: !!REL.cruise,
        growth: REL.growth ? {
          nodes: REL.growth.nodes.length, links: REL.growth.links.length,
          removedNodes: REL.growth.removedNodes.length, removedLinks: REL.growth.removedLinks.length,
          changedLinks: REL.growth.changedLinks.length
        } : null,
        overview: CARD_IDS.map(function (id) {
          var g = BY_ID[id].graph;
          return { id: id, nodes: g.meta ? g.meta.length : 0, edges: g.edges ? g.edges.length : 0 };
        })
      };
    },
    star: function () {
      var d = STAR.cam.desktop, m = STAR.cam.mobile;
      return {
        active: starIsActive(), view: currentView,
        cruise: !!STAR.cruise,
        zoom: starIsActive() ? (mobileGraphActive() ? (m ? m.zoom : 1) : (d ? d.zoom : 1)) : null,
        cam: starIsActive() ? {
          desktop: d ? { cx: d.cx, cy: d.cy, zoom: d.zoom } : null,
          mobile: m ? { cx: m.cx, cy: m.cy, zoom: m.zoom } : null
        } : null,
        stops: STAR.stops ? { desktop: STAR.stops.desktop.length, mobile: STAR.stops.mobile.length } : null
      };
    },
    relPoint: function (id, mobile) {
      var n = REL.byId[id];
      if (!n) return null;
      var p = relScreenPos(n, !!mobile);
      return { x: p.x, y: p.y, r: relNodeRadius(n, !!mobile), label: n.label };
    },
    relSelect: function (id) { relSelectNode(id, { center: true }); },
    relShowMore: function () { relShowMore(false); },
    relTop: function (limit) {
      limit = Math.max(1, Math.min(100, Number(limit) || 10));
      return REL.nodes.slice().sort(function (a, b) { return b.degree - a.degree; }).slice(0, limit).map(function (n) {
        return { id: n.id, label: n.label, type: n.type, degree: n.degree, adj: (REL.adj[n.id] || []).length };
      });
    },
    starPoint: function (cluster, index, mobile) {
      var st = mobile ? mState : state;
      var c = st && st.clusters[cluster], g = BY_ID[cluster] && BY_ID[cluster].graph;
      var n = g && g.nodes && g.nodes[index];
      if (!c || !n) return null;
      var meta = g.meta && g.meta[index];
      return { x: c.x + n[0] * c.scale, y: c.y + n[1] * c.scale, meta: meta || null, scale: c.scale };
    },
    scene: scene
  };

  if (document.fonts && document.fonts.ready) {
    document.fonts.ready.then(function () {
      measureFanTargets();
      sizeChart();
      needsRedraw = true;
    });
  }
  init();
})();
