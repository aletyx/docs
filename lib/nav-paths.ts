import { mkdir, readFile, writeFile } from "node:fs/promises";
import { dirname } from "node:path";
import { Client } from "@notionhq/client";
import type { ContentSource } from "blume/sources/types.ts";

// Nav paths: where a page sits in the sidebar, apart from its address.
//
// - `Slug` is the page's address: /docs/<slug>. A page that existed on the Mintlify site keeps the
//   address it had there (its `Canonical URL`), so that address is served directly, with its
//   Markdown twin (/docs/<slug>.md), and never through a redirect.
// - `Nav path` is the page's place in the sidebar: product folder / section folders / page name, e.g.
//   `30-enterprise-builds/03-drools/rule-engine`. A folder is a sidebar group, its numeric prefix sets
//   the order, and a page named `index` is the group's landing page.
//
// Blume reads both off a source entry: `ref` is the sidebar position and a front matter `slug`
// publishes the page away from its folder. The Notion source names each entry after its Slug, so this
// wrapper renames it to its Nav path and writes the Slug as the front matter `slug`. A page with no
// Nav path, or whose Nav path equals its Slug, stays where its Slug puts it.

const CACHE = ".blume/cache/nav-paths.json";
const VALID = /^[a-z0-9-]+(\/[a-z0-9-]+)*$/;

// Slug -> Nav path ("" when the page has none).
type NavPaths = Record<string, string>;

const plain = (parts: { plain_text: string }[] = []) => parts.map((t) => t.plain_text).join("").trim();

const fetchNavPaths = async (database: string, token: string): Promise<NavPaths> => {
  const client = new Client({ auth: token });
  const db = (await client.databases.retrieve({ database_id: database })) as { data_sources: { id: string }[] };
  const paths: NavPaths = {};
  let cursor: string | undefined;
  do {
    const res = await client.dataSources.query({ data_source_id: db.data_sources[0].id, start_cursor: cursor });
    for (const page of res.results as { properties: Record<string, any> }[]) {
      const slug = plain(page.properties.Slug?.rich_text);
      if (slug) paths[slug] = plain(page.properties["Nav path"]?.rich_text);
    }
    cursor = res.has_more ? (res.next_cursor ?? undefined) : undefined;
  } while (cursor);
  return paths;
};

const readCache = async (): Promise<NavPaths | undefined> => {
  const cached = await readFile(CACHE, "utf8").catch(() => undefined);
  return cached ? (JSON.parse(cached) as NavPaths) : undefined;
};

// Fetch the Slug -> Nav path map, keep a copy on disk, and fall back to it when Notion is
// unreachable, the same way lib/notion-links.ts does.
const loadNavPaths = async (): Promise<NavPaths> => {
  const database = process.env.NOTION_DB_ID;
  const token = process.env.NOTION_TOKEN;
  if (!database || !token) {
    console.warn("[nav-paths] NOTION_DB_ID or NOTION_TOKEN unset; using the cached nav paths, if any.");
    return (await readCache()) ?? {};
  }
  try {
    const paths = await fetchNavPaths(database, token);
    await mkdir(dirname(CACHE), { recursive: true });
    await writeFile(CACHE, JSON.stringify(paths, null, 2));
    return paths;
  } catch (error) {
    const cached = await readCache();
    if (!cached) throw error;
    console.warn(`[nav-paths] Notion unreachable, using the cached nav paths: ${(error as Error).message}`);
    return cached;
  }
};

// Renamed ref -> the ref the wrapped source knows the entry by, from the latest full load. Shared by
// every copy of the wrapper (withContext makes new ones), so read() of a single page finds it.
const original = new Map<string, string>();

/** Wraps a content source so each page sits in the sidebar at its Nav path and is served at its Slug. */
export const withNavPaths = (source: ContentSource): ContentSource => ({
  ...source,
  load: async () => {
    const [result, paths] = await Promise.all([source.load(), loadNavPaths()]);
    const taken = new Map(result.entries.map((entry) => [entry.ref, entry.ref]));
    original.clear();
    for (const entry of result.entries) {
      // Entry refs are file names (`x/page.mdx`); Notion slugs have no extension.
      const slug = entry.ref.replace(/\.mdx?$/, "");
      const nav = paths[slug];
      // Not a row of the Docs database (the generated doc-variables page).
      if (nav === undefined) continue;
      if (nav === "") {
        console.warn(`[nav-paths] ${slug} has no Nav path: it sits in the sidebar at its Slug`);
        continue;
      }
      if (nav === slug) continue;
      if (!VALID.test(nav)) {
        console.warn(`[nav-paths] ${slug}: Nav path "${nav}" is not a path of lowercase names; ignored`);
        continue;
      }
      const ref = `${nav}.mdx`;
      const owner = taken.get(ref);
      if (owner !== undefined && owner !== entry.ref) {
        throw new Error(`[nav-paths] ${slug} and ${owner.replace(/\.mdx?$/, "")} share the Nav path "${nav}"`);
      }
      taken.set(ref, entry.ref);
      original.set(ref, entry.ref);
      entry.ref = ref;
      // `data` feeds Blume's route manifest (the page's route, the sidebar, search, the sitemap).
      entry.data.slug = slug;
      // Staged pages render from `raw`, whose front matter Astro parses on its own.
      if (entry.raw?.startsWith("---\n")) entry.raw = entry.raw.replace("---\n", `---\nslug: ${JSON.stringify(slug)}\n`);
      // The hash was taken before the front matter changed: a moved page is a changed page.
      if (entry.hash) entry.hash = `${entry.hash}:${slug}`;
    }
    return result;
  },
  read: source.read
    ? async (ref) => {
        // A process that reads a page without having loaded the source (a render worker) takes the map
        // the last full load saved.
        if (original.size === 0) {
          for (const [slug, nav] of Object.entries((await readCache()) ?? {})) {
            if (nav && nav !== slug && VALID.test(nav)) original.set(`${nav}.mdx`, `${slug}.mdx`);
          }
        }
        return source.read!(original.get(ref) ?? ref);
      }
    : undefined,
  withContext: source.withContext ? (ctx) => withNavPaths(source.withContext!(ctx)) : undefined,
});
