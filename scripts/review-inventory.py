#!/usr/bin/env python3
"""review-inventory.py: list every docs page with its Notion properties and content metrics.

One row per page of the Notion Docs database: Notion id and URL, Name, Slug
(the page's address), Nav path (its place in the sidebar: product folder,
section folders, page name), Status, Section, Product, Flag, the review-queue
columns, and what the page holds (words, images, code blocks, docs links,
external links), counted in the Markdown that `blume dev` rendered (.blume/content/notion/<nav path>.mdx).

It is the work list for a full site review (see "Full site review" in
CLAUDE.md). It only reads: Notion through the API, the rendered pages from the
.blume cache. Run it while `blume dev` is up, after a restart if Notion changed.

Usage: scripts/review-inventory.py [--out FILE] [--quiet]
  --out FILE  where to write the JSON (default: .blume/review/inventory.json)
  --quiet     skip the summary printed to the terminal

Environment: NOTION_TOKEN and NOTION_DB_ID, from the environment or .env / .env.local.
"""

import json
import os
import re
import sys
import urllib.request
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONTENT = os.path.join(ROOT, ".blume", "content", "notion")
DEV = "http://127.0.0.1:4321/docs"


def load_env():
    env = dict(os.environ)
    for name in (".env", ".env.local"):
        path = os.path.join(ROOT, name)
        if not os.path.exists(path):
            continue
        for line in open(path, encoding="utf-8"):
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            env.setdefault(key.strip(), value.strip().strip('"').strip("'"))
    return env


def notion(env, path, body=None):
    req = urllib.request.Request(
        "https://api.notion.com/v1" + path,
        data=json.dumps(body).encode() if body is not None else None,
        method="POST" if body is not None else "GET",
    )
    req.add_header("Authorization", "Bearer " + env["NOTION_TOKEN"])
    req.add_header("Notion-Version", "2025-09-03")
    req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=60) as res:
        return json.load(res)


def text(prop):
    if not prop:
        return ""
    kind = prop["type"]
    value = prop[kind]
    if kind in ("title", "rich_text"):
        return "".join(t["plain_text"] for t in value).strip()
    if kind == "select":
        return value["name"] if value else ""
    if kind == "number":
        return value
    if kind == "date":
        return value["start"] if value else ""
    if kind == "people":
        return ", ".join(p.get("name") or p["id"] for p in value)
    return ""


FENCE = re.compile(r"^(```|~~~)", re.M)
LINK = re.compile(r"(!?)\[((?:[^\]\\]|\\.)*)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")


def metrics(nav):
    """Counts from the rendered Markdown. Links inside code blocks are not links.

    Blume stages each page under its Nav path (lib/nav-paths.ts), not under its Slug.
    """
    path = os.path.join(CONTENT, nav + ".mdx")
    if not os.path.exists(path):
        return {"rendered": False}
    raw = open(path, encoding="utf-8").read()
    body = raw.split("\n---\n", 1)[1] if raw.startswith("---\n") and "\n---\n" in raw else raw
    parts = re.split(r"^(?:```|~~~).*$", body, flags=re.M)
    prose = "\n".join(parts[0::2])  # outside fences
    code_blocks = len(parts) // 2
    images, docs_links, external = [], [], []
    for bang, _label, url in LINK.findall(prose):
        if bang:
            images.append(url)
        elif url.startswith("/docs") or url.startswith("#"):
            docs_links.append(url)
        elif url.startswith("http"):
            external.append(url)
    images += re.findall(r"<img[^>]+src=[\"']([^\"']+)", prose)
    words = len(re.findall(r"[A-Za-z0-9][A-Za-z0-9'’-]*", re.sub(LINK, r"\2", prose)))
    return {
        "rendered": True,
        "mdx": os.path.relpath(path, ROOT),
        "words": words,
        "code_blocks": code_blocks,
        "images": images,
        "docs_links": docs_links,
        "external_links": external,
        "callouts": len(re.findall(r"<Callout", prose)),
        "em_dashes": body.count("—"),
        "deterministic": len(re.findall(r"deterministic", body, flags=re.I)),
    }


def main():
    args = sys.argv[1:]
    quiet = "--quiet" in args
    out = os.path.join(ROOT, ".blume", "review", "inventory.json")
    if "--out" in args:
        out = args[args.index("--out") + 1]
    if "-h" in args or "--help" in args:
        print(__doc__)
        return 0

    env = load_env()
    for key in ("NOTION_TOKEN", "NOTION_DB_ID"):
        if not env.get(key):
            print(f"error: {key} is not set (export it or add it to .env.local)", file=sys.stderr)
            return 1

    db = notion(env, "/databases/" + env["NOTION_DB_ID"])
    source = db["data_sources"][0]["id"]
    pages, cursor = [], None
    while True:
        body = {"page_size": 100}
        if cursor:
            body["start_cursor"] = cursor
        res = notion(env, f"/data_sources/{source}/query", body)
        for page in res["results"]:
            if page.get("in_trash") or page.get("archived"):
                continue
            p = page["properties"]
            slug = text(p.get("Slug"))
            path = re.sub(r"(^|/)index$", "", slug)
            nav = text(p.get("Nav path")) or slug
            row = {
                "id": page["id"].replace("-", ""),
                "notion_url": page["url"],
                "title": text(p.get("Name")),
                "description": text(p.get("Description")),
                "slug": slug,
                "nav": nav,
                "served_url": f"{DEV}/{path}" if path else DEV,
                "status": text(p.get("Status")),
                "section": text(p.get("Section")),
                "product": text(p.get("Product")),
                "flag": text(p.get("Flag")),
                "order": text(p.get("Order")),
                "review_no": text(p.get("Review #")),
                "review_reason": text(p.get("Review reason")),
                "reviewed_on": text(p.get("Reviewed on")),
                "reviewed_by": text(p.get("Reviewed by")),
                "last_edited": page["last_edited_time"],
            }
            row.update(metrics(nav) if slug else {"rendered": False})
            pages.append(row)
        cursor = res.get("next_cursor") if res.get("has_more") else None
        if not cursor:
            break

    pages.sort(key=lambda r: (r["nav"].split("/")[0] if "/" in r["nav"] else "", r["nav"]))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(pages, f, indent=1, ensure_ascii=False)

    if not quiet:
        top = lambda r: r["nav"].split("/")[0] if "/" in r["nav"] else "(get started)"
        print(f"{len(pages)} pages -> {os.path.relpath(out, ROOT)}")
        print(f"{'folder':<24}{'pages':>6}{'publ':>6}{'draft':>6}{'green':>6}{'review':>7}{'red':>5}{'words':>8}{'imgs':>6}{'ext':>6}")
        for folder in sorted({top(r) for r in pages}):
            rows = [r for r in pages if top(r) == folder]
            flags = Counter(r["flag"] for r in rows)
            print(
                f"{folder:<24}{len(rows):>6}"
                f"{sum(r['status'] == 'Published' for r in rows):>6}"
                f"{sum(r['status'] != 'Published' for r in rows):>6}"
                f"{flags.get('⚑ Green', 0):>6}{flags.get('⚑ Review', 0):>7}{flags.get('⚑ Red', 0):>5}"
                f"{sum(r.get('words', 0) for r in rows):>8}"
                f"{sum(len(r.get('images', [])) for r in rows):>6}"
                f"{sum(len(r.get('external_links', [])) for r in rows):>6}"
            )
        missing = [r["slug"] or r["title"] for r in pages if not r.get("rendered")]
        if missing:
            print(f"not rendered by blume dev ({len(missing)}): " + ", ".join(missing[:20]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
