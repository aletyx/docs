import { googleAnalytics, googleTagManager } from "blume/analytics";

// The Google tag of the docs site: a Tag Manager container ("GTM-...") or a GA4 measurement ID ("G-...").
// It is public (every page's source carries it), so it is committed here and not kept as a secret.
// Empty means no tracking.
const GOOGLE_TAG_ID = "";

/**
 * The `analytics` list for blume.config.ts.
 *
 * Blume emits the tags in production builds only, never in `blume dev`. The environment variable
 * GOOGLE_TAG_ID overrides the committed ID, and set to an empty string it turns tracking off: the stage
 * deploy does that, so stage visits stay out of the reports.
 *
 * With a Tag Manager container, what is measured (and the cookie consent banner) is the container's
 * configuration. Pages change without a full load, so its page view tags need a History Change trigger.
 */
export function googleTracking(id: string = process.env.GOOGLE_TAG_ID ?? GOOGLE_TAG_ID) {
  const tag = id.trim();
  if (tag === "") return [];
  if (/^GTM-[A-Z0-9]+$/.test(tag)) return [googleTagManager({ id: tag })];
  if (/^G-[A-Z0-9]+$/.test(tag)) return [googleAnalytics({ id: tag })];
  throw new Error(
    `GOOGLE_TAG_ID "${tag}" is neither a Tag Manager container (GTM-XXXXXXX) nor a GA4 measurement ID (G-XXXXXXXXXX)`,
  );
}
