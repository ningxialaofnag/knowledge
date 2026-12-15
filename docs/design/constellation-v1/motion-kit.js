/* 知识中枢 · 动态知识宇宙 · Canvas 2D 场景引擎
 *
 * 这个文件只负责“画”与“算”：星尘、轨道、连梁光子、星团星座、光尘、核心呼吸、
 * 聚焦页扇形光丝、五团预览之间的微弱光路。
 * 组合、镜头、DOM 卡片、页面连续变形在 universe.js。
 *
 * 设计约束：
 *  - 不依赖 WebGL 或第三方库，黑底 + 暖白/金;
 *  - 粒子数量按 quality(high/mid/low) 分级，星团在远景时自动隐去细边与节点;
 *  - 时间只从外部传入，暂停/重播完全由 universe.js 控制。
 */
(function () {
  'use strict';
  var TAU = Math.PI * 2;

  function clamp(v, a, b) { return v < a ? a : v > b ? b : v; }
  function lerp(a, b, t) { return a + (b - a) * t; }
  function smoothstep(a, b, x) {
    var t = clamp((x - a) / (b - a), 0, 1);
    return t * t * (3 - 2 * t);
  }
  function seedOf(str) {
    var h = 2166136261;
    for (var i = 0; i < str.length; i++) { h ^= str.charCodeAt(i); h = Math.imul(h, 16777619); }
    return h >>> 0;
  }
  function rng(seed) {
    var s = seed >>> 0;
    return function () { s = (s * 1664525 + 1013904223) >>> 0; return s / 4294967296; };
  }
  function rgba(c, a) { return 'rgba(' + c[0] + ',' + c[1] + ',' + c[2] + ',' + clamp(a, 0, 1) + ')'; }
  function quadPoint(x1, y1, cx, cy, x2, y2, t) {
    var u = 1 - t;
    return [u * u * x1 + 2 * u * t * cx + t * t * x2, u * u * y1 + 2 * u * t * cy + t * t * y2];
  }
  function cubicPoint(p0, p1, p2, p3, t) {
    var u = 1 - t;
    return [
      u * u * u * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t * t * t * p3[0],
      u * u * u * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t * t * t * p3[1]
    ];
  }

  /* ── 可复用的径向光斑精灵（避免每帧建几十个 gradient） ─────────────── */
  function makeGlowSprite(color, size) {
    size = size || 64;
    var c = document.createElement('canvas'); c.width = c.height = size;
    var g = c.getContext('2d');
    var gr = g.createRadialGradient(size / 2, size / 2, 0, size / 2, size / 2, size / 2);
    gr.addColorStop(0, rgba(color, 1));
    gr.addColorStop(.18, rgba(color, .58));
    gr.addColorStop(.48, rgba(color, .15));
    gr.addColorStop(1, rgba(color, 0));
    g.fillStyle = gr; g.fillRect(0, 0, size, size);
    return c;
  }
  var SPRITES = {
    white: makeGlowSprite([255, 255, 255]),
    warm: makeGlowSprite([255, 243, 214]),
    gold: makeGlowSprite([255, 215, 150]),
    cool: makeGlowSprite([188, 219, 255])
  };

  function drawSprite(ctx, sprite, x, y, radius, alpha) {
    if (alpha <= 0 || radius <= 0) return;
    var prev = ctx.globalAlpha;
    ctx.globalAlpha = clamp(prev * alpha, 0, 1);
    ctx.drawImage(sprite, x - radius, y - radius, radius * 2, radius * 2);
    ctx.globalAlpha = prev;
  }
  function radialGradient(ctx, x, y, r, stops) {
    var g = ctx.createRadialGradient(x, y, 0, x, y, r);
    for (var i = 0; i < stops.length; i++) g.addColorStop(stops[i][0], stops[i][1]);
    ctx.fillStyle = g;
    ctx.beginPath(); ctx.arc(x, y, r, 0, TAU); ctx.fill();
  }
  function ellipseGlow(ctx, x, y, rx, ry, rot, color, alpha) {
    ctx.save();
    ctx.translate(x, y); ctx.rotate(rot); ctx.scale(rx, ry);
    var g = ctx.createRadialGradient(0, 0, 0, 0, 0, 1);
    g.addColorStop(0, rgba(color, alpha));
    g.addColorStop(.34, rgba(color, alpha * .52));
    g.addColorStop(.72, rgba(color, alpha * .13));
    g.addColorStop(1, rgba(color, 0));
    ctx.fillStyle = g; ctx.beginPath(); ctx.arc(0, 0, 1, 0, TAU); ctx.fill();
    ctx.restore();
  }

  /* ── 核心：预渲染一次星芒纹理；每帧只做透明度与轻缩放 = 呼吸 ───────── */
  function drawCoreTexture(g, cx, cy, scale) {
    g.save();
    g.globalCompositeOperation = 'lighter';
    radialGradient(g, cx, cy, 160 * scale, [
      [0, 'rgba(255,246,219,.30)'], [.14, 'rgba(255,230,177,.16)'],
      [.42, 'rgba(255,216,148,.055)'], [1, 'rgba(255,216,148,0)']
    ]);
    radialGradient(g, cx, cy, 66 * scale, [
      [0, 'rgba(255,255,247,.80)'], [.19, 'rgba(255,248,224,.46)'],
      [.52, 'rgba(255,226,164,.14)'], [1, 'rgba(255,226,164,0)']
    ]);
    var rays = [
      [-1.57, 178, .93, .62], [-1.38, 118, .52, .52], [-1.79, 140, .56, .52],
      [-.82, 78, .28, .48], [-2.28, 92, .32, .48], [0, 142, .44, .58],
      [Math.PI, 142, .44, .58], [-.18, 66, .20, .45], [-2.94, 70, .21, .45],
      [-1.22, 58, .17, .42], [-1.94, 60, .18, .42], [.72, 50, .16, .40], [2.40, 52, .17, .40]
    ];
    rays.forEach(function (r, idx) {
      var ang = r[0], len = r[1] * scale, width = r[2], alpha = r[3];
      var x2 = cx + Math.cos(ang) * len, y2 = cy + Math.sin(ang) * len;
      var gr = g.createLinearGradient(cx, cy, x2, y2);
      gr.addColorStop(0, 'rgba(255,255,247,' + alpha + ')');
      gr.addColorStop(.18, 'rgba(255,240,206,' + alpha * .58 + ')');
      gr.addColorStop(.60, 'rgba(255,226,174,' + alpha * .20 + ')');
      gr.addColorStop(1, 'rgba(255,226,174,0)');
      g.strokeStyle = gr; g.lineWidth = width;
      g.shadowColor = 'rgba(255,218,154,.55)';
      g.shadowBlur = idx < 6 ? 12 : 4;
      g.beginPath(); g.moveTo(cx, cy); g.lineTo(x2, y2); g.stroke();
    });
    g.shadowBlur = 0;
    var rand = rng(991);
    for (var i = 0; i < 24; i++) {
      var a = rand() * TAU, r = (8 + rand() * 48) * scale;
      g.fillStyle = 'rgba(255,247,225,' + (.10 + rand() * .30) + ')';
      g.beginPath(); g.arc(cx + Math.cos(a) * r, cy + Math.sin(a) * r * .54, (.35 + rand() * .9) * scale, 0, TAU); g.fill();
    }
    g.fillStyle = 'rgba(255,255,248,.98)';
    g.shadowColor = 'rgba(255,238,198,.9)';
    g.shadowBlur = 22 * scale;
    g.beginPath(); g.arc(cx, cy, 3.5 * scale, 0, TAU); g.fill();
    g.shadowBlur = 0;
    g.fillStyle = 'rgba(255,244,214,.72)';
    g.beginPath(); g.arc(cx, cy, 7.2 * scale, 0, TAU); g.fill();
    g.fillStyle = 'rgba(255,255,250,.98)';
    g.beginPath(); g.arc(cx, cy, 3.2 * scale, 0, TAU); g.fill();
    g.restore();
  }
  var CORE_SPRITE = (function () {
    var size = 520, q = 2;
    var c = document.createElement('canvas'); c.width = c.height = size * q;
    var g = c.getContext('2d');
    g.scale(q, q);
    drawCoreTexture(g, size / 2, size / 2, 1);
    return { canvas: c, size: size };
  })();

  function fitGraph(cluster, w, h, padX, padY) {
    var nodes = cluster.graph.nodes;
    var minX = 1e9, maxX = -1e9, minY = 1e9, maxY = -1e9;
    nodes.forEach(function (n) {
      minX = Math.min(minX, n[0]); maxX = Math.max(maxX, n[0]);
      minY = Math.min(minY, n[1]); maxY = Math.max(maxY, n[1]);
    });
    var sx = (w - padX * 2) / Math.max(1, maxX - minX);
    var sy = (h - padY * 2) / Math.max(1, maxY - minY);
    var s = Math.min(sx, sy);
    return { s: s, ox: w / 2 - (minX + maxX) / 2 * s, oy: h / 2 - (minY + maxY) / 2 * s };
  }
  function miniRoot(cluster) {
    var fit = fitGraph(cluster, 150, 62, 13, 7);
    var n = cluster.graph.nodes[cluster.graph.root];
    return { x: fit.ox + n[0] * fit.s, y: fit.oy + n[1] * fit.s };
  }

  var RING_DEFS = [
    [350, 102, -.12, .13, .62], [310, 89, -.11, .18, .58], [272, 77, -.10, .18, .55],
    [228, 65, -.09, .17, .55], [186, 53, -.075, .19, .52], [144, 42, -.06, .16, .50],
    [252, 112, .24, .085, .52], [332, 132, .13, .065, .52], [152, 74, .19, .07, .50]
  ];
  var BEAD_ANGLES = [.72, .88, .64, .78, .56, .92, .7, .82, .6, .9];

  var QUALITY = {
    high: { stars: 420, dust: 1300, clusterMotes: 26, cardMotes: 15, miniMotes: 12, pulses: true, arcs: true, shadow: false, miniPulses: true },
    mid: { stars: 300, dust: 760, clusterMotes: 18, cardMotes: 9, miniMotes: 8, pulses: true, arcs: true, shadow: false, miniPulses: true },
    low: { stars: 190, dust: 320, clusterMotes: 9, cardMotes: 0, miniMotes: 4, pulses: false, arcs: true, shadow: false, miniPulses: false }
  };

  function createScene(W, H, clusterList) {
    clusterList = clusterList || window.KH_CLUSTERS || [];
    var models = {};
    var maxRaw = 1;

    clusterList.forEach(function (c) {
      var g = c.graph, rand = rng(seedOf(c.id) || 7);
      var climate = c.climate || {
        edge: [249, 244, 231], node: [255, 246, 225], root: [255, 222, 163],
        halo: [255, 215, 145], haloScale: 1, haloAlpha: 1, moteMix: .5,
        moteScale: 1, field: 0, motion: 1, orbit: 1, spread: 1
      };
      var deg = {}, maxDeg = 1;
      g.nodes.forEach(function (_, i) { deg[i] = 0; });
      g.edges.forEach(function (e) { deg[e[0]] = (deg[e[0]] || 0) + 1; deg[e[1]] = (deg[e[1]] || 0) + 1; });
      Object.keys(deg).forEach(function (k) { maxDeg = Math.max(maxDeg, deg[k]); });
      var raw = g.nodes.length * 1.15 + g.edges.length * 1.7;
      maxRaw = Math.max(maxRaw, raw);

      var motes = [];
      for (var i = 0; i < 58; i++) {
        var gold = rand() < climate.moteMix;
        motes.push({
          angle: rand() * TAU,
          radius: .28 + Math.pow(rand(), .8) * .94,
          speed: .045 + rand() * .13,
          breathSpeed: .16 + rand() * .4,
          phase: rand() * TAU,
          size: .32 + Math.pow(rand(), 1.4) * .86,
          style: rgba(gold ? climate.root : climate.edge, .12 + rand() * .5),
          alpha: .22 + rand() * .5,
          warm: gold
        });
      }
      /* 星团不是一张平面图：每团周围还有一层自己的凝结尘，密度和分布各不相同。
       * 文档库/知识页更密，对话记录更散，来源更细，主题更少但更亮。 */
      var field = [];
      for (var fi = 0; fi < climate.field; fi++) {
        var fa = rand() * TAU, fr = Math.pow(rand(), .62) * 1.18;
        field.push({
          angle: fa, r: fr, speed: (.028 + rand() * .055) * climate.orbit,
          phase: rand() * TAU, size: .22 + Math.pow(rand(), 1.3) * .62,
          warm: rand() < climate.moteMix, style: rgba(rand() < .42 ? climate.halo : climate.edge, .13 + rand() * .30)
        });
      }
      models[c.id] = {
        deg: deg, maxDeg: maxDeg, weights: g.nodes.map(function (_, j) { return (deg[j] || 0) / maxDeg; }),
        raw: raw, weight: .5, motes: motes, field: field, climate: climate,
        edgePhases: g.edges.map(function () { return rand(); }),
        edgeSpeeds: g.edges.map(function () { return .026 + rand() * .035; }),
        phase: rand() * TAU
      };
    });
    clusterList.forEach(function (c) {
      var m = models[c.id];
      if (m) m.weight = .55 + .45 * (m.raw / maxRaw);
    });

    var starRand = rng(20261215);
    var stars = [];
    for (var s = 0; s < 420; s++) {
      var t = starRand();
      var r = t < .92 ? .25 + starRand() * .55 : .7 + starRand() * 1.05;
      stars.push({
        x: starRand() * W, y: starRand() * H, r: r,
        alpha: .035 + starRand() * .24,
        warm: starRand() < .22,
        phase: starRand() * TAU,
        twinkle: .35 + starRand() * 1.2,
        bright: t >= .92
      });
    }

    var dustRand = rng(424242);
    var dust = [];
    for (var d = 0; d < 1300; d++) {
      var inner = dustRand() < .82;
      var rr = .05 + Math.pow(dustRand(), .63) * .98;
      if (inner && dustRand() < .22) rr = .55 + Math.pow(dustRand(), .62) * .52;
      if (!inner) rr = .8 + dustRand() * .72;
      var col = dustRand() < .58 ? [255, 214, 146] : [255, 246, 224];
      var a = inner ? (.075 + Math.pow(dustRand(), 1.5) * .46) : (.025 + dustRand() * .12);
      var sz = inner ? (.28 + Math.pow(dustRand(), 1.5) * 1.15) : (.25 + dustRand() * .75);
      if (dustRand() < .018) sz += .75;
      dust.push({
        angle: dustRand() * TAU, rr: rr, ry: inner ? 1 : .95,
        speed: .066 / (.3 + rr) * (.75 + dustRand() * .55),
        size: sz, alpha: a, style: rgba(col, a),
        spark: sz > 1.35, inner: inner
      });
    }

    var rings = RING_DEFS.map(function (rd, i) {
      var speed = .075 * Math.pow(280 / rd[0], .8);
      return {
        rx: rd[0], ry: rd[1], rot: rd[2], alpha: rd[3], width: rd[4],
        speed: speed, phase: i * 1.37 + .4, precession: .034,
        precSpeed: speed * .30, arcLen: .28 + (i % 3) * .06
      };
    });
    var beads = BEAD_ANGLES.map(function (a, i) {
      return { angle: a * TAU, ring: i % 5, phase: i * .8, speed: .06 + (i % 4) * .008 };
    });

    function densityAt(x, y, clusters) {
      var dsum = 0;
      for (var i = 0; i < clusters.length; i++) {
        var c = clusters[i];
        if (c.opacity <= .002) continue;
        var rad = 72 + 150 * c.scale;
        var dx = (x - c.x) / rad, dy = (y - c.y) / (rad * .78);
        var dist = dx * dx + dy * dy;
        dsum += (c.opacity * c.weight) / (1 + dist * 3.1);
      }
      return clamp(dsum, 0, 1.6);
    }

    function drawBackground(ctx, time, clusters, opts) {
      opts = opts || {};
      var q = QUALITY[opts.quality || 'high'];
      ctx.save();
      ctx.globalCompositeOperation = 'source-over';
      ctx.fillStyle = opts.background || '#020202';
      ctx.fillRect(0, 0, W, H);
      ctx.restore();

      ctx.save();
      ctx.globalCompositeOperation = 'lighter';
      /* 背景密度并非装饰：节点越多 / 关系越强的星团，会在身后撑开更大的尘雾 */
      clusters.forEach(function (c) {
        if (c.opacity <= .01) return;
        var rad = 88 + 190 * c.scale;
        var climate = models[c.id] && models[c.id].climate;
        ellipseGlow(ctx, c.x, c.y, rad, rad * .72, -.1,
          climate ? climate.halo : [255, 213, 145],
          (.012 + .035 * c.weight * c.opacity) * (climate ? climate.haloAlpha : 1));
      });
      for (var i = 0; i < Math.min(stars.length, q.stars); i++) {
        var st = stars[i];
        var dens = densityAt(st.x, st.y, clusters);
        var tw = .72 + .28 * Math.sin(time * st.twinkle + st.phase);
        var a = clamp(st.alpha * tw * (1 + dens * 1.25), 0, 1);
        ctx.fillStyle = st.warm ? '#ffe2aa' : '#f8f4eb';
        ctx.globalAlpha = a;
        if (st.r < .7) {
          ctx.fillRect(st.x, st.y, st.r * 2, st.r * 2);
        } else {
          ctx.beginPath(); ctx.arc(st.x, st.y, st.r, 0, TAU); ctx.fill();
        }
        if (st.bright) {
          drawSprite(ctx, st.warm ? SPRITES.gold : SPRITES.white, st.x, st.y, st.r * 7, .28 + dens * .35);
        }
      }
      ctx.restore();
    }

    function drawOrbit(ctx, cx, cy, scale, time, alpha, opts) {
      opts = opts || {};
      var q = QUALITY[opts.quality || 'high'];
      if (alpha <= .002) return;
      var breath = .5 + .5 * Math.sin(time * .72);
      var dustAlpha = smoothstep(.18, .48, alpha);
      var detail = opts.detail == null ? 1 : opts.detail;
      ctx.save();
      ctx.globalCompositeOperation = 'lighter';
      ctx.globalAlpha = clamp(alpha, 0, 1);

      radialGradient(ctx, cx, cy, 292 * scale, [
        [0, 'rgba(255,225,162,' + (.085 * (.9 + .1 * breath)) + ')'],
        [.18, 'rgba(255,218,150,.042)'], [.45, 'rgba(255,209,135,.016)'], [1, 'rgba(255,209,135,0)']
      ]);
      ellipseGlow(ctx, cx, cy, 336 * scale * 1.10, 98 * scale * 1.28, -.12, [255, 211, 142], .085);
      ellipseGlow(ctx, cx, cy, 336 * scale * .72, 98 * scale * .72, -.12, [255, 238, 205], .11);

      /* 尘埃盘：每粒有自己的角速度，半径越大越慢；外圈慢、内圈快 */
      if (dustAlpha > .01 && detail > .01) {
        var dustCount = Math.min(dust.length, Math.round(q.dust * detail));
        ctx.save();
        ctx.globalAlpha = clamp(alpha * dustAlpha, 0, 1);
        ctx.translate(cx, cy);
        ctx.rotate(-.12);
        var rx = 336 * scale, ry = 98 * scale;
        for (var i = 0; i < dustCount; i++) {
          var p = dust[i];
          var a = p.angle + time * p.speed;
          var r = p.rr;
          var px = Math.cos(a) * r * rx;
          var py = Math.sin(a) * r * ry * p.ry;
          var sz = Math.max(.24, p.size * Math.pow(scale, .55));
          if (p.spark) {
            drawSprite(ctx, SPRITES.gold, px, py, sz * 6.5, .38);
          }
          ctx.fillStyle = p.style;
          ctx.fillRect(px - sz * .5, py - sz * .5, sz, sz);
        }
        ctx.restore();
      }

      /* 多层斜交轨道：轨道面以不同速度慢慢进动，亮弧沿椭圆环游走 */
      var white = [255, 240, 206], gold = [255, 221, 160];
      var ringLimit = opts.maxRings ? Math.min(opts.maxRings, rings.length) : rings.length;
      rings.slice(0, ringLimit).forEach(function (r, idx) {
        var rot = r.rot + Math.sin(time * r.precSpeed + r.phase) * r.precession;
        var rx = r.rx * scale, ry = r.ry * scale;
        ctx.strokeStyle = rgba(idx % 3 === 0 ? white : gold, r.alpha * .40);
        ctx.lineWidth = r.width * 2.6 * Math.max(.7, scale);
        ctx.beginPath(); ctx.ellipse(cx, cy, rx, ry, rot, 0, TAU); ctx.stroke();
        ctx.strokeStyle = rgba(idx % 3 === 0 ? white : gold, r.alpha);
        ctx.lineWidth = r.width * Math.max(.78, scale);
        ctx.beginPath(); ctx.ellipse(cx, cy, rx, ry, rot, 0, TAU); ctx.stroke();
        if (q.arcs) {
          var start = r.phase + time * r.speed;
          ctx.strokeStyle = rgba([255, 238, 198], Math.min(.48, r.alpha * 2.1));
          ctx.lineWidth = Math.max(.72, r.width * 1.2 * Math.max(.7, scale));
          ctx.beginPath(); ctx.ellipse(cx, cy, rx, ry, rot, start, start + r.arcLen); ctx.stroke();
          ctx.strokeStyle = rgba([255, 248, 229], Math.min(.46, r.alpha * 1.7));
          ctx.beginPath(); ctx.ellipse(cx, cy, rx, ry, rot, start + .10, start + .10 + r.arcLen * .42); ctx.stroke();
        }
      });

      beads.forEach(function (b, i) {
        var r = rings[b.ring], rot = r.rot + Math.sin(time * r.precSpeed + r.phase) * r.precession;
        var ang = b.angle + time * b.speed;
        var lx = Math.cos(ang) * r.rx * scale, ly = Math.sin(ang) * r.ry * scale;
        var x = cx + lx * Math.cos(rot) - ly * Math.sin(rot);
        var y = cy + lx * Math.sin(rot) + ly * Math.cos(rot);
        var rr = (1.1 + (i % 3) * .5) * scale;
        drawSprite(ctx, SPRITES.warm, x, y, rr * 7, .62);
        ctx.fillStyle = 'rgba(255,250,235,' + (.6 + (i % 4) * .07) + ')';
        ctx.beginPath(); ctx.arc(x, y, Math.max(.8, rr), 0, TAU); ctx.fill();
      });
      ctx.restore();
    }

    function drawCore(ctx, x, y, scale, time, opacity, flare) {
      opacity = opacity == null ? 1 : opacity;
      flare = flare || 0;
      if (opacity <= .002) return;
      var breath = .5 + .5 * Math.sin(time * .74 + .2);
      var sc = scale * (1 + .012 * breath + .035 * flare);
      var half = CORE_SPRITE.size / 2 * sc;
      ctx.save();
      ctx.globalCompositeOperation = 'lighter';
      drawSprite(ctx, SPRITES.warm, x, y, 170 * sc, .05 + .05 * breath + .10 * flare);
      ctx.globalAlpha = clamp(opacity * (.86 + .14 * breath + .18 * flare), 0, 1);
      ctx.drawImage(CORE_SPRITE.canvas, x - half, y - half, half * 2, half * 2);
      ctx.restore();
    }

    function drawBeam(ctx, x1, y1, x2, y2, bend, strength, time, seed, opts) {
      opts = opts || {};
      strength = strength == null ? 1 : strength;
      if (strength <= .005) return;
      var q = QUALITY[opts.quality || 'high'];
      var reduced = !!opts.reduced;
      var dx = x2 - x1, dy = y2 - y1, len = Math.hypot(dx, dy) || 1;
      var nx = -dy / len, ny = dx / len;
      var mx = (x1 + x2) / 2 + nx * bend, my = (y1 + y2) / 2 + ny * bend;
      ctx.save();
      ctx.globalCompositeOperation = 'lighter';
      ctx.lineCap = 'round';
      var grad = ctx.createLinearGradient(x1, y1, x2, y2);
      grad.addColorStop(0, 'rgba(255,250,232,' + (.94 * strength) + ')');
      grad.addColorStop(.13, 'rgba(255,237,194,' + (.72 * strength) + ')');
      grad.addColorStop(.56, 'rgba(255,220,159,' + (.38 * strength) + ')');
      grad.addColorStop(.92, 'rgba(255,213,142,' + (.30 * strength) + ')');
      grad.addColorStop(1, 'rgba(255,213,142,0)');
      ctx.beginPath(); ctx.moveTo(x1, y1); ctx.quadraticCurveTo(mx, my, x2, y2);
      ctx.strokeStyle = 'rgba(255,213,140,' + (.055 * strength) + ')';
      ctx.lineWidth = 9; ctx.shadowColor = 'rgba(255,212,139,.28)'; ctx.shadowBlur = q.shadow ? 18 : 0; ctx.stroke();
      ctx.strokeStyle = 'rgba(255,233,189,' + (.24 * strength) + ')';
      ctx.lineWidth = 2.5; ctx.shadowBlur = q.shadow ? 9 : 0; ctx.stroke();
      ctx.strokeStyle = grad; ctx.lineWidth = .78; ctx.shadowBlur = 0; ctx.stroke();
      /* 光子：沿连梁从核向星团流动；减少动效时只留静态弧，不再跑光点。 */
      if (!reduced) {
        var speed = .105 + (seed % 7) * .008;
        var photons = q.pulses ? 4 : 2;
        for (var i = 0; i < photons; i++) {
          var t = ((time * speed + i / photons + (seed % 11) * .071) % 1 + 1) % 1;
          if (t <= .02 || t >= .98) continue;
          var p = quadPoint(x1, y1, mx, my, x2, y2, t);
          var fade = Math.sin(Math.PI * t) * (.35 + .45 * strength);
          drawSprite(ctx, SPRITES.warm, p[0], p[1], (2.2 + (i % 2) * 1.1) * (1 + t * 1.8), .65 * fade);
          ctx.fillStyle = 'rgba(255,248,229,' + (.45 + .40 * fade) + ')';
          ctx.beginPath(); ctx.arc(p[0], p[1], 1 + (i % 2) * .35, 0, TAU); ctx.fill();
        }
      }
      ctx.restore();
    }

    function drawMotes(ctx, cluster, x, y, radius, time, opts) {
      opts = opts || {};
      var model = models[cluster.id];
      if (!model) return;
      var q = QUALITY[opts.quality || 'high'];
      var climate = model.climate;
      var count = Math.round((opts.count == null ? q.clusterMotes : opts.count) * climate.moteScale);
      var alpha = opts.alpha == null ? 1 : opts.alpha;
      var attract = opts.attract || 0;
      var yScale = opts.yScale == null ? .74 : opts.yScale;
      if (count <= 0 || alpha <= .002) return;
      ctx.save();
      ctx.globalCompositeOperation = 'lighter';
      for (var i = 0; i < Math.min(model.motes.length, count); i++) {
        var m = model.motes[i];
        var a = m.angle + time * m.speed * climate.motion;
        var breath = .5 + .5 * Math.sin(time * m.breathSpeed + m.phase);
        var rr = radius * m.radius * (.85 + .20 * breath);
        rr *= (1 - .27 * attract);
        var px = x + Math.cos(a) * rr;
        var py = y + Math.sin(a) * rr * yScale;
        var sz = Math.max(.24, m.size * (opts.sizeScale || 1));
        ctx.globalAlpha = clamp(alpha * (0.45 + .55 * breath) * (1 + attrBoost(attract)), 0, 1);
        ctx.fillStyle = m.style;
        if (m.size > .82) drawSprite(ctx, m.warm ? SPRITES.gold : SPRITES.white, px, py, sz * 5, .34);
        ctx.fillRect(px - sz * .5, py - sz * .5, sz, sz);
      }
      ctx.restore();
      function attrBoost(v) { return v * .6; }
    }

    function drawCluster(ctx, cluster, state, time, opts) {
      opts = opts || {};
      var model = models[cluster.id];
      if (!model || state.opacity <= .002) return;
      var climate = model.climate;
      var q = QUALITY[opts.quality || 'high'];
      var opacity = state.opacity;
      var scale = Math.max(.05, state.scale);
      var x = state.x, y = state.y;
      var highlight = opts.highlight == null ? (state.highlight || 0) : Math.max(opts.highlight, state.highlight || 0);
      var hover = opts.hover || 0;
      var threshold = opts.quality === 'low' ? .56 : opts.quality === 'mid' ? .40 : .32;
      var detail = smoothstep(threshold - .065, threshold + .10, scale) * (opts.detail == null ? 1 : opts.detail);
      var emphasis = 1 + highlight * .85 + hover * .55;
      var g = cluster.graph;
      var phase = model.phase;
      var breath = .5 + .5 * Math.sin(time * .58 + phase);
      var edgeColor = climate.edge;
      var warm = climate.node, gold = climate.root;
      var nodeSprite = (climate.node[2] > climate.node[0]) ? SPRITES.cool : SPRITES.white;
      var rootSprite = (climate.root[2] > climate.root[0]) ? SPRITES.cool : SPRITES.warm;
      ctx.save();
      ctx.globalCompositeOperation = 'lighter';
      ctx.lineCap = 'round'; ctx.lineJoin = 'round';

      /* 星团光晕：按星团权重和选中/悬停增强 */
      var halo = (.07 + .105 * model.weight) * climate.haloAlpha * (0.83 + .17 * breath) * emphasis;
      radialGradient(ctx, x, y, (126 + 68 * highlight + 40 * hover) * scale * climate.haloScale, [
        [0, rgba(climate.halo, halo * .72 * opacity)],
        [.34, rgba(climate.halo, halo * .38 * opacity)],
        [.7, rgba(climate.halo, halo * .09 * opacity)],
        [1, rgba(climate.halo, 0)]
      ]);

      if (detail > .01) {
        /* 细白星座连线：一次成 path，避免几十次 stroke */
        var edgeAlpha = (highlight > .45 ? .62 : .44) * opacity * detail * (0.86 + .14 * breath);
        if (edgeAlpha > .003) {
          ctx.strokeStyle = rgba(edgeColor, edgeAlpha);
          ctx.lineWidth = (opts.edgeWidth || .64) * Math.max(.72, Math.min(1.25, scale));
          ctx.shadowColor = 'rgba(255,239,204,.28)';
          ctx.shadowBlur = q.shadow ? 2.6 : 0;
          ctx.beginPath();
          g.edges.forEach(function (e) {
            var a = g.nodes[e[0]], b = g.nodes[e[1]];
            ctx.moveTo(x + a[0] * scale, y + a[1] * scale);
            ctx.lineTo(x + b[0] * scale, y + b[1] * scale);
          });
          ctx.stroke();
          ctx.shadowBlur = 0;
        }

        /* 微弱流光沿每条关系缓慢游走：像关系在呼吸 */
        if (q.pulses && detail > .16 && opacity > .12) {
          ctx.strokeStyle = rgba([255, 246, 226], .48 * opacity * detail);
          ctx.lineWidth = (opts.edgeWidth || .64) * 1.45 * Math.max(.75, Math.min(1.2, scale));
          ctx.lineCap = 'round';
          ctx.beginPath();
          g.edges.forEach(function (e, i) {
            var a = g.nodes[e[0]], b = g.nodes[e[1]];
            var t = ((time * model.edgeSpeeds[i] * climate.motion + model.edgePhases[i]) % 1 + 1) % 1;
            var span = .11;
            var t2 = Math.min(1, t + span);
            ctx.moveTo(x + lerp(a[0], b[0], t) * scale, y + lerp(a[1], b[1], t) * scale);
            ctx.lineTo(x + lerp(a[0], b[0], t2) * scale, y + lerp(a[1], b[1], t2) * scale);
          });
          ctx.stroke();
        }

        /* 星座节点：节点光晕按度数（权重）放大；根节点更亮 */
        g.nodes.forEach(function (n, i) {
          var isRoot = i === g.root;
          var src = isRoot ? gold : (i % 7 === 0 ? gold : warm);
          var w = model.weights[i] || 0;
          var rr = (isRoot ? 2.15 : 1.10 + ((i * 7) % 4) * .22) * Math.max(.72, Math.min(1.25, scale)) * (0.86 + .34 * w);
          var tw = .86 + .14 * Math.sin(time * .8 + i * 1.1 + phase);
          var a = (isRoot ? .95 : .74 + ((i * 3) % 3) * .06) * opacity * detail * tw;
          var px = x + n[0] * scale, py = y + n[1] * scale;
          drawSprite(ctx, isRoot ? rootSprite : nodeSprite, px, py, rr * (5.2 + 2.0 * w) * climate.haloScale, (.26 + .28 * w + highlight * .16) * climate.haloAlpha * opacity * detail);
          ctx.fillStyle = rgba(src, a);
          ctx.beginPath(); ctx.arc(px, py, Math.max(.65, rr), 0, TAU); ctx.fill();
          if (isRoot) {
            ctx.fillStyle = rgba(climate.halo, .78 * opacity * detail);
            ctx.beginPath(); ctx.arc(px, py, Math.max(.5, rr * .42), 0, TAU); ctx.fill();
          }
        });

        /* 星团自己的尘场：不同星团密度、色温和运动速度不同 */
        if (model.field.length && detail > .20 && opacity > .10) {
          ctx.save();
          ctx.globalCompositeOperation = 'lighter';
          for (var fi = 0; fi < model.field.length; fi++) {
            var fp = model.field[fi];
            var fa = fp.angle + time * fp.speed * climate.motion;
            var fr = (78 + 70 * fp.r) * scale * climate.spread;
            var fx = x + Math.cos(fa) * fr;
            var fy = y + Math.sin(fa) * fr * .66;
            var fsz = Math.max(.28, fp.size * Math.max(.65, Math.min(1.7, scale)));
            ctx.globalAlpha = clamp(opacity * detail * (.28 + .30 * (.5 + .5 * Math.sin(time * .8 + fp.phase))), 0, 1);
            ctx.fillStyle = fp.style;
            if (fsz > .70) drawSprite(ctx, fp.warm ? SPRITES.gold : SPRITES.cool, fx, fy, fsz * 5.2, .26);
            ctx.fillRect(fx - fsz * .5, fy - fsz * .5, fsz, fsz);
          }
          ctx.restore();
        }
      } else {
        /* 远景：只留星团凝聚点 */
        var root = g.nodes[g.root];
        var rx = x + root[0] * scale, ry = y + root[1] * scale;
        drawSprite(ctx, rootSprite, rx, ry, 34 * Math.max(.7, scale) * climate.haloScale, .45 * opacity);
        ctx.fillStyle = rgba(climate.node, .85 * opacity);
        ctx.beginPath(); ctx.arc(rx, ry, Math.max(.8, 2.2 * scale), 0, TAU); ctx.fill();
      }

      if (detail > .06) {
        drawMotes(ctx, cluster, x, y, (108 * scale + 8), time, {
          quality: opts.quality, count: q.clusterMotes, alpha: opacity * (0.65 + .35 * detail),
          attract: hover, yScale: .74, sizeScale: Math.max(.6, Math.min(1.3, scale))
        });
      }
      ctx.restore();
    }

    function drawMiniCluster(ctx, cluster, time, w, h, opts) {
      opts = opts || {};
      var model = models[cluster.id];
      if (!model) return;
      var q = QUALITY[opts.quality || 'high'];
      var fit = fitGraph(cluster, w, h, 13, 7);
      var s = fit.s, ox = fit.ox, oy = fit.oy, g = cluster.graph;
      var breathe = .88 + .12 * Math.sin(time * .6 + model.phase);
      var glow = opts.glow || 0;
      ctx.save();
      ctx.globalCompositeOperation = 'lighter';
      ctx.lineCap = 'round'; ctx.lineJoin = 'round';
      ctx.strokeStyle = 'rgba(255,245,228,' + ((.47 + .12 * glow) * breathe) + ')';
      ctx.lineWidth = .8;
      ctx.beginPath();
      g.edges.forEach(function (e) {
        var a = g.nodes[e[0]], b = g.nodes[e[1]];
        ctx.moveTo(ox + a[0] * s, oy + a[1] * s); ctx.lineTo(ox + b[0] * s, oy + b[1] * s);
      });
      ctx.stroke();
      if (q.miniPulses) {
        ctx.strokeStyle = 'rgba(255,244,218,.62)';
        ctx.lineWidth = 1.25;
        ctx.beginPath();
        g.edges.forEach(function (e, i) {
          var a = g.nodes[e[0]], b = g.nodes[e[1]];
          var t = ((time * model.edgeSpeeds[i] + model.edgePhases[i]) % 1 + 1) % 1;
          var t2 = Math.min(1, t + .12);
          ctx.moveTo(ox + lerp(a[0], b[0], t) * s, oy + lerp(a[1], b[1], t) * s);
          ctx.lineTo(ox + lerp(a[0], b[0], t2) * s, oy + lerp(a[1], b[1], t2) * s);
        });
        ctx.stroke();
      }
      g.nodes.forEach(function (n, i) {
        var root = i === g.root;
        var rr = root ? 1.85 : 1.0 + ((i * 7) % 4) * .18;
        var a = (root ? .98 : .82) * (.85 + .15 * Math.sin(time * .8 + i * 1.1));
        if (root) drawSprite(ctx, SPRITES.warm, ox + n[0] * s, oy + n[1] * s, 8 + glow * 6, .42);
        ctx.fillStyle = root ? 'rgba(255,235,194,' + a + ')' : 'rgba(255,249,235,' + a + ')';
        ctx.beginPath(); ctx.arc(ox + n[0] * s, oy + n[1] * s, rr, 0, TAU); ctx.fill();
      });
      ctx.restore();
    }

    function drawFan(ctx, anchor, targets, opts) {
      opts = opts || {};
      var alpha = opts.alpha == null ? 1 : opts.alpha;
      if (alpha <= .002 || !targets || !targets.length) return;
      var q = QUALITY[opts.quality || 'high'];
      var reduced = !!opts.reduced;
      var seed = opts.seed || 0;
      var time = opts.time || 0;
      var bends = opts.bends || [];
      var ax = anchor.x, ay = anchor.y;
      ctx.save();
      ctx.globalCompositeOperation = 'lighter';
      ctx.lineCap = 'round';
      drawSprite(ctx, SPRITES.warm, ax, ay, 48, .34 * alpha);
      radialGradient(ctx, ax, ay, 32, [
        [0, 'rgba(255,243,214,' + (.24 * alpha) + ')'],
        [.35, 'rgba(255,222,163,' + (.10 * alpha) + ')'],
        [1, 'rgba(255,222,163,0)']
      ]);
      for (var i = 0; i < targets.length; i++) {
        var t = targets[i], tx = t.x, ty = t.y;
        var bend = bends[i] || 0;
        var p0 = [ax, ay], p1 = [ax + 64, ay + (ty - ay) * .12 + bend], p2 = [tx - 130, ty], p3 = [tx, ty];
        var grad = ctx.createLinearGradient(ax, ay, tx, ty);
        grad.addColorStop(0, 'rgba(255,243,211,.78)');
        grad.addColorStop(.24, 'rgba(255,227,171,.54)');
        grad.addColorStop(.78, 'rgba(255,235,202,.26)');
        grad.addColorStop(1, 'rgba(255,244,220,.32)');
        ctx.globalAlpha = clamp(alpha * (reduced ? .84 : (.80 + .20 * Math.sin(time * .62 + i * .7 + seed))), 0, 1);
        ctx.beginPath(); ctx.moveTo(p0[0], p0[1]); ctx.bezierCurveTo(p1[0], p1[1], p2[0], p2[1], p3[0], p3[1]);
        ctx.strokeStyle = 'rgba(255,216,150,.07)';
        ctx.lineWidth = 7.2; ctx.shadowColor = 'rgba(255,214,146,.20)';
        ctx.shadowBlur = q.shadow ? 14 : 0; ctx.stroke();
        ctx.shadowBlur = 0;
        ctx.strokeStyle = 'rgba(255,230,185,.10)'; ctx.lineWidth = 2.4; ctx.stroke();
        ctx.strokeStyle = grad; ctx.lineWidth = .72; ctx.stroke();
        /* 沿光丝游走的微光；减少动效时保留静态光丝，不跑微光。 */
        if (!reduced) {
          var mt = ((time * .095 + i * .113 + seed * .017) % 1 + 1) % 1;
          var mp = cubicPoint(p0, p1, p2, p3, mt);
          drawSprite(ctx, SPRITES.warm, mp[0], mp[1], 6.6, .55);
          ctx.fillStyle = 'rgba(255,249,233,.78)';
          ctx.beginPath(); ctx.arc(mp[0], mp[1], 1.0, 0, TAU); ctx.fill();
        }
        drawSprite(ctx, SPRITES.gold, tx, ty, 7, .20);
      }
      ctx.restore();
    }

    function drawDustAround(ctx, cluster, x, y, radius, time, opts) {
      opts = opts || {};
      var q = QUALITY[opts.quality || 'high'];
      var count = opts.count == null ? q.cardMotes : opts.count;
      if (count <= 0) return;
      drawMotes(ctx, cluster, x, y, radius, time, {
        quality: opts.quality, count: count, alpha: opts.alpha == null ? 1 : opts.alpha,
        attract: opts.attract || 0, yScale: opts.yScale == null ? .68 : opts.yScale,
        sizeScale: opts.sizeScale == null ? .85 : opts.sizeScale
      });
    }

    return {
      drawBackground: drawBackground,
      drawOrbit: drawOrbit,
      drawCore: drawCore,
      drawBeam: drawBeam,
      drawCluster: drawCluster,
      drawMiniCluster: drawMiniCluster,
      drawFan: drawFan,
      drawMotes: drawMotes,
      drawDustAround: drawDustAround,
      miniRoot: miniRoot,
      fitGraph: fitGraph,
      quality: QUALITY,
      modelFor: function (id) { return models[id]; }
    };
  }

  window.KHMotion = {
    TAU: TAU, clamp: clamp, lerp: lerp, smoothstep: smoothstep,
    rng: rng, rgba: rgba, quadPoint: quadPoint, cubicPoint: cubicPoint,
    createScene: createScene
  };
})();
