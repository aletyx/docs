import type { ContentSource } from "blume/sources/types.ts";

// Heading levels: the page title is the only <h1>. Notion's top-level heading (heading_1) reaches us as
// `# Heading`, which would render as a second <h1> and stay out of the table of contents (it lists h2 and h3).
// On a page that uses `#` in its body, every heading moves down one level (# to ##, ## to ###, ### to ####),
// so the outline keeps its shape. Pages that already start at `##` are left alone. Heading anchors come from
// the heading text, not its level, so #section links keep working.
const FENCE = /^\s*(`{3,}|~{3,})/;
const HEADING = /^(#{1,6})(?=\s)/;

/** Moves every Markdown heading down one level when the text uses `#`, skipping fenced code. */
export const demoteHeadings = (text: string): string => {
  const lines = text.split("\n");
  // Front matter (staged pages carry it in `raw`) is not Markdown: `# x` there is a YAML comment.
  let start = 0;
  if (lines[0] === "---") {
    const end = lines.indexOf("---", 1);
    if (end > 0) start = end + 1;
  }
  const headings: number[] = [];
  let fence: string | undefined;
  let hasTopLevel = false;
  for (let i = start; i < lines.length; i++) {
    const marker = FENCE.exec(lines[i])?.[1];
    if (marker) {
      // A fence closes on the same character, at least as long as the one that opened it.
      if (!fence) fence = marker;
      else if (marker[0] === fence[0] && marker.length >= fence.length) fence = undefined;
      continue;
    }
    if (fence) continue;
    const hashes = HEADING.exec(lines[i])?.[1];
    if (!hashes) continue;
    headings.push(i);
    if (hashes.length === 1) hasTopLevel = true;
  }
  if (!hasTopLevel) return text;
  for (const i of headings) {
    if (!lines[i].startsWith("######")) lines[i] = `#${lines[i]}`;
  }
  return lines.join("\n");
};

/** Wraps a content source so the page title stays the only <h1> (see above). */
export const withHeadingLevels = (source: ContentSource): ContentSource => ({
  ...source,
  load: async () => {
    const result = await source.load();
    for (const entry of result.entries) {
      entry.body.text = demoteHeadings(entry.body.text);
      // Staged pages render from `raw` (front matter + body), not `body.text`.
      if (entry.raw !== undefined) entry.raw = demoteHeadings(entry.raw);
    }
    return result;
  },
  read: source.read ? async (ref) => demoteHeadings(await source.read!(ref)) : undefined,
  withContext: source.withContext ? (ctx) => withHeadingLevels(source.withContext!(ctx)) : undefined,
});
