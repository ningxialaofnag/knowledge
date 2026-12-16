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
  var dpr = Math.min(window.devicePixelRatio || 1, 1.5);
  canvas.width = W * dpr; canvas.height = H * dpr;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

  /* 运行页要嵌进主站内容区（宽度/高度都小于设计稿 1440×900）。舞台本身仍按
    设计稿的 1440×900 画，统一用一个 transform 等比缩到能完整放下；这样所有
     手绘坐标、命中圈和光丝锚点都不用重算（指针坐标按同一比例还原）。 */
  function fitStage() {
    var scale = Math.min(window.innerWidth / W, window.innerHeight / H);
    if (!isFinite(scale) || scale <= 0) scale = 1;
    stage.style.transformOrigin = '50% 50%';
    stage.style.transform = 'scale(' + scale + ')';
    /* 只给界面文字用：CSS 按同一比例反向放大菜单字号，舞台和图形坐标不变。 */
    stage.style.setProperty('--ui-scale', String(scale));
  }

  var CLUSTERS = window.KH_CLUSTERS;
  var BY_ID = window.KH_BY_ID;
  var scene = K.createScene(W, H, CLUSTERS);
  var body = document.body;
  var CARD_IDS = CLUSTERS.map(function (c) { return c.id; });

  function searchParams() { try { return new URLSearchParams(location.search); } catch (e) { return { get: function () { return null; } }; } }
  function parseLocation() {
    var p = searchParams();
    var v = p.get('view');
    if (!v) {
      var h = (location.hash || '').replace(/^#/, '');
      v = (h === 'focus' || h === 'library') ? h : 'overview';
    }
    if (v !== 'overview' && v !== 'focus' && v !== 'library') v = 'overview';
    var c = p.get('cluster');
    if (!BY_ID[c]) c = null;
    return { view: v, cluster: c };
  }

  /* 主站可能挂在子路径（/kb/），页面也可能是从 /nebula/universe/ 或
     /static/universe/universe.html 进来的。API 前缀跟着页面实际路径走，
     不写死根路径；同源 fetch 保留 Cookie。 */
  function appBase() {
    var p = location.pathname || '/';
    var m = p.match(/\/nebula\/universe\/?$/);
    if (m) return p.slice(0, m.index);
    m = p.match(/\/static\/universe\/[^/]*$/);
    if (m) return p.slice(0, m.index);
    return '';
  }
  function apiGet(path) {
    return fetch(appBase() + path, { cache: 'no-store', credentials: 'same-origin' })
      .then(function (r) {
        if (!r.ok) throw new Error('HTTP ' + r.status);
        return r.json();
      });
  }

  var loc = parseLocation();
  var currentView = loc.view;
  /* 文库在这个稿子里就是「文档星团内部」，不是另一张全局页面。 */
  var selected = currentView === 'library' ? 'documents' : (loc.cluster || 'topics');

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
  railRoot.innerHTML = CLUSTERS.map(function (c) {
    var root = c.climate ? c.climate.root : [242, 209, 138];
    return '<button class="rail-item" type="button" data-cluster="' + c.id + '" style="--cc:' + cssRgb(root) + '" aria-pressed="false">' +
      '<i class="rail-dot"></i><span class="rail-name">' + c.name + '</span><span class="rail-count">' + c.countText + '</span></button>';
  }).join('');
  var railEls = {};
  CARD_IDS.forEach(function (id) { railEls[id] = railRoot.querySelector('.rail-item[data-cluster="' + id + '"]'); });

  function updateFocusCopy() {
    var c = BY_ID[selected] || BY_ID.topics;
    var crumbName = document.getElementById('focus-crumb-name');
    var crumbEn = document.getElementById('focus-crumb-en');
    if (crumbName) crumbName.textContent = c.name;
    if (crumbEn) crumbEn.textContent = 'L1 · ' + c.en;
    document.title = currentView === 'overview' ? '知识中枢 · 知识星图' :
      currentView === 'focus' ? (c.name + ' · 星团聚焦') : '文档库 · 星团内部 · 知识中枢';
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
    el.addEventListener('click', function () {
      if (currentView === 'overview') applyView('focus', { cluster: id, history: 'push' });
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
    el.addEventListener('click', function () { applyView('focus', { cluster: id, history: 'push' }); });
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
  canvas.addEventListener('pointermove', function (evt) {
    if (currentView === 'library') return;
    var p = pointerPos(evt);
    var id = clusterAt(p.x, p.y);
    canvas.style.cursor = id ? 'pointer' : '';
    if (id) setHover('canvas', id);
    else if (hoverSource === 'canvas') clearHover('canvas');
  });
  canvas.addEventListener('pointerleave', function () {
    canvas.style.cursor = '';
    if (hoverSource === 'canvas') clearHover('canvas');
  });
  canvas.addEventListener('click', function (evt) {
    if (currentView === 'library') return;
    var p = pointerPos(evt);
    var id = clusterAt(p.x, p.y);
    if (!id) return;
    if (currentView === 'overview') applyView('focus', { cluster: id, history: 'push' });
    else if (currentView === 'focus') selectCluster(id);
  });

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
      currentView === 'focus' ? ((BY_ID[selected] || {}).name + ' · 星团聚焦') : '文档库 · 星团内部 · 知识中枢';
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
    if (view === 'focus') return 'L1 · ' + c.name + ' · 星团引力场';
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
      var c = BY_ID[selected] || BY_ID.topics;
      return mobileClusterLabel(c, 'm-gtag-focus', 50, 86);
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
    var s = mState;
    var clustersArr = CARD_IDS.map(function (id) {
      var c = s.clusters[id];
      return { id: id, x: c.x, y: c.y, scale: c.scale, opacity: c.opacity, weight: c.weight };
    });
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
      var c = BY_ID[selected] || BY_ID.topics;
      var items = (window.KH_FOCUS_ITEMS && window.KH_FOCUS_ITEMS[selected]) ||
        (selected === 'topics' ? (window.KH_TOPICS || []) : []);
      html += '<button type="button" class="m-back" data-mview="overview">‹ 回到总览</button>' +
        '<div class="m-rail" aria-label="切换星团">';
      CLUSTERS.forEach(function (x) {
        html += '<button type="button" class="m-rail-item' + (x.id === selected ? ' on' : '') +
          '" data-mfocus="' + x.id + '">' + escHtml(x.name) + ' ' + escHtml(x.countText) + '</button>';
      });
      html += '</div><div class="m-hero"><div class="m-kicker">L1 · 星团引力场</div>' +
        '<h1>' + escHtml(c.name) + '</h1><p>' + escHtml(c.meta) + '</p></div>';
      if (items.length) {
        html += '<div class="m-items">';
        items.forEach(function (it) {
          html += '<div class="m-item"><b>' + escHtml(it.title) + '</b><span>' + escHtml(it.meta) + '</span></div>';
        });
        html += '</div>';
      } else {
        html += '<div class="m-empty">这个星团暂无样本。</div>';
      }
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
          applyView('focus', { cluster: b.getAttribute('data-mfocus'), history: 'push' });
        }
        return;
      }
      if (evt.target && evt.target.id === 'm-space' && currentView === 'overview' && mCanvas) {
        var r = mCanvas.getBoundingClientRect();
        var x = (evt.clientX - r.left) / r.width * MW;
        var y = (evt.clientY - r.top) / r.height * MH;
        var id = mobileClusterAt(x, y);
        if (id) applyView('focus', { cluster: id, history: 'push' });
      }
    });
  }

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
  }

  function syncURL(push) {
    var params = new URLSearchParams(location.search);
    params.set('view', currentView);
    if (currentView === 'focus') params.set('cluster', selected);
    else params.delete('cluster');
    var q = '?' + params.toString();
    try {
      if (push) history.pushState({ view: currentView, cluster: selected }, '', q);
      else history.replaceState({ view: currentView, cluster: selected }, '', q);
    } catch (e) {
      try { if (push) location.hash = currentView; } catch (e2) { /* file:// */ }
    }
  }

  function applyView(view, opts) {
    opts = opts || {};
    if (view !== 'overview' && view !== 'focus' && view !== 'library') return;
    var nextCluster = selected;
    if (view === 'library') nextCluster = 'documents';
    else if (view === 'focus' && opts.cluster && BY_ID[opts.cluster]) nextCluster = opts.cluster;
    var viewChanged = view !== currentView;
    var clusterChanged = view === 'focus' && currentView === 'focus' && nextCluster !== selected;
    if (!viewChanged && !clusterChanged) return;
    if (clusterChanged) {
      clusterSwitchFrom = selected;
      captureFanGhost();
    }
    if (nextCluster !== selected) materializeSelection(nextCluster);
    currentView = view;
    if (hoveredCluster && tagEls[hoveredCluster]) tagEls[hoveredCluster].classList.remove('is-hovered');
    hoverSource = null; hoveredCluster = null; hoveredDocKey = null;
    if (view !== 'focus') { fanGhost = null; fanSwitchStart = 0; clusterSwitchFrom = null; }
    updateDocLinked();
    canvas.style.cursor = '';
    setViewUI(view);
    /* 所有进出档与同档换星团共用同一个插值时长，镜头不会忽快忽慢。 */
    startTransition(makeTarget(view, selected), TRANSITION_MS);
    needsRedraw = true;
    if (view === 'focus') {
      measureFanTargets();
    }
    if (opts.history === 'push') syncURL(true);
    if (opts.history === 'replace') syncURL(false);
    document.documentElement.dataset.view = view;
    syncMobileView(false);
    if (mobileRoot) mobileRoot.scrollTop = 0;
    renderMobile();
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
    function openWiki() { location.href = appBase() + '/?page=wiki'; }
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
    if (p.view === currentView && (!p.cluster || p.cluster === selected)) return;
    applyView(p.view, { cluster: p.cluster, history: 'none' });
  });
  window.addEventListener('hashchange', function () {
    var h = (location.hash || '').replace(/^#/, '');
    if ((h === 'focus' || h === 'library' || h === 'overview') && h !== currentView) applyView(h, { history: 'none' });
  });
  window.addEventListener('resize', function () {
    fitStage();
    setupMobileCanvas();
    measureFanTargets();
    sizeChart();
    needsRedraw = true;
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
