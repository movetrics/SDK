// Tests of the MCP connector against this repository's own docs. Run `npm test` in site/: it first writes
// public/llms-full.txt from the pages, the same file the live connector reads.
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { beforeEach, test } from 'node:test';
import { onRequest, resetCache, split, terms } from '../functions/mcp.js';
import worker from './worker.js';

const at = (path) => new URL(path, import.meta.url);
const published = (path) => readFileSync(at(`../public/${path}`), 'utf8');
// In the private source tree sdk/public/ holds the published version of some top-level files.
const repoFile = (path) => readFileSync([at(`../../public/${path}`), at(`../../${path}`)].find(existsSync), 'utf8');

let offline = false;
globalThis.fetch = async (url) => {
  if (offline) throw new Error('offline');
  const u = String(url);
  if (u.startsWith('https://developers.movetrics.com/')) return new Response(published(u.split('.com/')[1]));
  const raw = u.match(/^https:\/\/raw\.githubusercontent\.com\/movetrics\/sdk\/main\/(.+)$/);
  if (raw) return new Response(repoFile(raw[1]));
  return new Response('', { status: 404 });
};
beforeEach(() => {
  offline = false;
  resetCache();
});

const post = (body, headers) => onRequest({ request: new Request('https://example.test/mcp', { method: 'POST', body: JSON.stringify(body), headers }) });
const rpc = async (method, params) => (await (await post({ jsonrpc: '2.0', id: 1, method, params })).json());
const call = async (name, args) => (await rpc('tools/call', { name, arguments: args })).result;
const ids = async (query) => (await call('search', { query })).structuredContent.results.map((r) => r.id);

test('handshake, tools and protocol edges', async () => {
  const init = (await rpc('initialize', { protocolVersion: '2025-06-18' })).result;
  assert.equal(init.protocolVersion, '2025-06-18');
  assert.match(init.instructions, /Never write raw bytes/);
  assert.equal((await rpc('initialize', { protocolVersion: '1999-01-01' })).result.protocolVersion, '2025-11-25');
  const tools = (await rpc('tools/list')).result.tools;
  assert.deepEqual(tools.map((t) => t.name), ['search', 'fetch', 'list_pages']);
  assert.ok(tools.every((t) => t.annotations.readOnlyHint));
  assert.equal((await post({ jsonrpc: '2.0', method: 'notifications/initialized' })).status, 202);
  assert.equal((await rpc('nope')).error.code, -32601);
  assert.equal((await rpc('tools/call', { name: 'delete_everything' })).error.code, -32602);
  assert.equal((await post(Array(21).fill({ jsonrpc: '2.0', id: 1, method: 'ping' }))).status, 400);
  assert.equal((await onRequest({ request: new Request('https://example.test/mcp') })).status, 405);
  assert.equal((await post({ jsonrpc: '2.0', id: 1, method: 'ping', params: { x: 'x'.repeat(70_000) } })).status, 413);
  assert.equal((await worker.fetch(new Request('https://example.test/other'))).status, 404);
});

test('list_pages holds every published page and repository file', async () => {
  const { groups } = (await call('list_pages', {})).structuredContent;
  const all = Object.values(groups).flat();
  const pages = [...published('llms-full.txt').matchAll(/^<!-- https:\/\/developers\.movetrics\.com\/(\S+)\.md -->$/gm)];
  assert.equal(all.filter((p) => !/\.(md|json)$/.test(p.id)).length, pages.length);
  assert.ok(all.some((p) => p.id === 'AGENTS.md') && all.some((p) => p.id === 'python/README.md'));
  assert.ok(all.every((p) => p.title && typeof p.description === 'string'));
});

test('search finds the page that answers', async () => {
  const has = async (query, page) => {
    const found = await ids(query);
    assert.ok(found.slice(0, 5).some((id) => id.split('#')[0] === page), `${query}: ${found.join(', ')}`);
  };
  await has('GET_SYNC_MODE', 'reference/04-host-commands');
  await has('stream frame layout', 'reference/05-measurement-stream');
  await has('live data in Python', 'start/python');
  await has('merge force plates into a camera C3D', 'start/camera-c3d');
  await has('analog output scale volts', 'reference/23-analog-outputs');
  await has('commands that destroy calibration', 'AGENTS.md');
  await has('Bluetooth connect', 'python/README.md');
  await has('OpenSim mot file', 'start/opensim');
  // Several sections answer this; the contract for names, units and signs has to be among them.
  assert.ok((await ids('CoP sign convention')).some((id) => id.startsWith('reference/19-vocabulary-and-units')));
  await has('center of pressure', 'reference/19-vocabulary-and-units');
  await has('which axis is forward', 'concepts/units-and-axes');
  assert.deepEqual(await ids('the and of'), []);
  assert.deepEqual(await ids('zzzqqqxxx'), []);
});

test('every search result can be fetched', async () => {
  for (const query of ['sample rate', 'timestamps', 'Cloud API token', 'NOKOV analog plate']) {
    for (const id of await ids(query)) {
      const got = await call('fetch', { id });
      assert.equal(got.isError, undefined, id);
      assert.ok(got.structuredContent.text.length > 0, id);
    }
  }
});

test('fetch takes ids, URLs and repository paths', async () => {
  const text = async (id) => (await call('fetch', { id })).structuredContent;
  const page = await text('start/python');
  for (const id of ['start/python.md', '/start/python/', 'https://developers.movetrics.com/start/python/', 'https://developers.movetrics.com/start/python.md']) {
    assert.equal((await text(id)).id, 'start/python', id);
  }
  assert.equal((await text('https://developers.movetrics.com/')).id, 'index');
  assert.equal((await text('docs/05-measurement-stream.md')).id, 'reference/05-measurement-stream');
  assert.equal((await text('https://github.com/movetrics/sdk/blob/main/AGENTS.md')).id, 'AGENTS.md');
  const section = await text(page.metadata.sections[0]);
  assert.ok(section.text.startsWith('##') && section.text.length < page.text.length);
  assert.equal(section.url, `https://developers.movetrics.com/start/python/#${section.id.split('#')[1]}`);
  assert.match((await call('fetch', { id: 'start/python#no-such-section' })).content[0].text, /Its sections: #/);
  assert.equal((await call('fetch', { id: '../../etc/passwd' })).isError, true);
});

test('sections follow headings outside code blocks', () => {
  const s = split('# T\n\n## A `b_c`\n```sh\n# not a heading\n## nor this\n```\n### Sub\n## A b_c\n');
  assert.deepEqual(s.map((x) => x.anchor), ['a-b_c', 'sub', 'a-b_c-1']);
  assert.ok(s[0].end === s[2].start);
  assert.deepEqual(terms('How do I set_rate?').map(([w]) => w), ['set_rate', 'set', 'rate']);
});

test('an outage keeps the last good copy, and a first load that fails says so', async () => {
  offline = true;
  const failed = await call('search', { query: 'rate' });
  assert.equal(failed.isError, true);
  assert.match(failed.content[0].text, /llms\.txt/);
  offline = false;
  assert.ok((await ids('sample rate')).length);
  offline = true;
  const real = Date.now;
  Date.now = () => real() + 3600_000;
  try {
    assert.ok((await ids('sample rate')).length);
  } finally {
    Date.now = real;
  }
});

test('one caller cannot flood it', async () => {
  let last;
  for (let i = 0; i < 121; i++) last = await post({ jsonrpc: '2.0', id: i, method: 'ping' }, { 'CF-Connecting-IP': '203.0.113.9' });
  assert.equal(last.status, 429);
});
