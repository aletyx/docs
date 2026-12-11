import { mkdir, readFile, writeFile } from "node:fs/promises";
import { dirname } from "node:path";
import { Client } from "@notionhq/client";
import { extractHeadings } from "blume/core/sources/normalize.ts";
import type { ContentSource } from "blume/sources/types.ts";

// Notion page links: pages link to each other as Notion page links, so a link works in
// Notion (it opens the target page there) and, after this rewrite, on the site.
//
// - A link to a page of the Docs database (https://www.notion.so/<id>, https://app.notion.com/p/
//   <title>-<id>, or the editor's own /<id>) becomes /docs/<slug>.
// - A link to a heading block of such a page (Notion's "Copy link to block": <page link>#<block id>)
//   becomes /docs/<slug>#<heading anchor>, so section links work in Notion too. The anchor is the
//   heading's text slugged the way Blume slugs it, read from the target page's rendered Markdown.
//   A block anchor that names no heading of the target page links to the page, with a warning.
// - An absolute https://aletyx.ai/docs/... link becomes root-relative /docs/..., so a click in
//   `blume dev` stays on the dev server and production is unchanged.
// - A Published page that links to a Draft page, in either form, gets a warning: that link 404s in production.
//   A link to a Notion page outside the Docs database is left as is, with a warning.

const CACHE = ".blume/cache/notion-links.json";
const BLOCK_CACHE = ".blume/cache/notion-link-blocks.json";
const SITE = "https://aletyx.ai/docs";

interface Target {
  slug: string;
  draft: boolean;
}
type Targets = Record<string, Target>;
// Block id -> heading text, and which of the page's headings with that text it is (0 = first), for the
// heading blocks that section links point at.
type Blocks = Record<string, { text: string; nth: number }>;
// Page slug -> its headings (text and anchor), in document order.
type Anchors = Record<string, { text: string; slug: string }[]>;

const ID = String.raw`([0-9a-f]{32}|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})`;
const NOTION_URL = new RegExp(
  String.raw`^(?:https?://(?:www\.)?notion\.so/(?:[^/?#)\s]+/)?|https?://app\.notion\.com/p/(?:[^/?#)\s]+/)?|/)` +
    String.raw`(?:[^/?#)\s]*-)?` +
    ID +
    String.raw`(?:\?[^#)\s]*)?(?:#([^)\s]*))?$`,
  "i",
);
// The URL part of a Markdown link or image: ](url) or ](url "title").
const LINK = /\]\(([^)\s]+)((?:\s+"[^"]*")?)\)/g;

const plain = (parts: { plain_text: string }[] = []) => parts.map((t) => t.plain_text).join("").trim();
const normalizeId = (id: string) => id.replace(/-/g, "").toLowerCase();
const pathOf = (slug: string) => {
  const path = slug.replace(/(^|\/)index$/, "");
  return path ? `/docs/${path}` : "/docs";
};

const fetchTargets = async (database: string, token: string): Promise<Targets> => {
  const client = new Client({ auth: token });
  const db = (await client.databases.retrieve({ database_id: database })) as { data_sources: { id: string }[] };
  const targets: Targets = {};
  let cursor: string | undefined;
  do {
    const res = await client.dataSources.query({ data_source_id: db.data_sources[0].id, start_cursor: cursor });
    for (const page of res.results as { id: string; properties: Record<string, any> }[]) {
      const slug = plain(page.properties.Slug?.rich_text);
      if (!slug) continue;
      targets[normalizeId(page.id)] = { slug, draft: page.properties.Status?.select?.name !== "Published" };
    }
    cursor = res.has_more ? (res.next_cursor ?? undefined) : undefined;
  } while (cursor);
  return targets;
};

const readCache = async <T>(file = CACHE): Promise<T | undefined> => {
  const cached = await readFile(file, "utf8").catch(() => undefined);
  return cached ? (JSON.parse(cached) as T) : undefined;
};

// Fetch the page id -> slug map, keep a copy on disk, and fall back to it when Notion is
// unreachable, the same way lib/doc-variables.ts does.
const loadTargets = async (): Promise<Targets> => {
  const database = process.env.NOTION_DB_ID;
  const token = process.env.NOTION_TOKEN;
  if (!database || !token) {
    console.warn("[notion-links] NOTION_DB_ID or NOTION_TOKEN unset; using the cached page map, if any.");
    return (await readCache<Targets>()) ?? {};
  }
  try {
    const targets = await fetchTargets(database, token);
    await mkdir(dirname(CACHE), { recursive: true });
    await writeFile(CACHE, JSON.stringify(targets, null, 2));
    return targets;
  } catch (error) {
    const cached = await readCache<Targets>();
    if (!cached) throw error;
    console.warn(`[notion-links] Notion unreachable, using the cached page map: ${(error as Error).message}`);
    return cached;
  }
};

const BLOCK_ID = /^([0-9a-f]{32}|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$/i;
// The [page id, block id] of every Notion block link in a page.
const blockLinks = (text: string) =>
  [...text.matchAll(LINK)].flatMap(([, url]) => {
    const notion = NOTION_URL.exec(url);
    return notion?.[2] && BLOCK_ID.test(notion[2]) ? [[normalizeId(notion[1]), normalizeId(notion[2])] as const] : [];
  });

const squash = (text: string) => text.replace(/\s+/g, " ").trim();
// A heading as Notion stores it can hold {{ALETYX_...}} tokens, which the page shows as their values
// (lib/doc-variables.ts runs first), so a token matches any text.
const sameText = (rendered: string, notion: string) =>
  new RegExp(
    `^${squash(notion)
      .split(/\{\{ALETYX_[A-Z0-9_]+\}\}/)
      .map((part) => part.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"))
      .join(".+?")}$`,
  ).test(squash(rendered));

// The heading blocks of a Notion page, in document order (headings inside toggles and columns included).
const headingBlocks = async (client: Client, id: string): Promise<{ id: string; text: string }[]> => {
  const out: { id: string; text: string }[] = [];
  let cursor: string | undefined;
  do {
    const res = await client.blocks.children.list({ block_id: id, start_cursor: cursor, page_size: 100 });
    for (const block of res.results as Record<string, any>[]) {
      if (/^heading_[123]$/.test(block.type)) out.push({ id: normalizeId(block.id), text: plain(block[block.type].rich_text) });
      if (block.has_children && block.type !== "child_page" && block.type !== "child_database") out.push(...(await headingBlocks(client, block.id)));
    }
    cursor = res.has_more ? (res.next_cursor ?? undefined) : undefined;
  } while (cursor);
  return out;
};

// Fetch the text of every heading block a section link points at (one request per block), keep a copy
// on disk, and fall back to it when Notion is unreachable. When the target page has several headings
// with that text, its heading blocks are read too, to tell which one the link means.
const loadBlocks = async (links: (readonly [string, string])[], targets: Targets, anchors: Anchors): Promise<Blocks> => {
  // Entries written before `nth` existed were plain strings: drop them.
  const cached = Object.fromEntries(
    Object.entries((await readCache<Blocks>(BLOCK_CACHE)) ?? {}).filter(([, block]) => typeof block === "object"),
  ) as Blocks;
  const token = process.env.NOTION_TOKEN;
  if (!token || links.length === 0) return cached;
  const client = new Client({ auth: token });
  const blocks: Blocks = {};
  const pages = new Map<string, Promise<{ id: string; text: string }[]>>();
  for (const [id, page] of new Map(links.map(([page, id]) => [id, page]))) {
    try {
      const block = (await client.blocks.retrieve({ block_id: id })) as Record<string, any>;
      const text = plain(block[block.type]?.rich_text);
      const slug = targets[page]?.slug;
      let nth = 0;
      if (slug && (anchors[slug]?.filter((h) => sameText(h.text, text)).length ?? 0) > 1) {
        if (!pages.has(page)) pages.set(page, headingBlocks(client, page));
        const same = (await pages.get(page)!).filter((h) => h.text === text);
        nth = Math.max(0, same.findIndex((h) => h.id === id));
      }
      blocks[id] = { text, nth };
    } catch (error) {
      if (cached[id] === undefined) console.warn(`[notion-links] can't read linked block ${id}: ${(error as Error).message}`);
      else blocks[id] = cached[id];
    }
  }
  await mkdir(dirname(BLOCK_CACHE), { recursive: true });
  await writeFile(BLOCK_CACHE, JSON.stringify({ ...cached, ...blocks }, null, 2));
  return blocks;
};

interface Context {
  targets: Targets;
  blocks: Blocks;
  anchors: Anchors;
}

const anchorOf = (ctx: Context, target: Target, blockId: string | undefined, where: string, warn: (m: string) => void) => {
  if (!blockId || !BLOCK_ID.test(blockId)) return "";
  const block = ctx.blocks[normalizeId(blockId)];
  const same = block === undefined ? [] : (ctx.anchors[target.slug]?.filter((h) => sameText(h.text, block.text)) ?? []);
  const heading = same[block?.nth ?? 0] ?? same[0];
  if (heading) return `#${heading.slug}`;
  warn(`[notion-links] ${where} links to block ${blockId} of ${target.slug}, which is not one of its headings; linking to the page`);
  return "";
};

const rewrite = (text: string, ctx: Context, where: string, published: boolean, warn: (m: string) => void) =>
  text.replace(LINK, (match, url: string, title: string) => {
    const { targets } = ctx;
    const notion = NOTION_URL.exec(url);
    if (notion) {
      const target = targets[normalizeId(notion[1])];
      if (!target) {
        warn(`[notion-links] ${where} links to a Notion page outside the Docs database: ${url}`);
        return match;
      }
      if (published && target.draft) warn(`[notion-links] ${where} is Published but links to Draft ${target.slug} (404 in production)`);
      return `](${pathOf(target.slug)}${anchorOf(ctx, target, notion[2], where, warn)}${title})`;
    }
    if (url === SITE || url.startsWith(`${SITE}/`) || url.startsWith(`${SITE}#`)) {
      const slug = url.slice(SITE.length).replace(/[?#].*$/, "").replace(/^\/|\/$/g, "");
      const target = Object.values(targets).find((t) => t.slug === slug || t.slug === (slug ? `${slug}/index` : "index"));
      if (published && target?.draft) warn(`[notion-links] ${where} is Published but links to Draft ${target.slug} (404 in production)`);
      return `](/docs${url.slice(SITE.length)}${title})`;
    }
    return match;
  });

const context = async (entries: { ref: string; body: { text: string } }[], targets: Targets): Promise<Context> => {
  const anchors: Anchors = {};
  for (const entry of entries) {
    const headings = extractHeadings(entry.body.text).map(({ text, slug }) => ({ text, slug }));
    // Entry refs are file names (`x/page.mdx`); Notion slugs have no extension.
    const slug = entry.ref.replace(/\.mdx?$/, "");
    anchors[slug] = headings;
    // A folder's index page is entry `x/index` or `x`; its Notion slug may be either.
    anchors[slug.endsWith("/index") ? slug.slice(0, -"/index".length) : `${slug}/index`] ??= headings;
  }
  const blocks = await loadBlocks(entries.flatMap((entry) => blockLinks(entry.body.text)), targets, anchors);
  return { targets, blocks, anchors };
};

// The context of the latest full load, shared by every copy of the wrapper (withContext makes new ones),
// so read() of a single page still resolves section links into other pages.
let latest: Context | undefined;

/** Wraps a content source so Notion page links and absolute docs links become site links. */
export const withNotionLinks = (source: ContentSource): ContentSource => {
  return {
    ...source,
    load: async () => {
      const [result, targets] = await Promise.all([source.load(), loadTargets()]);
      const ctx = (latest = await context(result.entries, targets));
      const warned = new Set<string>();
      const warn = (message: string) => {
        if (!warned.has(message)) console.warn((warned.add(message), message));
      };
      for (const entry of result.entries) {
        const published = entry.data.draft !== true;
        entry.body.text = rewrite(entry.body.text, ctx, entry.ref, published, warn);
        // Staged pages render from `raw` (front matter + body), not `body.text`.
        if (entry.raw !== undefined) entry.raw = rewrite(entry.raw, ctx, entry.ref, published, () => {});
      }
      return result;
    },
    read: source.read
      ? async (ref) => {
          const text = await source.read!(ref);
          const ctx = latest ?? (await context([{ ref, body: { text } }], await loadTargets()));
          return rewrite(text, ctx, ref, false, () => {});
        }
      : undefined,
    withContext: source.withContext ? (ctx) => withNotionLinks(source.withContext!(ctx)) : undefined,
  };
};
