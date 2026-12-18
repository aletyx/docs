#!/usr/bin/env python3
"""review-notion.py: read docs pages from Notion for a review, and apply a reviewed change set.

Reading and writing go through the Notion API with NOTION_TOKEN, so a review of
many pages needs no browser and no connector session.

  dump [SLUG ...]        Save each page as Notion wrote it: <slug>.md (the page as
                         Notion Markdown, the text every edit is matched against)
                         and <slug>.json (properties, page comments, image blocks,
                         headings with the block ids section links use) under
                         .blume/review/notion/. Without slugs, every page.
  show SLUG              Print one page fresh from Notion: properties, comments, Markdown.
  check SLUG FILE        Validate a change set against the dumped page without touching
                         Notion: the JSON shape, that every old_str matches exactly once,
                         and that no new text breaks a writing rule. Exit 1 on any error.
  preview SLUG FILE      Show what a change set or review result does to the page, without
                         touching Notion: each edit as a before and an after, and the whole
                         page as it will read, in .blume/review/preview/<slug>.md. The second
                         reviewer reads this instead of applying edits in its head.
  compose [--date YYYY-MM-DD] [--label TEXT] [--verified-only] [--pending] [SLUG ...]
                         Turn review results (.blume/review/results/<slug>.final.json, see
                         REVIEW.md) into change sets under .blume/review/changes/: the edits
                         and new images, the Flag and review columns, and the page comment
                         that says what changed and what is still open. Prints the outcome
                         table. Changes nothing in Notion. --label names the review in the
                         comment ("full site review" by default). --verified-only leaves out
                         every result a second reviewer has not confirmed ("stage": "verified").
                         --pending is for a review applied in rounds: it leaves out every page
                         whose change set is already in .blume/review/changes-applied/ (move a
                         round's files there after apply) and keeps those pages' rows in
                         outcome.json.
  apply FILE ... [--dry-run]
                         Apply change sets to Notion, one step at a time, logging every
                         step to .blume/review/applied.jsonl. --dry-run fetches each page
                         and reports what would fail, and changes nothing.
  verify FILE ...        After apply and a fresh dump of the pages: confirm that every edit of
                         each change set is in the page as Notion stores it (the new text is
                         there, the old text is gone). Link targets are ignored, since Notion
                         rewrites them. Exit 1 if any edit is missing.
  quarantine SLUG --headline TEXT --why TEXT --back TEXT [--redirect-to SLUG] [--dry-run]
                         Move a page to Quarantine as CLAUDE.md describes: Section, Status,
                         Flag, Slug and Review #, the top callout (why, what would bring it
                         back, who decides), and a page comment. Prints the 301 to add to
                         blume.config.ts and the Published pages that still link to it.
  unlink SLUG [--dry-run]
                         On every Published page that links to SLUG (a quarantined or Draft
                         page), turn those links into plain text and leave a comment that
                         says which links to restore. Run it before the page is quarantined
                         or right after: a Published page must not link to it.
  vars [--apply]         Compare the pages that use each {{ALETYX_*}} variable (in the dump)
                         with the References of its row in the Doc Variables database, and
                         with --apply set References to match. Reports unknown and unused keys.
  changelog TEXT         Add "- <today>: TEXT" at the top of the migration tracker's Changelog.
  selftest               Create a scratch page, run every kind of change on it, and move
                         it to the trash. Run it when the API seems to have changed.

A change set is one JSON object per page (a file may hold one object or a list):

  {
    "slug": "platform/01-build/workspace",
    "edits": [{"old_str": "exact text in <slug>.md", "new_str": "replacement",
               "replace_all": false, "category": "link", "why": "one line"}],
    "insert_top": "Notion Markdown to insert before the first block, or omit",
    "images": [{"index": 0, "file": "/absolute/path.png", "caption": "alt text"}],
    "props": {"Flag": "⚑ Red", "Reviewed on": "2026-12-01", "Reviewed by": "reviewer"},
    "comment": "page comment text, or omit"
  }

Edits run in order, one request each, because Notion skips a non-matching edit
silently when several are sent together. An edit whose old_str is missing or
matches more than once is reported and skipped; the rest of the page still runs.
"images[].index" counts the page's images from 0 in reading order, as listed in
<slug>.json. "Reviewed by": "reviewer" resolves to NOTION_REVIEWER_ID, or to the
one person already named in that column.

Environment: NOTION_TOKEN and NOTION_DB_ID, from the environment or .env / .env.local.
`vars` also needs NOTION_VARS_DB_ID. `changelog` writes to the migration tracker page
(NOTION_TRACKER_ID, default: the page linked from CLAUDE.md).
"""

import json
import mimetypes
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, ".blume", "review", "notion")
RESULTS = os.path.join(ROOT, ".blume", "review", "results")
CHANGES = os.path.join(ROOT, ".blume", "review", "changes")
LOG = os.path.join(ROOT, ".blume", "review", "applied.jsonl")
VERSION = "2025-09-03"

# Property name -> Notion type, for the columns a review may set.
PROPS = {
    "Name": "title",
    "Description": "rich_text",
    "Slug": "rich_text",
    "Nav path": "rich_text",
    "Review reason": "rich_text",
    "Flag": "select",
    "Status": "select",
    "Section": "select",
    "Product": "select",
    "Order": "number",
    "Review #": "number",
    "Reviewed on": "date",
    "Reviewed by": "people",
}
FLAGS = {"⚑ Green", "⚑ Review", "⚑ Red"}
# A review result (REVIEW.md) is a change set plus the reviewer's findings.
CHANGE_KEYS = {"slug", "page_id", "edits", "insert_top", "images", "props", "comment"}
RESULT_KEYS = CHANGE_KEYS | {"summary", "flag", "recommend", "recommend_reason", "merge_with", "open_items", "ui_claims", "resolved_comments", "checked", "notes", "stage"}
# What goes into a page comment is kept short: the comment is read in Notion's side panel.
LIMIT_SUMMARY, LIMIT_CHECKED, LIMIT_OPEN, LIMIT_WHY = 420, 200, 700, 240
RESULT_FLAGS = {"green": "⚑ Green", "review": "⚑ Review", "red": "⚑ Red"}
OPEN_KINDS = ("error", "engineering", "product", "decision", "gap", "polish")
CATEGORIES = ("link", "messaging", "vocabulary", "style", "grammar", "clarity", "correctness", "structure", "ui")
# Text a change must not introduce (CLAUDE.md, "Writing style" and "Blume rendering").
RULES = [
    (re.compile("—"), "em dash: use a comma, colon, parentheses or a new sentence"),
    (re.compile(r"deterministic", re.I), '"deterministic": say "predictable" or "the same inputs always produce the same result"'),
    (re.compile(r"(?<![\w.-])(?!maven|registry)[\w-]+(?:\.[\w-]+)*\.aletyx\.services", re.I), "staging or test address"),
    (re.compile(r"\]\(https?://(www\.)?aletyx\.ai/docs", re.I), "aletyx.ai/docs link: link to the Notion page instead"),
    (re.compile(r"\]\(/(?!/)"), "relative link: Notion turns it into a broken app.notion.com link"),
    (re.compile(r"docs\.aletyx\.ai", re.I), "docs.aletyx.ai is the retired docs site"),
    (re.compile(r"^#{4,}\s", re.M), "heading level 4 or deeper is dropped by the site: use ### or bold"),
    (re.compile(r"<table", re.I), "tables are dropped by the site: use a list"),
]

_lock = threading.Lock()
_last = [0.0]
_env = {}


def env():
    if _env:
        return _env
    _env.update(os.environ)
    for name in (".env", ".env.local"):
        path = os.path.join(ROOT, name)
        if os.path.exists(path):
            for line in open(path, encoding="utf-8"):
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    key, value = line.split("=", 1)
                    _env.setdefault(key.strip(), value.strip().strip('"').strip("'"))
    for key in ("NOTION_TOKEN", "NOTION_DB_ID"):
        if not _env.get(key):
            sys.exit(f"error: {key} is not set (export it or add it to .env.local)")
    return _env


class NotionError(Exception):
    def __init__(self, status, message):
        super().__init__(f"HTTP {status}: {message}")
        self.status, self.message = status, message


def api(method, path, body=None, raw=None, ctype="application/json"):
    """One Notion API call, paced to about 3 a second, retried on 429 and 5xx."""
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    for attempt in range(6):
        with _lock:
            wait = 0.34 - (time.time() - _last[0])
            if wait > 0:
                time.sleep(wait)
            _last[0] = time.time()
        req = urllib.request.Request("https://api.notion.com/v1" + path, data=data, method=method)
        req.add_header("Authorization", "Bearer " + env()["NOTION_TOKEN"])
        req.add_header("Notion-Version", VERSION)
        if ctype:
            req.add_header("Content-Type", ctype)
        try:
            with urllib.request.urlopen(req, timeout=120) as res:
                return json.load(res)
        except urllib.error.HTTPError as e:
            text = e.read().decode("utf-8", "replace")
            if e.code == 429 or e.code >= 500:
                time.sleep(float(e.headers.get("Retry-After") or 2 * (attempt + 1)))
                continue
            try:
                text = json.loads(text).get("message", text)
            except ValueError:
                pass
            raise NotionError(e.code, text[:600])
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            if attempt == 5:
                raise NotionError(0, str(e))
            time.sleep(2 * (attempt + 1))
    raise NotionError(429, "still rate limited after 6 attempts")


def plain(rich):
    return "".join(t.get("plain_text", "") for t in rich or [])


def rich(text):
    """Notion rich text for a string: at most 2000 characters per item."""
    return [{"type": "text", "text": {"content": text[i : i + 2000]}} for i in range(0, len(text), 2000)] or []


def prop_value(prop):
    kind = prop["type"]
    value = prop[kind]
    if kind in ("title", "rich_text"):
        return plain(value).strip()
    if kind == "select":
        return value["name"] if value else ""
    if kind == "date":
        return value["start"] if value else ""
    if kind == "people":
        return [{"id": p["id"], "name": p.get("name", "")} for p in value]
    return value


def all_pages():
    db = api("GET", "/databases/" + env()["NOTION_DB_ID"])
    source = db["data_sources"][0]["id"]
    pages, cursor = [], None
    while True:
        body = {"page_size": 100}
        if cursor:
            body["start_cursor"] = cursor
        res = api("POST", f"/data_sources/{source}/query", body)
        pages += [p for p in res["results"] if not p.get("in_trash") and not p.get("archived")]
        cursor = res.get("next_cursor") if res.get("has_more") else None
        if not cursor:
            return pages


def slug_of(page):
    return prop_value(page["properties"]["Slug"])


def find_page(slug_or_id):
    key = slug_or_id.strip().strip("/")
    if re.fullmatch(r"[0-9a-f]{32}|[0-9a-f-]{36}", key):
        return api("GET", "/pages/" + key)
    meta = os.path.join(OUT, key + ".json")
    if os.path.exists(meta):  # the dump knows the id: one request instead of a database query
        return api("GET", "/pages/" + json.load(open(meta, encoding="utf-8"))["page_id"])
    for page in all_pages():
        if slug_of(page) == key:
            return page
    sys.exit(f"error: no page with slug {key}")


def markdown(page_id):
    res = api("GET", f"/pages/{page_id}/markdown")
    return res.get("markdown", ""), bool(res.get("truncated")), res.get("unknown_block_ids", [])


def comments(page_id):
    out, cursor = [], None
    while True:
        res = api("GET", f"/comments?block_id={page_id}&page_size=100" + (f"&start_cursor={cursor}" if cursor else ""))
        for c in res["results"]:
            out.append(
                {
                    "id": c["id"],
                    "discussion_id": c.get("discussion_id", ""),
                    "created": c["created_time"],
                    "by": c.get("created_by", {}).get("id", ""),
                    "text": plain(c["rich_text"]),
                }
            )
        cursor = res.get("next_cursor") if res.get("has_more") else None
        if not cursor:
            return out


def walk_blocks(block_id, deep, headings=None):
    """Image blocks of a page in reading order. With deep=False only the top level is read (one
    request per 100 blocks), which is enough to collect the page's headings into `headings`."""
    found, cursor = [], None
    while True:
        res = api("GET", f"/blocks/{block_id}/children?page_size=100" + (f"&start_cursor={cursor}" if cursor else ""))
        for block in res["results"]:
            kind = block["type"]
            if kind == "image":
                image = block["image"]
                found.append({"block_id": block["id"], "caption": plain(image.get("caption")), "source": image["type"]})
            elif headings is not None and kind in ("heading_1", "heading_2", "heading_3"):
                headings.append({"block_id": block["id"].replace("-", ""), "level": int(kind[-1]), "text": plain(block[kind].get("rich_text"))})
            if deep and block.get("has_children") and kind not in ("child_page", "child_database"):
                found += walk_blocks(block["id"], deep, headings)
        cursor = res.get("next_cursor") if res.get("has_more") else None
        if not cursor:
            return found


def image_blocks(block_id):
    """Image blocks of a page in reading order (depth first)."""
    return walk_blocks(block_id, True)


def page_meta(page):
    p = page["properties"]
    meta = {"page_id": page["id"].replace("-", ""), "notion_url": page["url"], "last_edited": page["last_edited_time"]}
    for name in PROPS:
        if name in p:
            meta[name] = prop_value(p[name])
    return meta


def dump_one(page):
    slug = slug_of(page)
    if not slug:
        return None
    text, truncated, unknown = markdown(page["id"])
    meta = page_meta(page)
    meta["slug"] = slug
    meta["truncated"] = truncated
    meta["unknown_block_ids"] = unknown
    meta["comments"] = comments(page["id"])
    # Headings are link targets: <notion_url>#<block_id> is a section link (CLAUDE.md, "Blume rendering").
    # A page with images is walked in full, to find images nested in lists and columns.
    headings = []
    images = walk_blocks(page["id"], "![" in text or "<img" in text, headings)
    meta["images"] = [dict(index=i, **img) for i, img in enumerate(images)]
    meta["headings"] = headings
    base = os.path.join(OUT, slug)
    os.makedirs(os.path.dirname(base), exist_ok=True)
    for ext, write in ((".md", lambda f: f.write(text)), (".json", lambda f: json.dump(meta, f, indent=1, ensure_ascii=False))):
        with open(base + ext + ".tmp", "w", encoding="utf-8") as f:
            write(f)
        os.replace(base + ext + ".tmp", base + ext)  # a reviewer reading the file never sees half of it
    return slug, truncated, len(meta["comments"]), len(images)


def cmd_dump(args):
    wanted = {a.strip("/") for a in args}
    pages = [p for p in all_pages() if slug_of(p) and (not wanted or slug_of(p) in wanted)]
    done = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        for result in pool.map(dump_one, pages):
            if result:
                done.append(result)
    truncated = [s for s, t, _, _ in done if t]
    print(f"{len(done)} pages -> {os.path.relpath(OUT, ROOT)}/ ({sum(c for _, _, c, _ in done)} comments, {sum(i for _, _, _, i in done)} images)")
    if truncated:
        print(f"truncated by the API ({len(truncated)}), edit these with care: " + ", ".join(truncated))
    return 0


def cmd_show(args):
    page = find_page(args[0])
    meta = page_meta(page)
    text, truncated, _ = markdown(page["id"])
    print(json.dumps(meta, indent=1, ensure_ascii=False))
    for c in comments(page["id"]):
        print(f"\n--- comment {c['id']} ({c['created'][:10]})\n{c['text']}")
    print("\n--- markdown" + (" (TRUNCATED)" if truncated else "") + "\n" + text)
    return 0


def load_sets(path):
    data = json.load(open(path, encoding="utf-8"))
    return data if isinstance(data, list) else [data]


def simulate(text, change):
    """Run the edits on a copy of the page. Returns (new text, errors, indexes of edits that would apply)."""
    errors, ok = [], []
    for i, edit in enumerate(change.get("edits") or []):
        if not isinstance(edit, dict) or not isinstance(edit.get("old_str"), str) or not isinstance(edit.get("new_str"), str):
            errors.append(f"edit {i}: needs old_str and new_str strings")
            continue
        old, new = edit["old_str"], edit["new_str"]
        count = text.count(old) if old else 0
        if not old:
            errors.append(f"edit {i}: old_str is empty")
        elif old == new:
            errors.append(f"edit {i}: old_str and new_str are the same")
        elif count == 0:
            errors.append(f"edit {i}: old_str not found in the page (copy it exactly from the .md file, with its tabs): {old[:90]!r}")
        elif count > 1 and not edit.get("replace_all"):
            errors.append(f"edit {i}: old_str matches {count} times: add surrounding text to make it unique, or set replace_all: {old[:90]!r}")
        else:
            if "prod-files-secure" in old or "X-Amz-" in old:
                errors.append(f"edit {i}: touches an image file URL: replace images through \"images\", not edits")
                continue
            for pattern, message in RULES:
                if pattern.search(new) and not pattern.search(old) and not new.startswith('<callout icon="🚩"'):
                    errors.append(f"edit {i}: new_str adds a {message}")
            text = text.replace(old, new) if edit.get("replace_all") else text.replace(old, new, 1)
            ok.append(i)
    top = change.get("insert_top")
    if top and not top.startswith('<callout icon="🚩"'):
        for pattern, message in RULES:
            if pattern.search(top):
                errors.append(f"insert_top: adds a {message}")
    return text, errors, ok


def check_shape(change, meta, strict=True):
    """Problems in a change set or review result. strict=False skips the length limits (compose shortens instead)."""
    errors = []
    is_result = bool(set(change) & (RESULT_KEYS - CHANGE_KEYS))
    unknown = set(change) - (RESULT_KEYS if is_result else CHANGE_KEYS)
    if unknown:
        errors.append("unknown keys: " + ", ".join(sorted(unknown)))
    if is_result:
        if change.get("flag") not in RESULT_FLAGS:
            errors.append('flag must be "green", "review" or "red"')
        if change.get("recommend", "keep") not in ("keep", "quarantine", "merge"):
            errors.append('recommend must be "keep", "quarantine" or "merge"')
        if not str(change.get("summary", "")).strip():
            errors.append("summary is empty")
        for i, item in enumerate(change.get("open_items") or []):
            if not isinstance(item, dict) or item.get("kind") not in OPEN_KINDS or not str(item.get("text", "")).strip():
                errors.append(f"open_items[{i}]: needs kind ({', '.join(OPEN_KINDS)}) and text")
        for i, edit in enumerate(change.get("edits") or []):
            if isinstance(edit, dict) and edit.get("category") not in CATEGORIES:
                errors.append(f"edit {i}: category must be one of {', '.join(CATEGORIES)}")
            if isinstance(edit, dict) and not str(edit.get("why", "")).strip():
                errors.append(f"edit {i}: why is empty")
        if strict and len(str(change.get("summary", ""))) > LIMIT_SUMMARY:
            errors.append(f"summary is {len(change['summary'])} characters: keep it under {LIMIT_SUMMARY} (two sentences); details belong in open_items or notes")
        for key, value in (change.get("checked") or {}).items():
            if strict and key in ("links", "messaging", "screenshots", "text") and len(str(value)) > LIMIT_CHECKED:
                errors.append(f"checked.{key} is {len(str(value))} characters: keep it under {LIMIT_CHECKED} (it goes into the page comment); working notes belong in notes")
        for i, item in enumerate(change.get("open_items") or []):
            if strict and isinstance(item, dict) and len(str(item.get("text", ""))) > LIMIT_OPEN:
                errors.append(f"open_items[{i}].text is {len(item['text'])} characters: keep it under {LIMIT_OPEN}; say what is wrong and what is needed, and put the proof in evidence")
        for i, edit in enumerate(change.get("edits") or []):
            if strict and isinstance(edit, dict) and len(str(edit.get("why", ""))) > LIMIT_WHY:
                errors.append(f"edit {i}: why is {len(edit['why'])} characters: keep it under {LIMIT_WHY}")
        blocking = [i for i in change.get("open_items") or [] if isinstance(i, dict) and i.get("kind") in ("error", "engineering", "product", "decision")]
        if change.get("flag") == "green" and (change.get("open_items") or []):
            errors.append("flag is green but open_items is not empty: green means nothing is needed")
        if change.get("flag") != "red" and blocking:
            errors.append("flag must be red while an error, engineering, product or decision item is open")
    for name, value in (change.get("props") or {}).items():
        if name not in PROPS:
            errors.append(f"props: {name} is not a column a review sets ({', '.join(PROPS)})")
        elif name == "Flag" and value not in FLAGS:
            errors.append(f"props: Flag must be one of {', '.join(sorted(FLAGS))}")
    count = len(meta.get("images", [])) if meta else None
    for i, image in enumerate(change.get("images") or []):
        if not isinstance(image, dict) or not isinstance(image.get("index"), int):
            errors.append(f"image {i}: needs an integer index")
        elif not image.get("file"):
            if not is_result and not str(image.get("caption") or "").strip():
                errors.append(f"image {i}: needs a file, or a caption to set its alt text")
            elif count is not None and not 0 <= image["index"] < count:
                errors.append(f"image {i}: index {image['index']} but the page has {count} images")
        elif not os.path.isfile(image["file"]):
            errors.append(f"image {i}: no file at {image['file']}")
        elif count is not None and not 0 <= image["index"] < count:
            errors.append(f"image {i}: index {image['index']} but the page has {count} images")
    if change.get("comment") is not None and not str(change["comment"]).strip():
        errors.append("comment is empty: leave it out instead")
    return errors


def cmd_check(args):
    slug, path = args[0].strip("/"), args[1]
    base = os.path.join(OUT, slug)
    if not os.path.exists(base + ".md"):
        sys.exit(f"error: {os.path.relpath(base, ROOT)}.md not found: run `scripts/review-notion.py dump {slug}` first")
    text = open(base + ".md", encoding="utf-8").read()
    meta = json.load(open(base + ".json", encoding="utf-8"))
    try:
        sets = load_sets(path)
    except ValueError as e:
        print(f"ERROR: {path} is not valid JSON: {e}")
        return 1
    errors = []
    for change in sets:
        if change.get("slug", slug).strip("/") != slug:
            errors.append(f"slug is {change.get('slug')!r}, expected {slug!r}")
        errors += check_shape(change, meta)
        _, sim_errors, ok = simulate(text, change)
        errors += sim_errors
    if errors:
        print(f"{len(errors)} problem(s) in {path}:")
        for e in errors:
            print("  - " + e)
        return 1
    n = sum(len(c.get("edits") or []) for c in sets)
    print(f"OK: {n} edit(s) match {slug}.md exactly once each, no rule broken")
    spans = sum(1 for c in sets for e in c.get("edits") or [] if "\n" in e.get("old_str", "").strip("\n"))
    if spans:
        print(f"note: {spans} edit(s) span more than one block. Notion recreates those blocks, so comments and section links on them are lost: split the edit by block unless the blocks must change together")
    return 0


def cmd_preview(args):
    slug, path = args[0].strip("/"), args[1]
    base = os.path.join(OUT, slug)
    if not os.path.exists(base + ".md"):
        sys.exit(f"error: {os.path.relpath(base, ROOT)}.md not found: run `scripts/review-notion.py dump {slug}` first")
    text = open(base + ".md", encoding="utf-8").read()
    change = load_sets(path)[0]
    after, errors, ok = simulate(text, change)
    edits = change.get("edits") or []
    print(f"{slug}: {len(edits)} edit(s), {len(ok)} apply" + (f", {len(errors)} problem(s)" if errors else ""))
    for e in errors:
        print("  PROBLEM " + e)
    for i, e in enumerate(edits):
        if not isinstance(e, dict):
            continue
        mark = "" if i in ok else " (does not apply)"
        print(f"\n[{i}] {e.get('category', '?')}{mark}: {e.get('why', '')}")
        print("  - " + str(e.get("old_str", "")).replace("\n", "\n    "))
        print("  + " + str(e.get("new_str", "")).replace("\n", "\n    "))
    props = change.get("props") or {}
    for name, value in props.items():
        print(f"\n[property] {name}: {value}")
    for image in change.get("images") or []:
        if image.get("file"):
            print(f"\n[image {image.get('index')}] new file {image['file']} | alt text: {image.get('caption', '')}")
    out = os.path.join(ROOT, ".blume", "review", "preview", slug + ".md")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        f.write(after)
    print(f"\nthe page as it will read -> {os.path.relpath(out, ROOT)}")
    return 1 if errors else 0


def reviewer_id():
    if env().get("NOTION_REVIEWER_ID"):
        return env()["NOTION_REVIEWER_ID"]
    people = set()
    for name in os.listdir(OUT) if os.path.isdir(OUT) else []:
        pass
    for dirpath, _, files in os.walk(OUT):
        for name in files:
            if name.endswith(".json"):
                for person in json.load(open(os.path.join(dirpath, name), encoding="utf-8")).get("Reviewed by") or []:
                    people.add(person["id"])
    if len(people) == 1:
        return people.pop()
    sys.exit('error: "Reviewed by": "reviewer" needs NOTION_REVIEWER_ID (a Notion user id), or exactly one person already in that column of the dump')


def prop_payload(name, value):
    kind = PROPS[name]
    if kind == "title":
        return {"title": rich(str(value))}
    if kind == "rich_text":
        return {"rich_text": rich(str(value or ""))}
    if kind == "select":
        return {"select": {"name": value} if value else None}
    if kind == "number":
        return {"number": value if value not in ("", None) else None}
    if kind == "date":
        return {"date": {"start": value} if value else None}
    if kind == "people":
        if not value:
            return {"people": []}
        ids = [value] if isinstance(value, str) else value
        return {"people": [{"id": reviewer_id() if v == "reviewer" else v} for v in ids]}
    raise ValueError(name)


def upload(path):
    name = os.path.basename(path)
    ctype = mimetypes.guess_type(name)[0] or "application/octet-stream"
    created = api("POST", "/file_uploads", {"mode": "single_part", "filename": name, "content_type": ctype})
    boundary = "----review" + uuid.uuid4().hex
    body = (
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\nContent-Type: {ctype}\r\n\r\n'.encode()
        + open(path, "rb").read()
        + f"\r\n--{boundary}--\r\n".encode()
    )
    sent = api("POST", f"/file_uploads/{created['id']}/send", raw=body, ctype=f"multipart/form-data; boundary={boundary}")
    if sent.get("status") != "uploaded":
        raise NotionError(0, f"upload of {name} ended as {sent.get('status')}")
    return created["id"]


def log(entry):
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    entry["at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def apply_one(change, dry):
    slug = change.get("slug", "")
    page = find_page(change.get("page_id") or slug)
    pid = page["id"]
    slug = slug or slug_of(page)
    text, truncated, _ = markdown(pid)
    done, failed = 0, []

    def fail(step, message):
        failed.append(f"{step}: {message}")
        if not dry:
            log({"slug": slug, "step": step, "ok": False, "error": message})

    meta_path = os.path.join(OUT, slug + ".json")
    meta = json.load(open(meta_path, encoding="utf-8")) if os.path.exists(meta_path) else None
    for e in check_shape(change, meta):
        fail("shape", e)
    _, sim_errors, _ = simulate(text, change)
    blocked = {int(m.group(1)) for m in (re.match(r"edit (\d+):", e) for e in sim_errors) if m}
    for e in sim_errors:
        fail("edit", e)

    for i, edit in enumerate(change.get("edits") or []):
        if i in blocked:
            continue
        old, new = edit["old_str"], edit["new_str"]
        if dry:
            done += 1
            continue
        update = {"old_str": old, "new_str": new}
        if edit.get("replace_all"):
            update["replace_all_matches"] = True
        body = {"type": "update_content", "update_content": {"content_updates": [update]}}
        if len(new) < len(old):
            body["update_content"]["allow_deleting_content"] = True
        try:
            res = api("PATCH", f"/pages/{pid}/markdown", body)
        except NotionError as e:
            fail(f"edit {i}", e.message)
            continue
        after = res.get("markdown", "")
        # Notion rewrites what it stores (a page link comes back as app.notion.com/p/<title>-<id>), so the new
        # text is not always found verbatim: the edit failed only if the page did not change at all.
        if after and after == text:
            fail(f"edit {i}", "Notion accepted the request but the page text did not change as asked")
            continue
        text = after or text
        done += 1
        log({"slug": slug, "step": "edit", "ok": True, "category": edit.get("category", ""), "why": edit.get("why", ""), "old": old, "new": new})

    if change.get("insert_top") and not any(f.startswith("insert_top") for f in failed):
        if dry:
            done += 1
        else:
            try:
                api("PATCH", f"/pages/{pid}/markdown", {"type": "insert_content", "insert_content": {"content": change["insert_top"], "position": {"type": "start"}}})
                done += 1
                log({"slug": slug, "step": "insert_top", "ok": True, "new": change["insert_top"]})
            except NotionError as e:
                fail("insert_top", e.message)

    if change.get("images") and not any(f.startswith("shape: image") for f in failed):
        blocks = image_blocks(pid)
        for image in change["images"]:
            i = image["index"]
            if i >= len(blocks):
                fail(f"image {i}", f"the page now has {len(blocks)} images")
                continue
            if dry:
                done += 1
                continue
            try:
                payload = {"file_upload": {"id": upload(image["file"])}} if image.get("file") else {}
                caption = image.get("caption") if image.get("caption") is not None else blocks[i]["caption"]
                payload["caption"] = rich(caption)
                api("PATCH", f"/blocks/{blocks[i]['block_id']}", {"image": payload})
                done += 1
                log({"slug": slug, "step": "image", "ok": True, "index": i, "block": blocks[i]["block_id"], "file": image.get("file", ""), "caption": caption})
            except NotionError as e:
                fail(f"image {i}", e.message)

    props = {k: v for k, v in (change.get("props") or {}).items() if k in PROPS}
    if props:
        if dry:
            done += 1
        else:
            try:
                api("PATCH", f"/pages/{pid}", {"properties": {k: prop_payload(k, v) for k, v in props.items()}})
                done += 1
                log({"slug": slug, "step": "props", "ok": True, "props": props})
            except NotionError as e:
                fail("props", e.message)

    if change.get("comment"):
        if dry:
            done += 1
        else:
            try:
                api("POST", "/comments", {"parent": {"page_id": pid}, "rich_text": rich(change["comment"])})
                done += 1
                log({"slug": slug, "step": "comment", "ok": True, "text": change["comment"]})
            except NotionError as e:
                fail("comment", e.message)
    return slug, done, failed


def cmd_apply(args):
    dry = "--dry-run" in args
    files = [a for a in args if not a.startswith("--")]
    total, problems = 0, 0
    for path in files:
        for change in load_sets(path):
            slug, done, failed = apply_one(change, dry)
            total += done
            problems += len(failed)
            mark = "would apply" if dry else "applied"
            print(f"{slug}: {mark} {done} step(s)" + (f", {len(failed)} FAILED" if failed else ""))
            for f in failed:
                print("    - " + f)
    print(f"{'dry run: ' if dry else ''}{total} step(s) {'would apply' if dry else 'applied'}, {problems} failed" + ("" if dry else f" (log: {os.path.relpath(LOG, ROOT)})"))
    return 1 if problems else 0


def cmd_verify(args):
    unlinked = lambda t: re.sub(r"\]\([^)]*\)", "]()", t)
    total, missing = 0, 0
    for path in [a for a in args if not a.startswith("--")]:
        for change in load_sets(path):
            slug = change.get("slug", "")
            md = os.path.join(OUT, slug + ".md")
            if not os.path.exists(md):
                print(f"{slug}: no dump (run `scripts/review-notion.py dump {slug}` after apply)")
                missing += 1
                continue
            text = open(md, encoding="utf-8").read()
            for i, e in enumerate(change.get("edits") or []):
                total += 1
                old, new = e.get("old_str", ""), e.get("new_str", "")
                there = not new.strip() or new in text or unlinked(new) in unlinked(text)
                gone = old not in text or old in new
                if not (there and gone):
                    missing += 1
                    print(f"{slug}: edit {i} ({e.get('category', '')}) " + ("is not in the page" if not there else "left the old text in the page") + f": {new[:110]!r}")
    print(f"{total} edit(s) checked against the dump, {missing} problem(s)")
    return 1 if missing else 0


def flat(slug):
    return slug.replace("/", "__")


def shorten(text, limit):
    """The text cut at a sentence end within the limit, or at a word with an ellipsis."""
    text = " ".join(str(text).split())
    if len(text) <= limit:
        return text
    cut = text[:limit]
    stop = max(cut.rfind(". "), cut.rfind("; "), cut.rfind(": "))
    if stop > limit * 0.5:
        return cut[: stop + 1].rstrip(";:") if cut[stop] != "." else cut[: stop + 1]
    return cut[: cut.rfind(" ")].rstrip(",;:") + "…"


# Edits that change what a page says or where a link goes are listed one by one in the page comment.
# Wording edits are counted, with a few examples: a list of forty "filler removed" lines helps nobody.
LISTED = ("link", "correctness", "ui", "structure", "messaging")
WORDING_NAMES = {"clarity": "clarity", "style": "style", "grammar": "grammar", "vocabulary": "vocabulary"}


def compose_comment(result, date, old_flag, new_flag, quarantined, resolved_dates=(), label="full site review"):
    lines = [f"Review ({date}, {label}): {shorten(result['summary'], LIMIT_SUMMARY)}"]
    checked = result.get("checked") or {}
    for k in ("links", "messaging", "screenshots", "text"):
        if str(checked.get(k, "")).strip():
            lines.append(f"Checked {k}: {shorten(checked[k], LIMIT_CHECKED)}")
    edits = result.get("edits") or []
    if edits:
        lines.append(f"Changed ({len(edits)} edit{'s' if len(edits) != 1 else ''}):")
        # Edits with the same kind of reason (twelve "Unsourced figure removed") are listed once, with a count.
        listed, alike = [], {}
        for e in edits:
            if e.get("category") not in LISTED:
                continue
            key = (e.get("category"), " ".join(re.sub(r"[^a-z ]", "", str(e.get("why", "")).lower()).split()[:4]))
            if key in alike:
                alike[key][1] += 1
            else:
                alike[key] = [e, 0]
                listed.append(key)
        for key in listed[:25]:
            e, more = alike[key]
            lines.append(f"• [{e.get('category', 'edit')}] {shorten(e.get('why', ''), LIMIT_WHY)}" + (f" (and {more} more like it)" if more else ""))
        if len(listed) > 25:
            lines.append(f"• and {len(listed) - 25} more of the same kinds")
        for category in WORDING_NAMES:
            group = [e for e in edits if e.get("category") == category]
            if not group:
                continue
            reasons = []
            for e in group:
                why = shorten(e.get("why", ""), 110)
                if why and why not in reasons:
                    reasons.append(why)
            if len(group) <= 3:
                for why in reasons:
                    lines.append(f"• [{category}] {why}")
            else:
                lines.append(f"• [{category}] {len(group)} edits, for example: " + "; ".join(r.rstrip(".") for r in reasons[:3]) + ".")
    if (result.get("props") or {}).get("Description"):
        lines.append("Description rewritten.")
    replaced = [i for i in result.get("images") or [] if i.get("file")]
    if replaced:
        lines.append("Screenshots replaced: " + "; ".join(f"image {i['index']} ({(i.get('shows') or i.get('caption') or '').strip()[:80]})" for i in replaced) + ".")
    retitled = [i for i in result.get("images") or [] if not i.get("file") and str(i.get("caption") or "").strip()]
    if retitled:
        lines.append("Alt text set on " + ", ".join(f"image {i['index']}" for i in retitled) + ".")
    open_items = result.get("open_items") or []
    if open_items:
        lines.append("Still open:")
        for kind in OPEN_KINDS:
            for item in open_items:
                if item["kind"] == kind:
                    who = {"error": "error readers hit", "engineering": "for engineering", "product": "for product", "decision": "Julio's decision", "gap": "gap", "polish": "polish"}[kind]
                    lines.append(f"• [{who}] {shorten(item['text'], LIMIT_OPEN)}")
    else:
        lines.append("Nothing left open.")
    if resolved_dates:
        lines.append("Earlier comments this review resolves, to delete once the fix shows on the site: " + ", ".join(resolved_dates) + ".")
    if result.get("recommend") == "merge" and result.get("merge_with"):
        lines.append(f"Merge candidate: {result['merge_with']} ({result.get('recommend_reason', '').strip()}). Julio chooses which page to keep.")
    if quarantined:
        lines.append(f"Recommended for Quarantine: {shorten(result.get('recommend_reason', ''), LIMIT_OPEN)}")
    lines.append(f"Flag: {new_flag}" + (f" (was {old_flag})" if old_flag and old_flag != new_flag else " (unchanged)") + ".")
    return "\n".join(lines)


TOP_FLAG = re.compile(r'\A<callout icon="🚩"[^>]*>\n(?:\t.*\n)+?</callout>\n?')
WHO = {"error": "Error readers would hit", "engineering": "For engineering", "product": "For product", "decision": "Your decision"}


def flag_callout(open_items):
    """The red callout a Draft page carries while it is Red (CLAUDE.md, "Review flags")."""
    clean = lambda t: re.sub(r"deterministic", "predictable", t.strip().replace("—", ", ").replace("\n", " "), flags=re.I).replace("<", "\\<")
    # Notion turns anything shaped like a host name (registry.example.com, 7.74.1.Final) into a link when it
    # reads Markdown, so such names are written as code.
    hostlike = re.compile(r"(?<![`\w/.@-])((?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,}(?:[/:][^\s,;)`]*)?)(?![`\w])")
    lines = [f"• **{WHO[i['kind']]}:** {hostlike.sub(r'`\\1`', clean(i['text']))}" for kind in WHO for i in open_items if i["kind"] == kind]
    body = "**🚩 Red flag: this page is not ready to publish.** It needs the input below. When every item is answered and applied, remove this box and clear the flag.<br>" + "<br>".join(lines)
    return f'<callout icon="🚩" color="red_bg">\n\t{body}\n</callout>'


def nav_of(meta):
    """A page's Nav path (its place in the sidebar), from its dump. Addresses carry no product, so sections are read off this."""
    return meta.get("Nav path") or meta.get("slug") or ""


def callout_change(nav, status, text, new_flag, open_items):
    """(edit, insert_top) that keep the top 🚩 callout in step with the flag. Published, legacy and quarantined pages are left alone."""
    if status == "Published" or nav.startswith(("40-decision-control/", "quarantine/")):
        return None, None
    existing = TOP_FLAG.match(text)
    if existing and "Quarantined" in existing.group(0):
        return None, None
    blocking = [i for i in open_items if i["kind"] in WHO]
    if new_flag == "⚑ Red" and blocking:
        callout = flag_callout(blocking)
        if existing:
            old = existing.group(0).rstrip("\n")
            return ({"old_str": old, "new_str": callout, "category": "structure", "why": "red-flag callout updated to the items still open"} if old != callout else None), None
        return None, callout
    if existing:
        return {"old_str": existing.group(0), "new_str": "", "category": "structure", "why": "red-flag callout removed: the page is no longer Red"}, None
    return None, None


def cmd_compose(args):
    date = time.strftime("%Y-%m-%d")
    if "--date" in args:
        date = args[args.index("--date") + 1]
        args = [a for i, a in enumerate(args) if a != "--date" and (i == 0 or args[i - 1] != "--date")]
    label = "full site review"
    if "--label" in args:
        label = args[args.index("--label") + 1]
        args = [a for i, a in enumerate(args) if a != "--label" and (i == 0 or args[i - 1] != "--label")]
    verified_only = "--verified-only" in args
    pending = "--pending" in args
    applied_dir = os.path.join(ROOT, ".blume", "review", "changes-applied")
    wanted = {a.strip("/") for a in args if not a.startswith("--")}
    os.makedirs(CHANGES, exist_ok=True)
    rows, missing, bad, unverified, waiting = [], [], [], [], []
    for dirpath, _, files in os.walk(OUT):
        for name in sorted(files):
            if not name.endswith(".json"):
                continue
            meta = json.load(open(os.path.join(dirpath, name), encoding="utf-8"))
            slug = meta["slug"]
            if wanted and slug not in wanted:
                continue
            path = os.path.join(RESULTS, flat(slug) + ".final.json")
            if not os.path.exists(path):
                missing.append(slug)
                continue  # a page without a verified result is never composed
            try:
                result = json.load(open(path, encoding="utf-8"))
                if isinstance(result, list):
                    result = result[0]
            except ValueError as e:
                bad.append(f"{slug}: not valid JSON ({e})")
                continue
            if pending and os.path.exists(os.path.join(applied_dir, flat(slug) + ".json")):
                continue  # applied in an earlier round
            if verified_only and result.get("stage") != "verified":
                waiting.append(slug)
                continue  # a second reviewer has not confirmed this result yet
            text = open(os.path.join(OUT, slug + ".md"), encoding="utf-8").read()
            errors = check_shape(result, meta, strict=False) + simulate(text, result)[1]
            if errors:
                bad.append(f"{slug}: " + "; ".join(errors[:3]))
                continue
            old_flag = meta.get("Flag", "")
            new_flag = RESULT_FLAGS[result["flag"]]
            in_quarantine = slug.startswith("quarantine/") and slug != "quarantine/index"
            if in_quarantine:
                new_flag = "⚑ Red"  # a quarantined page stays Red (CLAUDE.md)
            quarantine = result.get("recommend") == "quarantine" and not slug.startswith("quarantine/")
            change = {"slug": slug, "page_id": meta["page_id"]}
            # Enterprise Builds and legacy pages are read by a cheaper model: its edits that change what a page
            # says (correctness, ui, structure) are applied only once a second reviewer has confirmed them.
            second_look = nav_of(meta).startswith(("30-enterprise-builds/", "40-decision-control/", "quarantine/")) and result.get("stage") != "verified"
            held = [e for e in result.get("edits") or [] if second_look and e.get("category") in ("correctness", "ui", "structure")]
            if held:
                result = dict(result, edits=[e for e in result["edits"] if e not in held])
                result["open_items"] = list(result.get("open_items") or []) + [
                    {"kind": "polish", "text": f"Proposed, not applied (no second reviewer confirmed it): {e.get('why', '').strip()}"} for e in held
                ]
                if result["flag"] == "green":
                    result["flag"] = "review"
                new_flag = RESULT_FLAGS[result["flag"]]
                unverified.append(f"{slug} ({len(held)})")
            edits = [{k: e[k] for k in ("old_str", "new_str", "replace_all", "category", "why") if k in e} for e in result.get("edits") or []]
            after_edits = simulate(text, result)[0]
            callout_edit, callout_top = callout_change(nav_of(meta), meta.get("Status", ""), after_edits, new_flag, result.get("open_items") or [])
            if callout_edit:
                edits.append(callout_edit)
            if edits:
                change["edits"] = edits
            if result.get("insert_top") or callout_top:
                change["insert_top"] = result.get("insert_top") or callout_top
            images = [{"index": i["index"], "file": i["file"], **({"caption": i["caption"]} if i.get("caption") else {})} for i in result.get("images") or [] if i.get("file")]
            # An image entry with a caption and no file only sets the alt text.
            have = [str(m.get("caption") or "").strip() for m in meta.get("images") or []]
            images += [
                {"index": i["index"], "caption": i["caption"].strip()}
                for i in result.get("images") or []
                if not i.get("file") and str(i.get("caption") or "").strip() and i["index"] < len(have) and i["caption"].strip() != have[i["index"]]
            ]
            if images:
                change["images"] = images
            props = dict(result.get("props") or {})
            props.update({"Flag": new_flag, "Reviewed on": date, "Reviewed by": "reviewer"})
            change["props"] = props
            created = {c["id"].replace("-", ""): c["created"][:10] for c in meta.get("comments", [])}
            resolved = sorted({created[r["id"].replace("-", "")] for r in result.get("resolved_comments") or [] if isinstance(r, dict) and r.get("id", "").replace("-", "") in created})
            change["comment"] = compose_comment(result, date, old_flag, new_flag, quarantine, resolved, label)
            with open(os.path.join(CHANGES, flat(slug) + ".json"), "w", encoding="utf-8") as f:
                json.dump(change, f, indent=1, ensure_ascii=False)
            kinds = {k: sum(1 for i in result.get("open_items") or [] if i["kind"] == k) for k in OPEN_KINDS}
            rows.append(
                {
                    "slug": slug,
                    "status": meta.get("Status", ""),
                    "was": old_flag,
                    "now": new_flag,
                    "edits": len(result.get("edits") or []),
                    "images_replaced": sum(1 for i in images if i.get("file")),
                    "alt_texts": sum(1 for i in images if not i.get("file")),
                    "open": kinds,
                    "recommend": result.get("recommend", "keep"),
                    "merge_with": result.get("merge_with", ""),
                    "reason": result.get("recommend_reason", ""),
                    "summary": result["summary"],
                    "resolved_comments": result.get("resolved_comments") or [],
                }
            )
    outcome_path = os.path.join(ROOT, ".blume", "review", "outcome.json")
    earlier = []
    if pending and os.path.exists(outcome_path):
        composed = {r["slug"] for r in rows}
        earlier = [r for r in json.load(open(outcome_path, encoding="utf-8")) if r["slug"] not in composed]
    with open(outcome_path, "w", encoding="utf-8") as f:
        json.dump(earlier + rows, f, indent=1, ensure_ascii=False)
    if earlier:
        print(f"outcome.json keeps {len(earlier)} pages applied in earlier rounds; the figures below are this round's")
    count = lambda flag: sum(1 for r in rows if r["now"] == flag)
    print(f"{len(rows)} change sets -> {os.path.relpath(CHANGES, ROOT)}/ and outcome.json")
    print(f"flags after the review: {count('⚑ Green')} Green, {count('⚑ Review')} Review, {count('⚑ Red')} Red")
    print(f"edits: {sum(r['edits'] for r in rows)} on {sum(1 for r in rows if r['edits'])} pages; screenshots replaced: {sum(r['images_replaced'] for r in rows)}")
    print("open items: " + ", ".join(f"{sum(r['open'][k] for r in rows)} {k}" for k in OPEN_KINDS))
    for label, key in (("quarantine", "quarantine"), ("merge", "merge")):
        picked = [r for r in rows if r["recommend"] == key]
        if picked:
            print(f"recommended to {label} ({len(picked)}):")
            for r in picked:
                print(f"  {r['slug']}" + (f" -> {r['merge_with']}" if r["merge_with"] else "") + f": {r['reason'][:150]}")
    if unverified:
        print(f"risky edits held back for want of a second reviewer, on {len(unverified)} pages: " + ", ".join(unverified[:20]))
    if waiting:
        print(f"reviewed but not confirmed by a second reviewer, not composed ({len(waiting)}): " + ", ".join(waiting[:12]) + (" ..." if len(waiting) > 12 else ""))
    if missing:
        print(f"no result yet for {len(missing)} pages: " + ", ".join(missing[:12]) + (" ..." if len(missing) > 12 else ""))
    if bad:
        print(f"results that fail the check ({len(bad)}), not composed:")
        for b in bad:
            print("  - " + b[:300])
    return 1 if bad else 0


TRACKER = "3e9abc1d8c6481dcb8f2f38bf3accbef"


def option(args, name, default=None):
    return args[args.index(name) + 1] if name in args and args.index(name) + 1 < len(args) else default


def dump_meta(slug):
    path = os.path.join(OUT, slug + ".json")
    if not os.path.exists(path):
        sys.exit(f"error: no dump for {slug}: run `scripts/review-notion.py dump` first")
    return json.load(open(path, encoding="utf-8"))


def all_dump_meta():
    for dirpath, _, files in os.walk(OUT):
        for name in sorted(files):
            if name.endswith(".json"):
                yield json.load(open(os.path.join(dirpath, name), encoding="utf-8"))


def links_to(text, page_id):
    """Markdown links and page mentions in `text` that point at the page, as (whole match, link text)."""
    pid = page_id.replace("-", "")
    dashed = f"{pid[:8]}-{pid[8:12]}-{pid[12:16]}-{pid[16:20]}-{pid[20:]}"
    target = f"(?:{pid}|{dashed})"
    found = []
    for m in re.finditer(r"\[((?:[^\]\\]|\\.)*)\]\(([^)\s]*" + target + r"[^)\s]*)\)", text):
        if not text[max(0, m.start() - 1) : m.start()] == "!":
            found.append((m.group(0), m.group(1)))
    for m in re.finditer(r'<mention-page url="[^"]*' + target + r'[^"]*">(.*?)</mention-page>', text):
        found.append((m.group(0), m.group(1)))
    for m in re.finditer(r'<mention-page url="[^"]*' + target + r'[^"]*"\s*/>', text):
        found.append((m.group(0), ""))
    return found


def cmd_quarantine(args):
    dry = "--dry-run" in args
    slug = args[0].strip("/")
    headline, why, back = option(args, "--headline"), option(args, "--why"), option(args, "--back")
    redirect = option(args, "--redirect-to")
    date = option(args, "--date", time.strftime("%Y-%m-%d"))
    if not (headline and why and back):
        sys.exit("error: --headline, --why and --back are required (CLAUDE.md: say why, what would bring it back, who decides)")
    if slug.startswith("quarantine/"):
        sys.exit("error: the page is already quarantined")
    meta = dump_meta(slug)
    published = meta.get("Status") == "Published"
    if published and not redirect:
        sys.exit("error: a Published page needs --redirect-to (the page that replaces it, or its section index)")
    text, _, _ = markdown(meta["page_id"])
    old_path = re.sub(r"(^|/)index$", "", slug)
    body = f"**🚩 Quarantined on {date}: {headline.rstrip('.')}.** Why: {why.rstrip('.')}. What would bring it back: {back.rstrip('.')}. Decision: Julio. Until then this page is a Draft, hidden from every build but `blume dev`, and no Published page may link to it."
    if published:
        body += f" Its old address, /docs/{old_path}, redirects to /docs/{re.sub(r'(^|/)index$', '', redirect.strip('/'))}."
    change = {
        "slug": slug,
        "page_id": meta["page_id"],
        "edits": [],
        "insert_top": f'<callout icon="🚩" color="red_bg">\n\t{body}\n</callout>',
        # Both the address and the place in the sidebar move under quarantine/ (lib/dev-only-sections.ts reads the Nav path).
        "props": {"Section": "Quarantine", "Status": "Draft", "Flag": "⚑ Red", "Slug": "quarantine/" + slug, "Nav path": "quarantine/" + nav_of(meta), "Review #": None},
        "comment": f"{date}: moved to Quarantine (full site review). {headline.rstrip('.')}. Why: {why.rstrip('.')}. What would bring it back: {back.rstrip('.')}. Was {meta.get('Status')}, Section {meta.get('Section')}, slug {slug}, Nav path {nav_of(meta)}"
        + (f"; /docs/{old_path} now redirects to /docs/{re.sub(r'(^|/)index$', '', redirect.strip('/'))}." if published else "."),
    }
    existing = TOP_FLAG.match(text)
    if existing:
        change["edits"].append({"old_str": existing.group(0), "new_str": "", "category": "structure", "why": "red-flag callout replaced by the quarantine notice"})
    _, done, failed = apply_one(change, dry)
    print(f"{slug}: {'would apply' if dry else 'applied'} {done} step(s)" + (f", {len(failed)} FAILED: {failed}" if failed else ""))
    if published:
        print(f'301 for blume.config.ts redirects:  {{ from: "/{old_path}", to: "/{re.sub(r"(^|/)index$", "", redirect.strip("/"))}" }},')
    linking = [m for m in all_dump_meta() if m["slug"] != slug and os.path.exists(os.path.join(OUT, m["slug"] + ".md")) and links_to(open(os.path.join(OUT, m["slug"] + ".md"), encoding="utf-8").read(), meta["page_id"])]
    live = [m["slug"] for m in linking if m.get("Status") == "Published"]
    if live:
        print(f"Published pages that link to it ({len(live)}), run `scripts/review-notion.py unlink {slug}`: " + ", ".join(live))
    drafts = [m["slug"] for m in linking if m.get("Status") != "Published"]
    if drafts:
        print(f"Draft pages that link to it ({len(drafts)}): " + ", ".join(drafts))
    return 1 if failed else 0


def cmd_unlink(args):
    dry = "--dry-run" in args
    slug = args[0].strip("/")
    target = dump_meta(slug)
    date = time.strftime("%Y-%m-%d")
    total = 0
    for meta in all_dump_meta():
        if meta["slug"] == slug or meta.get("Status") != "Published":
            continue
        local = os.path.join(OUT, meta["slug"] + ".md")
        if not os.path.exists(local) or not links_to(open(local, encoding="utf-8").read(), target["page_id"]):
            continue
        text, _, _ = markdown(meta["page_id"])  # the page as it is now, after any applied edits
        found = links_to(text, target["page_id"])
        if not found:
            continue
        edits, seen = [], set()
        for whole, label in found:
            if whole in seen:
                continue
            seen.add(whole)
            edits.append({"old_str": whole, "new_str": label or (target.get("Name") or slug), "replace_all": text.count(whole) > 1, "category": "link", "why": f"unlinked: {slug} is not Published"})
        labels = ", ".join(f'"{label}"' for _, label in found[:8])
        change = {
            "slug": meta["slug"],
            "page_id": meta["page_id"],
            "edits": edits,
            "comment": f"{date}: unlinked {len(found)} link(s) to \"{target.get('Name') or slug}\" ({slug}), which was moved to Quarantine, because a Published page must not link to it. Text kept: {labels}. Restore the links when that page is Published again.",
        }
        _, done, failed = apply_one(change, dry)
        total += len(found)
        print(f"{meta['slug']}: {len(found)} link(s) {'would be' if dry else ''} unlinked" + (f", FAILED: {failed}" if failed else ""))
    print(f"{total} link(s) to {slug} on Published pages" + (" (dry run)" if dry else ""))
    return 0


def cmd_vars(args):
    do = "--apply" in args
    if not env().get("NOTION_VARS_DB_ID"):
        sys.exit("error: NOTION_VARS_DB_ID is not set")
    used = {}
    for meta in all_dump_meta():
        text = open(os.path.join(OUT, meta["slug"] + ".md"), encoding="utf-8").read().replace("\\", "")
        for key in set(re.findall(r"\{\{\s*(ALETYX_[A-Z0-9_]+)\s*\}\}", text)):
            used.setdefault(key, {})[meta["page_id"]] = meta["slug"]
    db = api("GET", "/databases/" + env()["NOTION_VARS_DB_ID"])
    rows = api("POST", f"/data_sources/{db['data_sources'][0]['id']}/query", {"page_size": 100})["results"]
    known, changed = set(), 0
    for row in sorted(rows, key=lambda r: plain(r["properties"]["Key"]["title"])):
        key = plain(row["properties"]["Key"]["title"]).strip()
        if not key:
            continue
        known.add(key)
        prop = row["properties"]["References"]
        current = [r["id"].replace("-", "") for r in prop["relation"]]
        if prop.get("has_more"):
            current, cursor = [], None
            while True:
                res = api("GET", f"/pages/{row['id']}/properties/{prop['id']}?page_size=100" + (f"&start_cursor={cursor}" if cursor else ""))
                current += [r["relation"]["id"].replace("-", "") for r in res["results"]]
                cursor = res.get("next_cursor") if res.get("has_more") else None
                if not cursor:
                    break
        want = used.get(key, {})
        add, drop = sorted(set(want) - set(current)), sorted(set(current) - set(want))
        note = "" if want else "  (no page uses it: delete the row only after checking, CLAUDE.md)"
        print(f"{key}: used by {len(want)} page(s), References has {len(current)}" + (f", +{len(add)} -{len(drop)}" if add or drop else ", in step") + note)
        if (add or drop) and do:
            if len(want) > 100:
                print(f"    not updated: {len(want)} pages is more than one request can set (100)")
                continue
            api("PATCH", "/pages/" + row["id"], {"properties": {"References": {"relation": [{"id": pid} for pid in sorted(want)]}}})
            changed += 1
            log({"slug": "(doc variables)", "step": "references", "ok": True, "key": key, "added": [want[p] for p in add], "removed": drop})
    unknown = sorted(set(used) - known)
    if unknown:
        print("used in pages but not in the Doc Variables database (the build fails): " + ", ".join(f"{k} ({', '.join(sorted(used[k].values())[:3])})" for k in unknown))
    print(f"{changed} row(s) updated" if do else "dry run: pass --apply to set References")
    return 1 if unknown else 0


def cmd_changelog(args):
    entry = " ".join(a for a in args if not a.startswith("--")).strip()
    if not entry:
        sys.exit("error: give the entry text")
    for pattern, message in RULES[:3]:
        if pattern.search(entry):
            sys.exit(f"error: the entry has a {message}")
    page = env().get("NOTION_TRACKER_ID", TRACKER)
    line = f"- {time.strftime('%Y-%m-%d')}: {entry}"
    if "--dry-run" in args:
        print(line)
        return 0
    api("PATCH", f"/pages/{page}/markdown", {"type": "insert_content", "insert_content": {"content": line, "after": "## Changelog"}})
    text, _, _ = markdown(page)
    ok = text.split("## Changelog", 1)[-1].lstrip().startswith(line[:60])
    print("added to the tracker Changelog" if ok else "WARNING: the entry is not the first line under ## Changelog: check the tracker")
    log({"slug": "(tracker)", "step": "changelog", "ok": ok, "text": line})
    return 0 if ok else 1


def cmd_selftest(_args):
    db = api("GET", "/databases/" + env()["NOTION_DB_ID"])
    source = db["data_sources"][0]["id"]
    page = api(
        "POST",
        "/pages",
        {
            "parent": {"type": "data_source_id", "data_source_id": source},
            "properties": {"Name": {"title": rich("zz review-notion selftest (safe to delete)")}, "Status": {"select": {"name": "Draft"}}},
            "children": [
                {"object": "block", "type": "paragraph", "paragraph": {"rich_text": rich("Alpha paragraph to edit.")}},
                {"object": "block", "type": "paragraph", "paragraph": {"rich_text": rich("Beta paragraph to delete.")}},
                {"object": "block", "type": "image", "image": {"type": "external", "external": {"url": "https://aletyx.ai/favicon.svg"}}},
            ],
        },
    )
    pid = page["id"]
    png = os.path.join(ROOT, ".blume", "review", "selftest.png")
    os.makedirs(os.path.dirname(png), exist_ok=True)
    import base64

    open(png, "wb").write(base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="))
    change = {
        "page_id": pid,
        "edits": [
            {"old_str": "Alpha paragraph to edit.", "new_str": "Alpha paragraph, edited."},
            {"old_str": "Beta paragraph to delete.\n", "new_str": ""},
            {"old_str": "This text is not on the page", "new_str": "x"},
        ],
        "insert_top": '<callout icon="🚩" color="red_bg">\n\t**Selftest.** Inserted at the top.\n</callout>',
        "images": [{"index": 0, "file": png, "caption": "Selftest image"}],
        "props": {"Flag": "⚑ Review", "Review reason": "selftest", "Reviewed on": time.strftime("%Y-%m-%d")},
        "comment": "Selftest comment.",
    }
    try:
        slug, done, failed = apply_one(change, False)
        text, _, _ = markdown(pid)
        blocks = image_blocks(pid)
        checks = {
            "edit applied": "Alpha paragraph, edited." in text,
            "deletion applied": "Beta paragraph" not in text,
            "missing old_str reported": any("not found" in f for f in failed) and len(failed) == 1,
            "callout inserted first": text.lstrip().startswith("<callout"),
            "image replaced": bool(blocks) and blocks[0]["source"] == "file" and blocks[0]["caption"] == "Selftest image",
            "comment posted": any(c["text"] == "Selftest comment." for c in comments(pid)),
            "properties set": prop_value(api("GET", "/pages/" + pid)["properties"]["Flag"]) == "⚑ Review",
        }
    finally:
        api("PATCH", "/pages/" + pid, {"in_trash": True})
        os.remove(png)
    for name, ok in checks.items():
        print(("ok    " if ok else "FAIL  ") + name)
    print("scratch page moved to the trash")
    return 0 if all(checks.values()) else 1


def main():
    args = sys.argv[1:]
    commands = {
        "dump": cmd_dump, "show": cmd_show, "check": cmd_check, "preview": cmd_preview, "compose": cmd_compose, "apply": cmd_apply, "verify": cmd_verify,
        "quarantine": cmd_quarantine, "unlink": cmd_unlink, "vars": cmd_vars, "changelog": cmd_changelog, "selftest": cmd_selftest,
    }
    if not args or args[0] in ("-h", "--help") or args[0] not in commands:
        print(__doc__)
        return 0 if args and args[0] in ("-h", "--help") else 2
    need = {"show": 1, "check": 2, "preview": 2, "apply": 1, "verify": 1, "quarantine": 1, "unlink": 1, "changelog": 1}.get(args[0], 0)
    if len(args) - 1 < need:
        print(__doc__)
        return 2
    return commands[args[0]](args[1:])


if __name__ == "__main__":
    sys.exit(main())
