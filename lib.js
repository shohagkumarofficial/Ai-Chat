'use strict';
const dns = require('node:dns').promises;
const net = require('node:net');

const trim = (u) => String(u || '').trim().replace(/\/+$/, '');

function isPrivateIp(ip) {
  if (net.isIPv4(ip)) {
    const [a, b] = ip.split('.').map(Number);
    return a === 0 || a === 10 || a === 127 || (a === 169 && b === 254) ||
      (a === 172 && b >= 16 && b <= 31) || (a === 192 && b === 168) || (a === 100 && b >= 64 && b <= 127);
  }
  const l = ip.toLowerCase();
  if (l.startsWith('::ffff:')) return isPrivateIp(l.slice(7));
  return l === '::1' || l === '::' || l.startsWith('fc') || l.startsWith('fd') || l.startsWith('fe80');
}

// SSRF guard: the server proxies user-supplied URLs, so block internal targets.
async function assertPublicUrl(raw) {
  let u;
  try { u = new URL(raw); } catch { throw new Error('Invalid base URL'); }
  if (!/^https?:$/.test(u.protocol)) throw new Error('Base URL must be http(s)');
  if (process.env.ALLOW_PRIVATE === '1') return u;
  const host = u.hostname.replace(/^\[|\]$/g, '');
  const addrs = net.isIP(host) ? [{ address: host }] : await dns.lookup(host, { all: true });
  if (addrs.some((a) => isPrivateIp(a.address))) throw new Error('Private/local addresses are not allowed');
  return u;
}

const DEFAULTS = {
  openai: 'https://api.openai.com/v1',
  anthropic: 'https://api.anthropic.com/v1',
  gemini: 'https://generativelanguage.googleapis.com/v1beta',
};

function baseFor(c) {
  return trim(c.baseUrl) || DEFAULTS[c.provider] || DEFAULTS.openai;
}

function buildChat(c) {
  const base = baseFor(c);
  const msgs = (c.messages || []).map((m) => ({ role: m.role, content: String(m.content) }));
  const temp = typeof c.temperature === 'number' ? c.temperature : undefined;
  const max = Number(c.maxTokens) > 0 ? Number(c.maxTokens) : undefined;
  const json = { 'content-type': 'application/json' };

  if (c.provider === 'anthropic') {
    const body = { model: c.model, messages: msgs, stream: true, max_tokens: max || 4096 };
    if (c.system) body.system = c.system;
    if (temp !== undefined) body.temperature = temp;
    return { url: `${base}/messages`, init: { method: 'POST', headers: { ...json, 'x-api-key': c.apiKey || '', 'anthropic-version': '2023-06-01' }, body: JSON.stringify(body) } };
  }
  if (c.provider === 'gemini') {
    const body = {
      contents: msgs.map((m) => ({ role: m.role === 'assistant' ? 'model' : 'user', parts: [{ text: m.content }] })),
      generationConfig: {},
    };
    if (c.system) body.systemInstruction = { parts: [{ text: c.system }] };
    if (temp !== undefined) body.generationConfig.temperature = temp;
    if (max) body.generationConfig.maxOutputTokens = max;
    const model = encodeURIComponent(String(c.model).replace(/^models\//, ''));
    return { url: `${base}/models/${model}:streamGenerateContent?alt=sse`, init: { method: 'POST', headers: { ...json, 'x-goog-api-key': c.apiKey || '' }, body: JSON.stringify(body) } };
  }
  const all = c.system ? [{ role: 'system', content: c.system }, ...msgs] : msgs;
  const body = { model: c.model, messages: all, stream: true };
  if (temp !== undefined) body.temperature = temp;
  if (max) body.max_tokens = max;
  const headers = { ...json };
  if (c.apiKey) headers.authorization = `Bearer ${c.apiKey}`;
  return { url: `${base}/chat/completions`, init: { method: 'POST', headers, body: JSON.stringify(body) } };
}

function buildModels(c) {
  const base = baseFor(c);
  if (c.provider === 'anthropic') return { url: `${base}/models?limit=100`, init: { headers: { 'x-api-key': c.apiKey || '', 'anthropic-version': '2023-06-01' } } };
  if (c.provider === 'gemini') return { url: `${base}/models?pageSize=100`, init: { headers: { 'x-goog-api-key': c.apiKey || '' } } };
  return { url: `${base}/models`, init: { headers: c.apiKey ? { authorization: `Bearer ${c.apiKey}` } : {} } };
}

function parseModels(provider, data) {
  if (provider === 'gemini') {
    return (data.models || []).filter((m) => (m.supportedGenerationMethods || []).includes('generateContent')).map((m) => m.name.replace(/^models\//, ''));
  }
  return (data.data || data.models || []).map((m) => m.id || m.name).filter(Boolean).sort();
}

function extractDelta(provider, j) {
  if (provider === 'anthropic') return j.type === 'content_block_delta' && j.delta ? j.delta.text || '' : '';
  if (provider === 'gemini') {
    const parts = (j.candidates && j.candidates[0] && j.candidates[0].content && j.candidates[0].content.parts) || [];
    return parts.map((p) => p.text || '').join('');
  }
  return (j.choices && j.choices[0] && j.choices[0].delta && j.choices[0].delta.content) || '';
}

// Incremental SSE parser: returns a function mapping a text chunk to complete data payloads.
function sseParser() {
  let buf = '';
  return (chunk) => {
    buf += chunk.replace(/\r\n/g, '\n');
    const out = [];
    let i;
    while ((i = buf.indexOf('\n\n')) !== -1) {
      const ev = buf.slice(0, i);
      buf = buf.slice(i + 2);
      const data = ev.split('\n').filter((l) => l.startsWith('data:')).map((l) => l.slice(5).trimStart()).join('\n');
      if (data) out.push(data);
    }
    return out;
  };
}

module.exports = { assertPublicUrl, buildChat, buildModels, parseModels, extractDelta, sseParser, isPrivateIp, baseFor };
