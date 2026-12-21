// Movetrics developer docs MCP connector.
//
// A read-only, public Model Context Protocol server (Streamable HTTP, JSON responses, no sessions, no auth), so that
// a coding agent or an AI chat can search the docs and read the one section it needs instead of all 440 KB of them.
// It reads what the site publishes (llms-full.txt and llms.txt, written by scripts/sync-docs.mjs) and a few files of
// the public repository that the docs send a developer to (AGENTS.md, the client READMEs, the contracts), so it never
// needs its own copy of anything.
//
// The same file runs as a Cloudflare Pages Function (site/functions/mcp.js -> /mcp) and inside a plain Worker
// (../connector/worker.js). In a Pages project that also builds the site, the two text files come from its own
// assets; anywhere else they come from the live site.

const SITE = 'https://developers.movetrics.com';
const REPO = 'https://github.com/movetrics/sdk/blob/main';
const RAW = 'https://raw.githubusercontent.com/movetrics/sdk/main';

const SERVER = { name: 'movetrics-developers', title: 'Movetrics developer docs', version: '1.0.0' };
const PROTOCOLS = ['2025-11-25', '2025-06-18', '2025-03-26', '2024-11-05'];
const RATE_LIMIT = 120; // requests per minute per IP and isolate; the content is public, this only stops floods
const TTL_MS = 10 * 60 * 1000; // the site is rebuilt at most a few times a day
const RETRY_MS = 60 * 1000; // after a failed or partial load
const MAX_RESULTS = 8;
const MAX_BODY = 64 * 1024; // a search or fetch call is a few hundred bytes
const MAX_TERMS = 16; // bounds the work of one search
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

const READ_ONLY = { readOnlyHint: true, openWorldHint: false };

const TOOLS = [
  {
    name: 'search',
    title: 'Search the Movetrics developer docs',
    description:
      'Search the Movetrics SDK documentation, section by section. Returns the best sections with id, title, URL and a snippet. Use a few English keywords, function names or command names, e.g. "set sample rate", "read_studio_c3d", "GET_SYNC_MODE", "stream frame layout". Then call fetch with an id.',
    inputSchema: {
      type: 'object',
      properties: { query: { type: 'string', description: 'Keywords, a function or command name, or a short question in English.' } },
      required: ['query'],
    },
    annotations: { ...READ_ONLY, title: 'Search the Movetrics developer docs' },
  },
  {
    name: 'fetch',
    title: 'Read a Movetrics developer docs page or section',
    description:
      'Return the text (Markdown or JSON) of one documentation page, one section of it, or one repository file. The id comes from search or list_pages, e.g. "start/python", "reference/04-host-commands", "reference/05-measurement-stream#…", "AGENTS.md", "python/README.md"; a developers.movetrics.com or github.com/movetrics/sdk URL also works.',
    inputSchema: {
      type: 'object',
      properties: { id: { type: 'string', description: 'Page, section or file id, or its URL.' } },
      required: ['id'],
    },
    annotations: { ...READ_ONLY, title: 'Read a Movetrics developer docs page or section' },
  },
  {
    name: 'list_pages',
    title: 'List all Movetrics developer docs pages',
    description: 'List every documentation page and repository file, with id, title and what it is for.',
    inputSchema: { type: 'object', properties: {} },
    annotations: { ...READ_ONLY, title: 'List all Movetrics developer docs pages' },
  },
];

const CORS = {
  'Access-Control-Allow-Origin': '*',
  'Access-Control-Allow-Methods': 'POST, GET, OPTIONS',
  'Access-Control-Allow-Headers': 'Content-Type, Accept, Authorization, Mcp-Session-Id, Mcp-Protocol-Version, Last-Event-ID',
  'Access-Control-Expose-Headers': 'Mcp-Session-Id, Mcp-Protocol-Version',
  'Access-Control-Max-Age': '86400',
};

const hits = new Map();

export async function onRequest({ request, env }) {
  if (request.method === 'OPTIONS') return new Response(null, { status: 204, headers: CORS });
  if (request.method === 'GET') {
    return new Response(
      `Movetrics developer docs MCP server. Add this URL as a connector in your AI assistant: ${new URL('/mcp', request.url).href}\nDocs: ${SITE}/\n`,
      { status: 405, headers: { ...CORS, Allow: 'POST, OPTIONS', 'Content-Type': 'text/plain; charset=utf-8' } },
    );
  }
  if (request.method !== 'POST') return new Response(null, { status: 405, headers: { ...CORS, Allow: 'POST, GET, OPTIONS' } });

  const ip = request.headers.get('CF-Connecting-IP') || 'unknown';
  const minute = Math.floor(Date.now() / 60000);
  const key = `${ip}:${minute}`;
  const n = (hits.get(key) || 0) + 1;
  hits.set(key, n);
  if (hits.size > 5000) for (const k of hits.keys()) if (!k.endsWith(`:${minute}`)) hits.delete(k);
  if (n > RATE_LIMIT) return json({ jsonrpc: '2.0', id: null, error: { code: -32000, message: 'Too many requests; try again in a minute.' } }, 429);

  let body;
  try {
    const raw = await request.text();
    if (raw.length > MAX_BODY) return json({ jsonrpc: '2.0', id: null, error: { code: -32600, message: 'Request too large' } }, 413);
    body = JSON.parse(raw);
  } catch {
    return json({ jsonrpc: '2.0', id: null, error: { code: -32700, message: 'Parse error' } }, 400);
  }

  const batch = Array.isArray(body);
  if (batch && (!body.length || body.length > 20)) {
    return json({ jsonrpc: '2.0', id: null, error: { code: -32600, message: 'Invalid request: a batch holds 1 to 20 messages' } }, 400);
  }
  const replies = [];
  for (const msg of batch ? body : [body]) {
    const reply = await handle(msg, request, env);
    if (reply) replies.push(reply);
  }
  if (!replies.length) return new Response(null, { status: 202, headers: CORS });
  return json(batch ? replies : replies[0]);
}

function json(obj, status = 200) {
  return new Response(JSON.stringify(obj), { status, headers: { ...CORS, 'Content-Type': 'application/json' } });
}

async function handle(msg, request, env) {
  if (!msg || msg.jsonrpc !== '2.0' || typeof msg.method !== 'string') {
    return msg && 'id' in msg ? { jsonrpc: '2.0', id: msg.id ?? null, error: { code: -32600, message: 'Invalid request' } } : null;
  }
  const isNotification = !('id' in msg);
  const ok = (result) => (isNotification ? null : { jsonrpc: '2.0', id: msg.id, result });
  const fail = (code, message) => (isNotification ? null : { jsonrpc: '2.0', id: msg.id, error: { code, message } });
  const toolError = (text) => ok({ isError: true, content: [{ type: 'text', text }] });

  switch (msg.method) {
    case 'initialize': {
      const asked = msg.params?.protocolVersion;
      return ok({
        protocolVersion: PROTOCOLS.includes(asked) ? asked : PROTOCOLS[0],
        capabilities: { tools: { listChanged: false } },
        serverInfo: SERVER,
        instructions: INSTRUCTIONS,
      });
    }
    case 'ping':
      return ok({});
    case 'tools/list':
      return ok({ tools: TOOLS });
    case 'tools/call': {
      const name = msg.params?.name;
      const args = msg.params?.arguments || {};
      if (!TOOLS.some((t) => t.name === name)) return fail(-32602, `Unknown tool: ${name}`);
      let index;
      try {
        index = await load(request, env);
      } catch (e) {
        return toolError(`The documentation could not be loaded (${e.message}). Read ${SITE}/llms.txt instead.`);
      }
      if (name === 'search') return ok(result(search(index, String(args.query || '').slice(0, 500))));
      if (name === 'list_pages') return ok(result(list(index)));
      const found = fetchDoc(index, String(args.id || '').slice(0, 500));
      return found.error ? toolError(found.error) : ok(result(found.doc));
    }
    case 'resources/list':
      return ok({ resources: [] });
    case 'prompts/list':
      return ok({ prompts: [] });
    default:
      if (isNotification) return null; // notifications/initialized, notifications/cancelled, ...
      return fail(-32601, `Method not found: ${msg.method}`);
  }
}

function result(obj) {
  return { content: [{ type: 'text', text: JSON.stringify(obj) }], structuredContent: obj };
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
      sections.push({ doc, anchor: s.anchor, heading: s.heading, body, low: body.toLowerCase(), head, title: doc.title.toLowerCase() });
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
  'the a an and or of to in on for from is are be with my i me how what why when where which do does can it this that not at by as your you we convention conventions'.split(' '),
);

export function terms(query) {
  const words = query.toLowerCase().split(/[^a-z0-9_µ.]+/).map((w) => w.replace(/^[._]+|[._]+$/g, '')).filter((w) => w.length > 1 && !STOP.has(w));
  const out = new Map(words.map((w) => [w, 1]));
  // "set_rate" or "movetrics.Fdt" also count, at less weight, by their parts.
  for (const w of words) for (const part of w.split(/[._]/)) if (part !== w && part.length > 1 && !STOP.has(part) && !out.has(part)) out.set(part, 0.3);
  return [...out];
}

const isWord = (c) => c !== undefined && ((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9'));

// The same thing under another name: the docs write British English, and both the short and the long form.
const ALIAS = { cop: 'centre of pressure', center: 'centre', axis: 'axes', axes: 'axis', ble: 'bluetooth', bluetooth: 'ble', mocap: 'motion capture', lsl: 'lab streaming layer' };

// Occurrences of a word that start at a word boundary. Short words ("fz", "sign") must end there too, or with a
// plural s, so that "sign" does not count "signal".
function count(hay, word) {
  let n = 0;
  for (let at = hay.indexOf(word); at >= 0 && n < 50; at = hay.indexOf(word, at + word.length)) {
    if (isWord(hay[at - 1])) continue;
    const next = hay[at + word.length];
    if (word.length > 4 || !isWord(next) || (next === 's' && word.length > 2 && !isWord(hay[at + word.length + 1]))) n++;
  }
  return n;
}

const countAll = (hay, word) => count(hay, word) + (ALIAS[word] ? count(hay, ALIAS[word]) : 0);

// "rates" should find "rate": drop a plural s from longer words.
const stem = (w) => (w.length > 4 && w.endsWith('s') && !w.endsWith('ss') ? w.slice(0, -1) : w);

function search(index, query) {
  const q = terms(query).slice(0, MAX_TERMS).map(([w, weight]) => [stem(w), weight]);
  if (!q.length) return { results: [] };
  const N = index.sections.length;
  const tf = q.map(([w]) => index.sections.map((s) => countAll(s.low, w)));
  const idf = tf.map((column) => {
    const df = column.filter(Boolean).length;
    return Math.log(1 + (N - df + 0.5) / (df + 0.5));
  });
  const total = q.reduce((sum, [, weight]) => sum + weight, 0);
  const scored = [];
  index.sections.forEach((s, i) => {
    let score = 0;
    let covered = 0;
    q.forEach(([w, weight], j) => {
      const n = tf[j][i];
      const inHead = countAll(s.head, w) > 0;
      const inTitle = countAll(s.title, w) > 0;
      if (n) score += weight * idf[j] * ((n * 2.2) / (n + 1.2 * (0.25 + (0.75 * s.low.length) / index.avg)));
      if (inHead) score += weight * 2 * idf[j];
      if (inTitle) score += weight * (s.anchor ? 0.8 : 2) * idf[j];
      if (n || inTitle) covered += weight;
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
  return {
    results: top.map((s) => ({
      id: s.anchor ? `${s.doc.id}#${s.anchor}` : s.doc.id,
      title: s.heading ? `${s.doc.title}: ${s.heading}` : s.doc.title,
      url: s.anchor ? `${s.doc.url}#${s.anchor}` : s.doc.url,
      text: snippet(s, q),
    })),
  };
}

function snippet(s, q) {
  let at = -1;
  // Show the text around the first hit below the heading line.
  const from = s.heading ? s.low.indexOf('\n') + 1 : 0;
  for (const [w] of q) {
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
