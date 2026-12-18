#!/usr/bin/env python3
"""review-site.py: save today's copy of the company site, and say what changed since the last copy.

Step 1 of a full site review (REVIEW.md): MESSAGING.md mirrors aletyx.ai, so the
site is read first. This fetches the pages MESSAGING.md is built from, saves
each as readable text (headings, paragraphs, lists, link targets) under
.blume/review/site/, and compares it with the copy that was there before:

  - a page whose text is the same costs one line of output;
  - for a page that changed, the added and removed lines are printed and saved
    to .blume/review/site/changes.diff, so only those need reading.

Reviewers grep the saved copies (.blume/review/site/*.txt) to check a claim
against the site. When nothing changed, MESSAGING.md needs no update.

It also writes .blume/review/site/changes-words.txt: for each page whose main
text changed, each changed line word by word ([-old-]{+new+}), leaving out the
header, the footer and the cookie banner, which change often and say nothing
about the product. Read that file, not changes.diff, to update MESSAGING.md.

It only reads the public site. The previous copies move to
.blume/review/site/prev/ before the new ones are written.

Usage: scripts/review-site.py [--list] [--report] [URL ...]
  --list    print the pages it reads and stop
  --report  fetch nothing: write changes-words.txt again from the copies in prev/
            and the current ones
  URL       read these pages instead of the default list
"""

import difflib
import os
import re
import shutil
import sys
import urllib.request
from html.parser import HTMLParser

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, ".blume", "review", "site")
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
SITE = "https://aletyx.ai"
# The pages MESSAGING.md lists under "Pages read", plus the ones reviewers check claims against.
PAGES = [
    "/",
    "/platform/",
    "/platform/walkthroughs/",
    "/ai-assistant/",
    "/pricing/",
    "/free-trial/",
    "/enterprise-drools/",
    "/enterprise-kogito/",
    "/enterprise-kie-server/",
    "/modernization/",
    "/aletyx-vs-bamoe-vs-apache-kie/",
    "/rhpam-rhdm-end-of-life/",
    "/red-hat-process-automation-manager-alternatives/",
    "/ibm-bamoe-v8-vs-v9/",
    "/mortgage-ai-governance/",
    "/topics/dmn/",
    "/tools-for-community/",
    "/resources/",
    "/training/",
    "/consulting/",
    "/partners/",
    "/about-us/",
    "/contact/",
    "/blog/ai-agents-for-regulated-industries/",
    "/blog/enterprise-harness-executable-business-logic/",
    "/blog/is-drools-7-still-supported/",
    "/blog/rhpam-migration-checklist/",
]
SKIP = {"script", "style", "noscript", "svg", "template", "iframe"}
BLOCK = {
    "p", "div", "section", "article", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6", "br", "tr", "td", "th",
    "header", "footer", "nav", "main", "blockquote", "figure", "figcaption", "summary", "details", "button", "a",
}


class Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.skip, self.title, self.in_title, self.meta, self.href = [], 0, "", False, {}, ""

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in SKIP:
            self.skip += 1
            return
        if tag == "title":
            self.in_title = True
        if tag == "meta" and (a.get("name") == "description" or a.get("property") in ("og:title", "og:description")):
            self.meta[a.get("name") or a.get("property")] = a.get("content", "")
        if self.skip:
            return
        if tag in ("h1", "h2", "h3", "h4"):
            self.out.append("\n\n" + "#" * int(tag[1]) + " ")
        elif tag == "li":
            self.out.append("\n- ")
        elif tag in ("nav", "footer", "header"):
            self.out.append(f"\n\n[{tag}]\n")
        elif tag == "a":
            self.out.append(" ")
            self.href = a.get("href", "")
        elif tag in BLOCK:
            self.out.append("\n")
        if tag == "img" and a.get("alt"):
            self.out.append(f"[image: {a['alt']}]")

    def handle_endtag(self, tag):
        if tag in SKIP:
            self.skip = max(0, self.skip - 1)
            return
        if tag == "title":
            self.in_title = False
        if self.skip:
            return
        if tag == "a":
            if self.href and not self.href.startswith(("#", "javascript")):
                self.out.append(f" <{self.href}> ")
            self.href = ""
        elif tag in BLOCK:
            self.out.append("\n")

    def handle_data(self, data):
        if self.in_title:
            self.title += data
        if not self.skip:
            self.out.append(data)


def to_text(html):
    t = Text()
    t.feed(html)
    s = "".join(t.out)
    s = re.sub(r"[ \t\r\f\v]+", " ", s)
    s = re.sub(r" *\n *", "\n", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return t.title.strip(), t.meta, s.strip()


def name_of(url):
    return re.sub(r"[^a-z0-9]+", "-", url.split("://", 1)[1].strip("/").lower()).strip("-") or "home"


def body_of(text):
    """The saved page without its URL/FINAL/TITLE/META lines, for comparing."""
    return text.split("\n\n", 1)[1] if "\n\n" in text else text


def norm(text):
    """Text that changes on every fetch without the page changing: Cloudflare's e-mail obfuscation."""
    return re.sub(r"/cdn-cgi/l/email-protection#[0-9a-f]+", "/cdn-cgi/l/email-protection", text)


def main_lines(text):
    """The TITLE and META lines and the page's main text: no header, footer or cookie banner.

    The main text starts after the header's second "Talk to a founder" link (desktop and mobile menus)
    and ends at the last "[footer]" line (product mock-ups on some pages have footers of their own)."""
    lines = norm(text).split("\n")
    head = [l for l in lines[:4] if l.startswith(("TITLE:", "META:"))]
    cta = [i for i, l in enumerate(lines) if re.match(r"Talk to (a founder|an expert) </", l, re.I)]
    start = cta[1] + 1 if len(cta) >= 2 else 4
    end = len(lines) - 1 - lines[::-1].index("[footer]") if "[footer]" in lines else len(lines)
    return head + [l for l in lines[start:end] if l.strip()]


def word_diff(a, b):
    aw, bw = a.split(), b.split()
    out = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, aw, bw, autojunk=False).get_opcodes():
        if tag == "equal":
            seg = aw[i1:i2]
            out.append(" ".join(seg) if len(seg) <= 10 else " ".join(seg[:5]) + " […] " + " ".join(seg[-5:]))
        else:
            out.append("[-" + " ".join(aw[i1:i2]) + "-]{+" + " ".join(bw[j1:j2]) + "+}")
    return " ".join(out)


def page_changes(old, new):
    """The changed lines of the main text: "~ " a line changed word by word, "- " removed, "+ " added."""
    a, b = main_lines(old), main_lines(new)
    out = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        minus, plus, used = a[i1:i2], b[j1:j2], set()
        for m in minus:
            best, pick = 0.0, None
            for k, p in enumerate(plus):
                if k not in used:
                    ratio = difflib.SequenceMatcher(None, m[:400], p[:400]).ratio()
                    if ratio > best:
                        best, pick = ratio, k
            if pick is not None and best > 0.55:
                used.add(pick)
                out.append("~ " + word_diff(m, plus[pick]))
            else:
                out.append("- " + m)
        out += ["+ " + p for k, p in enumerate(plus) if k not in used]
    return out


def write_report(pairs):
    """pairs: (url, old text, new text). Writes changes-words.txt; returns the pages whose main text changed
    (with their number of changed lines) and the pages that changed only in the header, footer or banner."""
    out, main_changed, chrome_only = [], [], []
    for url, old, new in pairs:
        lines = page_changes(old, new)
        if lines:
            main_changed.append((url, len(lines)))
            out += [f"##### {url}"] + lines + [""]
        else:
            chrome_only.append(url)
    path = os.path.join(OUT, "changes-words.txt")
    if out:
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(out) + "\n")
    elif os.path.exists(path):
        os.remove(path)
    return main_changed, chrome_only, path


def print_report(main_changed, chrome_only, path):
    if main_changed:
        print(f"{len(main_changed)} pages changed in their main text -> {os.path.relpath(path, ROOT)} (word by word; update MESSAGING.md from it):")
        for url, n in main_changed:
            print(f"  {n:4} lines  {url}")
    if chrome_only:
        print(f"{len(chrome_only)} pages changed only in the header, footer or cookie banner: " + ", ".join(u.replace(SITE, "") or "/" for u in chrome_only))
    if not main_changed:
        print("no main text changed: MESSAGING.md needs no update")


def main():
    args = sys.argv[1:]
    if "-h" in args or "--help" in args:
        print(__doc__)
        return 0
    urls = [a for a in args if a.startswith("http")] or [SITE + p for p in PAGES]
    if "--list" in args:
        print("\n".join(urls))
        return 0
    if "--report" in args:
        pairs = []
        for url in urls:
            name = name_of(url) + ".txt"
            before, now = os.path.join(OUT, "prev", name), os.path.join(OUT, name)
            if os.path.exists(before) and os.path.exists(now):
                old, new = open(before, encoding="utf-8").read(), open(now, encoding="utf-8").read()
                if norm(old) != norm(new):
                    pairs.append((url, old, new))
        print_report(*write_report(pairs))
        return 0
    os.makedirs(OUT, exist_ok=True)
    prev = os.path.join(OUT, "prev")
    os.makedirs(prev, exist_ok=True)
    changed, same, new, failed, diff_out, pairs = [], 0, [], [], [], []
    for url in urls:
        path = os.path.join(OUT, name_of(url) + ".txt")
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html"})
            with urllib.request.urlopen(req, timeout=40) as r:
                html, final = r.read().decode("utf-8", "replace"), r.geturl()
        except Exception as e:  # the page is gone, or the site is down
            failed.append(f"{url}: {e}")
            continue
        title, meta, text = to_text(html)
        fresh = f"URL: {url}\nFINAL: {final}\nTITLE: {title}\nMETA: {meta}\n\n{text}\n"
        if os.path.exists(path):
            old = open(path, encoding="utf-8").read()
            if norm(body_of(old)) == norm(body_of(fresh)) and old.split("\n\n", 1)[0] == fresh.split("\n\n", 1)[0]:
                same += 1
                continue
            shutil.copyfile(path, os.path.join(prev, os.path.basename(path)))
            lines = list(difflib.unified_diff(old.split("\n"), fresh.split("\n"), "before " + url, "today " + url, lineterm="", n=1))
            plus = sum(1 for l in lines if l.startswith("+") and not l.startswith("+++"))
            minus = sum(1 for l in lines if l.startswith("-") and not l.startswith("---"))
            changed.append((url, plus, minus))
            diff_out += lines + [""]
            pairs.append((url, old, fresh))
        else:
            new.append(url)
        with open(path, "w", encoding="utf-8") as f:
            f.write(fresh)
    diff_path = os.path.join(OUT, "changes.diff")
    if diff_out:
        with open(diff_path, "w", encoding="utf-8") as f:
            f.write("\n".join(diff_out) + "\n")
    elif os.path.exists(diff_path):
        os.remove(diff_path)
    print(f"{len(urls)} pages read: {same} unchanged, {len(changed)} changed, {len(new)} new, {len(failed)} failed")
    for url, plus, minus in changed:
        print(f"  changed  {url}  (+{plus} / -{minus} lines)")
    for url in new:
        print(f"  new      {url}")
    for f in failed:
        print(f"  FAILED   {f}")
    if diff_out:
        print(f"line diff of everything -> {os.path.relpath(diff_path, ROOT)}")
        print_report(*write_report(pairs))
    else:
        print("the site says what it said at the last copy: MESSAGING.md needs no update")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
