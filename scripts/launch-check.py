#!/usr/bin/env python3
"""launch-check.py: fail if an address the docs have had stops working.

The addresses are the ones of the old Mintlify site and the ones the Blume site
has served since (scripts/launch-urls.txt).

Every path in scripts/launch-urls.txt must end on a page: either the page is
still at that address, or one redirect leads to a page. A 404, a redirect to a
missing page and a chain of redirects all fail.

Two ways to run it:

  scripts/launch-check.py                 the build in dist/ (no network)
  scripts/launch-check.py <dist-dir>      another build, e.g. .blume-verify/dist
  scripts/launch-check.py https://host    a deployed site, e.g. https://aletyx.ai

Against a build, it reads the pages and _redirects that Blume wrote. Against a
host, it requests every path and follows the redirects itself, and also fails
when a page address answers with a redirect that only adds or removes the
trailing slash (the host should serve /docs/x directly, see OPERATIONS.md).

Options:
  --urls FILE      another list of paths (default: scripts/launch-urls.txt)
  --header 'K: V'  extra request header, repeatable (e.g. a Cloudflare Access
                   service token for the staging host)

Exit status: 0 all good, 1 at least one address fails, 2 wrong usage.
"""
import argparse
import concurrent.futures
import http.client
import os
import re
import sys
import urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = "/docs"
MAX_HOPS = 5
STUB = re.compile(r'<meta[^>]+http-equiv="refresh"', re.I)


def read_paths(path):
    with open(path, encoding="utf-8") as fh:
        lines = (line.strip() for line in fh)
        return [line for line in lines if line and not line.startswith("#")]


# --- a build directory -------------------------------------------------------

def read_redirects(dist):
    rules = {}
    path = os.path.join(dist, "_redirects")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                parts = line.split()
                if len(parts) >= 2 and not line.startswith("#"):
                    rules[parts[0].rstrip("/") or "/"] = parts[1]
    return rules


def html_file(dist, path):
    if not (path == BASE or path.startswith(BASE + "/")):
        return None
    rel = path[len(BASE):].strip("/")
    candidates = [os.path.join(dist, rel, "index.html"), os.path.join(dist, rel + ".html")] if rel else [
        os.path.join(dist, "index.html")
    ]
    return next((c for c in candidates if os.path.isfile(c)), None)


def is_stub(file):
    """True for the meta-refresh page Astro writes at the `from` of every redirect."""
    with open(file, encoding="utf-8", errors="ignore") as fh:
        return bool(STUB.search(fh.read(2000)))


def is_page(dist, path, rules):
    """True if the build serves `path` as a page (not as a redirect)."""
    file = html_file(dist, path)
    return bool(file) and path not in rules and not is_stub(file)


def check_build(dist, paths):
    if not os.path.isfile(os.path.join(dist, "_redirects")):
        # e.g. an --isolated build, which writes the pages but not the host files.
        return [("_redirects", "the build has no _redirects file, so the host would not redirect anything")]
    rules = read_redirects(dist)
    failures = []
    for path in paths:
        path = path.rstrip("/") or "/"
        if is_page(dist, path, rules):
            continue
        target = rules.get(path)
        if target is None:
            failures.append((path, "404: no page and no redirect"))
        elif target.startswith(("http://", "https://")):
            continue  # leaves the docs (e.g. the cookie policy on the website)
        else:
            clean = target.split("#")[0].rstrip("/") or "/"
            if clean in rules:
                failures.append((path, f"redirect chain: {target} is redirected again"))
            elif not is_page(dist, clean, rules):
                failures.append((path, f"redirects to {target}, which is not in the build"))
    return failures


# --- a deployed host ---------------------------------------------------------

def fetch(url, headers):
    parts = urllib.parse.urlsplit(url)
    cls = http.client.HTTPSConnection if parts.scheme == "https" else http.client.HTTPConnection
    conn = cls(parts.netloc, timeout=30)
    try:
        conn.request("GET", parts.path + (f"?{parts.query}" if parts.query else ""), headers=headers)
        res = conn.getresponse()
        res.read()
        return res.status, res.getheader("Location")
    finally:
        conn.close()


def check_url(origin, path, headers):
    url = origin + path
    hops = []
    for _ in range(MAX_HOPS):
        try:
            status, location = fetch(url, headers)
        except OSError as err:
            return f"request failed: {err}"
        if status in (301, 302, 303, 307, 308) and location:
            nxt = urllib.parse.urljoin(url, location)
            a, b = urllib.parse.urlsplit(url), urllib.parse.urlsplit(nxt)
            if a.netloc == b.netloc and a.path.rstrip("/") == b.path.rstrip("/"):
                return f"{status} only changes the trailing slash ({a.path} to {b.path})"
            if b.netloc != urllib.parse.urlsplit(origin).netloc:
                return None  # leaves the docs host
            hops.append(status)
            url = nxt
            continue
        if status != 200:
            return f"{status}" + (f" after {len(hops)} redirect(s)" if hops else "")
        if len(hops) > 1:
            return "redirect chain: " + ", ".join(map(str, hops)) + ", 200"
        return None
    return "too many redirects"


def check_host(origin, paths, headers):
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        results = pool.map(lambda p: (p, check_url(origin, p, headers)), paths)
        return [(p, why) for p, why in results if why]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("target", nargs="?", default=os.path.join(ROOT, "dist"))
    parser.add_argument("--urls", default=os.path.join(ROOT, "scripts", "launch-urls.txt"))
    parser.add_argument("--header", action="append", default=[])
    args = parser.parse_args()

    paths = read_paths(args.urls)
    if args.target.startswith(("http://", "https://")):
        headers = {"User-Agent": "aletyx-docs-launch-check"}
        for item in args.header:
            key, _, value = item.partition(":")
            headers[key.strip()] = value.strip()
        failures = check_host(args.target.rstrip("/"), paths, headers)
    elif os.path.isdir(args.target):
        failures = check_build(args.target, paths)
    else:
        print(f"launch-check: no build at {args.target}. Run scripts/build-site.sh first.", file=sys.stderr)
        return 2

    for path, why in failures:
        print(f"FAIL {path}: {why}")
    print(f"launch-check: {len(paths) - len(failures)} of {len(paths)} old addresses work on {args.target}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
