#!/usr/bin/env python3
"""review-lint.py: mechanical checks for writing quality, objectivity, dated wording and rendering, on every page.

A reviewer reads a page for meaning. This script finds, before the reviewer
starts, the places a machine can point at, so no reviewer spends time looking
for them and none is missed:

  wording     filler ("simply", "in order to"), hype ("seamless", "robust"),
              weak link text ("here"), repeated words, first person
  objectivity benefit figures with no visible source ("reduces costs by 40%"),
              promises ("coming soon"), placeholders (TODO, TBD)
  dated       words that age ("currently", "recently", a past year), names the
              product retired, literal version numbers next to the doc variables,
              phrases the company site has dropped
  structure   long sentences and paragraphs, heading problems (duplicate, empty
              section, level jump, mixed case), code blocks with no language,
              images with no alt text, a missing or overlong Description
  rules       em dashes, the banned word, staging addresses, old docs links
  render      what the dev server shows that a reader should not see: Markdown
              or MDX typed as text, an unresolved {{ALETYX_*}} token, an escaped
              character, an empty link or heading

Every hit is a prompt to look, not a verdict: many of these words are right in
context. It only reads. Hits carry the line of the Notion Markdown file
(.blume/review/notion/<slug>.md), where each line is one block.

Reads:  .blume/review/inventory.json, .blume/review/notion/<slug>.md and .json
        (scripts/review-inventory.py and scripts/review-notion.py dump), and,
        for the render checks, each page from the dev server.
Writes: .blume/review/lint.json  {totals, stats, pages: {slug: {hits, stats}}}

Usage: scripts/review-lint.py [--out FILE] [--no-render] [--compare FILE] [--top N]
  --out FILE      where to write the JSON (default: .blume/review/lint.json)
  --no-render     skip the dev server checks (works offline)
  --compare FILE  print each total next to the one in an earlier lint file
                  (copy lint.json before a review to measure what it changed)
  --top N         also print the N pages with the most hits
"""

import json
import os
import re
import sys
import urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REVIEW = os.path.join(ROOT, ".blume", "review")
NOTION = os.path.join(REVIEW, "notion")

I = re.I
# (check, pattern, flags, hint). Run on prose only: code blocks, inline code and URLs are removed first.
WORDING = [
    ("filler", r"\b(simply|just|easily|obviously|of course|basically|actually|really|very|quite|in order to|please note|note that|it is important to note|it should be noted|as you can see|needless to say|as mentioned (above|earlier|before|previously)|it is worth noting|keep in mind that)\b", I,
     "filler: cut it, or say the thing"),
    ("hype", r"\b(best[- ]in[- ]class|state[- ]of[- ]the[- ]art|next[- ]generation|blazing(ly)?|lightning[- ]fast|ultra[- ]fast|unparalleled|unmatched|industry[- ]leading|market[- ]leading|battle[- ]tested|bulletproof|rock[- ]solid|effortless(ly)?|frictionless|turnkey|supercharg\w*|empower\w*|dramatic(ally)?|drastic(ally)?|exponential(ly)?|paradigm shift|holistic|synerg\w+|future[- ]proof\w*|world[- ]class|cutting[- ]edge|seamless\w*|powerful|robust|leverag\w+|unlock\w*|revolution\w+|game[- ]chang\w+|enterprises worldwide|comprehensive|rich set of|a wide (range|variety) of|unprecedented|innovative|sophisticated|superior|optimal|ultimate|truly|incredibl\w+|amazing|stunning)\b", I,
     "hype or unprovable praise: say what it does instead"),
    ("figure", r"(?=[^.\n]*\b(reduc\w+|increas\w+|improv\w+|faster|slower|sav(e|es|ing|ings)|cut(s|ting)?|boost\w*|up to|as much as|more than|less than|fewer|growth|productiv\w+|efficien\w+|accura\w+|ROI|cost|speed\w*|times)\b)[^.\n]*?(\b\d+(\.\d+)?\s?(%|percent\b)|\b\d+(\.\d+)?x\b|\b\d+ times\b)", I,
     "benefit figure: is its source on the page, on aletyx.ai or upstream? If not, say it without the number"),
    ("promise", r"\b(coming soon|will be (available|supported|added|released)|in (a|an) (future|upcoming|later) (release|version)|on the roadmap|is planned|are planned|planned for|stay tuned|not yet (available|supported|implemented|documented))\b", I,
     "promise about the future: only the company site may make one"),
    ("placeholder", r"\b(TODO|TBD|FIXME|XXX|lorem ipsum|to be (added|defined|determined|written|announced|confirmed)|placeholder text|work in progress|under construction)\b", 0,
     "unfinished text"),
    ("dated", r"\b(currently|at the moment|at this time|as of (now|today|this writing)|recently|newly|brand[- ]new|now supports?|just released|upcoming|technology preview|tech preview|experimental|soon)\b|\b(in|since|by|of|from) 20(1\d|2[0-5])\b", I,
     "wording that ages: is it still true today, and will it be next quarter?"),
    ("first-person", r"(?<![/-])\b(we|our|us|I)\b(?![./'’-])", 0,
     "first person: the docs speak to the reader (you, your team)"),
    ("repeated-word", r"\b([A-Za-z]{2,})\s+\1\b", I, "repeated word"),
    ("wordy", r"\b(utiliz(?:e|es|ed|ing)|in the event that|due to the fact that|at this point in time|a number of|the majority of|is able to|are able to|has the ability to|have the ability to|make use of|for the purpose of|with regard to|with respect to|prior to|subsequent to|in the process of|click on)\b", I,
     "wordy: there is a shorter word"),
    ("site-moved", r"auditor can check why|Making AI Agents Suitable|twitter\.com/aletyx|BAMOE v8 (is |was )?(end of life|EOL|end-of-life)|LL-2026-04|playground\.aletyx\.com", I,
     "the company site changed this (see MESSAGING.md, source read date)"),
]
# Names the current product no longer has. Right on legacy Decision Control and quarantined pages, a prompt everywhere else.
RETIRED = r"\b(Decision Control( Tower)?( Sidecar)?|DMN Runner|Dev Deployments?|accelerators?|Extended Services|KIE Sandbox|AWS Marketplace)\b"
LINK_TEXT = re.compile(r"\[(here|click here|this|this page|this link|link|more|read more|learn more|see more|https?://[^\]]+)\]\(", I)
CAPS = [
    (r"\b(Github|GitHUB|github)\b", "GitHub"), (r"\b(Javascript|javascript)\b", "JavaScript"), (r"\b(Openshift|openshift)\b", "OpenShift"),
    (r"\b(kubernetes)\b", "Kubernetes"), (r"\b(Postgresql|postgresql|Postgres)\b", "PostgreSQL"), (r"\b(Kie Server|KIE server|Kie server|kie server)\b", "KIE Server"),
    (r"\b(Aletyx (playground|platform|ai assistant|AI assistant))\b", "Aletyx Playground / Platform / AI Assistant"), (r"\b(Vscode|VSCode|vscode|Vs Code)\b", "VS Code"),
    (r"\b(Springboot|SpringBoot|Spring boot)\b", "Spring Boot"), (r"\b(MacOS|Mac OS|macos)\b", "macOS"), (r"\b(drools|kogito|quarkus|keycloak)\b", "capitalized product name"),
]
RULES = [
    (r"—", "em dash"), (r"deterministic", "the banned word"), (r"(?<![\w.-])(?!maven|registry)[\w-]+(?:\.[\w-]+)*\.aletyx\.services", "staging or test address"),
    (r"docs\.aletyx\.ai", "retired docs site"), (r"\]\(https?://(www\.)?aletyx\.ai/docs", "aletyx.ai/docs link"),
]
VERSION = re.compile(r"(?<![\w.{/-])\d+\.\d+\.\d+(?:\.\d+)?(?:[.-](?:Final|RELEASE|SNAPSHOT|GA|M\d+|RC\d+|Beta\d*|Alpha\d*))?(?![\w}])")
MDX_NAMES = "Card|CardGroup|Tabs?|Steps?|Accordion|AccordionGroup|Note|Tip|Warning|Info|Frame|Callout|callout|columns?|br|div|span|details|summary|aside|img|table|tr|td|th|iframe|video|figure"
RENDER = [
    ("render-markdown", re.compile(r"\*\*[^*\n]{1,80}\*\*|(?<![\w/])__[^_\n]{1,60}__(?![\w/])|\]\((https?:|/|#)[^)\s]*\)|^#{1,6}\s+\w|^\s*:::|\[\^?\d+\](?=\s|$)"), "Markdown shows as text"),
    ("render-mdx", re.compile(r"</?(" + MDX_NAMES + r")(\s[^<>]*)?/?>"), "a component or HTML tag shows as text"),
    ("render-variable", re.compile(r"\{\{\s*ALETYX_\w*|\\\{\\\{"), "an unresolved doc variable shows"),
    ("render-escape", re.compile(r"\\[_*<>\[\]#`~|]|&(amp|lt|gt|quot|nbsp|#\d+);|\[object Object\]"), "an escape character or entity shows as text"),
]
SKIP_TAGS = {"pre", "code", "script", "style", "svg", "noscript", "template"}
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}


def clean(line):
    """A line of Notion Markdown as prose: no inline code, no link targets, no tags."""
    s = re.sub(r"`[^`]*`", " ", line)
    s = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", s)
    s = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", s)
    s = re.sub(r"https?://\S+", " ", s)
    s = re.sub(r"<[^>]{0,200}>", " ", s)
    s = re.sub(r"\{\{\s*ALETYX_\w+\s*\}\}", "VERSION", s.replace("\\", ""))
    s = re.sub(r"^\s*(?:[-*+]|\d+\.)\s+", "", s)
    return s.strip()


def snippet(text, start, end, width=70):
    a, b = max(0, start - width), min(len(text), end + width)
    return ("…" if a else "") + text[a:b].strip() + ("…" if b < len(text) else "")


def title_case(heading):
    words = [w for w in re.findall(r"[A-Za-z][A-Za-z'-]*", heading)][1:]
    words = [w for w in words if len(w) > 3]
    return len(words) >= 2 and sum(w[0].isupper() for w in words) / len(words) >= 0.6


def lint_source(slug, text, meta, nav=None):
    """`nav` is the page's Nav path (its place in the sidebar): the legacy and quarantine sections are read off it."""
    hits, stats = [], Counter()
    add = lambda check, line, msg: hits.append({"check": check, "line": line, "text": msg[:260]})
    legacy = (nav or slug).startswith(("40-decision-control/", "quarantine/")) or slug.startswith("quarantine/")
    in_code, fence_line, headings, sentences, versions = False, 0, [], [], Counter()
    lines = text.split("\n")
    for n, raw in enumerate(lines, 1):
        stripped = raw.strip()
        if stripped.startswith("```"):
            if not in_code:
                in_code, fence_line = True, n
                lang = stripped[3:].strip().lower()
                stats["code_blocks"] += 1
                if lang in ("", "plain", "plain text", "text"):
                    add("code-language", n, "code block with no language: name it (bash, java, xml, json, yaml) so it is highlighted")
            else:
                in_code = False
            continue
        for v in VERSION.findall(raw):
            versions[v] += 1
        for pattern, message in RULES:
            for m in re.finditer(pattern, raw, flags=I):
                add("rule", n, f"{message}: {snippet(raw, m.start(), m.end(), 50)}")
        if in_code:
            continue
        stats["links"] += len(re.findall(r"(?<!!)\[[^\]]*\]\(", raw))
        stats["images"] += len(re.findall(r"!\[[^\]]*\]\(", raw))
        stats["callouts"] += 1 if stripped.startswith("<callout") else 0
        stats["list_items"] += 1 if re.match(r"^\s*([-*+]|\d+\.)\s", raw) else 0
        m = LINK_TEXT.search(raw)
        if m:
            add("link-text", n, f"link text says nothing about the target: {snippet(raw, m.start(), m.end(), 60)}")
        h = re.match(r"^\s*(#{1,6})\s+(.*)$", raw)
        prose = clean(raw)
        if h:
            headings.append((n, len(h.group(1)), clean(h.group(2))))
            stats["headings"] += 1
            continue
        if not prose or stripped.startswith(("<", "</")) and not prose:
            continue
        words = len(prose.split())
        stats["words"] += words
        if words > 130 and not re.match(r"^\s*([-*+]|\d+\.)\s", raw):
            add("long-paragraph", n, f"{words} words in one paragraph: {prose[:90]}…")
        for sentence in re.split(r"(?<=[.!?:])\s+(?=[A-Z(\"“*\[])", prose):
            wc = len(sentence.split())
            if wc >= 3:
                sentences.append(wc)
                if wc > 40:
                    add("long-sentence", n, f"{wc} words: {sentence[:150]}…")
                if re.search(r"\b(is|are|was|were|be|been|being)\s+(\w+ly\s+)?(\w+ed|built|done|made|sent|shown|kept|held|set|run|written|given|taken|known|seen|found)\b", sentence):
                    stats["passive"] += 1
        for check, pattern, flags, _hint in WORDING:
            for m in re.finditer(pattern, prose, flags):
                if check == "repeated-word" and m.group(1).lower() in ("that", "had", "is", "do", "blah", "very", "bye", "no", "yes", "ha"):
                    continue
                if check == "first-person" and (m.group(0) == "us" and re.search(r"\b(us-(east|west)|us\.)", prose[max(0, m.start() - 4) : m.end() + 6])):
                    continue
                add(check, n, snippet(prose, m.start(), m.end()))
        if not legacy:
            for m in re.finditer(RETIRED, prose):
                add("retired-name", n, f"{m.group(0)}: not in the current product or not available now (facts files, MESSAGING.md): {snippet(prose, m.start(), m.end(), 50)}")
        for pattern, right in CAPS:
            for m in re.finditer(pattern, prose):
                add("capitalization", n, f"{m.group(0)} -> {right}: {snippet(prose, m.start(), m.end(), 40)}")
    if in_code:
        add("structure", fence_line, "code block never closes")
    seen = Counter(t.lower() for _, _, t in headings)
    for i, (n, level, title) in enumerate(headings):
        if seen[title.lower()] > 1:
            add("heading", n, f"heading repeats on the page, so its section link is ambiguous: {title}")
        if title.rstrip().endswith((":", ".")):
            add("heading", n, f"heading ends with punctuation: {title}")
        if len(title) > 70:
            add("heading", n, f"heading is {len(title)} characters: {title[:80]}")
        if i and level > headings[i - 1][1] + 1:
            add("heading", n, f"heading level jumps from {headings[i - 1][1]} to {level}: {title}")
        if i + 1 < len(headings) and headings[i + 1][0] == n + 1 and headings[i + 1][1] <= level:
            add("heading", n, f"section has no text before the next heading: {title}")
    cased = [title_case(t) for _, _, t in headings if len(t.split()) >= 3]
    if cased and 0 < sum(cased) < len(cased) and min(sum(cased), len(cased) - sum(cased)) >= 2:
        add("heading", headings[0][0], f"headings mix Title Case ({sum(cased)}) and sentence case ({len(cased) - sum(cased)}): pick the one the sibling pages use")
    for i, image in enumerate(meta.get("images") or []):
        if not str(image.get("caption") or "").strip():
            add("alt-text", 0, f"image {i} has no alt text (its caption in Notion): say what it shows in one sentence")
    description = str(meta.get("Description") or "").strip()
    if not description:
        add("description", 0, "Description is empty: it shows under the title and in search results")
    elif len(description) > 170:
        add("description", 0, f"Description is {len(description)} characters: search results cut it near 160")
    elif len(description) < 40:
        add("description", 0, f"Description is only {len(description)} characters: say what the page delivers")
    for check, pattern, flags, _hint in WORDING[:2]:
        m = re.search(pattern, description, flags)
        if m:
            add("description", 0, f"Description has {check}: {m.group(0)}")
    if "—" in description or "!" in description:
        add("description", 0, "Description has an em dash or an exclamation mark")
    stats["sentences"] = len(sentences)
    stats["sentence_words"] = sum(sentences)
    stats["long_sentences"] = sum(1 for s in sentences if s > 30)
    return hits, dict(stats), dict(versions)


class Article(HTMLParser):
    """Visible text nodes of <article>, outside code, plus empty links and headings."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.depth, self.skip, self.nodes, self.problems = 0, 0, [], []
        self.link, self.heading = None, None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if not self.depth:
            if tag == "article":
                self.depth = 1
            return
        if tag not in VOID:
            self.depth += 1
        if tag in SKIP_TAGS:
            self.skip += 1
        if tag == "a" and a.get("href") is not None:
            self.link = {"href": a["href"], "text": "", "media": bool(a.get("aria-label") or a.get("title"))}
        if tag in ("img", "svg", "video") and self.link is not None:
            self.link["media"] = True
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self.heading = {"tag": tag, "text": ""}

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if self.depth and tag not in VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if not self.depth or tag in VOID:
            return
        if tag in SKIP_TAGS:
            self.skip = max(0, self.skip - 1)
        if tag == "a" and self.link is not None:
            if not self.link["text"].strip() and not self.link["media"]:
                self.problems.append(("render-empty", f"link with no text: {self.link['href'][:100]}"))
            self.link = None
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6") and self.heading is not None:
            if not self.heading["text"].strip():
                self.problems.append(("render-empty", f"empty {tag} heading"))
            self.heading = None
        self.depth -= 1

    def handle_data(self, data):
        if not self.depth:
            return
        if self.link is not None:
            self.link["text"] += data
        if self.heading is not None:
            self.heading["text"] += data
        if not self.skip and data.strip():
            self.nodes.append(data)


def lint_render(url):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "review-lint"})
        with urllib.request.urlopen(req, timeout=40) as res:
            html = res.read().decode("utf-8", "replace")
    except Exception as e:  # the server is down, or the page does not render
        return [{"check": "render-error", "line": 0, "text": f"page did not load: {type(e).__name__} {str(e)[:80]}"}]
    page = Article()
    page.feed(html)
    hits = [{"check": c, "line": 0, "text": t} for c, t in page.problems]
    if not page.nodes:
        hits.append({"check": "render-error", "line": 0, "text": "the page has no article text"})
    for node in page.nodes:
        for check, pattern, message in RENDER:
            m = pattern.search(node)
            if m:
                hits.append({"check": check, "line": 0, "text": f"{message}: {snippet(node, m.start(), m.end(), 60)}"})
    return hits


def main():
    args = sys.argv[1:]
    if "-h" in args or "--help" in args:
        print(__doc__)
        return 0
    opt = lambda name, default=None: args[args.index(name) + 1] if name in args else default
    out = opt("--out", os.path.join(REVIEW, "lint.json"))
    inv_path = os.path.join(REVIEW, "inventory.json")
    if not os.path.exists(inv_path):
        sys.exit("error: .blume/review/inventory.json is missing: run scripts/review-inventory.py first")
    inventory = json.load(open(inv_path, encoding="utf-8"))
    pages, missing = {}, []
    for row in inventory:
        slug = row["slug"]
        md = os.path.join(NOTION, slug + ".md")
        if not os.path.exists(md):
            missing.append(slug)
            continue
        meta = json.load(open(os.path.join(NOTION, slug + ".json"), encoding="utf-8"))
        hits, stats, versions = lint_source(slug, open(md, encoding="utf-8").read(), meta, row.get("nav"))
        pages[slug] = {"status": row["status"], "hits": hits, "stats": stats, "versions": versions, "url": row["served_url"]}
    if "--no-render" not in args:
        with ThreadPoolExecutor(8) as pool:
            for slug, hits in zip(pages, pool.map(lambda s: lint_render(pages[s]["url"]), pages)):
                pages[slug]["hits"] += hits
        if sum(1 for p in pages.values() for h in p["hits"] if h["check"] == "render-error") > len(pages) / 2:
            print("warning: most pages did not load. Is `blume dev` up? (--no-render skips these checks)", file=sys.stderr)
    totals = Counter(h["check"] for p in pages.values() for h in p["hits"])
    live = Counter(h["check"] for p in pages.values() if p["status"] == "Published" for h in p["hits"])
    stat = Counter()
    for p in pages.values():
        stat.update(p["stats"])
    summary = {
        "pages": len(pages),
        "words": stat["words"],
        "average_sentence_words": round(stat["sentence_words"] / max(1, stat["sentences"]), 1),
        "sentences_over_30_words_percent": round(100 * stat["long_sentences"] / max(1, stat["sentences"]), 1),
        "passive_sentences_percent": round(100 * stat["passive"] / max(1, stat["sentences"]), 1),
    }
    hints = {c: h for c, _, _, h in WORDING}
    with open(out, "w", encoding="utf-8") as f:
        json.dump({"date": __import__("time").strftime("%Y-%m-%d"), "summary": summary, "totals": dict(totals), "totals_published": dict(live), "hints": hints, "pages": pages}, f, indent=1, ensure_ascii=False)
    before = json.load(open(opt("--compare"), encoding="utf-8")) if "--compare" in args else None
    print(f"{len(pages)} pages, {summary['words']} words of prose -> {os.path.relpath(out, ROOT)}")
    for key, value in summary.items():
        if key not in ("pages", "words"):
            print(f"  {key.replace('_', ' ')}: {value}" + (f"  (before: {before['summary'].get(key)})" if before else ""))
    print("hits (all pages / Published pages)" + ("  before -> now" if before else "") + ":")
    for check in sorted(set(totals) | set((before or {}).get("totals", {})), key=lambda c: -totals.get(c, 0)):
        line = f"  {check:16} {totals.get(check, 0):5} / {live.get(check, 0):5}"
        if before:
            line += f"   {before['totals'].get(check, 0):5} -> {totals.get(check, 0):5}"
        print(line)
    if before:
        shape = ("headings", "list_items", "code_blocks", "callouts", "images", "links")
        reshaped = []
        for slug, p in pages.items():
            old = (before["pages"].get(slug) or {}).get("stats")
            if old is None:
                continue
            diff = [f"{k} {old.get(k, 0)} -> {p['stats'].get(k, 0)}" for k in shape if old.get(k, 0) != p["stats"].get(k, 0)]
            if diff:
                reshaped.append(f"  {slug}: " + ", ".join(diff))
        print(f"pages whose structure changed ({len(reshaped)}): check each against its structure and link edits")
        print("\n".join(reshaped))
    if missing:
        print(f"no Notion dump for {len(missing)} pages (run scripts/review-notion.py dump): " + ", ".join(missing[:8]))
    top = int(opt("--top", 0))
    if top:
        print(f"\npages with the most hits:")
        for slug, p in sorted(pages.items(), key=lambda kv: -len(kv[1]["hits"]))[:top]:
            c = Counter(h["check"] for h in p["hits"])
            print(f"  {len(p['hits']):4}  {slug}  ({', '.join(f'{k} {v}' for k, v in c.most_common(4))})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
