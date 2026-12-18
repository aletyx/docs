#!/usr/bin/env python3
"""review-queue.py: rank the pages for review and number the queue (the `Review #` column).

The ranking is the one in CLAUDE.md, "Review queue": pages that are more broken,
more relevant and have more inbound links come first.

  priority = broken x relevance x inbound links

  broken     the Flag (Red 4, Review 2, Green 0.5) plus the open items of the last
             review: error 3, engineering or product 2, decision 1.5, gap 1,
             polish 0.3, at most 15 in all. A Draft page that live pages link to
             counts as Published, with one error per linking page (those links 404).
  relevance  Get started 1.0, Platform 0.9, Playground 0.8, Enterprise Builds 0.6,
             the legacy Decision Control section 0.15, read off the first folder of the
             page's Nav path. Drafts count half, section index pages x1.2.
  inbound    1 + log2(1 + live pages linking to it + a quarter of the Draft pages).

Pages never reviewed come first, then the reviewed ones, each group by priority.
Quarantined pages leave the queue: their `Review #` is cleared. The numbers are
1..N with no gaps, and `Review reason` says how the page got its place.

Reads:  .blume/review/inventory.json (scripts/review-inventory.py),
        .blume/review/links.json (scripts/review-links.py),
        .blume/review/outcome.json (scripts/review-notion.py compose: the open items
        of the last review; without it only the Flag counts).
Writes: .blume/review/queue.json, and with --apply the two columns in Notion
        (only the pages whose number or reason changes).

Usage: scripts/review-queue.py [--apply] [--top N]
  --apply  write `Review #` and `Review reason` to Notion
  --top N  print the first N pages of the queue (default 15)
"""

import importlib.util
import json
import math
import os
import re
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REVIEW = os.path.join(ROOT, ".blume", "review")
FLAG = {"⚑ Red": 4, "⚑ Review": 2, "⚑ Green": 0.5}
WEIGHT = {"error": 3, "engineering": 2, "product": 2, "decision": 1.5, "gap": 1, "polish": 0.3}
OPEN_CAP = 15


def relevance(nav, status):
    """`nav` is the page's Nav path (its place in the sidebar), not its Slug: addresses carry no product."""
    if nav.startswith("40-decision-control/"):
        base, name = 0.15, "legacy Decision Control"
    elif nav.startswith("10-platform/"):
        base, name = 0.9, "Platform"
    elif nav.startswith("20-playground/"):
        base, name = 0.8, "Playground"
    elif nav.startswith("30-enterprise-builds/"):
        base, name = 0.6, "Enterprise Builds"
    else:
        base, name = 1.0, "Get started"
    if status != "Published":
        base *= 0.5
    if nav == "index" or nav.endswith("/index"):
        base *= 1.2
        name += " (section index)"
    return base, name


def notion():
    """scripts/review-notion.py as a module, for its API helpers."""
    spec = importlib.util.spec_from_file_location("review_notion", os.path.join(ROOT, "scripts", "review-notion.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    args = sys.argv[1:]
    if "-h" in args or "--help" in args:
        print(__doc__)
        return 0
    top = int(args[args.index("--top") + 1]) if "--top" in args else 15
    for name in ("inventory.json", "links.json"):
        if not os.path.exists(os.path.join(REVIEW, name)):
            sys.exit(f"error: .blume/review/{name} is missing (see the Reads list in --help)")
    inventory = json.load(open(os.path.join(REVIEW, "inventory.json"), encoding="utf-8"))
    links = json.load(open(os.path.join(REVIEW, "links.json"), encoding="utf-8"))["pages"]
    outcome = {}
    outcome_path = os.path.join(REVIEW, "outcome.json")
    if os.path.exists(outcome_path):
        outcome = {r["slug"]: r for r in json.load(open(outcome_path, encoding="utf-8"))}
    status = {r["slug"]: r["status"] for r in inventory}
    by_path = {re.sub(r"(^|/)index$", "", r["slug"]): r["slug"] for r in inventory}
    inbound = {r["slug"]: set() for r in inventory}
    for page in links:
        for link in page["links"]:
            if link.get("kind") != "docs":
                continue
            target = link["href"].split("#")[0]
            if not target.startswith("/docs"):
                continue
            target = by_path.get(target[len("/docs") :].strip("/"))
            if target and target != page["slug"]:
                inbound[target].add(page["slug"])

    today = time.strftime("%Y-%m-%d")
    ranked, out_of_queue = [], []
    for row in inventory:
        slug = row["slug"]
        nav = row.get("nav") or slug
        if nav.startswith("quarantine/") or slug.startswith("quarantine/") or row["section"] == "Quarantine":
            out_of_queue.append(row)
            continue
        live = sorted(s for s in inbound[slug] if status.get(s) == "Published")
        drafts = sorted(s for s in inbound[slug] if status.get(s) != "Published")
        counts = dict((outcome.get(slug) or {}).get("open") or {})
        state = row["status"]
        if state != "Published" and live:
            state = "Published"  # live pages link to it, so readers reach a 404
            counts["error"] = counts.get("error", 0) + len(live)
        open_points = min(OPEN_CAP, sum(WEIGHT[k] * n for k, n in counts.items() if k in WEIGHT))
        flag = row["flag"] if not outcome.get(slug) else outcome[slug].get("now", row["flag"])
        broken = FLAG.get(flag, 2) + open_points
        rel, rel_name = relevance(nav, state)
        link_factor = 1 + math.log2(1 + len(live) + len(drafts) / 4)
        score = broken * rel * link_factor
        open_text = ", ".join(f"{n} {k}" for k, n in counts.items() if n) or "nothing"
        reason = (
            f"Ranked {today} (score {score:.1f} = broken {broken:.1f} × relevance {rel:.2f} × links {link_factor:.2f}): "
            f"{'Live' if row['status'] == 'Published' else 'Draft'}, {flag.replace('⚑ ', '')}, {rel_name}; "
            f"linked from {len(live)} live page{'s' if len(live) != 1 else ''} and {len(drafts)} draft{'s' if len(drafts) != 1 else ''}; open: {open_text}."
        )
        if row.get("reviewed_on"):
            reason += f" Last reviewed {row['reviewed_on']}; the newest review comment on the page lists the open items."
        ranked.append({"slug": slug, "id": row["id"], "score": round(score, 1), "reviewed": bool(row.get("reviewed_on")), "reason": reason, "was": row.get("review_no"), "was_reason": row.get("review_reason") or ""})
    ranked.sort(key=lambda r: (r["reviewed"], -r["score"], r["slug"]))
    for n, r in enumerate(ranked, 1):
        r["n"] = n
    with open(os.path.join(REVIEW, "queue.json"), "w", encoding="utf-8") as f:
        json.dump([{k: r[k] for k in ("n", "slug", "score", "reason")} for r in ranked], f, indent=1, ensure_ascii=False)
    moved = sum(1 for r in ranked if r["was"] != r["n"])
    print(f"{len(ranked)} pages ranked, {moved} change position; {len(out_of_queue)} quarantined pages are out of the queue -> .blume/review/queue.json")
    for r in ranked[:top]:
        print(f"  {r['n']:3}  {r['score']:6.1f}  {r['slug']}" + (f"  (was {r['was']})" if r["was"] != r["n"] else ""))
    if "--apply" not in args:
        print("nothing written to Notion (run with --apply)")
        return 0
    api = notion()
    changed = 0
    for r in ranked:
        if r["was"] == r["n"] and r["was_reason"] == r["reason"]:
            continue
        api.api("PATCH", f"/pages/{r['id']}", {"properties": {"Review #": api.prop_payload("Review #", r["n"]), "Review reason": api.prop_payload("Review reason", r["reason"])}})
        changed += 1
    for row in out_of_queue:
        if row.get("review_no") is not None:
            api.api("PATCH", f"/pages/{row['id']}", {"properties": {"Review #": {"number": None}}})
            changed += 1
    print(f"{changed} pages updated in Notion")
    return 0


if __name__ == "__main__":
    sys.exit(main())
