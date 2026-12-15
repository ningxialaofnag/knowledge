/* 知识中枢 · 星团聚焦（参考视频 12s 的左侧星团卡栈 + 右侧放射列表） */
(function () {
  'use strict';
  var W = 1440, H = 900;
  var canvas = document.getElementById('space');
  var dpr = Math.min(window.devicePixelRatio || 1, 2);
  canvas.width = W * dpr; canvas.height = H * dpr;
  var ctx = canvas.getContext('2d');
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

  var order = ['documents', 'conversations', 'topics', 'knowledge', 'sources'];
  var cardsRoot = document.getElementById('cards');
  cardsRoot.innerHTML = order.map(function (id) {
    var c = window.KH_BY_ID[id];
    return '<div class="cluster-card card-' + id + (id === 'topics' ? ' is-selected' : '') + '">' +
      window.KH_CARD(c) + (id === 'topics' ? '<div class="cc-open">已展开 · TOP 9 / 23</div>' : '') + '</div>';
  }).join('');

  var listRoot = document.getElementById('fan-list');
  listRoot.innerHTML = window.KH_TOPICS.map(function (t) {
    return '<div class="fan-row"><i class="fan-bullet"></i><div class="fan-copy"><div class="fan-title">' + t.title + '</div><div class="fan-meta">' + t.meta + '</div></div></div>';
  }).join('');

  var cx = 96, cy = 500;
  var placements = [
    { id: 'documents', x: 210, y: 270, scale: .52, bend: -10, strength: .20, opacity: .40 },
    { id: 'conversations', x: 146, y: 352, scale: .48, bend: -18, strength: .18, opacity: .35 },
    { id: 'topics', x: 216, y: 500, scale: .90, bend: -6, strength: .58, opacity: 1, highlight: true },
    { id: 'knowledge', x: 212, y: 620, scale: .48, bend: 12, strength: .18, opacity: .36 },
    { id: 'sources', x: 138, y: 700, scale: .44, bend: 16, strength: .16, opacity: .32 }
  ];

  function drawFanLines(bullets, anchor) {
    ctx.save();
    ctx.globalCompositeOperation = 'lighter';
    ctx.lineCap = 'round';
    bullets.forEach(function (b, i) {
      var c1x = anchor.x + 64, c1y = anchor.y + (b.y - anchor.y) * .12;
      var c2x = b.x - 130, c2y = b.y;
      var grad = ctx.createLinearGradient(anchor.x, anchor.y, b.x, b.y);
      grad.addColorStop(0, 'rgba(255,236,194,.72)');
      grad.addColorStop(.25, 'rgba(255,226,170,.44)');
      grad.addColorStop(.78, 'rgba(255,236,204,.22)');
      grad.addColorStop(1, 'rgba(255,243,219,.30)');
      ctx.beginPath();
      ctx.moveTo(anchor.x, anchor.y);
      ctx.bezierCurveTo(c1x, c1y, c2x, c2y, b.x, b.y);
      ctx.strokeStyle = 'rgba(255,216,150,.07)';
      ctx.lineWidth = 5.2; ctx.shadowColor = 'rgba(255,214,146,.20)'; ctx.shadowBlur = 12; ctx.stroke();
      ctx.shadowBlur = 0;
      ctx.strokeStyle = grad; ctx.lineWidth = .78; ctx.stroke();

      /* 线上的小光点 */
      var t = .38 + (i % 4) * .035;
      var u = 1 - t;
      var px = u * u * u * anchor.x + 3 * u * u * t * c1x + 3 * u * t * t * c2x + t * t * t * b.x;
      var py = u * u * u * anchor.y + 3 * u * u * t * c1y + 3 * u * t * t * c2y + t * t * t * b.y;
      var g = ctx.createRadialGradient(px, py, 0, px, py, 8);
      g.addColorStop(0, 'rgba(255,246,220,.40)'); g.addColorStop(.35, 'rgba(255,220,158,.12)'); g.addColorStop(1, 'rgba(255,220,158,0)');
      ctx.fillStyle = g; ctx.beginPath(); ctx.arc(px, py, 8, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = 'rgba(255,249,233,.74)'; ctx.beginPath(); ctx.arc(px, py, 1.04, 0, Math.PI * 2); ctx.fill();
    });
    ctx.restore();
  }

  function draw() {
    window.KHScene.drawStars(ctx, W, H, { count: 520, seed: 20261216 });
    window.KHScene.drawOrbBase(ctx, cx, cy, .96, { seed: 515151 });
    placements.forEach(function (p, i) {
      var c = window.KH_BY_ID[p.id];
      var n = c.graph.nodes[c.graph.root];
      window.KHScene.drawBeam(ctx, cx, cy, p.x + n[0] * p.scale, p.y + n[1] * p.scale, p.bend, p.strength, 50 + i * 9);
    });
    placements.forEach(function (p) {
      var c = window.KH_BY_ID[p.id];
      window.KHScene.drawCluster(ctx, c, p.x, p.y, p.scale, { opacity: p.opacity, highlight: !!p.highlight, edgeWidth: .64 });
    });
    window.KHScene.drawOrbCore(ctx, cx, cy, .96);

    var stage = document.querySelector('.stage').getBoundingClientRect();
    var selected = document.querySelector('.card-topics.is-selected').getBoundingClientRect();
    var anchor = { x: selected.right - stage.left + 18, y: selected.top - stage.top + selected.height * .50 };
    var bullets = Array.prototype.map.call(document.querySelectorAll('.fan-bullet'), function (el) {
      var r = el.getBoundingClientRect();
      return { x: r.left + r.width / 2 - stage.left, y: r.top + r.height / 2 - stage.top };
    });
    drawFanLines(bullets, anchor);
    document.documentElement.dataset.ready = '1';
  }

  if (document.fonts && document.fonts.ready) document.fonts.ready.then(draw); else draw();
})();
