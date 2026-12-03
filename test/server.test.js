'use strict';
process.env.ALLOW_PRIVATE = '1';
const test = require('node:test');
const assert = require('node:assert');
const http = require('node:http');
const app = require('../server');
const L = require('../lib');

const sse = (arr) => arr.map((o) => `data: ${typeof o === 'string' ? o : JSON.stringify(o)}\n\n`).join('');
const mock = http.createServer((req, res) => {
  if (req.url.endsWith('/models')) { res.setHeader('content-type', 'application/json'); return res.end(JSON.stringify({ data: [{ id: 'b' }, { id: 'a' }] })); }
  res.setHeader('content-type', 'text/event-stream');
  if (req.url.endsWith('/messages')) return res.end(sse([{ type: 'content_block_delta', delta: { text: 'Hi' } }, { type: 'content_block_delta', delta: { text: '!' } }]));
  res.end(sse([{ choices: [{ delta: { content: 'Hel' } }] }, { choices: [{ delta: { content: 'lo' } }] }, '[DONE]']));
});

test('proxy streams openai + anthropic, lists models, blocks private', async (t) => {
  await new Promise((r) => mock.listen(0, r));
  await new Promise((r) => app.listen(0, r));
  t.after(() => { mock.close(); app.close(); });
  const base = `http://127.0.0.1:${app.address().port}`;
  const m = `http://127.0.0.1:${mock.address().port}`;
  const post = (p, b) => fetch(base + p, { method: 'POST', body: JSON.stringify(b) });
  const deltas = async (r) => (await r.text()).split('\n\n').filter((l) => l.startsWith('data: {')).map((l) => JSON.parse(l.slice(6)).delta).join('');

  assert.equal(await deltas(await post('/api/chat', { provider: 'openai', baseUrl: m, model: 'x', messages: [{ role: 'user', content: 'hi' }] })), 'Hello');
  assert.equal(await deltas(await post('/api/chat', { provider: 'anthropic', baseUrl: m, model: 'x', messages: [{ role: 'user', content: 'hi' }] })), 'Hi!');
  assert.deepEqual((await (await post('/api/models', { provider: 'openai', baseUrl: m })).json()).models, ['a', 'b']);
  assert.equal((await fetch(base + '/')).status, 200);
  const t1 = await (await post('/api/test', { provider: 'openai', baseUrl: m })).json();
  assert.ok(t1.ok && t1.models.length === 2);
  const t2 = await (await post('/api/test', { provider: 'openai', baseUrl: m, model: 'x' })).json();
  assert.ok(t2.ok && /Hel/.test(t2.message));
  const t3 = await (await post('/api/test', { provider: 'openai', baseUrl: 'http://127.0.0.1:1', model: 'x' })).json();
  assert.equal(t3.ok, false);
  assert.notEqual((await fetch(base + '/..%2fserver.js')).status, 200);
});

test('private IP detection', () => {
  assert.ok(L.isPrivateIp('10.0.0.1') && L.isPrivateIp('127.0.0.1') && L.isPrivateIp('::1'));
  assert.ok(!L.isPrivateIp('8.8.8.8'));
});
