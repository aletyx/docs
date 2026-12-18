#!/usr/bin/env python3
"""review-report.py: write the report of a full site review, from what the review left on disk.

The last step of a review (REVIEW.md, "Wrap up"): one Markdown file that says
what the review changed and what each page still needs, with the served and the
Notion link of every page, so nobody has to rebuild that list by hand.

  - flags before and after, edits, screenshots replaced;
  - the lint totals before and after, when lint-before.json was kept;
  - what is still open, grouped by who has to act: the user's decisions, errors
    readers hit, questions for engineering, questions for product, then gaps
    and polish;
  - quarantine and merge recommendations;
  - one row per page: status, flag before and after, edits, open items, links.

Reads:  .blume/review/outcome.json (scripts/review-notion.py compose),
        .blume/review/results/<slug>.final.json (the open items),
        .blume/review/inventory.json, and lint.json / lint-before.json if present.
Writes: .blume/review/report.md (or --out FILE). It reads only.

Usage: scripts/review-report.py [--out FILE] [--title TEXT]
"""

import json
import os
import sys
import time
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REVIEW = os.path.join(ROOT, ".blume", "review")
KINDS = [
    ("decision", "Your decisions"),
    ("error", "Errors readers hit"),
    ("engineering", "Questions for engineering"),
    ("product", "Questions for product"),
    ("gap", "Gaps"),
    ("polish", "Polish"),
]


def load(name, default=None):
    path = os.path.join(REVIEW, name)
    return json.load(open(path, encoding="utf-8")) if os.path.exists(path) else default


def main():
    args = sys.argv[1:]
    if "-h" in args or "--help" in args:
        print(__doc__)
        return 0
    opt = lambda name, default: args[args.index(name) + 1] if name in args else default
    out = opt("--out", os.path.join(REVIEW, "report.md"))
    outcome = load("outcome.json")
    inventory = load("inventory.json")
    if outcome is None or inventory is None:
        sys.exit("error: .blume/review/outcome.json or inventory.json is missing (run compose and the inventory first)")
    pages = {r["slug"]: r for r in inventory}
    rows = [r for r in outcome if r["slug"] in pages]
    link = lambda slug: f"[site]({pages[slug]['served_url']}) · [Notion]({pages[slug]['notion_url']})"
    name = lambda slug: f"**{pages[slug]['title']}** (`{slug}`, {pages[slug]['status']})"
    lines = [f"# {opt('--title', 'Docs review')}, {time.strftime('%Y-%m-%d')}", ""]
    w = lines.append

    before, after = Counter(r["was"] for r in rows), Counter(r["now"] for r in rows)
    live = [r for r in rows if r["status"] == "Published"]
    w(f"- **Pages reviewed:** {len(rows)} ({len(live)} Published, {len(rows) - len(live)} Draft).")
    w("- **Flags, before to after:** " + ", ".join(f"{f.replace('⚑ ', '')} {before.get(f, 0)} to {after.get(f, 0)}" for f in ("⚑ Green", "⚑ Review", "⚑ Red")) + ".")
    w("- **Published pages:** " + ", ".join(f"{f.replace('⚑ ', '')} {sum(1 for r in live if r['now'] == f)}" for f in ("⚑ Green", "⚑ Review", "⚑ Red")) + ".")
    w(f"- **Changes:** {sum(r['edits'] for r in rows)} edits on {sum(1 for r in rows if r['edits'])} pages, {sum(r.get('images_replaced', 0) for r in rows)} screenshots replaced, {sum(r.get('alt_texts', 0) for r in rows)} alt texts set.")
    w("- **Still open:** " + ", ".join(f"{sum(r['open'].get(k, 0) for r in rows)} {label.lower()}" for k, label in KINDS) + ".")
    lint_now, lint_before = load("lint.json"), load("lint-before.json")
    if lint_now and lint_before:
        w("")
        w("## Lint, before and after")
        w("")
        w("Hits are prompts, not errors: what is left was judged right in context, or is listed as an open item.")
        w("")
        w("| Check | Before | After |")
        w("| --- | ---: | ---: |")
        for check in sorted(set(lint_before["totals"]) | set(lint_now["totals"]), key=lambda c: -lint_before["totals"].get(c, 0)):
            w(f"| {check} | {lint_before['totals'].get(check, 0)} | {lint_now['totals'].get(check, 0)} |")
        for key in ("average_sentence_words", "sentences_over_30_words_percent", "passive_sentences_percent"):
            w(f"| {key.replace('_', ' ')} | {lint_before['summary'].get(key)} | {lint_now['summary'].get(key)} |")

    items = {}
    for r in rows:
        path = os.path.join(REVIEW, "results", r["slug"].replace("/", "__") + ".final.json")
        if os.path.exists(path):
            data = json.load(open(path, encoding="utf-8"))
            data = data[0] if isinstance(data, list) else data
            items[r["slug"]] = data.get("open_items") or []
    order = {r["slug"]: (pages[r["slug"]].get("review_no") or 9999) for r in rows}
    for kind, label in KINDS:
        having = [s for s in items if any(i["kind"] == kind for i in items[s])]
        if not having:
            continue
        w("")
        w(f"## {label} ({sum(1 for s in having for i in items[s] if i['kind'] == kind)} on {len(having)} pages)")
        for slug in sorted(having, key=lambda s: (pages[s]["status"] != "Published", order[s], s)):
            w("")
            w(f"{name(slug)} · {link(slug)}")
            for item in items[slug]:
                if item["kind"] == kind:
                    w(f"- {' '.join(str(item['text']).split())}")

    for key, label in (("quarantine", "Recommended for Quarantine"), ("merge", "Merge candidates (you choose which page to keep)")):
        picked = [r for r in rows if r.get("recommend") == key]
        if picked:
            w("")
            w(f"## {label}")
            w("")
            for r in picked:
                other = f" with `{r['merge_with']}`" if r.get("merge_with") else ""
                w(f"- {name(r['slug'])}{other}: {' '.join(str(r.get('reason', '')).split())} {link(r['slug'])}")

    w("")
    w("## Every page")
    w("")
    w("| # | Page | Status | Flag | Edits | Open | Links |")
    w("| ---: | --- | --- | --- | ---: | --- | --- |")
    for r in sorted(rows, key=lambda r: (order[r["slug"]], r["slug"])):
        slug = r["slug"]
        flag = r["now"].replace("⚑ ", "") + ("" if r["was"] == r["now"] else f" (was {r['was'].replace('⚑ ', '')})")
        open_text = ", ".join(f"{n} {k}" for k, n in r["open"].items() if n) or "none"
        number = pages[slug].get("review_no") or ""
        w(f"| {number} | {pages[slug]['title']}<br>`{slug}` | {r['status']} | {flag} | {r['edits']} | {open_text} | {link(slug)} |")
    with open(out, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(f"report -> {os.path.relpath(out, ROOT)} ({len(rows)} pages, {len(lines)} lines)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
