// Builds the generated parts of the site before Astro runs:
//  1. copies the protocol and format chapters (docs/NN-*.md) into the reference section, with Starlight
//     frontmatter and site links between chapters (sdk/docs stays the single source; the copies are not committed);
//  2. writes a plain Markdown copy of every page to public/<page>.md, and all of them in one file to
//     public/llms-full.txt. AI agents read these instead of the HTML: same text, no page furniture.
import { readdirSync, readFileSync, writeFileSync, mkdirSync, rmSync, copyFileSync } from 'node:fs';
import { join, dirname, posix, relative, sep } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const source = join(here, '..', '..', 'docs');
const content = join(here, '..', 'src', 'content', 'docs');
const publicDir = join(here, '..', 'public');
const target = join(content, 'reference');
const SITE = 'https://developers.movetrics.com';

rmSync(target, { recursive: true, force: true });
mkdirSync(target, { recursive: true });
for (const file of readdirSync(source).filter((f) => /^\d\d-.*\.md$/.test(f)).sort()) {
  const text = readFileSync(join(source, file), 'utf8');
  // The number stays in the file name and the address; the page title does without it.
  const heading = (text.match(/^#\s+(.+)$/m)?.[1] ?? file).replace(/^\d+\.\s+/, '');
  const order = Number(file.slice(0, 2));
  const body = text
    .replace(/^#\s+.+\n/m, '')
    // Diagrams live in site/public/diagrams, which the site serves at /diagrams.
    .replace(/\]\(\.\.\/site\/public\/diagrams\/([^)\s]+)\)/g, '](/diagrams/$1)')
    // Links that leave sdk/docs go to the file on GitHub (resolved from sdk/docs first), then links between chapters
    // become site links. In this order, so a rewritten chapter link (../NN-name/) is not sent to GitHub.
    .replace(/\]\((\.\.\/[^)\s]+)\)/g, (_, rel) => `](https://github.com/movetrics/sdk/blob/main/${posix.normalize(`docs/${rel}`)})`)
    .replace(/\]\((\d\d-[^)#]+)\.md(#[^)]*)?\)/g, (_, name, hash) => `](../${name.toLowerCase()}/${hash ?? ''})`);
  // The chapter's first paragraph says what it is for: it becomes the page description (search results, link previews).
  const first = body.trim().split(/\n\s*\n/)[0].replace(/\s+/g, ' ').replace(/\[([^\]]*)\]\([^)]*\)/g, '$1').replace(/[`*]/g, '');
  const description = first.length <= 200 && !/^[#|>!-]/.test(first) ? `description: ${JSON.stringify(first)}\n` : '';
  const front = `---\ntitle: ${JSON.stringify(heading)}\n${description}sidebar:\n  order: ${order}\n---\n\n`;
  writeFileSync(join(target, file), front + body);
}
// The Cloud API page renders the Cloud's own OpenAPI file, copied here so the page and the API never disagree.
copyFileSync(join(source, '..', 'contracts', 'movetrics-public-api-v1.json'), join(publicDir, 'api', 'movetrics-public-api-v1.json'));
console.log(`reference: ${readdirSync(target).length} chapters from sdk/docs`);

// ---- Markdown copies ----------------------------------------------------------------------------------------
const walk = (dir) => readdirSync(dir, { withFileTypes: true }).flatMap((e) =>
  e.isDirectory() ? walk(join(dir, e.name)) : /\.mdx?$/.test(e.name) ? [join(dir, e.name)] : []);
const pages = walk(content).map((path) => {
  const slug = relative(content, path).split(sep).join('/').replace(/\.mdx?$/, '').toLowerCase();
  const text = readFileSync(path, 'utf8');
  const front = text.match(/^---\n([\s\S]*?)\n---\n/)?.[1] ?? '';
  const field = (name) => front.match(new RegExp(`^${name}:\\s*(.+)$`, 'm'))?.[1].replace(/^"(.*)"$/, '$1');
  return { slug, title: field('title') ?? slug, description: field('description'), body: text.replace(/^---\n[\s\S]*?\n---\n/, '') };
});
// Order of llms-full.txt: home, guides, concepts, reference.
const rank = (slug) => (slug === 'index' ? 0 : slug.startsWith('start/') ? 1 : slug.startsWith('concepts/') ? 2 : 3);
pages.sort((a, b) => rank(a.slug) - rank(b.slug) || a.slug.localeCompare(b.slug));
const slugs = new Set(pages.map((p) => p.slug));

function absolute(slug, href) {
  if (href.startsWith('#') || /^[a-z]+:/i.test(href)) return href;
  const url = new URL(href, `${SITE}/${slug === 'index' ? '' : `${slug}/`}`);
  const name = url.pathname.replace(/^\/|\/$/g, '') || 'index';
  return slugs.has(name) ? `${SITE}/${name}.md${url.hash}` : url.href;
}

function plain(page) {
  // Only the text outside code fences is rewritten.
  const parts = page.body.split(/(^[ \t]*```[\s\S]*?^[ \t]*```)/m);
  const body = parts.map((part, i) => i % 2 ? part : part
    .replace(/^import .*\n/gm, '')
    .replace(/<\/?CardGrid[^>]*>\n?/g, '')
    .replace(/<Card title="([^"]*)"[^>]*>\s*([\s\S]*?)\s*<\/Card>/g, (_, title, inner) => `- **${title}.** ${inner.replace(/\s+/g, ' ')}`)
    .replace(/^:::(\w+)(?:\[(.*)\])?\n([\s\S]*?)\n:::$/gm, (_, kind, label, inner) =>
      `**${label ?? kind[0].toUpperCase() + kind.slice(1)}:** ${inner.trim()}`)
    .replace(/\]\(([^)\s]+)\)/g, (_, href) => `](${absolute(page.slug, href)})`)).join('');
  const lead = page.slug === 'index' && page.description ? `${page.description}\n\n` : '';
  return `# ${page.title}\n\n${lead}${body.trim()}\n`;
}

for (const dir of ['start', 'concepts', 'reference']) rmSync(join(publicDir, dir), { recursive: true, force: true });
const full = [];
for (const page of pages) {
  const markdown = plain(page);
  const file = join(publicDir, `${page.slug}.md`);
  mkdirSync(dirname(file), { recursive: true });
  writeFileSync(file, `> Index of all pages: ${SITE}/llms.txt\n\n${markdown}`);
  full.push(`<!-- ${SITE}/${page.slug}.md -->\n\n${markdown}`);
}
writeFileSync(join(publicDir, 'llms-full.txt'), `# Movetrics SDK: the whole documentation in one file\n\n> ${pages.length} pages from ${SITE}. To read one page only, use the index at ${SITE}/llms.txt.\n\n${full.join('\n---\n\n')}`);
console.log(`markdown: ${pages.length} pages and llms-full.txt`);
