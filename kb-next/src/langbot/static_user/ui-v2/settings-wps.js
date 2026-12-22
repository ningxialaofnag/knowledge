/* 系统设置 → WPS同步：授权、自动同步开关、检查间隔、立即同步与上次结果。
   只调用同源 /api/wps/*；不弹窗、不自动进入授权流程。 */
(function () {
  'use strict';
  const $ = (s, root) => (root || document).querySelector(s);
  const esc = v => String(v == null ? '' : v).replace(/[&<>"']/g, c => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  }[c]));

  // A-42：授权链接只允许 https 绝对地址，javascript:/http:/data: 等一律不生成可点链接。
  function safeAuthUrl(raw) {
    try {
      const u = new URL(String(raw == null ? '' : raw).trim());
      return u.protocol === 'https:' ? u.href : '';
    } catch (e) {
      return '';
    }
  }

  let timer = null;
  let loading = false;
  let retryDelay = 0;
  let formDirty = false;
  let authState = '';
  const pending = { save: false, sync: false, cancel: false, auth: false };
  const REQUEST_TIMEOUT_MS = 10000;
  const RETRY_MIN_MS = 2000;
  const RETRY_MAX_MS = 30000;

  async function api(path, options) {
    const opt = Object.assign({ headers: { Accept: 'application/json', 'X-KB-Shell': '1' } }, options || {});
    if (opt.body && !opt.headers['Content-Type']) {
      opt.headers = Object.assign({}, opt.headers, { 'Content-Type': 'application/json' });
    }
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);
    opt.signal = controller.signal;
    try {
      let response;
      try {
        response = await fetch(path, opt);
      } catch (e) {
        if (e && e.name === 'AbortError') throw new Error('请求超时');
        throw e;
      }
      let data = null;
      try { data = await response.json(); } catch (e) { data = null; }
      if (!response.ok) {
        const message = (data && (data.message || data.error)) || ('请求失败（HTTP ' + response.status + '）');
        throw new Error(message);
      }
      return data || {};
    } finally {
      clearTimeout(timeout);
    }
  }

  function setState(id, message, bad) {
    const el = $('#' + id);
    if (!el) return;
    el.textContent = message || '';
    el.style.color = bad ? 'var(--red)' : '';
  }

  function visible() {
    const panel = $('.set-panel[data-set="wps"]');
    return !panel || panel.classList.contains('on');
  }

  function stopPolling() {
    if (timer) {
      clearTimeout(timer);
      timer = null;
    }
  }

  function schedulePolling(data) {
    stopPolling();
    retryDelay = 0;
    if (!visible()) return;
    const auth = data.auth || {};
    const sync = data.sync || {};
    if (sync.running || auth.state === 'waiting') {
      timer = setTimeout(loadWps, auth.state === 'waiting' ? 1500 : 2500);
    }
  }

  function scheduleRetry() {
    stopPolling();
    if (!visible()) {
      retryDelay = 0;
      return;
    }
    retryDelay = retryDelay ? Math.min(retryDelay * 2, RETRY_MAX_MS) : RETRY_MIN_MS;
    timer = setTimeout(loadWps, retryDelay);
  }

  function badge(text, cls) {
    return `<span class="agent-op ${cls || ''}">${esc(text)}</span>`;
  }

  function authBadge(auth) {
    if (auth.state === 'authorized') return badge('已连接', 'ok');
    if (auth.state === 'waiting') return badge('等待浏览器确认', 'warn');
    if (auth.state === 'unavailable') return badge('同步组件未安装', 'bad');
    if (auth.state === 'failed' || auth.state === 'error') return badge('连接异常', 'bad');
    if (auth.state === 'unauthorized') return badge('未连接', '');
    return badge('检查中', '');
  }

  function authText(auth) {
    if (auth.state === 'authorized') return '凭据有效';
    return auth.message || '';
  }

  function fmtSeconds(seconds) {
    const n = Number(seconds || 0);
    if (n <= 0) return '';
    if (n < 60) return n + ' 秒';
    if (n < 3600) return Math.floor(n / 60) + ' 分钟';
    return Math.floor(n / 3600) + ' 小时 ' + Math.floor((n % 3600) / 60) + ' 分';
  }

  function renderAuth(auth) {
    const box = $('#wpsAuth');
    const btn = $('#wpsAuthStart');
    const link = $('#wpsAuthLink');
    const cancel = $('#wpsAuthCancel');
    authState = auth.state || '';
    if (box) {
      const parts = [authBadge(auth)];
      const text = authText(auth);
      if (text) parts.push(`<span>${esc(text)}</span>`);
      if (auth.started_at) parts.push(`<span class="muted">开始：${esc(auth.started_at)}</span>`);
      box.innerHTML = parts.join(' ');
    }
    const waiting = auth.state === 'waiting';
    if (btn) {
      btn.textContent = auth.state === 'authorized' ? '重新授权'
        : (waiting ? '等待浏览器确认…'
          : (auth.state === 'unavailable' ? '同步组件未安装' : '连接 WPS'));
    }
    if (link) {
      const safeUrl = safeAuthUrl(auth.url);
      if (safeUrl) {
        link.href = safeUrl;
        link.setAttribute('rel', 'noopener noreferrer');
        link.removeAttribute('hidden');
        link.style.display = '';
      } else {
        link.setAttribute('hidden', '');
        link.style.display = 'none';
        link.removeAttribute('href');
      }
    }
    if (cancel) {
      if (waiting) {
        cancel.removeAttribute('hidden');
        cancel.style.display = '';
      } else {
        cancel.setAttribute('hidden', '');
        cancel.style.display = 'none';
      }
    }
    updateButtons();
  }

  function renderLast(sync) {
    const box = $('#wpsLast');
    if (!box) return;
    const counts = sync.counts || {};
    if (sync.running) {
      const parts = ['<b>正在同步</b>'];
      if (sync.current) parts.push(esc(sync.current));
      if (sync.started_at) parts.push(`开始：${esc(sync.started_at)}`);
      box.innerHTML = parts.join(' · ');
      return;
    }
    if (!sync.last_status || sync.last_status === 'never') {
      box.textContent = '尚未同步。保存设置后，后台会按检查间隔自动跑第一轮；也可以点“立即同步”。';
      return;
    }
    const statusMap = {
      ok: '完成', failed: '失败', auth_required: '需要重新授权',
      interrupted: '被中断', running: '进行中'
    };
    const parts = [];
    const statusLabel = statusMap[sync.last_status] || sync.last_status;
    const when = sync.last_finished_at || sync.last_run_at || '';
    parts.push(esc(statusLabel) + '：' + esc(when));
    if (sync.last_status === 'ok') {
      parts.push(`扫描 ${counts.files || 0} 个文件 / ${counts.folders || 0} 个目录`);
      parts.push(`新增 ${counts.new || 0} · 更新 ${counts.updated || 0} · 移动 ${counts.moved || 0} · 跳过 ${counts.skipped || 0} · 失败 ${counts.failed || 0}`);
      if (counts.deleted) parts.push(`远端删除 ${counts.deleted}（本地保留）`);
      if (sync.last_reason) parts.push(sync.last_reason === 'auto' ? '自动同步' : '手动同步');
    }
    if (sync.last_error) parts.push(`原因：${esc(sync.last_error)}`);
    box.innerHTML = parts.join('<br>');
    const duration = fmtSeconds(counts.seconds);
    if (duration) box.innerHTML += `<br>耗时：${duration}`;
  }

  function renderStatus(data) {
    const cfg = data.config || {};
    const auth = data.auth || {};
    const sync = data.sync || {};
    const target = data.target || {};
    const box = $('#wpsStatus');
    if (box) {
      const rows = [];
      rows.push(`<div class="agent-line"><div class="grow"><b>连接</b><div>${authBadge(auth)} ${esc(authText(auth))}</div></div></div>`);
      rows.push(`<div class="agent-line"><div class="grow"><b>自动同步</b><div>${cfg.enabled ? `开启，每 ${esc(cfg.interval_minutes)} 分钟检查` : '已关闭（仍可点“立即同步”）'}</div></div></div>`);
      rows.push(`<div class="agent-line"><div class="grow"><b>落点</b><div><code>${esc(target.relative || ('sources/workdocs/' + (cfg.target_dir || 'WPSDCS')))}</code></div></div></div>`);
      if (sync.running) {
        rows.push(`<div class="agent-line"><div class="grow"><b>当前</b><div>${esc(sync.current || '正在同步…')}</div></div></div>`);
      } else if (sync.next_run_at) {
        rows.push(`<div class="agent-line"><div class="grow"><b>下次自动检查</b><div>${esc(sync.next_run_at)}</div></div></div>`);
      }
      box.innerHTML = rows.join('');
    }
    const enabledEl = $('#wpsEnabled');
    const intervalEl = $('#wpsInterval');
    // A-29：用户改过但还没保存时，轮询只更新状态，不覆盖表单；
    // 保存成功后才重新接受服务端回填。
    if (enabledEl && !formDirty) enabledEl.checked = !!cfg.enabled;
    if (intervalEl && !formDirty) intervalEl.value = cfg.interval_minutes || 10;
    const targetEl = $('#wpsTarget');
    if (targetEl) targetEl.textContent = target.label || cfg.target_dir || 'WPSDCS';
    renderAuth(auth);
    renderLast(sync);
  }

  async function loadWps() {
    if (loading) return;
    loading = true;
    updateButtons();
    stopPolling();
    try {
      const data = await api('/api/wps/status');
      renderStatus(data);
      schedulePolling(data);
      setState('wpsState', '');
    } catch (e) {
      setState('wpsState', '读取失败：' + e.message, true);
      scheduleRetry();
    } finally {
      loading = false;
      updateButtons();
    }
  }

  async function saveWpsSettings() {
    if (pending.save) return;
    const enabled = !!($('#wpsEnabled') && $('#wpsEnabled').checked);
    const raw = $('#wpsInterval') ? $('#wpsInterval').value : '';
    const interval = Number(raw);
    if (!Number.isInteger(interval) || interval < 5 || interval > 1440) {
      setState('wpsState', '检查间隔需为 5–1440 的整数分钟', true);
      return;
    }
    pending.save = true;
    updateButtons();
    setState('wpsState', '保存中…');
    try {
      const data = await api('/api/wps/settings', {
        method: 'POST',
        body: JSON.stringify({ enabled, interval_minutes: interval })
      });
      formDirty = false;
      renderStatus(data);
      schedulePolling(data);
      setState('wpsState', '已保存');
    } catch (e) {
      setState('wpsState', '保存失败：' + e.message, true);
    } finally {
      pending.save = false;
      updateButtons();
    }
  }

  async function wpsSyncNow() {
    if (pending.sync) return;
    pending.sync = true;
    updateButtons();
    setState('wpsState', '正在启动同步…');
    try {
      const data = await api('/api/wps/sync', { method: 'POST', body: '{}' });
      if (data.state) renderStatus(data.state);
      setState('wpsState', data.message || '同步已开始');
      if (data.state) schedulePolling(data.state);
    } catch (e) {
      setState('wpsState', e.message || '启动同步失败', true);
    } finally {
      pending.sync = false;
      updateButtons();
    }
  }

  async function wpsStartAuth() {
    if (pending.auth) return;
    pending.auth = true;
    updateButtons();
    setState('wpsAuthState', '正在生成授权链接…');
    try {
      const data = await api('/api/wps/auth/start', { method: 'POST', body: '{}' });
      if (data.state) renderStatus(data.state);
      setState('wpsAuthState', '');
      if (data.state) schedulePolling(data.state);
      else if (data.auth) renderAuth(data.auth);
    } catch (e) {
      setState('wpsAuthState', e.message || '启动授权失败', true);
    } finally {
      pending.auth = false;
      updateButtons();
    }
  }

  async function wpsCancelAuth() {
    if (pending.cancel) return;
    pending.cancel = true;
    updateButtons();
    setState('wpsAuthState', '正在取消…');
    try {
      const data = await api('/api/wps/auth/cancel', { method: 'POST', body: '{}' });
      if (data.state) renderStatus(data.state);
      setState('wpsAuthState', '已取消');
    } catch (e) {
      setState('wpsAuthState', e.message || '取消失败', true);
    } finally {
      pending.cancel = false;
      updateButtons();
    }
  }

  function updateButtons() {
    const save = $('button[onclick="saveWpsSettings()"]');
    const sync = $('button[onclick="wpsSyncNow()"]');
    const refresh = $('button[onclick="loadWps()"]');
    const auth = $('#wpsAuthStart');
    const cancel = $('#wpsAuthCancel');
    if (save) save.disabled = pending.save;
    if (sync) sync.disabled = pending.sync;
    if (refresh) refresh.disabled = loading;
    if (auth) {
      auth.disabled = pending.auth || authState === 'waiting' || authState === 'unavailable';
    }
    if (cancel) cancel.disabled = pending.cancel;
  }

  window.loadWps = loadWps;
  window.saveWpsSettings = saveWpsSettings;
  window.wpsSyncNow = wpsSyncNow;
  window.wpsStartAuth = wpsStartAuth;
  window.wpsCancelAuth = wpsCancelAuth;

  (function bindFormDirty() {
    const enabledEl = $('#wpsEnabled');
    const intervalEl = $('#wpsInterval');
    if (enabledEl) enabledEl.addEventListener('change', () => { formDirty = true; });
    if (intervalEl) {
      intervalEl.addEventListener('input', () => { formDirty = true; });
      intervalEl.addEventListener('change', () => { formDirty = true; });
    }
  })();
})();
