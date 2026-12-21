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

const META = 'io.modelcontextprotocol/';
const modern = async (method, params = {}, headers = {}, version = '2026-07-28') => {
  const _meta = { [`${META}protocolVersion`]: version, [`${META}clientCapabilities`]: {} };
  const res = await post(
    { jsonrpc: '2.0', id: 1, method, params: { ...params, _meta } },
    { 'Mcp-Protocol-Version': version, 'Mcp-Method': method, ...(params.name ? { 'Mcp-Name': params.name } : {}), ...headers },
  );
  return { status: res.status, ...(await res.json()) };
};

test('handshake generation: initialize, tools, notifications', async () => {
  const init = (await rpc('initialize', { protocolVersion: '2025-06-18' })).result;
  assert.equal(init.protocolVersion, '2025-06-18');
  assert.match(init.instructions, /Never write raw bytes/);
  assert.ok(init.instructions.length < 2000, 'some clients cut longer instructions');
  assert.equal((await rpc('initialize', { protocolVersion: '1999-01-01' })).result.protocolVersion, '2025-11-25');
  const tools = (await rpc('tools/list')).result.tools;
  assert.deepEqual(tools.map((t) => t.name), ['search', 'fetch', 'list_pages']);
  assert.ok(tools.every((t) => t.annotations.readOnlyHint && t.outputSchema));
  assert.equal((await post({ jsonrpc: '2.0', method: 'notifications/initialized' })).status, 202);
  assert.deepEqual((await rpc('resources/templates/list')).result.resourceTemplates, []);
  assert.deepEqual((await rpc('ping')).result, {});
});

test('stateless generation: discover, headers, result fields', async () => {
  const d = await modern('server/discover');
  assert.equal(d.result.resultType, 'complete');
  assert.ok(d.result.supportedVersions.includes('2026-07-28'));
  assert.equal(d.result.cacheScope, 'public');
  const found = await modern('tools/call', { name: 'search', arguments: { query: 'sample rate' } });
  assert.ok(found.result.structuredContent.results.length);
  assert.equal((await modern('nope')).status, 404);
  assert.equal((await modern('tools/list', {}, { 'Mcp-Method': 'tools/call' })).error.code, -32020);
  const old = await modern('tools/list', {}, {}, '2099-01-01');
  assert.deepEqual([old.status, old.error.code], [400, -32022]);
});

test('bad requests are refused with a clear answer', async () => {
  for (const body of [5, null, {}, 'x', []]) {
    const res = await post(body);
    assert.equal(res.status, 400, JSON.stringify(body));
    assert.equal((await res.json()).error.code, -32600);
  }
  assert.equal((await rpc('nope')).error.code, -32601);
  assert.equal((await rpc('tools/call', { name: 'delete_everything' })).error.code, -32602);
  assert.equal((await post(Array(21).fill({ jsonrpc: '2.0', id: 1, method: 'ping' }))).status, 400);
  assert.equal((await post({ jsonrpc: '2.0', id: 1, method: 'ping', params: { x: 'x'.repeat(70_000) } })).status, 413);
  for (const [name, args] of [['search', {}], ['search', { query: { a: 1 } }], ['fetch', { id: 7 }]]) {
    const r = await call(name, args);
    assert.equal(r.isError, true);
    assert.match(r.content[0].text, /needs "(query|id)"/);
  }
  assert.equal((await worker.fetch(new Request('https://example.test/other'))).status, 404);
});

test('a browser is shown how to connect', async () => {
  const get = (headers) => onRequest({ request: new Request('https://example.test/mcp', { headers }) });
  const page = await get({ Accept: 'text/html,*/*' });
  assert.equal(page.status, 302);
  assert.match(page.headers.get('Location'), /\/start\/build-with-ai\/#give-your-assistant-the-docs-optional$/);
  assert.ok(split(published('start/build-with-ai.md')).some((s) => s.anchor === 'give-your-assistant-the-docs-optional'));
  assert.equal((await get({})).status, 405);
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
  const empty = (await call('search', { query: 'zzzqqqxxx' })).structuredContent;
  assert.deepEqual(empty.results, []);
  assert.match(empty.note, /list_pages/);
});

// Questions in developers' own words, with the pages that answer them. A rewrite of the docs may move a few answers;
// if more than two fall out of the first three, adjust connector/keywords.js or the list.
test('developer questions find their page', async () => {
  const questions = JSON.parse(readFileSync(at('questions.json'), 'utf8'));
  const missed = [];
  for (const [question, pages] of questions) {
    const found = (await ids(question)).slice(0, 3).map((id) => id.split('#')[0]);
    if (!found.some((id) => pages.includes(id))) missed.push(`${question}: ${found.join(', ')}`);
  }
  assert.ok(missed.length <= 2, missed.join('\n'));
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
  for (let i = 0; i < 1201; i++) last = await post({ jsonrpc: '2.0', id: i, method: 'ping' }, { 'CF-Connecting-IP': '203.0.113.9' });
  assert.equal(last.status, 429);
  assert.equal(last.headers.get('Retry-After'), '60');
});
