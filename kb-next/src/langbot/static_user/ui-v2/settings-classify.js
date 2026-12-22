/* 系统设置 → 分类设置：一键分类、草稿命名、应用、改名、回滚与体检。
   只调用同源 /api/classify/*；名字只做显示，重名只提示不阻塞。 */
(function () {
  'use strict';
  const $ = (s, root) => (root || document).querySelector(s);
  const esc = v => String(v == null ? '' : v).replace(/[&<>"']/g, c => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  }[c]));
  let timer = null;
  let status = null;

  async function api(path, options) {
    const opt = Object.assign({ headers: { Accept: 'application/json', 'X-KB-Shell': '1' } }, options || {});
    if (opt.body && !opt.headers['Content-Type']) {
      opt.headers = Object.assign({}, opt.headers, { 'Content-Type': 'application/json' });
    }
    const res = await fetch(path, opt);
    let data = null;
    try { data = await res.json(); } catch (e) { data = null; }
    if (!res.ok) throw new Error((data && (data.message || data.error)) || ('请求失败（HTTP ' + res.status + '）'));
    return data || {};
  }

  function setState(msg, bad) {
    const el = $('#clfRunState');
    if (!el) return;
    el.textContent = msg || '';
    el.style.color = bad ? 'var(--red)' : '';
  }

  function visible() {
    const panel = $('.set-panel[data-set="classify"]');
    return !panel || panel.classList.contains('on');
  }

  function dupNames(rows) {
    const m = {};
    rows.forEach(r => { const n = String(r.name || ''); (m[n] = m[n] || []).push(r.id); });
    return Object.keys(m).filter(n => n && m[n].length > 1).reduce((o, n) => { o[n] = m[n]; return o; }, {});
  }

  function dupHint(rows, row, dups) {
    const ids = dups[row.name] || [];
    if (ids.length < 2) return '';
    return '<span class="agent-meta" style="color:var(--orange,#c78200)"> 已有同名星系（' + esc(ids.filter(x => x !== row.id).join('、')) + '）</span>';
  }

  function galaxyTable(rows, scope, dups) {
    if (!rows || !rows.length) return '<div class="empty">还没有星系。</div>';
    let html = '<div class="agent-meta" style="overflow:auto"><table class="set-table" style="width:100%;border-collapse:collapse">' +
      '<thead><tr><th style="text-align:left">名称</th><th>篇数</th><th>AI 原名</th><th style="text-align:left">代表文档</th><th>操作</th></tr></thead><tbody>';
    rows.forEach(r => {
      const key = scope + '_' + r.id;
      html += '<tr>' +
        '<td><input id="clf_name_' + key + '" type="text" maxlength="16" value="' + esc(r.name) + '" style="max-width:150px">' + dupHint(rows, r, dups) +
        (r.fold ? ' <span class="tag">值守 · 默认折叠</span>' : '') +
        (r.carried ? ' <span class="tag">继承旧名</span>' : '') + '</td>' +
        '<td style="text-align:center">' + esc(r.n) + '</td>' +
        '<td style="text-align:center">' + esc(r.name_ai || '') + '</td>' +
        '<td style="font-size:12px;color:var(--muted,#666)">' + esc((r.samples || []).slice(0, 2).join('；')) + '</td>' +
        '<td style="white-space:nowrap">' +
          '<button type="button" class="btn" onclick="clfRename(\'' + esc(r.id) + '\',\'' + scope + '\')">改名</button> ' +
          (r.name_ai && r.name !== r.name_ai
            ? '<button type="button" class="btn" onclick="clfRestore(\'' + esc(r.id) + '\',\'' + scope + '\')">恢复AI原名</button>' : '') +
        '</td></tr>';
    });
    return html + '</tbody></table></div>';
  }

  function render() {
    const s = status || {};
    const run = s.run || {};
    const cur = s.current;
    const draft = s.draft;
    const mechBox = $('#classifyMechanisms');
    if (mechBox) {
      const chosen = s.mechanism || 'fast';
      mechBox.innerHTML = (s.mechanisms || []).map(m =>
        '<label class="check" style="display:block;padding:8px 10px;border:1px solid var(--line,#ddd);border-radius:10px;cursor:pointer">' +
        '<input type="radio" name="clfMech" value="' + esc(m.id) + '"' + (m.id === chosen ? ' checked' : '') + '> <b>' + esc(m.name) + '</b>' +
        '<div class="agent-meta">' + esc(m.desc) + '</div></label>').join('');
    }
    const km = s.k_mode || 'auto';
    document.querySelectorAll('input[name="clfKMode"]').forEach(el => { el.checked = el.value === km; });
    const kInput = $('#clfK');
    if (kInput) {
      kInput.disabled = km !== 'manual';
      if (s.manual_k) kInput.value = s.manual_k;
      if (!kInput.value) kInput.value = s.next_k_hint || 12;
    }
    const hint = $('#clfHint');
    if (hint) hint.textContent = '自动档：' + (s.formula || '') + '；当前按已入库文档规模估算 k≈' + (s.next_k_hint || '-') +
      '。重名只淡提示不拦；空名与超过 16 字拒绝；AI 原名永不覆盖。';
    const rs = $('#clfRunState');
    if (run.running || run.status === 'running') {
      setState((run.message || '正在分类…') + (run.progress ? '（' + Math.round(run.progress * 100) + '%）' : ''));
    } else if (run.status === 'failed') {
      setState(run.message || run.error || '分类失败', true);
    } else if (run.status === 'done') {
      setState(run.message || '完成');
    } else {
      setState('');
    }
    const draftCard = $('#clfDraftCard');
    if (draftCard) {
      draftCard.hidden = !draft;
      const box = $('#clfDraftBody');
      if (box) {
        if (draft) {
          const rows = draft.galaxies || [];
          const dups = dupNames(rows);
          const biz = rows.filter(r => r.kind === 'galaxy');
          const conv = rows.filter(r => r.kind === 'topic');
          box.innerHTML = '<div class="agent-meta">草稿 v' + esc(draft.version) + ' · ' + esc(draft.mechanism) + ' · k=' + esc(draft.k) +
            ' · 对话子类 k=' + esc(draft.dialogue_k) + ' · 生成于 ' + esc(draft.built) + '；尚未应用，星图不变。</div>' +
            '<div class="section-title" style="margin-top:10px"><span class="bar"></span>业务星系（可改显示名）</div>' + galaxyTable(biz, 'draft', dups) +
            '<div class="section-title" style="margin-top:10px"><span class="bar"></span>对话记录 → 子类（' + esc(draft.dialogue && draft.dialogue.n) + ' 个会话）</div>' + galaxyTable(conv, 'draft', dups);
        } else {
          box.innerHTML = '';
        }
      }
    }
    const curCard = $('#clfCurrentCard');
    if (curCard) {
      curCard.hidden = !cur;
      const box = $('#clfCurrentBody');
      if (box) {
        if (cur) {
          const rows = cur.galaxies || [];
          const dups = dupNames(rows);
          const biz = rows.filter(r => r.kind === 'galaxy');
          const conv = rows.filter(r => r.kind === 'topic');
          box.innerHTML = '<div class="agent-meta">当前 v' + esc(cur.version) + ' · ' + esc(cur.mechanism) + ' · k=' + esc(cur.k) +
            ' · 对话子类 k=' + esc(cur.dialogue_k) + ' · ' + esc(cur.docs_total) + ' 篇文档（业务 ' + esc(cur.business_docs) + ' / 对话 ' + esc(cur.dialogue_docs) +
            '）· 生成于 ' + esc(cur.built) + '</div>' +
            (dups && Object.keys(dups).length ? '<div class="agent-note">重名提示：' + esc(Object.keys(dups).join('、')) + '（不拦，可改）</div>' : '') +
            '<div class="section-title" style="margin-top:10px"><span class="bar"></span>业务星系</div>' + galaxyTable(biz, 'current', dups) +
            '<div class="section-title" style="margin-top:10px"><span class="bar"></span>对话记录 → 子类</div>' + galaxyTable(conv, 'current', dups);
        } else {
          box.innerHTML = '';
        }
      }
    }
  }

  async function loadClassify() {
    if (!visible()) return;
    try {
      status = await api('/api/classify/status');
      render();
      await loadHealth();
      await loadHistory();
      const run = (status && status.run) || {};
      clearTimeout(timer);
      if (run.running || run.status === 'running') {
        timer = setTimeout(loadClassify, 1500);
      }
    } catch (e) {
      setState('读取分类状态失败：' + e.message, true);
    }
  }

  async function loadHealth() {
    const card = $('#clfHealthCard');
    const box = $('#clfHealthBody');
    if (!card || !box) return;
    try {
      const h = await api('/api/classify/health');
      card.hidden = !(h && h.ready);
      if (!h || !h.ready) { box.innerHTML = ''; return; }
      const rows = h.rows || [];
      let html = '<div class="agent-meta">v' + esc(h.version) + ' · ' + esc(h.docs_total) + ' 篇文档 · ' + esc(h.galaxies) +
        ' 个星系/子类 · 低置信度 ' + esc((h.pending || {}).count || 0) + ' 篇（阈值 ' + esc((h.pending || {}).threshold || 0.35) + '）</div>' +
        '<div class="agent-meta" style="overflow:auto"><table class="set-table" style="width:100%;border-collapse:collapse">' +
        '<thead><tr><th style="text-align:left">星系</th><th>篇数</th><th>平均置信度</th><th>类型</th></tr></thead><tbody>';
      rows.forEach(r => {
        html += '<tr><td>' + esc(r.name) + '</td><td style="text-align:center">' + esc(r.n) + '</td>' +
          '<td style="text-align:center">' + (r.confidence == null ? '-' : esc(Number(r.confidence).toFixed(3))) + '</td>' +
          '<td style="text-align:center">' + (r.kind === 'topic' ? '对话子类' : '业务星系') + (r.fold ? ' · 折叠' : '') + '</td></tr>';
      });
      box.innerHTML = html + '</tbody></table></div>';
    } catch (e) {
      card.hidden = true;
    }
  }

  async function loadHistory() {
    const card = $('#clfHistoryCard');
    const box = $('#clfHistoryBody');
    if (!card || !box) return;
    try {
      const h = await api('/api/classify/history');
      const rows = h.items || [];
      card.hidden = !rows.length;
      box.innerHTML = rows.map(r => '<div class="agent-meta">' + esc(r.at) + ' · ' + esc(r.action) + ' · v' + esc(r.version || '') +
        (r.k ? ' · k=' + esc(r.k) : '') + '</div>').join('');
    } catch (e) {
      card.hidden = true;
    }
  }

  window.clfRefresh = loadClassify;
  window.clfKModeChange = function () {
    const manual = document.querySelector('input[name="clfKMode"]:checked');
    const kInput = $('#clfK');
    if (kInput) kInput.disabled = !manual || manual.value !== 'manual';
  };
  window.clfRun = async function () {
    const mech = document.querySelector('input[name="clfMech"]:checked');
    const km = document.querySelector('input[name="clfKMode"]:checked');
    const body = { mechanism: mech ? mech.value : 'fast', k_mode: km ? km.value : 'auto' };
    if (body.k_mode === 'manual') body.k = Number(($('#clfK') || {}).value || 0);
    setState('正在启动分类…');
    try {
      await api('/api/classify/run', { method: 'POST', body: JSON.stringify(body) });
      await loadClassify();
    } catch (e) {
      setState(e.message, true);
    }
  };
  let clfApplyBusy = false;
  window.clfApply = async function () {
    if (clfApplyBusy) return;
    if (!confirm('应用这套分类后，星图/层级视图将使用新结果；上一版会保留可回滚。继续？')) return;
    clfApplyBusy = true;
    try {
      await api('/api/classify/apply', { method: 'POST', body: '{}' });
      await loadClassify();
    } catch (e) { setState(e.message, true); }
    finally { clfApplyBusy = false; }
  };
  window.clfDiscard = async function () {
    if (!confirm('放弃草稿？')) return;
    try {
      await api('/api/classify/discard', { method: 'POST', body: '{}' });
      await loadClassify();
    } catch (e) { setState(e.message, true); }
  };
  window.clfSaveDraftNames = async function () {
    const names = {};
    document.querySelectorAll('[id^="clf_name_draft_"]').forEach(el => {
      names[el.id.slice('clf_name_draft_'.length)] = el.value;
    });
    try {
      const r = await api('/api/classify/draft/names', { method: 'POST', body: JSON.stringify({ names }) });
      setState('草稿命名已保存' + ((r.saved || []).some(x => (x.duplicates || []).length) ? '（有重名，只是提示）' : ''));
      await loadClassify();
    } catch (e) { setState(e.message, true); }
  };
  window.clfRename = async function (gid, scope) {
    const el = document.getElementById('clf_name_' + scope + '_' + gid);
    const name = el ? el.value : '';
    try {
      const r = await api('/api/classify/rename', {
        method: 'POST',
        body: JSON.stringify({ galaxy_id: gid, name, draft: scope === 'draft' })
      });
      const dup = (r.duplicates || []).length ? '（已有同名星系，仅提示）' : '';
      setState('已改名：' + (r.galaxy && r.galaxy.name) + dup);
      await loadClassify();
    } catch (e) { setState(e.message, true); }
  };
  window.clfRestore = async function (gid, scope) {
    try {
      await api('/api/classify/restore', {
        method: 'POST',
        body: JSON.stringify({ galaxy_id: gid, draft: scope === 'draft' })
      });
      setState('已恢复 AI 原名');
      await loadClassify();
    } catch (e) { setState(e.message, true); }
  };
  window.clfRollback = async function () {
    if (!confirm('回滚到上一版分类？当前版会进入历史。继续？')) return;
    try {
      await api('/api/classify/rollback', { method: 'POST', body: '{}' });
      await loadClassify();
    } catch (e) { setState(e.message, true); }
  };
  window.loadClassify = loadClassify;
})();
