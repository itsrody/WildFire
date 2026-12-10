#!/usr/bin/env node
/**
 * Parse/load check for a filter list using uBlock Origin's static network filtering engine.
 *
 * Preferred API: @gorhill/ubo-core (pinned) - same engine as uBO.
 *
 * Usage:
 *   node tests/ubo/parse_check.mjs --list dist/filter.txt [--ubo-module @gorhill/ubo-core] [--out report.json]
 */
import fs from 'fs/promises';
import path from 'path';

function arg(name, def = undefined) {
  const i = process.argv.indexOf(name);
  if (i === -1) return def;
  return process.argv[i + 1] ?? def;
}

const listPath = arg('--list');
const outPath = arg('--out');
const uboModule = arg('--ubo-module', '@gorhill/ubo-core');
if (!listPath) {
  console.error('Usage: node tests/ubo/parse_check.mjs --list <filter.txt> [--ubo-module @gorhill/ubo-core] [--out report.json]');
  process.exit(2);
}

function countLines(text) {
  if (!text) return 0;
  const n = text.split('\n').length;
  return text.endsWith('\n') ? n - 1 : n;
}

async function main() {
  const raw = await fs.readFile(path.resolve(listPath), 'utf8');
  let SNFE;
  try {
    ({ StaticNetFilteringEngine: SNFE } = await import(uboModule));
  } catch (err) {
    console.error(`Failed to import ${uboModule}. Install a pinned version (e.g. npm i -D @gorhill/ubo-core@<version>) or pass --ubo-module.`);
    console.error(String(err && err.message || err));
    process.exit(2);
  }

  const snfe = await SNFE.create();
  const useListsResult = await snfe.useLists([{ name: path.basename(listPath), raw }]);

  // Best-effort stats extraction across ubo-core versions.
  let engineVersion = null;
  try {
    const pkgUrl = new URL('./package.json', import.meta.resolve(uboModule));
    const pkg = JSON.parse(await fs.readFile(pkgUrl, 'utf8'));
    engineVersion = pkg.version || null;
  } catch { /* ignore */ }

  const stats = {
    ok: true,
    engine: uboModule,
    engineVersion,
    list: path.resolve(listPath),
    lines: countLines(raw),
    useListsResult: useListsResult ?? null,
  };
  for (const k of ['processed', 'accepted', 'discarded', 'rejected', 'good', 'bad', 'errors']) {
    if (useListsResult && typeof useListsResult === 'object' && k in useListsResult) stats[k] = useListsResult[k];
  }

  const payload = JSON.stringify(stats, null, 2);
  if (outPath) {
    await fs.mkdir(path.dirname(outPath), { recursive: true });
    await fs.writeFile(path.resolve(outPath), payload + '\n', 'utf8');
  }
  console.log(payload);
}

main().catch((err) => {
  console.error(String(err && err.stack || err));
  process.exit(1);
});
