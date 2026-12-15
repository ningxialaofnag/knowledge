/* 知识中枢 · 总览页（参考视频同构）：中央轨道核 + 五个星团星座 + 悬浮卡 */
(function () {
  'use strict';
  var W = 1440, H = 900;
  var canvas = document.getElementById('space');
  var dpr = Math.min(window.devicePixelRatio || 1, 2);
  canvas.width = W * dpr; canvas.height = H * dpr;
  var ctx = canvas.getContext('2d');
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

  var cardsRoot = document.getElementById('cards');
  var cardIds = ['documents', 'conversations', 'knowledge', 'sources', 'topics'];
  cardsRoot.innerHTML = cardIds.map(function (id) {
    var c = window.KH_BY_ID[id];
    return '<div class="cluster-card card-' + id + '">' + window.KH_CARD(c) + '</div>';
  }).join('');
  document.getElementById('legend-rows').innerHTML = window.KH_LEGEND();

  var cx = 720, cy = 486;
  var placements = [
    { id: 'documents', x: 284, y: 503, scale: .88, bend: -16, strength: .92 },
    { id: 'conversations', x: 770, y: 240, scale: .86, bend: -42, strength: .96 },
    { id: 'knowledge', x: 1128, y: 480, scale: .86, bend: 14, strength: .95 },
    { id: 'sources', x: 300, y: 690, scale: .82, bend: -12, strength: .82 },
    { id: 'topics', x: 1114, y: 676, scale: .82, bend: 22, strength: .92 }
  ];

  function draw() {
    window.KHScene.drawStars(ctx, W, H, { count: 560, seed: 20261215 });
    window.KHScene.drawOrbBase(ctx, cx, cy, 1.0, { seed: 424242 });

    placements.forEach(function (p, i) {
      var c = window.KH_BY_ID[p.id];
      var n = c.graph.nodes[c.graph.root];
      window.KHScene.drawBeam(ctx, cx, cy, p.x + n[0] * p.scale, p.y + n[1] * p.scale, p.bend, p.strength, 90 + i * 7);
    });
    placements.forEach(function (p) {
      var c = window.KH_BY_ID[p.id];
      window.KHScene.drawCluster(ctx, c, p.x, p.y, p.scale, { opacity: 1 });
    });
    window.KHScene.drawOrbCore(ctx, cx, cy, 1.0);
    document.documentElement.dataset.ready = '1';
  }

  if (document.fonts && document.fonts.ready) document.fonts.ready.then(draw); else draw();
})();
