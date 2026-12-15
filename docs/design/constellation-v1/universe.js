/* 知识中枢 · 连续聚焦知识宇宙（2026-12-15 v2）
 *
 * 参考视频不是「一个页面里堆满所有星团与连梁」，而是同一个宇宙的三档焦距：
 *   L0 深空总览：只有中心核、多层引力轨道、五个沿轨道运行的星团。
 *   L1 星团引力场：一个星团被拉离轨道并放大，一根连梁点亮，扇形光丝从星团右侧展开。
 *   L2 星团内部：文档星团成为新的局部中心，内部粒子/轨道展开，文章从粒子里析出。
 *
 * 三档不是三张独立页面：所有星团和核心共用一份 state，位置、比例、透明度连续插值；
 * 页面切换时轨道/星团/光丝/核心同帧形变。默认不显示固定连梁、图例、统计卡和星团卡。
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

  var loc = parseLocation();
  var currentView = loc.view;
  /* 文库在这个稿子里就是「文档星团内部」，不是另一张全局页面。 */
  var selected = currentView === 'library' ? 'documents' : (loc.cluster || 'topics');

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
  var transition = null;
  var state = null;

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
      CLUSTERS.forEach(function (c) {
        var p = trackPos(c.id, motionTime);
        t.clusters[c.id] = {
          x: p.x, y: p.y, scale: .82, opacity: 1, highlight: 0,
          bend: BEAM_BEND[c.id] || 0, strength: 0, weight: scene.modelFor(c.id).weight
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
          /* 其它星团退回自己的轨道，几乎隐去：这一档只看一个星团的引力场。 */
          var p = trackPos(c.id, motionTime);
          t.clusters[c.id] = {
            x: p.x, y: p.y, scale: .16, opacity: .10, highlight: 0,
            bend: 0, strength: 0, weight: scene.modelFor(c.id).weight
          };
        }
      });
    } else {
      /* 文档星团内部：共享核心退到画面外，文档星团本身成为局部中心。 */
      t.core = { x: -560, y: 470, scale: .96, opacity: 0 };
      t.orbitAlpha = 0; t.beam = 0; t.fanAlpha = 0; t.localOrbit = .62;
      CLUSTERS.forEach(function (c) {
        if (c.id === 'documents') {
          t.clusters[c.id] = {
            x: 270, y: 478, scale: 2.10, opacity: 1, highlight: .52,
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
    transition = { from: from, to: to, start: performance.now(), duration: duration || 1250 };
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
      s.highlight = 0; s.bend = BEAM_BEND[c.id] || 0; s.strength = 0;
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
      ctx.strokeStyle = rgba(c, .19 * op);
      ctx.lineWidth = 1.0;
      ctx.beginPath(); ctx.ellipse(CORE.x, CORE.y, tr.rx, tr.ry, tr.rot, ang - .36, ang + .04); ctx.stroke();
      ctx.strokeStyle = rgba([255, 246, 224], .19 * op);
      ctx.lineWidth = .45;
      ctx.beginPath(); ctx.ellipse(CORE.x, CORE.y, tr.rx, tr.ry, tr.rot, ang - .12, ang + .03); ctx.stroke();
    });
    ctx.restore();
  }

  /* ── DOM：星团标签、聚焦导轨、聚焦列表 ─────────────────────────── */
  var hoverVals = {};
  CARD_IDS.forEach(function (id) { hoverVals[id] = 0; });
  var hoveredCluster = null;
  var hoverSource = null;

  function setHover(source, id) {
    if (!BY_ID[id]) return;
    var prev = hoveredCluster;
    hoverSource = source;
    hoveredCluster = id;
    if (prev !== id && prev && tagEls[prev]) tagEls[prev].classList.remove('is-hovered');
    if (tagEls[id]) tagEls[id].classList.add('is-hovered');
    updateDocLinked();
    needsRedraw = true;
  }
  function clearHover(source) {
    if (hoverSource !== source) return;
    if (hoveredCluster && tagEls[hoveredCluster]) tagEls[hoveredCluster].classList.remove('is-hovered');
    hoverSource = null;
    hoveredCluster = null;
    updateDocLinked();
    needsRedraw = true;
  }
  function updateDocLinked() {
    Array.prototype.forEach.call(document.querySelectorAll('.doc-card'), function (el) {
      el.classList.toggle('is-linked', !!hoverSource && hoverSource.indexOf('doc-') === 0);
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
    fanTargets = fanBulletsCache.map(function (el) {
      var r = el.getBoundingClientRect();
      return { x: r.left - sr.left + r.width / 2, y: r.top - sr.top + r.height / 2 };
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
    materializeSelection(id);
    if (currentView === 'focus') {
      startTransition(makeTarget('focus', selected), 980);
      syncURL(false);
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

  /* ── 文档卡悬停：进入内部后仍能回指星团 ─────────────────────────── */
  Array.prototype.forEach.call(document.querySelectorAll('.doc-card'), function (el) {
    var id = el.getAttribute('data-cluster') || 'documents';
    var src = 'doc-' + id;
    el.addEventListener('pointerenter', function () { setHover(src, id); });
    el.addEventListener('pointerleave', function () { clearHover(src); });
    el.addEventListener('focus', function () { setHover(src, id); });
    el.addEventListener('blur', function () { clearHover(src); });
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
    return { x: evt.clientX - r.left, y: evt.clientY - r.top };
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
    [[3, 1.5], [9, 2.0], [18, 3.1], [25, 4.2], [32, 5.6]].forEach(function (m) {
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
    if (view === 'library' && selected !== 'documents') materializeSelection('documents');
    if (opts.cluster && BY_ID[opts.cluster] && opts.cluster !== selected) materializeSelection(opts.cluster);
    if (view === currentView && (!opts.cluster || opts.cluster === selected)) return;
    currentView = view;
    if (hoveredCluster && tagEls[hoveredCluster]) tagEls[hoveredCluster].classList.remove('is-hovered');
    hoverSource = null; hoveredCluster = null;
    updateDocLinked();
    canvas.style.cursor = '';
    setViewUI(view);
    startTransition(makeTarget(view, selected), opts.duration || 1250);
    needsRedraw = true;
    if (view === 'focus') {
      measureFanTargets();
      if (fanItemsFor !== selected) materializeSelection(selected);
    } else if (view === 'library') {
      var now = performance.now();
      sizeChart();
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
    measureFanTargets();
    sizeChart();
    needsRedraw = true;
  });

  /* ── 控件 ─────────────────────────────────────────────────────────── */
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
  }
  pauseBtn.addEventListener('click', function (evt) { evt.preventDefault(); setPaused(!paused); });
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
  });
  sourceBtn.addEventListener('click', function (evt) {
    evt.preventDefault();
    applyView('focus', { cluster: 'sources', history: 'push' });
  });

  /* ── 画 ───────────────────────────────────────────────────────────── */
  function drawMain() {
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
      scene.drawOrbit(ctx, lc.x, lc.y, .585, motionTime, s.localOrbit, {
        quality: quality, maxRings: 6, detail: .42
      });
    }

    /* 连梁不是常驻导航：总览默认 0，悬停才亮一根；聚焦只亮选中那根。 */
    CARD_IDS.forEach(function (id, idx) {
      var c = s.clusters[id];
      var hoverBoost = currentView === 'overview' ? (hoverVals[id] || 0) * .78 : 0;
      var strength = c.strength * s.beam + hoverBoost;
      if (strength <= .004) return;
      var cluster = BY_ID[id];
      var root = cluster.graph.nodes[cluster.graph.root];
      var tx = c.x + root[0] * c.scale, ty = c.y + root[1] * c.scale;
      scene.drawBeam(ctx, s.core.x, s.core.y, tx, ty, c.bend, strength, motionTime, 30 + idx * 7, { quality: quality });
    });

    /* 扇形光丝从被放大的星团本身（根节点）出发，不是从卡片边缘出发。 */
    if (s.fanAlpha > .01 && fanTargets.length) {
      var sc = s.clusters[selected];
      var cluster = BY_ID[selected];
      var root = cluster.graph.nodes[cluster.graph.root];
      var anchor = {
        x: sc.x + root[0] * sc.scale,
        y: sc.y + root[1] * sc.scale
      };
      scene.drawFan(ctx, anchor, fanTargets, {
        alpha: s.fanAlpha, quality: quality, time: motionTime,
        seed: fanSeed, bends: fanBends
      });
    }

    CARD_IDS.forEach(function (id) {
      scene.drawCluster(ctx, BY_ID[id], s.clusters[id], motionTime, {
        quality: quality, hover: hoverVals[id] || 0
      });
    });

    scene.drawCore(ctx, s.core.x, s.core.y, s.core.scale, motionTime, s.core.opacity, coreFlare);
  }

  /* ── 画质自适应 ───────────────────────────────────────────────────── */
  var perf = { sum: 0, n: 0, start: performance.now(), warm: performance.now() };
  function setQuality(q) {
    if (!scene.quality[q] || q === quality) return;
    quality = q;
    document.documentElement.dataset.quality = q;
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

    applyAmbientDrift();
    if (currentView === 'overview') syncTags();

    if (currentView === 'library') {
      updateMetrics(now);
      updateChart(now);
    }
    monitorQuality(now, rawDt);

    if (!paused || transition || needsRedraw) {
      drawMain();
      needsRedraw = false;
    }
    if (!readySignaled && now - bootTime > 500) markReady();
  }

  /* ── 初始化 ───────────────────────────────────────────────────────── */
  function init() {
    refreshPauseUI();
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
    sizeChart();
    measureFanTargets();
    state = cloneState(makeTarget(currentView, selected));
    if (currentView === 'library') {
      startMetrics(performance.now());
      startChart(performance.now());
    }
    document.documentElement.dataset.view = currentView;
    syncURL(false);
    body.classList.remove('is-booting');
    needsRedraw = true;
    requestAnimationFrame(frame);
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
