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
      graph: {
        nodes: [[-100,-26],[-78,-54],[-55,-18],[-32,-44],[-10,-8],[14,-28],[34,2],[58,-20],[74,10],[98,-8],[86,32],[52,36],[24,28],[0,52],[-30,24]],
        edges: [[0,1],[1,2],[2,3],[3,4],[4,5],[5,6],[6,7],[7,8],[8,9],[9,10],[10,11],[11,12],[12,13],[13,14],[14,2],[7,11],[14,11]],
        root: 6
      }
    },
    {
      id: 'conversations', name: '对话记录', en: 'CONVERSATIONS', subtitle: '对话记忆', countText: '18,613', unit: '条',
      meta: '18,613 条 · 9 主题', icon: svg('<path d="M4 5h16v11H9.2L4 19.8z"/><path d="M8 9h8M8 12.2h5"/>'),
      graph: {
        nodes: [[-132,6],[-108,-12],[-84,16],[-58,0],[-30,14],[-4,-8],[22,10],[48,-6],[76,12],[102,-2],[118,22],[92,38],[58,36],[24,34],[-8,36]],
        edges: [[0,1],[1,2],[2,3],[3,4],[4,5],[5,6],[6,7],[7,8],[8,9],[9,10],[10,11],[11,12],[12,13],[13,14],[14,2]],
        root: 5
      }
    },
    {
      id: 'knowledge', name: '知识页', en: 'KNOWLEDGE', subtitle: '沉淀页面', countText: '6,127', unit: '页',
      meta: '6,127 页 · 5,759 覆盖', icon: svg('<path d="M4.5 5.5h6.2c.8 0 1.3.5 1.3 1.2v12c0-.7-.5-1.2-1.3-1.2H4.5z"/><path d="M19.5 5.5h-6.2c-.8 0-1.3.5-1.3 1.2v12c0-.7.5-1.2 1.3-1.2h6.2z"/>'),
      graph: {
        nodes: [[-34,-92],[-4,-76],[28,-60],[46,-30],[48,6],[22,24],[-6,0],[-30,-28],[-42,8],[-24,40],[-2,64],[24,44],[46,56],[68,28],[58,-12],[78,-48]],
        edges: [[0,1],[1,2],[2,3],[3,4],[4,5],[5,6],[6,7],[7,8],[8,9],[9,10],[10,11],[11,12],[12,13],[13,14],[14,15],[15,2],[6,4],[7,3],[8,10],[9,12],[10,12]],
        root: 4
      }
    },
    {
      id: 'sources', name: '数据来源', en: 'SOURCES', subtitle: '资料索引', countText: '5,067', unit: '个',
      meta: '5,067 个 · 10,192 索引', icon: svg('<ellipse cx="12" cy="6" rx="7" ry="2.5"/><path d="M5 6v12c0 1.4 3.1 2.5 7 2.5s7-1.1 7-2.5V6"/><path d="M5 12c0 1.4 3.1 2.5 7 2.5s7-1.1 7-2.5"/>'),
      graph: {
        nodes: [[-70,-12],[-48,-38],[-28,-10],[-4,-42],[14,-8],[38,-28],[56,2],[48,32],[20,44],[-6,26],[-34,36],[-58,16]],
        edges: [[0,1],[1,2],[2,3],[3,4],[4,5],[5,6],[6,7],[7,8],[8,9],[9,10],[10,11],[11,0],[4,8]],
        root: 4
      }
    },
    {
      id: 'topics', name: '主题星系', en: 'TOPICS', subtitle: '主题聚类', countText: '23', unit: '个',
      meta: '23 个 · 2 个域', icon: svg('<circle cx="12" cy="12" r="8"/><path d="M15.5 8.5l-2.2 4.8-4.8 2.2 2.2-4.8z"/>'),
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

  /* 聚焦页右侧列表：按资料量排的前 9 个主题 */
  window.KH_TOPICS = [
    { title: '信息化项目审批', meta: '业务文档 · 861 篇 · 14 主题' },
    { title: '信息化项目可研', meta: '业务文档 · 627 篇 · 12 主题' },
    { title: '数字化转型规划', meta: '业务文档 · 579 篇 · 11 主题' },
    { title: '智慧企业建设', meta: '业务文档 · 530 篇 · 10 主题' },
    { title: '网信项目费用编制', meta: '业务文档 · 501 篇 · 9 主题' },
    { title: '转型与安全材料', meta: '业务文档 · 463 篇 · 8 主题' },
    { title: '信息化项目管理', meta: '业务文档 · 426 篇 · 8 主题' },
    { title: '智慧发电建设', meta: '业务文档 · 410 篇 · 7 主题' },
    { title: '智能应用研发', meta: '业务文档 · 330 篇 · 6 主题' }
  ];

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
