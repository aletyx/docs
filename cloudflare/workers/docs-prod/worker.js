// Production worker for the Blume-built docs (#2152, Phase 5).
//
// Successor of aletyx-docs-mintlify-proxy. The public URL policy is unchanged:
// one canonical (aletyx.ai/docs) and the alternate entry points 301 to it, so
// link equity keeps flowing to one URL.
//
//   aletyx.ai/docs/<path>       → static assets from ./dist          (canonical)
//   docs.aletyx.ai/<path>       → 301 https://aletyx.ai/docs/<path>
//   docs.aletyx.com/<path>      → 301 https://aletyx.ai/docs/<path>
//   aletyx.com/docs/<path>      → 301 https://aletyx.ai/docs/<path>
//   aletyx-docs.aletyx.workers.dev/<path>
//                               → static assets, noindex: validation of the
//                                 production build BEFORE the routes move.
//                                 workers.dev is switched off after the cutover.
//   anything else               → 404
//
// Asset responses come from the ASSETS binding unchanged (body, status,
// headers), so the _headers, _redirects and 404.html files emitted by Blume
// keep their effect. run_worker_first = true in wrangler.toml: the Worker sees
// every request before the asset lookup. Routes are attached by hand at the
// cutover and declared in wrangler.toml afterwards.

const CANONICAL_HOST = "aletyx.ai";
const CANONICAL_ORIGIN = "https://aletyx.ai";
const REDIRECT_HOSTS = new Set(["docs.aletyx.ai", "docs.aletyx.com"]);

export default {
  async fetch(request, env) {
    let url;
    try {
      url = new URL(request.url);
    } catch (err) {
      console.error("docs-prod: failed to parse request URL", err);
      return new Response("Bad request", { status: 400 });
    }

    // 1) docs.aletyx.{ai,com}/<path> → 301 to canonical. These hosts are
    //    docs-only, so every path redirects, regardless of the /docs prefix.
    if (REDIRECT_HOSTS.has(url.hostname)) {
      return Response.redirect(canonicalUrl(url), 301);
    }

    // 2) aletyx.com/docs/* → 301 to canonical. Path-scoped: the rest of the
    //    marketing site on aletyx.com is not routed here.
    if (url.hostname === "aletyx.com" && url.pathname.startsWith("/docs")) {
      return Response.redirect(canonicalUrl(url), 301);
    }

    // 3) aletyx.ai/docs/* → the site. Only the route pattern aletyx.ai/docs*
    //    reaches this worker; anything else on the host is the website's.
    if (url.hostname === CANONICAL_HOST && url.pathname.startsWith("/docs")) {
      return env.ASSETS.fetch(request);
    }

    // 4) The workers.dev host: the same site, marked noindex. Used only to
    //    validate a production build before the cutover; off afterwards.
    if (url.hostname.endsWith(".workers.dev")) {
      if (url.pathname === "/robots.txt" || url.pathname === "/docs/robots.txt") {
        return withNoindex(
          new Response("User-agent: *\nDisallow: /\n", {
            status: 200,
            headers: {
              "Content-Type": "text/plain; charset=utf-8",
              "Cache-Control": "no-store",
            },
          }),
        );
      }
      if (url.pathname === "/") {
        return Response.redirect(`${url.origin}/docs/`, 302);
      }
      return withNoindex(await env.ASSETS.fetch(request));
    }

    // No matching host: an explicit 404 instead of an opaque error.
    return new Response("Not found", { status: 404 });
  },
};

// Builds the canonical aletyx.ai/docs/<path> URL for a redirect target,
// preserving the query string. Handles both the marketing-domain form (path
// already starts with /docs) and the subdomain form (path needs /docs
// prepended). Same function as the proxy had, so every existing 301 target
// stays byte-identical.
function canonicalUrl(url) {
  const path = url.pathname.startsWith("/docs")
    ? url.pathname
    : "/docs" + (url.pathname === "/" ? "" : url.pathname);
  return `${CANONICAL_ORIGIN}${path}${url.search}`;
}

// Copies the response and adds the noindex header. Body and status are passed
// through untouched (null-body statuses such as 301/304 stay valid).
function withNoindex(response) {
  const headers = new Headers(response.headers);
  headers.set("X-Robots-Tag", "noindex, nofollow");
  return new Response(response.body, {
    status: response.status,
    statusText: response.statusText,
    headers,
  });
}
