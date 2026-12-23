# Building and serving the docs

This is how to build the Aletyx docs and serve them at `https://aletyx.ai/docs`. The site is static: one build command, one output directory, three Notion variables. Page content is written in Notion and pulled at build time, so rebuilding is how content changes reach the site.

## Summary

- Build command: `npm ci && npm run build`
- Output directory: `dist/`, served at `/docs`
- Variables: `NOTION_TOKEN`, `NOTION_DB_ID`, `NOTION_VARS_DB_ID`
- Runtime: Node.js 22.12 or later. Nothing runs on the server: the output is plain files.

## Variables

The build fails at the start if any of these is missing.

| Variable | What it is | Secret |
| --- | --- | --- |
| `NOTION_TOKEN` | Internal integration secret of the Notion integration that reads the docs (starts with `ntn_` or `secret_`). | Yes |
| `NOTION_DB_ID` | ID of the Notion database that holds the pages (the "Blume Docs" database). | No |
| `NOTION_VARS_DB_ID` | ID of the Notion database that holds doc variables, the `{{ALETYX_*}}` values pages substitute at build time ("Doc Variables"). | No |

- The token needs read access only, to both databases: in Notion, add the integration under **Connections** on each database. The build never writes to Notion.
- A database ID is the 32 hex characters in the database's Notion URL. The docs team can supply both IDs.
- The build reads the variables from the environment. For local runs only, it also reads them from `.env` or `.env.local` at the repo root; exported values take precedence. Never commit those files (they are git-ignored).
- In GitHub Actions, the variables come from repository secrets with the same names (see [CI](#ci)).

## Analytics

Production builds load the Google tag set in `lib/analytics.ts` (`GOOGLE_TAG_ID`): a Tag Manager container (`GTM-...`) or a GA4 measurement ID (`G-...`). The ID is public, so it is committed, not a secret.

- `blume dev` never loads it, so local visits are not counted.
- The optional variable `GOOGLE_TAG_ID` overrides the committed ID for one build. Set to an empty string, it turns tracking off: the stage deploy does that.
- A value in neither format fails the build.
- With a Tag Manager container, the tags, their triggers and the cookie consent banner are set up in the container, not here. Pages change without a full load, so page view tags need a History Change trigger.

## Build

```sh
npm ci            # installs exact versions from package-lock.json
npm run build     # same as: make build, or scripts/build-site.sh
```

- Every run fetches all pages from Notion, so a clean build takes several minutes (about 10 on a cold cache). Reruns on the same machine reuse the `.blume/` cache and are much faster.
- The build only publishes pages whose Status is **Published** in Notion. Draft pages are left out.
- `npm run build:preview` (or `make preview`) also includes Draft pages. Use it for review only, never for production.
- The build exits non-zero on any error, for example:
  - a missing variable
  - an unreachable Notion API
  - a page that fails validation
  - an unknown `{{ALETYX_*}}` key

  Treat a non-zero exit as a failed deploy and keep the previous version live.
- Optional check after building: `npm run links-check` reports internal links that don't resolve. It exits non-zero if any are broken.

## Output

`dist/` holds the whole site and nothing else. Serve its contents at `https://aletyx.ai/docs/`, so that `dist/quickstart/index.html` answers `/docs/quickstart`. Every URL the site uses is under `/docs`, including assets (`/docs/_astro/...`), `llms.txt`, `robots.txt` and `sitemap.xml`, so the host only needs the `/docs/*` route.

The routing matches the previous Mintlify site. To switch over, keep the existing `aletyx.ai/docs/*` route and point it at the new host instead of Mintlify.

The host must:

- Serve `x/index.html` at `/docs/x` directly (status 200, no redirect), and redirect `/docs/x/` to `/docs/x`. Every link, canonical tag and sitemap entry uses the form without the trailing slash, as the Mintlify site did. A host that serves pages at `/docs/x/` instead puts a temporary redirect in front of every page and a second hop behind every 301.
  - Cloudflare Workers static assets: set `html_handling = "drop-trailing-slash"` under `[assets]` in `wrangler.toml`. The default, `auto-trailing-slash`, answers `/docs/x` with a 307 to `/docs/x/`, and an old address requested with a trailing slash gets a meta-refresh page instead of its 301.
- Serve `404.html` with status 404 for unknown paths.
- Apply the redirects (301s for moved pages) and headers that the build generates. They come in two formats; use the one your host reads:
  - `_redirects` and `_headers`: Cloudflare Pages, Cloudflare Workers static assets, Netlify.
  - `vercel.json`: Vercel.

  On any other host, recreate the rules from `blume-redirects.json` and `_headers`.
- Not cache HTML for long, so content updates show up after a rebuild. Files under `/docs/_astro/` have content hashes in their names and can be cached for a long time.

## CI

`.github/workflows/build-docs.yml` builds the site on demand (Actions, **Build docs**, **Run workflow**) and checks the old addresses. Ticking **preview** includes Draft pages.

The workflow keeps no artifact while this repository is public: anyone signed in to GitHub could download it, Draft pages included. In a private repository it uploads `dist/` as the `blume-docs-site` artifact (`blume-docs-site-preview` for a preview build; never deploy that one).

The workflow reads `NOTION_TOKEN`, `NOTION_DB_ID` and `NOTION_VARS_DB_ID` from repository secrets.

## Old addresses

A page that existed on the Mintlify site is served at the address it had there: its Slug in Notion is the path of its Canonical URL, so the address answers 200 directly, and so does its Markdown twin (`/docs/<slug>.md`). Where a page sits in the sidebar is a separate column, Nav path (`lib/nav-paths.ts`), so moving a page in the sidebar changes no address.

`redirects` in `blume.config.ts` covers the addresses that are not a page's own: Mintlify addresses that were aliases or whose page was merged, renamed or retired, and the addresses the Blume site served from its launch until 2026-12-17, when pages sat under product folders (`/docs/platform/...`, `/docs/playground/...`, `/docs/enterprise-builds/...`, `/docs/dc/...`). `scripts/launch-urls.txt` lists the 555 addresses that must keep working: the 246 URLs of the Mintlify sitemap, 83 more that Search Console, backlinks or Mintlify's own redirects know, and the 226 product-folder addresses.

`scripts/launch-check.py` fails (exit 1) if any of them ends in a 404, a redirect to a missing page, or a chain of redirects:

```sh
scripts/launch-check.py                     # the build in dist/, no network
scripts/launch-check.py https://aletyx.ai   # the deployed site
```

- Run it on the build before every deploy (the **Build docs** workflow does), and on the site right after the switch from Mintlify. Treat a failure like a failed build: keep the previous version live.
- Against a host it also fails when a page answers with a redirect that only adds or removes the trailing slash (see [Output](#output)).
- For a host behind Cloudflare Access, pass a service token: `--header 'CF-Access-Client-Id: ...' --header 'CF-Access-Client-Secret: ...'`.
- Redirects with `status: 302` in `blume.config.ts` are temporary: the page that replaces the old one is still a Draft in Notion. When the page is published, point the line at it and remove `status`.

## Verify a deploy

- `https://aletyx.ai/docs` loads with styles (CSS comes from `/docs/_astro/`).
- `https://aletyx.ai/docs/llms.txt` and `https://aletyx.ai/docs/sitemap.xml` return 200.
- `https://aletyx.ai/docs/quickstart` returns 200 directly, with no redirect to `/docs/quickstart/`.
- `scripts/launch-check.py https://aletyx.ai` passes: every old address reaches a page. For example `https://aletyx.ai/docs/drools/engine` and `https://aletyx.ai/docs/drools/engine.md` return 200 directly, and `https://aletyx.ai/docs/enterprise-builds/03-drools/rule-engine` returns 301 to `/docs/drools/engine`.
- An unknown path such as `https://aletyx.ai/docs/does-not-exist` returns 404 with the docs 404 page.

After the switch from Mintlify, resubmit `https://aletyx.ai/docs/sitemap.xml` in Google Search Console, and watch its Page indexing report for new 404s for four weeks.
