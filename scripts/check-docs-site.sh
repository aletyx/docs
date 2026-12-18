#!/usr/bin/env bash
# check-docs-site.sh — black-box checks of a deployed docs site (#2152).
#
#   scripts/check-docs-site.sh https://docs-stage.aletyx.ai stage
#   scripts/check-docs-site.sh https://aletyx-docs.aletyx.workers.dev validation
#   scripts/check-docs-site.sh https://aletyx.ai prod
#
# stage / validation: the site must be marked noindex and robots must disallow.
# prod: no noindex, Blume's robots.txt, and the alternate hosts 301 to the
#       canonical (those three checks also hold before the cutover, against the
#       proxy, so they double as the baseline).
#
# Environment:
#   DIST=<path to dist/>  derive one _redirects rule and one .well-known file
#                         from the build (otherwise those checks are skipped)
#   HOSTS=1               run the alternate-host 301 checks in any mode
#   SWEEP=1               fetch every URL of the sitemap and count non-200s
#
# Exit code: number of failed checks (0 = all passed).
set -u
BASE="${1:?base url, e.g. https://docs-stage.aletyx.ai}"
MODE="${2:?stage | validation | prod}"
BASE="${BASE%/}"
pass=0; fail=0; skip=0
ok()   { pass=$((pass+1)); printf 'PASS  %s\n' "$1"; }
bad()  { fail=$((fail+1)); printf 'FAIL  %s\n' "$1"; }
skp()  { skip=$((skip+1)); printf 'SKIP  %s\n' "$1"; }
info() { printf 'INFO  %s\n' "$1"; }

# head <url>: prints "<status> <location> <content-type> <x-robots-tag> <cache-control>"
head_of() {
  curl -sS -o /dev/null --max-time 25 -w '%{http_code}\t%{redirect_url}\t%{content_type}\n' "$1" 2>/dev/null
}
hdr() {  # hdr <url> <header-name>: value of one response header (first match)
  curl -sS -D - -o /dev/null --max-time 25 "$1" 2>/dev/null | tr -d '\r' | awk -v h="$2" 'tolower($0) ~ "^" tolower(h) ":" {sub(/^[^:]*: */, ""); print; exit}'
}
status_of() { head_of "$1" | cut -f1; }
redirect_of() { head_of "$1" | cut -f2; }
ctype_of() { head_of "$1" | cut -f3; }

case "$MODE" in
  stage|validation) PRIVATE=1 ;;
  prod) PRIVATE=0 ;;
  *) echo "mode must be stage, validation or prod"; exit 2 ;;
esac

echo "== $BASE ($MODE) $(date -u +%Y-%m-%dT%H:%MZ)"

# 1-2. Root of the docs, with and without the trailing slash (drop-trailing-slash).
r1=$(head_of "$BASE/docs/"); s1=${r1%%	*}
r2=$(head_of "$BASE/docs");  s2=${r2%%	*}
info "/docs/ -> $s1 $(echo "$r1" | cut -f2)"
info "/docs  -> $s2 $(echo "$r2" | cut -f2)"
if [ "$s1" = 200 ] || [ "$s2" = 200 ]; then ok "docs root answers 200 on /docs/ or /docs"; else bad "docs root: /docs/ $s1, /docs $s2"; fi
case "$s1$s2" in *"5"??*) bad "docs root returned a 5xx" ;; esac

# 3. Sitemap and a sample page taken from it.
sm=$(curl -sS --max-time 25 "$BASE/docs/sitemap.xml" 2>/dev/null)
if printf '%s' "$sm" | grep -q '<loc>'; then
  ok "sitemap.xml present"
  n=$(printf '%s' "$sm" | grep -o '<loc>[^<]*</loc>' | wc -l | tr -d ' ')
  info "sitemap urls: $n"
  if printf '%s' "$sm" | grep -q '<loc>https://aletyx.ai/docs'; then ok "sitemap urls point at https://aletyx.ai/docs"; else bad "sitemap urls do not point at https://aletyx.ai/docs"; fi
  PAGE=$(printf '%s' "$sm" | grep -o '<loc>[^<]*</loc>' | sed -e 's#<loc>##' -e 's#</loc>##' | sed -E 's#^https?://[^/]+##' | grep -E '^/docs/.+' | head -1)
  PAGE="${PAGE%/}"
else
  bad "sitemap.xml missing or empty"
  PAGE=""
fi

# 4-5. A page: served at /docs/x, /docs/x/ redirects to it.
if [ -n "$PAGE" ]; then
  info "sample page: $PAGE"
  s=$(status_of "$BASE$PAGE"); ct=$(ctype_of "$BASE$PAGE")
  if [ "$s" = 200 ] && printf '%s' "$ct" | grep -q 'text/html'; then ok "page $PAGE -> 200 text/html"; else bad "page $PAGE -> $s $ct"; fi
  r=$(head_of "$BASE$PAGE/"); s=${r%%	*}; loc=$(echo "$r" | cut -f2)
  if [ "$s" = 307 ] || [ "$s" = 301 ] || [ "$s" = 308 ]; then
    case "$loc" in *"$PAGE") ok "page with trailing slash -> $s to $PAGE (drop-trailing-slash)" ;; *) bad "page with trailing slash -> $s to '$loc', expected $PAGE" ;; esac
  elif [ "$s" = 200 ]; then
    bad "page with trailing slash answers 200 (html_handling is not drop-trailing-slash)"
  else
    bad "page with trailing slash -> $s"
  fi
else
  skp "page checks (no page from the sitemap)"
fi

# 6. 404 with the custom page.
r=$(head_of "$BASE/docs/no-such-page-2152"); s=${r%%	*}
body=$(curl -sS --max-time 25 "$BASE/docs/no-such-page-2152" 2>/dev/null | head -c 20000)
if [ "$s" = 404 ]; then
  if printf '%s' "$body" | grep -qi '<html'; then ok "unknown path -> 404 with an html page (404.html)"; else bad "unknown path -> 404 but no html body"; fi
else
  bad "unknown path -> $s, expected 404"
fi

# 7. _headers rules on the Markdown twins.
ct=$(ctype_of "$BASE/docs/index.md")
case "$ct" in text/markdown*) ok "/docs/index.md -> $ct" ;; *) bad "/docs/index.md -> content-type '$ct', expected text/markdown" ;; esac
ct=$(ctype_of "$BASE/docs/llms.txt")
case "$ct" in text/plain*) ok "/docs/llms.txt -> $ct" ;; *) bad "/docs/llms.txt -> content-type '$ct', expected text/plain" ;; esac

# 8. .well-known with CORS (needs DIST to know a file name).
if [ -n "${DIST:-}" ] && [ -d "$DIST/.well-known" ]; then
  f=$(find "$DIST/.well-known" -type f | head -1)
  if [ -n "$f" ]; then
    rel="${f#$DIST}"
    s=$(status_of "$BASE/docs$rel"); acao=$(hdr "$BASE/docs$rel" access-control-allow-origin)
    if [ "$s" = 200 ] && [ -n "$acao" ]; then ok "/docs$rel -> 200, access-control-allow-origin: $acao"; else bad "/docs$rel -> $s, access-control-allow-origin: '$acao'"; fi
  else
    skp ".well-known (empty in dist)"
  fi
else
  skp ".well-known (set DIST=<dist dir> to derive the file name)"
fi

# 9. One _redirects rule from the build.
if [ -n "${DIST:-}" ] && [ -f "$DIST/_redirects" ]; then
  rule=$(grep -Ev '^\s*(#|$)' "$DIST/_redirects" | head -1)
  from=$(echo "$rule" | awk '{print $1}'); to=$(echo "$rule" | awk '{print $2}'); code=$(echo "$rule" | awk '{print $3}')
  r=$(head_of "$BASE$from"); s=${r%%	*}; loc=$(echo "$r" | cut -f2)
  if [ "$s" = "${code:-301}" ]; then
    case "$loc" in *"$to"*) ok "_redirects: $from -> $s $to" ;; *) bad "_redirects: $from -> $s to '$loc', expected $to" ;; esac
  else
    bad "_redirects: $from -> $s, expected ${code:-301}"
  fi
else
  skp "_redirects (set DIST=<dist dir> to derive a rule)"
fi

# 10. Index posture.
if [ -n "$PAGE" ]; then
  xr=$(hdr "$BASE$PAGE" x-robots-tag)
  if [ "$PRIVATE" = 1 ]; then
    case "$xr" in *noindex*) ok "X-Robots-Tag on pages: $xr" ;; *) bad "X-Robots-Tag missing on $PAGE (private site must be noindex)" ;; esac
  else
    if [ -z "$xr" ]; then ok "no X-Robots-Tag on pages (production is indexable)"; else bad "X-Robots-Tag present on production page: $xr"; fi
  fi
fi
# robots.txt must exist (200) and be a robots file; a 404 page or a failed request
# is a failure in every mode, never a pass.
rs=$(status_of "$BASE/docs/robots.txt")
robots=$(curl -sS --max-time 25 "$BASE/docs/robots.txt" 2>/dev/null)
if [ "$rs" != 200 ]; then
  bad "robots.txt -> $rs, expected 200"
elif ! printf '%s' "$robots" | grep -Eqi '^User-agent:'; then
  bad "robots.txt answers 200 but has no User-agent line (not a robots file)"
elif [ "$PRIVATE" = 1 ]; then
  if printf '%s' "$robots" | grep -Eq '^Disallow: */ *$'; then ok "robots.txt disallows everything"; else bad "robots.txt does not disallow (private site)"; fi
else
  if printf '%s' "$robots" | grep -Eq '^Disallow: */ *$'; then bad "production robots.txt disallows everything"; else ok "robots.txt is a crawlable robots file (200, User-agent, no blanket Disallow)"; fi
fi

# 11. Bare host -> /docs/ (private hosts only; on aletyx.ai the root is the website).
if [ "$PRIVATE" = 1 ]; then
  r=$(head_of "$BASE/"); s=${r%%	*}; loc=$(echo "$r" | cut -f2)
  case "$s:$loc" in 302:*/docs/) ok "/ -> 302 /docs/" ;; *) bad "/ -> $s '$loc', expected 302 /docs/" ;; esac
fi

# 12. Alternate hosts 301 to the canonical (prod, or HOSTS=1).
if [ "$MODE" = prod ] || [ "${HOSTS:-0}" = 1 ]; then
  p="${PAGE:-/docs/getting-started}"; sub="${p#/docs}"
  for pair in "https://docs.aletyx.ai$sub|https://aletyx.ai$p" "https://docs.aletyx.com/|https://aletyx.ai/docs" "https://aletyx.com$p|https://aletyx.ai$p"; do
    u="${pair%%|*}"; want="${pair##*|}"
    r=$(head_of "$u"); s=${r%%	*}; loc=$(echo "$r" | cut -f2)
    if [ "$s" = 301 ] && [ "$loc" = "$want" ]; then ok "$u -> 301 $loc"; else bad "$u -> $s '$loc', expected 301 $want"; fi
  done
fi

# 13. Caching posture, informational.
if [ -n "$PAGE" ]; then
  info "cache-control page: $(hdr "$BASE$PAGE" cache-control)"
  asset=$(curl -sS --max-time 25 "$BASE$PAGE" 2>/dev/null | grep -o '/docs/_astro/[^"'"'"' ]*' | head -1)
  [ -n "$asset" ] && info "cache-control $asset: $(hdr "$BASE$asset" cache-control)"
fi

# 14. Every sitemap URL (SWEEP=1), requested exactly as published (no trailing-slash
#     normalisation): a published URL that redirects is a finding, not a pass.
if [ "${SWEEP:-0}" = 1 ] && [ -n "$sm" ]; then
  total=0; nonok=0
  while read -r u; do
    [ -z "$u" ] && continue
    path=$(printf '%s' "$u" | sed -E 's#^https?://[^/]+##')
    s=$(status_of "$BASE$path"); total=$((total+1))
    if [ "$s" != 200 ]; then nonok=$((nonok+1)); printf '      %s -> %s\n' "$path" "$s"; fi
  done < <(printf '%s' "$sm" | grep -o '<loc>[^<]*</loc>' | sed -e 's#<loc>##' -e 's#</loc>##')
  if [ "$nonok" = 0 ]; then ok "sweep: $total sitemap urls all 200"; else bad "sweep: $nonok of $total sitemap urls not 200"; fi
fi

# 15. Old URLs (OLD_SITEMAP=<url or file>): every path of the previous site must
#     still answer 200, or redirect, on the new one. Informational: the count of
#     404s is what Marketing/Julio decide on, through _redirects.
if [ -n "${OLD_SITEMAP:-}" ]; then
  if [ -f "$OLD_SITEMAP" ]; then old=$(cat "$OLD_SITEMAP"); else old=$(curl -sS --max-time 30 "$OLD_SITEMAP" 2>/dev/null); fi
  t=0; gone=0; redir=0
  while read -r u; do
    [ -z "$u" ] && continue
    path=$(printf '%s' "$u" | sed -E 's#^https?://[^/]+##')
    s=$(status_of "$BASE$path"); t=$((t+1))
    case "$s" in
      200) ;;
      301|302|307|308) redir=$((redir+1)) ;;
      *) gone=$((gone+1)); printf '      %s -> %s\n' "$path" "$s" ;;
    esac
  done < <(printf '%s' "$old" | grep -o '<loc>[^<]*</loc>' | sed -e 's#<loc>##' -e 's#</loc>##')
  info "old sitemap: $t urls, $redir redirect, $gone not found on the new site"
fi

echo "== $pass passed, $fail failed, $skip skipped"
exit "$fail"
