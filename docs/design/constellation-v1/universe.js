/* 知识中枢 · 动态知识宇宙
 *
 * 总览 / 星团聚焦 / 文库不是三张图，而是同一个场景的三种镜头：
 * 星团、轨道核、连梁与背景尘雾共用一份状态；页面切换时，位置、比例、透明度、
 * 卡片与光丝都从当前状态连续插值，核心始终保留。
 *
 * 运行方式：
 *   ?view=overview|focus|library  直接落在一帧
 *   ?cluster=topics               聚焦页默认选中星团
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

  var scene = K.createScene(W, H, window.KH_CLUSTERS);
  var CLUSTERS = window.KH_CLUSTERS;
  var BY_ID = window.KH_BY_ID;
  var body = document.body;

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

  var loc = parseLocation();
  var currentView = loc.view;
  var selected = loc.cluster || 'topics';

  var qOverride = searchParams().get('quality');
  var qualityLocked = qOverride === 'high' || qOverride === 'mid' || qOverride === 'low';
  var quality = qualityLocked ? qOverride : 'high';
  document.documentElement.dataset.quality = quality;

  var reducedMotion = !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  var paused = reducedMotion || searchParams().get('paused') === '1';
  var motionTime = 0;
  var coreFlare = 0;
  var needsRedraw = true;
  var readySignaled = false;
  var lastFrameTime = performance.now();
  var bootTime = lastFrameTime;
  var cssRedrawUntil = bootTime + 1500;
  var raf = 0;

  /* ── 场景状态 ─────────────────────────────────────────────────────── */
  var CARD_IDS = CLUSTERS.map(function (c) { return c.id; });

  var FOCUS_SLOTS = {
    documents: { x: 210, y: 270, scale: .52, opacity: .40, bend: -10, strength: .20 },
    conversations: { x: 146, y: 352, scale: .48, opacity: .35, bend: -18, strength: .18 },
    topics: { x: 216, y: 500, scale: .90, opacity: 1, bend: -6, strength: .58 },
    knowledge: { x: 212, y: 620, scale: .48, opacity: .36, bend: 12, strength: .18 },
    sources: { x: 138, y: 700, scale: .44, opacity: .32, bend: 16, strength: .16 }
  };
  var FOCUS_SLOT_BY_ID = {
    documents: 'documents', conversations: 'conversations', topics: 'topics',
    knowledge: 'knowledge', sources: 'sources'
  };
  var OVERVIEW_SLOTS = {
    documents: { x: 284, y: 503, scale: .88, opacity: 1, bend: -16, strength: .92 },
    conversations: { x: 770, y: 240, scale: .86, opacity: 1, bend: -42, strength: .96 },
    knowledge: { x: 1128, y: 480, scale: .86, opacity: 1, bend: 14, strength: .95 },
    sources: { x: 300, y: 690, scale: .82, opacity: 1, bend: -12, strength: .82 },
    topics: { x: 1114, y: 676, scale: .82, opacity: 1, bend: 22, strength: .92 }
  };
  var OVERVIEW_CARD = {
    documents: [28, 452, 184], conversations: [690, 112, 180], knowledge: [1210, 414, 184],
    sources: [78, 634, 174], topics: [1188, 606, 176]
  };
  var FOCUS_CARD_TOP = { documents: 124, conversations: 234, topics: 368, knowledge: 530, sources: 640 };

  var previewTargets = {};
  var previewRoots = {};
  var previewCenters = {};

  function measurePreviews() {
    if (!stage) return;
    var sr = stage.getBoundingClientRect();
    if (!sr.width) return;
    var panel = document.querySelector('.five-panel');
    if (!panel) return;
    var pr = panel.getBoundingClientRect();
    CLUSTERS.forEach(function (c) {
      var cell = document.querySelector('.cluster-preview[data-cluster="' + c.id + '"]');
      if (!cell) return;
      var cv = cell.querySelector('.cp-graph');
      var r = cv.getBoundingClientRect();
      previewTargets[c.id] = { x: r.left - sr.left + r.width / 2, y: r.top - sr.top + r.height / 2 };
      var root = scene.miniRoot(c);
      previewRoots[c.id] = {
        x: r.left - pr.left + root.x * (r.width / 150),
        y: r.top - pr.top + root.y * (r.height / 62)
      };
      previewCenters[c.id] = { x: r.left - pr.left + r.width / 2, y: r.top - pr.top + r.height / 2 };
    });
  }

  /* 目标镜头。这里只管宇宙本身；卡片 DOM 由 applyCardLayout 负责。 */
  function makeTarget(view, sel) {
    var t = {
      core: { x: 720, y: 486, scale: 1, opacity: 1 },
      orbitAlpha: 1, beam: 1, fanAlpha: 0, cardsAlpha: 1,
      clusters: {}
    };
    if (view === 'overview') {
      CLUSTERS.forEach(function (c) {
        var p = OVERVIEW_SLOTS[c.id];
        t.clusters[c.id] = { x: p.x, y: p.y, scale: p.scale, opacity: p.opacity, highlight: 0, bend: p.bend, strength: p.strength, weight: scene.modelFor(c.id).weight };
      });
    } else if (view === 'focus') {
      t.core = { x: 96, y: 500, scale: .96, opacity: 1 };
      t.orbitAlpha = .96; t.fanAlpha = 1;
      CLUSTERS.forEach(function (c) {
        /* 选中的星团与默认焦点槽（topics）交换位置，让焦点星团始终是那颗放大的星 */
        var slotId = FOCUS_SLOT_BY_ID[c.id];
        if (c.id === sel) slotId = 'topics';
        else if (c.id === 'topics') slotId = FOCUS_SLOT_BY_ID[sel] || 'topics';
        var p = FOCUS_SLOTS[slotId] || FOCUS_SLOTS[FOCUS_SLOT_BY_ID[c.id]];
        var chosen = c.id === sel;
        t.clusters[c.id] = {
          x: p.x, y: p.y, scale: p.scale, opacity: p.opacity,
          highlight: chosen ? 1 : 0, bend: p.bend, strength: p.strength + (chosen ? .22 : 0),
          weight: scene.modelFor(c.id).weight
        };
      });
    } else {
      t.core = { x: 720, y: 486, scale: .80, opacity: .075 };
      t.orbitAlpha = .11; t.beam = 0; t.fanAlpha = 0; t.cardsAlpha = 0;
      CLUSTERS.forEach(function (c) {
        var p = previewTargets[c.id] || { x: OVERVIEW_SLOTS[c.id].x, y: OVERVIEW_SLOTS[c.id].y };
        t.clusters[c.id] = {
          x: p.x, y: p.y, scale: .26, opacity: .10, highlight: 0, bend: 0, strength: 0,
          weight: scene.modelFor(c.id).weight
        };
      });
    }
    return t;
  }

  function cloneState(s) {
    var out = {
      core: { x: s.core.x, y: s.core.y, scale: s.core.scale, opacity: s.core.opacity },
      orbitAlpha: s.orbitAlpha, beam: s.beam, fanAlpha: s.fanAlpha, cardsAlpha: s.cardsAlpha, clusters: {}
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
    var out = {
      core: {
        x: K.lerp(a.core.x, b.core.x, t), y: K.lerp(a.core.y, b.core.y, t),
        scale: K.lerp(a.core.scale, b.core.scale, t), opacity: K.lerp(a.core.opacity, b.core.opacity, t)
      },
      orbitAlpha: K.lerp(a.orbitAlpha, b.orbitAlpha, t),
      beam: K.lerp(a.beam, b.beam, t), fanAlpha: K.lerp(a.fanAlpha, b.fanAlpha, t),
      cardsAlpha: K.lerp(a.cardsAlpha, b.cardsAlpha, t), clusters: {}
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

  var state = null;
  var transition = null;

  function startTransition(target, duration) {
    var from = cloneState(state);
    var to = cloneState(target);
    var now = performance.now();
    transition = { from: from, to: to, start: now, duration: duration || 1150 };
    state = from;
    cssRedrawUntil = Math.max(cssRedrawUntil, now + (duration || 1150) + 120);
    needsRedraw = true;
  }
  function updateTransition(now) {
    if (!transition) return;
    var t = Math.max(0, Math.min(1, (now - transition.start) / transition.duration));
    var e = t < .5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
    if (t >= 1) {
      state = transition.to;
      transition = null;
    } else {
      state = lerpState(transition.from, transition.to, e);
    }
  }

  /* ── DOM 构建 ─────────────────────────────────────────────────────── */
  var cardsRoot = document.getElementById('cards');
  cardsRoot.innerHTML = CLUSTERS.map(function (c) {
    return '<div class="cluster-card card-' + c.id + '" role="button" tabindex="0" aria-pressed="false" aria-label="' + c.name + '，' + c.countText + ' ' + c.unit + '">' +
      window.KH_CARD(c) + '<div class="cc-open">已展开 · TOP 9</div></div>';
  }).join('');
  var cardEls = {};
  CARD_IDS.forEach(function (id) { cardEls[id] = cardsRoot.querySelector('.card-' + id); });

  document.getElementById('legend-rows').innerHTML = window.KH_LEGEND();

  var previewRoot = document.getElementById('cluster-previews');
  previewRoot.innerHTML = CLUSTERS.map(function (c) {
    return '<div class="cluster-preview' + (c.id === 'documents' ? ' active' : '') + '" data-cluster="' + c.id + '" role="button" tabindex="0" aria-label="打开 ' + c.name + ' 星团">' +
      '<canvas class="cp-graph" aria-hidden="true"></canvas>' +
      '<div class="cp-name">' + c.name + '<em>' + c.en + '</em></div>' +
      '<div class="cp-sub">' + c.subtitle + ' · <b>' + c.countText + '</b></div>' +
      '</div>';
  }).join('');

  var fanList = document.getElementById('fan-list');
  var crumbName = document.getElementById('focus-crumb-name');
  var crumbEn = document.getElementById('focus-crumb-en');
  var fanItemsFor = null;
  var fanTargets = [];
  var fanBends = [];
  var fanBendFrom = null, fanBendTo = null, fanBendStart = 0;
  var fanBendDur = 700;
  var fanSeed = 0;
  var fanBulletsCache = [];
  var previewActive = 'documents';

  function seedOf(str) {
    var h = 2166136261;
    for (var i = 0; i < str.length; i++) { h ^= str.charCodeAt(i); h = Math.imul(h, 16777619); }
    return h >>> 0;
  }

  function buildFanItems(id) {
    var items = window.KH_FOCUS_ITEMS[id] || window.KH_TOPICS;
    fanList.innerHTML = items.map(function (t) {
      return '<div class="fan-row"><i class="fan-bullet"></i><div class="fan-copy"><div class="fan-title">' + t.title + '</div><div class="fan-meta">' + t.meta + '</div></div></div>';
    }).join('');
    fanList.setAttribute('aria-label', (BY_ID[id] || {}).name + '下的内容');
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
    fanTargets = fanBulletsCache.map(function (el) {
      var r = el.getBoundingClientRect();
      return { x: r.left - sr.left + r.width / 2, y: r.top - sr.top + r.height / 2 };
    });
  }

  function applyCardLayout(view) {
    if (view === 'library') return;
    CARD_IDS.forEach(function (id) {
      var el = cardEls[id];
      if (!el) return;
      var left, top, width;
      if (view === 'focus') {
        var chosen = id === selected;
        left = chosen ? 330 : 350;
        top = FOCUS_CARD_TOP[id];
        width = chosen ? 198 : 170;
      } else {
        var p = OVERVIEW_CARD[id];
        left = p[0]; top = p[1]; width = p[2];
      }
      el.style.left = left + 'px';
      el.style.top = top + 'px';
      el.style.width = width + 'px';
    });
  }

  function updateCardSelectedUI() {
    CARD_IDS.forEach(function (id) {
      var el = cardEls[id];
      el.classList.toggle('is-selected', id === selected);
      el.setAttribute('aria-pressed', (currentView === 'focus' && id === selected) ? 'true' : 'false');
      var open = el.querySelector('.cc-open');
      if (open) open.textContent = '已展开 · TOP 9';
    });
  }

  function updateFocusCopy() {
    var c = BY_ID[selected] || BY_ID.topics;
    crumbName.textContent = c.name;
    crumbEn.textContent = 'KNOWLEDGE GRAPH / ' + c.en;
    fanSeed = seedOf(selected) % 997;
    document.title = currentView === 'overview' ? '知识中枢 · 知识星图' :
      currentView === 'focus' ? (c.name + ' · 星团聚焦') :
        '知识文库 · 知识中枢';
  }

  function materializeSelection(id) {
    if (!BY_ID[id]) return;
    selected = id;
    updateCardSelectedUI();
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
  }

  function selectCluster(id) {
    if (!BY_ID[id] || id === selected) return;
    materializeSelection(id);
    if (currentView === 'focus') {
      applyCardLayout('focus');
      startTransition(makeTarget('focus', selected), 760);
      syncURL(false);
    }
    needsRedraw = true;
    cssRedrawUntil = performance.now() + 1200;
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

  /* 侧栏卡片、预览小图与图表 */
  var miniCanvases = {}, miniCtxs = {};
  CLUSTERS.forEach(function (c) {
    var cv = document.querySelector('.cluster-preview[data-cluster="' + c.id + '"] .cp-graph');
    if (!cv) return;
    cv.width = 150 * dpr; cv.height = 62 * dpr;
    var g = cv.getContext('2d');
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    miniCanvases[c.id] = cv; miniCtxs[c.id] = g;
  });

  var previewLinks = document.getElementById('preview-links');
  var pctx = previewLinks.getContext('2d');
  var previewW = 0, previewH = 0;

  function sizePreviewOverlay() {
    var panel = document.querySelector('.five-panel');
    if (!panel) return;
    previewW = panel.clientWidth; previewH = panel.clientHeight;
    if (!previewW || !previewH) return;
    previewLinks.width = previewW * dpr; previewLinks.height = previewH * dpr;
    pctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }

  var chartCanvas = document.getElementById('chart');
  var chartCtx = chartCanvas.getContext('2d');
  var chartW = 398, chartH = 78;
  var chartPoints = [];
  var chartState = null;

  function sizeChart() {
    var wrap = document.querySelector('.ap-chart-wrap');
    if (!wrap) return;
    chartW = Math.max(1, wrap.clientWidth); chartH = Math.max(1, wrap.clientHeight);
    chartCanvas.width = chartW * dpr; chartCanvas.height = chartH * dpr;
    chartCtx.setTransform(dpr, 0, 0, dpr, 0, 0);
    buildChartPoints();
  }
  function buildChartPoints() {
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
    var marks = [[3, 1.5], [9, 2.0], [18, 3.1], [25, 4.2], [32, 5.6]];
    marks.forEach(function (m) {
      g.fillStyle = 'rgba(255,242,211,.72)';
      g.beginPath(); g.arc(m[0] / 32 * w, chartPoints[m[0]][1], m[1], 0, TAU); g.fill();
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
  function fmtN(n) { return String(Math.round(n)).replace(/\B(?=(\d{3})+(?!\d))/g, ','); }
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

  /* ── 悬停、预览相互关联 ───────────────────────────────────────────── */
  var hoverVals = {};
  CARD_IDS.forEach(function (id) { hoverVals[id] = 0; });
  var hoverSource = null;
  var hoveredCluster = null;

  function setHover(source, id) {
    if (!BY_ID[id]) return;
    hoverSource = source;
    hoveredCluster = id;
    if (currentView === 'library') { previewActive = id; updatePreviewActive(); }
    needsRedraw = true;
    cssRedrawUntil = Math.max(cssRedrawUntil, performance.now() + 500);
  }
  function clearHover(source) {
    if (hoverSource !== source) return;
    hoverSource = null;
    hoveredCluster = null;
    if (currentView === 'library') { previewActive = 'documents'; updatePreviewActive(); }
    needsRedraw = true;
    cssRedrawUntil = Math.max(cssRedrawUntil, performance.now() + 500);
  }
  function updatePreviewActive() {
    Array.prototype.forEach.call(document.querySelectorAll('.cluster-preview'), function (el) {
      el.classList.toggle('active', el.getAttribute('data-cluster') === previewActive);
    });
    Array.prototype.forEach.call(document.querySelectorAll('.doc-card'), function (el) {
      el.classList.toggle('is-linked', el.getAttribute('data-cluster') === previewActive && !!hoverSource && hoverSource.indexOf('doc-') === 0);
    });
  }

  function clusterAt(x, y) {
    if (!state || currentView === 'library') return null;
    var best = null, bestD = 1e9;
    CARD_IDS.forEach(function (id) {
      var c = state.clusters[id];
      var rad = Math.max(46, 142 * c.scale);
      var dx = x - c.x, dy = y - c.y;
      var d = Math.sqrt(dx * dx + dy * dy);
      if (d < rad && d < bestD) { bestD = d; best = id; }
    });
    return best;
  }

  function pointerPos(evt) {
    var r = stage.getBoundingClientRect();
    return { x: evt.clientX - r.left, y: evt.clientY - r.top };
  }
  canvas.addEventListener('pointermove', function (evt) {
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
    var p = pointerPos(evt);
    var id = clusterAt(p.x, p.y);
    if (!id) return;
    if (currentView === 'overview') applyView('focus', { cluster: id, history: 'push' });
    else if (currentView === 'focus') selectCluster(id);
  });

  CARD_IDS.forEach(function (id) {
    var el = cardEls[id];
    el.addEventListener('click', function () {
      if (currentView === 'overview') applyView('focus', { cluster: id, history: 'push' });
      else if (currentView === 'focus') selectCluster(id);
    });
    el.addEventListener('keydown', function (evt) {
      if (evt.key === 'Enter' || evt.key === ' ') {
        evt.preventDefault();
        if (currentView === 'overview') applyView('focus', { cluster: id, history: 'push' });
        else if (currentView === 'focus') selectCluster(id);
      }
    });
  });

  Array.prototype.forEach.call(document.querySelectorAll('.cluster-preview'), function (el) {
    var id = el.getAttribute('data-cluster');
    el.addEventListener('pointerenter', function () { setHover('preview', id); });
    el.addEventListener('pointerleave', function () { clearHover('preview'); });
    el.addEventListener('click', function () { applyView('focus', { cluster: id, history: 'push' }); });
    el.addEventListener('keydown', function (evt) {
      if (evt.key === 'Enter' || evt.key === ' ') {
        evt.preventDefault(); applyView('focus', { cluster: id, history: 'push' });
      }
    });
  });
  Array.prototype.forEach.call(document.querySelectorAll('.doc-card'), function (el) {
    var id = el.getAttribute('data-cluster');
    var src = 'doc-' + id;
    el.addEventListener('pointerenter', function () { setHover(src, id); });
    el.addEventListener('pointerleave', function () { clearHover(src); });
    el.addEventListener('focus', function () { setHover(src, id); });
    el.addEventListener('blur', function () { clearHover(src); });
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
    CARD_IDS.forEach(function (id) {
      cardEls[id].setAttribute('aria-pressed', (view === 'focus' && id === selected) ? 'true' : 'false');
      cardEls[id].tabIndex = view === 'library' ? -1 : 0;
      if (view === 'library') cardEls[id].setAttribute('aria-hidden', 'true');
      else cardEls[id].removeAttribute('aria-hidden');
    });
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

  function measurementAfterView() {
    measurePreviews();
    sizePreviewOverlay();
    sizeChart();
    measureFanTargets();
  }

  function applyView(view, opts) {
    opts = opts || {};
    if (view !== 'overview' && view !== 'focus' && view !== 'library') return;
    if (view === currentView && (!opts.cluster || opts.cluster === selected)) return;
    if (opts.cluster && BY_ID[opts.cluster] && opts.cluster !== selected) materializeSelection(opts.cluster);
    currentView = view;
    hoverSource = null; hoveredCluster = null; canvas.style.cursor = '';
    previewActive = 'documents';
    updatePreviewActive();
    if (view !== 'library') applyCardLayout(view);
    setViewUI(view);
    startTransition(makeTarget(view, selected), opts.duration || 1150);
    needsRedraw = true;
    cssRedrawUntil = performance.now() + 1400;
    if (view === 'focus') {
      measureFanTargets();
      if (fanItemsFor !== selected) materializeSelection(selected);
    } else if (view === 'library') {
      measurementAfterView();
      var now = performance.now();
      startMetrics(now); startChart(now);
    }
    if (opts.history === 'push') syncURL(true);
    if (opts.history === 'replace') syncURL(false);
    document.documentElement.dataset.view = view;
  }

  Array.prototype.forEach.call(document.querySelectorAll('.nav-tab[data-nav]'), function (a) {
    a.addEventListener('click', function (evt) {
      evt.preventDefault();
      applyView(a.getAttribute('data-nav'), { history: 'push' });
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
  window.addEventListener('resize', function () { measurementAfterView(); });

  /* 控件 */
  var pauseBtn = document.getElementById('pause');
  var pauseLabel = document.getElementById('pause-label');
  var replayBtn = document.getElementById('replay');
  var sourceBtn = document.getElementById('sources');
  function refreshPauseUI() {
    pauseBtn.setAttribute('aria-pressed', paused ? 'true' : 'false');
    pauseLabel.textContent = paused ? '继续 Resume' : '暂停 Pause';
    body.classList.toggle('is-paused', paused);
  }
  function setPaused(v) {
    paused = !!v;
    refreshPauseUI();
    needsRedraw = true;
    cssRedrawUntil = Math.max(cssRedrawUntil, performance.now() + 300);
  }
  pauseBtn.addEventListener('click', function (evt) {
    evt.preventDefault();
    setPaused(!paused);
  });
  replayBtn.addEventListener('click', function (evt) {
    evt.preventDefault();
    motionTime = 0;
    coreFlare = 1;
    setPaused(false);
    if (currentView === 'library') {
      var now = performance.now();
      startMetrics(now); startChart(now);
    }
    needsRedraw = true;
    cssRedrawUntil = performance.now() + 1400;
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
    scene.drawOrbit(ctx, s.core.x, s.core.y, s.core.scale, motionTime, s.orbitAlpha, { quality: quality });

    var beams = [];
    CARD_IDS.forEach(function (id, idx) {
      var c = s.clusters[id];
      var strength = c.strength * s.beam;
      if (strength <= .004) return;
      var cluster = BY_ID[id];
      var root = cluster.graph.nodes[cluster.graph.root];
      beams.push({ tx: c.x + root[0] * c.scale, ty: c.y + root[1] * c.scale, bend: c.bend, strength: strength, seed: 30 + idx * 7 });
    });
    beams.forEach(function (b) {
      scene.drawBeam(ctx, s.core.x, s.core.y, b.tx, b.ty, b.bend, b.strength, motionTime, b.seed, { quality: quality });
    });

    CARD_IDS.forEach(function (id) {
      scene.drawCluster(ctx, BY_ID[id], s.clusters[id], motionTime, {
        quality: quality, hover: hoverVals[id] || 0
      });
    });

    if (s.cardsAlpha > .01 && q.cardMotes > 0) {
      var sr = stage.getBoundingClientRect();
      CARD_IDS.forEach(function (id) {
        var r = cardEls[id].getBoundingClientRect();
        var cx = r.left - sr.left + r.width / 2;
        var cy = r.top - sr.top + r.height / 2;
        scene.drawDustAround(ctx, BY_ID[id], cx, cy, Math.max(66, Math.min(110, r.width * .55)), motionTime, {
          quality: quality, count: q.cardMotes, alpha: s.cardsAlpha,
          attract: hoverVals[id] || 0, yScale: .72, sizeScale: .86
        });
      });
    }

    if (s.fanAlpha > .01 && fanTargets.length) {
      var cr = cardEls[selected].getBoundingClientRect();
      var sr2 = stage.getBoundingClientRect();
      var anchor = { x: cr.right - sr2.left + 16, y: cr.top - sr2.top + cr.height * .5 };
      scene.drawFan(ctx, anchor, fanTargets, {
        alpha: s.fanAlpha, quality: quality, time: motionTime,
        seed: fanSeed, bends: fanBends
      });
    }

    scene.drawCore(ctx, s.core.x, s.core.y, s.core.scale, motionTime, s.core.opacity, coreFlare);
  }

  function drawLinkQuad(a, b, weight, seed) {
    var mx = (a.x + b.x) / 2;
    var my = (a.y + b.y) / 2 - (16 + Math.abs(a.x - b.x) * .055 + (seed % 3) * 4);
    var alpha = .032 + .055 * weight;
    pctx.save();
    pctx.globalCompositeOperation = 'lighter';
    pctx.strokeStyle = 'rgba(255,224,170,' + alpha + ')';
    pctx.lineWidth = .65;
    pctx.beginPath(); pctx.moveTo(a.x, a.y); pctx.quadraticCurveTo(mx, my, b.x, b.y); pctx.stroke();
    pctx.strokeStyle = 'rgba(255,215,150,' + (alpha * .32) + ')';
    pctx.lineWidth = 4.5;
    pctx.beginPath(); pctx.moveTo(a.x, a.y); pctx.quadraticCurveTo(mx, my, b.x, b.y); pctx.stroke();
    var t = ((motionTime * .085 + (seed * .137)) % 1 + 1) % 1;
    var u = 1 - t;
    var x = u * u * a.x + 2 * u * t * mx + t * t * b.x;
    var y = u * u * a.y + 2 * u * t * my + t * t * b.y;
    pctx.fillStyle = 'rgba(255,247,229,.66)';
    pctx.beginPath(); pctx.arc(x, y, 1.25 + weight * .3, 0, TAU); pctx.fill();
    pctx.restore();
  }

  function drawLibraryVisuals(now) {
    if (currentView !== 'library') return;
    var q = scene.quality[quality];
    CLUSTERS.forEach(function (c) {
      var g = miniCtxs[c.id];
      if (!g) return;
      g.clearRect(0, 0, 150, 62);
      scene.drawMiniCluster(g, c, motionTime, 150, 62, { quality: quality, glow: hoverVals[c.id] || 0 });
    });
    if (!previewW || !previewH) return;
    pctx.clearRect(0, 0, previewW, previewH);
    for (var i = 0; i < CARD_IDS.length - 1; i++) {
      var a = previewRoots[CARD_IDS[i]], b = previewRoots[CARD_IDS[i + 1]];
      if (a && b) drawLinkQuad(a, b, .35, i + 3);
    }
    var act = previewRoots[previewActive];
    if (act) {
      CARD_IDS.forEach(function (id, j) {
        if (id === previewActive) return;
        var p = previewRoots[id];
        if (p) drawLinkQuad(act, p, .9, j + 11);
      });
    }
    CLUSTERS.forEach(function (c) {
      var center = previewCenters[c.id];
      if (!center) return;
      scene.drawDustAround(pctx, c, center.x, center.y, 46, motionTime, {
        quality: quality, count: q.miniMotes, alpha: .9, attract: hoverVals[c.id] || 0,
        yScale: .70, sizeScale: .78
      });
    });
  }

  /* ── 画质自适应 ───────────────────────────────────────────────────── */
  var perf = { sum: 0, n: 0, start: performance.now(), warm: performance.now() };
  function setQuality(q) {
    if (!scene.quality[q] || q === quality) return;
    quality = q;
    document.documentElement.dataset.quality = q;
    needsRedraw = true;
    cssRedrawUntil = Math.max(cssRedrawUntil, performance.now() + 500);
  }
  function monitorQuality(now, rawDt) {
    if (qualityLocked || paused || document.hidden) { perf.sum = 0; perf.n = 0; perf.start = now; return; }
    if (now - perf.warm < 2600) { perf.sum = 0; perf.n = 0; perf.start = now; return; }
    /* 持续低帧率也要计入：只有切后台/恢复这类超长间隔才当成异常帧跳过 */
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
    raf = requestAnimationFrame(frame);
    var rawDt = now - lastFrameTime;
    lastFrameTime = now;
    var dt = Math.max(0, Math.min(.1, rawDt / 1000));
    if (!paused) motionTime += dt;

    updateTransition(now);
    updateFanBends(now);
    if (coreFlare > 0.001) coreFlare *= Math.pow(.5, dt / .65); else coreFlare = 0;

    var k = paused ? 1 : Math.min(1, dt * 6.2);
    CARD_IDS.forEach(function (id) {
      var target = hoveredCluster === id ? 1 : 0;
      hoverVals[id] += (target - hoverVals[id]) * k;
      if (Math.abs(hoverVals[id] - target) < .001) hoverVals[id] = target;
    });

    if (currentView === 'library') {
      updateMetrics(now);
      updateChart(now);
    }
    monitorQuality(now, rawDt);

    var shouldDraw = !paused || !!transition || needsRedraw || now < cssRedrawUntil;
    if (shouldDraw) {
      drawMain(now);
      if (currentView === 'library') drawLibraryVisuals(now);
      needsRedraw = false;
      if (now - bootTime > 1200) markReady();
    }
    if (!readySignaled) markReady();
  }

  /* ── 初始化 ───────────────────────────────────────────────────────── */
  function init() {
    refreshPauseUI();
    currentView = loc.view;
    previewActive = 'documents';
    var initialBends = fanBendTargets(selected);
    fanBends = initialBends.slice();
    fanBendTo = initialBends.slice();
    fanBendFrom = initialBends.slice();
    fanBendStart = 0;
    buildFanItems(selected);
    updateCardSelectedUI();
    updateFocusCopy();
    applyCardLayout(currentView === 'library' ? 'overview' : currentView);
    setViewUI(currentView);
    sizeChart();
    sizePreviewOverlay();
    measurePreviews();
    measureFanTargets();
    state = cloneState(makeTarget(currentView, selected));
    if (currentView === 'library') {
      startMetrics(performance.now());
      startChart(performance.now());
    }
    document.documentElement.dataset.view = currentView;
    syncURL(false);
    document.body.classList.remove('is-booting');
    needsRedraw = true;
    raf = requestAnimationFrame(frame);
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
    scene: scene
  };

  if (document.fonts && document.fonts.ready) {
    document.fonts.ready.then(function () {
      measurementAfterView();
      measureFanTargets();
      needsRedraw = true;
    });
  }
  init();
})();
