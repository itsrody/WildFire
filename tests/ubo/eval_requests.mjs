#!/usr/bin/env node
import fs from 'fs/promises';
import path from 'path';

function arg(name) { const i = process.argv.indexOf(name); return i === -1 ? undefined : process.argv[i + 1]; }
const listsArg = arg('--lists');
const requestsFile = arg('--requests');
const out = arg('--out');
const uboModule = arg('--ubo-module') || '@gorhill/ubo-core';
if (!listsArg || !requestsFile) { console.error('usage'); process.exit(2); }

const { StaticNetFilteringEngine: SNFE } = await import(uboModule);
const snfe = await SNFE.create();
const lists = [];
for (const p of listsArg.split(',').map(s=>s.trim()).filter(Boolean)) {
  lists.push({ name: path.basename(p), raw: await fs.readFile(path.resolve(p), 'utf8') });
}
await snfe.useLists(lists);
const raw = await fs.readFile(path.resolve(requestsFile), 'utf8');
const results = [];
for (const line of raw.split('\n')) {
  const s = line.trim(); if (!s || s.startsWith('#')) continue;
  const rec = JSON.parse(s);
  const req = { url: rec.url, type: rec.type || rec.requestType || 'other', originURL: rec.sourceUrl || rec.originURL || rec.documentUrl || new URL(rec.url).origin + '/' };
  const r = snfe.matchRequest(req);
  const result = (r === 1 || r === 2) ? r : 0; // 0=noop,1=block,2=allow
  let log = undefined;
  try { if (typeof snfe.toLogData === 'function') { const d = snfe.toLogData(); if (d && typeof d === 'object') { log = {}; for (const k of ['raw','regex','redirect','important','filter','result']) if (k in d) log[k]=d[k]; } } } catch {}
  const expect = rec.expect;
  let expectOk = null;
  if (expect) {
    const map = { block: 1, allow: 2, noop: 0 };
    expectOk = map[expect] === result;
  }
  results.push({ request: req, decision: { result, ...(log ? {log} : {}) }, expect, expectOk, comment: rec.comment || null });
}
const payload = JSON.stringify({ ok: true, count: results.length, results });
if (out) { await fs.mkdir(path.dirname(out), { recursive: true }); await fs.writeFile(path.resolve(out), payload + '\n'); }
console.log(payload);
