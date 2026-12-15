/* 知识中枢 · 参考视频同构版 · Canvas 2D 场景工具
 * 画：星点背景、中央轨道核（盘 + 多层椭圆 + 粒尘）、金色连梁、星座星团、光核星芒。
 * 这是静态设计稿专用的绘制工具，不是运行时代码。
 */
(function () {
  'use strict';
  var TAU = Math.PI * 2;
  function rng(seed) {
    var s = seed >>> 0;
    return function () { s = (s * 1664525 + 1013904223) >>> 0; return s / 4294967296; };
  }
  function rgba(c, a) { return 'rgba(' + c[0] + ',' + c[1] + ',' + c[2] + ',' + a + ')'; }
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
  function quadPoint(x1, y1, cx, cy, x2, y2, t) {
    var u = 1 - t;
    return [u * u * x1 + 2 * u * t * cx + t * t * x2, u * u * y1 + 2 * u * t * cy + t * t * y2];
  }

  function drawStars(ctx, W, H, opts) {
    opts = opts || {};
    var count = opts.count || 520;
    var rand = rng(opts.seed || 20261215);
    ctx.save();
    ctx.globalCompositeOperation = 'source-over';
    ctx.fillStyle = opts.background || '#020202';
    ctx.fillRect(0, 0, W, H);
    ctx.globalCompositeOperation = 'lighter';
    for (var i = 0; i < count; i++) {
      var x = rand() * W, y = rand() * H;
      var t = rand();
      var r = t < .92 ? .25 + rand() * .55 : .7 + rand() * 1.05;
      var a = (.035 + rand() * .24) * (opts.starAlpha == null ? 1 : opts.starAlpha);
      var warm = rand() < .22;
      ctx.fillStyle = warm ? 'rgba(255,226,170,' + a + ')' : 'rgba(248,244,235,' + a + ')';
      ctx.beginPath(); ctx.arc(x, y, r, 0, TAU); ctx.fill();
    }
    /* 极少量带柔光的大星，保持“黑太空中只有几颗亮星”的感觉 */
    for (var j = 0; j < 18; j++) {
      var sx = rand() * W, sy = rand() * H;
      var sr = 1.1 + rand() * 1.7;
      radialGradient(ctx, sx, sy, sr * 7, [[0, 'rgba(255,242,213,.10)'], [.35, 'rgba(255,230,180,.035)'], [1, 'rgba(255,230,180,0)']]);
      ctx.fillStyle = 'rgba(255,249,232,' + (.22 + rand() * .3) + ')';
      ctx.beginPath(); ctx.arc(sx, sy, sr, 0, TAU); ctx.fill();
    }
    ctx.restore();
  }

  /* 中央发光核的盘面：椭圆粒子云 + 多条斜交轨道线 + 亮珠 */
  function drawOrbBase(ctx, cx, cy, scale, opts) {
    opts = opts || {};
    var rand = rng(opts.seed || 424242);
    var rot = -.12;
    var rx = 336 * scale, ry = 98 * scale;
    ctx.save();
    ctx.globalCompositeOperation = 'lighter';

    /* 大范围暖光与尘埃盘 */
    radialGradient(ctx, cx, cy, 292 * scale, [
      [0, 'rgba(255,225,162,.085)'], [.18, 'rgba(255,218,150,.042)'], [.45, 'rgba(255,209,135,.016)'], [1, 'rgba(255,209,135,0)']
    ]);
    ellipseGlow(ctx, cx, cy, rx * 1.10, ry * 1.28, rot, [255, 211, 142], .085);
    ellipseGlow(ctx, cx, cy, rx * .72, ry * .72, rot, [255, 238, 205], .11);

    /* 盘面粒子：中心略稀、外圈略密，形成“轨道尘埃盘” */
    var disc = 1700;
    for (var i = 0; i < disc; i++) {
      var ang = rand() * TAU;
      var rr = .05 + Math.pow(rand(), .63) * .98;
      if (rand() < .22) rr = .55 + Math.pow(rand(), .62) * .52;
      var x0 = Math.cos(ang) * rr * rx, y0 = Math.sin(ang) * rr * ry;
      var x = cx + x0 * Math.cos(rot) - y0 * Math.sin(rot);
      var y = cy + x0 * Math.sin(rot) + y0 * Math.cos(rot);
      var gold = rand() < .58;
      var a = .075 + Math.pow(rand(), 1.5) * .46;
      var s = .28 + Math.pow(rand(), 1.5) * 1.15;
      if (rand() < .018) { s += .75; a += .16; }
      ctx.fillStyle = gold ? rgba([255, 214, 146], a) : rgba([255, 246, 224], a * .9);
      ctx.beginPath(); ctx.arc(x, y, s, 0, TAU); ctx.fill();
    }
    /* 盘外更淡的尘 */
    for (var d = 0; d < 420; d++) {
      var aj = rand() * TAU;
      var rj = .8 + rand() * .72;
      var xj = Math.cos(aj) * rj * rx, yj = Math.sin(aj) * rj * ry * .95;
      ctx.fillStyle = rgba([255, 225, 171], .025 + rand() * .12);
      ctx.beginPath(); ctx.arc(cx + xj * Math.cos(rot) - yj * Math.sin(rot), cy + xj * Math.sin(rot) + yj * Math.cos(rot), .25 + rand() * .75, 0, TAU); ctx.fill();
    }

    /* 斜交轨道线：像参考视频里的陀螺 / 轨道盘，不是一圈圈完美同心椭圆 */
    var rings = [
      { rx: 350, ry: 102, rot: -.12, a: .13, w: .62 },
      { rx: 310, ry: 89, rot: -.11, a: .18, w: .58 },
      { rx: 272, ry: 77, rot: -.10, a: .18, w: .55 },
      { rx: 228, ry: 65, rot: -.09, a: .17, w: .55 },
      { rx: 186, ry: 53, rot: -.075, a: .19, w: .52 },
      { rx: 144, ry: 42, rot: -.06, a: .16, w: .50 },
      { rx: 252, ry: 112, rot: .24, a: .085, w: .52 },
      { rx: 332, ry: 132, rot: .13, a: .065, w: .52 },
      { rx: 152, ry: 74, rot: .19, a: .07, w: .50 }
    ];
    rings.forEach(function (r, idx) {
      ctx.strokeStyle = rgba(idx % 3 === 0 ? [255, 240, 206] : [255, 221, 160], r.a);
      ctx.lineWidth = r.w * Math.max(.8, scale);
      ctx.shadowColor = 'rgba(255,215,145,.25)';
      ctx.shadowBlur = 4 * scale;
      ctx.beginPath();
      ctx.ellipse(cx, cy, r.rx * scale, r.ry * scale, r.rot, 0, TAU);
      ctx.stroke();
    });
    ctx.shadowBlur = 0;

    /* 轨道上的亮珠 */
    var beads = [
      [.72, .9], [.88, .78], [.64, .5], [.78, .2], [.56, .64], [.92, .22], [.7, .36], [.82, .56], [.6, .86], [.9, .5]
    ];
    beads.forEach(function (b, i) {
      var ring = rings[i % 5];
      var ang = b[0] * TAU;
      var x0 = Math.cos(ang) * ring.rx * scale, y0 = Math.sin(ang) * ring.ry * scale;
      var x = cx + x0 * Math.cos(ring.rot) - y0 * Math.sin(ring.rot);
      var y = cy + x0 * Math.sin(ring.rot) + y0 * Math.cos(ring.rot);
      var rr = (1.1 + (i % 3) * .5) * scale;
      radialGradient(ctx, x, y, rr * 7, [[0, 'rgba(255,247,222,.50)'], [.25, 'rgba(255,222,160,.18)'], [1, 'rgba(255,222,160,0)']]);
      ctx.fillStyle = 'rgba(255,250,235,' + (.6 + (i % 4) * .07) + ')';
      ctx.beginPath(); ctx.arc(x, y, rr, 0, TAU); ctx.fill();
    });
    ctx.restore();
  }

  /* 真实发光核与星芒：最亮处留在这里，最后画，不被盘面遮住 */
  function drawOrbCore(ctx, cx, cy, scale) {
    ctx.save();
    ctx.globalCompositeOperation = 'lighter';
    radialGradient(ctx, cx, cy, 160 * scale, [
      [0, 'rgba(255,246,219,.30)'], [.14, 'rgba(255,230,177,.16)'], [.42, 'rgba(255,216,148,.055)'], [1, 'rgba(255,216,148,0)']
    ]);
    radialGradient(ctx, cx, cy, 66 * scale, [
      [0, 'rgba(255,255,247,.80)'], [.19, 'rgba(255,248,224,.46)'], [.52, 'rgba(255,226,164,.14)'], [1, 'rgba(255,226,164,0)']
    ]);

    /* 主星芒：长、细、亮，方向略带不规则 */
    var rays = [
      [-1.57, 178, .93, .62], [-1.38, 118, .52, .52], [-1.79, 140, .56, .52], [-.82, 78, .28, .48], [-2.28, 92, .32, .48],
      [0, 142, .44, .58], [Math.PI, 142, .44, .58], [-.18, 66, .20, .45], [-2.94, 70, .21, .45],
      [-1.22, 58, .17, .42], [-1.94, 60, .18, .42], [.72, 50, .16, .40], [2.40, 52, .17, .40]
    ];
    rays.forEach(function (r, idx) {
      var ang = r[0], len = r[1] * scale, width = r[2], alpha = r[3];
      var x2 = cx + Math.cos(ang) * len, y2 = cy + Math.sin(ang) * len;
      var g = ctx.createLinearGradient(cx, cy, x2, y2);
      g.addColorStop(0, 'rgba(255,255,247,' + alpha + ')');
      g.addColorStop(.18, 'rgba(255,240,206,' + alpha * .58 + ')');
      g.addColorStop(.60, 'rgba(255,226,174,' + alpha * .20 + ')');
      g.addColorStop(1, 'rgba(255,226,174,0)');
      ctx.strokeStyle = g;
      ctx.lineWidth = width;
      ctx.shadowColor = 'rgba(255,218,154,.55)';
      ctx.shadowBlur = idx < 6 ? 12 : 4;
      ctx.beginPath(); ctx.moveTo(cx, cy); ctx.lineTo(x2, y2); ctx.stroke();
    });
    ctx.shadowBlur = 0;

    /* 近核的小亮点与白热核 */
    var rand = rng(991);
    for (var i = 0; i < 24; i++) {
      var a = rand() * TAU, r = (8 + rand() * 48) * scale;
      ctx.fillStyle = 'rgba(255,247,225,' + (.10 + rand() * .30) + ')';
      ctx.beginPath(); ctx.arc(cx + Math.cos(a) * r, cy + Math.sin(a) * r * .54, (.35 + rand() * .9) * scale, 0, TAU); ctx.fill();
    }
    ctx.fillStyle = 'rgba(255,255,248,.98)';
    ctx.shadowColor = 'rgba(255,238,198,.9)';
    ctx.shadowBlur = 22 * scale;
    ctx.beginPath(); ctx.arc(cx, cy, 3.5 * scale, 0, TAU); ctx.fill();
    ctx.shadowBlur = 0;
    ctx.fillStyle = 'rgba(255,244,214,.72)';
    ctx.beginPath(); ctx.arc(cx, cy, 7.2 * scale, 0, TAU); ctx.fill();
    ctx.fillStyle = 'rgba(255,255,250,.98)';
    ctx.beginPath(); ctx.arc(cx, cy, 3.2 * scale, 0, TAU); ctx.fill();
    ctx.restore();
  }

  /* 从核到星团根节点的金色连梁 */
  function drawBeam(ctx, cx, cy, tx, ty, bend, strength, seed) {
    strength = strength == null ? 1 : strength;
    var dx = tx - cx, dy = ty - cy, len = Math.hypot(dx, dy) || 1;
    var nx = -dy / len, ny = dx / len;
    var mx = (cx + tx) / 2 + nx * bend, my = (cy + ty) / 2 + ny * bend;
    ctx.save();
    ctx.globalCompositeOperation = 'lighter';
    ctx.lineCap = 'round';
    var grad = ctx.createLinearGradient(cx, cy, tx, ty);
    grad.addColorStop(0, 'rgba(255,250,232,' + (.94 * strength) + ')');
    grad.addColorStop(.13, 'rgba(255,237,194,' + (.72 * strength) + ')');
    grad.addColorStop(.56, 'rgba(255,220,159,' + (.38 * strength) + ')');
    grad.addColorStop(.92, 'rgba(255,213,142,' + (.30 * strength) + ')');
    grad.addColorStop(1, 'rgba(255,213,142,0)');
    ctx.beginPath(); ctx.moveTo(cx, cy); ctx.quadraticCurveTo(mx, my, tx, ty);
    ctx.strokeStyle = 'rgba(255,213,140,' + (.055 * strength) + ')'; ctx.lineWidth = 9; ctx.shadowColor = 'rgba(255,212,139,.28)'; ctx.shadowBlur = 18; ctx.stroke();
    ctx.strokeStyle = 'rgba(255,233,189,' + (.24 * strength) + ')'; ctx.lineWidth = 2.5; ctx.shadowBlur = 9; ctx.stroke();
    ctx.strokeStyle = grad; ctx.lineWidth = .78; ctx.shadowBlur = 0; ctx.stroke();
    /* 沿梁的光子 */
    var rand = rng(seed || 11);
    for (var i = 0; i < 3; i++) {
      var t = .19 + i * .17 + rand() * .06;
      var p = quadPoint(cx, cy, mx, my, tx, ty, t);
      var rr = (1.1 + rand() * .8) * Math.max(.7, Math.min(1.25, strength + .1));
      radialGradient(ctx, p[0], p[1], rr * 6, [[0, 'rgba(255,246,221,.34)'], [.35, 'rgba(255,219,152,.10)'], [1, 'rgba(255,219,152,0)']]);
      ctx.fillStyle = 'rgba(255,247,228,' + (.30 + rand() * .28) + ')';
      ctx.beginPath(); ctx.arc(p[0], p[1], rr, 0, TAU); ctx.fill();
    }
    ctx.restore();
  }

  /* 星座星团：边是细白线，节点是小暖白星；root 是连梁落点 */
  function drawCluster(ctx, cluster, x, y, scale, opts) {
    opts = opts || {};
    var alpha = opts.opacity == null ? 1 : opts.opacity;
    var highlight = !!opts.highlight;
    var g = cluster.graph;
    var edgeColor = highlight ? [255, 239, 204] : [249, 244, 231];
    var nodeWarm = [255, 246, 221], nodeGold = [255, 222, 163];

    ctx.save();
    ctx.globalCompositeOperation = 'lighter';
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';

    if (highlight) {
      radialGradient(ctx, x, y, 174 * scale, [
        [0, 'rgba(255,222,161,.10)'], [.33, 'rgba(255,215,145,.055)'], [.7, 'rgba(255,215,145,.012)'], [1, 'rgba(255,215,145,0)']
      ]);
    }

    ctx.strokeStyle = rgba(edgeColor, (highlight ? .62 : .44) * alpha);
    ctx.lineWidth = (opts.edgeWidth || .64) * Math.max(.72, scale);
    ctx.shadowColor = 'rgba(255,239,204,.28)';
    ctx.shadowBlur = 2.6;
    g.edges.forEach(function (e) {
      var a = g.nodes[e[0]], b = g.nodes[e[1]];
      ctx.beginPath();
      ctx.moveTo(x + a[0] * scale, y + a[1] * scale);
      ctx.lineTo(x + b[0] * scale, y + b[1] * scale);
      ctx.stroke();
    });
    ctx.shadowBlur = 0;

    g.nodes.forEach(function (n, i) {
      var isRoot = i === g.root;
      var src = isRoot ? nodeGold : (i % 7 === 0 ? nodeGold : nodeWarm);
      var rr = (isRoot ? 2.15 : 1.10 + ((i * 7) % 4) * .22) * Math.max(.72, scale);
      var a = (isRoot ? .95 : .74 + ((i * 3) % 3) * .06) * alpha;
      if (highlight) a = Math.min(1, a + .06);
      var px = x + n[0] * scale, py = y + n[1] * scale;
      radialGradient(ctx, px, py, rr * 6.2, [
        [0, rgba(src, .20 * alpha)], [.36, rgba(src, .075 * alpha)], [1, rgba(src, 0)]
      ]);
      ctx.fillStyle = rgba(src, a);
      ctx.beginPath(); ctx.arc(px, py, Math.max(.75, rr), 0, TAU); ctx.fill();
      if (isRoot) {
        ctx.fillStyle = rgba([255, 246, 227], .78 * alpha);
        ctx.beginPath(); ctx.arc(px, py, Math.max(.55, rr * .42), 0, TAU); ctx.fill();
      }
    });

    /* 星座周围少许尘点，保持“星团”而不是纯粹 chart */
    var rand = rng((cluster.id || 'x').split('').reduce(function (s, ch) { return s + ch.charCodeAt(0); }, 17));
    for (var d = 0; d < 28; d++) {
      var ang = rand() * TAU, r = (34 + rand() * 88) * scale;
      ctx.fillStyle = rgba([255, 239, 210], (.08 + rand() * .23) * alpha);
      ctx.beginPath(); ctx.arc(x + Math.cos(ang) * r, y + Math.sin(ang) * r * .75, (.28 + rand() * .65) * Math.max(.75, scale), 0, TAU); ctx.fill();
    }
    ctx.restore();
  }

  window.KHScene = {
    TAU: TAU, rng: rng, rgba: rgba,
    drawStars: drawStars,
    drawOrbBase: drawOrbBase,
    drawOrbCore: drawOrbCore,
    drawBeam: drawBeam,
    drawCluster: drawCluster,
    quadPoint: quadPoint
  };
})();
