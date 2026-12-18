# Working agreements

## Where docs live

- Docs live in Notion (the Blume Docs database), not in this repo. The old Mintlify site is archived under `archive/mintlify/` (pages, `docs.json`, images): don't change, build, or check it unless told to; read it only as a migration source.
- Register every migrated or new page on the [Blume migration tracker](https://app.notion.com/p/aletyx/Blume-migration-tracker-3e9abc1d8c6481dcb8f2f38bf3accbef?pvs=28). With every change, update the completion line at the top (Mintlify nav rows with a Notion URL, out of all nav rows) and add a dated entry under Changelog (newest first).
- Check every new or changed page in `blume dev` at `/docs/<slug>`: every section, callout, list, code block, image and link must render. Drafts show only in `blume dev`.
- After adding or changing a page, compare it with the other pages. If two are too similar, propose a merge; the user chooses which page to keep. Never merge on your own.

## Addresses and the sidebar

- `Slug` is the page's address: `/docs/<slug>`. A page that existed on the Mintlify site keeps the address it had there: its Slug is the path of its `Canonical URL`. That address is served directly, with its Markdown twin (`/docs/<slug>.md`), never through a redirect. Don't change the Slug of such a page.
- `Nav path` is the page's place in the sidebar, apart from its address: product folder, section folders, page name (e.g. `30-enterprise-builds/03-drools/rule-engine`). Each folder is a sidebar group, its numeric prefix sets the order, and a page named `index` is the group's landing page. The product folders are `10-platform`, `20-playground`, `30-enterprise-builds` and `40-decision-control`; Get started pages have no folder. `lib/nav-paths.ts` applies it, and the build warns about a page with no Nav path.
- To move a page in the sidebar, change its Nav path: the address stays, so no redirect is needed.
- A new page gets both: a Nav path in its product folder, and a Slug that will not change once the page is Published.
- The site has one sidebar and no product tabs: Blume matches a tab to a page by the start of its address, and the Mintlify addresses do not start with their product.

## Review flags

- Every page has a Flag:
  - `⚑ Green`: great content, no broken links, nothing needed.
  - `⚑ Review` (yellow): looks good, but something may need an eye.
  - `⚑ Red`: broken links, outdated content, conflicts, or anything needing manual review or the user's decision.
- A Red page gets a comment listing each open item and, unless it is Published (ask first), a red 🚩 callout at the top saying what is needed and from whom (engineering, product, or the user). Remove the callout when the page leaves Red.
- A page waiting on engineering or product stays Red until the answer is applied.
- Record every Red-flag resolution as a page comment (what was decided, by whom, what changed). Comment before trashing a page; Notion can't comment on trashed pages.
- Delete an issue comment (a 🚩 finding, or a reply saying it's fixed) once its fix is verified in Notion and on the rendered site. Keep the dated resolution records. A comment on a deleted block can only be deleted after restoring the block; delete the block again afterwards.

## Review queue

- Four internal Documentation Database columns track the page review: `Review #` (position in the queue, most impact and most problems first), `Review reason`, `Reviewed on` and `Reviewed by`. Blume publishes only Name, Description, Status, Order, Slug and Nav path, so these never reach the site; keep it that way (don't map them in `blume.config.ts` or `lib/`).
- Work the queue by sorting on `Review #` and taking the lowest page with no `Reviewed on`. When the review starts, set `Reviewed by` to the reviewer. Only when the review is done, set `Reviewed on` and set the Flag to match the outcome, and add a page comment summarizing what changed and what is still open.
- Whenever asked to review or copy-edit a page, check every link on it, in Notion and on the rendered site: docs links must load (and not point to a Draft from a Published page), external links must reach a live page, and external links must open in a new tab (`markdown.externalLinks` in `blume.config.ts`).
- Every review response gives two links to the page: the served page (`http://127.0.0.1:4321/docs/<slug>` in `blume dev`) and the Notion page.
- A page moved to Quarantine during review leaves the queue: clear its `Review #`.
- Ranking, used for new pages too: pages that are more broken, more relevant and have more inbound links come first. Priority is broken × relevance × inbound links:
  - Broken: the Flag (Red 4, Review 2, Green 0.5) plus each open item, checked against the current page text: errors readers hit (failing or outdated commands, code that does not compile, wrong results, conflicts between pages, missing content) 3, questions for engineering or product 2, the user's decisions 1.5, gaps 1, polish 0.3. Open items add at most 15. Notes written before a page's latest "Resolved" comment don't count. A Draft page that live pages link to counts as Published, with one error per linking page, since those links 404.
  - Relevance, by the product folder of the Nav path: Get started 1.0, Platform 0.9, Playground 0.8, Enterprise Builds 0.6, the legacy Decision Control section 0.15. Drafts count half, section index pages ×1.2.
  - Inbound links: 1 + log2(1 + live pages linking to it + a quarter of the Draft pages linking to it).
  - Reviewed pages go to the end of the queue.

## Full site review

A full review checks every page reachable from `http://127.0.0.1:4321/docs` (no trailing slash: `/docs/` 404s in `blume dev`). The procedure, the reviewer rules and the result format are in [REVIEW.md](REVIEW.md): read it before starting and follow its pipeline instead of rebuilding it.

- Before the first page, read the company site (https://aletyx.ai/) and compare it with [MESSAGING.md](MESSAGING.md). If the site changed, update MESSAGING.md first. `scripts/review-site.py` prints what changed since the last copy.
- For every page, check:
  - Links: all up and valid (the link rules under Review queue).
  - Messaging: the text matches the current messaging, tone and value proposition.
  - Screenshots: each one shows the current product. Compare with, and retake from, `dc-saas-stage.aletyx.services/#/` for the Platform and https://playground.aletyx.ai/ for the Playground. The staging address is for capture only: never write it in a page.
  - Text: correct, relevant and well written: clear, objective and up to date, as REVIEW.md defines it ("The standard: ready to publish").
- Fix what can be fixed. For what can't, set the page's Flag in Notion, comment the reasons, and move the page to Quarantine if it is outdated.
- The mechanical work is scripted. Each script explains itself with `--help` and writes only to `.blume/review/` (git-ignored):
  - `scripts/review-site.py`: today's copy of the company site, and what changed since the last one.
  - `scripts/review-inventory.py`: every page with its Notion properties and content counts.
  - `scripts/review-links.py`: every link, image and link rule on every page, against the dev server.
  - `scripts/review-notion.py`: `dump` the pages as Notion Markdown; `check`, `compose` and `apply` change sets (edits, images, properties, comments) through the Notion API with `NOTION_TOKEN`, so bulk edits need no connector session.
  - `scripts/review-lint.py`: the places a machine can point at on every page (filler, praise, figures with no source, wording that ages, heading and render problems), and the totals before and after a review.
  - `scripts/review-brief.py`: one brief per page, the similar pages, and the arguments for the saved workflow `.claude/workflows/site-review.js` (a reviewer and a second reviewer per batch, then a browser pass).
  - `scripts/review-queue.py`: ranks the pages by the formula under "Review queue" and writes `Review #` and `Review reason`.

## Quarantine (outdated pages)

- Outdated pages move to the hidden Quarantine section instead of being trashed: set Section to `Quarantine`, Status to `Draft`, Flag to `⚑ Red`, and change the Slug to `quarantine/<old-slug>` and the Nav path to `quarantine/<old-nav-path>`. Keep the Order.
- Quarantined pages are served only in `blume dev`, at `/docs/quarantine` (the section index) and `/docs/quarantine/<old-slug>`. The section is not in the menu: its tab exists only in `blume dev`, to keep these pages out of the main sidebar, and the tab bar is hidden (`theme.css`), so open it by URL. Every other build (production, and `--preview` builds that keep Drafts) drops them at the source (`lib/dev-only-sections.ts`), so no Published page may link to a quarantined page.
- Add a top callout saying why the page was quarantined, what would bring it back, and who decides. Record the move as a page comment and as a dated Changelog entry on the migration tracker.
- If the page was Published, ship a 301 in `blume.config.ts` (`redirects`) from its old slug to the page that replaces it, or to its section index when nothing does.
- A quarantined page leaves by being rewritten (give it back its Slug and its Nav path, with a redirect from the quarantine slug, and remove the 301 that was shipped from its old address) or by being trashed after the user decides, with the decision recorded as a page comment first.

## Legacy Decision Control

- The old Decision Control, Decision Control Tower and Sidecar docs are the sidebar group "Decision Control": Nav path folder `40-decision-control/`, Section `Decision Control`. They are served at the addresses they had on the Mintlify site (`/docs/decision-control/...`, `/docs/decision-control-tower/...`, and a few under `/docs/deployment`, `/docs/guides` and `/docs/faq`). They are Published, and `lib/legacy-section.ts` noindexes them and drops them from site search, by Nav path. The group is visible in the sidebar for now and will be phased out.
- Each page starts with a gray legacy-notice callout instead of 🚩 callouts; its open items stay in page comments, and its Flag stays `⚑ Red` until they are resolved.
- The intended entry points are the end of the index page and the FAQ item `platform/05-faq/decision-control`. Ask the user before adding other links from new-platform pages into the legacy section.

## Blume rendering (Notion source)

- Tables and heading_4 blocks are dropped: use lists and heading_1 to heading_3.
- Link to another docs page with a Notion page link (paste the page's Notion link, or @-mention it): it opens the page inside Notion, and the build turns it into `/docs/<slug>` (`lib/notion-links.ts`). Link to a section with the heading's block link (in Notion, "Copy link to block" on the heading, or `https://www.notion.so/<page id>#<block id>`): it opens that page in Notion, and the build turns it into `/docs/<slug>#<anchor>`. Don't use `https://aletyx.ai/docs/...` links: inside Notion they open the old site. Relative links typed by hand break.
- Images live in Notion (upload them). An image linked from another site breaks when that site changes; the build downloads it at build time.
- Published pages must not link to Draft pages: those links 404 in production. The build warns about each one (`[notion-links]` in the log).
- Callouts render without their type; MDX typed as text shows literally.

## Doc variables

- Values that change between releases live in the [Doc Variables database](https://app.notion.com/p/aletyx/3ecabc1d8c6480d48300d9cf1cd614e6?v=3ecabc1d8c6480b3a7c0000cb22300ac). Pages write `{{ALETYX_NAME}}` and the build substitutes it (`lib/doc-variables.ts`, `NOTION_VARS_DB_ID`). An unknown `ALETYX_` key fails the build.
- When a page adds, changes, or removes a variable, update its row (Key, Value, Description, References) in the same change. Delete a row only when no page uses it.

## Writing style

- Follow [MESSAGING.md](MESSAGING.md) for what Aletyx is, its claims, product names and vocabulary. It mirrors aletyx.ai: when the site changes, update the file first, then the pages.
- No em dashes. Use commas, colons, parentheses, or separate sentences.
- Never write "deterministic". Say "predictable", or "the same inputs always produce the same result".
- Never publish staging or test addresses (e.g. `cosmos.aletyx.services`). Published product endpoints (Maven repos, container registries) are fine.

## Repo changes

- Run `scripts/links-check.sh` before committing content or nav changes.
- Every change of a page's address (its Slug) ships with a 301 redirect in `blume.config.ts` (`redirects`). If an existing redirect points at the old slug, point it at the new one: no chains. A redirect whose `from` is the address of a live page must go: the page wins.
- After changing redirects or slugs, run `scripts/launch-check.py` on a production build: every address of the old Mintlify site, and every address the Blume site has served (`scripts/launch-urls.txt`), must still reach a page.
- A redirect with `status: 302` is waiting for a Draft page (its path is in the line's comment). When that page is published, point the line at it and remove `status`.
- Tickets live in `aletyx/aletyx-content-issues` (`gh issue <cmd> --repo aletyx/aletyx-content-issues`), never this repo. Rank by priority label, business relevance, then nav order. After picking a ticket, stop and wait for instructions. Comment on it summarizing the change before pushing.
- After submitting a PR, wait for Greptile's review and fix each reasonable comment on the PR branch.

## Migrating pages

- Pre-migration originals render at https://aletyx-docs-preview.aletyx.workers.dev; use it for fidelity checks.
- Keep every admonition as a Notion callout, with any custom title as a bold first line and the full body.

## Reviewing blog posts (`blog/`)

Add or verify: a TL;DR up top, a short FAQ at the end, answer-first phrasing, at least one concrete example, and E-E-A-T signals.
