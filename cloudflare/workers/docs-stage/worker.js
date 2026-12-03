// Stage worker for the Blume-built docs (#2152, Phase 2).
//
// Serves ./dist as static assets under /docs on docs-stage.aletyx.ai.
// Stage only: every response is marked noindex and robots.txt disallows
// everything, whatever Blume emitted. The responses themselves come from the
// ASSETS binding unchanged (body, status, headers), so the _headers,
// _redirects and 404.html files emitted by Blume keep their effect.
// Phase 3 validates that: the 13 redirects, the _headers rules, 404 status.
//
// run_worker_first = true in wrangler.toml: the Worker sees every request
// before the asset lookup. Cloudflare Access in front of the hostname is what
// keeps Draft pages private; this worker does not try to replace it.

export default {
  async fetch(request, env) {
    let url;
    try {
      url = new URL(request.url);
    } catch (err) {
      console.error("docs-stage: failed to parse request URL", err);
      return new Response("Bad request", { status: 400 });
    }

    // Stage must never be indexed, whatever the built robots.txt says.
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

    // Everything lives under /docs; send the bare host there.
    if (url.pathname === "/") {
      return Response.redirect(`${url.origin}/docs/`, 302);
    }

    const response = await env.ASSETS.fetch(request);
    return withNoindex(response);
  },
};

// Copies the asset response and adds the noindex header. Body and status are
// passed through untouched (null-body statuses such as 301/304 stay valid).
function withNoindex(response) {
  const headers = new Headers(response.headers);
  headers.set("X-Robots-Tag", "noindex, nofollow");
  return new Response(response.body, {
    status: response.status,
    statusText: response.statusText,
    headers,
  });
}
