#!/usr/bin/env node
/**
 * Differential network-decision check between baseline lists and a candidate merged list.
 *
 * Uses @gorhill/ubo-core. Runs two separate node processes because SNFE is a singleton.
 */
import fs from 'fs/promises';
import path from 'path';
import { spawnSync } from 'child_process';

function arg(name, def = undefined) {
  const i = process.argv.indexOf(name);
  if (i === -1) return def;
  return process.argv[i + 1] ?? def;
}

const baselineArg = arg('--baseline');
const candidate = arg('--candidate');
const requestsFile = arg('--requests');
const outPath = arg('--out');
const uboModule = arg('--ubo-module', '@gorhill/ubo-core');
if (!baselineArg || !candidate || !requestsFile) {
  console.error('Usage: node tests/ubo/diff_check.mjs --baseline "a.txt,b.txt" --candidate merged.txt --requests requests.jsonl [--out report.json]');
  process.exit(2);
}

function runEval(lists, requests, out) {
  const args = ['tests/ubo/eval_requests.mjs', '--lists', lists, '--requests', requests, '--out', out, '--ubo-module', uboModule];
  const proc = spawnSync(process.execPath, args, { cwd: process.cwd(), encoding: 'utf8', maxBuffer: 50 * 1024 * 1024 });
  if (proc.status !== 0) {
    throw new Error(`eval failed (${proc.status}): ${proc.stderr || proc.stdout}`);
  }
  return JSON.parse(fsSyncRead(out));
}

import { readFileSync as fsSyncReadFile } from 'fs';
function fsSyncRead(p) { return fsSyncReadFile(p, 'utf8'); }

async function main() {
  const tmpDir = path.resolve('dist/ubo-verify');
  await fs.mkdir(tmpDir, { recursive: true });
  const baseOut = path.join(tmpDir, 'baseline-decisions.json');
  const candOut = path.join(tmpDir, 'candidate-decisions.json');

  runEval(baselineArg, requestsFile, baseOut);
  runEval(path.resolve(candidate), requestsFile, candOut);

  const base = JSON.parse(await fs.readFile(baseOut, 'utf8'));
  const cand = JSON.parse(await fs.readFile(candOut, 'utf8'));
  const diffs = [];
  let same = 0;
  const n = Math.max(base.results.length, cand.results.length);
  for (let i = 0; i < n; i++) {
    const a = base.results[i];
    const b = cand.results[i];
    if (JSON.stringify(a?.decision) === JSON.stringify(b?.decision)) same++;
    else diffs.push({ request: a?.request || b?.request, baseline: a?.decision, candidate: b?.decision });
  }

  // Expectation check is evaluated against candidate decisions.
  const expectFailures = [];
  for (const row of (cand.results || [])) {
    if (row.expect && row.expectOk === false) {
      expectFailures.push({ request: row.request, expect: row.expect, decision: row.decision, comment: row.comment });
    }
  }

  const report = {
    ok: diffs.length === 0 && expectFailures.length === 0,
    engine: uboModule,
    baseline: baselineArg.split(',').map(s => path.resolve(s.trim())).filter(Boolean),
    candidate: path.resolve(candidate),
    requestsFile: path.resolve(requestsFile),
    total: n,
    same,
    diffs: diffs.length,
    diffSamples: diffs.slice(0, 200),
    expectFailures: expectFailures.length,
    expectFailureSamples: expectFailures.slice(0, 200),
  };
  const payload = JSON.stringify(report, null, 2);
  if (outPath) {
    await fs.mkdir(path.dirname(outPath), { recursive: true });
    await fs.writeFile(path.resolve(outPath), payload + '\n', 'utf8');
  }
  console.log(payload);
  if (diffs.length > 0 || expectFailures.length > 0) process.exit(1);
}

main().catch((err) => { console.error(String(err && err.stack || err)); process.exit(1); });
