#!/usr/bin/env python3
"""review-brief.py: write one review brief per docs page, from what the other review scripts collected.

A brief is everything a reviewer needs to know about a page before reading it:
its Notion properties and open comments, the link-check results, the pages that
link to it, its images (with the local file to look at), the writing rules it
breaks, the doc variables it uses, and the pages it most resembles. A reviewer
then reads the brief, the page, and nothing else to get started.

Reads (run these first, in this order):
  scripts/review-inventory.py  -> .blume/review/inventory.json
  scripts/review-links.py      -> .blume/review/links.json
  scripts/review-notion.py dump -> .blume/review/notion/<slug>.md and .json
  scripts/review-lint.py       -> .blume/review/lint.json (optional: the brief then lists its hits)
It also points each brief at the page's result from the last review, when one was
kept as .blume/review/results-<date>/ (move `results/` there before a new review).

Writes:
  .blume/review/brief/<slug>.md      one brief per page
  .blume/review/similarity.json      every pair of pages above the similarity floor
  .blume/review/worklist.json        the pages in review order, with the facts a planner needs
  .blume/review/workflow-args.json   the `args` for the saved workflow .claude/workflows/site-review.js:
                                     the batches in priority order, each with its tier, model and effort
  .blume/review/batches/<key>.md     the pages of each batch, with their files and check commands

Usage: scripts/review-brief.py [--similar N] [--resume] [--economy] [--model NAME] [--context TEXT]
  --similar N  also print the N most similar pairs of pages (merge candidates)
  --resume     plan only what is left, to continue an interrupted review: a page with no
               result (.blume/review/results/<slug>.final.json) is reviewed, a page whose
               result has no "stage": "verified" only gets its second reviewer, and a
               verified page is left out
  --economy    give Enterprise Builds and legacy pages to a cheaper model (see TIERS),
               for a review that has to fit a spend limit
  --model NAME give every reviewer and second reviewer this model (sonnet, opus, haiku) instead of
               the session model. Use it when the session model's spend limit cannot carry a
               full review: on 2026-12-03 a full run on the session model used up a weekly limit.
  --context T  text the workflow puts into every prompt: what this review is for and what
               changed since the last one. Kept from the last plan when not given.

Similarity is the cosine of TF-IDF vectors over each page's prose (words and
word pairs, code blocks left out). The scale runs low because word pairs rarely
repeat: 1.0 is the same text, above 0.45 one page largely repeats the other,
0.25 to 0.45 they cover the same topic and may contradict each other.
"""

import json
import math
import os
import re
import sys
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REVIEW = os.path.join(ROOT, ".blume", "review")
CONTENT = os.path.join(ROOT, ".blume", "content", "notion")
ASSETS = os.path.join(ROOT, ".blume", "public")
SIMILARITY_FLOOR = 0.15

# MESSAGING.md "Words to use": the right-hand column, as patterns to count. A hit is a prompt to
# look, not a verdict: several are right in context (DMN "decision", "process" for BPMN, a migration guide).
AVOID = [
    (r"\bdecision (logic|intelligence)\b", "rules, business rules"),
    (r"\bbusiness automation\b", "rules, workflows"),
    (r"\bGen ?AI\b|\bgenerative AI\b", "AI agents (when the actor is an agent)"),
    (r"\bbots?\b", "AI agents"),
    (r"\bLLMs?\b|\blarge language models?\b", "AI agents, unless the page is about the model"),
    (r"\benforc\w+\b|\bconstrain\w*\b|\bguardrails?\b", "follow, run, execute the published rules"),
    (r"\bgovern(s|ed|ing)?\b", "review, test, approve, publish (governance = who changes and releases rules)"),
    (r"\baudit (trail|log)s?\b", "audit record"),
    (r"\b(accountable|explainable|trustworthy|responsible) AI\b", "accountability; your auditor can check why"),
    (r"\bdeterministic\w*\b", "predictable; same inputs, same outputs"),
    (r"\bprocess automation\b|\borchestrat\w+\b", "workflows; Flow for the Platform feature"),
    (r"\bPDFs and spreadsheets\b", "documents and spreadsheets"),
    (r"\bmigrat\w+\b", "drop-in upgrade, no rewrite"),
    (r"\bstakeholders?\b|\bthe business\b|\busers?\b", "your team, your rules, your auditor"),
    (r"\bhuman[- ]in[- ]the[- ]loop\b", "a person, human approval, human task"),
    (r"\bDecision Control( Tower)?\b", "Aletyx Platform (outside the legacy Decision Control section)"),
    (r"\bAletyx (build|Enterprise Build) of jBPM\b", "there is no Aletyx build of jBPM"),
    (r"\benterprises worldwide\b|\bworld[- ]class\b|\bcutting[- ]edge\b|\bseamless\w*\b|\bpowerful\b|\brobust\b|\bleverag\w+\b|\bunlock\w*\b|\brevolution\w+\b|\bgame[- ]chang\w+\b", "hype word: the site voice has none"),
    (r"!(?!\[)(?=\s|$)", "exclamation mark"),
]


def read(path):
    return open(path, encoding="utf-8").read()


def path_of(slug):
    return re.sub(r"(^|/)index$", "", slug)


def prose_of(mdx):
    body = mdx.split("\n---\n", 1)[1] if mdx.startswith("---\n") and "\n---\n" in mdx else mdx
    parts = re.split(r"^(?:```|~~~).*$", body, flags=re.M)
    return "\n".join(parts[0::2])


def tokens(text):
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"<[^>]+>", " ", text)
    words = re.findall(r"[a-z][a-z0-9'-]{2,}", text.lower())
    return words + [a + " " + b for a, b in zip(words, words[1:])]


def similarity(pages):
    """TF-IDF cosine between every pair of pages. pages: slug -> prose."""
    counts = {slug: Counter(tokens(text)) for slug, text in pages.items()}
    df = Counter()
    for c in counts.values():
        df.update(c.keys())
    n = len(pages)
    vectors = {}
    for slug, c in counts.items():
        vec = {t: (1 + math.log(f)) * math.log((1 + n) / (1 + df[t])) for t, f in c.items() if df[t] < n * 0.6}
        norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
        vectors[slug] = {t: v / norm for t, v in vec.items()}
    index = defaultdict(list)
    for slug, vec in vectors.items():
        for t, v in vec.items():
            index[t].append((slug, v))
    scores = defaultdict(float)
    for postings in index.values():
        for i, (a, va) in enumerate(postings):
            for b, vb in postings[i + 1 :]:
                scores[(a, b) if a < b else (b, a)] += va * vb
    return {pair: round(s, 3) for pair, s in scores.items() if s >= SIMILARITY_FLOOR}


# How each kind of page is reviewed: which model reads it, how hard, and how many pages share a reviewer.
# By default every page is read by the session model ("" inherits it). With --economy, Enterprise Builds
# text and the legacy pages go to a cheaper model, to fit a spend limit.
TIERS = {
    "ui": {"model": "", "effort": "high", "max_pages": 4, "max_words": 3000},
    "eb": {"model": "", "effort": "high", "max_pages": 5, "max_words": 5000},
    "legacy": {"model": "", "effort": "medium", "max_pages": 7, "max_words": 7000},
}
ECONOMY = {"ui": {"effort": "medium"}, "eb": {"model": "sonnet", "max_pages": 6, "max_words": 5500}, "legacy": {"model": "sonnet", "max_pages": 8, "max_words": 9000}}
HIGH_EFFORT = ("", "20-playground/04-tutorials")  # sections whose batches get high effort even with --economy
LINT_SHOWN = 14  # hits listed per check in a brief; the rest are counted


def nav_of(row):
    """The page's Nav path (its place in the sidebar). Addresses carry no product, so sections are read off this."""
    return row.get("nav") or row["slug"]


def tier_of(nav):
    if nav.startswith(("40-decision-control/", "quarantine/")):
        return "legacy"
    return "eb" if nav.startswith("30-enterprise-builds/") else "ui"


def flat(slug):
    return slug.replace("/", "__")


def result_stage(slug):
    """none (no result yet), reviewed (a result, not confirmed by a second reviewer) or verified."""
    path = os.path.join(REVIEW, "results", flat(slug) + ".final.json")
    if not os.path.exists(path):
        return "none"
    try:
        data = json.load(open(path, encoding="utf-8"))
    except ValueError:
        return "none"
    data = data[0] if isinstance(data, list) and data else data
    return "verified" if isinstance(data, dict) and data.get("stage") == "verified" else "reviewed"


def last_result(slug):
    """The page's result in the most recent kept review (.blume/review/results-<date>/), or None."""
    kept = sorted((d for d in os.listdir(REVIEW) if d.startswith("results-") and d[8:9].isdigit()), reverse=True)
    for d in kept:
        path = os.path.join(REVIEW, d, flat(slug) + ".final.json")
        if os.path.exists(path):
            return os.path.relpath(path, ROOT), d[len("results-") :]
    return None


def workflow_args(worklist, resume, tiers):
    """Batches for .claude/workflows/site-review.js, in priority order, and one page list per batch on disk."""
    folders = defaultdict(lambda: defaultdict(list))
    skipped = 0
    for position, row in enumerate(worklist):
        row["stage"] = result_stage(row["slug"]) if resume else "none"
        if row["stage"] == "verified":
            skipped += 1
            continue
        # Pages of one section share reviewers (10-platform/05-faq, 30-enterprise-builds/05-kie-server,
        # 40-decision-control), so siblings are read together.
        tier = tier_of(nav_of(row))
        parts = nav_of(row).split("/")
        section = parts[0] if tier == "legacy" else "/".join(parts[:2]) if len(parts) > 2 else (parts[0] if len(parts) == 2 else "")
        folders[tier][section].append((position, row))
    batch_dir = os.path.join(REVIEW, "batches")
    os.makedirs(batch_dir, exist_ok=True)
    for name in os.listdir(batch_dir):
        os.remove(os.path.join(batch_dir, name))
    batches = []
    for tier, rule in tiers.items():
        packs = []
        for folder, rows in folders[tier].items():
            pack, words = [], 0
            for position, row in sorted(rows, key=lambda pr: pr[1]["slug"]):
                if pack and (len(pack) >= rule["max_pages"] or words + row["words"] > rule["max_words"]):
                    packs.append((folder, pack))
                    pack, words = [], 0
                pack.append((position, row))
                words += row["words"]
            if pack:
                packs.append((folder, pack))
        packs.sort(key=lambda fp: min(position for position, _ in fp[1]))  # the review queue decides the order
        for i, (folder, pack) in enumerate(packs, 1):
            key = f"{tier}-{i:02d}"
            effort = "high" if tier == "ui" and folder in HIGH_EFFORT else rule["effort"]
            lines = [f"# Batch {key}: {len(pack)} page(s) from `{folder or '(root)'}`", "", "Pages, in this order:", ""]
            for n, (_, row) in enumerate(pack, 1):
                slug, result = row["slug"], f".blume/review/results/{flat(row['slug'])}.final.json"
                state = "already reviewed in an interrupted run: it only needs its second reviewer" if row["stage"] == "reviewed" else "to review"
                lines += [
                    f"{n}. `{slug}` ({row['title']}; {row['status']}; {row['words']} words, {row['images']} images)",
                    f"   - state: {state}",
                    f"   - brief: `.blume/review/brief/{slug}.md`",
                    f"   - page: `.blume/review/notion/{slug}.md`",
                    f"   - result file: `{result}`",
                    f"   - check command: `python3 scripts/review-notion.py check {slug} {result}`",
                    f"   - preview command: `python3 scripts/review-notion.py preview {slug} {result}`",
                ]
            with open(os.path.join(batch_dir, key + ".md"), "w", encoding="utf-8") as f:
                f.write("\n".join(lines) + "\n")
            # The last field says whether any page of the batch still needs its first reviewer.
            batches.append([key, tier, rule["model"], effort, any(row["stage"] == "none" for _, row in pack)])
    cpus = os.cpu_count() or 8
    return {
        "root": ROOT,
        "date": __import__("time").strftime("%Y-%m-%d"),
        # true: map the live products from scratch. "check": the facts files exist, so only confirm they still hold.
        "survey": "check" if os.path.exists(os.path.join(REVIEW, "facts", "platform-live-ui.md")) else True,
        "limit": max(2, min(16, cpus - 2) - 2),  # the runtime's agent cap, less the two browser lanes
        "browser_cap": 12,
        "batches": batches,
    }, skipped


def main():
    args = sys.argv[1:]
    if "-h" in args or "--help" in args:
        print(__doc__)
        return 0
    show = int(args[args.index("--similar") + 1]) if "--similar" in args else 0
    for name in ("inventory.json", "links.json"):
        if not os.path.exists(os.path.join(REVIEW, name)):
            sys.exit(f"error: .blume/review/{name} is missing (see the Reads list in --help)")
    inventory = json.load(open(os.path.join(REVIEW, "inventory.json"), encoding="utf-8"))
    links = {p["slug"]: p for p in json.load(open(os.path.join(REVIEW, "links.json"), encoding="utf-8"))["pages"]}
    by_path = {path_of(r["slug"]): r for r in inventory}
    variables = {}
    var_path = os.path.join(ROOT, ".blume", "cache", "doc-variables.json")
    if os.path.exists(var_path):
        variables = {v["key"]: v["value"] for v in json.load(open(var_path, encoding="utf-8"))}

    inbound = defaultdict(set)
    for slug, page in links.items():
        for link in page["links"]:
            if link.get("kind") == "docs":
                target = link["href"].split("#")[0]
                target = target[len("/docs") :].strip("/") if target.startswith("/docs") else None
                if target is not None and target in by_path and by_path[target]["slug"] != slug:
                    inbound[by_path[target]["slug"]].add(slug)

    prose = {}
    for row in inventory:
        mdx = os.path.join(CONTENT, nav_of(row) + ".mdx")
        prose[row["slug"]] = prose_of(read(mdx)) if os.path.exists(mdx) else ""
    pairs = similarity({s: t for s, t in prose.items() if len(t) > 400})
    neighbours = defaultdict(list)
    for (a, b), score in pairs.items():
        neighbours[a].append((score, b))
        neighbours[b].append((score, a))
    with open(os.path.join(REVIEW, "similarity.json"), "w", encoding="utf-8") as f:
        json.dump([{"a": a, "b": b, "score": s} for (a, b), s in sorted(pairs.items(), key=lambda kv: -kv[1])], f, indent=1)

    lint_data = {}
    lint_path = os.path.join(REVIEW, "lint.json")
    if os.path.exists(lint_path):
        lint_data = json.load(open(lint_path, encoding="utf-8"))
    title = {r["slug"]: r["title"] for r in inventory}
    status = {r["slug"]: r["status"] for r in inventory}
    worklist, missing_dump = [], []
    for row in inventory:
        slug = row["slug"]
        md_path = os.path.join(REVIEW, "notion", slug + ".md")
        meta_path = os.path.join(REVIEW, "notion", slug + ".json")
        if not os.path.exists(md_path):
            missing_dump.append(slug)
            continue
        source = read(md_path)
        meta = json.load(open(meta_path, encoding="utf-8"))
        page_links = links.get(slug, {"problems": [], "notes": [], "links": []})
        out = []
        w = out.append
        w(f"# Review brief: {row['title']}\n")
        w(f"- Slug: `{slug}`")
        w(f"- Served page: {row['served_url']}")
        w(f"- Notion page: {row['notion_url']}")
        w(f"- Status: {row['status']} | Section: {row['section']} | Product: {row['product'] or '(none)'} | Flag: {row['flag']} | Order: {row['order']}")
        w(f"- Review queue: #{row['review_no']} | reason: {row['review_reason'] or '(none)'} | reviewed on: {row['reviewed_on'] or 'never'}")
        w(f"- Description (shown under the title and in search results): {row['description'] or '(empty)'}")
        w(f"- Size: {row.get('words', 0)} words, {row.get('code_blocks', 0)} code blocks, {len(meta.get('images', []))} images, last edited {row['last_edited'][:10]}")
        w(f"- Notion Markdown, the text edits are matched against: `.blume/review/notion/{slug}.md`")
        w(f"- Rendered Markdown, as the site builds it (doc variables filled in, links rewritten): `.blume/content/notion/{nav_of(row)}.mdx`")
        previous = last_result(slug)
        if previous:
            w(f"- Last review's result ({previous[1]}): `{previous[0]}`. Its `images` list says what each image shows and whether it was current, its `notes` say how things were checked, and each open item has its `evidence`. Its open items are also in the newest review comment below.")
        if meta.get("truncated"):
            w("- WARNING: Notion returned this page truncated. The .md file is incomplete; read the rendered Markdown for the rest and do not edit text you cannot see in the .md file.")

        w("\n## Open comments on the Notion page\n")
        # A review comment restates everything that was still open when it was written, so the comments
        # before the newest one are not quoted again: they cost every reviewer the same reading for nothing.
        comments = sorted(meta.get("comments") or [], key=lambda c: c["created"])
        reviews = [i for i, c in enumerate(comments) if c["text"].lstrip().startswith("Review (")]
        shown = comments[reviews[-1] :] if reviews else comments
        if len(shown) < len(comments):
            w(f"{len(comments) - len(shown)} earlier comment(s) are not quoted: the newest review carried what was still true of them into its \"Still open\" list. They are in `.blume/review/notion/{slug}.json` if a doubt needs them.\n")
        if shown:
            for c in shown:
                w(f"- comment `{c['id']}` ({c['created'][:10]}):\n\n  " + c["text"].strip().replace("\n", "\n  ") + "\n")
        else:
            w("None.")

        w("\n## Link check (run against the dev server)\n")
        w(f"{len(page_links['links'])} links checked: {sum(1 for l in page_links['links'] if l.get('kind') == 'docs')} to docs pages, {sum(1 for l in page_links['links'] if l.get('kind') == 'external')} external.")
        if page_links["problems"]:
            w("\nProblems:")
            for p in page_links["problems"]:
                w(f"- **{p['kind']}**: {p['detail']}" + (f" | link `{p['href']}`" if p["href"] else "") + (f" | text \"{p['text']}\"" if p["text"] else ""))
        else:
            w("\nNo problems: every docs link loads with its anchor, every external link answers, and the link rules hold.")
        if page_links["notes"]:
            w("\nNotes to judge in context:")
            for p in page_links["notes"]:
                w(f"- {p['kind']}: {p['detail']}" + (f" | `{p['href']}`" if p["href"] else "") + (f" | text \"{p['text']}\"" if p["text"] else ""))
        external = sorted({l["href"] for l in page_links["links"] if l.get("kind") == "external"})
        if external:
            w("\nExternal links on the page (all answered unless listed above; check that each still shows what the link text promises):")
            for href in external:
                w(f"- {href}")

        w("\n## Pages that link here\n")
        sources = sorted(inbound.get(slug, []))
        if sources:
            live = [s for s in sources if status.get(s) == "Published"]
            w(f"{len(sources)} pages ({len(live)} Published): " + ", ".join(f"`{s}`" for s in sources[:40]) + (" ..." if len(sources) > 40 else ""))
        else:
            w("No page links here from its text (it may still be in the sidebar).")

        w("\n## Images\n")
        rendered = row.get("images", [])
        notion_images = meta.get("images", [])
        if not notion_images and not rendered:
            w("None.")
        else:
            if len(rendered) != len(notion_images):
                w(f"NOTE: the site renders {len(rendered)} images and Notion has {len(notion_images)} image blocks, so the pairing below may be off.\n")
            for i in range(max(len(rendered), len(notion_images))):
                local = os.path.join(ASSETS, rendered[i].lstrip("/")) if i < len(rendered) and rendered[i].startswith("/") else ""
                img = notion_images[i] if i < len(notion_images) else {}
                size = f"{os.path.getsize(local) // 1024} KB" if local and os.path.exists(local) else "missing"
                w(f"- image {i}: file `{local or (rendered[i] if i < len(rendered) else '?')}` ({size}) | alt text: {img.get('caption') or '(none)'}")

        w("\n## Writing rules\n")
        lint = []
        body = prose[slug]
        if "—" in source:
            lint.append(f"em dash: {source.count('—')} (CLAUDE.md: none allowed)")
        for pattern, instead in AVOID:
            hits = re.findall(pattern, body, flags=re.I)
            if hits:
                found = Counter(h if isinstance(h, str) else " ".join(x for x in h if x) for h in re.findall("(" + pattern + ")", body, flags=re.I))
                sample = ", ".join(f"{(k[0] if isinstance(k, tuple) else k)!r} x{n}" for k, n in Counter(m.group(0).lower() for m in re.finditer(pattern, body, flags=re.I)).most_common(4))
                lint.append(f"{sample} -> MESSAGING.md prefers: {instead}")
        if re.search(r"^\s*#{4,}\s", source, flags=re.M):
            lint.append("heading level 4 in the Notion page: the site drops it, so that heading does not show")
        if "<table" in source:
            lint.append("table in the Notion page: the site drops it, so that content does not show")
        if re.search(r"<(CardGroup|Card|Tabs?|Steps?|Accordion|Note|Tip|Warning|Info|Frame)\b", body):
            lint.append("MDX component typed as text: it shows literally on the site")
        if lint:
            for item in lint:
                w(f"- {item}")
            w("\nCounts are prompts to look, not verdicts. Many of these words are right in context.")
        else:
            w("Nothing flagged by the word and format checks.")

        page_lint = (lint_data.get("pages") or {}).get(slug)
        if page_lint is not None:
            w("\n## Lint: places to look (scripts/review-lint.py)\n")
            groups = defaultdict(list)
            for hit in page_lint["hits"]:
                groups[hit["check"]].append(hit)
            hints = lint_data.get("hints") or {}
            if groups:
                w("Each hit is a prompt, not a verdict: fix it, or decide it is right in context. `line` is the line of the page file.\n")
                for check in sorted(groups, key=lambda c: -len(groups[c])):
                    hits = groups[check]
                    w(f"- **{check}** ({len(hits)})" + (f": {hints[check]}" if check in hints else ""))
                    for hit in hits[:LINT_SHOWN]:
                        w(f"  - " + (f"line {hit['line']}: " if hit["line"] else "") + hit["text"].replace("\n", " "))
                    if len(hits) > LINT_SHOWN:
                        w(f"  - and {len(hits) - LINT_SHOWN} more: `grep` the page for the same pattern")
            else:
                w("No hits.")
            st = page_lint.get("stats") or {}
            if st.get("sentences"):
                w(f"\nReadability: {st['sentence_words'] / st['sentences']:.0f} words per sentence on average, {st.get('long_sentences', 0)} of {st['sentences']} sentences over 30 words.")
            literal = page_lint.get("versions") or {}
            if literal:
                w("\nVersion numbers written by hand on the page (in text or code): " + ", ".join(f"`{v}` x{n}" for v, n in sorted(literal.items(), key=lambda kv: -kv[1])[:14]) + ". Compare with the doc variables below: a hand-written version that a variable covers goes stale.")

        used = sorted(set(re.findall(r"\{\{\s*(ALETYX_[A-Z0-9_]+)\s*\}\}", source.replace("\\", ""))))
        if used or (page_lint and page_lint.get("versions")):
            w("\n## Doc variables\n")
            for key in sorted(variables):
                w(f"- `{{{{{key}}}}}` = `{variables[key]}`" + (" (used on this page)" if key in used else ""))
            for key in used:
                if key not in variables:
                    w(f"- `{{{{{key}}}}}` = (unknown: the build fails)")

        near = sorted(neighbours.get(slug, []), reverse=True)[:5]
        w("\n## Most similar pages\n")
        if near:
            for score, other in near:
                w(f"- {score:.2f} `{other}` ({title.get(other, '')}; {status.get(other, '')})")
            w("\nThe scale runs low: above 0.45 one page largely repeats the other, 0.25 to 0.45 they cover the same topic. Read the ones above 0.25 for contradictions and repeated content, and say which page should own it. Never merge pages yourself.")
        else:
            w("None above the similarity floor.")

        brief = os.path.join(REVIEW, "brief", slug + ".md")
        os.makedirs(os.path.dirname(brief), exist_ok=True)
        with open(brief, "w", encoding="utf-8") as f:
            f.write("\n".join(out) + "\n")
        worklist.append(
            {
                "slug": slug,
                "title": row["title"],
                "status": row["status"],
                "flag": row["flag"],
                "section": row["section"],
                "product": row["product"],
                "words": row.get("words", 0),
                "images": len(notion_images),
                "comments": len(meta.get("comments", [])),
                "link_problems": len(page_links["problems"]),
                "inbound": len(sources),
                "review_no": row["review_no"],
                "page_id": row["id"],
                "truncated": bool(meta.get("truncated")),
            }
        )

    worklist.sort(key=lambda r: (r["review_no"] is None or r["review_no"] == "", r["review_no"] or 0))
    with open(os.path.join(REVIEW, "worklist.json"), "w", encoding="utf-8") as f:
        json.dump(worklist, f, indent=1, ensure_ascii=False)
    args_path = os.path.join(REVIEW, "workflow-args.json")
    tiers = {t: dict(rule, **(ECONOMY.get(t, {}) if "--economy" in args else {})) for t, rule in TIERS.items()}
    model = args[args.index("--model") + 1] if "--model" in args else ""
    if model:
        tiers = {t: dict(rule, model=model) for t, rule in tiers.items()}
    plan, skipped = workflow_args(worklist, "--resume" in args, tiers)
    if model:
        plan["verify_model"] = plan["model"] = model
    # "context" is the text the workflow puts into every prompt (what this review is for). --context sets it;
    # otherwise the one in the last plan is kept, so that re-planning with --resume does not lose it.
    if "--context" in args:
        plan["context"] = args[args.index("--context") + 1]
    elif os.path.exists(args_path):
        try:
            previous = json.load(open(args_path, encoding="utf-8")).get("context")
        except ValueError:
            previous = None
        if previous:
            plan["context"] = previous
    with open(args_path, "w", encoding="utf-8") as f:
        json.dump(plan, f, indent=0)
    print(f"{len(worklist)} briefs -> .blume/review/brief/, {len(pairs)} similar pairs -> .blume/review/similarity.json, worklist -> .blume/review/worklist.json")
    tiers = Counter(b[1] for b in plan["batches"])
    print(
        f"workflow args -> .blume/review/workflow-args.json: {len(plan['batches'])} batches "
        f"({tiers['ui']} UI, {tiers['eb']} Enterprise Builds, {tiers['legacy']} legacy), page lists in .blume/review/batches/"
        + (f"; {skipped} pages already have a verified result and are left out" if skipped else "")
    )
    if missing_dump:
        print(f"no Notion dump for {len(missing_dump)} pages (run scripts/review-notion.py dump): " + ", ".join(missing_dump[:10]))
    if show:
        print(f"\nmost similar pairs:")
        for (a, b), s in sorted(pairs.items(), key=lambda kv: -kv[1])[:show]:
            print(f"  {s:.2f}  {a}  <->  {b}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
