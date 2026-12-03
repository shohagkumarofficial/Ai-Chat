(() => {
  'use strict';
  const $ = (id) => document.getElementById(id);
  const load = (k, d) => { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } };
  const save = (k, v) => localStorage.setItem(k, JSON.stringify(v));
  const uid = () => Math.random().toString(36).slice(2, 10);
  const PRESETS = {
    openai: 'https://api.openai.com/v1',
    anthropic: 'https://api.anthropic.com/v1',
    gemini: 'https://generativelanguage.googleapis.com/v1beta',
  };

  let apis = load('apis', []);
  let chats = load('chats', []);
  let currentId = load('current', null);
  let editingId = null;
  let abort = null;

  const cur = () => chats.find((c) => c.id === currentId);
  const persist = () => { save('apis', apis); save('chats', chats); save('current', currentId); };

  const esc = (s) => s.replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  function md(text) {
    const parts = text.split(/```/);
    return parts.map((p, i) => {
      if (i % 2) {
        const nl = p.indexOf('\n');
        return `<pre><code>${esc(nl >= 0 ? p.slice(nl + 1) : p)}</code></pre>`;
      }
      return esc(p).replace(/`([^`\n]+)`/g, '<code>$1</code>').replace(/\*\*([^*\n]+)\*\*/g, '<b>$1</b>');
    }).join('');
  }

  function newChat() {
    const c = { id: uid(), title: 'নতুন চ্যাট', messages: [], apiId: apis[0]?.id || null, model: apis[0]?.model || '', system: '', temperature: null, maxTokens: null };
    chats.unshift(c); currentId = c.id; persist(); render();
  }

  function renderList() {
    $('chatList').innerHTML = '';
    chats.forEach((c) => {
      const li = document.createElement('li');
      if (c.id === currentId) li.className = 'active';
      li.innerHTML = `<span>${esc(c.title)}</span><b title="Delete">✕</b>`;
      li.onclick = () => { currentId = c.id; persist(); render(); $('sidebar').classList.remove('open'); };
      li.querySelector('b').onclick = (e) => {
        e.stopPropagation();
        chats = chats.filter((x) => x.id !== c.id);
        if (currentId === c.id) currentId = chats[0]?.id || null;
        persist(); render();
      };
      $('chatList').appendChild(li);
    });
  }

  function renderHeader() {
    const c = cur();
    const sel = $('apiSelect');
    sel.innerHTML = apis.length ? '' : '<option value="">— API যোগ করুন —</option>';
    apis.forEach((a) => sel.add(new Option(a.name, a.id)));
    if (c && c.apiId) sel.value = c.apiId;
    renderModels();
  }

  function renderModels(list) {
    const c = cur();
    const sel = $('modelSelect');
    const models = list || (sel._models || []);
    sel._models = models;
    sel.innerHTML = '';
    const all = [...new Set([c?.model, ...models].filter(Boolean))];
    all.forEach((m) => sel.add(new Option(m, m)));
    sel.add(new Option('+ কাস্টম মডেল…', '__custom'));
    if (c?.model) sel.value = c.model;
  }

  async function fetchModels() {
    const c = cur(); const api = apis.find((a) => a.id === c?.apiId);
    if (!api) return renderModels([]);
    try {
      const r = await fetch('/api/models', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ provider: api.provider, baseUrl: api.baseUrl, apiKey: api.key }) });
      const j = await r.json();
      if (r.ok) { renderModels(j.models); if (!c.model && j.models[0]) { c.model = j.models[0]; persist(); renderModels(j.models); } }
    } catch { /* model list is optional */ }
  }

  function renderMessages() {
    const box = $('messages'); const c = cur();
    box.innerHTML = '';
    if (!c || !c.messages.length) { box.innerHTML = '<div class="empty"><h2>আপনার নিজের API দিয়ে চ্যাট করুন</h2><p>OpenAI, Anthropic, Gemini বা যেকোনো OpenAI-compatible Base URL</p></div>'; return; }
    c.messages.forEach((m) => addBubble(m.role, m.content));
    box.scrollTop = box.scrollHeight;
  }

  function addBubble(role, text) {
    const d = document.createElement('div');
    d.className = `msg ${role}`;
    d.innerHTML = role === 'user' ? esc(text) : md(text);
    $('messages').appendChild(d);
    return d;
  }

  function render() { renderList(); renderHeader(); renderMessages(); fetchModels(); }

  async function send(text) {
    let c = cur();
    if (!c) { newChat(); c = cur(); }
    const api = apis.find((a) => a.id === c.apiId);
    if (!api) { $('apiDlg').showModal(); return; }
    if (!c.model) { addBubble('error', 'একটি মডেল বেছে নিন বা লিখুন।'); return; }
    if (!c.messages.length) c.title = text.slice(0, 40);
    c.messages.push({ role: 'user', content: text });
    persist(); renderList();
    if (c.messages.length === 1) $('messages').innerHTML = '';
    addBubble('user', text);
    const bubble = addBubble('assistant', '…');
    const box = $('messages');
    let out = '';
    $('send').textContent = 'থামান';
    abort = new AbortController();
    try {
      const r = await fetch('/api/chat', {
        method: 'POST', headers: { 'content-type': 'application/json' }, signal: abort.signal,
        body: JSON.stringify({
          provider: api.provider, baseUrl: api.baseUrl, apiKey: api.key, model: c.model,
          system: c.system, temperature: c.temperature, maxTokens: c.maxTokens, messages: c.messages,
        }),
      });
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || r.statusText);
      const reader = r.body.getReader(); const dec = new TextDecoder(); let buf = '';
      for (;;) {
        const { done, value } = await reader.read();
        if (done) break;
        buf += dec.decode(value, { stream: true });
        let i;
        while ((i = buf.indexOf('\n\n')) !== -1) {
          const line = buf.slice(0, i).replace(/^data: ?/, ''); buf = buf.slice(i + 2);
          if (line === '[DONE]') continue;
          const j = JSON.parse(line);
          if (j.error) throw new Error(j.error);
          out += j.delta || '';
          bubble.innerHTML = md(out);
          box.scrollTop = box.scrollHeight;
        }
      }
    } catch (e) {
      if (e.name !== 'AbortError') { bubble.className = 'msg error'; bubble.textContent = `Error: ${e.message}`; }
    }
    if (out) c.messages.push({ role: 'assistant', content: out });
    else if (bubble.className.indexOf('error') < 0) bubble.remove();
    if (!out) c.messages.pop();
    abort = null; $('send').textContent = 'পাঠান'; persist();
  }

  $('composer').onsubmit = (e) => {
    e.preventDefault();
    if (abort) return abort.abort();
    const t = $('input').value.trim();
    if (!t) return;
    $('input').value = ''; $('input').style.height = 'auto';
    send(t);
  };
  $('input').onkeydown = (e) => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); $('composer').requestSubmit(); } };
  $('input').oninput = (e) => { e.target.style.height = 'auto'; e.target.style.height = `${e.target.scrollHeight}px`; };
  $('newChat').onclick = newChat;
  $('menu').onclick = () => $('sidebar').classList.toggle('open');
  $('apiSelect').onchange = (e) => { const c = cur() || (newChat(), cur()); c.apiId = e.target.value; const a = apis.find((x) => x.id === c.apiId); c.model = a?.model || ''; persist(); renderHeader(); fetchModels(); };
  $('modelSelect').onchange = (e) => {
    const c = cur() || (newChat(), cur());
    if (e.target.value === '__custom') { const m = prompt('মডেলের নাম:'); if (m) c.model = m.trim(); } else c.model = e.target.value;
    persist(); renderModels();
  };
  $('sysBtn').onclick = () => { const c = cur() || (newChat(), cur()); $('sysText').value = c.system || ''; $('temp').value = c.temperature ?? ''; $('maxTok').value = c.maxTokens ?? ''; $('sysDlg').showModal(); };
  $('sysDlg').onclose = () => { const c = cur(); if (!c) return; c.system = $('sysText').value; c.temperature = $('temp').value === '' ? null : Number($('temp').value); c.maxTokens = $('maxTok').value === '' ? null : Number($('maxTok').value); persist(); };

  function renderApis() {
    const box = $('apiItems'); box.innerHTML = '';
    apis.forEach((a) => {
      const d = document.createElement('div'); d.className = 'apiItem';
      d.innerHTML = `<div>${esc(a.name)}<small>${esc(a.provider)} · ${esc(a.baseUrl || PRESETS[a.provider])}</small></div><div><button type="button" class="ghost">টেস্ট</button><button type="button" class="ghost">এডিট</button><button type="button" class="ghost">মুছুন</button></div>`;
      const [tst, ed, del] = d.querySelectorAll('button');
      tst.onclick = () => runTest({ provider: a.provider, baseUrl: a.baseUrl, apiKey: a.key, model: a.model }, `"${a.name}" টেস্ট হচ্ছে`);
      ed.onclick = () => { editingId = a.id; $('formTitle').textContent = 'API এডিট'; $('fName').value = a.name; $('fProvider').value = a.provider; $('fBase').value = a.baseUrl || ''; $('fKey').value = a.key || ''; $('fModel').value = a.model || ''; };
      del.onclick = () => { apis = apis.filter((x) => x.id !== a.id); chats.forEach((c) => { if (c.apiId === a.id) c.apiId = apis[0]?.id || null; }); persist(); renderApis(); render(); };
      box.appendChild(d);
    });
  }
  const formCfg = () => ({ provider: $('fProvider').value, baseUrl: $('fBase').value.trim(), apiKey: $('fKey').value.trim(), model: $('fModel').value.trim() });
  function status(kind, text) { const el = $('fStatus'); el.hidden = false; el.className = `status ${kind}`; el.textContent = text; }
  async function runTest(cfg, label) {
    status('wait', `${label}…`);
    try {
      const r = await fetch('/api/test', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(cfg) });
      const j = await r.json();
      if (j.ok) status('ok', `${j.message} · ${j.ms}ms`); else status('bad', `✗ ${j.error || 'ব্যর্থ'}${j.ms ? ` · ${j.ms}ms` : ''}`);
      return j;
    } catch (e) { status('bad', `✗ ${e.message}`); return { ok: false }; }
  }
  function showModels(models) {
    $('fModelList').innerHTML = ''; $('modelPick').innerHTML = '';
    models.forEach((m) => {
      $('fModelList').appendChild(new Option(m, m));
      const b = document.createElement('button'); b.type = 'button'; b.textContent = m;
      if (m === $('fModel').value.trim()) b.className = 'sel';
      b.onclick = () => { $('fModel').value = m; showModels(models); status('wait', `মডেল বেছে নেওয়া হয়েছে: ${m} — "মডেল টেস্ট" চাপুন`); };
      $('modelPick').appendChild(b);
    });
  }
  $('fTest').onclick = async () => { const j = await runTest({ ...formCfg(), model: '' }, 'API যাচাই হচ্ছে'); if (j.ok && j.models) showModels(j.models); };
  $('fFetch').onclick = async () => {
    const j = await runTest({ ...formCfg(), model: '' }, 'মডেল ফেচ হচ্ছে');
    if (j.ok) { showModels(j.models); status('ok', `${j.models.length}টি মডেল পাওয়া গেছে — একটি বেছে নিন`); }
  };
  $('fTestModel').onclick = async () => {
    const cfg = formCfg();
    if (!cfg.model) return status('bad', 'আগে একটি মডেল বেছে নিন বা লিখুন');
    const j = await runTest(cfg, `মডেল "${cfg.model}" টেস্ট হচ্ছে`);
    if (!j.ok) $('fStatus').textContent += ' — অন্য মডেল বেছে নিন বা "মডেল ফেচ" করুন';
  };
  function resetForm() {
    editingId = null; $('formTitle').textContent = 'নতুন API যোগ করুন';
    ['fName', 'fBase', 'fKey', 'fModel'].forEach((i) => { $(i).value = ''; });
    $('fStatus').hidden = true; $('modelPick').innerHTML = ''; $('fModelList').innerHTML = '';
  }
  $('fProvider').onchange = () => { $('fBase').placeholder = PRESETS[$('fProvider').value]; };
  $('manageApis').onclick = () => { renderApis(); $('apiDlg').showModal(); };
  $('apiClose').onclick = () => $('apiDlg').close();
  $('fCancel').onclick = resetForm;
  $('fSave').onclick = () => {
    const name = $('fName').value.trim();
    if (!name) return $('fName').focus();
    const data = { name, provider: $('fProvider').value, baseUrl: $('fBase').value.trim(), key: $('fKey').value.trim(), model: $('fModel').value.trim() };
    if (editingId) apis = apis.map((a) => (a.id === editingId ? { ...a, ...data } : a));
    else { const a = { id: uid(), ...data }; apis.push(a); const c = cur(); if (c && !c.apiId) { c.apiId = a.id; c.model = a.model; } }
    persist(); resetForm(); renderApis(); render();
  };
  $('apiDlg').addEventListener('close', resetForm);

  if (!chats.length) newChat(); else if (!cur()) currentId = chats[0].id;
  render();
  if (!apis.length) { renderApis(); $('apiDlg').showModal(); }
})();
