/* 第 17 步：系统设置 → 智能写作（17A：模型 / 对话助手 / 渠道）。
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
    catalog: [],
    scan: null,
    editingProvider: '', chat: null,
    channels: null, channelPlatform: '', qrSession: '', qrKind: '', setup: null, qrTimer: null,
    skillCandidates: []
  };

  async function api(path, options) {
    const opts = Object.assign({ headers: { Accept: 'application/json', 'X-KB-Shell': '1' } }, options || {});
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
  /* 接口目录取不到时的兜底；完整目录来自 /api/product/settings/models/provider-catalog。 */
  const FALLBACK_CATALOG = [
    { name: 'deepseek-chat-completions', label: 'DeepSeek', base_url: 'https://api.deepseek.com', popular: true, local: false, order: 0 },
    { name: 'openai-chat-completions', label: 'OpenAI', base_url: 'https://api.openai.com/v1', popular: true, local: false, order: 1 },
    { name: 'anthropic-messages', label: 'Anthropic', base_url: 'https://api.anthropic.com', popular: true, local: false, order: 2 },
    { name: 'gemini-chat-completions', label: 'Google Gemini', base_url: 'https://generativelanguage.googleapis.com/v1beta/openai', popular: true, local: false, order: 3 },
    { name: 'bailian-chat-completions', label: '阿里云百炼', base_url: 'https://dashscope.aliyuncs.com/compatible-mode/v1', popular: true, local: false, order: 4 },
    { name: 'moonshot-cn-chat-completions', label: '月之暗面 / Kimi（国内站）', base_url: 'https://api.moonshot.cn/v1', popular: true, local: false, order: 5 },
    { name: 'zhipuai-chat-completions', label: '智谱 AI', base_url: 'https://open.bigmodel.cn/api/paas/v4', popular: true, local: false, order: 6 },
    { name: 'doubao-chat-completions', label: '字节豆包', base_url: 'https://ark.cn-beijing.volces.com/api/v3', popular: true, local: false, order: 7 },
    { name: 'siliconflow-chat-completions', label: '硅基流动', base_url: 'https://api.siliconflow.cn/v1', popular: true, local: false, order: 8 },
    { name: 'openrouter-chat-completions', label: 'OpenRouter', base_url: 'https://openrouter.ai/api/v1', popular: true, local: false, order: 9 },
    { name: 'ollama-chat', label: 'Ollama', base_url: 'http://127.0.0.1:11434', popular: true, local: true, order: 10 },
    { name: 'lmstudio-chat-completions', label: 'LM Studio', base_url: 'http://127.0.0.1:1234/v1', popular: true, local: true, order: 11 }
  ];
  const CUSTOM_KEY = '__custom__';

  function catalogRows() { return (S.catalog && S.catalog.length) ? S.catalog : FALLBACK_CATALOG; }
  function catalogByRequester(name) { return catalogRows().find(p => p.name === name) || null; }
  function isLocalUrl(url) { return /:\/\/(?:127\.0\.0\.1|localhost|0\.0\.0\.0|\[::1\])(?::\d+)?(?:\/|$)/i.test(url || ''); }

  function providerName(uuid) {
    const row = S.providers.find(x => x.uuid === uuid);
    return row ? row.name : uuid;
  }

  function renderProviderPresets() {
    const select = $('#agentProvPreset');
    if (!select) return;
    const rows = catalogRows();
    const popular = rows.filter(p => p.popular).slice().sort((a, b) => (a.order || 0) - (b.order || 0));
    const more = rows.filter(p => !p.popular).slice().sort((a, b) => String(a.label).localeCompare(String(b.label)));
    const current = select.value || (popular[0] && popular[0].name) || '';
    let html = '';
    if (popular.length) {
      html += '<optgroup label="常用服务商">'
        + popular.map(p => option(p.name, (p.label || p.name) + (p.local ? '（本地）' : ''), false)).join('')
        + '</optgroup>';
    }
    if (more.length) {
      html += '<optgroup label="更多服务商（全部内置适配器）">'
        + more.map(p => option(p.name, p.label || p.name, false)).join('')
        + '</optgroup>';
    }
    html += '<optgroup label="自己填"><option value="' + CUSTOM_KEY + '">自定义（OpenAI 兼容接口）</option></optgroup>';
    select.innerHTML = html;
    if (current) select.value = current;
    if (!select.value) {
      const first = select.querySelector('option');
      if (first) select.value = first.value;
    }
    const dl = $('#agentRequesterList');
    if (dl) dl.innerHTML = rows.map(p => '<option value="' + esc(p.name) + '"></option>').join('');
  }

  function renderProviders() {
    const box = $('#agentProviders');
    if (!box) return;
    const count = $('#agentProviderCount');
    if (count) count.textContent = S.providers.length ? S.providers.length + ' 个' : '';
    box.innerHTML = S.providers.length ? S.providers.map(p => `
      <div class="am-provider">
        <div class="grow">
          <b>${esc(p.name || '未命名')}</b>
          <div class="am-sub">${esc(p.base_url || p.requester || '')}</div>
        </div>
        <span class="agent-op ${p.api_keys_set ? 'ok' : 'bad'}">${p.api_keys_set ? 'Key 已设置' : '未设置 Key'}</span>
        <button type="button" class="btn sm" onclick="agentEditProvider(${jarg(p.uuid)})">编辑</button>
        <button type="button" class="btn sm" onclick="agentDeleteProvider(${jarg(p.uuid)})">删除</button>
      </div>`).join('') : '<div class="am-empty">还没有添加服务商。在上面选一家，填好 Key 或地址后保存。</div>';
    const select = $('#agentModelProvider');
    if (select) {
      select.innerHTML = S.providers.length
        ? S.providers.map(p => option(p.uuid, p.name || p.uuid, false)).join('')
        : '<option value="">（先添加服务商）</option>';
    }
  }

  function renderSummary() {
    const el = $('#agentModelSummary');
    if (!el) return;
    if (!S.providers.length) {
      el.innerHTML = '选一家服务商，填好 API Key（本地模型填地址和端口）就能用。';
      return;
    }
    const names = S.providers.slice(0, 3).map(p => esc(p.name || '未命名')).join('、')
      + (S.providers.length > 3 ? ' 等 ' + S.providers.length + ' 家' : '');
    const dm = S.models.find(m => m.is_default);
    el.innerHTML = '已配置 <b>' + names + '</b> · <b>' + S.models.length + '</b> 个模型'
      + (dm ? ' · 默认 <b>' + esc(dm.name) + '</b>' : '');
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
          <div class="am-sub">${esc(providerName(m.provider_uuid))}${m.context_length ? ' · 上下文 ' + esc(m.context_length) : ''}</div>
        </div>
        ${m.is_default ? '<span class="agent-op ok">默认</span>' : ''}
        ${(m.abilities || []).includes('reasoning')
          ? `<select aria-label="思考档位" onchange="agentSetReasoning(${jarg(m.uuid)}, this.value)" style="padding:6px 8px;border-radius:9px;border:1px solid var(--line);background:var(--card2);color:var(--txt);font-size:12.5px">
              ${levels.map(l => option(l, l === 'provider_default' ? '默认思考' : l, l === current)).join('')}
            </select>`
          : '<span class="agent-op">思考 未启用</span>'}
        <button type="button" class="btn sm" onclick="agentTestModel(${jarg(m.uuid)})">测试</button>
        <button type="button" class="btn sm" onclick="agentSetDefaultTo(${jarg(m.uuid)})">设为默认</button>
        <button type="button" class="btn sm" onclick="agentDeleteModel(${jarg(m.uuid)})">删除</button>
      </div>`;
    }).join('') : '<div class="am-empty">还没有模型。保存服务商后，上面会列出它支持的模型。</div>';
    const select = $('#agentDefaultModel');
    if (select) {
      select.innerHTML = S.models.length
        ? S.models.map(m => option(m.uuid, m.name + (m.is_default ? '（当前默认）' : ''), m.uuid === S.defaultModel)).join('')
        : '<option value="">（还没有模型）</option>';
    }
    const chatSelect = $('#agentChatModel');
    if (chatSelect && S.chat) {
      chatSelect.innerHTML = '<option value="">跟随工作区默认</option>'
        + S.models.map(m => option(m.uuid, m.name, m.uuid === S.chat.model_uuid)).join('');
    }
  }

  async function loadAgentModel() {
    setState('agentModelReload', '读取中…');
    try {
      const [providers, models, catalog] = await Promise.all([
        api('/api/product/settings/models/providers'),
        api('/api/product/settings/models/llm'),
        api('/api/product/settings/models/provider-catalog').catch(() => null)
      ]);
      S.providers = providers.providers || [];
      S.models = models.models || [];
      S.defaultModel = models.default_model_uuid || '';
      S.catalog = (catalog && catalog.providers) || [];
      renderProviderPresets();
      renderProviders();
      renderModels();
      renderSummary();
      const name = $('#agentProvName'), requester = $('#agentProvRequester'), base = $('#agentProvBase');
      if (!S.editingProvider && name && !name.value && requester && !requester.value && base && !base.value) {
        const sel = $('#agentProvPreset');
        if (sel && !sel.value) {
          const first = sel.querySelector('option');
          if (first) sel.value = first.value;
        }
        agentApplyPreset();
      }
      setState('agentModelReload', '已载入');
    } catch (e) {
      setState('agentModelReload', '读取失败：' + e.message);
      const providersBox = $('#agentProviders'), modelsBox = $('#agentModels');
      if (providersBox) providersBox.innerHTML = `<div class="am-empty">读取服务商失败：${esc(e.message)}</div>`;
      if (modelsBox) modelsBox.innerHTML = `<div class="am-empty">读取模型失败：${esc(e.message)}</div>`;
    }
  }

  function agentResetProvider() {
    S.editingProvider = '';
    const select = $('#agentProvPreset');
    if (select) {
      const first = catalogRows().find(p => p.popular) || catalogRows()[0];
      select.value = first ? first.name : CUSTOM_KEY;
    }
    const key = $('#agentProvKey'); if (key) key.value = '';
    const advanced = $('#agentProvAdvanced'); if (advanced) advanced.open = false;
    agentApplyPreset();
    const btn = $('#agentSaveProviderBtn'); if (btn) btn.textContent = '保存并读取可用模型';
    setState('agentProvState', '');
  }

  function agentApplyPreset() {
    const select = $('#agentProvPreset');
    const key = select ? select.value : '';
    const name = $('#agentProvName'), requester = $('#agentProvRequester'), base = $('#agentProvBase');
    const advanced = $('#agentProvAdvanced');
    const preset = catalogByRequester(key);
    if (!preset) {
      if (requester && (!requester.value || catalogByRequester(requester.value))) requester.value = 'openai-chat-completions';
      if (base && catalogRows().some(p => p.base_url === base.value)) base.value = '';
      if (name && catalogRows().some(p => p.label === name.value)) name.value = '自定义服务商';
      if (advanced) advanced.open = true;
      setState('agentProvState', '自定义：填好接口地址（和 API Key）后保存');
      return;
    }
    if (name) name.value = preset.label || preset.name;
    if (requester) requester.value = preset.name;
    if (base) base.value = preset.base_url || '';
    if (advanced) advanced.open = false;
    const local = preset.local || isLocalUrl(preset.base_url);
    const keyEl = $('#agentProvKey');
    if (keyEl) keyEl.placeholder = local ? '本地模型不需要 Key，可留空' : '粘贴 API Key';
    const hint = $('#agentProvHint');
    if (hint) hint.textContent = (preset.description || preset.label || preset.name) + (local ? ' · 本地服务，不需要 API Key' : ' · 保存后会自动读取可用模型');
    const kHint = $('#agentProvKeyHint');
    if (kHint) kHint.textContent = local ? '本地模型（Ollama / LM Studio 等）不需要 Key，留空即可。' : '只保存到这台电脑，不回显；编辑已有服务商时留空表示保持不变。';
    setState('agentProvState', '已选择 ' + (preset.label || preset.name) + '，填好 Key 后保存');
  }

  function agentEditProvider(uuid) {
    const p = S.providers.find(x => x.uuid === uuid);
    if (!p) return;
    S.editingProvider = uuid;
    const hit = catalogRows().find(c => c.name === p.requester && (c.base_url || '') === (p.base_url || ''));
    const select = $('#agentProvPreset');
    if (select) select.value = hit ? hit.name : CUSTOM_KEY;
    $('#agentProvName').value = p.name || '';
    $('#agentProvRequester').value = p.requester || '';
    $('#agentProvBase').value = p.base_url || '';
    $('#agentProvKey').value = '';
    const advanced = $('#agentProvAdvanced'); if (advanced) advanced.open = !hit;
    const keyEl = $('#agentProvKey');
    if (keyEl) keyEl.placeholder = p.api_keys_set ? '已保存 Key；留空保持不变' : '粘贴 API Key';
    const btn = $('#agentSaveProviderBtn'); if (btn) btn.textContent = '保存修改并读取可用模型';
    setState('agentProvState', '正在编辑「' + (p.name || uuid) + '」；Key 留空保持不变');
    const panel = $('#agentModelPanel'); if (panel && panel.scrollIntoView) panel.scrollIntoView({ block: 'start' });
  }

  async function agentSaveProvider() {
    const payload = {
      name: ($('#agentProvName').value || '').trim(),
      requester: ($('#agentProvRequester').value || '').trim(),
      base_url: ($('#agentProvBase').value || '').trim()
    };
    const key = ($('#agentProvKey').value || '').trim();
    if (!payload.name || !payload.requester) {
      setState('agentProvState', '请先选择服务商');
      return;
    }
    if (key) payload.api_keys = [key];
    setState('agentProvState', '保存中…');
    try {
      const previous = S.editingProvider ? S.providers.find(p => p.uuid === S.editingProvider) : null;
      let saved = null;
      if (S.editingProvider) {
        saved = await api('/api/product/settings/models/providers/' + encodeURIComponent(S.editingProvider), {
          method: 'PUT', body: JSON.stringify(payload)
        });
      } else {
        saved = await api('/api/product/settings/models/providers', { method: 'POST', body: JSON.stringify(payload) });
      }
      const savedUuid = (saved && saved.provider && saved.provider.uuid) || S.editingProvider || '';
      const savedRow = (saved && saved.provider) || {};
      const merged = {
        uuid: savedUuid,
        name: savedRow.name || payload.name,
        requester: savedRow.requester || payload.requester,
        base_url: savedRow.base_url || payload.base_url,
        api_keys_set: savedRow.api_keys_set !== undefined
          ? !!savedRow.api_keys_set
          : !!(key || (previous && previous.api_keys_set))
      };
      /* 保存后停留在刚保存的服务商上：表单、摘要和下方模型列表互相对得上。 */
      S.editingProvider = savedUuid;
      await loadAgentModel();
      const hit = catalogRows().find(c => c.name === merged.requester && (c.base_url || '') === (merged.base_url || ''));
      const select = $('#agentProvPreset');
      if (select) select.value = hit ? hit.name : CUSTOM_KEY;
      $('#agentProvName').value = merged.name;
      $('#agentProvRequester').value = merged.requester;
      $('#agentProvBase').value = merged.base_url;
      $('#agentProvKey').value = '';
      const keyEl = $('#agentProvKey');
      if (keyEl) keyEl.placeholder = merged.api_keys_set ? '已保存 Key；留空保持不变' : '粘贴 API Key';
      const advanced = $('#agentProvAdvanced');
      if (advanced) advanced.open = !hit;
      const button = $('#agentSaveProviderBtn');
      if (button) button.textContent = '保存修改并读取可用模型';
      setState('agentProvState', '已保存「' + merged.name + '」，正在读取可用模型…');
      if (savedUuid) await agentScanModels(savedUuid);
      setState('agentProvState', S.scan && S.scan.provider === savedUuid
        ? '已保存「' + merged.name + '」，读取到 ' + S.scan.models.length + ' 个模型'
        : '已保存「' + merged.name + '」');
    } catch (e) { setState('agentProvState', '保存失败：' + e.message); }
  }

  async function agentDeleteProvider(uuid) {
    if (!window.confirm('删除这个服务商？下面挂着的模型不会自动删除。')) return;
    setState('agentProvState', '删除中…');
    try {
      await api('/api/product/settings/models/providers/' + encodeURIComponent(uuid), { method: 'DELETE' });
      await loadAgentModel();
      setState('agentProvState', '服务商已删除');
    } catch (e) { setState('agentProvState', '删除失败：' + e.message); }
  }

  async function agentSaveModel() {
    const provider = ($('#agentModelProvider').value || '').trim();
    const name = ($('#agentModelName').value || '').trim();
    if (!provider || !name) { setState('agentModelState', '服务商和模型名称不能为空'); return; }
    const abilities = [];
    if ($('#agentModelFunc').checked) abilities.push('func_call');
    if ($('#agentModelVision').checked) abilities.push('vision');
    if ($('#agentModelReasoningAbility').checked) abilities.push('reasoning');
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

  function abilityLabel(name) {
    return ({ func_call: '函数调用', vision: '视觉', reasoning: '思考' })[name] || name;
  }

  function renderAgentScan() {
    const box = $('#agentScanResult');
    if (!box) return;
    if (!S.scan) { box.innerHTML = ''; return; }
    if (!S.scan.models || !S.scan.models.length) {
      box.innerHTML = `<div class="am-empty">${esc(providerName(S.scan.provider))} 没有返回可选模型。可在下面「手动添加模型」里填模型 ID。</div>`;
      return;
    }
    const rows = S.scan.models.map(m => {
      const meta = (m.abilities || []).map(abilityLabel);
      if (m.context_length) meta.push('上下文 ' + m.context_length);
      return `
      <label class="am-pick${m.already_added ? ' added' : ''}">
        <input type="checkbox" class="agent-scan-check" value="${esc(m.name)}"${m.already_added ? ' disabled' : ' checked'}>
        <span class="grow"><b>${esc(m.name)}</b>${m.already_added ? ' <span class="agent-op">已添加</span>' : ''}
          <div class="am-sub">${esc(meta.join(' · ') || '—')}</div></span>
      </label>`;
    }).join('');
    box.innerHTML = rows + (S.scan.models.some(m => !m.already_added)
      ? '<div class="am-actions"><button type="button" class="btn primary am-btn" onclick="agentImportScanned()">添加所选模型</button></div>'
      : '');
  }

  async function agentScanModels(providerUuid) {
    const explicit = typeof providerUuid === 'string' ? providerUuid : '';
    const provider = explicit || S.editingProvider || (S.scan && S.scan.provider) || (S.providers[0] && S.providers[0].uuid) || '';
    if (!provider) { setState('agentScanState', '先选一个服务商并保存'); return; }
    setState('agentScanState', '正在读取可用模型…');
    const box = $('#agentScanResult');
    if (box) box.innerHTML = '<div class="loading">正在读取可用模型…</div>';
    try {
      const data = await api('/api/product/settings/models/providers/' + encodeURIComponent(provider) + '/scan-models');
      S.scan = { provider, models: data.models || [] };
      renderAgentScan();
      setState('agentScanState', S.scan.models.length
        ? `读取到 ${S.scan.models.length} 个模型（${providerName(provider)}）`
        : `${providerName(provider)} 没有返回模型`);
      if (explicit) {
        const anchor = $('#agentScanState');
        if (anchor && anchor.scrollIntoView) anchor.scrollIntoView({ block: 'center' });
      }
    } catch (e) {
      S.scan = null;
      if (box) box.innerHTML = '';
      setState('agentScanState', '读取可用模型失败：' + e.message);
    }
  }

  async function agentImportScanned() {
    if (!S.scan || !S.scan.provider) { setState('agentScanState', '先读取可用模型'); return; }
    const names = $$('.agent-scan-check:checked').map(el => el.value);
    if (!names.length) { setState('agentScanState', '勾选至少一个要添加的模型'); return; }
    const provider = S.scan.provider;
    setState('agentScanState', '正在添加模型…');
    try {
      const r = await api('/api/product/settings/models/providers/' + encodeURIComponent(provider) + '/import-models', {
        method: 'POST', body: JSON.stringify({ names })
      });
      await loadAgentModel();
      await agentScanModels(provider);
      setState('agentScanState', `已添加 ${r.created.length} 个模型` + (r.set_default ? '，并设为默认' : ''));
    } catch (e) { setState('agentScanState', '添加模型失败：' + e.message); }
  }

  /* ------------------------------------------------------------------ 对话助手 */
  function toolLabel(labels, name) {
    if (!labels) return '';
    return labels[name] || '';
  }

  function visibleToolLabel(labels, name) {
    return toolLabel(labels, name) || name || '其他工具';
  }

  function renderChatTools(available, selected, labels) {
    const box = $('#agentChatTools');
    if (!box) return;
    const chosen = new Set(selected || []);
    const names = Array.from(new Set([...(available || []), ...(selected || [])])).sort();
    box.innerHTML = names.length ? names.map(name => `
      <label><input type="checkbox" class="agent-chat-tool" value="${esc(name)}"${chosen.has(name) ? ' checked' : ''}> ${esc(visibleToolLabel(labels, name))}</label>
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
      renderChatTools(chat.available_tools || [], chat.tools || [], chat.tool_labels || {});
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
  const CHANNEL_STATUS_LABELS = { running: '运行中', enabled_not_running: '已启用未运行', disabled: '已停用' };
  const CHAT_TYPE_LABELS = { private: '私聊', person: '私聊', friend: '私聊', direct: '私聊', group: '群聊', groups: '群聊', room: '群聊' };

  function renderChannels(channels) {
    const box = $('#agentChannels');
    if (!box) return;
    box.innerHTML = channels.length ? channels.map(c => `
      <div class="agent-line">
        <div class="grow">
          <b>${esc(c.name || c.platform_label || '渠道')}</b>
          <div class="agent-code">${esc(c.platform_label || c.platform || '')}${c.transport_label ? ' · ' + esc(c.transport_label) : ''}${c.account_id ? ' · ' + esc(c.account_id) : ''}</div>
          ${c.platform === 'wechat' ? '<div class="agent-meta">微信机器人：只用于机器人收发消息，不会读取或同步个人微信聊天记录。</div>' : ''}
          <div class="agent-meta">${c.runtime && c.runtime.running ? '运行中' : '未运行'}${c.runtime && c.runtime.reason ? '（' + esc(c.runtime.reason) + '）' : ''} · 白名单 ${Number(c.allowlist_count || 0)} 人</div>
        </div>
        <span class="agent-op ${c.status === 'running' ? 'ok' : (c.enabled ? 'warn' : '')}">${esc(CHANNEL_STATUS_LABELS[c.status] || c.status || '未知')}</span>
        ${c.enabled
          ? `<button type="button" class="btn sm" onclick="agentToggleChannel(${jarg(c.uuid)}, false)">停用</button>`
          : `<button type="button" class="btn sm" onclick="agentToggleChannel(${jarg(c.uuid)}, true)">启用</button>`}
      </div>`).join('') : '<div class="empty">还没有渠道。要连接微信机器人，点「登录微信机器人（不读聊天记录）」；其他平台在下方选择并保存。想同步聊天记录，请返回「对话记录」，不要在这里扫码。</div>';
  }

  function renderLogs(logs) {
    const box = $('#agentInboundLogs');
    if (!box) return;
    if (!logs || !logs.length) { box.innerHTML = '<div class="empty">还没有入站记录</div>'; return; }
    box.innerHTML = logs.slice().reverse().map(row => `
      <div class="agent-line">
        <div class="grow"><b>${esc(row.sender_id || '未知发送者')}</b>
          <div class="agent-meta">${esc(row.time || '')} · ${esc(channelPlatformLabel(row.platform))} · ${esc(CHAT_TYPE_LABELS[row.chat_type] || row.chat_type || '')}</div>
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

  function channelPlatformLabel(key) {
    const rows = (S.channels && S.channels.platforms) || [];
    const item = rows.find(p => p.id === key || p.platform_key === key);
    return item ? item.label : String(key || '');
  }

  function selectedPlatform() {
    const rows = (S.channels && S.channels.platforms) || [];
    return rows.find(p => p.id === S.channelPlatform) || rows[0] || null;
  }

  function renderChannelPlatforms() {
    const select = $('#agentChannelPlatform');
    const rows = (S.channels && S.channels.platforms) || [];
    if (select) {
      if (!rows.length) select.innerHTML = '<option value="">没有平台清单</option>';
      else {
        if (!S.channelPlatform || !rows.some(p => p.id === S.channelPlatform)) S.channelPlatform = rows[0].id;
        select.innerHTML = rows.map(p => option(p.id, p.label, p.id === S.channelPlatform)).join('');
      }
    }
    renderChannelForm();
    renderInbound();
  }

  function channelFormValues() {
    const values = {};
    $$('.agent-channel-field').forEach(el => {
      const name = el.dataset.field;
      if (!name) return;
      values[name] = el.type === 'checkbox' ? el.checked : el.value;
    });
    return values;
  }

  function applyChannelShowIf() {
    const values = channelFormValues();
    $$('.agent-channel-row').forEach(row => {
      const field = row.dataset.showField;
      if (!field) { row.hidden = false; return; }
      let expected = null;
      try { expected = JSON.parse(row.dataset.showValue); } catch (e) { expected = null; }
      const actual = values[field];
      const op = row.dataset.showOp || 'eq';
      let visible = true;
      if (op === 'eq') visible = actual === expected;
      else if (op === 'neq' || op === 'ne') visible = actual !== expected;
      else if (op === 'in') visible = (expected || []).includes(actual);
      else if (op === 'not_in') visible = !(expected || []).includes(actual);
      row.hidden = !visible;
    });
  }

  function renderChannelForm() {
    const form = $('#agentChannelForm');
    const note = $('#agentChannelPlatformNote');
    const platform = selectedPlatform();
    if (!form || !note) return;
    if (!platform) {
      note.textContent = '';
      form.innerHTML = '<div class="empty">没有收到平台清单</div>';
      return;
    }
    const meta = [];
    if (platform.transport_label) meta.push('连接方式：' + platform.transport_label);
    if (platform.verification) meta.push(platform.verification);
    const callbacks = platform.callback_urls || {};
    const loopbackWarn = (u) => /^https?:\/\/(127\.0\.0\.1|localhost|\[::1\])(?::|\/|$)/.test(String(u || ''))
      ? '（回环地址，外部平台/手机无法回调；请配置 API__WEBHOOK_PREFIX 为实际可达地址）' : '';
    if (callbacks.webhook) {
      meta.push('回调地址：' + callbacks.webhook.url + loopbackWarn(callbacks.webhook.url));
      if (callbacks.webhook.extra_url) meta.push('备用回调地址：' + callbacks.webhook.extra_url + loopbackWarn(callbacks.webhook.extra_url));
    }
    if (callbacks.websocket) {
      meta.push('协议端连接地址：' + callbacks.websocket.url + loopbackWarn(callbacks.websocket.url));
      if (callbacks.websocket.extra_url) meta.push('备用协议端地址：' + callbacks.websocket.extra_url + loopbackWarn(callbacks.websocket.extra_url));
    }
    note.textContent = meta.join(' · ') + (platform.note ? '。' + platform.note : '');
    if (platform.id === 'wechat') {
      form.innerHTML = '<div class="info-note">微信在这里只支持连接机器人：使用上方「登录微信机器人（不读聊天记录）」，不需要填写配置表单；它不是个人微信消息同步。</div>';
      return;
    }
    const schema = platform.schema || [];
    if (!schema.length) {
      form.innerHTML = '<div class="empty">这个平台没有可配置字段，或适配器清单未加载。</div>';
      return;
    }
    const current = platform.config_public || {};
    const secretsSet = platform.config_secrets_set || {};
    const rows = schema.map(field => {
      const value = current[field.name];
      const label = `<b>${esc(field.label)}${field.required ? ' *' : ''}</b>${field.description ? `<small>${esc(field.description)}</small>` : ''}`;
      let control;
      if (field.type === 'boolean') {
        const checked = value !== undefined ? !!value : !!field.default;
        control = `<label class="check"><input type="checkbox" class="agent-channel-field" data-field="${esc(field.name)}"${checked ? ' checked' : ''}> 启用</label>`;
      } else if (field.type === 'select') {
        const chosen = String(value !== undefined ? value : (field.default || ''));
        control = `<select class="agent-channel-field" data-field="${esc(field.name)}">${(field.options || []).map(o => option(o.value, o.label, String(o.value) === chosen)).join('')}</select>`;
      } else if (field.secret) {
        control = `<input type="password" class="agent-channel-field" data-field="${esc(field.name)}" autocomplete="off" placeholder="${secretsSet[field.name] ? '已设置，留空不变' : '请输入'}">`;
      } else {
        const shown = value !== undefined ? value : (field.default || '');
        control = `<input type="text" class="agent-channel-field" data-field="${esc(field.name)}" value="${esc(shown)}">`;
      }
      const showIf = field.show_if || {};
      return `<div class="set-row agent-channel-row" data-show-field="${esc(showIf.field || '')}" data-show-op="${esc(showIf.operator || 'eq')}" data-show-value="${esc(JSON.stringify(showIf.value !== undefined ? showIf.value : null))}">
        <div class="set-label">${label}</div>
        <div class="set-control">${control}</div>
      </div>`;
    }).join('');
    const nameRow = `<div class="set-row"><div class="set-label"><b>名称</b><small>留空使用默认名称</small></div><div class="set-control"><input id="agentChannelName" type="text" value="${esc(platform.channel_name || '')}"></div></div>`;
    const setupKind = platform.setup_kind || '';
    const setupRow = setupKind === 'slack'
      ? `<div class="set-row"><div class="set-label"><b>Slack 快速配置</b><small>使用 Slack 配置令牌自动创建应用与授权，凭据由服务端保存，不回显</small></div><div class="set-control"><button type="button" class="btn" onclick="agentOpenSlackSetup()">开始快速配置</button></div></div>`
      : setupKind
      ? `<div class="set-row"><div class="set-label"><b>平台原生授权</b><small>一键创建/绑定，凭据由服务端直接保存，不回显</small></div><div class="set-control"><button type="button" class="btn" onclick="agentStartSetup(${jarg(setupKind)})">开始授权</button></div></div>`
      : '';
    const setupHint = setupKind === 'slack'
      ? 'Slack 快速配置保存后先停用；确认 App-Level Token（长连接模式）后再启用'
      : platform.public_callback
        ? '此平台走原生 /bots/<uuid> 回调；请确保外部平台能访问上面的回调地址'
        : '关闭则只保存配置，不启动适配器';
    const enableRow = `<div class="set-row"><div class="set-label"><b>保存后启用</b><small>${setupHint}</small></div><div class="set-control"><label class="check"><input type="checkbox" id="agentChannelEnable"${platform.enabled ? ' checked' : ''}> 启用</label></div></div>`;
    const slackPanel = setupKind === 'slack'
      ? `<div id="agentSlackSetup" class="agent-box" hidden>
          <div class="agent-note">用 Slack 配置令牌自动创建应用。配置令牌只用于本次创建，运行凭据由平台授权后写入服务端，不回显。</div>
          <div class="set-row"><div class="set-label"><b>Slack 应用名称</b><small>最多 35 个字符</small></div><div class="set-control"><input id="agentSlackName" type="text" maxlength="35" value="${esc((platform.channel_name || '').trim() || '知识中枢')}"></div></div>
          <div class="set-row"><div class="set-label"><b>配置 Access Token</b><small>Slack 应用配置令牌，不是机器人令牌或 App-Level Token</small></div><div class="set-control"><input id="agentSlackAccess" type="password" autocomplete="off"></div></div>
          <div class="set-row"><div class="set-label"><b>配置 Refresh Token</b><small>与配置 Access Token 成对获取</small></div><div class="set-control"><input id="agentSlackRefresh" type="password" autocomplete="off"></div></div>
          <div id="agentSlackRedirectRow" class="set-row" hidden><div class="set-label"><b>OAuth 返回地址</b><small>长连接模式使用；需浏览器能访问，HTTPS 或 http://localhost</small></div><div class="set-control"><input id="agentSlackRedirect" type="text" autocomplete="off"></div></div>
          <div class="agent-note" id="agentSlackModeNote"></div>
          <div class="set-actions"><button type="button" class="btn primary" onclick="agentStartSlackSetup()">创建并自动配置</button><button type="button" class="btn" onclick="agentCloseSlackSetup()">收起</button><span class="state" id="agentSlackState"></span></div>
        </div>`
      : '';
    form.innerHTML = setupKind === 'slack'
      ? nameRow + rows + setupRow + slackPanel + enableRow
      : nameRow + setupRow + rows + enableRow;
    $$('.agent-channel-field', form).forEach(el => el.addEventListener('change', applyChannelShowIf));
    const socketField = $('.agent-channel-field[data-field="socket_mode"]', form);
    if (socketField && setupKind === 'slack') {
      socketField.addEventListener('change', syncSlackSetupMode);
    }
    applyChannelShowIf();
    if (setupKind === 'slack') syncSlackSetupMode();
  }

  function onChannelPlatformChange() {
    const select = $('#agentChannelPlatform');
    S.channelPlatform = select ? select.value : '';
    renderChannelForm();
    renderInbound();
  }

  function renderInbound() {
    const platform = selectedPlatform();
    const allow = (S.channels && S.channels.inbound_allowlist) || {};
    const key = platform ? (platform.platform_key || platform.id) : '';
    const peers = key && Array.isArray(allow[key]) ? allow[key] : [];
    const input = $('#agentInboundSender');
    if (input) input.value = peers.join(', ');
    const meta = $('#agentInboundPlatform');
    if (meta) meta.textContent = '当前编辑：' + (platform ? platform.label : '—') + '。只改当前平台的白名单，不会改动其他平台。';
    const all = $('#agentInboundMeta');
    if (all) {
      const keys = Object.keys(allow).filter(k => (allow[k] || []).length);
      all.textContent = '已有白名单平台：' + (keys.map(channelPlatformLabel).join('、') || '无') + '。';
    }
  }

  async function saveAgentChannel() {
    const platform = selectedPlatform();
    if (!platform) return;
    if (platform.id === 'wechat') {
      setState('agentChannelFormState', '微信机器人请使用上方扫码登录（不会读取聊天记录）');
      return;
    }
    const adapterConfig = {};
    $$('.agent-channel-field').forEach(el => {
      const name = el.dataset.field;
      if (!name) return;
      if (el.type === 'checkbox') { adapterConfig[name] = el.checked; return; }
      if (el.value === '' && (platform.schema || []).some(f => f.name === name && f.secret)) return;
      adapterConfig[name] = el.value;
    });
    const nameInput = $('#agentChannelName');
    const enableInput = $('#agentChannelEnable');
    const body = {
      platform: platform.id,
      adapter_config: adapterConfig,
      enable: !!(enableInput && enableInput.checked)
    };
    if (nameInput && nameInput.value.trim()) body.name = nameInput.value.trim();
    setState('agentChannelFormState', '保存中…');
    try {
      await api('/api/product/settings/channels', { method: 'POST', body: JSON.stringify(body) });
      await loadAgentChannels();
      setState('agentChannelFormState', '渠道已保存');
    } catch (e) { setState('agentChannelFormState', '保存失败：' + e.message); }
  }

  async function loadAgentChannels() {
    setState('agentChannelsState', '读取中…');
    try {
      const d = await api('/api/product/settings/channels');
      S.channels = d;
      renderChannels(d.channels || []);
      renderChannelPlatforms();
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

  function slackSocketMode() {
    const el = $('.agent-channel-field[data-field="socket_mode"]');
    return !!(el && el.checked);
  }

  function syncSlackSetupMode() {
    const row = $('#agentSlackRedirectRow');
    const note = $('#agentSlackModeNote');
    if (!row) return;
    const socket = slackSocketMode();
    row.hidden = !socket;
    if (note) {
      note.textContent = socket
        ? '长连接模式：OAuth 返回地址只用于授权完成后让浏览器回到本页；授权后还需填写 App-Level Token 才能启用。'
        : 'Webhook 模式：系统使用 Webhook 回调前缀 + /bots/<机器人UUID>，需要公网 HTTPS 地址；授权完成后仍会先保存为停用。';
    }
  }

  function agentOpenSlackSetup() {
    const box = $('#agentSlackSetup');
    if (!box) return;
    box.hidden = false;
    const name = $('#agentSlackName');
    if (name && !name.value.trim()) {
      name.value = ((($('#agentChannelName') || {}).value || '').trim() || '知识中枢');
    }
    const redirect = $('#agentSlackRedirect');
    if (redirect && !redirect.value.trim()) {
      let origin = location.origin.replace(/\/$/, '');
      if (location.hostname === '127.0.0.1') origin = origin.replace('://127.0.0.1', '://localhost');
      redirect.value = origin + '/api/v1/platform/adapters/slack/setup/callback';
    }
    syncSlackSetupMode();
    setState('agentSlackState', '');
  }

  function agentCloseSlackSetup() {
    const box = $('#agentSlackSetup');
    if (box) box.hidden = true;
    const access = $('#agentSlackAccess');
    const refresh = $('#agentSlackRefresh');
    if (access) access.value = '';
    if (refresh) refresh.value = '';
  }

  async function pollSlack() {
    if (!S.qrSession) return;
    const meta = S.setup || {};
    const query = '?adapter=' + encodeURIComponent(meta.adapter || '') +
      '&name=' + encodeURIComponent(meta.name || '') +
      '&enable=0';
    const link = $('#agentQrLink');
    try {
      const d = await api('/api/product/settings/channels/setup/slack/' + encodeURIComponent(S.qrSession) + query);
      if (d.ok === false || d.status === 'error') {
        clearQrTimer();
        const msg = d.message || d.error || 'Slack 授权失败';
        $('#agentQrState').textContent = msg;
        setState('agentSlackState', msg);
        setState('agentChannelsState', msg);
        return;
      }
      if (d.status === 'success') {
        clearQrTimer();
        $('#agentQrBox').hidden = true;
        await loadAgentChannels();
        setState('agentChannelsState', d.message || 'Slack 授权完成，凭据已保存但尚未启用');
        S.qrSession = '';
        S.qrKind = '';
        S.setup = null;
        return;
      }
      if (d.status === 'waiting') {
        if (link) {
          if (d.authorize_url) { link.href = d.authorize_url; link.hidden = false; }
          else { link.hidden = true; }
        }
        $('#agentQrState').textContent = '请在 Slack 中完成授权，完成后返回本页等待凭据保存。';
        setState('agentSlackState', '等待 Slack 授权…');
      } else if (d.status === 'authorizing') {
        $('#agentQrState').textContent = '正在完成 Slack 授权…';
      } else {
        $('#agentQrState').textContent = '正在创建 Slack 应用…';
        setState('agentSlackState', '正在创建 Slack 应用…');
      }
      S.qrTimer = setTimeout(pollQr, 2000);
    } catch (e) {
      $('#agentQrState').textContent = '查询 Slack 授权状态失败：' + e.message;
      S.qrTimer = setTimeout(pollQr, 3000);
    }
  }

  async function pollQr() {
    if (!S.qrSession) return;
    if (S.qrKind === 'slack') { await pollSlack(); return; }
    try {
      if (S.qrKind && S.qrKind !== 'wechat') {
        const meta = S.setup || {};
        const query = '?adapter=' + encodeURIComponent(meta.adapter || '') +
          '&name=' + encodeURIComponent(meta.name || '') +
          '&enable=' + (meta.enable ? '1' : '0');
        const d = await api('/api/product/settings/channels/setup/' + encodeURIComponent(S.qrKind) + '/' + encodeURIComponent(S.qrSession) + query);
        if (d.ok === false || d.status === 'error' || d.status === 'expired') {
          clearQrTimer();
          const msg = d.message || d.error || (d.status === 'expired' ? '二维码已过期' : '授权失败');
          $('#agentQrState').textContent = msg;
          setState('agentChannelsState', msg);
          S.qrSession = '';
          S.qrKind = '';
          S.setup = null;
          return;
        }
        if (d.status === 'success') {
          clearQrTimer();
          $('#agentQrBox').hidden = true;
          await loadAgentChannels();
          const channel = d.channel || {};
          setState('agentChannelsState', '平台授权完成' + (channel.enabled ? '，渠道已启用' : '，渠道已保存但停用'));
          S.qrSession = '';
          S.qrKind = '';
          S.setup = null;
          return;
        }
        $('#agentQrState').textContent = '等待平台授权确认…' + (d.status ? '（' + d.status + '）' : '');
        S.qrTimer = setTimeout(pollQr, 2000);
        return;
      }
      const d = await api('/api/product/settings/channels/wechat/qr/' + encodeURIComponent(S.qrSession));
      if (d.status === 'success') {
        clearQrTimer();
        $('#agentQrBox').hidden = true;
        await loadAgentChannels();
        setState('agentChannelsState', '微信机器人已登录（仅用于机器人对话，不会读取聊天记录）' + (d.enabled ? '' : '；已保存但停用'));
        return;
      }
      if (d.status === 'saved_disabled') {
        clearQrTimer();
        $('#agentQrBox').hidden = true;
        await loadAgentChannels();
        setState('agentChannelsState', '微信机器人已登录但已停用：' + (d.conflict || d.message || '存在旧轮询者'));
        return;
      }
      if (d.status === 'expired') {
        clearQrTimer();
        S.qrSession = '';
        $('#agentQrState').textContent = '二维码已过期，正在自动刷新…';
        setState('agentChannelsState', '二维码已过期，正在刷新');
        S.qrTimer = setTimeout(agentStartQr, 1500);
        return;
      }
      if (d.status === 'error' || d.ok === false) {
        clearQrTimer();
        $('#agentQrState').textContent = d.error || '扫码失败';
        setState('agentChannelsState', d.error || '扫码失败');
        return;
      }
      $('#agentQrState').textContent = '等待微信扫描机器人登录二维码…' + (d.status ? '（' + d.status + '）' : '');
    } catch (e) {
      $('#agentQrState').textContent = '查询扫码状态失败：' + e.message;
    }
    if (S.qrSession) S.qrTimer = setTimeout(pollQr, 2000);
  }

  async function agentStartQr() {
    clearQrTimer();
    setState('agentChannelsState', '启动微信机器人登录…');
    try {
      const d = await api('/api/product/settings/channels/wechat/qr', { method: 'POST', body: '{}' });
      S.qrSession = d.session_id || '';
      S.qrKind = 'wechat';
      S.setup = null;
      $('#agentQrImg').src = d.qr_data_url || '';
      $('#agentQrImg').hidden = false;
      const link = $('#agentQrLink'); if (link) { link.hidden = true; link.removeAttribute('href'); }
      const cancelBtn = $('#agentQrCancel'); if (cancelBtn) cancelBtn.textContent = '取消扫码';
      $('#agentQrBox').hidden = false;
      $('#agentQrState').textContent = '请用微信扫描下方机器人登录二维码（这只用于机器人对话，不会同步聊天记录）';
      setState('agentChannelsState', '二维码已生成，等待扫码');
      pollQr();
    } catch (e) { setState('agentChannelsState', '启动扫码失败：' + e.message); }
  }

  async function agentStartSetup(kind) {
    const platform = selectedPlatform();
    if (!platform) { setState('agentChannelsState', '没有选中平台'); return; }
    clearQrTimer();
    setState('agentChannelsState', '启动平台授权…');
    const name = (($('#agentChannelName') || {}).value || '').trim();
    const enabled = !!((($('#agentChannelEnable') || {}).checked));
    try {
      const d = await api('/api/product/settings/channels/setup/' + encodeURIComponent(kind) + '/start', { method: 'POST', body: '{}' });
      S.qrSession = d.session_id || '';
      S.qrKind = kind;
      S.setup = { adapter: platform.adapter || platform.id, name, enable: enabled };
      $('#agentQrImg').src = d.qr_data_url || '';
      $('#agentQrImg').hidden = false;
      const link = $('#agentQrLink'); if (link) { link.hidden = true; link.removeAttribute('href'); }
      const cancelBtn = $('#agentQrCancel'); if (cancelBtn) cancelBtn.textContent = '取消扫码';
      $('#agentQrBox').hidden = false;
      if (!d.qr_data_url && d.qr_url) {
        $('#agentQrState').textContent = '请打开授权地址：' + d.qr_url;
      } else {
        $('#agentQrState').textContent = '请扫描二维码完成平台授权';
      }
      setState('agentChannelsState', '授权二维码已生成');
      pollQr();
    } catch (e) { setState('agentChannelsState', '启动平台授权失败：' + e.message); }
  }

  async function agentStartSlackSetup() {
    const platform = selectedPlatform();
    if (!platform) { setState('agentChannelsState', '没有选中平台'); return; }
    const access = ((($('#agentSlackAccess') || {}).value || '')).trim();
    const refresh = ((($('#agentSlackRefresh') || {}).value || '')).trim();
    if (!access || !refresh) {
      setState('agentSlackState', '请填写配置 Access Token 和 Refresh Token');
      return;
    }
    const socket = slackSocketMode();
    const redirect = socket ? ((($('#agentSlackRedirect') || {}).value || '')).trim() : '';
    if (socket && !redirect) {
      setState('agentSlackState', '请填写 OAuth 返回地址');
      return;
    }
    const name = ((($('#agentSlackName') || {}).value || '')).trim() || '知识中枢';
    clearQrTimer();
    setState('agentSlackState', '正在创建 Slack 应用…');
    setState('agentChannelsState', '正在启动 Slack 快速配置…');
    try {
      const d = await api('/api/product/settings/channels/setup/slack/start', {
        method: 'POST',
        body: JSON.stringify({
          adapter: platform.adapter || platform.id,
          name,
          access_token: access,
          refresh_token: refresh,
          socket_mode: socket,
          redirect_url: redirect
        })
      });
      S.qrSession = d.session_id || '';
      S.qrKind = 'slack';
      S.setup = { adapter: platform.adapter || platform.id, name, enable: false, socket_mode: socket };
      $('#agentSlackAccess').value = '';
      $('#agentSlackRefresh').value = '';
      $('#agentQrImg').hidden = true;
      $('#agentQrImg').removeAttribute('src');
      const link = $('#agentQrLink'); if (link) { link.hidden = true; link.removeAttribute('href'); }
      const cancelBtn = $('#agentQrCancel'); if (cancelBtn) cancelBtn.textContent = '取消授权';
      $('#agentQrBox').hidden = false;
      $('#agentQrState').textContent = '正在创建 Slack 应用…';
      setState('agentChannelsState', '正在创建 Slack 应用…');
      pollQr();
    } catch (e) {
      setState('agentSlackState', '启动 Slack 快速配置失败：' + e.message);
      setState('agentChannelsState', '启动 Slack 快速配置失败：' + e.message);
    }
  }

  async function agentCancelQr() {
    const session = S.qrSession;
    const kind = S.qrKind || 'wechat';
    clearQrTimer();
    S.qrSession = '';
    S.qrKind = '';
    S.setup = null;
    $('#agentQrBox').hidden = true;
    const link = $('#agentQrLink'); if (link) link.hidden = true;
    const cancelBtn = $('#agentQrCancel'); if (cancelBtn) cancelBtn.textContent = '取消扫码';
    if (session) {
      try {
        const url = kind === 'wechat'
          ? '/api/product/settings/channels/wechat/qr/' + encodeURIComponent(session) + '/cancel'
          : '/api/product/settings/channels/setup/' + encodeURIComponent(kind) + '/' + encodeURIComponent(session) + '/cancel';
        await api(url, { method: 'POST', body: '{}' });
      } catch (e) { /* 取消失败不阻塞 */ }
    }
    setState('agentChannelsState', '已取消扫码');
  }

  async function saveInbound() {
    const platform = selectedPlatform();
    if (!platform) { setState('agentChannelsState', '没有选中平台'); return; }
    const key = platform.platform_key || platform.id;
    const raw = ($('#agentInboundSender').value || '').trim();
    const ids = raw ? raw.split(/[\s,，;；]+/).map(x => x.trim()).filter(Boolean) : [];
    const allow = Object.assign({}, (S.channels && S.channels.inbound_allowlist) || {});
    allow[key] = ids;
    setState('agentChannelsState', '保存白名单…');
    try {
      await api('/api/product/settings/policy', {
        method: 'PUT', body: JSON.stringify({ values: { inbound_allowlist_json: allow } })
      });
      await loadAgentChannels();
      setState('agentChannelsState', '入站白名单已保存');
    } catch (e) { setState('agentChannelsState', '保存白名单失败：' + e.message); }
  }

  /* ------------------------------------------------------------------ 流程与角色 */
  function roleLabel(role, labels) {
    return labels[role] || role;
  }

  function roleCard(role, allowed, models, group, toolLabels, groupLabels, roleLabels) {
    const selected = new Set(role.tools || []);
    const labels = toolLabels || {};
    const groupLabel = (groupLabels && groupLabels[group]) || '';
    const roleLabel = (roleLabels && roleLabels[role.role]) || role.label || groupLabel || '角色';
    const toolRows = (allowed || []).map(name => `
      <label><input type="checkbox" class="agent-role-tool" data-role="${esc(role.role)}" value="${esc(name)}"${selected.has(name) ? ' checked' : ''}> ${esc(visibleToolLabel(labels, name))}</label>`).join('');
    const modelOptions = (models || []).map(m => option(m.uuid, m.name, m.uuid === role.model_uuid)).join('');
    return `<div class="agent-box agent-role" data-role="${esc(role.role)}" data-group="${esc(group)}">
      <div class="agent-line"><div class="grow"><b>${esc(roleLabel)}</b>${groupLabel ? ` <span class="agent-code">${esc(groupLabel)}</span>` : ''}</div><span class="agent-op">下次运行生效</span></div>
      <div class="agent-note">提示词</div>
      <textarea class="agent-textarea agent-role-prompt" data-role="${esc(role.role)}" style="min-height:100px">${esc(role.instructions || '')}</textarea>
      ${group === 'prep' ? '<div class="agent-note">提示词末尾的输出协议由程序读取；改词时请保留，否则无法交接。</div>' : ''}
      <div class="set-row"><div class="set-label"><b>模型</b><small>只改这个角色</small></div><div class="set-control"><select class="agent-role-model" data-role="${esc(role.role)}"><option value="">跟随工作区默认</option>${modelOptions}</select></div></div>
      <div class="agent-sub">技能与工具权限</div>
      <div class="agent-tools">${toolRows || '<div class="empty">没有可用工具</div>'}</div>
      <div class="set-row"><div class="set-label"><b>超时（秒）</b><small>60~7200</small></div><div class="set-control"><input type="number" class="agent-role-timeout" data-role="${esc(role.role)}" min="60" max="7200" step="1" value="${Number(role.timeout_seconds) || 1800}"></div></div>
      <div class="set-actions"><button type="button" class="btn primary" onclick="saveAgentRole(${jarg(role.role)},${jarg(group)})">保存 ${esc(roleLabel)}</button></div>
    </div>`;
  }

  function renderRolesInto(selector, roles, allowed, models, group, emptyText, toolLabels, groupLabels, roleLabels) {
    const box = $(selector);
    if (!box) return;
    box.innerHTML = (roles || []).map(role => roleCard(role, allowed, models, group, toolLabels, groupLabels, roleLabels)).join('')
      || `<div class="empty">${esc(emptyText)}</div>`;
  }

  function renderFlowRoles(data) {
    const toolLabels = data.tool_labels || {};
    const groupLabels = data.role_group_labels || {};
    const roleLabels = Object.assign({}, data.role_labels || {}, data.prep_role_labels || {});
    renderRolesInto('#agentFlowRoles', data.roles || [], data.allowed_tools || [], data.models || [], 'workflow', '没有读取到写作角色', toolLabels, groupLabels, roleLabels);
    const box = $('#agentPrepRoles');
    if (!box) return;
    const allowed = data.prep_allowed_tools || {};
    box.innerHTML = (data.prep_roles || []).map(role => roleCard(role, allowed[role.role] || [], data.models || [], 'prep', toolLabels, groupLabels, roleLabels)).join('')
      || `<div class="empty">${esc(data.prep_roles_error || '没有读取到写前角色')}</div>`;
  }

  function renderFlowRuns(data) {
    const box = $('#agentFlowRuns');
    if (!box) return;
    const runs = data.recent_runs || {};
    const executions = runs.executions || [];
    const cases = runs.cases || [];
    const statusLabels = data.run_status_labels || {};
    const caseLabels = data.case_status_labels || {};
    const stageLabels = data.failure_stage_labels || {};
    const deliverLabels = data.deliverable_labels || {};
    const execHtml = executions.length ? executions.map(row => `
      <div class="agent-line">
        <div class="grow"><b>${esc(statusLabels[row.status] || row.status || '未知')}</b>
          <div class="agent-meta">${esc(row.started_at || '')}${row.duration_ms != null ? ' · ' + Math.round(row.duration_ms / 1000) + ' 秒' : ''} · ${esc(row.uuid || '')}</div>
          ${row.error ? `<div class="agent-meta" style="color:var(--red)">失败原因：${esc(row.error)}</div>` : ''}
        </div>
        <span class="agent-op ${row.status === 'completed' ? 'ok' : (row.status === 'failed' ? 'bad' : 'warn')}">${esc(statusLabels[row.status] || row.status || '')}</span>
      </div>`).join('') : '<div class="empty">还没有流程执行记录</div>';
    const caseHtml = cases.length ? cases.map(row => `
      <div class="agent-line">
        <div class="grow"><b>${esc(row.title || row.case_id || '写作记录')}</b>
          <div class="agent-meta">${esc(row.created_at || '')}${row.failure_stage ? ' · 失败阶段 ' + esc(stageLabels[row.failure_stage] || row.failure_stage) : ''}</div>
        </div>
        <span class="agent-op ${row.status === 'delivered' ? 'ok' : (row.status === 'not_passed' || row.status === 'revision_failed' ? 'bad' : 'warn')}">${esc(caseLabels[row.status] || row.status || '')}</span>
        ${(row.deliverables || []).length ? `<span class="agent-meta">${esc((row.deliverables || []).map(x => deliverLabels[x] || x).join(' / '))}</span>` : ''}
      </div>`).join('') : '';
    box.innerHTML = `<div class="agent-sub" style="margin-top:0;border-top:0;padding-top:0">最近流程执行</div>${execHtml}${caseHtml ? `<div class="agent-sub">最近写作记录</div>${caseHtml}` : ''}`;
  }

  async function loadAgentFlow() {
    setState('agentFlowState', '读取中…');
    try {
      const data = await api('/api/product/settings/workflow');
      S.flow = data;
      S.models = data.models || S.models;
      renderFlowRoles(data);
      renderFlowRuns(data);
      const unified = $('#agentFlowUnifiedModel');
      if (unified) unified.innerHTML = '<option value="">选择模型</option>' + (data.models || []).map(m => option(m.uuid, m.name, false)).join('');
      const policy = data.policy || {};
      const revise = $('#agentFlowRevise');
      if (revise) revise.checked = Number(policy.max_audit_rounds || 2) >= 2;
      const timeout = $('#agentFlowTimeout');
      if (timeout) timeout.value = policy.run_timeout_seconds == null ? 3600 : policy.run_timeout_seconds;
      const prepMin = $('#agentPrepMin');
      if (prepMin) prepMin.value = policy.prep_min_rounds == null ? 0 : policy.prep_min_rounds;
      const prepMax = $('#agentPrepMax');
      if (prepMax) prepMax.value = policy.prep_max_rounds == null ? 3 : policy.prep_max_rounds;
      setState('agentFlowState', '已载入');
    } catch (e) {
      setState('agentFlowState', '读取失败：' + e.message);
      $('#agentFlowRoles').innerHTML = `<div class="empty">读取失败：${esc(e.message)}</div>`;
    }
  }

  async function saveAgentRole(role, group) {
    const card = document.querySelector(`.agent-role[data-role="${role}"]`);
    if (!card) return;
    const prompt = card.querySelector('.agent-role-prompt').value.trim();
    const model = card.querySelector('.agent-role-model').value;
    const timeout = Number(card.querySelector('.agent-role-timeout').value);
    const tools = Array.from(card.querySelectorAll('.agent-role-tool:checked')).map(x => x.value);
    if (!prompt) { setState('agentFlowState', '提示词不能为空'); return; }
    if (!Number.isFinite(timeout)) { setState('agentFlowState', '超时必须是数字'); return; }
    setState('agentFlowState', '保存角色…');
    try {
      const endpoint = group === 'prep'
        ? '/api/product/settings/workflow/prep/' + encodeURIComponent(role)
        : '/api/product/settings/workflow';
      const body = group === 'prep'
        ? { instructions: prompt, model_uuid: model, tools, timeout_seconds: timeout }
        : { role, instructions: prompt, model_uuid: model, tools, timeout_seconds: timeout };
      await api(endpoint, { method: 'PUT', body: JSON.stringify(body) });
      await loadAgentFlow();
      setState('agentFlowState', '角色已保存');
    } catch (e) { setState('agentFlowState', '保存失败：' + e.message); }
  }

  async function applyAgentFlowUnifiedModel() {
    const model = $('#agentFlowUnifiedModel').value;
    if (!model) { setState('agentFlowState', '先选择统一模型'); return; }
    if (!window.confirm('把这个模型应用到全部八个写作角色？提示词和其他设置不变。')) return;
    const roles = (S.flow && S.flow.roles) || [];
    const prepRoles = (S.flow && S.flow.prep_roles) || [];
    setState('agentFlowState', '应用到全部角色…');
    try {
      for (const role of roles) {
        await api('/api/product/settings/workflow', {
          method: 'PUT', body: JSON.stringify({ role: role.role, model_uuid: model })
        });
      }
      for (const role of prepRoles) {
        await api('/api/product/settings/workflow/prep/' + encodeURIComponent(role.role), {
          method: 'PUT', body: JSON.stringify({ model_uuid: model })
        });
      }
      await loadAgentFlow();
      setState('agentFlowState', '全部角色模型已更新');
    } catch (e) { setState('agentFlowState', '更新失败：' + e.message); }
  }

  async function saveAgentFlowPolicy() {
    const revise = $('#agentFlowRevise').checked;
    const timeout = Number($('#agentFlowTimeout').value);
    const prepMin = Number($('#agentPrepMin')?.value || 0);
    const prepMax = Number($('#agentPrepMax')?.value || 3);
    if (!Number.isFinite(timeout) || timeout < 1 || timeout > 7200) {
      setState('agentFlowState', '超时需在 1~7200 秒之间');
      return;
    }
    if (!Number.isInteger(prepMin) || !Number.isInteger(prepMax) || prepMin < 0 || prepMin > 5 || prepMax < 1 || prepMax > 8 || prepMin > prepMax) {
      setState('agentFlowState', '访谈轮数需满足 0≤最少≤最多≤8（最少为 0 表示不强制提问）');
      return;
    }
    setState('agentFlowState', '保存流程策略…');
    try {
      await api('/api/product/settings/policy', {
        method: 'PUT',
        body: JSON.stringify({ values: { max_audit_rounds: revise ? 2 : 1, run_timeout_seconds: timeout, prep_min_rounds: prepMin, prep_max_rounds: prepMax } })
      });
      await loadAgentFlow();
      setState('agentFlowState', '流程策略已保存');
    } catch (e) { setState('agentFlowState', '保存失败：' + e.message); }
  }

  /* ------------------------------------------------------------------ 扩展中心 */
  const CAP_LABELS = {
    'langbot.info': '基础信息', 'bot.read': '读取机器人', 'agent.context': '对话上下文',
    'bot.message.send': '发送消息', 'bot.platform_api': '平台接口', 'models.read': '读取模型',
    'models.invoke': '调用模型', 'storage.plugin': '插件存储', 'storage.workspace': '工作区存储',
    'config.read': '读取配置', 'plugin_tools': '插件工具', 'sandbox': '沙箱',
    'plugin.read': '读取插件信息'
  };
  const SOURCE_LABELS = { builtin: '内置', release: '发布包', repo: '仓库', local: '本地' };
  const COMPONENT_LABELS = { Tool: '工具', Command: '指令', EventListener: '事件监听', Webhook: '网络回调', Runner: '运行器', Page: '页面', KnowledgeEngine: '知识引擎', Parser: '解析器' };
  const jarg = v => esc(JSON.stringify(String(v)));
  const pluginPath = id => String(id).split('/').map(encodeURIComponent).join('/');

  function capText(list) {
    const names = (list || []).map(x => CAP_LABELS[x] || x);
    return names.length ? names.join('、') : '未声明权限（兼容模式）';
  }

  function renderCatalog(rows, runtime) {
    const box = $('#agentCatalog');
    const count = $('#agentCatalogCount');
    const valid = (rows || []).filter(row => row.kind !== 'builtin');
    if (count) count.textContent = '· ' + (rows || []).length + ' 项';
    if (!box) return;
    if (!rows || !rows.length) {
      box.innerHTML = '<div class="empty">静态目录为空或全部条目未通过校验。</div>';
      return;
    }
    box.innerHTML = rows.map(row => {
      const actions = [];
      if (row.action === 'builtin') {
        actions.push('<span class="agent-op ok">内置随产品提供</span>');
      } else if (row.action === 'offline') {
        actions.push('<span class="agent-op bad">插件运行时未连接</span>');
      } else if (row.action === 'installed') {
        actions.push('<span class="agent-op ok">已安装</span>');
        actions.push(`<button type="button" class="btn sm" onclick="loadAgentExt()">重新载入</button>`);
      } else {
        actions.push(`<button type="button" class="btn sm" onclick="agentInstallEntry(${jarg(row.id)})">${row.action === 'update' ? '更新' : '安装'}</button>`);
      }
      const core = row.core ? `${row.core.min} ~ ${row.core.max || ''}` : '';
      return `
        <div class="agent-line">
          <div class="grow">
            <b>${esc(row.name_label || row.name || row.id)}</b>
            <div class="agent-meta">${esc(SOURCE_LABELS[row.source] || row.source || '')}${row.provider ? ' · ' + esc(row.provider) : ''}${row.version ? ' · v' + esc(row.version) : ''}${row.installed_version && row.installed_version !== row.version ? ' · 已装 v' + esc(row.installed_version) : ''}</div>
            <div class="agent-meta">许可 ${esc(row.license || '')} · 兼容 ${esc(core)} · 权限 ${esc(capText(row.permissions))}</div>
            <div class="agent-meta">组件 ${esc((row.components || []).map(x => COMPONENT_LABELS[x] || x).join('、') || '—')}${row.sha256 ? ' · sha256 ' + esc(row.sha256.slice(0, 12)) + '…' : ''}</div>
            ${row.description ? `<div class="agent-meta">${esc(row.description)}</div>` : ''}
          </div>
          <div class="agent-ops">${actions.join('')}</div>
        </div>`;
    }).join('');
    if (!runtime.connected && valid.length) {
      box.insertAdjacentHTML('afterbegin', '<div class="info-note">插件运行时未连接：内置、技能与静态目录仍可查看；安装/启停/挂接暂不可用。</div>');
    }
  }

  function renderPlugins(rows, runtime) {
    const box = $('#agentPlugins');
    const count = $('#agentPluginCount');
    if (count) count.textContent = '· ' + rows.length + ' 个';
    if (!box) return;
    if (!runtime.enabled) {
      box.innerHTML = '<div class="empty">插件运行时未启用（plugin.enable=false）；启用后可安装、启停和挂接插件。</div>';
      return;
    }
    if (!rows.length) {
      box.innerHTML = '<div class="empty">还没有已装插件。可从上方静态目录安装，或上传本地 .lbpkg。</div>';
      return;
    }
    box.innerHTML = rows.map(row => {
      const tools = row.tools || [];
      const attach = tools.length
        ? (row.chat_attached
          ? `<span class="agent-op ok">已挂接对话助手</span><button type="button" class="btn sm" onclick="agentAttachPlugin(${jarg(row.id)}, false)">取消挂接</button>`
          : `<button type="button" class="btn sm" onclick="agentAttachPlugin(${jarg(row.id)}, true)">挂接对话助手</button>`)
        : '';
      const writingGrant = tools.length
        ? (row.writing_authorized
          ? `<span class="agent-op ${row.writing_effective ? 'ok' : 'bad'}">${row.writing_effective ? '已授权写作角色' : '已授权但插件停用'}</span><button type="button" class="btn sm" onclick="agentAuthorizeWriting(${jarg(row.id)}, false)">取消写作授权</button>`
          : `<button type="button" class="btn sm" onclick="agentAuthorizeWriting(${jarg(row.id)}, true)">授权写作角色</button>`)
        : '';
      return `
        <div class="agent-line">
          <div class="grow">
            <b>${esc(row.name_label || row.name || row.id)}</b>
            <div class="agent-meta">${esc(row.author || '')}${row.version ? ' · v' + esc(row.version) : ''}${row.license ? ' · ' + esc(row.license) : ''}${row.install_source ? ' · ' + esc(SOURCE_LABELS[row.install_source] || row.install_source) : ''}${row.debug ? ' · 调试' : ''}${row.tombstone ? ' · 已下架' : ''}</div>
            ${row.description ? `<div class="agent-meta">${esc(row.description)}</div>` : ''}
            <div class="agent-meta">工具 ${esc(tools.map(x => visibleToolLabel(S.ext && S.ext.tool_labels, x)).join('、') || '—')}${row.permission_pending ? ' · 待确认权限' : ''}</div>
          </div>
          <div class="agent-ops">
            <span class="agent-op ${row.enabled ? 'ok' : 'bad'}">${row.enabled ? '启用' : '停用'}</span>
            <button type="button" class="btn sm" onclick="agentTogglePlugin(${jarg(row.id)}, ${row.enabled ? 'true' : 'false'})">${row.enabled ? '停用' : '启用'}</button>
            ${attach}
            ${writingGrant}
            <button type="button" class="btn sm" onclick="agentUninstallPlugin(${jarg(row.id)})">卸载</button>
          </div>
        </div>`;
    }).join('');
  }

  function renderSkills(rows) {
    const box = $('#agentSkills');
    const count = $('#agentSkillCount');
    if (count) count.textContent = '· ' + rows.length + ' 个';
    if (!box) return;
    box.innerHTML = rows.length ? rows.map(row => {
      const unconfirmed = row.name_confirmed === false;
      const suggested = row.suggested_name || row.name || row.id;
      const meta = [
        row.source_label || (row.source === 'builtin' ? '内置' : row.source === 'user' ? '用户' : row.source === 'external' ? '外部' : ''),
        row.kind_label || ({writing:'写作',office:'办公',delivery:'质检',interview:'访谈'}[row.kind] || ''),
        row.license ? '许可 ' + row.license : '',
        row.version ? 'v' + row.version : ''
      ].filter(Boolean);
      return `
      <div class="agent-line">
        <div class="grow"><b>${esc(row.name || row.id)}</b>
          ${unconfirmed ? '<span class="agent-op">建议名待确认</span>' : ''}
          <div class="agent-meta">${meta.map(esc).join(' · ')}</div>
          ${row.purpose || row.summary ? `<div class="agent-meta">用途：${esc(row.purpose || row.summary)}</div>` : ''}
          ${(row.applicable || row.not_applicable) ? `<div class="agent-meta">${esc([row.applicable, row.not_applicable].filter(Boolean).join('；'))}</div>` : ''}
        </div>
        <div class="agent-ops">
          <span class="agent-op ${row.enabled ? 'ok' : 'bad'}">${row.enabled ? '启用' : '停用'}</span>
          ${unconfirmed ? `<button type="button" class="btn sm" onclick="agentAcceptSkillName(${jarg(row.id)})">确认建议名</button>` : ''}
          <button type="button" class="btn sm" onclick="agentRenameSkill(${jarg(row.id)}, ${jarg(row.name || row.id)})">改名</button>
          <button type="button" class="btn sm" onclick="agentToggleSkill(${jarg(row.id)}, ${row.enabled ? 'true' : 'false'})">${row.enabled ? '停用' : '启用'}</button>
          ${row.can_delete ? `<button type="button" class="btn sm" onclick="agentDeleteSkill(${jarg(row.id)})">卸载</button>` : '<span class="agent-op">内置不可卸载</span>'}
        </div>
      </div>`;
    }).join('') : '<div class="empty">还没有已装技能</div>';
  }

  function renderSkillCandidates(data) {
    const box = $('#agentSkillCandidates');
    if (!box) return;
    const rows = data.candidates || [];
    S.skillCandidates = rows;
    if (!rows.length) {
      box.innerHTML = `<div class="empty">${esc(data.message || '没有找到候选')}</div>`;
      return;
    }
    box.innerHTML = rows.map((row, index) => {
      const page = String(row.page_url || row.url || '');
      const link = /^https?:\/\//i.test(page) ? page : '';
      const licenseSource = row.license_source
        ? (row.license_source === '仓库 LICENSE'
            ? row.license_source + '；安装仍按包内声明校验'
            : row.license_source)
        : '';
      const license = row.license
        ? ('许可 ' + row.license + (licenseSource ? '（' + licenseSource + '）' : '')
            + (row.license_valid === false && !['未核实', '未声明'].includes(row.license)
                ? '（SPDX 无效）' : ''))
        : '许可 未核实';
      const meta = [
        row.source ? '来源 ' + row.source : '来源 未核实',
        license,
        row.updated_at ? '更新 ' + row.updated_at : '更新 未核实'
      ];
      return `
      <div class="agent-line">
        <div class="grow"><b>${esc(row.title || row.url)}</b>
          <div class="agent-meta">${meta.map(esc).join(' · ')}</div>
          <div class="agent-meta">${esc(page)}</div>
          ${(row.summary || row.snippet) ? `<div class="agent-meta">简介：${esc(row.summary || row.snippet)}</div>` : ''}
        </div>
        <div class="agent-ops">
          ${row.installable
            ? `${link ? `<a class="btn sm" href="${esc(link)}" target="_blank" rel="noopener noreferrer">查看来源</a>` : ''}`
              + `<button type="button" class="btn sm" onclick="agentInstallSkillFromCandidate(${index})">用此链接安装</button>`
            : (link
                ? `<a class="btn sm" href="${esc(link)}" target="_blank" rel="noopener noreferrer">打开链接</a>`
                : '<span class="agent-op">非直链</span>')}
        </div>
      </div>`;
    }).join('');
  }

  async function skillFetch(path, options) {
    const opts = Object.assign({ headers: { Accept: 'application/json', 'X-KB-Shell': '1' } }, options || {});
    if (opts.body && !opts.headers['Content-Type']) {
      opts.headers = Object.assign({}, opts.headers, { 'Content-Type': 'application/json' });
    }
    const r = await fetch(path, opts);
    let data = {};
    try { data = await r.json(); } catch (e) { data = {}; }
    return { r, data };
  }

  function skillError(result) {
    const data = result.data || {};
    let msg = data.error || ('请求失败（HTTP ' + result.r.status + '）');
    if (data.code === 'script_requires_confirm') {
      msg += ' 请按插件入口处理，不会自动执行脚本。';
    }
    const alternatives = data.details && data.details.alternatives;
    if (alternatives && alternatives.length) {
      msg += ' 备选：' + alternatives.join('、');
    }
    return msg;
  }

  async function agentInstallSkillUrl() {
    const input = $('#agentSkillUrl');
    const url = ((input && input.value) || '').trim();
    if (!url) { setState('agentSkillState', '请填写公网 HTTPS 技能包链接'); return; }
    setState('agentSkillState', '检查并安装中…');
    let result;
    try {
      result = await skillFetch('/api/product/settings/extensions/skills/install-url', {
        method: 'POST', body: JSON.stringify({ url })
      });
      if (!result.r.ok && result.data.code === 'license_missing') {
        if (!window.confirm('许可证未声明。只有在你确认仅本地自用、不对外分发的前提下才能安装。继续？')) {
          setState('agentSkillState', '已取消：许可证未声明');
          return;
        }
        result = await skillFetch('/api/product/settings/extensions/skills/install-url', {
          method: 'POST', body: JSON.stringify({ url, confirm_local_use: true })
        });
      }
      if (!result.r.ok && result.data.code === 'invalid_package') {
        const original = skillError(result);
        if (window.confirm('安装失败：' + result.data.error + '\n是否尝试只补格式/字段的改造预览？不会改正文，也不会替你补许可证。')) {
          const preview = await skillFetch('/api/product/settings/extensions/skills/transform', {
            method: 'POST', body: JSON.stringify({ url })
          });
          if (!preview.r.ok) throw new Error(skillError(preview));
          if (preview.data.decision === 'needs_transform') {
            const changes = (preview.data.changes || []).map(item => '补 ' + (item.field || '') + '：' + (item.after || '')).join('\n');
            if (!window.confirm('将只补格式/字段：\n' + changes + '\n\n确认后安装？')) {
              setState('agentSkillState', '改造未确认，尚未安装');
              return;
            }
            let installed = await skillFetch('/api/product/settings/extensions/skills/transforms/' + encodeURIComponent(preview.data.transform_id || '') + '/install', {
              method: 'POST', body: JSON.stringify({})
            });
            if (!installed.r.ok && installed.data.code === 'license_missing') {
              if (!window.confirm('改造包仍未声明许可证。仅确认本地自用、不对外分发才继续。继续？')) {
                setState('agentSkillState', '已取消：许可证未声明');
                return;
              }
              installed = await skillFetch('/api/product/settings/extensions/skills/transforms/' + encodeURIComponent(preview.data.transform_id || '') + '/install', {
                method: 'POST', body: JSON.stringify({ confirm_local_use: true })
              });
            }
            if (!installed.r.ok) throw new Error(skillError(installed));
            result = installed;
          } else if (preview.data.decision === 'no_transform_needed') {
            throw new Error(original + '；该包无需格式改造。');
          } else {
            throw new Error(original);
          }
        } else {
          throw new Error(original);
        }
      }
      if (!result.r.ok) throw new Error(skillError(result));
      const skill = result.data.skill || {};
      const naming = result.data.naming || {};
      let msg = '已安装：' + (skill.display_name || skill.name || '技能');
      if (naming.suggested_name) msg += '；建议名：' + naming.suggested_name;
      if (naming.name_confirmed === false) msg += '（待确认）';
      setState('agentSkillState', msg);
      if (input) input.value = '';
      await loadAgentExt();
    } catch (e) {
      setState('agentSkillState', '安装失败：' + e.message);
    }
  }

  function agentInstallSkillFromCandidate(index) {
    const row = (S.skillCandidates || [])[index];
    if (!row || !row.installable) return;
    const input = $('#agentSkillUrl');
    if (input) input.value = row.install_url || row.url || '';
    agentInstallSkillUrl();
  }

  async function agentSearchSkillCandidates() {
    const input = $('#agentSkillQuery');
    const query = ((input && input.value) || '').trim();
    if (!query) { setState('agentSkillState', '请填写技能名称或用途'); return; }
    setState('agentSkillState', '搜索候选中…');
    try {
      const data = await api('/api/product/settings/extensions/skills/search-candidates', {
        method: 'POST', body: JSON.stringify({ query })
      });
      renderSkillCandidates(data);
      setState('agentSkillState', data.count ? ('找到 ' + data.count + ' 个候选；不会自动安装') : (data.message || '没有找到候选'));
    } catch (e) {
      renderSkillCandidates({ candidates: [], message: '搜索失败' });
      setState('agentSkillState', '搜索失败：' + e.message);
    }
  }

  async function agentSaveSkillSettings() {
    const auto = !!($('#agentSkillAutoInstall') && $('#agentSkillAutoInstall').checked);
    const ask = !!($('#agentSkillAskName') && $('#agentSkillAskName').checked) ? false : true;
    setState('agentSkillState', '保存技能设置中…');
    try {
      await api('/api/product/settings/extensions/skills/settings', {
        method: 'POST', body: JSON.stringify({ auto_install: auto, ask_name: ask })
      });
      setState('agentSkillState', '技能设置已保存');
      await loadAgentExt();
    } catch (e) {
      setState('agentSkillState', '保存失败：' + e.message);
    }
  }

  async function agentAcceptSkillName(id) {
    setState('agentSkillState', '确认建议名中…');
    try {
      const result = await skillFetch('/api/product/settings/extensions/skills/' + encodeURIComponent(id) + '/rename', {
        method: 'POST', body: JSON.stringify({ accept_suggestion: true })
      });
      if (!result.r.ok) throw new Error(skillError(result));
      setState('agentSkillState', '已确认建议名：' + (result.data.display_name || ''));
      await loadAgentExt();
    } catch (e) {
      setState('agentSkillState', '确认失败：' + e.message);
    }
  }

  async function agentRenameSkill(id, current) {
    const next = window.prompt('新的显示名（不改技能 id、不改正文；旧名保留为别名）', current || '');
    if (next == null) return;
    const name = String(next).trim();
    if (!name) { setState('agentSkillState', '显示名不能为空'); return; }
    setState('agentSkillState', '改名中…');
    try {
      const result = await skillFetch('/api/product/settings/extensions/skills/' + encodeURIComponent(id) + '/rename', {
        method: 'POST', body: JSON.stringify({ display_name: name })
      });
      if (!result.r.ok) throw new Error(skillError(result));
      setState('agentSkillState', '已改名为：' + (result.data.display_name || name));
      await loadAgentExt();
    } catch (e) {
      setState('agentSkillState', '改名失败：' + e.message);
    }
  }

  async function agentToggleSkill(id, enabled) {
    setState('agentSkillState', enabled ? '停用技能中…' : '启用技能中…');
    try {
      const result = await skillFetch('/api/product/settings/extensions/skills/' + encodeURIComponent(id) + '/toggle', {
        method: 'POST', body: JSON.stringify({ enabled: !enabled })
      });
      if (!result.r.ok) throw new Error(skillError(result));
      setState('agentSkillState', result.data.enabled ? '技能已启用' : '技能已停用');
      await loadAgentExt();
    } catch (e) {
      setState('agentSkillState', '启停失败：' + e.message);
    }
  }

  async function loadAgentExt() {
    setState('agentExtState', '读取中…');
    try {
      const data = await api('/api/product/settings/extensions');
      S.ext = data;
      const runtime = data.plugin_runtime || { enabled: !!data.plugin_runtime_enabled, connected: false };
      const rt = $('#agentExtRuntime');
      if (rt) {
        rt.textContent = '插件运行时：' + (runtime.enabled ? (runtime.connected ? '已启用 · 已连接' : '已启用 · 未连接') : '未启用（plugin.enable=false）');
      }
      renderCatalog(data.catalog || [], runtime);
      renderPlugins(data.plugins || [], runtime);
      renderSkills(data.skills || []);
      const skillSettings = data.skill_settings || {};
      const auto = $('#agentSkillAutoInstall');
      if (auto) auto.checked = skillSettings.auto_install !== false;
      const ask = $('#agentSkillAskName');
      if (ask) ask.checked = skillSettings.ask_name === false;
      const invalid = (data.invalid_catalog || []).length;
      setState('agentExtState', data.error ? '部分读取失败：' + data.error : ('已载入' + (invalid ? '；静态目录有 ' + invalid + ' 项未通过校验' : '')));
    } catch (e) {
      setState('agentExtState', '读取失败：' + e.message);
    }
  }

  async function agentInstallEntry(id) {
    setState('agentExtState', '安装中…');
    try {
      const data = await api('/api/product/settings/extensions/install', { method: 'POST', body: JSON.stringify({ id }) });
      setState('agentExtState', '已安装：' + ((data.plugin || {}).name || id));
      await loadAgentExt();
    } catch (e) { setState('agentExtState', '安装失败：' + e.message); }
  }

  async function agentTogglePlugin(id, current) {
    setState('agentExtState', current ? '停用中…' : '启用中…');
    try {
      await api('/api/product/settings/extensions/plugins/' + pluginPath(id) + '/toggle', { method: 'POST', body: JSON.stringify({ enabled: !current }) });
      setState('agentExtState', current ? '已停用' : '已启用');
      await loadAgentExt();
    } catch (e) { setState('agentExtState', '启停失败：' + e.message); }
  }

  async function agentAttachPlugin(id, enabled) {
    setState('agentExtState', enabled ? '挂接中…' : '取消挂接中…');
    try {
      await api('/api/product/settings/extensions/plugins/' + pluginPath(id) + '/attach', { method: 'POST', body: JSON.stringify({ role: 'chat', enabled }) });
      setState('agentExtState', enabled ? '已挂接对话助手（工具已加入上限白名单）' : '已取消挂接对话助手');
      await loadAgentExt();
    } catch (e) { setState('agentExtState', '挂接失败：' + e.message); }
  }

  async function agentAuthorizeWriting(id, enabled) {
    setState('agentExtState', enabled ? '授权写作角色中…' : '取消写作授权中…');
    try {
      await api('/api/product/settings/extensions/plugins/' + pluginPath(id) + '/attach', { method: 'POST', body: JSON.stringify({ role: 'writing', enabled }) });
      setState('agentExtState', enabled ? '已授权写作角色（仅 A3–A7，且只使用本次技能声明的工具）' : '已取消写作授权（不影响对话助手挂接）');
      await loadAgentExt();
    } catch (e) { setState('agentExtState', '写作授权失败：' + e.message); }
  }

  async function agentUninstallPlugin(id) {
    if (!window.confirm('卸载插件 ' + id + '？原有配置数据保留，插件文件与安装记录移除。')) return;
    setState('agentExtState', '卸载中…');
    try {
      await api('/api/product/settings/extensions/plugins/' + pluginPath(id), { method: 'DELETE' });
      setState('agentExtState', '已卸载');
      await loadAgentExt();
    } catch (e) { setState('agentExtState', '卸载失败：' + e.message); }
  }

  async function agentUploadFile(url, inputId) {
    const input = $('#' + inputId);
    const file = input && input.files && input.files[0];
    if (!file) return;
    setState('agentExtState', '上传安装中…');
    try {
      const form = new FormData();
      form.append('file', file);
      const r = await fetch(url, { method: 'POST', body: form });
      let data = null;
      try { data = await r.json(); } catch (e) { data = null; }
      if (!r.ok) throw new Error((data && (data.message || data.error)) || ('请求失败（HTTP ' + r.status + '）'));
      setState('agentExtState', '已安装：' + (data.name || (data.plugin || {}).name || file.name));
      if (input) input.value = '';
      await loadAgentExt();
    } catch (e) {
      setState('agentExtState', '上传失败：' + e.message);
    }
  }

  function agentUploadPlugin() { return agentUploadFile('/api/product/settings/extensions/upload', 'agentPluginFile'); }
  function agentUploadSkill() { return agentUploadFile('/api/product/settings/extensions/skills/upload', 'agentSkillFile'); }

  async function agentDeleteSkill(name) {
    if (!window.confirm('卸载技能 ' + name + '？内置技能不可卸载。')) return;
    setState('agentExtState', '卸载技能中…');
    try {
      await api('/api/product/settings/extensions/skills/' + encodeURIComponent(name), { method: 'DELETE' });
      setState('agentExtState', '技能已卸载');
      await loadAgentExt();
    } catch (e) { setState('agentExtState', '技能卸载失败：' + e.message); }
  }

  async function agentLoadLicenses() {
    const box = $('#aboutLicenses');
    if (!box) return;
    try {
      const data = await api('/api/product/settings/extensions/licenses');
      const files = data.files || [];
      box.innerHTML = files.length
        ? files.map(file => `<button type="button" class="btn sm" style="margin:0 8px 8px 0" onclick="agentShowLicense(${jarg(file.name)})">${esc(file.title || file.name)}</button>`).join('') + '<div class="agent-meta">点击查看许可证全文或第三方组件清单。</div>'
        : '<div class="empty">没有找到许可证文件。</div>';
    } catch (e) {
      box.textContent = '读取许可证失败：' + e.message;
    }
  }

  async function agentShowLicense(name) {
    const pre = $('#aboutLicenseText');
    if (!pre) return;
    pre.style.display = 'block';
    pre.textContent = '读取中…';
    try {
      const r = await fetch('/api/product/settings/extensions/licenses/' + encodeURIComponent(name));
      const text = await r.text();
      if (!r.ok) {
        let msg = text;
        try { msg = JSON.parse(text).error || text; } catch (e) { /* text/plain */ }
        throw new Error(msg);
      }
      pre.textContent = text;
    } catch (e) {
      pre.textContent = '读取失败：' + e.message;
    }
  }

  /* ------------------------------------------------------------------ 权限与出站 */
  function parseJSONObject(text, label) {
    const raw = String(text || '').trim();
    if (!raw) return {};
    let value;
    try { value = JSON.parse(raw); } catch (e) { throw new Error(label + ' 不是合法 JSON'); }
    if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error(label + ' 必须是 JSON 对象');
    return value;
  }

  async function loadAgentPolicy() {
    setState('agentPolicyState', '读取中…');
    try {
      const data = await api('/api/product/settings/policy');
      const values = data.values || {};
      S.policy = values;
      $('#agentPolicyName').value = values.product_name || '';
      $('#agentPolicyInbound').value = JSON.stringify(values.inbound_allowlist_json || {}, null, 2);
      $('#agentPolicyOutbound').value = JSON.stringify(values.outbound_allowlist_json || {}, null, 2);
      const flags = values.feature_flags_json || {};
      $('#agentPolicyGroupAllow').checked = !!flags.group_allow;
      setState('agentPolicyState', '已载入');
    } catch (e) {
      setState('agentPolicyState', '读取失败：' + e.message);
    }
  }

  async function saveAgentPolicy() {
    let inbound, outbound;
    try {
      inbound = parseJSONObject($('#agentPolicyInbound').value, '入站白名单');
      outbound = parseJSONObject($('#agentPolicyOutbound').value, '出站白名单');
    } catch (e) { setState('agentPolicyState', e.message); return; }
    const flags = Object.assign({}, (S.policy && S.policy.feature_flags_json) || {}, {
      group_allow: !!$('#agentPolicyGroupAllow').checked
    });
    const values = {
      product_name: ($('#agentPolicyName').value || '').trim(),
      inbound_allowlist_json: inbound,
      outbound_allowlist_json: outbound,
      feature_flags_json: flags
    };
    if (!values.product_name) { setState('agentPolicyState', '产品显示名不能为空'); return; }
    setState('agentPolicyState', '保存中…');
    try {
      await api('/api/product/settings/policy', { method: 'PUT', body: JSON.stringify({ values }) });
      await loadAgentPolicy();
      setState('agentPolicyState', '权限与出站已保存');
    } catch (e) { setState('agentPolicyState', '保存失败：' + e.message); }
  }

  /* ------------------------------------------------------------------ 对外 */
  window.KB_AGENT_LOAD = function (key) {
    if (key === 'agent_model') loadAgentModel();
    else if (key === 'agent_chat') loadAgentChat();
    else if (key === 'agent_channels') loadAgentChannels();
    else if (key === 'agent_flow') loadAgentFlow();
    else if (key === 'agent_ext') loadAgentExt();
    else if (key === 'agent_policy') loadAgentPolicy();
  };

  Object.assign(window, {
    loadAgentModel, loadAgentChat, loadAgentChannels,
    agentSaveProvider, agentResetProvider, agentEditProvider, agentDeleteProvider, agentApplyPreset,
    agentScanModels, agentImportScanned,
    agentSaveModel, agentTestModel, agentSetDefault, agentSetDefaultTo, agentSetReasoning, agentDeleteModel,
    saveAgentChat, testAgentChat,
    agentToggleChannel, agentStartQr, agentStartSetup, agentStartSlackSetup, agentOpenSlackSetup,
    agentCloseSlackSetup, agentCancelQr, saveInbound,
    onChannelPlatformChange, saveAgentChannel,
    loadAgentFlow, saveAgentRole, applyAgentFlowUnifiedModel, saveAgentFlowPolicy,
    loadAgentExt, loadAgentPolicy, saveAgentPolicy,
    agentInstallEntry, agentTogglePlugin, agentAttachPlugin, agentAuthorizeWriting, agentUninstallPlugin,
    agentUploadPlugin, agentUploadSkill, agentDeleteSkill, agentLoadLicenses, agentShowLicense,
    agentInstallSkillUrl, agentInstallSkillFromCandidate, agentSearchSkillCandidates,
    agentSaveSkillSettings, agentAcceptSkillName, agentRenameSkill, agentToggleSkill
  });

  if (document.readyState !== 'loading') {
    const hash = (location.hash || '#general').replace(/^#/, '');
    if (hash.indexOf('agent_') === 0) window.KB_AGENT_LOAD(hash);
  }

  window.agentLoadLicenses = agentLoadLicenses;
})();
