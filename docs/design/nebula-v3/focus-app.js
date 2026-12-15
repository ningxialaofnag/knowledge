/* 知识宇宙 v3 · 聚焦页静态稿的数据与场景（把光交给 nebula-field.js）
 * L1 当前主题星系 = 虚化背景；L2 核心文档 = 暖色选中星 + 外圈冷色文档；
 * L3 实体 = 小光点与细尘。光丝、颗粒、星云都在着色器里，不再用 2D 细线描边。
 */
(() => {
  'use strict';
  const TAU = Math.PI * 2;
  const W = 1440, H = 900;
  const selected = { x: 470, y: 468 };
  const orbits = [
    { rx: 154, ry: 68, rot: -.28 },
    { rx: 232, ry: 105, rot: -.28 },
    { rx: 306, ry: 142, rot: -.28 }
  ];
  const satellites = [
    { name: '国家能源集团', ring: 0, angle: -1.90, type: 'entity', label: 'above' },
    { name: '网络安全', ring: 0, angle: -1.10, type: 'entity', label: 'above' },
    { name: '工程费', ring: 0, angle: 2.58, type: 'entity', label: 'left' },
    { name: '信息化建设项目总费用表', ring: 1, angle: -.20, type: 'entity', label: 'below' },
    { name: '软硬件购置费', ring: 1, angle: 2.18, type: 'entity', label: false },
    { name: '预备费', ring: 1, angle: .83, type: 'entity', label: false },
    { name: '建设期利息', ring: 1, angle: 1.33, type: 'entity', label: false },
    { name: '单项工程费', ring: 1, angle: -2.46, type: 'entity', label: false },
    { name: '网络安全和信息化项目费用编制.docx', ring: 2, angle: -2.20, type: 'doc', label: false },
    { name: '网络安全和信息化项目费用编制模板.docx', ring: 2, angle: 2.10, type: 'doc', label: false },
    { name: '附件2网络安全和信息化项目费用编制模板.docx', ring: 2, angle: .30, type: 'doc', label: false }
  ];

  const ctxGal = {
    x: 380, y: 470, R: 640, rot: -.28, sy: .66, twist: 2.80, phase: 0.15,
    lo: [0.115, 0.15, 0.47], hi: [0.52, 0.64, 1.0], intensity: 0.64,
    seed: 15.6, armSharp: 2.45, coreK: 16, dust: 0.55
  };

  function rng(seed) {
    let s = seed >>> 0;
    return () => { s = (s * 1664525 + 1013904223) >>> 0; return s / 4294967296; };
  }
  function mix(a, b, t) {
    return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t];
  }
  function smoothstep(a, b, x) {
    const t = Math.max(0, Math.min(1, (x - a) / (b - a)));
    return t * t * (3 - 2 * t);
  }
  function ellipsePoint(orbit, angle) {
    const x0 = Math.cos(angle) * orbit.rx;
    const y0 = Math.sin(angle) * orbit.ry;
    const co = Math.cos(orbit.rot), si = Math.sin(orbit.rot);
    return { x: selected.x + x0 * co - y0 * si, y: selected.y + x0 * si + y0 * co };
  }
  function ellipsePoints(orbit, n) {
    const pts = [];
    for (let i = 0; i < n; i++) {
      const p = ellipsePoint(orbit, i / n * TAU);
      pts.push([p.x, p.y]);
    }
    return pts;
  }
  function gasArmPoint(g, arm, rr) {
    const r = g.R * rr;
    const theta = g.phase + Math.log(Math.max(rr, .14)) * g.twist + arm * Math.PI;
    const x0 = Math.cos(theta) * r, y0 = Math.sin(theta) * r * g.sy;
    const c = Math.cos(g.rot), s = Math.sin(g.rot);
    return { x: g.x + x0 * c - y0 * s, y: g.y + x0 * s + y0 * c, angle: theta, r: r };
  }
  function armNormal(g, arm, rr) {
    const a = gasArmPoint(g, arm, Math.max(.14, rr - .01));
    const b = gasArmPoint(g, arm, rr + .01);
    const dx = b.x - a.x, dy = b.y - a.y;
    const l = Math.hypot(dx, dy) || 1;
    return { x: -dy / l, y: dx / l };
  }
  function addP(list, x, y, size, color, alpha, spike, seed, soft) {
    list.push({ x: x, y: y, size: size, color: color, alpha: alpha, spike: spike || 0, seed: seed || 0, soft: soft ? 1 : 0 });
  }
  function cubic(p0, c1, c2, p3, n) {
    const out = [];
    for (let i = 0; i <= n; i++) {
      const t = i / n, u = 1 - t;
      out.push([
        u * u * u * p0[0] + 3 * u * u * t * c1[0] + 3 * u * t * t * c2[0] + t * t * t * p3[0],
        u * u * u * p0[1] + 3 * u * u * t * c1[1] + 3 * u * t * t * c2[1] + t * t * t * p3[1]
      ]);
    }
    return out;
  }
  function offsetCurve(points, off) {
    return points.map((p, i) => {
      const a = points[Math.max(0, i - 1)], b = points[Math.min(points.length - 1, i + 1)];
      const dx = b[0] - a[0], dy = b[1] - a[1], l = Math.hypot(dx, dy) || 1;
      const taper = Math.sin(Math.PI * i / (points.length - 1));
      return [p[0] + (-dy / l) * off * taper, p[1] + (dx / l) * off * taper];
    });
  }
  function pointOn(points, t) {
    const x = t * (points.length - 1), i = Math.min(points.length - 2, Math.floor(x)), f = x - i;
    return [points[i][0] + (points[i + 1][0] - points[i][0]) * f, points[i][1] + (points[i + 1][1] - points[i][1]) * f];
  }

  satellites.forEach(s => { s.p = ellipsePoint(orbits[s.ring], s.angle); });

  /* ── 背景：正在其中的 L1 星系。整体会再被 CSS 虚化一次 ─────── */
  const ctx = { particles: [], ribbons: [] };
  (() => {
    const g = ctxGal;
    const rand = rng(11900);

    /* 远处星点 */
    for (let i = 0; i < 560; i++) {
      const x = rand() * W, y = rand() * H;
      const size = 1.45 + rand() * 1.6;
      const color = rand() < .18 ? [.55, .65, 1.0] : rand() < .28 ? [.55, .88, 1.0] : [.82, .89, 1.0];
      addP(ctx.particles, x, y, size, color, .035 + Math.pow(rand(), 2.0) * .20, 0, rand() * 10, 0);
    }

    /* L1 星系核：一团大而低亮的光 + 密集星团 */
    addP(ctx.particles, g.x, g.y, 300, g.hi, .028, 0, rand() * 10, 1);
    addP(ctx.particles, g.x, g.y, 190, g.hi, .036, 0, rand() * 10, 1);
    addP(ctx.particles, g.x, g.y, 108, g.hi, .050, 0, rand() * 10, 1);
    for (let i = 0; i < 360; i++) {
      const a = rand() * TAU, rr = Math.pow(rand(), 1.55) * 78;
      const color = rand() < .42 ? g.hi : rand() < .64 ? g.lo : [.82, .88, 1.0];
      addP(ctx.particles, g.x + Math.cos(a) * rr, g.y + Math.sin(a) * rr * g.sy,
        1.35 + rand() * 2.0, color, .08 + rand() * .30, 0, rand() * 10, 0);
    }
    /* 星系核里的一颗 L1 恒星（在背景里，不抢前景的 L2 焦点） */
    addP(ctx.particles, g.x, g.y, 7.0, [.70, .80, 1.0], .55, .45, rand() * 10, 0);
    addP(ctx.particles, g.x, g.y, 90, g.hi, .030, 0, rand() * 10, 1);

    /* L3 细尘沿当前星系的旋臂铺开 */
    for (let i = 0; i < 5200; i++) {
      const arm = rand() < .5 ? 0 : 1;
      const rr = .14 + Math.pow(rand(), .80) * 1.0;
      const p = gasArmPoint(g, arm, rr);
      const n = armNormal(g, arm, rr);
      const side = (rand() - .5) * (58 * Math.sin(Math.min(1, rr) * Math.PI + .18) + 16);
      const x = p.x + n.x * side, y = p.y + n.y * side;
      const color = rand() < .50 ? [.72, .80, 1.0] : rand() < .78 ? g.hi : (rand() < .5 ? [.58, .66, 1.0] : [.78, .85, 1.0]);
      addP(ctx.particles, x + (rand() - .5) * 7, y + (rand() - .5) * 5,
        1.30 + rand() * .80, color, .035 + Math.pow(rand(), 1.7) * .16, 0, rand() * 10, 0);
    }
    /* 当前星系里的 L2 文档：在星云里是冷白的小星，比 L3 亮、比前景焦点暗 */
    for (let i = 0; i < 130; i++) {
      const arm = rand() < .5 ? 0 : 1;
      const rr = .18 + Math.pow(rand(), .72) * .86;
      const p = gasArmPoint(g, arm, rr);
      const n = armNormal(g, arm, rr);
      const side = (rand() - .5) * 46;
      const x = p.x + n.x * side, y = p.y + n.y * side;
      addP(ctx.particles, x, y, 2.6 + rand() * 1.5, [.76, .84, 1.0], .18 + rand() * .28, .03, rand() * 10, 0);
      addP(ctx.particles, x, y, 16 + rand() * 8, g.hi, .010 + rand() * .008, 0, rand() * 10, 1);
    }
    /* 远处其它主题星系的模糊成员：不标层级，只做深空纵深 */
    const rim = [
      [257, 350, 3.0], [710, 256, 2.4], [238, 604, 2.6], [760, 604, 3.2],
      [844, 370, 2.0], [630, 767, 2.2], [155, 255, 1.9], [900, 660, 2.7],
      [1090, 365, 2.0], [1155, 265, 2.3], [1275, 610, 2.5], [1190, 735, 1.8]
    ];
    rim.forEach(n => {
      addP(ctx.particles, n[0], n[1], n[2], [.72, .82, 1.0], .28, 0, rand() * 10, 0);
      addP(ctx.particles, n[0], n[1], 34 + n[2] * 4, g.hi, .014, 0, rand() * 10, 1);
    });
  })();

  /* ── 前景：选中 L2、L3 实体、轨道、关系光丝 ─────────────── */
  const fg = { particles: [], ribbons: [] };

  /* 选中星：全图唯一暖色，静态光晕是几层不同半径的软粒子 */
  addP(fg.particles, selected.x, selected.y, 400, [1.0, .70, .38], .125, 0, 1.2, 1);
  addP(fg.particles, selected.x, selected.y, 270, [1.0, .74, .42], .170, 0, 2.4, 1);
  addP(fg.particles, selected.x, selected.y, 150, [1.0, .80, .52], .190, 0, 3.1, 0);
  addP(fg.particles, selected.x, selected.y, 78, [1.0, .86, .62], .245, 0, 4.2, 0);
  addP(fg.particles, selected.x, selected.y, 18, [1.0, .92, .75], .62, .88, 5.0, 0);
  addP(fg.particles, selected.x, selected.y, 8.0, [1.0, .97, .88], .98, .40, 6.0, 0);

  /* 星芒：用极细的软光丝代替 2D 直线，峰值在星核处、向外淡出 */
  function addRay(angle, length, width, alpha, seed) {
    const pts = [];
    for (let i = 0; i <= 40; i++) {
      const u = i / 40 * 2 - 1;
      pts.push([selected.x + Math.cos(angle) * length * u, selected.y + Math.sin(angle) * length * u]);
    }
    fg.ribbons.push({
      points: pts, width: width, layer: 2, seed: seed, taper: .82,
      alpha: t => alpha * Math.exp(-Math.pow((t - .5) * 3.0, 2)),
      color: [1.0, .91, .74]
    });
  }
  addRay(0, 154, 3.0, .065, 31.0);
  addRay(Math.PI / 2, 95, 2.2, .042, 31.4);
  addRay(Math.PI / 4, 60, 1.8, .026, 31.8);
  addRay(-Math.PI / 4, 60, 1.8, .026, 32.2);

  /* 三层细轨道：软截面、冷色，不要硬椭圆描边 */
  orbits.forEach((o, idx) => {
    fg.ribbons.push({
      points: ellipsePoints(o, 180), width: 2.0,
      alpha: t => (idx === 0 ? .160 : idx === 1 ? .110 : .070) * (.68 + .32 * Math.sin(t * TAU * 2.4 + .8)),
      color: idx === 2 ? [.58, .68, 1.0] : [.55, .83, 1.0], layer: 3, seed: 10 + idx, closed: true, taper: 0
    });
  });
  /* 焦点脉冲：更淡的三圈，只提示“正在观测” */
  [24, 45, 66].forEach((rr, idx) => {
    const pts = [];
    for (let i = 0; i < 96; i++) pts.push([selected.x + Math.cos(i / 96 * TAU) * rr, selected.y + Math.sin(i / 96 * TAU) * rr]);
    fg.ribbons.push({
      points: pts, width: 1.35, alpha: [.150, .075, .040][idx], color: [1.0, .83, .58], layer: 3,
      seed: 20 + idx, closed: true, taper: 0
    });
  });

  /* 关系光丝：暖色只在起点附近，随即溶进冷色星云；多根细丝微微错开 */
  const WARM = [1.0, .80, .56], COOL = [.50, .70, 1.0];
  function relationColor(t) { return mix(WARM, COOL, smoothstep(.02, .42, t)); }
  function addWisp(points, strength, seed, index) {
    const cool = [.48, .66, 1.0];
    fg.ribbons.push({ points: points, width: 42, alpha: .110 * strength, color: relationColor, layer: 0, seed: seed, taper: .42 });
    fg.ribbons.push({ points: points, width: 10.5, alpha: .125 * strength, color: relationColor, layer: 1, seed: seed + .27, taper: .58 });
    fg.ribbons.push({ points: points, width: 1.35, alpha: .085 * strength, color: function (t) { return mix(relationColor(t), [.86, .92, 1.0], .18); }, layer: 2, seed: seed + .61, taper: .64 });
    /* 少数沿丝的光子，帮助看出“丝在发光”，但数量很少 */
    if (index % 2 === 0) {
      for (let j = 0; j < 3; j++) {
        const t = .26 + j * .17 + (index % 3) * .04;
        const q = pointOn(points, t);
        addP(fg.particles, q[0], q[1], 1.55, relationColor(t), .22 - j * .05, 0, seed + j, 0);
      }
    }
  }
  satellites.forEach((s, i) => {
    const sx = selected.x, sy = selected.y, ex = s.p.x, ey = s.p.y;
    const dx = ex - sx, dy = ey - sy, len = Math.hypot(dx, dy) || 1;
    const nx = -dy / len, ny = dx / len;
    const bend = (i % 2 ? -1 : 1) * (16 + len * .11);
    const t = .36 + (i % 3) * .05;
    const c1 = [sx + dx * t + nx * bend, sy + dy * t + ny * bend];
    const c2 = [sx + dx * (1 - t) - nx * bend * .55, sy + dy * (1 - t) - ny * bend * .55];
    const base = cubic([sx, sy], c1, c2, [ex, ey], 58);
    const strength = s.type === 'doc' ? .68 : .96;
    addWisp(base, strength, i * 1.37 + 2.0, i);
    addWisp(offsetCurve(base, (i % 2 ? 1 : -1) * (4.3 + (i % 3) * 1.1)), strength * .58, i * 1.37 + 5.2, i + 100);
  });

  /* 邻居星：L3 实体小、L2 文档稍大；均无暖色 */
  satellites.forEach((s, i) => {
    const isDoc = s.type === 'doc';
    const size = isDoc ? 6.0 + (i % 3) * .5 : 3.2 + (i % 3) * .30;
    const alpha = .98;
    const color = isDoc ? [.80, .89, 1.0] : [.68, .80, 1.0];
    addP(fg.particles, s.p.x, s.p.y, size, color, alpha, isDoc ? .10 : 0, 3.1 + i, 0);
    addP(fg.particles, s.p.x, s.p.y, isDoc ? 48 + (i % 3) * 4 : 34 + (i % 2) * 3,
      isDoc ? [.68, .82, 1.0] : [.55, .70, 1.0], isDoc ? .075 : .062, 0, 2.2 + i, isDoc ? 1 : 0);
  });

  /* ── 标签：实体显示 L3、选中显示 L2，顶部标题显示当前 L1 ── */
  function drawEntityLabels() {
    const root = document.getElementById('labels');
    satellites.forEach(s => {
      if (!s.label) return;
      const el = document.createElement('div');
      el.className = 'entity-label ' + s.label;
      el.innerHTML = s.name + '<span class="tag">' + (s.type === 'doc' ? 'L2' : 'L3') + '</span>';
      if (s.label === 'left') {
        el.style.left = (s.p.x - 12) + 'px';
        el.style.top = (s.p.y - 1) + 'px';
      } else if (s.label === 'above') {
        el.style.left = s.p.x + 'px';
        el.style.top = (s.p.y - 17) + 'px';
      } else {
        el.style.left = s.p.x + 'px';
        el.style.top = (s.p.y + 17) + 'px';
      }
      root.appendChild(el);
    });
  }

  try {
    NebulaField.render(document.getElementById('context'), {
      width: W, height: H,
      background: { enabled: true, dust: .85, color: [0.009, 0.012, 0.026], galaxies: [ctxGal] },
      particles: ctx.particles, ribbons: ctx.ribbons,
      bloom: { threshold: .38, gain: .90, strength: .80, exposure: 1.0, vignette: .08, saturation: 1.05 }
    });
    NebulaField.render(document.getElementById('focus'), {
      width: W, height: H,
      background: { enabled: false },
      particles: fg.particles, ribbons: fg.ribbons,
      bloom: { threshold: .28, gain: .95, strength: 1.0, exposure: 1.0, vignette: 0, saturation: 1.06 }
    });
    document.documentElement.dataset.gl = 'ok';
  } catch (err) {
    document.documentElement.dataset.gl = 'fail';
    console.error(err);
  }
  drawEntityLabels();
})();
