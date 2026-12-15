'use strict';
const { test, before, after } = require('node:test');
const assert = require('node:assert/strict');
const { spawnSync } = require('node:child_process');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

const root = path.resolve(__dirname, '..');
const modCli = path.join(root, 'tools', 'atlas-mod.cjs');
const mcpCli = path.join(root, 'tools', 'atlas-mcp.cjs');
const S = require('../web/scenarios.js');

const inputLines = [
  { jsonrpc: '2.0', id: 1, method: 'initialize', params: { protocolVersion: '2025-06-18', capabilities: {}, clientInfo: { name: 'mcp-test', version: '1.0.0' } } },
  { jsonrpc: '2.0', method: 'notifications/initialized', params: {} },
  { jsonrpc: '2.0', id: 2, method: 'tools/list', params: {} },
  { jsonrpc: '2.0', id: 3, method: 'tools/call', params: { name: 'atlas_summary', arguments: {} } },
  { jsonrpc: '2.0', id: 4, method: 'tools/call', params: { name: 'atlas_compare', arguments: { routeIndex: 0 } } },
  { jsonrpc: '2.0', id: 5, method: 'tools/call', params: { name: 'atlas_compare', arguments: { routeIndex: 0, cargoKg: 500 } } },
  { jsonrpc: '2.0', id: 6, method: 'tools/call', params: { name: 'atlas_compare', arguments: { routeIndex: -1 } } },
  { jsonrpc: '2.0', id: 7, method: 'tools/call', params: { name: 'atlas_compare', arguments: { routeIndex: 0, path: '../../etc/passwd' } } },
  { jsonrpc: '2.0', id: 8, method: 'ping', params: {} }
];
const input = inputLines.map((x) => JSON.stringify(x)).join('\n') + '\n';
let tmp, fixturePath, fixture, responses;

function run(args, opts = {}) {
  return spawnSync(process.execPath, args, { cwd: root, encoding: 'utf8', maxBuffer: 8 * 1024 * 1024, ...opts });
}

function walk(obj, fn) {
  if (!obj || typeof obj !== 'object') return;
  for (const [k, v] of Object.entries(obj)) {
    fn(k, v, obj);
    if (v && typeof v === 'object') walk(v, fn);
  }
}

function sensitiveStrings(obj, out = []) {
  walk(obj, (k, v) => {
    if (typeof v === 'string' && v.length > 2 && /^(?:id|.*Id|name|.*Name|site|route)$/i.test(k) && !/^atlas_/.test(v)) out.push(v);
  });
  return out;
}

function tamperHash(obj) {
  const clone = JSON.parse(JSON.stringify(obj));
  let changed = false;
  const hex = /^[a-f0-9]{32,}$/i;
  walk(clone, (k, v, parent) => {
    if (changed) return;
    if (hex.test(k)) {
      parent[k + '0'] = v;
      delete parent[k];
      changed = true;
    } else if (typeof v === 'string' && (hex.test(v) || /hash|checksum|digest|integrity|sha/i.test(k))) {
      parent[k] = v.length ? v.slice(0, -1) + (v.endsWith('a') ? 'b' : 'a') : 'x';
      changed = true;
    }
  });
  return { clone, changed };
}

function response(id) {
  const r = responses.find((x) => x.id === id);
  assert.ok(r, `missing response ${id}`);
  return r;
}

function textOf(res) {
  assert.ok(!res.error, JSON.stringify(res.error));
  assert.ok(res.result && Array.isArray(res.result.content));
  assert.ok(res.result.content[0] && typeof res.result.content[0].text === 'string');
  return res.result.content[0].text;
}

function jsonOf(res) { return JSON.parse(textOf(res)); }
function rejected(res) { return Boolean(res.error) || Boolean(res.result && res.result.isError); }
function wets(comp) { return comp.comparison.map((r) => r.wetKg); }

before(() => {
  tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'atlas-mcp-test-'));
  fixturePath = path.join(tmp, 'fixture.json');
  const built = run([modCli, 'build', 'web/crew.json']);
  assert.equal(built.status, 0, built.stderr || built.stdout);
  fixture = JSON.parse(built.stdout);
  fs.writeFileSync(fixturePath, built.stdout);
  const mcp = run([mcpCli, fixturePath], { input });
  assert.equal(mcp.status, 0, mcp.stderr);
  responses = mcp.stdout.trim().split(/\r?\n/).filter(Boolean).map((line) => JSON.parse(line));
});

after(() => { if (tmp) fs.rmSync(tmp, { recursive: true, force: true }); });

test('handshake succeeds and notification gets no reply', () => {
  assert.equal(responses.length, 8);
  assert.deepEqual(responses.map((r) => r.id).sort((a, b) => a - b), [1, 2, 3, 4, 5, 6, 7, 8]);
  assert.ok(responses.every((r) => r.id !== null && r.id !== undefined));
  assert.equal(response(1).result.protocolVersion, '2025-06-18');
});

test('exposes expected tools', () => {
  const names = response(2).result.tools.map((t) => t.name);
  assert.ok(names.includes('atlas_summary'));
  assert.ok(names.includes('atlas_compare'));
});

test('summary is only counts plus digest', () => {
  const summary = jsonOf(response(3));
  assert.deepEqual(Object.keys(summary).sort(), ['digest', 'routeCount', 'shipCount', 'siteCount']);
  assert.equal(summary.routeCount, fixture.plan.routes.length);
  assert.equal(summary.shipCount, fixture.plan.ships.length);
  assert.equal(summary.siteCount, fixture.plan.sites.length);
  assert.equal(summary.digest, fixture.hash);
});

test('compare matches real S.compare wet masses and keeps only whitelisted fields', () => {
  const base = jsonOf(response(4));
  const cargo = jsonOf(response(5));
  const route = fixture.plan.routes[0];
  const expectedBase = S.compare(route, fixture.plan.sites, fixture.profiles);
  const expectedCargo = S.compare({ ...route, cargo: 500 }, fixture.plan.sites, fixture.profiles);
  assert.deepEqual(wets(base), expectedBase.map((r) => r.wet));
  assert.deepEqual(wets(cargo), expectedCargo.map((r) => r.wet));
  assert.notDeepEqual(wets(base), wets(cargo));

  const allowed = ['profile', 'wetKg', 'fuelKg', 'carriedKg', 'days', 'dvKms', 'suppliesKg', 'deliveryKg', 'equipmentKg'];
  for (const row of base.comparison) {
    assert.deepEqual(Object.keys(row).sort(), allowed.slice().sort());
    assert.match(row.profile, /^(Human|Robot|Probe|Custom \d+)$/);
    for (const k of allowed) if (k !== 'profile') assert.equal(typeof row[k], 'number');
  }
});

test('compare leaks no fixture identifiers', () => {
  const outputStrings = new Set();
  walk([jsonOf(response(3)), jsonOf(response(4)), jsonOf(response(5))], (k, v) => {
    if (typeof v === 'string') outputStrings.add(v);
  });
  for (const s of sensitiveStrings(fixture)) assert.ok(!outputStrings.has(s), `leaked ${s}`);
});

test('invalid tool arguments are rejected', () => {
  assert.ok(rejected(response(6)));
  assert.ok(rejected(response(7)));
  assert.ok(!response(8).error);
});

test('tampered hash is rejected fail closed before responding', () => {
  const { clone, changed } = tamperHash(fixture);
  assert.ok(changed, 'fixture has a tamperable hash field');
  const tamperedPath = path.join(tmp, 'tampered.json');
  fs.writeFileSync(tamperedPath, JSON.stringify(clone));
  const r = run([mcpCli, tamperedPath], { input });
  assert.notEqual(r.status, 0);
  assert.equal(r.stdout.trim(), '');
});

test('symlink bundle is rejected fail closed before responding', (t) => {
  const linkPath = path.join(tmp, 'link.json');
  try {
    fs.symlinkSync(fixturePath, linkPath);
  } catch (err) {
    if (err.code === 'EPERM' || err.code === 'EACCES') return t.skip('symlinks unavailable');
    throw err;
  }
  const r = run([mcpCli, linkPath], { input });
  assert.notEqual(r.status, 0);
  assert.equal(r.stdout.trim(), '');
});
