/* 知识中枢 · 参考视频同构版 · 星团数据（静态稿）
 * 数据取 2026-12-15 运行中接口：
 *   /api/stats: docs 5818, kpages 6127, conversation msgs 18613, sources 5067,
 *                nodes 31612, edges 163122, types: concept 12078 / entity 14429 / source 5067 /
 *                conversation 8 / decision 15 / idea 15.
 * 构图是 5 个星团：文档库 / 对话记录 / 知识页 / 数据来源 / 主题星系。
 * 每个星团带一张手绘星座（局部坐标，单位 px），页面按不同缩放投射。
 */
(function () {
  'use strict';
  var svg = function (body) {
    return '<svg viewBox="0 0 24 24" aria-hidden="true">' + body + '</svg>';
  };
  window.KH_CLUSTERS = [
    {
      id: 'documents', name: '文档库', en: 'DOCUMENTS', subtitle: '业务文档', countText: '5,818', unit: '篇',
      meta: '5,818 篇 · 14 主题', icon: svg('<path d="M7 3.5h7.5L18.5 7v13.5H7z"/><path d="M14.5 3.5V7h4M10 12h5.6M10 15.5h5.6"/>'),
      climate: {
        key: 'dense-amber', edge: [255, 234, 198], node: [255, 243, 216], root: [255, 207, 132],
        halo: [255, 203, 126], haloScale: 1.22, haloAlpha: 1.0, moteMix: 1.0, moteScale: 1.35,
        field: 28, motion: 1.2, orbit: 1.0, spread: 1.0
      },
      graph: {
        nodes: [[-100,-26],[-78,-54],[-55,-18],[-32,-44],[-10,-8],[14,-28],[34,2],[58,-20],[74,10],[98,-8],[86,32],[52,36],[24,28],[0,52],[-30,24]],
        edges: [[0,1],[1,2],[2,3],[3,4],[4,5],[5,6],[6,7],[7,8],[8,9],[9,10],[10,11],[11,12],[12,13],[13,14],[14,2],[7,11],[14,11]],
        root: 6
      }
    },
    {
      id: 'conversations', name: '对话记录', en: 'CONVERSATIONS', subtitle: '对话记忆', countText: '18,613', unit: '条',
      meta: '18,613 条 · 9 主题', icon: svg('<path d="M4 5h16v11H9.2L4 19.8z"/><path d="M8 9h8M8 12.2h5"/>'),
      climate: {
        key: 'loose-cold', edge: [184, 214, 255], node: [206, 228, 255], root: [196, 224, 255],
        halo: [156, 196, 250], haloScale: 0.78, haloAlpha: .68, moteMix: .18, moteScale: .9,
        field: 9, motion: .55, orbit: .72, spread: 1.16
      },
      graph: {
        nodes: [[-132,6],[-108,-12],[-84,16],[-58,0],[-30,14],[-4,-8],[22,10],[48,-6],[76,12],[102,-2],[118,22],[92,38],[58,36],[24,34],[-8,36]],
        edges: [[0,1],[1,2],[2,3],[3,4],[4,5],[5,6],[6,7],[7,8],[8,9],[9,10],[10,11],[11,12],[12,13],[13,14],[14,2]],
        root: 5
      }
    },
    {
      id: 'knowledge', name: '知识页', en: 'KNOWLEDGE', subtitle: '沉淀页面', countText: '6,127', unit: '页',
      meta: '6,127 页 · 5,759 覆盖', icon: svg('<path d="M4.5 5.5h6.2c.8 0 1.3.5 1.3 1.2v12c0-.7-.5-1.2-1.3-1.2H4.5z"/><path d="M19.5 5.5h-6.2c-.8 0-1.3.5-1.3 1.2v12c0-.7.5-1.2 1.3-1.2h6.2z"/>'),
      climate: {
        key: 'dense-cool', edge: [208, 230, 255], node: [232, 243, 255], root: [255, 226, 177],
        halo: [176, 214, 255], haloScale: 1.04, haloAlpha: .82, moteMix: .42, moteScale: 1.15,
        field: 22, motion: .85, orbit: .86, spread: .94
      },
      graph: {
        nodes: [[-34,-92],[-4,-76],[28,-60],[46,-30],[48,6],[22,24],[-6,0],[-30,-28],[-42,8],[-24,40],[-2,64],[24,44],[46,56],[68,28],[58,-12],[78,-48]],
        edges: [[0,1],[1,2],[2,3],[3,4],[4,5],[5,6],[6,7],[7,8],[8,9],[9,10],[10,11],[11,12],[12,13],[13,14],[14,15],[15,2],[6,4],[7,3],[8,10],[9,12],[10,12]],
        root: 4
      }
    },
    {
      id: 'sources', name: '数据来源', en: 'SOURCES', subtitle: '资料索引', countText: '5,067', unit: '个',
      meta: '5,067 个 · 10,192 索引', icon: svg('<ellipse cx="12" cy="6" rx="7" ry="2.5"/><path d="M5 6v12c0 1.4 3.1 2.5 7 2.5s7-1.1 7-2.5V6"/><path d="M5 12c0 1.4 3.1 2.5 7 2.5s7-1.1 7-2.5"/>'),
      climate: {
        key: 'compact-dust', edge: [226, 221, 207], node: [242, 237, 224], root: [255, 225, 171],
        halo: [216, 201, 166], haloScale: .68, haloAlpha: .6, moteMix: .55, moteScale: 1.25,
        field: 18, motion: .42, orbit: .64, spread: .9
      },
      graph: {
        nodes: [[-70,-12],[-48,-38],[-28,-10],[-4,-42],[14,-8],[38,-28],[56,2],[48,32],[20,44],[-6,26],[-34,36],[-58,16]],
        edges: [[0,1],[1,2],[2,3],[3,4],[4,5],[5,6],[6,7],[7,8],[8,9],[9,10],[10,11],[11,0],[4,8]],
        root: 4
      }
    },
    {
      id: 'topics', name: '主题星系', en: 'TOPICS', subtitle: '主题聚类', countText: '23', unit: '个',
      meta: '23 个 · 2 个域', icon: svg('<circle cx="12" cy="12" r="8"/><path d="M15.5 8.5l-2.2 4.8-4.8 2.2 2.2-4.8z"/>'),
      climate: {
        key: 'sparse-gold', edge: [255, 228, 181], node: [255, 238, 200], root: [255, 201, 120],
        halo: [255, 185, 104], haloScale: 1.38, haloAlpha: 1.0, moteMix: .88, moteScale: .8,
        field: 11, motion: .78, orbit: .9, spread: 1.12
      },
      graph: {
        nodes: [[-46,-82],[-14,-108],[22,-88],[42,-52],[38,-12],[10,-22],[-22,-24],[-44,4],[-24,36],[6,22],[38,6],[58,-22],[62,20],[44,56],[8,74],[-24,56]],
        edges: [[0,1],[1,2],[2,3],[3,4],[4,5],[5,6],[6,7],[7,8],[8,9],[9,10],[10,11],[11,12],[12,13],[13,14],[14,15],[15,7],[4,10],[5,9],[2,5],[8,14],[11,13]],
        root: 5
      }
    }
  ];

  window.KH_NODE_TYPES = [
    { name: '文档', en: 'Document', count: '5,818', color: '#f1cb83' },
    { name: '概念', en: 'Concept', count: '12,078', color: '#86d6d0' },
    { name: '实体', en: 'Entity', count: '14,429', color: '#9bd28f' },
    { name: '来源', en: 'Source', count: '5,067', color: '#a999e2' },
    { name: '对话', en: 'Conversation', count: '8', color: '#e0a2b6' },
    { name: '决策', en: 'Decision', count: '15', color: '#e2b18a' },
    { name: '灵感', en: 'Idea', count: '15', color: '#9eb1d8' }
  ];

  /* 聚焦页右侧列表：9 条真实样本（2026-12-15 17:20 取自本机接口） */
  window.KH_TOPICS = [
    { title: '数字化转型', meta: '知识图谱主题 · 关联 508' },
    { title: '智慧企业', meta: '知识图谱主题 · 关联 358' },
    { title: '网络安全', meta: '知识图谱主题 · 关联 299' },
    { title: '数据治理', meta: '知识图谱主题 · 关联 294' },
    { title: '智慧企业建设', meta: '知识图谱主题 · 关联 235' },
    { title: '大数据', meta: '知识图谱主题 · 关联 226' },
    { title: '大数据平台', meta: '知识图谱主题 · 关联 226' },
    { title: '人工智能', meta: '知识图谱主题 · 关联 218' },
    { title: '可行性研究', meta: '知识图谱主题 · 关联 196' }
  ];

  /* 每张星团卡展开后的 9 条内容；数据来自 /api/doc_inventory、/api/conversations、
   * /api/kpages、/api/stats、/api/topics 的 2026-12-15 样本。 */
  window.KH_FOCUS_ITEMS = {
    documents: [
      { title: '项目管理', meta: '业务文档 · 3,393 篇' },
      { title: '总结计划', meta: '业务文档 · 602 篇' },
      { title: '技术方案', meta: '业务文档 · 400 篇' },
      { title: '行政通知', meta: '业务文档 · 204 篇' },
      { title: '制度规范', meta: '业务文档 · 203 篇' },
      { title: '汇报材料', meta: '业务文档 · 195 篇' },
      { title: '桌面文件', meta: '业务文档 · 141 篇' },
      { title: '方志宁', meta: '业务文档 · 137 篇' },
      { title: '其他资料', meta: '业务文档 · 102 篇' }
    ],
    conversations: [
      { title: '12 月 15 日对话', meta: '对话记录 · 218 条 · DSH 114 / 豆包 73 / 巴比 31' },
      { title: '12 月 14 日对话', meta: '对话记录 · 350 条 · 巴比 244 / 豆包 76 / DSH 30' },
      { title: '12 月 13 日对话', meta: '对话记录 · 378 条 · DSH 184 / 豆包 181 / 巴比 13' },
      { title: '12 月 12 日对话', meta: '对话记录 · 225 条 · DSH 139 / 豆包 64 / 巴比 22' },
      { title: '12 月 11 日对话', meta: '对话记录 · 285 条 · DSH 185 / 豆包 82 / 巴比 18' },
      { title: '12 月 10 日对话', meta: '对话记录 · 49 条 · 豆包 34 / DSH 15' },
      { title: '12 月 09 日对话', meta: '对话记录 · 109 条 · 豆包 70 / DSH 39' },
      { title: '12 月 08 日对话', meta: '对话记录 · 1,788 条 · DSH 1,604 / 巴比 100 / 豆包 84' },
      { title: '12 月 07 日对话', meta: '对话记录 · 1,800 条 · DSH 1,691 / 豆包 101 / 巴比 8' }
    ],
    knowledge: [
      { title: 'iPad 真机安装流程', meta: '知识页 · 技术方案 · 1,136 字' },
      { title: 'iPad 自装 App 与签名方案', meta: '知识页 · 技术方案 · 2,901 字' },
      { title: '项目进度与成功率评估', meta: '知识页 · 汇报 · 2,660 字' },
      { title: '豆包无人值守插件方案', meta: '知识页 · 技术方案 · 9,666 字' },
      { title: 'DSH 自动续跑方案', meta: '知识页 · 技术方案 · 1,520 字' },
      { title: '无人值守自动继续方案', meta: '知识页 · 技术方案 · 1,167 字' },
      { title: '会话进展与待办风险', meta: '知识页 · 项目 · 2,506 字' },
      { title: '会话停止原因排查', meta: '知识页 · 其他 · 1,380 字' },
      { title: '曲谱识别全量结果与坑', meta: '知识页 · 汇报 · 1,903 字' }
    ],
    sources: [
      { title: '业务文档', meta: '数据来源 · 5,818 篇' },
      { title: '知识页', meta: '数据来源 · 6,127 页' },
      { title: '对话记录', meta: '数据来源 · 18,613 条' },
      { title: '索引来源', meta: '数据来源 · 10,194 个' },
      { title: '来源节点', meta: '数据来源 · 5,067 个' },
      { title: '主题概念', meta: '数据来源 · 12,078 个' },
      { title: '实体节点', meta: '数据来源 · 14,429 个' },
      { title: '决策节点', meta: '数据来源 · 15 个' },
      { title: '灵感节点', meta: '数据来源 · 15 个' }
    ],
    topics: window.KH_TOPICS
  };

  /* L2 文档星体（静态快照按业务域先聚合；接入真实 API 时替换为文档列表，
   * universe.js 的 aggregateDocuments() 会在超过节点上限时按 category 再聚合）。 */
  window.KH_DOCS = window.KH_FOCUS_ITEMS.documents.map(function (d) {
    var n = parseInt(((d.meta.match(/([\d,]+)\s*篇/) || [])[1] || '').replace(/,/g, ''), 10) || 0;
    return {
      title: d.title,
      category: d.title,
      count: n,
      type: '文档域',
      kind: 'group',
      meta: d.meta
    };
  });

  window.KH_METRICS = {
    nodes: '31,612', edges: '163,122', clusters: '5', topics: '23',
    docs: '5,818', kpages: '6,127', conversations: '18,613', sources: '5,067'
  };

  window.KH_ICON = function (name) {
    var paths = {
      overview: '<circle cx="12" cy="12" r="2"/><ellipse cx="12" cy="12" rx="9" ry="4" transform="rotate(-29 12 12)"/><circle cx="19" cy="7" r=".8" fill="currentColor" stroke="none"/>',
      graph: '<circle cx="6" cy="7" r="1.6"/><circle cx="18" cy="6" r="1.6"/><circle cx="12" cy="17" r="1.6"/><path d="M7.4 8.1l8.4 7.5M16.4 7.3l-3.1 8M6.8 7.1l9.4-.7"/>',
      docs: '<path d="M7 3.5h7.5L18.5 7v13.5H7z"/><path d="M14.5 3.5V7h4M10 12h5.6M10 15.5h5.6"/>',
      chat: '<path d="M4 5h16v11H9.2L4 19.8z"/><path d="M8 9h8M8 12.2h5"/>',
      replay: '<path d="M4.5 12a7.5 7.5 0 1 0 2.3-5.4"/><path d="M4.2 4.2v4.3h4.3"/>',
      pause: '<path d="M8 5v14M16 5v14"/>',
      source: '<circle cx="12" cy="12" r="8"/><path d="M12 11v5M12 8h.01"/>',
      plus: '<path d="M12 5v14M5 12h14"/>',
      arrow: '<path d="M5 12h13M13 6l6 6-6 6"/>',
      search: '<circle cx="10.6" cy="10.6" r="6"/><path d="M15.2 15.2l4.5 4.5"/>'
    };
    return '<svg viewBox="0 0 24 24" aria-hidden="true">' + (paths[name] || '') + '</svg>';
  };

  window.KH_BY_ID = {};
  window.KH_CLUSTERS.forEach(function (c) { window.KH_BY_ID[c.id] = c; });

  window.KH_CARD = function (c) {
    return '<div class="cc-top"><span class="cc-icon">' + c.icon + '</span><span class="cc-count">' + c.countText + '</span></div>' +
      '<div class="cc-name">' + c.name + '<span class="cc-en">' + c.en + '</span></div>' +
      '<div class="cc-sub">' + c.subtitle + '</div>' +
      '<div class="cc-meta">' + c.meta + '</div>';
  };

  window.KH_LEGEND = function () {
    return window.KH_NODE_TYPES.map(function (t) {
      return '<div class="legend-row"><i class="legend-dot" style="background:' + t.color + '"></i>' +
        '<span class="legend-name">' + t.name + '<em>' + t.en + '</em></span>' +
        '<span class="legend-count">' + t.count + '</span></div>';
    }).join('');
  };
})();
;
