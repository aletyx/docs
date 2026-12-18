# Full site review

How to review every docs page in one pass: the standard a page is held to, what is checked, who may change what, and the scripts that do the mechanical work. [CLAUDE.md](CLAUDE.md) holds the standing rules (flags, quarantine, writing style); this file is the procedure. Read it only when running or taking part in a review.

## Pipeline

Run from the repo root, with `blume dev` up (`scripts/dev.sh`; `scripts/restart-dev.sh` first if Notion changed since it started). Everything the scripts write goes to `.blume/review/`, which git ignores. Each script explains itself with `--help`.

1. **Messaging.** `scripts/review-site.py` saves today's copy of the company site (home, Platform, AI Assistant, pricing, the Enterprise Build pages and the rest of the list in the script) under `.blume/review/site/` and prints what changed since the last copy. If anything changed, read `.blume/review/site/changes.diff` and update [MESSAGING.md](MESSAGING.md) first.
2. **Inventory.** `scripts/review-inventory.py`: every page with its Notion properties and content counts.
3. **Links.** `scripts/review-links.py`: crawls the dev server from `/docs`, checks every link, image and link rule on every page. About 40 seconds.
4. **Notion dump.** `scripts/review-notion.py dump`: each page as Notion Markdown, with its comments and image blocks. About 5 minutes.
5. **Lint.** `scripts/review-lint.py`: the places a machine can point at on every page (filler, praise, benefit figures with no source, wording that ages, retired names, heading and code block problems, what renders wrong). Copy `lint.json` to `lint-before.json`, to measure the review afterwards.
6. **Briefs.** Move the last review's `results/` to `results-<its date>/` so each brief can point at the page's last result, then `scripts/review-brief.py --similar 30`: one brief per page under `.blume/review/brief/`, the similar pairs, and `worklist.json`.
7. **Review.** The saved workflow `.claude/workflows/site-review.js`, with `.blume/review/workflow-args.json` as its `args`:
   - a survey first: one browser reviewer per product maps the live UI into `.blume/review/facts/<product>-live-ui.md`, with reference captures, so every later reviewer can check a page against the product without opening it. When the facts files exist, the survey only confirms that they still hold (`"survey": "check"`);
   - then, for each batch of pages (`.blume/review/batches/`), a reviewer who writes each page's result, and a second reviewer who tries to refute it and reads the page as it will be;
   - a browser pass for the pages that still need the live product, up to `browser_cap` pages a run.
   A full run is about 70 batches, two reviewers each. Every page is read by the session model; `scripts/review-brief.py --economy` gives Enterprise Builds and legacy pages to a cheaper one when the review has to fit a spend limit. The run is resumable: `scripts/review-brief.py --resume` plans only what is left (pages with no result, and pages whose result has no second reviewer yet), so run it and the workflow again to continue. Pilot a new setup on one small batch first.
8. **Compose and apply.** `scripts/review-notion.py compose --verified-only`, then `apply --dry-run .blume/review/changes/*.json`, then `apply` for real. Then dump the applied pages again and run `verify` on their change sets: every edit must be in the page as Notion stores it. A long review is applied in rounds, one tier at a time or after each interrupted run: add `--pending` to `compose`, and move each round's change sets to `.blume/review/changes-applied/` once they are applied.
9. **Wrap up.** See the last section.

Steps 1 to 6 read only. Nothing changes in Notion before step 8.

## The standard: ready to publish

A page is ready when a reader who has never seen it can use it without tripping. Every review holds each page to this, sentence by sentence.

1. **It says what it is for.** The Description and the first two sentences tell the reader what the page covers and what they will be able to do. No warm-up.
2. **It is clear.** One idea per sentence. Plain words, active voice, present tense, second person. The same thing has the same name every time, and that name is the one in MESSAGING.md or on the product screen. Steps are numbered, one action each, in the order the reader does them, with the result the reader should see. A term is explained where it first appears.
3. **It is objective.** It says what the product does and how to use it. No praise ("powerful", "seamless", "robust"), no superlatives, no slogans in instructions, no exclamation marks, no rhetorical questions outside FAQ titles. A benefit is a fact the reader can check, or it is not there. A figure (a percentage, a multiplier, a time saved) has its source on the page, on aletyx.ai or upstream, or the sentence makes its point without the number. No claim is stronger than the company site's. A comparison with another product says only what the site says.
4. **It is up to date.** Product names, screens, labels and steps match the product today (the facts files). Versions come from doc variables. Nothing sends the reader to a feature, a page or an offer that is gone or not available now (MESSAGING.md lists what is not shipped and not available). Words that age ("currently", "recently", "new", "coming soon", a past year) are true today and will stay true, or go.
5. **It is whole.** No TODO, no placeholder, no note to the author, no empty section, nothing the site drops (a table, a level-4 heading), nothing that shows as raw Markdown or MDX. Every image has alt text and every code block a language.
6. **Its links work and say where they go.** Every link loads, its text names the target ("the Quickstart", not "here"), and a Published page does not link to a Draft.
7. **It follows the rules** in CLAUDE.md ("Writing style") and MESSAGING.md.

`scripts/review-lint.py` finds the places a machine can point at, and the brief lists them per page. They are prompts: fix each one, or decide it is right in context.

## What a reviewer checks

Read the brief (`.blume/review/brief/<slug>.md`), then the page (`.blume/review/notion/<slug>.md`), then MESSAGING.md. Check four things, each against the standard above:

1. **Links.** The brief lists what the link check found. Fix what it reports, and judge the redirects and written URLs it notes. A link that answers can still be wrong: check that the target is what the link text promises.
2. **Messaging.** The page says what the company site says, in its words and tone (MESSAGING.md). Product names are current. No claim is stronger than the site's. Docs teach: no slogans in how-to steps.
3. **Screenshots.** Say what each image shows and whether it is a product screenshot, and of which product (the last review's result already says, when the brief names one: look again only at what it left open). Compare a screenshot of the Platform or Playground with the facts file for that product (`.blume/review/facts/platform-live-ui.md`, `playground-live-ui.md`) and its reference captures, and say whether it is current. The browser pass retakes the ones that are not.
4. **Text.** Correct, relevant, clear, objective. Commands run, code compiles, steps are in order, versions match the doc variables, the page does not contradict the pages the brief lists as similar. Nothing is silently missing on the site.

Also go through the page's open comments (the brief quotes them, the newest review comment last). For each open item: is it still true of the page as it is now? Close it with an edit when the rules below allow one. Otherwise carry it into `open_items`, rewritten so its owner can act without opening the page. List comments that are fully resolved under `resolved_comments`.

Sources of truth, in order:

- The live product, for anything about the Platform or Playground UI. The facts files under `.blume/review/facts/` record it as seen during this review: where one settles a label, a menu path or a step, correct the page with a `ui` edit.
- The company site, for what Aletyx is and offers. Today's copy of its main pages is in `.blume/review/site/*.txt`.
- For Drools, Kogito, jBPM and KIE Server: the upstream docs in `docs-backup/kie-docs/`, and the public Apache KIE sources. Migrated pages have had invented configuration properties and APIs before: when a property or class name looks unfamiliar, search for it before trusting it.
- The pre-migration originals in `archive/mintlify/` show what a migrated page said before.

## What a reviewer may change

Edit like a careful editor of someone else's page: change what keeps the page from the standard, and keep the author's meaning and structure.

- **Do** fix:
  - broken or outdated link targets, and link text that does not name its target;
  - anything against the standard, one sentence at a time: filler, a wordy or passive phrase where the plain form is shorter, a sentence that makes the reader guess, a term used two ways, a heading that does not say what its section holds, a Description that misdescribes the page;
  - praise, slogans, superlatives and exclamation marks: say what the thing does, or cut the phrase;
  - a benefit figure with no source: rewrite the sentence without the number and keep the point ("shortens review" for "shortens review by 60%"). Say in `why` that an unsourced figure went, so product can restore it with its source;
  - words MESSAGING.md says to replace, where the meaning stays the same;
  - typos and grammar;
  - a factual error you can prove from a source of truth (name the source in `why`);
  - an open item from an earlier review that an edit within these rules closes.
- **Do not**: restructure a page or rewrite a whole section (raise it); change code or commands you cannot verify; delete content because it looks old (raise it instead); add a claim, a feature, a number or a step that no source of truth gives you; add links into the legacy Decision Control section; change a slug, a title that is fine, a Status or a Section; touch a `{{ALETYX_*}}` token (a wrong value is fixed in the Doc Variables database: raise it); touch an image URL; add a 🚩 callout to a Published page.
- Keep each edit inside one block and as small as the fix. Several small edits beat one large one: each is checked on its own.
- **The 🚩 callout** at the top of a Red Draft page is rebuilt from your open items when the results are composed. Leave it as it is, and do not write one.
- **Legacy Decision Control pages** (Nav path `40-decision-control/`) document earlier Decision Control releases. Their product names and screenshots are right for those releases: leave them, and do not check their product content against the current product. They are Published, so they are held to the standard for clarity, objectivity, links and the rules, and they keep the gray legacy notice at the top. Their open items stay in comments.
- **Quarantined pages**: check that the top callout says why the page is there, what would bring it back and who decides, and that its links work. Nothing else.

What you cannot fix becomes an open item, with one of these kinds:

- `error`: readers hit it. A failing or outdated command, code that does not compile, a wrong result, a conflict with another page, missing content.
- `engineering` or `product`: a question only they can answer. Write the question.
- `decision`: the user must choose (a merge, a removal, a rename).
- `gap`: something the page should cover and does not.
- `polish`: would be better, but nothing is wrong.

Write an open item for its owner: what is wrong, where, and what is needed, in words that make sense without the page open. One item per question. Do not raise as `polish` what an edit within the rules above fixes: make the edit.

The flag follows from the open items: `red` while any `error`, `engineering`, `product` or `decision` item is open; `review` when only `gap` or `polish` items are; `green` when nothing is. Recommend `quarantine` when the page describes something that no longer exists, or is wrong in a way edits cannot repair, and say what would bring it back. Recommend `merge` when the page repeats another one: name it, and never merge yourself.

## Result file

The reviewer writes one JSON object per page to `.blume/review/results/<slug with / as __>.final.json`; the second reviewer and the browser pass correct that file in place. Validate before finishing: `python3 scripts/review-notion.py check <slug> <file>` must print OK. `python3 scripts/review-notion.py preview <slug> <file>` shows each edit as a before and an after, and writes the page as it will read.

```json
{
  "slug": "platform/01-build/workspace",
  "stage": "reviewed | verified",
  "summary": "What the page is for and the state it is in. One or two sentences.",
  "flag": "green | review | red",
  "recommend": "keep | quarantine | merge",
  "recommend_reason": "",
  "merge_with": "",
  "checked": {"links": "", "messaging": "", "screenshots": "", "text": ""},
  "edits": [
    {"old_str": "exact text from the .md file", "new_str": "replacement", "replace_all": false,
     "category": "link | messaging | vocabulary | style | grammar | clarity | correctness | structure | ui",
     "why": "one line a reader of the page comment will understand"}
  ],
  "props": {"Description": "only when the Description must change"},
  "open_items": [{"kind": "error", "text": "what is wrong and what is needed", "evidence": "where you saw it"}],
  "images": [{"index": 0, "kind": "platform-screenshot | playground-screenshot | other-screenshot | diagram | icon | photo",
              "shows": "what the image shows", "current": "yes | no | unknown | n/a", "note": ""}],
  "ui_claims": ["a statement about the Platform or Playground UI that the browser pass must check"],
  "resolved_comments": [{"id": "comment id from the brief", "why": "why it no longer applies"}],
  "notes": "anything worth keeping that does not belong in the page comment: how you checked, what a later run can reuse"
}
```

`summary`, `checked`, each edit's `why` and each open item's `text` go into the page comment, which people read in Notion's side panel, so the check enforces their length: summary 420 characters, each `checked` entry 200, `why` 240, open item `text` 700. Say what a reader of the page needs. Proof goes in `evidence`, method and reusable findings in `notes`. The comment lists edits that change what a page says or where a link goes one by one, and counts the wording edits by category with a few examples.

Rules for edits:

- `old_str` is copied exactly from the `.md` file, tabs included, and matches once. Keep it inside one block (one line of the file) whenever you can: an edit that spans blocks recreates them and loses their comments and section links.
- Categories: `style` (filler, wordiness, praise, tone), `grammar`, `vocabulary` (a word MESSAGING.md replaces), `clarity` (a sentence rewritten to say the same thing plainly), `messaging` (a claim brought in line with the site, an unsourced figure removed), `link`, `correctness` (a fact changed, with its source), `ui` (a label, path or step corrected from the facts file), `structure` (a heading, a list, a block moved or split).
- In the `.md` file a docs link is a Notion page URL and a version is a `{{ALETYX_*}}` token. Keep both forms. To link to another docs page, use the `notion_url` in its `.blume/review/notion/<slug>.json`. To link to a section, add `#` and the heading's `block_id` from the `headings` list in the same file.
- Notion turns anything shaped like a host name into a link when it reads Markdown (`registry.example.com`, even `7.74.1.Final`). Write such names as code.
- A callout is `<callout icon="..." color="...">`, a tab-indented body, then `</callout>`. Other Notion Markdown follows the same pattern as the file.
- A code block's language is the word after the opening fence. To name it, replace the opening fence line together with the first line of the code, so the edit matches once.
- An image's alt text is its caption in Notion: set it through `images` (`{"index": 0, "caption": "..."}` with no `file`), not through an edit.
- `checked` says, for each of the four checks, the outcome in one short sentence ("12 links, all load; contact link updated").
- In `images`, `current` is `n/a` for anything that is not a Platform or Playground screenshot.

## Second reviewer

Every result gets a second reviewer before anything is applied. It does not start the review over. It does two things.

1. **It tries to refute the result.** For every edit (the `preview` command prints them as before and after): was the old text really a problem; does the new text say the same thing; is it true; does it keep the links, the tokens and the formatting; is it something a reviewer may change? An edit that changes what the page says (category `correctness`, `ui`, `structure` or `messaging`, or any sentence whose meaning shifts) survives only if the second reviewer finds the proof itself, in the page, the brief, a facts file, `docs-backup/kie-docs/` or `.blume/review/site/`. A quarantine recommendation survives only if the page's subject is gone from the product or the page is wrong beyond repair by edits; a merge recommendation only if one page largely repeats the other. It drops or corrects what fails. When in doubt about an edit, drop it and raise an open item instead.
2. **It reads the page as its first reader**, as it will be after the edits, against the standard. What still falls short and an edit can fix, it fixes, with `style`, `grammar`, `vocabulary`, `clarity` and `link` edits only: anything that changes what the page says becomes an open item. It checks every open item: real, not a duplicate, the right kind, and written so its owner can act.

Then it sets the flag from what is left, sets `"stage": "verified"` and writes the result back. Only verified results are composed (`compose --verified-only`).

## Browser pass (Platform and Playground)

For pages that describe the Platform or Playground UI, or show their screenshots. One reviewer per product at a time, each in its own tab of the same Chrome window.

- Platform: `dc-saas-stage.aletyx.services/#/` (it redirects). Playground: https://playground.aletyx.ai/. The staging address is for looking and capturing only: never write it in a page, a comment or an alt text, and never capture a screen that shows it.
- **Read only on the Platform.** Open, navigate, expand, hover, type in a field without submitting. Do not create, save, publish, run, complete, delete or change anything there, and do not enter credentials or API keys anywhere. If checking a step would need one of those, say the step was not checked.
- In the Playground, files live in the browser only. Creating a file from a sample is fine; reuse the ones earlier reviewers created (the facts file lists them) before creating more. Do not open, change or delete files that were there before the review, and delete nothing.
- Read the product's facts file first, and add to it what you learn, so the next reviewer does not look again.
- Check each `ui_claims` entry and each step of the page against the live screen. Correct labels, menu paths and step order with `ui` edits. If the page describes something that is gone, raise it.
- Compare each product screenshot with the live screen. Same layout, labels and controls: `current: yes`. Otherwise retake it: bring the product to the same state, capture it (`computer` screenshot or zoom with `save_to_disk: true`), copy the file to `.blume/review/screenshots/<slug with / as __>/image-<index>.jpg`, look at the saved file, and set `file` and `caption` (the alt text: what the image shows, one sentence) on that image. If you cannot reach the state, set `current: no` and raise an open item saying what blocks it.
- Do not resize the window. If a capture shows the wrong tab or a half-drawn page, take it again.
- A reviewer may replace an outdated screenshot with one of the survey's reference captures when it shows the same screen in the state the page needs. The browser pass retakes the rest.
- The browser pass updates the page's final result: its own edits and image files added, the open items it resolved removed, the flag set from what is left.

## Wrap up

After `apply`:

1. `scripts/restart-dev.sh`, then `scripts/review-inventory.py`, `scripts/review-links.py`, `scripts/review-notion.py dump` and `scripts/review-lint.py --compare .blume/review/lint-before.json` again. Fix anything the edits broke: a link, a render hit the lint did not show before. Look at a sample of changed pages in the browser: callouts, lists, code blocks, images and links must render.
2. Delete the issue comments the review resolved (listed per page in `outcome.json`), once the fix shows on the rendered site and the user has agreed to the deletion. Keep dated resolution records, review comments included.
3. Doc variables: `scripts/review-notion.py vars --apply` sets the References of each row from the pages that use it (CLAUDE.md, "Doc variables").
4. Quarantine: follow CLAUDE.md for each page (Section, Status, Flag, Slug, Nav path, top callout, comment, a 301 for a Published page, clear `Review #`), after checking that no Published page still links to it. `scripts/review-notion.py quarantine` and `unlink` do the Notion part.
5. Review queue: `scripts/review-queue.py --apply` ranks the pages again from the new flags and open items (CLAUDE.md, "Review queue") and writes `Review #` and `Review reason`.
6. Migration tracker: `scripts/review-notion.py changelog "..."` adds one dated Changelog entry for the review (pages reviewed, flags before and after, pages quarantined); update the completion line.
7. Similarity: list the pairs above 0.45 from `similarity.json` (the scale runs low: 0.45 is already a page that largely repeats another) and the `merge` recommendations. Propose them. The user chooses.
8. Report: flags before and after, the lint totals before and after, what changed, what is open and for whom, and the served and Notion links for every page that needs the user.
