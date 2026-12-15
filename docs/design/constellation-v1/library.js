/* 知识中枢 · 文库页（参考视频 27s：五个星团预览 + 指标条 + 文档卡 + 分析侧栏） */
(function () {
  'use strict';
  var W = 1440, H = 900;
  var canvas = document.getElementById('space');
  var dpr = Math.min(window.devicePixelRatio || 1, 2);
  canvas.width = W * dpr; canvas.height = H * dpr;
  var ctx = canvas.getContext('2d');
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  window.KHScene.drawStars(ctx, W, H, { count: 240, seed: 20261217, starAlpha: .58 });

  var root = document.getElementById('cluster-previews');
  root.innerHTML = window.KH_CLUSTERS.map(function (c, i) {
    return '<div class="cluster-preview' + (c.id === 'documents' ? ' active' : '') + '">' +
      '<canvas class="cp-graph" data-cluster="' + c.id + '" aria-hidden="true"></canvas>' +
      '<div class="cp-name">' + c.name + '<em>' + c.en + '</em></div>' +
      '<div class="cp-sub">' + c.subtitle + ' · <b>' + c.countText + '</b></div>' +
      '</div>';
  }).join('');

  function drawMini() {
    Array.prototype.forEach.call(document.querySelectorAll('.cp-graph'), function (cv) {
      var c = window.KH_BY_ID[cv.getAttribute('data-cluster')];
      var q = Math.min(window.devicePixelRatio || 1, 2);
      cv.width = 150 * q; cv.height = 62 * q;
      var g = cv.getContext('2d');
      g.setTransform(q, 0, 0, q, 0, 0);
      g.clearRect(0, 0, 150, 62);
      g.save();
      g.globalCompositeOperation = 'lighter';
      var nodes = c.graph.nodes, edges = c.graph.edges;
      var minX = 1e9, maxX = -1e9, minY = 1e9, maxY = -1e9;
      nodes.forEach(function (n) { minX = Math.min(minX, n[0]); maxX = Math.max(maxX, n[0]); minY = Math.min(minY, n[1]); maxY = Math.max(maxY, n[1]); });
      var sx = 124 / Math.max(1, maxX - minX), sy = 48 / Math.max(1, maxY - minY);
      var s = Math.min(sx, sy);
      var ox = 75 - (minX + maxX) / 2 * s, oy = 31 - (minY + maxY) / 2 * s;
      g.strokeStyle = 'rgba(255,245,228,.50)';
      g.lineWidth = .8; g.lineCap = 'round';
      g.shadowColor = 'rgba(255,239,210,.25)'; g.shadowBlur = 2;
      edges.forEach(function (e) {
        var a = nodes[e[0]], b = nodes[e[1]];
        g.beginPath(); g.moveTo(ox + a[0] * s, oy + a[1] * s); g.lineTo(ox + b[0] * s, oy + b[1] * s); g.stroke();
      });
      g.shadowBlur = 0;
      nodes.forEach(function (n, j) {
        var rootNode = j === c.graph.root;
        g.fillStyle = rootNode ? 'rgba(255,232,183,.95)' : 'rgba(255,248,232,.82)';
        g.beginPath(); g.arc(ox + n[0] * s, oy + n[1] * s, rootNode ? 1.6 : 1.0, 0, Math.PI * 2); g.fill();
      });
      g.restore();
    });
  }

  function drawChart() {
    var cv = document.getElementById('chart');
    var q = Math.min(window.devicePixelRatio || 1, 2);
    var w = 398, h = 78;
    cv.width = w * q; cv.height = h * q;
    var g = cv.getContext('2d');
    g.setTransform(q, 0, 0, q, 0, 0);
    g.clearRect(0, 0, w, h);
    var rand = window.KHScene.rng(7788);
    var pts = [];
    for (var i = 0; i <= 32; i++) {
      var val = .11 + .38 * Math.pow(Math.abs(Math.sin(i * .43 + .8)), 1.8) +
        .24 * Math.pow(Math.abs(Math.sin(i * 1.17 + 2.1)), 2.6) + (rand() - .5) * .10;
      if (i > 21 && i < 27) val *= .50;
      val = Math.max(.08, Math.min(.90, val));
      pts.push([i / 32 * w, h - 8 - val * (h - 18)]);
    }
    g.save();
    g.beginPath(); g.moveTo(pts[0][0], h);
    pts.forEach(function (p) { g.lineTo(p[0], p[1]); });
    g.lineTo(w, h); g.closePath();
    var fill = g.createLinearGradient(0, 0, 0, h);
    fill.addColorStop(0, 'rgba(255,237,199,.19)'); fill.addColorStop(.6, 'rgba(255,224,172,.05)'); fill.addColorStop(1, 'rgba(255,224,172,0)');
    g.fillStyle = fill; g.fill();
    g.beginPath(); pts.forEach(function (p, i) { i ? g.lineTo(p[0], p[1]) : g.moveTo(p[0], p[1]); });
    g.strokeStyle = 'rgba(255,243,218,.85)'; g.lineWidth = 1.0; g.shadowColor = 'rgba(255,228,177,.35)'; g.shadowBlur = 6; g.stroke();
    g.shadowBlur = 0;
    /* 底部基线与刻度 */
    g.strokeStyle = 'rgba(255,255,255,.055)'; g.lineWidth = .6;
    [.25, .5, .75].forEach(function (t) { g.beginPath(); g.moveTo(0, h * t); g.lineTo(w, h * t); g.stroke(); });
    /* 坐标点 */
    var marks = [[3, 1.5], [9, 2.0], [18, 3.1], [25, 4.2], [32, 5.6]];
    marks.forEach(function (m) { g.fillStyle = 'rgba(255,242,211,.72)'; g.beginPath(); g.arc(m[0] / 32 * w, pts[m[0]][1], m[1], 0, Math.PI * 2); g.fill(); });
    g.restore();
  }

  function draw() {
    drawMini();
    drawChart();
    document.documentElement.dataset.ready = '1';
  }
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(draw); else draw();
})();
