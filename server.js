'use strict';
const http = require('node:http');
const fs = require('node:fs');
const path = require('node:path');
const L = require('./lib');

const PUBLIC = path.join(__dirname, 'public');
const TYPES = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8', '.svg': 'image/svg+xml' };

function readJson(req, limit = 5e6) {
  return new Promise((resolve, reject) => {
    let n = 0; const parts = [];
    req.on('data', (c) => { n += c.length; if (n > limit) { reject(new Error('Body too large')); req.destroy(); } else parts.push(c); });
    req.on('end', () => { try { resolve(JSON.parse(Buffer.concat(parts).toString() || '{}')); } catch { reject(new Error('Invalid JSON')); } });
    req.on('error', reject);
  });
}

const send = (res, code, obj) => { res.writeHead(code, { 'content-type': 'application/json' }); res.end(JSON.stringify(obj)); };

async function upstream(built, signal) {
  await L.assertPublicUrl(built.url);
  return fetch(built.url, { ...built.init, signal, redirect: 'manual' });
}

async function errText(r) {
  const t = await r.text().catch(() => '');
  try {
    const j = JSON.parse(t);
    const e = j.error;
    return (e && (e.message || (typeof e === 'string' ? e : JSON.stringify(e)))) || j.message || t;
  } catch { return t || r.statusText; }
}

async function handleChat(req, res) {
  const cfg = await readJson(req);
  if (!cfg.model) return send(res, 400, { error: 'Model is required' });
  const ac = new AbortController();
  res.on('close', () => ac.abort());
  let r;
  try { r = await upstream(L.buildChat(cfg), ac.signal); } catch (e) { return send(res, 502, { error: e.message }); }
  if (!r.ok) return send(res, 502, { error: `Upstream ${r.status}: ${await errText(r)}` });
  res.writeHead(200, { 'content-type': 'text/event-stream', 'cache-control': 'no-cache, no-transform', 'x-accel-buffering': 'no' });
  const parse = L.sseParser();
  const dec = new TextDecoder();
  try {
    for await (const chunk of r.body) {
      for (const data of parse(dec.decode(chunk, { stream: true }))) {
        if (data === '[DONE]') continue;
        let j; try { j = JSON.parse(data); } catch { continue; }
        if (j.error) { res.write(`data: ${JSON.stringify({ error: j.error.message || String(j.error) })}\n\n`); continue; }
        const d = L.extractDelta(cfg.provider, j);
        if (d) res.write(`data: ${JSON.stringify({ delta: d })}\n\n`);
      }
    }
  } catch (e) { if (!ac.signal.aborted) res.write(`data: ${JSON.stringify({ error: e.message })}\n\n`); }
  res.write('data: [DONE]\n\n');
  res.end();
}

async function handleModels(req, res) {
  const cfg = await readJson(req);
  try {
    const r = await upstream(L.buildModels(cfg), AbortSignal.timeout(20000));
    if (!r.ok) return send(res, 502, { error: `Upstream ${r.status}: ${await errText(r)}` });
    send(res, 200, { models: L.parseModels(cfg.provider, await r.json()) });
  } catch (e) { send(res, 502, { error: e.message }); }
}

function serveStatic(req, res) {
  let p;
  try { p = path.normalize(decodeURIComponent(new URL(req.url, 'http://x').pathname)); } catch { res.writeHead(400); return res.end(); }
  if (p === path.sep) p = 'index.html';
  const file = path.join(PUBLIC, p);
  if (!file.startsWith(PUBLIC + path.sep)) { res.writeHead(403); return res.end(); }
  fs.readFile(file, (err, buf) => {
    if (err) { res.writeHead(404); return res.end('Not found'); }
    res.writeHead(200, { 'content-type': TYPES[path.extname(file)] || 'application/octet-stream' });
    res.end(buf);
  });
}

const server = http.createServer(async (req, res) => {
  try {
    if (req.method === 'POST' && req.url === '/api/chat') return await handleChat(req, res);
    if (req.method === 'POST' && req.url === '/api/models') return await handleModels(req, res);
    if (req.method === 'GET') return serveStatic(req, res);
    send(res, 405, { error: 'Method not allowed' });
  } catch (e) { if (!res.headersSent) send(res, 400, { error: e.message }); else res.end(); }
});

if (require.main === module) {
  const port = process.env.PORT || 3000;
  server.listen(port, () => console.log(`Ai-Chat listening on ${port}`));
}
module.exports = server;
