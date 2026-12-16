/* 知识中枢 · 自动升级入口（主站 / 办公助手共用，不依赖任何页面自己的 JS 全局）
 *
 * 检查由后端后台线程每 10 分钟做一次；本脚本只读取状态并触发检查/升级。
 * 发现新版本后按钮变金色；点开面板可以立即升级或关闭自动升级。
 */
(function () {
  'use strict';

  var ACTIVE = {
    queued: 1, fetching: 1, updating: 1, installing_deps: 1,
    checking: 1, restarting: 1, verifying: 1, rolling_back: 1
  };
  var base = '';
  var data = null;
  var pageVersion = '';
  var pageCommit = '';
  var captured = false;
  var modal = null;
  var modalBody = null;
  var modalFoot = null;
  var modalOpen = false;
  var lastFocus = null;
  var refreshing = false;
  var timer = 0;
  var actionError = '';
  var lastSignature = '';
  var disconnected = false;
  var lastActive = false;
  var booted = false;
  var bootCheckTried = false;
  var applying = false;

  function resolveBase() {
    try { if (typeof KB_BASE === 'string') return KB_BASE; } catch (e) { /* ignore */ }
    try { if (typeof B === 'string') return B; } catch (e) { /* ignore */ }
    var p = location.pathname || '/';
    if (/\/agent\/?$/.test(p)) return p.replace(/\/agent\/?$/, '');
    if (p.charAt(p.length - 1) === '/') return p.slice(0, -1);
    var i = p.lastIndexOf('/');
    return i > 0 ? p.slice(0, i) : '';
  }

  function api(path) {
    return base + path;
  }

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c];
    });
  }

  function $(sel, root) {
    return (root || document).querySelector(sel);
  }

  function shortCommit(s) {
    s = String(s || '');
    return s ? s.slice(0, 12) : '';
  }

  function verTuple(s) {
    var m = String(s || '').match(/^v?(\d+)\.(\d+)\.(\d+)$/);
    return m ? [Number(m[1]), Number(m[2]), Number(m[3])] : null;
  }

  function cmpVersion(a, b) {
    var x = verTuple(a), y = verTuple(b);
    if (!x || !y) return 0;
    for (var i = 0; i < 3; i++) {
      if (x[i] !== y[i]) return x[i] > y[i] ? 1 : -1;
    }
    return 0;
  }

  function isActive(op) {
    return !!(op && ACTIVE[op.state]);
  }

  function settings() {
    return (data && data.settings) || {};
  }

  function check() {
    return (data && data.check) || {};
  }

  function operation() {
    return (data && data.operation) || {};
  }

  function isStale() {
    if (!data || !pageVersion) return false;
    var sv = data.current_version || check().current_version || '';
    var sc = data.current_commit || '';
    if (sv && sv !== pageVersion) return true;
    if (pageCommit && sc && pageCommit !== sc) return true;
    return false;
  }

  function currentVersion() {
    return String((data && data.current_version) || check().current_version || '');
  }

  function latestVersion() {
    return String(check().latest_version || '');
  }

  function computeState() {
    if (!data) return 'loading';
    if (isStale()) return 'stale';
    var chk = check();
    var op = operation();
    if (isActive(op)) return 'updating';
    if (chk.state === 'checking') return 'checking';
    if (chk.state === 'error') return 'error';
    if (op.state === 'failed' &&
        (!chk.remote_commit || op.target_commit === chk.remote_commit)) return 'failed';
    if (chk.update_available) return 'update';
    if (chk.state === 'unsupported') return 'unsupported';
    if (chk.state === 'no_release') return 'no_release';
    if (chk.state === 'local_ahead') return 'ahead';
    if (chk.state === 'up_to_date') return 'ok';
    if (op.state === 'failed') return 'failed';
    return 'idle';
  }

  function labels(key) {
    var chk = check();
    var op = operation();
    var cv = currentVersion();
    var lv = latestVersion();
    var same = chk.version_relation === 'same';
    var sideB = '检查更新', sideS = 'Gitee', topB = '更新';
    if (key === 'loading') { sideB = '读取状态…'; sideS = '稍候'; topB = '…'; }
    else if (key === 'checking') { sideB = '检查更新中…'; sideS = 'Gitee 版本标签'; topB = '检查中'; }
    else if (key === 'update') {
      sideB = same ? '发现更新' : '发现新版本';
      sideS = lv ? ('v' + lv) : 'Gitee';
      topB = '有更新';
    } else if (key === 'updating') {
      sideB = '正在升级…'; sideS = (op.phase || '请稍候'); topB = '升级中';
    } else if (key === 'failed') {
      sideB = '升级失败'; sideS = '点此重试'; topB = '失败';
    } else if (key === 'error') {
      sideB = '检查失败'; sideS = '点此重试'; topB = '失败';
    } else if (key === 'unsupported') {
      sideB = '自动升级不可用'; sideS = '仅源码安装'; topB = '更新';
    } else if (key === 'no_release') {
      sideB = '暂无发布版本'; sideS = 'Gitee 未打 vX.Y.Z 标签'; topB = '更新';
    } else if (key === 'ahead') {
      sideB = '本地领先'; sideS = cv ? ('v' + cv) : ''; topB = '已最新';
    } else if (key === 'ok') {
      sideB = '已是最新'; sideS = cv ? ('v' + cv) : ''; topB = '已最新';
    } else if (key === 'stale') {
      sideB = '已升级'; sideS = '点此刷新'; topB = '刷新';
    } else if (key === 'idle') {
      sideB = '检查更新'; sideS = 'Gitee'; topB = '更新';
    }
    var title = sideB + (sideS ? ' · ' + sideS : '');
    var aria = sideB + (sideS ? '，' + sideS : '');
    if (key === 'update' && chk.can_apply) {
      title = '点击立即升级' + (lv ? ('到 v' + lv) : '');
      aria = title;
    } else if (key === 'failed' && chk.update_available && chk.can_apply) {
      title = '点击重试升级';
      aria = title;
    }
    return { sideB: sideB, sideS: sideS, topB: topB, title: title, aria: aria };
  }

  function renderEntry() {
    var key = computeState();
    var lab = labels(key);
    var nodes = document.querySelectorAll('[data-kb-update]');
    for (var i = 0; i < nodes.length; i++) {
      var el = nodes[i];
      el.dataset.state = key;
      el.setAttribute('title', lab.title);
      el.setAttribute('aria-label', lab.aria);
      if (key === 'updating' || key === 'checking') el.setAttribute('aria-busy', 'true');
      else el.removeAttribute('aria-busy');
      var b = el.querySelector('.kb-upd-txt b');
      var s = el.querySelector('.kb-upd-txt small');
      if (b) b.textContent = el.classList.contains('kb-upd-top') ? lab.topB : lab.sideB;
      if (s) s.textContent = lab.sideS;
    }
  }

  function versionPair() {
    var chk = check();
    var cv = currentVersion() || '?';
    var lv = latestVersion();
    var cc = shortCommit(data && data.current_commit);
    var rc = shortCommit(chk.remote_commit);
    var newCls = chk.update_available ? ' is-new' : '';
    var sameCls = chk.update_available && chk.version_relation === 'same';
    var latestName = lv ? ('v' + lv) : '—';
    var latestSub = chk.latest_tag ? ('Gitee 标签 ' + chk.latest_tag) : 'Gitee 版本';
    if (sameCls) latestSub = '同版本的新发布 · ' + (chk.latest_tag || '');
    if (rc) latestSub += ' · ' + rc;
    return '' +
      '<div class="kbu-pair">' +
        '<div class="kbu-ver"><small>当前运行</small><b>v' + esc(cv) + '</b><span>' +
          (cc ? ('提交 ' + esc(cc)) : '当前版本') + '</span></div>' +
        '<div class="kbu-ver' + newCls + '"><small>Gitee 最新发布</small><b>' + esc(latestName) + '</b><span>' +
          esc(latestSub) + '</span></div>' +
      '</div>';
  }

  function notesBlock() {
    var chk = check();
    if (!chk.latest_version) return '';
    var notes = String(chk.release_notes || '').trim();
    var html = '<div class="kbu-notes-hd"><span>版本说明</span><span>' + esc(chk.latest_tag || '') + '</span></div>';
    if (notes) html += '<div class="kbu-notes">' + esc(notes) + '</div>';
    else html += '<div class="kbu-notes">Gitee 上没有这个版本的变更说明。</div>';
    if (chk.commit_subject) {
      html += '<div class="kbu-meta">最新提交：' + esc(chk.commit_subject) + '</div>';
    }
    return html;
  }

  function autoBlock() {
    var st = settings();
    var grace = Number((data && data.auto_grace_seconds) || 600);
    var minutes = Math.max(1, Math.round(grace / 60));
    var checked = st.auto_apply ? ' checked' : '';
    return '' +
      '<label class="kbu-auto">' +
        '<input type="checkbox" id="kbuAuto"' + checked + '>' +
        '<span><b>自动升级</b>' +
          '<small>发现新版本后，按钮先亮起提醒；' + minutes +
          ' 分钟内没处理就会自动安装并重启服务。关闭后只在点按钮时升级。</small></span>' +
      '</label>';
  }

  function failedBlock() {
    var op = operation();
    if (op.state !== 'failed') return '';
    var err = op.error || '升级没有完成';
    var html = '<div class="kbu-alert err">' + esc(err) + '</div>';
    if (op.rollback_message) {
      html += '<div class="kbu-meta">回滚结果：' + esc(op.rollback_message) + '</div>';
    }
    if (op.log_tail) html += '<pre class="kbu-log">' + esc(op.log_tail) + '</pre>';
    return html;
  }

  function modalBodyHTML() {
    if (!data) return '<div class="kbu-progress"><span class="spin"></span><span>正在读取更新状态…</span></div>';
    var key = computeState();
    var chk = check();
    var op = operation();
    var st = settings();
    var lv = latestVersion();
    var html = '';

    if (disconnected) {
      html += '<div class="kbu-alert warn">服务正在重启或暂时连不上，正在自动重试…</div>';
    }
    html += versionPair();

    if (key === 'stale') {
      html += '<div class="kbu-alert ok">系统已升级到 v' + esc(currentVersion()) +
              '，刷新页面后加载新界面。当前页面仍在用旧版脚本。</div>';
    } else if (key === 'updating') {
      html += '<div class="kbu-progress"><span class="spin"></span><div><b>' +
              esc(op.phase || '正在升级') + '</b><small>' + esc(op.message || '') + '</small></div></div>';
      html += '<p class="kbu-note">升级期间服务会重启，本页面不会自动刷新，也不会丢掉你已经打开的内容；' +
              '完成后按钮会变成“已升级，点此刷新”。</p>';
      if (chk.release_notes) html += notesBlock();
    } else if (key === 'checking') {
      html += '<div class="kbu-progress"><span class="spin"></span><div><b>正在检查更新</b>' +
              '<small>只会读取 Gitee 的版本标签，不会改代码。</small></div></div>';
    } else if (key === 'unsupported') {
      html += '<div class="kbu-alert warn">' + esc(chk.reason || '当前安装方式不支持自动升级') + '</div>';
      html += '<p class="kbu-note">自动升级目前只支持从 Gitee 克隆的源码安装。安装包 / 应用中心版本请走对应的升级渠道。</p>';
    } else if (key === 'no_release') {
      html += '<div class="kbu-alert warn">' + esc(chk.reason || 'Gitee 上还没有版本标签') + '</div>';
    } else if (key === 'error') {
      html += '<div class="kbu-alert err">检查更新失败：' + esc(chk.error || '未知错误') + '</div>';
      if (chk.checked_at_text) html += '<p class="kbu-note">上次成功检查：' + esc(chk.checked_at_text) + '</p>';
    } else if (key === 'ahead') {
      var cmp = cmpVersion(currentVersion(), latestVersion());
      if (cmp > 0) {
        html += '<div class="kbu-alert ok">当前本地版本 v' + esc(currentVersion()) +
                ' 高于 Gitee 最新发布 v' + esc(latestVersion() || '?') +
                '，没有可升级的版本（本地可能领先于已发布版本）。</div>';
      } else {
        html += '<div class="kbu-alert ok">当前版本 v' + esc(currentVersion()) +
                ' 与 Gitee 最新发布相同，但本地有 Gitee 尚未包含的提交（本地领先）。</div>';
      }
    } else if (key === 'ok') {
      html += '<div class="kbu-alert ok">当前已是最新版本。Gitee 最新发布：' +
              (latestVersion() ? ('v' + esc(latestVersion())) : '—') + '</div>';
    } else if (key === 'update') {
      var same = chk.version_relation === 'same';
      var msg;
      if (!chk.can_apply) {
        html += '<div class="kbu-alert warn">' + esc(chk.blocked_reason || '当前不能自动升级') + '</div>';
      }
      if (st.auto_apply && data.auto_due_at) {
        var left = Math.max(0, Math.round(Number(data.auto_due_at) - Number(data.now || 0)));
        msg = (same ? '发现 Gitee 发布的新提交（版本号未变）。' : ('发现新版本 v' + lv + '。')) +
          (chk.can_apply
            ? ('自动升级已开启，' + (left > 0 ? ('约 ' + Math.ceil(left / 60) + ' 分钟后') : '即将') +
               '自动安装并重启服务；也可立即升级。')
            : '');
      } else {
        msg = (same ? '发现 Gitee 发布的新提交（版本号未变）。' : ('发现新版本 v' + lv + '。')) +
          (chk.can_apply ? '点击“立即升级”安装并重启；升级只换代码，不动知识库数据。' : '');
      }
      html += '<div class="kbu-alert ' + (chk.can_apply ? 'ok' : 'warn') + '">' + esc(msg) + '</div>';
      html += notesBlock();
    } else if (key === 'failed') {
      html += failedBlock();
      if (chk.update_available) {
        html += '<p class="kbu-note">' + (chk.can_apply
          ? '目标版本仍在，可以重新点“立即升级”再试一次。'
          : esc(chk.blocked_reason || '')) + '</p>';
        html += notesBlock();
      }
    } else if (key === 'loading') {
      html += '<div class="kbu-progress"><span class="spin"></span><span>正在读取更新状态…</span></div>';
    } else {
      html += '<p class="kbu-note">还没有检查过更新，点“重新检查”看看 Gitee 上有没有新版本。</p>';
    }

    if (chk.checked_at_text || chk.error) {
      var meta = [];
      if (chk.checked_at_text) meta.push('上次检查 ' + chk.checked_at_text);
      if (data.check_interval_seconds) meta.push('每 ' + Math.round(data.check_interval_seconds / 60) + ' 分钟自动检查');
      if (chk.latest_tag) meta.push('来源 Gitee · ' + chk.latest_tag);
      if (meta.length) html += '<div class="kbu-meta">' + esc(meta.join(' · ')) + '</div>';
    }
    if (chk.supported || chk.mode === 'git') html += autoBlock();

    if (actionError) html += '<div class="kbu-alert err">' + esc(actionError) + '</div>';
    return html;
  }

  function modalFootHTML() {
    if (!data) return '<button class="kbu-btn" data-kbu-action="close" type="button">关闭</button>';
    var key = computeState();
    var chk = check();
    var op = operation();
    var html = '';
    if (key === 'stale') {
      html += '<button class="kbu-btn primary" data-kbu-action="reload" type="button">刷新页面</button>';
    } else {
      var busy = (key === 'checking' || isActive(op));
      html += '<button class="kbu-btn" data-kbu-action="check" type="button"' +
              (busy ? ' disabled' : '') + '>' + (key === 'checking' ? '检查中…' : '重新检查') + '</button>';
      if (chk.state === 'update_available' && chk.can_apply && !busy) {
        var ver = latestVersion();
        html += '<button class="kbu-btn primary" data-kbu-action="apply" type="button">立即升级' +
                (ver ? (' v' + esc(ver)) : '') + '</button>';
      }
    }
    html += '<button class="kbu-btn" data-kbu-action="close" type="button">关闭</button>';
    return html;
  }

  function ensureModal() {
    if (modal) return;
    modal = document.createElement('div');
    modal.className = 'kbu-mask';
    modal.setAttribute('aria-hidden', 'true');
    modal.innerHTML =
      '<div class="kbu-modal" role="dialog" aria-modal="true" aria-labelledby="kbuModalTitle">' +
        '<div class="kbu-hd"><h3 id="kbuModalTitle">系统更新</h3>' +
        '<button class="kbu-x" type="button" data-kbu-action="close" aria-label="关闭">×</button></div>' +
        '<div class="kbu-body"></div><div class="kbu-ft"></div>' +
      '</div>';
    document.body.appendChild(modal);
    modalBody = modal.querySelector('.kbu-body');
    modalFoot = modal.querySelector('.kbu-ft');
    modal.addEventListener('click', function (e) {
      if (e.target === modal) { closeModal(); return; }
      var btn = e.target.closest('[data-kbu-action]');
      if (!btn || btn.disabled) return;
      var act = btn.getAttribute('data-kbu-action');
      if (act === 'close') closeModal();
      else if (act === 'reload') location.reload();
      else if (act === 'check') doCheck();
      else if (act === 'apply') doApply();
    });
    modal.addEventListener('change', function (e) {
      if (e.target && e.target.id === 'kbuAuto') {
        var want = !!e.target.checked;
        saveAuto(want).catch(function (err) {
          e.target.checked = !want;
          actionError = err.message || String(err);
          renderModal(true);
        });
      }
    });
  }

  function renderModal(force) {
    if (!modalOpen) return;
    ensureModal();
    var key = computeState();
    var chk = check();
    var op = operation();
    var sig = [key, currentVersion(), latestVersion(), chk.checked_at, chk.updated_at,
               chk.error, chk.release_notes, chk.can_apply, chk.blocked_reason,
               op.id, op.state, op.phase, op.message, op.error, op.result_version,
               op.rollback_message, JSON.stringify(settings()), data && data.auto_due_at,
               actionError, disconnected, pageVersion].join('|');
    if (!force && sig === lastSignature) return;
    lastSignature = sig;
    var scroll = modalBody ? modalBody.scrollTop : 0;
    modalBody.innerHTML = modalBodyHTML();
    modalFoot.innerHTML = modalFootHTML();
    if (modalBody) modalBody.scrollTop = scroll;
  }

  function openModal(skipRefresh) {
    if (isStale()) { location.reload(); return; }
    actionError = '';
    ensureModal();
    modalOpen = true;
    lastFocus = document.activeElement;
    modal.classList.add('show');
    modal.setAttribute('aria-hidden', 'false');
    renderModal(true);
    var x = modal.querySelector('.kbu-x');
    if (x) setTimeout(function () { x.focus(); }, 30);
    if (!skipRefresh && !refreshing) refresh();
  }

  function closeModal() {
    if (!modal || !modalOpen) return;
    modalOpen = false;
    modal.classList.remove('show');
    modal.setAttribute('aria-hidden', 'true');
    if (lastFocus && lastFocus.focus) {
      try { lastFocus.focus(); } catch (e) { /* ignore */ }
    }
  }

  async function req(path, opts) {
    var r = await fetch(api(path), Object.assign({ credentials: 'same-origin' }, opts || {}));
    var d = null;
    try { d = await r.json(); } catch (e) {
      throw new Error('服务器回包异常（HTTP ' + r.status + '）');
    }
    if (!r.ok || (d && d.ok === false)) throw new Error((d && d.error) || ('HTTP ' + r.status));
    return d;
  }

  async function post(path, body) {
    return req(path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Requested-With': 'kb-update' },
      body: JSON.stringify(body || {})
    });
  }

  async function doCheck() {
    actionError = '';
    renderModal();
    try {
      await post('/api/update/check', {});
      ensureModal();
      data = data || {};
      // 让界面立即显示 checking（下一条状态接口会给出真实进度）
      schedule(300);
    } catch (e) {
      actionError = e.message || String(e);
      renderModal(true);
    }
  }

  async function doApply() {
    if (applying || check().state !== 'update_available' || !check().can_apply) return;
    applying = true;
    actionError = '';
    try {
      var res = await post('/api/update/apply', { confirm: true });
      if (res && res.ok) {
        data = res;
        renderEntry();
        renderModal(true);
        schedule(1500);
      } else {
        throw new Error('升级没有启动');
      }
    } catch (e) {
      actionError = e.message || String(e);
      renderModal(true);
      schedule(1500);
    } finally {
      applying = false;
    }
  }

  async function saveAuto(want) {
    actionError = '';
    await post('/api/update/settings', { auto_apply: !!want });
    if (!data) data = {};
    data.settings = Object.assign({}, settings(), { auto_apply: !!want });
    await refresh();
    renderModal(true);
  }

  function nextDelay() {
    var key = computeState();
    if (key === 'updating' || key === 'checking') return 1500;
    if (disconnected) return 2500;
    if (modalOpen) return 5000;
    if (key === 'update' && settings().auto_apply) return 10000;
    return 60000;
  }

  function schedule(ms) {
    clearTimeout(timer);
    timer = setTimeout(function () { refresh(); }, ms);
  }

  async function refresh() {
    if (refreshing) return;
    refreshing = true;
    try {
      var d = await req('/api/update/status', { cache: 'no-store' });
      data = d;
      disconnected = false;
      lastActive = isActive(operation());
      actionError = '';
      renderEntry();
      if (modalOpen) renderModal(false);
      // 页面打开时若状态已超过 1 分钟，顺手踢一次 Gitee 检查；本页只踢一次。
      // 已知有更新时不踢，避免把金色按钮暂时切回“检查中”。
      if (!bootCheckTried && data && !isActive(operation()) &&
          check().state !== 'checking' && check().state !== 'unsupported' &&
          !check().update_available) {
        var lastAttempt = Math.max(Number(check().last_attempt_at || 0),
                                   Number(check().checked_at || 0));
        var nowSec = Number(data.now || (Date.now() / 1000));
        if (!lastAttempt || nowSec - lastAttempt > 60) {
          bootCheckTried = true;
          doCheck();
        }
      }
    } catch (e) {
      disconnected = true;
      if (modalOpen) renderModal(false);
      // 更新重启时这里会连续失败几次；按钮保留“正在升级”，其余情况显示连接错误
      if (!lastActive) {
        if (!data) data = {};
      }
    } finally {
      refreshing = false;
      schedule(nextDelay());
    }
  }

  async function capturePageVersion() {
    try {
      var d = await req('/api/version', { cache: 'no-store' });
      if (d && d.version && !captured) {
        captured = true;
        pageVersion = String(d.version);
        pageCommit = String(d.commit || '');
      }
    } catch (e) { /* 老版本或服务正在重启：稍后以状态接口为准 */ }
  }

  function onEntryClick() {
    var key = computeState();
    if (key === 'stale') { location.reload(); return; }
    // 有更新时，点一下就拉取并重启；先打开进度面板，避免用户不知道在动。
    if ((key === 'update' ||
         (key === 'failed' && check().state === 'update_available')) &&
        check().can_apply) {
      openModal(true);
      doApply();
      return;
    }
    openModal();
    if (data && !check().checked_at && !isActive(operation()) &&
        check().state !== 'checking' && check().state !== 'unsupported') {
      doCheck();
    }
  }

  function boot() {
    if (booted) return;
    booted = true;
    base = resolveBase();
    var nodes = document.querySelectorAll('[data-kb-update]');
    for (var i = 0; i < nodes.length; i++) {
      nodes[i].addEventListener('click', onEntryClick);
    }
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && modalOpen) closeModal();
    });
    document.addEventListener('visibilitychange', function () {
      if (!document.hidden) schedule(100);
    });
    window.addEventListener('focus', function () { schedule(150); });
    capturePageVersion().then(function () {
      refresh();
    });
  }

  window.KBUpdate = { open: openModal, close: closeModal, refresh: refresh };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }
})();
