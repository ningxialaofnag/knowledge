/* 第 17 步：系统设置 → 智能体（17A：模型 / 对话助手 / 渠道）。
   只调用 /api/product/settings/* 与产品模型/渠道 API；不打开 /admin，不加载 React。 */
(function () {
  'use strict';
  const $ = (s, root) => (root || document).querySelector(s);
  const $$ = (s, root) => Array.from((root || document).querySelectorAll(s));
  const esc = v => String(v == null ? '' : v).replace(/[&<>"']/g, c => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  }[c]));

  const S = {
    providers: [], models: [], defaultModel: '',
    editingProvider: '', chat: null,
    channels: null, qrSession: '', qrTimer: null
  };

  async function api(path, options) {
    const opts = Object.assign({ headers: { Accept: 'application/json' } }, options || {});
    if (opts.body && !opts.headers['Content-Type']) {
      opts.headers = Object.assign({}, opts.headers, { 'Content-Type': 'application/json' });
    }
    const r = await fetch(path, opts);
    let data = null;
    try { data = await r.json(); } catch (e) { data = null; }
    if (!r.ok) {
      const msg = (data && (data.message || data.error)) || ('请求失败（HTTP ' + r.status + '）');
      throw new Error(msg);
    }
    return data;
  }

  function setState(id, msg, cls) {
    const el = $('#' + id);
    if (!el) return;
    el.textContent = msg || '';
    el.className = 'state' + (cls ? ' ' + cls : '');
  }

  function option(value, label, selected) {
    return `<option value="${esc(value)}"${selected ? ' selected' : ''}>${esc(label)}</option>`;
  }

  /* ------------------------------------------------------------------ 模型 */
  function providerName(uuid) {
    const row = S.providers.find(x => x.uuid === uuid);
    return row ? row.name : uuid;
  }

  function renderProviders() {
    const box = $('#agentProviders');
    if (!box) return;
    const count = $('#agentProviderCount');
    if (count) count.textContent = S.providers.length ? `· ${S.providers.length} 个` : '';
    box.innerHTML = S.providers.length ? S.providers.map(p => `
      <div class="agent-line">
        <div class="grow">
          <b>${esc(p.name || '未命名')}</b>
          <div class="agent-code">${esc(p.requester || '')}${p.base_url ? ' · ' + esc(p.base_url) : ''}</div>
        </div>
        <span class="agent-op ${p.api_key_set ? 'ok' : 'bad'}">${p.api_key_set ? 'Key 已设置' : '未设置 Key'}</span>
        <button type="button" class="btn sm" onclick="agentEditProvider('${esc(p.uuid)}')">编辑</button>
        <button type="button" class="btn sm" onclick="agentDeleteProvider('${esc(p.uuid)}')">删除</button>
      </div>`).join('') : '<div class="empty">还没有 Provider。先添加一个兼容 OpenAI/DeepSeek 的 Provider。</div>';
    const select = $('#agentModelProvider');
    if (select) select.innerHTML = S.providers.length
      ? S.providers.map(p => option(p.uuid, p.name || p.uuid, false)).join('')
      : '<option value="">（先添加 Provider）</option>';
  }

  function renderModels() {
    const box = $('#agentModels');
    if (!box) return;
    box.innerHTML = S.models.length ? S.models.map(m => {
      const levels = ['provider_default', 'disabled', 'low', 'medium', 'high'];
      const current = (m.reasoning_config || {}).level || 'provider_default';
      return `
      <div class="agent-line">
        <div class="grow">
          <b>${esc(m.name || m.uuid)}</b>
          <div class="agent-code">${esc(providerName(m.provider_uuid))}${m.context_length ? ' · 上下文 ' + esc(m.context_length) : ''}</div>
        </div>
        ${m.is_default ? '<span class="agent-op ok">默认</span>' : ''}
        <select aria-label="思考档位" onchange="agentSetReasoning('${esc(m.uuid)}', this.value)" style="padding:5px 8px;border-radius:8px;border:1px solid var(--line);background:var(--card2);color:var(--txt);font-size:11px">
          ${levels.map(l => option(l, l === 'provider_default' ? '默认思考' : l, l === current)).join('')}
        </select>
        <button type="button" class="btn sm" onclick="agentTestModel('${esc(m.uuid)}')">测试</button>
        <button type="button" class="btn sm" onclick="agentSetDefaultTo('${esc(m.uuid)}')">设为默认</button>
        <button type="button" class="btn sm" onclick="agentDeleteModel('${esc(m.uuid)}')">删除</button>
      </div>`;
    }).join('') : '<div class="empty">还没有模型。先在 Provider 下添加一个模型。</div>';
    const select = $('#agentDefaultModel');
    if (select) {
      select.innerHTML = S.models.length
        ? S.models.map(m => option(m.uuid, m.name + (m.is_default ? '（当前默认）' : ''), m.uuid === S.defaultModel)).join('')
        : '<option value="">（无模型）</option>';
    }
    const chatSelect = $('#agentChatModel');
    if (chatSelect && S.chat) {
      chatSelect.innerHTML = '<option value="">跟随工作区默认</option>' + S.models.map(m => option(m.uuid, m.name, m.uuid === S.chat.model_uuid)).join('');
    }
  }

  function renderProjection(metaData) {
    const box = $('#agentProjection');
    if (!box) return;
    const meta = metaData || {};
    const sha = meta.legacy_worker_projection_sha256 || '';
    const model = meta.legacy_worker_default_model || '';
    box.innerHTML = sha
      ? `旧 worker 投影已生成：<span class="agent-code">${esc(String(sha).slice(0, 16))}…</span>${model ? ' · 默认模型 ' + esc(model) : ''}`
      : '还没有旧 worker 投影。添加默认模型并保存后会单向生成；旧 worker 仍读取自己的 models.json/system.json。';
  }

  async function loadAgentModel() {
    setState('agentModelReload', '读取中…');
    try {
      const [providers, models, schema] = await Promise.all([
        api('/api/product/settings/models/providers'),
        api('/api/product/settings/models/llm'),
        api('/api/product/settings/schema')
      ]);
      S.providers = providers.providers || [];
      S.models = models.models || [];
      S.defaultModel = models.default_model_uuid || '';
      renderProviders();
      renderModels();
      renderProjection(schema.meta);
      setState('agentModelReload', '已载入');
    } catch (e) {
      setState('agentModelReload', '读取失败：' + e.message);
      $('#agentProviders').innerHTML = `<div class="empty">读取 Provider 失败：${esc(e.message)}</div>`;
      $('#agentModels').innerHTML = `<div class="empty">读取模型失败：${esc(e.message)}</div>`;
    }
  }

  function agentResetProvider() {
    S.editingProvider = '';
    ['agentProvName', 'agentProvRequester', 'agentProvBase', 'agentProvKey'].forEach(id => {
      const el = $('#' + id); if (el) el.value = '';
    });
    setState('agentProvState', '');
  }

  function agentEditProvider(uuid) {
    const p = S.providers.find(x => x.uuid === uuid);
    if (!p) return;
    S.editingProvider = uuid;
    $('#agentProvName').value = p.name || '';
    $('#agentProvRequester').value = p.requester || '';
    $('#agentProvBase').value = p.base_url || '';
    $('#agentProvKey').value = '';
    setState('agentProvState', '正在编辑 ' + (p.name || uuid) + '；Key 留空表示保留原值');
  }

  async function agentSaveProvider() {
    const payload = {
      name: ($('#agentProvName').value || '').trim(),
      requester: ($('#agentProvRequester').value || '').trim(),
      base_url: ($('#agentProvBase').value || '').trim()
    };
    const key = ($('#agentProvKey').value || '').trim();
    if (!payload.name || !payload.requester) {
      setState('agentProvState', '名称和 Requester 不能为空');
      return;
    }
    if (key) payload.api_keys = [key];
    setState('agentProvState', '保存中…');
    try {
      if (S.editingProvider) {
        await api('/api/product/settings/models/providers/' + encodeURIComponent(S.editingProvider), {
          method: 'PUT', body: JSON.stringify(payload)
        });
      } else {
        await api('/api/product/settings/models/providers', { method: 'POST', body: JSON.stringify(payload) });
      }
      agentResetProvider();
      await loadAgentModel();
      setState('agentProvState', 'Provider 已保存');
    } catch (e) { setState('agentProvState', '保存失败：' + e.message); }
  }

  async function agentDeleteProvider(uuid) {
    if (!window.confirm('删除这个 Provider？下面挂着的模型不会自动删除。')) return;
    setState('agentProvState', '删除中…');
    try {
      await api('/api/product/settings/models/providers/' + encodeURIComponent(uuid), { method: 'DELETE' });
      await loadAgentModel();
      setState('agentProvState', 'Provider 已删除');
    } catch (e) { setState('agentProvState', '删除失败：' + e.message); }
  }

  async function agentSaveModel() {
    const provider = ($('#agentModelProvider').value || '').trim();
    const name = ($('#agentModelName').value || '').trim();
    if (!provider || !name) { setState('agentModelState', 'Provider 和模型名称不能为空'); return; }
    const abilities = [];
    if ($('#agentModelFunc').checked) abilities.push('func_call');
    if ($('#agentModelVision').checked) abilities.push('vision');
    const payload = {
      provider_uuid: provider,
      name,
      abilities,
      reasoning_config: { level: ($('#agentModelReasoning').value || 'provider_default') }
    };
    setState('agentModelState', '保存中…');
    try {
      await api('/api/product/settings/models/llm', { method: 'POST', body: JSON.stringify(payload) });
      $('#agentModelName').value = '';
      await loadAgentModel();
      setState('agentModelState', '模型已保存');
    } catch (e) { setState('agentModelState', '保存失败：' + e.message); }
  }

  async function agentTestModel(uuid) {
    setState('agentModelReload', '正在测试模型连通性…');
    try {
      await api('/api/product/settings/models/llm/' + encodeURIComponent(uuid) + '/test', { method: 'POST', body: '{}' });
      setState('agentModelReload', '模型测试通过');
    } catch (e) { setState('agentModelReload', '模型测试失败：' + e.message); }
  }

  async function agentSetDefault() {
    const select = $('#agentDefaultModel');
    await agentSetDefaultTo(select ? select.value : '');
  }

  async function agentSetDefaultTo(uuid) {
    if (!uuid) { setState('agentModelReload', '先选择一个模型'); return; }
    setState('agentModelReload', '保存默认模型…');
    try {
      await api('/api/product/settings/models/default', { method: 'PUT', body: JSON.stringify({ model_uuid: uuid }) });
      await loadAgentModel();
      setState('agentModelReload', '默认模型已保存');
    } catch (e) { setState('agentModelReload', '保存默认模型失败：' + e.message); }
  }

  async function agentSetReasoning(uuid, level) {
    setState('agentModelReload', '保存思考档位…');
    try {
      await api('/api/product/settings/models/llm/' + encodeURIComponent(uuid), {
        method: 'PUT', body: JSON.stringify({ reasoning_config: { level } })
      });
      await loadAgentModel();
      setState('agentModelReload', '思考档位已保存');
    } catch (e) { setState('agentModelReload', '保存思考档位失败：' + e.message); }
  }

  async function agentDeleteModel(uuid) {
    if (!window.confirm('删除这个模型？引用它的对话/角色会需要重新选择模型。')) return;
    setState('agentModelReload', '删除中…');
    try {
      await api('/api/product/settings/models/llm/' + encodeURIComponent(uuid), { method: 'DELETE' });
      await loadAgentModel();
      setState('agentModelReload', '模型已删除');
    } catch (e) { setState('agentModelReload', '删除失败：' + e.message); }
  }

  /* ------------------------------------------------------------------ 对话助手 */
  function renderChatTools(available, selected) {
    const box = $('#agentChatTools');
    if (!box) return;
    const chosen = new Set(selected || []);
    const names = Array.from(new Set([...(available || []), ...(selected || [])])).sort();
    box.innerHTML = names.length ? names.map(name => `
      <label><input type="checkbox" class="agent-chat-tool" value="${esc(name)}"${chosen.has(name) ? ' checked' : ''}> ${esc(name)}</label>
    `).join('') : '<div class="empty">没有可选工具</div>';
  }

  async function loadAgentChat() {
    setState('agentChatState', '读取中…');
    try {
      const [chat, models] = await Promise.all([
        api('/api/product/settings/chat-agent'),
        api('/api/product/settings/models/llm')
      ]);
      S.chat = chat;
      if (!S.models.length) S.models = models.models || [];
      $('#agentChatPrompt').value = chat.instructions || '';
      const select = $('#agentChatModel');
      if (select) {
        select.innerHTML = '<option value="">跟随工作区默认</option>' + S.models.map(m => option(m.uuid, m.name, m.uuid === chat.model_uuid)).join('');
      }
      renderChatTools(chat.available_tools || [], chat.tools || []);
      $('#agentChatIterations').value = chat.max_tool_iterations == null ? 100 : chat.max_tool_iterations;
      $('#agentChatTimeout').value = chat.timeout_seconds == null ? 300 : chat.timeout_seconds;
      const ctx = chat.context || {};
      $('#agentChatWindow').value = ctx.window_tokens == null ? 200000 : ctx.window_tokens;
      $('#agentChatReserve').value = ctx.reserve_tokens == null ? 16384 : ctx.reserve_tokens;
      $('#agentChatRecent').value = ctx.keep_recent_tokens == null ? 20000 : ctx.keep_recent_tokens;
      $('#agentChatSummary').value = ctx.summary_tokens == null ? 8000 : ctx.summary_tokens;
      setState('agentChatState', '已载入');
    } catch (e) {
      setState('agentChatState', '读取失败：' + e.message);
    }
  }

  function numValue(id, label) {
    const el = $('#' + id);
    const raw = el ? String(el.value || '').trim() : '';
    const n = Number(raw);
    if (raw === '' || !Number.isFinite(n)) throw new Error(label + ' 必须是数字');
    return n;
  }

  async function saveAgentChat() {
    let payload;
    try {
      payload = {
        instructions: ($('#agentChatPrompt').value || '').trim(),
        model_uuid: ($('#agentChatModel').value || ''),
        tools: $$('.agent-chat-tool:checked').map(x => x.value),
        max_tool_iterations: numValue('agentChatIterations', '最大工具轮数'),
        timeout_seconds: numValue('agentChatTimeout', '超时'),
        context: {
          window_tokens: numValue('agentChatWindow', '窗口 tokens'),
          reserve_tokens: numValue('agentChatReserve', '输出保留 tokens'),
          keep_recent_tokens: numValue('agentChatRecent', '最近上下文 tokens'),
          summary_tokens: numValue('agentChatSummary', '摘要 tokens')
        }
      };
    } catch (e) { setState('agentChatState', e.message); return; }
    if (!payload.instructions) { setState('agentChatState', '提示词不能为空'); return; }
    setState('agentChatState', '保存中…');
    try {
      await api('/api/product/settings/chat-agent', { method: 'PUT', body: JSON.stringify(payload) });
      await loadAgentChat();
      setState('agentChatState', '对话助手已保存');
    } catch (e) { setState('agentChatState', '保存失败：' + e.message); }
  }

  async function testAgentChat() {
    const select = $('#agentChatModel');
    setState('agentChatState', '正在测试模型连通性…');
    try {
      await api('/api/product/settings/chat-agent/test', {
        method: 'POST', body: JSON.stringify({ model_uuid: select ? select.value : '' })
      });
      setState('agentChatState', '模型测试通过（未保存未提交的改动）');
    } catch (e) { setState('agentChatState', '测试失败：' + e.message); }
  }

  /* ------------------------------------------------------------------ 渠道 */
  function renderChannels(channels) {
    const box = $('#agentChannels');
    if (!box) return;
    const labels = { running: '运行中', enabled_not_running: '已启用未运行', disabled: '已停用' };
    box.innerHTML = channels.length ? channels.map(c => `
      <div class="agent-line">
        <div class="grow">
          <b>${esc(c.name || '微信')}</b>
          <div class="agent-code">${esc(c.platform || '')} · ${esc(c.account_id || '未登录')} · ${esc(c.base_url || '')}</div>
          <div class="agent-meta">${c.runtime && c.runtime.running ? '轮询运行中' : '轮询未运行'}${c.runtime && c.runtime.reason ? '（' + esc(c.runtime.reason) + '）' : ''} · 白名单 ${Number(c.allowlist_count || 0)} 人</div>
        </div>
        <span class="agent-op ${c.status === 'running' ? 'ok' : (c.enabled ? 'warn' : '')}">${esc(labels[c.status] || c.status || '未知')}</span>
        ${c.enabled
          ? `<button type="button" class="btn sm" onclick="agentToggleChannel('${esc(c.uuid)}', false)">停用</button>`
          : `<button type="button" class="btn sm" onclick="agentToggleChannel('${esc(c.uuid)}', true)">启用</button>`}
      </div>`).join('') : '<div class="empty">还没有微信渠道。点“微信扫码登录”添加。</div>';
  }

  function renderLogs(logs) {
    const box = $('#agentInboundLogs');
    if (!box) return;
    if (!logs || !logs.length) { box.innerHTML = '<div class="empty">还没有入站记录</div>'; return; }
    box.innerHTML = logs.slice().reverse().map(row => `
      <div class="agent-line">
        <div class="grow"><b>${esc(row.sender_id || '未知发送者')}</b>
          <div class="agent-meta">${esc(row.time || '')} · ${esc(row.platform || '')} · ${esc(row.chat_type || '')}</div>
        </div>
        <span class="agent-op ${row.allowed ? 'ok' : 'bad'}">${row.allowed ? '放行' : '拒绝'}</span>
        <span class="agent-meta">${esc(row.reason || '')}</span>
      </div>`).join('');
  }

  function renderLegacyBridge(bridge, pollers) {
    const box = $('#agentLegacyBridge');
    if (!box) return;
    const b = bridge || {};
    const text = !b.checked ? '旧 Node 微信桥：未检查/未配置'
      : (b.reachable ? '旧 Node 微信桥：可达' + (b.logged_in ? '（已登录）' : '') + (b.account_id ? ' · ' + b.account_id : '') : '旧 Node 微信桥：不可达');
    const rows = (pollers || []).map(p => `账号 ${esc(p.account_id || '未知')}${p.enabled ? '（启用）' : '（停用）'}`).join('；');
    box.innerHTML = `<div>${esc(text)}</div><div style="margin-top:4px">当前启用的微信轮询者：${rows || '无'}</div>`;
  }

  async function loadAgentChannels() {
    setState('agentChannelsState', '读取中…');
    try {
      const d = await api('/api/product/settings/channels');
      S.channels = d;
      renderChannels(d.channels || []);
      const allow = d.inbound_allowlist || {};
      const wechat = Array.isArray(allow.wechat) ? allow.wechat : [];
      $('#agentInboundWechat').value = wechat.join(', ');
      $('#agentInboundMeta').textContent = '当前白名单平台：' + (Object.keys(allow).filter(k => (allow[k] || []).length).join('、') || '无') + '。只改微信这一项时不会改动其他平台。';
      renderLogs(d.inbound_logs || []);
      renderLegacyBridge(d.legacy_bridge, d.pollers);
      setState('agentChannelsState', '已载入');
    } catch (e) {
      setState('agentChannelsState', '读取失败：' + e.message);
    }
  }

  async function agentToggleChannel(uuid, enabled) {
    setState('agentChannelsState', enabled ? '启用中…' : '停用中…');
    try {
      await api('/api/product/settings/channels/' + encodeURIComponent(uuid) + (enabled ? '/enable' : '/disable'), {
        method: 'POST', body: '{}'
      });
      await loadAgentChannels();
      setState('agentChannelsState', enabled ? '渠道已启用' : '渠道已停用');
    } catch (e) { setState('agentChannelsState', (enabled ? '启用' : '停用') + '失败：' + e.message); }
  }

  function clearQrTimer() {
    if (S.qrTimer) { clearTimeout(S.qrTimer); S.qrTimer = null; }
  }

  async function pollQr() {
    if (!S.qrSession) return;
    try {
      const d = await api('/api/product/settings/channels/wechat/qr/' + encodeURIComponent(S.qrSession));
      if (d.status === 'success') {
        clearQrTimer();
        $('#agentQrBox').hidden = true;
        await loadAgentChannels();
        setState('agentChannelsState', '微信登录成功' + (d.enabled ? '' : '（已保存但停用）'));
        return;
      }
      if (d.status === 'saved_disabled') {
        clearQrTimer();
        $('#agentQrBox').hidden = true;
        await loadAgentChannels();
        setState('agentChannelsState', '登录成功但已停用：' + (d.conflict || d.message || '存在旧轮询者'));
        return;
      }
      if (d.status === 'error' || d.ok === false) {
        clearQrTimer();
        $('#agentQrState').textContent = d.error || '扫码失败';
        setState('agentChannelsState', d.error || '扫码失败');
        return;
      }
      $('#agentQrState').textContent = '等待微信扫码确认…' + (d.status ? '（' + d.status + '）' : '');
    } catch (e) {
      $('#agentQrState').textContent = '查询扫码状态失败：' + e.message;
    }
    if (S.qrSession) S.qrTimer = setTimeout(pollQr, 2000);
  }

  async function agentStartQr() {
    clearQrTimer();
    setState('agentChannelsState', '启动扫码登录…');
    try {
      const d = await api('/api/product/settings/channels/wechat/qr', { method: 'POST', body: '{}' });
      S.qrSession = d.session_id || '';
      $('#agentQrImg').src = d.qr_data_url || '';
      $('#agentQrBox').hidden = false;
      $('#agentQrState').textContent = '请用微信扫码确认登录';
      setState('agentChannelsState', '二维码已生成，等待扫码');
      pollQr();
    } catch (e) { setState('agentChannelsState', '启动扫码失败：' + e.message); }
  }

  async function agentCancelQr() {
    const session = S.qrSession;
    clearQrTimer();
    S.qrSession = '';
    $('#agentQrBox').hidden = true;
    if (session) {
      try { await api('/api/product/settings/channels/wechat/qr/' + encodeURIComponent(session) + '/cancel', { method: 'POST', body: '{}' }); } catch (e) { /* 取消失败不阻塞 */ }
    }
    setState('agentChannelsState', '已取消扫码');
  }

  async function saveInbound() {
    const raw = ($('#agentInboundWechat').value || '').trim();
    const ids = raw ? raw.split(/[\s,，;；]+/).map(x => x.trim()).filter(Boolean) : [];
    const allow = Object.assign({}, (S.channels && S.channels.inbound_allowlist) || {});
    allow.wechat = ids;
    setState('agentChannelsState', '保存白名单…');
    try {
      await api('/api/product/settings/policy', {
        method: 'PUT', body: JSON.stringify({ values: { inbound_allowlist_json: allow } })
      });
      await loadAgentChannels();
      setState('agentChannelsState', '微信入站白名单已保存');
    } catch (e) { setState('agentChannelsState', '保存白名单失败：' + e.message); }
  }

  /* ------------------------------------------------------------------ 对外 */
  window.KB_AGENT_LOAD = function (key) {
    if (key === 'agent_model') loadAgentModel();
    else if (key === 'agent_chat') loadAgentChat();
    else if (key === 'agent_channels') loadAgentChannels();
  };

  Object.assign(window, {
    loadAgentModel, loadAgentChat, loadAgentChannels,
    agentSaveProvider, agentResetProvider, agentEditProvider, agentDeleteProvider,
    agentSaveModel, agentTestModel, agentSetDefault, agentSetDefaultTo, agentSetReasoning, agentDeleteModel,
    saveAgentChat, testAgentChat,
    agentToggleChannel, agentStartQr, agentCancelQr, saveInbound
  });

  if (document.readyState !== 'loading') {
    const hash = (location.hash || '#general').replace(/^#/, '');
    if (hash === 'agent_model' || hash === 'agent_chat' || hash === 'agent_channels') window.KB_AGENT_LOAD(hash);
  }
})();
