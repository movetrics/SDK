// Movetrics developer docs MCP connector.
//
// A read-only, public Model Context Protocol server (Streamable HTTP, JSON responses, no sessions, no sign-in), so that
// a coding agent or an AI chat can search the docs and read the one section it needs instead of all 440 KB of them.
// It reads what the site publishes (llms-full.txt and llms.txt, written by scripts/sync-docs.mjs) and a few files of
// the public repository that the docs send a developer to (AGENTS.md, the client READMEs, the contracts), so it never
// needs its own copy of anything.
//
// The same file runs as a Cloudflare Pages Function (site/functions/mcp.js -> /mcp) and inside a plain Worker
// (../connector/worker.js). In a Pages project that also builds the site, the two text files come from its own
// assets; anywhere else they come from the live site.
//
// It speaks both generations of the protocol on one address: the handshake versions (up to 2025-11-25) and the
// stateless version 2026-07-28, where every request names its version in _meta and in the HTTP headers.
// Nothing is logged or stored. Tests: `npm test`.

import KEYWORDS from '../connector/keywords.js';

const SITE = 'https://developers.movetrics.com';
const REPO = 'https://github.com/movetrics/sdk/blob/main';
const RAW = 'https://raw.githubusercontent.com/movetrics/sdk/main';

const HOWTO = `${SITE}/start/build-with-ai/#give-your-assistant-the-docs-optional`;
const SERVER = {
  name: 'movetrics-developers',
  title: 'Movetrics developer docs',
  version: '1.0.0',
  description: 'The documentation of the Movetrics force plate SDK.',
  websiteUrl: SITE,
  icons: [
    { src: `${SITE}/favicon.svg`, mimeType: 'image/svg+xml', sizes: ['any'] },
    { src: `${SITE}/apple-touch-icon.png`, mimeType: 'image/png', sizes: ['180x180'] },
  ],
};
const LEGACY = ['2025-11-25', '2025-06-18', '2025-03-26', '2024-11-05'];
const MODERN = ['2026-07-28'];
const VERSIONS = [...MODERN, ...LEGACY];
const CAPABILITIES = { tools: {} };
const LIST_TTL = 3600000; // clients may keep the tool list for an hour
// Per IP address, minute and isolate; it only stops floods. It is high on purpose: everyone who uses Claude or ChatGPT
// reaches us from the few addresses of Anthropic and OpenAI, so a low limit would lock out developers together.
const RATE_LIMIT = 1200;
const TTL_MS = 10 * 60 * 1000; // the site is rebuilt at most a few times a day
const RETRY_MS = 60 * 1000; // after a failed or partial load
const MAX_RESULTS = 8;
const MAX_BODY = 64 * 1024; // a search or fetch call is a few hundred bytes
const MAX_BATCH = 20;
const MAX_QUERY = 300; // characters; longer queries add no meaning, only work
const MAX_TERMS = 16;
const MAX_PER_PAGE = 3; // so that one long chapter cannot fill the whole answer
const VOCABULARY = 'reference/19-vocabulary-and-units';

// Repository files the docs refer to. [path, title, what it is for]
const FILES = [
  ['AGENTS.md', 'AGENTS.md: read this before writing code', 'Which part of the SDK fits which goal, a minimal working program, and the rules that keep data right and the device safe.'],
  ['python/README.md', 'Python client reference', 'Python package movetrics-fdt: install, live stream, files, command line tools.'],
  ['ts/README.md', 'TypeScript client reference', 'TypeScript client for browsers (Web Serial) and Node.'],
  ['matlab/README.md', 'MATLAB toolbox reference', 'MATLAB and GNU Octave toolbox.'],
  ['cpp/README.md', 'C++ client reference', 'C++17 client for Windows, Linux and macOS.'],
  ['vectors/README.md', 'Test vectors', 'Bytes in, values out: how to check a client you write yourself.'],
  ['contracts/movetrics-public-api-v1.json', 'Cloud API (OpenAPI)', 'Machine-readable definition of the read-only Movetrics Cloud API.'],
  ['contracts/firmware-capabilities.v1.json', 'Firmware capabilities', 'What each FDT firmware version can do, machine-readable.'],
  ['contracts/vocabulary.v1.json', 'Vocabulary', 'Shared names and units, machine-readable.'],
  ['COMPATIBILITY.md', 'Firmware compatibility table', 'Which firmware version of the FDT can do what.'],
  ['CHANGELOG.md', 'SDK changelog', 'What changed in each SDK version.'],
];

const INSTRUCTIONS = `Documentation of the Movetrics SDK (developers.movetrics.com, github.com/movetrics/sdk, Apache 2.0): getting data from F1-3D force plates through the FDT (Force Data Terminal) into your own code, in Python, TypeScript, MATLAB, C++, Excel, Lab Streaming Layer, OpenSim, C3D, NOKOV and the Movetrics Cloud API.
- Before you write code, fetch "AGENTS.md". Then use search, and fetch the section or page it points to. Check a signature in the client's README ("python/README.md", "ts/README.md", "matlab/README.md", "cpp/README.md") before you rely on it.
- Build against the simulator first: movetrics-fdt simulate --tcp 7800 --signal cmj
- Never write raw bytes to an FDT. The SDK clients send eight commands only; other command codes can destroy its calibration.
- Names and units: t in seconds (the FDT's own clock), fx fy fz in N, mx my mz in N·m, cop_x cop_y in m. Report missing samples as gaps; never fill them.
- Answer from these pages and give the page URL. Keep their labels (measured, simulated, not yet measured); if the docs do not say something, say so instead of guessing.`;

const READ_ONLY = { readOnlyHint: true, destructiveHint: false, idempotentHint: true, openWorldHint: false };
const str = (description) => ({ type: 'string', description });
const strings = { type: 'array', items: { type: 'string' } };

const TOOLS = [
  {
    name: 'search',
    title: 'Search the Movetrics developer docs',
    description:
      'Search the Movetrics SDK documentation, section by section. Returns the best sections, best first, with id, title, URL and a snippet. Use a short English question, keywords, or a function or command name, e.g. "set sample rate", "read_studio_c3d", "GET_SYNC_MODE", "stream frame layout". Then call fetch with an id.',
    inputSchema: {
      type: 'object',
      properties: { query: str('A short question, keywords, or a function or command name, in English.') },
      required: ['query'],
    },
    outputSchema: {
      type: 'object',
      properties: {
        results: {
          type: 'array',
          items: {
            type: 'object',
            properties: { id: str('Id for fetch: a page, a section of it (page#section) or a file.'), title: str('Page and section.'), url: str('Link to the section.'), text: str('Passage that matches.') },
            required: ['id', 'title', 'url', 'text'],
          },
        },
        note: str('Only when nothing was found: what to try next.'),
      },
      required: ['results'],
    },
  },
  {
    name: 'fetch',
    title: 'Read a Movetrics developer docs page or section',
    description:
      'Return the text (Markdown or JSON) of one documentation page, one section of it, or one repository file. The id comes from search or list_pages, e.g. "start/python", "reference/04-host-commands", "reference/19-vocabulary-and-units#5-gaps", "AGENTS.md", "python/README.md"; a developers.movetrics.com or github.com/movetrics/sdk URL also works.',
    inputSchema: {
      type: 'object',
      properties: { id: str('Page, section or file id, or its URL.') },
      required: ['id'],
    },
    outputSchema: {
      type: 'object',
      properties: {
        id: str('Id of what is returned.'),
        title: str('Title.'),
        url: str('Link to it.'),
        text: str('Markdown or JSON.'),
        metadata: { type: 'object', properties: { page: str('Page or file id.'), group: str('Group of the documentation.'), sections: { ...strings, description: 'Ids of the sections below what is returned.' } } },
      },
      required: ['id', 'title', 'url', 'text'],
    },
  },
  {
    name: 'list_pages',
    title: 'List all Movetrics developer docs pages',
    description: 'List every documentation page and repository file, with id, title and what it is for. For an overview; to answer a question, search is faster.',
    inputSchema: { type: 'object', properties: {} },
    outputSchema: {
      type: 'object',
      properties: {
        site: str('Address of the documentation.'),
        groups: {
          type: 'object',
          description: 'Group name to its pages.',
          additionalProperties: { type: 'array', items: { type: 'object', properties: { id: { type: 'string' }, title: { type: 'string' }, description: { type: 'string' } }, required: ['id', 'title'] } },
        },
      },
      required: ['site', 'groups'],
    },
  },
].map((t) => ({ ...t, annotations: { title: t.title, ...READ_ONLY } }));

// Any website may call this server: it is public, read-only, and has no sign-in or cookies to protect. That is also
// why every Origin is accepted; the protocol's Origin check guards private and local servers.
const CORS = {
  'Access-Control-Allow-Origin': '*',
  'Access-Control-Allow-Methods': 'POST, GET, OPTIONS',
  'Access-Control-Allow-Headers':
    'Content-Type, Accept, Authorization, Mcp-Session-Id, Mcp-Protocol-Version, Mcp-Method, Mcp-Name, Last-Event-ID',
  'Access-Control-Expose-Headers': 'Mcp-Protocol-Version, Retry-After',
  'Access-Control-Max-Age': '86400',
};

const hits = new Map();

export async function onRequest({ request, env }) {
  if (request.method === 'OPTIONS') return new Response(null, { status: 204, headers: CORS });
  if (request.method === 'GET' || request.method === 'HEAD') return visitor(request);
  if (request.method !== 'POST') return new Response(null, { status: 405, headers: { ...CORS, Allow: 'POST, GET, OPTIONS' } });

  if (tooMany(request)) return json(failure(null, -32000, 'Too many requests. Try again in a minute.'), 429, { 'Retry-After': '60' });

  if (Number(request.headers.get('Content-Length')) > MAX_BODY) return json(failure(null, -32600, 'Request too large.'), 413);
  const raw = await request.text();
  if (raw.length > MAX_BODY) return json(failure(null, -32600, 'Request too large.'), 413);
  let body;
  try {
    body = JSON.parse(raw);
  } catch {
    return json(failure(null, -32700, 'Parse error: the body is not valid JSON.'), 400);
  }

  if (Array.isArray(body)) {
    // Batches exist only in protocol 2025-03-26.
    if (!body.length || body.length > MAX_BATCH) return json(failure(null, -32600, `Invalid request: a batch holds 1 to ${MAX_BATCH} messages.`), 400);
    const replies = [];
    for (const msg of body) {
      const r = await answer(msg, request, env);
      if (r.reply) replies.push(r.reply);
    }
    return replies.length ? json(replies) : accepted();
  }
  const { reply, status } = await answer(body, request, env);
  return reply ? json(reply, status) : accepted();
}

// Someone opened the connector address in a browser: show them how to connect it. Clients get the plain 405.
function visitor(request) {
  if ((request.headers.get('Accept') || '').includes('text/html')) {
    return new Response(null, { status: 302, headers: { ...CORS, Location: HOWTO, Vary: 'Accept', 'Cache-Control': 'no-store' } });
  }
  return new Response(`Movetrics developer docs MCP server. Add this address to your AI assistant: ${new URL('/mcp', request.url).href}\nHow to: ${HOWTO}\n`, {
    status: 405,
    headers: { ...CORS, Allow: 'POST, OPTIONS', 'Content-Type': 'text/plain; charset=utf-8' },
  });
}

function tooMany(request) {
  const minute = Math.floor(Date.now() / 60000);
  const key = `${request.headers.get('CF-Connecting-IP') || 'unknown'}:${minute}`;
  const n = (hits.get(key) || 0) + 1;
  hits.set(key, n);
  if (hits.size > 5000) for (const k of hits.keys()) if (!k.endsWith(`:${minute}`)) hits.delete(k);
  return n > RATE_LIMIT;
}

const accepted = () => new Response(null, { status: 202, headers: CORS });
const failure = (id, code, message, data) => ({ jsonrpc: '2.0', id, error: { code, message, ...(data ? { data } : {}) } });
const json = (obj, status = 200, headers = {}) =>
  new Response(JSON.stringify(obj), { status, headers: { ...CORS, 'Content-Type': 'application/json', 'Cache-Control': 'no-store', ...headers } });

const META = 'io.modelcontextprotocol/';
const isObject = (x) => x !== null && typeof x === 'object' && !Array.isArray(x);

// One message in, { reply, status } out; no reply for notifications.
async function answer(msg, request, env) {
  if (!isObject(msg) || msg.jsonrpc !== '2.0' || typeof msg.method !== 'string') {
    const id = isObject(msg) && ['string', 'number'].includes(typeof msg.id) ? msg.id : null;
    return { reply: failure(id, -32600, 'Invalid request: expected one JSON-RPC 2.0 message.'), status: 400 };
  }
  if (!('id' in msg)) return {}; // notifications/initialized, notifications/cancelled, ...

  const { id, method } = msg;
  const params = isObject(msg.params) ? msg.params : {};
  const meta = isObject(params._meta) ? params._meta : {};
  const header = request.headers.get('Mcp-Protocol-Version');
  const version = meta[`${META}protocolVersion`];

  // A client of the handshake generation opens with initialize, whatever version it hopes for.
  if (method === 'initialize') {
    const protocolVersion = LEGACY.includes(params.protocolVersion) ? params.protocolVersion : LEGACY[0];
    return { reply: { jsonrpc: '2.0', id, result: { protocolVersion, capabilities: CAPABILITIES, serverInfo: SERVER, instructions: INSTRUCTIONS } } };
  }

  const asked = version ?? header;
  if (asked != null && !VERSIONS.includes(asked)) {
    return { reply: failure(id, -32022, 'Unsupported protocol version', { supported: VERSIONS, requested: String(asked) }), status: 400 };
  }
  const modern = version !== undefined || MODERN.includes(header);
  if (modern) {
    const problem = checkModern(method, params, meta, request);
    if (problem) return { reply: failure(id, ...problem), status: 400 };
  }

  const r = await run(method, params, request, env, modern);
  if (r.error) return { reply: failure(id, ...r.error), status: modern && r.error[0] === -32601 ? 404 : 200 };
  const result = modern
    ? { resultType: 'complete', ...r.result, ...(r.cacheable ? { ttlMs: LIST_TTL, cacheScope: 'public' } : {}), _meta: { [`${META}serverInfo`]: SERVER } }
    : r.result;
  return { reply: { jsonrpc: '2.0', id, result } };
}

// Protocol 2026-07-28: the headers must be there and say the same as the body.
function checkModern(method, params, meta, request) {
  const expected = { 'Mcp-Protocol-Version': meta[`${META}protocolVersion`], 'Mcp-Method': method };
  if (method === 'tools/call') expected['Mcp-Name'] = params.name;
  if (typeof expected['Mcp-Protocol-Version'] !== 'string') return [-32602, `Invalid params: _meta["${META}protocolVersion"] is required.`];
  if (!isObject(meta[`${META}clientCapabilities`])) return [-32602, `Invalid params: _meta["${META}clientCapabilities"] is required.`];
  for (const [name, value] of Object.entries(expected)) {
    const got = request.headers.get(name);
    if (got === null) return [-32020, `Header mismatch: the ${name} header is missing.`];
    if (decodeHeader(got) !== value) return [-32020, `Header mismatch: ${name} does not match the request body.`];
  }
  return null;
}

function decodeHeader(value) {
  const m = value.match(/^=\?base64\?(.*)\?=$/);
  if (!m) return value;
  try {
    return new TextDecoder().decode(Uint8Array.from(atob(m[1]), (c) => c.charCodeAt(0)));
  } catch {
    return null;
  }
}

async function run(method, params, request, env, modern) {
  switch (method) {
    case 'server/discover':
      return { cacheable: true, result: { supportedVersions: VERSIONS, capabilities: CAPABILITIES, instructions: INSTRUCTIONS } };
    case 'tools/list':
      return { cacheable: true, result: { tools: TOOLS } };
    case 'tools/call':
      return callTool(params, request, env);
    // Not offered, but some clients ask anyway and show an error if the answer is one.
    case 'resources/list':
      return { cacheable: true, result: { resources: [] } };
    case 'resources/templates/list':
      return { cacheable: true, result: { resourceTemplates: [] } };
    case 'prompts/list':
      return { cacheable: true, result: { prompts: [] } };
    case 'ping':
      if (!modern) return { result: {} };
  }
  return { error: [-32601, `Method not found: ${method}`] };
}

const done = (obj) => ({ result: { content: [{ type: 'text', text: JSON.stringify(obj) }], structuredContent: obj } });
// Tool errors are written for the assistant: what went wrong and what to do instead.
const toolError = (text) => ({ result: { isError: true, content: [{ type: 'text', text }] } });

async function callTool({ name, arguments: given }, request, env) {
  if (!TOOLS.some((t) => t.name === name)) return { error: [-32602, `Unknown tool: ${name}. Tools: ${TOOLS.map((t) => t.name).join(', ')}.`] };
  const args = isObject(given) ? given : {};
  if (name === 'search' && (typeof args.query !== 'string' || !args.query.trim())) return toolError('search needs "query": a short question, keywords or a function name.');
  if (name === 'fetch' && (typeof args.id !== 'string' || !args.id.trim())) return toolError('fetch needs "id": an id from search or list_pages, or a documentation URL.');

  let index;
  try {
    index = await load(request, env);
  } catch {
    return toolError(`The documentation cannot be read right now. Try once more; if it fails again, read ${SITE}/llms.txt.`);
  }
  if (name === 'list_pages') return done(list(index));
  if (name === 'search') {
    const results = search(index, args.query.slice(0, MAX_QUERY));
    return done(results.length ? { results } : { results, note: 'Nothing matches. Try other English words or a function or command name, or list_pages for the topics.' });
  }
  const found = fetchDoc(index, args.id.slice(0, 500));
  return found.error ? toolError(found.error) : done(found.doc);
}

// ---- Loading and indexing --------------------------------------------------------------------------------------
// Kept cheap on purpose: a cold isolate has little CPU time, so nothing is tokenised up front. Each section is
// lower-cased once, and search counts the query's words in it.

let cache = null; // { index, until }
let loading = null;

export function resetCache() {
  cache = null;
  loading = null;
}

async function load(request, env) {
  if (cache && Date.now() < cache.until) return cache.index;
  loading ||= build(request, env)
    .then(({ index, complete }) => {
      cache = { index, until: Date.now() + (complete ? TTL_MS : RETRY_MS) };
      return index;
    })
    .catch((e) => {
      if (!cache) throw e;
      cache.until = Date.now() + RETRY_MS; // keep serving the last good copy
      return cache.index;
    })
    .finally(() => {
      loading = null;
    });
  return loading;
}

const fromWeb = (url) => fetch(url, { cf: { cacheTtl: 300, cacheEverything: true } });

async function siteText(path, mustStartWith, request, env) {
  if (env?.ASSETS) {
    const res = await env.ASSETS.fetch(new URL(path, request.url));
    if (res.ok) {
      const text = await res.text();
      if (text.startsWith(mustStartWith)) return text;
    }
  }
  const res = await fromWeb(SITE + path);
  if (!res.ok) throw new Error(`${path}: HTTP ${res.status}`);
  const text = await res.text();
  if (!text.startsWith(mustStartWith)) throw new Error(`${path}: unexpected content`);
  return text;
}

async function build(request, env) {
  const [full, llms, ...files] = await Promise.all([
    siteText('/llms-full.txt', '# Movetrics SDK', request, env),
    siteText('/llms.txt', '# Movetrics SDK', request, env).catch(() => ''),
    ...FILES.map(([path]) =>
      fromWeb(`${RAW}/${path}`)
        .then((r) => (r.ok ? r.text() : null))
        .catch(() => null),
    ),
  ]);

  // llms.txt gives each page its group and one-line description.
  const about = new Map();
  let group = '';
  for (const line of llms.split('\n')) {
    const g = line.match(/^## (.+)$/);
    if (g) group = g[1];
    const l = line.match(/^- \[[^\]]+\]\(https:\/\/developers\.movetrics\.com\/(\S+?)\.md\)(?::\s*(.*))?$/);
    if (l) about.set(l[1], { group, description: l[2] || '' });
  }

  const docs = [];
  const parts = full.split(/^<!-- https:\/\/developers\.movetrics\.com\/(\S+)\.md -->$/m);
  for (let i = 1; i < parts.length; i += 2) {
    const id = parts[i];
    const text = parts[i + 1].replace(/\n---\n\s*$/, '\n').trim();
    const info = about.get(id) || {};
    docs.push({
      id,
      title: text.match(/^# (.+)$/m)?.[1] || id,
      description: info.description || firstSentence(text),
      group: info.group || (id.startsWith('reference/') ? 'Protocol reference' : id.startsWith('concepts/') ? 'Concepts' : 'Guides'),
      url: id === 'index' ? `${SITE}/` : `${SITE}/${id}/`,
      text,
      // Most questions are "how do I" or "what does it mean": between equals, a guide, a concept page or the chapter
      // that is the contract for names and units comes before the rest of the reference.
      weight: /^(start|concepts)\//.test(id) || id === VOCABULARY ? 1.15 : 1,
    });
  }
  if (!docs.length) throw new Error('/llms-full.txt: no pages found');

  let complete = true;
  FILES.forEach(([path, title, description], i) => {
    if (files[i] === null) {
      complete = false;
      return;
    }
    docs.push({
      id: path,
      title,
      description,
      group: 'Repository files',
      url: `${REPO}/${path}`,
      text: files[i].trim(),
      // A changelog mentions everything once; the pages that explain it should come first.
      weight: path === 'CHANGELOG.md' ? 0.4 : path.endsWith('.json') ? 0.7 : 1,
    });
  });

  const sections = [];
  for (const doc of docs) {
    doc.sections = doc.id.endsWith('.json') ? [] : split(doc.text);
    const starts = [{ anchor: '', heading: '', level: 1, start: 0 }, ...doc.sections];
    starts.forEach((s, i) => {
      // For search a section ends at the next heading; fetch gives it with its subsections (s.end).
      const body = doc.text.slice(s.start, starts[i + 1]?.start ?? doc.text.length);
      // The page's own first section also answers for what the page says it is about.
      const head = (s.anchor ? s.heading : doc.description).toLowerCase();
      sections.push({ doc, anchor: s.anchor, heading: s.heading, body, low: body.toLowerCase(), head, title: doc.title.toLowerCase(), asked: KEYWORDS[doc.id] || '' });
    });
  }
  const avg = sections.reduce((sum, s) => sum + s.low.length, 0) / sections.length;
  return { index: { docs, sections, avg }, complete };
}

function firstSentence(text) {
  const p = text.split('\n').find((l) => /^[A-Za-z*`[]/.test(l)) || '';
  return (p.replace(/\[([^\]]*)\]\([^)]*\)/g, '$1').replace(/[*`]/g, '').match(/^.{0,200}?[.!?](?=\s|$)/)?.[0] || '').trim();
}

// Headings of level 2 to 4 outside code blocks, with the same anchors as on the site and on GitHub.
export function split(text) {
  const out = [];
  const used = new Map();
  let fence = null;
  let at = 0;
  for (const line of text.split('\n')) {
    const f = line.match(/^\s*(`{3,}|~{3,})/);
    if (f) {
      if (!fence) fence = f[1];
      else if (f[1][0] === fence[0] && f[1].length >= fence.length) fence = null;
    } else if (!fence) {
      const h = line.match(/^(#{2,4})\s+(.+?)\s*#*$/);
      if (h) {
        const heading = h[2].replace(/!?\[([^\]]*)\]\([^)]*\)/g, '$1').replace(/[`*]/g, '');
        const base = heading.toLowerCase().replace(/[^\p{L}\p{M}\p{N}\p{Pc} -]/gu, '').replace(/ /g, '-');
        const n = used.get(base) || 0;
        used.set(base, n + 1);
        out.push({ anchor: n ? `${base}-${n}` : base, heading, level: h[1].length, start: at });
      }
    }
    at += line.length + 1;
  }
  out.forEach((s, i) => {
    s.end = out.slice(i + 1).find((t) => t.level <= s.level)?.start ?? text.length;
  });
  return out;
}

// ---- Search ----------------------------------------------------------------------------------------------------

const STOP = new Set(
  'the a an and or of to in on for from is are be been was with without my i me how what why when where which who do does did can could should would will may it its this that these those not at by as your you we our they them their there here have has had get got need needs want use using used some any many much yet still also just into about than then if so no yes one way work works convention conventions don t s re ve ll'.split(' '),
);

export function terms(query) {
  const words = query.toLowerCase().split(/[^a-z0-9_µ.+]+/).map((w) => w.replace(/^[._]+|[._]+$/g, '')).filter((w) => w.length > 1 && !STOP.has(w));
  const out = new Map(words.map((w) => [w, 1]));
  // "set_rate" or "movetrics.Fdt" also count, at less weight, by their parts.
  for (const w of words) for (const part of w.split(/[._]/)) if (part !== w && part.length > 1 && !STOP.has(part) && !out.has(part)) out.set(part, 0.3);
  return [...out];
}

// Cuts English endings, so that a question's "tested", "samples" or "synchronising" finds "test", "sample" and
// "synchronise". Names with digits or underscores stay as they are.
function stem(w) {
  if (w.length < 5 || /[0-9_.+]/.test(w)) return w;
  const s = w.replace(/(ations?|ated|ating|ates?|ises?|ised|ising|izes?|ized|izing|ings?|ed|ies|es|s|e)$/, '');
  return s.length >= 4 ? s : w;
}

const isWord = (c) => c !== undefined && ((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9'));

// The same thing under another name: the docs write British English, and both the short and the long form.
const ALIAS = {
  cop: ['centre of pressure'], center: ['centre'], axis: ['axes'], axes: ['axis'], ble: ['bluetooth'], bluetooth: ['ble'],
  mocap: ['motion capture'], lsl: ['lab streaming layer'], frequency: ['rate'], tare: ['zero'], volts: ['volt'], javascript: ['typescript'],
};

// Occurrences of a word that start at a word boundary. A short whole word ("fz", "sign") must end there too, or with a
// plural s, so that "sign" does not count "signal"; a stem or a long word may continue.
function count(hay, word, open) {
  let n = 0;
  for (let at = hay.indexOf(word); at >= 0 && n < 50; at = hay.indexOf(word, at + word.length)) {
    if (isWord(hay[at - 1])) continue;
    const next = hay[at + word.length];
    if (open || !isWord(next) || (next === 's' && word.length > 2 && !isWord(hay[at + word.length + 1]))) n++;
  }
  return n;
}

// A query word as search counts it: its stem, and what else means the same.
function forms(word) {
  const s = stem(word);
  return [[s, s.length >= 5 || s !== word], ...(ALIAS[word] || []).map((a) => [a, a.length >= 5])];
}

const countAll = (hay, list) => list.reduce((n, [w, open]) => n + count(hay, w, open), 0);

// Is b one typing mistake from a (two for long words)? Damerau-Levenshtein, given up as soon as it exceeds max.
function near(a, b, max) {
  if (Math.abs(a.length - b.length) > max) return false;
  let prev2 = [];
  let prev = Array.from({ length: b.length + 1 }, (_, i) => i);
  for (let i = 1; i <= a.length; i++) {
    const row = [i];
    let best = i;
    for (let j = 1; j <= b.length; j++) {
      let v = Math.min(prev[j] + 1, row[j - 1] + 1, prev[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
      if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) v = Math.min(v, prev2[j - 2] + 1);
      row.push(v);
      best = Math.min(best, v);
    }
    if (best > max) return false;
    prev2 = prev;
    prev = row;
  }
  return prev[b.length] <= max;
}

// A word the documentation does not hold at all is probably mistyped: look for the closest ones. The list of words is
// made only when this is first needed.
function corrections(index, word) {
  if (word.length < 5 || /[0-9_.]/.test(word)) return [];
  index.words ||= [...new Set(index.sections.flatMap((s) => s.low.match(/[a-z]{4,}/g) || []))];
  const max = word.length >= 8 ? 2 : 1;
  return index.words.filter((w) => w[0] === word[0] && near(word, w, max)).slice(0, 3);
}

function search(index, query) {
  const q = terms(query).slice(0, MAX_TERMS).map(([word, weight]) => {
    let list = forms(word);
    if (!index.sections.some((s) => countAll(s.low, list) || countAll(s.asked, list))) list = corrections(index, word).flatMap(forms);
    return { list, weight };
  }).filter((t) => t.list.length);
  if (!q.length) return [];
  const N = index.sections.length;
  const tf = q.map((t) => index.sections.map((s) => countAll(s.low, t.list)));
  const idf = tf.map((column) => {
    const df = column.filter(Boolean).length;
    return Math.log(1 + (N - df + 0.5) / (df + 0.5));
  });
  const total = q.reduce((sum, t) => sum + t.weight, 0);
  const scored = [];
  index.sections.forEach((s, i) => {
    let score = 0;
    let covered = 0;
    q.forEach((t, j) => {
      const n = tf[j][i];
      const inHead = countAll(s.head, t.list) > 0;
      const inTitle = countAll(s.title, t.list) > 0;
      const asked = countAll(s.asked, t.list) > 0;
      if (n) score += t.weight * idf[j] * ((n * 2.2) / (n + 1.2 * (0.25 + (0.75 * s.low.length) / index.avg)));
      if (inHead) score += t.weight * 2 * idf[j];
      if (inTitle) score += t.weight * (s.anchor ? 0.8 : 2) * idf[j];
      // What developers call this page's subject counts for the whole page, most for its beginning.
      if (asked) score += t.weight * (s.anchor ? 1 : 2.5) * idf[j];
      if (n || inTitle || asked) covered += t.weight;
    });
    // A section that answers all of the question beats one that repeats a single word of it.
    if (score > 0) scored.push([score * (0.3 + (covered / total) ** 2) * s.doc.weight, s]);
  });
  scored.sort((a, b) => b[0] - a[0]);

  const perDoc = new Map();
  const top = [];
  for (const [, s] of scored) {
    const n = perDoc.get(s.doc) || 0;
    if (n >= MAX_PER_PAGE) continue;
    perDoc.set(s.doc, n + 1);
    top.push(s);
    if (top.length === MAX_RESULTS) break;
  }
  const words = q.map((t) => t.list[0][0]);
  return top.map((s) => ({
    id: s.anchor ? `${s.doc.id}#${s.anchor}` : s.doc.id,
    title: s.heading ? `${s.doc.title}: ${s.heading}` : s.doc.title,
    url: s.anchor ? `${s.doc.url}#${s.anchor}` : s.doc.url,
    text: snippet(s, words),
  }));
}

function snippet(s, words) {
  let at = -1;
  // Show the text around the first hit below the heading line.
  const from = s.heading ? s.low.indexOf('\n') + 1 : 0;
  for (const w of words) {
    at = s.low.indexOf(w, from);
    if (at >= 0) break;
  }
  const start = at < 0 ? from : Math.max(from, at - 100);
  const cut = s.body.slice(start, start + 320).replace(/\s+/g, ' ').trim();
  return `${start > from ? '…' : ''}${cut}${start + 320 < s.body.length ? '…' : ''}`;
}

// ---- Fetch and list --------------------------------------------------------------------------------------------

function fetchDoc(index, id) {
  let key = id.trim();
  for (const prefix of [SITE, REPO, RAW]) if (key.startsWith(`${prefix}/`) || key === prefix) key = key.slice(prefix.length);
  const [path, hash = ''] = key.split('#');
  key = path.replace(/^\/+|\/+$/g, '');
  let doc = index.docs.find((d) => d.id === key);
  if (!doc) {
    let page = key.toLowerCase().replace(/\.(md|html)$/, '').replace(/(^|\/)index$/, '') || 'index';
    page = page.replace(/^docs\//, 'reference/'); // the chapters' paths in the repository
    doc = index.docs.find((d) => d.id === page) || index.docs.find((d) => d.id === `reference/${page}`);
  }
  if (!doc) return { error: `No page or file "${id}". Use search or list_pages to find the id.` };

  let text = doc.text;
  let title = doc.title;
  let url = doc.url;
  let found = null;
  if (hash && hash !== '_top') {
    found = doc.sections.find((s) => s.anchor === hash.toLowerCase());
    if (!found) {
      return { error: `"${doc.id}" has no section "#${hash}". Its sections: ${doc.sections.map((s) => `#${s.anchor}`).join(', ') || 'none'}.` };
    }
    text = doc.text.slice(found.start, found.end).trim();
    title = `${doc.title}: ${found.heading}`;
    url = `${doc.url}#${found.anchor}`;
  }
  return {
    doc: {
      id: found ? `${doc.id}#${found.anchor}` : doc.id,
      title,
      url,
      text,
      metadata: {
        page: doc.id,
        group: doc.group,
        sections: (found ? doc.sections.filter((s) => s.start > found.start && s.start < found.end) : doc.sections).map((s) => `${doc.id}#${s.anchor}`),
      },
    },
  };
}

function list(index) {
  const groups = {};
  for (const d of index.docs) (groups[d.group] ||= []).push({ id: d.id, title: d.title, description: d.description });
  return { site: SITE, groups };
}
