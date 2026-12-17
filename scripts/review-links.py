#!/usr/bin/env python3
"""review-links.py: check every link and image on every page the dev server serves.

Crawls `blume dev` from the docs root, following every link between docs pages
(navigation and page text), so the page list is "everything a reader can reach".
On each page it checks, inside the article only:

  - docs links: the target page loads, and a #section exists on it;
  - external links: the target answers (each URL is fetched once), and the link
    opens in a new tab;
  - images, videos and embeds: the file loads;
  - the link rules in CLAUDE.md: a Published page must not link to a Draft or
    quarantined page, only the allowed pages link into the legacy /dc section,
    and no page links to or names a staging address or the old docs site.

It also reports inventory pages the crawl never reached, and pages the crawl
reached that are not in the inventory. It reads only; nothing is changed.

Unlike links-check.sh (which checks a production build in dist/), this runs
against the dev server, so it sees Draft and quarantined pages too.

Usage: scripts/review-links.py [--out FILE] [--no-external] [--only SLUG ...]
  --out FILE     where to write the JSON (default: .blume/review/links.json)
  --no-external  skip the external link fetches (fast pass)
  --only SLUG    check only these pages (still crawls to learn the page list)

Needs: `blume dev` on $HOST:$PORT (default 127.0.0.1:4321) and, for the
Published/Draft rules, .blume/review/inventory.json from review-inventory.py.
"""

import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from urllib.parse import unquote, urldefrag, urljoin, urlsplit

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOST = os.environ.get("HOST", "127.0.0.1")
PORT = os.environ.get("PORT", "4321")
ORIGIN = f"http://{HOST}:{PORT}"
BASE = "/docs"
UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
SITE_ORIGINS = {"aletyx.ai", "www.aletyx.ai"}
# Hosts that must never appear in a page: staging and test deployments (anything on aletyx.services
# that is not a published product endpoint: the Maven repositories and container registries), and the
# retired docs site.
STAGING = re.compile(r"(?<![\w.-])(?!maven|registry)[\w-]+(?:\.[\w-]+)*\.aletyx\.services\b", re.I)
OLD_DOCS = re.compile(r"\bdocs\.aletyx\.ai\b", re.I)
# Addresses on the reader's own machine: fine in a tutorial, never fetched, listed as notes.
LOCAL = re.compile(r"^https?://(localhost|127\.0\.0\.1|0\.0\.0\.0|\[::1\]|host\.docker\.internal)(:\d+)?(/|$)", re.I)
# Sites that refuse scripted requests: a 4xx from them says nothing about the link.
BOT_BLOCKED = {401, 403, 405, 406, 409, 429, 999}
# URLs written out in text or code blocks (not links). Placeholders and example hosts are skipped.
BARE_URL = re.compile(r"https?://[^\s\"'<>`\\)\]}]+")
PLACEHOLDER = re.compile(
    r"[<>{}$*\[\]]|\.\.\.|example\.(com|org|net)|your[-_.]?(org|company|domain|host|server|cluster|registry|bucket|app|name)?[-_./]"
    r"|my[-_.]?(company|org|host|domain|server|cluster|registry|bucket|app)|\bhost(name)?\b|%7B"
    r"|\.(svc|cluster\.local|internal|local|lan|test|invalid)\b|cluster-url|\bx{2,}\b|XX-XX"
    # XML namespaces look like URLs and are not meant to be opened.
    r"|w3\.org/(19|20)\d\d/|maven\.apache\.org/(POM|SETTINGS|xsd)|omg\.org/spec/|/xsd/|kiegroup/drools/kie-dmn/_|/schema/|\.xsd$",
    re.I,
)
# The only pages outside the legacy Decision Control section that may link into it (CLAUDE.md), by Nav path.
DC_ENTRY_POINTS = {"index", "10-platform/05-faq/decision-control"}
LEGACY, QUARANTINE = "40-decision-control/", "quarantine/"
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}


class Page(HTMLParser):
    """Collects the article's links and media, every id on the page, and every docs link (for the crawl)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ids = set()
        self.all_hrefs = []
        self.links = []  # {href, text, target, in_code}
        self.media = []  # {src, tag, alt}
        self.text = []
        self.depth = 0  # > 0 inside <article>
        self.code = 0
        self.open_link = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get("id"):
            self.ids.add(a["id"])
        if tag == "a" and a.get("name"):
            self.ids.add(a["name"])
        if tag == "a" and a.get("href"):
            self.all_hrefs.append(a["href"])
        if self.depth:
            if tag not in VOID:
                self.depth += 1
            if tag in ("pre", "code"):
                self.code += 1
            if tag == "a" and a.get("href") is not None:
                self.open_link = {"href": a["href"], "text": "", "target": a.get("target", ""), "in_code": self.code > 0}
            elif tag in ("img", "video", "source", "iframe", "audio", "embed") and a.get("src"):
                self.media.append({"src": a["src"], "tag": tag, "alt": a.get("alt", "")})
        elif tag == "article":
            self.depth = 1

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if self.depth and tag not in VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if not self.depth or tag in VOID:
            return
        if tag in ("pre", "code"):
            self.code = max(0, self.code - 1)
        if tag == "a" and self.open_link is not None:
            self.open_link["text"] = " ".join(self.open_link["text"].split())[:120]
            self.links.append(self.open_link)
            self.open_link = None
        self.depth -= 1

    def handle_data(self, data):
        if self.depth:
            self.text.append(data)
            if self.open_link is not None:
                self.open_link["text"] += data


def get(url, timeout=25, method="GET"):
    """Returns (status, final_url, content_type, body-or-None). Status 0 means no answer."""
    req = urllib.request.Request(url, method=method, headers={"User-Agent": UA, "Accept": "*/*", "Accept-Language": "en"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as res:
            body = res.read() if method == "GET" else b""
            return res.status, res.geturl(), res.headers.get("Content-Type", ""), body
    except urllib.error.HTTPError as e:
        return e.code, e.geturl() or url, e.headers.get("Content-Type", "") if e.headers else "", None
    except Exception as e:  # DNS failure, refused, timeout, TLS
        return 0, url, type(e).__name__ + ": " + str(e)[:80], None


def docs_path(url):
    """The docs path (no base, no trailing slash) of an internal URL, else None."""
    parts = urlsplit(url)
    if parts.netloc and parts.netloc not in SITE_ORIGINS and parts.netloc != f"{HOST}:{PORT}":
        return None
    path = unquote(parts.path)
    if path != BASE and not path.startswith(BASE + "/"):
        return None
    return path[len(BASE):].strip("/")


def bare_urls(page):
    """URLs the page shows as text or in code, that are not themselves link targets."""
    linked = {urldefrag(l["href"])[0].rstrip("/") for l in page.links}
    found = set()
    for raw in BARE_URL.findall(" ".join(page.text)):
        u = urldefrag(raw.rstrip(".,;:!?'\""))[0]
        if not u or u.rstrip("/") in linked or LOCAL.match(u) or PLACEHOLDER.search(u) or docs_path(u) is not None:
            continue
        if "." not in urlsplit(u).netloc:
            continue
        found.add(u)
    return sorted(found)


def main():
    args = sys.argv[1:]
    if "-h" in args or "--help" in args:
        print(__doc__)
        return 0
    out = os.path.join(ROOT, ".blume", "review", "links.json")
    if "--out" in args:
        out = args[args.index("--out") + 1]
    external_on = "--no-external" not in args
    only = set()
    if "--only" in args:
        only = {a.strip("/") for a in args[args.index("--only") + 1 :] if not a.startswith("--")}

    inventory = {}
    inv_path = os.path.join(ROOT, ".blume", "review", "inventory.json")
    if os.path.exists(inv_path):
        for row in json.load(open(inv_path, encoding="utf-8")):
            inventory[re.sub(r"(^|/)index$", "", row["slug"])] = row
    else:
        print("note: no inventory.json, so the Published/Draft rules are skipped (run scripts/review-inventory.py)", file=sys.stderr)

    # 1. Crawl: every docs page reachable from the root.
    pages, queue, seen = {}, [""], {""}
    not_pages = {}
    while queue:
        path = queue.pop(0)
        url = ORIGIN + BASE + ("/" + path if path else "")
        status, final, ctype, body = get(url)
        if status != 200 or "html" not in ctype:
            not_pages[path] = status
            continue
        page = Page()
        page.feed(body.decode("utf-8", "replace"))
        pages[path] = page
        for href in page.all_hrefs:
            target = docs_path(urljoin(url, urldefrag(href)[0]))
            if target is None or target in seen or re.search(r"\.[a-z0-9]{2,5}$", target):
                continue
            seen.add(target)
            queue.append(target)
    if not pages:
        print(f"error: no page at {ORIGIN}{BASE}. Is `blume dev` running? (scripts/dev.sh)", file=sys.stderr)
        return 1

    # 2. External URLs, fetched once each, a few at a time and one at a time per host.
    external = {}
    if external_on:
        urls = set()
        for path, page in pages.items():
            if only and path not in only:
                continue
            for link in page.links:
                href = urljoin(ORIGIN + BASE + "/" + path, link["href"])
                if href.startswith("http") and docs_path(href) is None and not LOCAL.match(href):
                    urls.add(urldefrag(href)[0])
            for m in page.media:
                src = urljoin(ORIGIN + BASE + "/" + path, m["src"])
                if src.startswith("http") and not src.startswith(ORIGIN):
                    urls.add(src)
            for u in bare_urls(page):
                urls.add(u)
        host_locks = defaultdict(threading.Lock)

        def check(u):
            with host_locks[urlsplit(u).netloc]:
                status, final, ctype, _ = get(u, timeout=30)
                if status == 0 or status >= 500:  # one retry for a flaky answer
                    time.sleep(2)
                    status, final, ctype, _ = get(u, timeout=45)
                time.sleep(0.3)
            return u, {"status": status, "final": final, "note": ctype if status == 0 else ""}

        with ThreadPoolExecutor(max_workers=12) as pool:
            for u, res in pool.map(check, sorted(urls)):
                external[u] = res

    # 3. Judge every link.
    report, counts = [], defaultdict(int)
    media_cache = {}
    for path in sorted(pages):
        if only and path not in only:
            continue
        page = pages[path]
        row = inventory.get(path, {})
        published = row.get("status") == "Published"
        # Sections are read off the Nav path (the place in the sidebar): addresses carry no product.
        nav = row.get("nav") or row.get("slug") or path
        in_dc = nav.startswith(LEGACY)
        in_quarantine = nav.startswith(QUARANTINE) or path == "quarantine" or path.startswith("quarantine/")
        url = ORIGIN + BASE + ("/" + path if path else "")
        problems, links, notes = [], [], []

        def problem(kind, detail, href="", text=""):
            problems.append({"kind": kind, "detail": detail, "href": href, "text": text})
            counts[kind] += 1

        for link in page.links:
            href = link["href"].strip()
            if not href or href.startswith(("mailto:", "tel:", "javascript:", "data:")):
                continue
            absolute = urljoin(url, href)
            target = docs_path(absolute)
            fragment = unquote(urlsplit(absolute).fragment)
            entry = {"href": href, "text": link["text"]}
            if target is not None:
                entry["kind"] = "docs"
                target_page = pages.get(target)
                if target_page is None:
                    problem("broken-docs-link", f"/docs/{target} answers {not_pages.get(target, 'not found')}", href, link["text"])
                else:
                    if fragment and fragment not in target_page.ids:
                        problem("missing-anchor", f"no #{fragment} on /docs/{target}", href, link["text"])
                    trow = inventory.get(target, {})
                    t_nav = trow.get("nav") or trow.get("slug") or target
                    t_quarantine = t_nav.startswith(QUARANTINE) or target == "quarantine" or target.startswith("quarantine/")
                    t_dc = t_nav.startswith(LEGACY)
                    if published and trow and trow.get("status") != "Published":
                        problem("published-links-to-draft", f"/docs/{target} is {trow.get('status') or 'not Published'}: this link 404s in production", href, link["text"])
                    elif t_quarantine and not in_quarantine:
                        problem("links-to-quarantine", f"/docs/{target} is quarantined", href, link["text"])
                    if t_dc and not in_dc and not in_quarantine and nav not in DC_ENTRY_POINTS:
                        problem("links-into-legacy-dc", f"/docs/{target}: only the index page and the Decision Control FAQ item link into the legacy Decision Control section", href, link["text"])
            elif LOCAL.match(absolute):
                entry["kind"] = "local"
                notes.append({"kind": "local-address-link", "detail": "works only on the reader's machine", "href": href, "text": link["text"]})
            elif absolute.startswith("http"):
                entry["kind"] = "external"
                bare = urldefrag(absolute)[0]
                if STAGING.search(absolute):
                    problem("staging-address", "links to a staging or test address", href, link["text"])
                elif OLD_DOCS.search(absolute):
                    problem("old-docs-site", "links to docs.aletyx.ai, the retired docs site", href, link["text"])
                if re.search(r"notion\.(so|com)", urlsplit(absolute).netloc):
                    problem("notion-link", "a Notion link the build did not turn into a docs link", href, link["text"])
                if link["target"] != "_blank" and not link["in_code"]:
                    problem("external-same-tab", "external link does not open in a new tab", href, link["text"])
                res = external.get(bare)
                if res:
                    entry["status"], entry["final"] = res["status"], res["final"]
                    if res["status"] == 0:
                        problem("external-no-answer", res["note"] or "no answer", href, link["text"])
                    elif res["status"] in BOT_BLOCKED:
                        problem("external-check-by-hand", f"HTTP {res['status']}: the site refuses scripted requests, open it in a browser", href, link["text"])
                    elif res["status"] >= 400:
                        problem("broken-external-link", f"HTTP {res['status']}", href, link["text"])
                    elif urlsplit(res["final"]).netloc != urlsplit(bare).netloc or urlsplit(res["final"]).path.rstrip("/") != urlsplit(bare).path.rstrip("/"):
                        entry["redirected"] = True
                        if urlsplit(bare).path.strip("/") and not urlsplit(res["final"]).path.strip("/"):
                            problem("external-redirects-to-home", "the page is gone: it now lands on " + res["final"], href, link["text"])
                        else:
                            notes.append({"kind": "external-redirect", "detail": "now at " + res["final"], "href": href, "text": link["text"]})
            else:
                entry["kind"] = "other"
                problem("odd-link", "neither a docs link nor an http link", href, link["text"])
            links.append(entry)

        for m in page.media:
            src = urljoin(url, m["src"])
            if src.startswith(ORIGIN):
                if src not in media_cache:
                    status, _, ctype, body = get(src)
                    media_cache[src] = (status, ctype, len(body or b""))
                status, ctype, size = media_cache[src]
                if status != 200 or size == 0:
                    problem("broken-image", f"HTTP {status}, {size} bytes", m["src"], m["alt"][:80])
            elif src.startswith("http"):
                res = external.get(src)
                host = urlsplit(src).netloc
                if m["tag"] == "img":
                    problem("image-on-another-site", f"image served from {host}: upload it to Notion", m["src"], m["alt"][:80])
                if res and (res["status"] == 0 or (res["status"] >= 400 and res["status"] not in BOT_BLOCKED)):
                    problem("broken-media", f"HTTP {res['status']}", m["src"], m["alt"][:80])
            if m["tag"] == "img" and not m["alt"].strip():
                problem("image-without-alt", "no alt text (the Notion caption becomes the alt text)", m["src"])

        for u in bare_urls(page):
            res = external.get(u)
            if STAGING.search(u) or not res:
                continue
            if res["status"] == 0:
                notes.append({"kind": "written-url-no-answer", "detail": res["note"] or "no answer", "href": u, "text": ""})
            elif res["status"] >= 400:
                notes.append({"kind": "written-url-http-error", "detail": f"HTTP {res['status']} (may be right for an API or a private repository: judge in context)", "href": u, "text": ""})
            elif urlsplit(res["final"]).netloc != urlsplit(u).netloc:
                notes.append({"kind": "written-url-redirect", "detail": "now at " + res["final"], "href": u, "text": ""})

        text = " ".join(page.text)
        for match in sorted(set(STAGING.findall(text))):
            problem("staging-address-in-text", f"the page names {match}")
        for match in sorted(set(OLD_DOCS.findall(text))):
            problem("old-docs-site-in-text", f"the page names {match}")

        report.append(
            {
                "path": path,
                "slug": row.get("slug", path or "index"),
                "url": url,
                "status": row.get("status", ""),
                "links": links,
                "media": len(page.media),
                "problems": problems,
                "notes": notes,
            }
        )

    reached = set(pages)
    unreached = sorted(p for p in inventory if p not in reached)
    unlisted = sorted(p for p in reached if inventory and p not in inventory)
    result = {
        "root": ORIGIN + BASE,
        "pages_reached": len(pages),
        "inventory_pages_not_reached": unreached,
        "reached_pages_not_in_inventory": unlisted,
        "crawl_non_pages": not_pages,
        "external_urls": external,
        "pages": report,
    }
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=1, ensure_ascii=False)

    checked = sum(len(r["links"]) for r in report)
    print(f"{len(pages)} pages reached from {ORIGIN}{BASE}; {len(report)} checked, {checked} links, {len(external)} external URLs -> {os.path.relpath(out, ROOT)}")
    if unreached:
        print(f"inventory pages the crawl did not reach ({len(unreached)}): " + ", ".join(unreached[:15]))
    if unlisted:
        print(f"reached pages not in the inventory ({len(unlisted)}): " + ", ".join(unlisted[:15]))
    for kind, n in sorted(counts.items(), key=lambda kv: -kv[1]):
        print(f"  {n:>5}  {kind}")
    note_counts = defaultdict(int)
    for r in report:
        for n in r["notes"]:
            note_counts[n["kind"]] += 1
    if note_counts:
        print("notes (to judge in context): " + ", ".join(f"{n} {k}" for k, n in sorted(note_counts.items(), key=lambda kv: -kv[1])))
    with_problems = [r for r in report if r["problems"]]
    print(f"{len(with_problems)} pages have at least one problem")
    return 0


if __name__ == "__main__":
    sys.exit(main())
