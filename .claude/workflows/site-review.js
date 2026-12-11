export const meta = {
  name: 'site-review',
  description: 'Review docs pages in batches: a reviewer, a second reviewer who tries to refute each result and reads the page as it will be, and a capped browser pass',
  whenToUse: 'Step 7 of a full site review (REVIEW.md), after the review-* scripts have run. Pass the contents of .blume/review/workflow-args.json as args (small: the page lists live in .blume/review/batches/).',
  phases: [
    { title: 'Survey', detail: 'one browser reviewer per product maps the live UI into a facts file, or confirms that the file still holds (args.survey)' },
    { title: 'Review', detail: 'one reviewer per batch of pages' },
    { title: 'Verify', detail: 'a second reviewer per batch tries to refute each result and reads each page as it will be' },
    { title: 'Browser', detail: 'pages that still need the live product, one per product at a time, up to args.browser_cap' },
  ],
}

// args: {
//   root, date,
//   context: optional text put into every prompt: what this review is for and what changed since the last one,
//   survey: true to map the live Platform and Playground UI into .blume/review/facts/ from scratch,
//           "check" to confirm that the existing facts files still hold, false to skip,
//   limit: reviewers at once (the runtime runs at most min(16, CPUs - 2) agents; leave 2 for the browser lanes),
//   verify_effort, verify_model: the second reviewer's effort (default medium) and model (default: the session model),
//   model: the model of the survey and browser reviewers (default: the session model). A full review on the session
//          model can use up its spend limit: scripts/review-brief.py --model NAME sets this, verify_model and every batch,
//   browser_cap: how many pages may get a browser pass in this run (it is the costly stage); 0 for none,
//   lanes: the products a browser pass may open, ["platform", "playground"] by default. Leave one out when it
//          cannot be reached (the Platform staging deployment asks for a sign-in a reviewer may not do),
//   batches: [[key, tier, model, effort, review], ...]  in priority order. tier is ui (Get started, Platform, Playground),
//            eb (Enterprise Builds) or legacy (dc/ and quarantined pages); model '' inherits the session model;
//            review false means every page of the batch already has a result and only needs its second reviewer.
//            Each batch's pages and files are listed in .blume/review/batches/<key>.md.
// }
// The run is resumable: scripts/review-brief.py --resume plans only the pages without a verified result.
const ROOT = args.root
const DATE = args.date
const BATCHES = (args.batches || []).map(([key, tier, model, effort, review]) => ({ key, tier, model, effort, review: review !== false }))
const LIMIT = args.limit || 8
// The second reviewer: effort and model. It mostly confirms a careful first review, so it runs at medium effort by default.
const VERIFY = { effort: args.verify_effort || 'medium', model: args.verify_model || '' }
const BROWSER_CAP = args.browser_cap == null ? 8 : args.browser_cap
const LANES = args.lanes || ['platform', 'playground']
const SIDE = args.model ? { model: args.model } : {}
const CONTEXT = args.context ? `\n\nAbout this review: ${args.context}` : ''
const flat = slug => slug.replace(/\//g, '__')
const finalFile = slug => `.blume/review/results/${flat(slug)}.final.json`

const PAGE_SUMMARY = {
  type: 'object',
  properties: {
    slug: { type: 'string' },
    flag: { type: 'string', enum: ['green', 'review', 'red'] },
    edits: { type: 'integer', description: 'number of edits in the result file' },
    risky_edits: { type: 'integer', description: 'edits of category correctness, ui, structure or messaging: the ones that change what the page says' },
    open_items: { type: 'integer' },
    images_replaced: { type: 'integer', description: 'images given a new file' },
    browser_lane: {
      type: 'string',
      enum: ['none', 'platform', 'playground', 'both'],
      description: 'Which live product still has to be opened for this page. Set it only when a Playground screenshot must be retaken and no reference capture fits, or a Platform screenshot must be retaken and its state can be reached without creating, saving, publishing or running anything, or a ui_claims entry is left that looking at the product would settle. Otherwise none.',
    },
    recommend: { type: 'string', enum: ['keep', 'quarantine', 'merge'] },
    check_ok: { type: 'boolean', description: 'true only if the check command printed OK for the result file' },
    one_line: { type: 'string', description: 'The state of the page in one short sentence, naming the most serious open item if there is one' },
  },
  required: ['slug', 'flag', 'edits', 'risky_edits', 'open_items', 'images_replaced', 'browser_lane', 'recommend', 'check_ok', 'one_line'],
}
const BATCH_SUMMARY = { type: 'object', properties: { pages: { type: 'array', items: PAGE_SUMMARY } }, required: ['pages'] }

const PRE = `You are taking part in a full review of the Aletyx documentation site. Today is ${DATE}. The repository is at ${ROOT}: run every command from there. The procedure is in ${ROOT}/REVIEW.md; the standing rules are in CLAUDE.md, which you already have.${CONTEXT}`

const LIMITS = `Limits: change nothing in Notion or on any website, and nothing in the repository outside .blume/review/ (your result files go there; notes of your own may go there too). Do not start, stop or restart any server. If a script or file the instructions name is missing, say so in one_line and stop: do not rebuild it.`

const FACTS = `.blume/review/facts/platform-live-ui.md and .blume/review/facts/playground-live-ui.md describe the live Platform and Playground, screen by screen, and name a reference capture for each screen under .blume/review/screenshots/_live/.`

const SCOPE = `Work in few, full steps, because every step costs the whole conversation again: read a page's brief, its last result and the page with one command; write a result in one go; run its check and preview in one command. Keep \`notes\` under 600 characters and each \`evidence\` under 300.

Scope: read REVIEW.md, MESSAGING.md and a facts file once, not once per page. Use the sources of truth REVIEW.md names. To settle a doubt about Drools, Kogito, jBPM or KIE Server you may grep docs-backup/kie-docs/, run \`gh search code "<name>" --owner apache --limit 5\`, or fetch one public upstream page. Do not download product code or take animations apart. When a doubt survives three targeted lookups, raise an open item and move on.`

const SELF_CHECK = `Before writing a result, go through it as a skeptic would: a second reviewer will try to refute it. For each edit: is the old text really against the standard or a rule, is the new text right and in the page's voice, does it keep the meaning, the links and every {{ALETYX_*}} token, and is it something REVIEW.md lets a reviewer change? Drop an edit you would not defend to the page's author. For each open item: is the evidence real, could an edit within the rules close it instead, and does the text tell its owner what is needed?`

const PER_PAGE = `For each page, read its brief, then the page. The brief names the last review's result when there is one: read it too, and build on what it established (what each image shows, how a doubt was settled) instead of establishing it again.`

const STANDARD = `- The standard: read every sentence of the page against "The standard: ready to publish". Act on every lint hit in the brief: fix it, or decide it is right in context. This is the main work of the review.
- Open items: go through the page's open comments as REVIEW.md says ("What a reviewer checks"). Close an item with an edit when the rules allow one. Carry what still needs someone into open_items, one question per item, written so its owner can act without opening the page. List comments that are fully resolved under resolved_comments.`

const TIER = {
  ui: `Read once, before the first page: REVIEW.md from "The standard: ready to publish" to the end of "Result file" (these sections are your instructions: follow them exactly); MESSAGING.md; and the facts file of the product your pages are about. ${FACTS}

${PER_PAGE} Look at an image file only if that result does not classify it, or says it is not current. Then check:
${STANDARD}
- Links: act on every problem and note in the brief. A link that answers can still be wrong: where the brief notes a redirect, fetch the target once and confirm it shows what the link text promises.
- Up to date: every label, menu path and step that names the Platform or Playground, against the facts file. Where the facts file settles it, correct the page with a \`ui\` edit. Where it says the thing is not in the product, say so in an open item, and recommend quarantine if the page is about it. Where it is silent, list the statement under ui_claims. Check product names, claims and offers against MESSAGING.md (for a claim about the company or a product, grep .blume/review/site/*.txt), and versions against the doc variables in the brief.
- Screenshots: classify every image. For a Platform or Playground screenshot that is not current, look at the reference captures of that screen: when one shows the same screen in the state the page needs, replace the image with it (set \`file\` to the capture's absolute path and \`caption\` to one sentence of alt text); otherwise set current to no and write an open item that says exactly which state must be captured.
- Similar pages: read the ones the brief scores above 0.25 for contradictions.`,
  eb: `Read once, before the first page: REVIEW.md from "The standard: ready to publish" to the end of "Result file" (these sections are your instructions: follow them exactly), and MESSAGING.md.

These pages are about the Aletyx Enterprise Builds of Drools, Kogito and KIE Server. ${PER_PAGE} Then check:
${STANDARD}
- Links: act on every problem and note in the brief. Where the brief notes a redirect, fetch the target once and confirm it shows what the link text promises.
- Up to date: product names, claims and offers against MESSAGING.md (note its rows on "migration", on the full product names, on the two free trials and on what is not available now). A page that says what Aletyx is must say what the company site says: grep .blume/review/site/*.txt. Versions must agree with the doc variables in the brief.
- Correctness: every step, command and code block. For a class, annotation, configuration property, Maven coordinate, REST path or flag you are not sure exists, look it up as the scope below allows.
- Screenshots: look at an image only when its alt text or its place in the page suggests a screenshot of a product (the Playground, the Platform, an IDE extension) that the last result does not already classify; diagrams and icons need no look. For a Playground or Platform screenshot, compare it with the facts files: ${FACTS} List only product screenshots under images.
- Similar pages: read the ones the brief scores above 0.25 for contradictions.`,
  legacy: `Read once, before the first page: REVIEW.md from "The standard: ready to publish" to the end of "Result file" (these sections are your instructions: follow them exactly).

These are legacy pages (dc/: earlier Decision Control releases) or quarantined pages. REVIEW.md says what is checked on each ("What a reviewer may change"): the product content, product names and screenshots of a legacy page are not checked against the current product, and a quarantined page gets only its notice and its links checked. ${PER_PAGE} Then check:
- A legacy page against the standard for clarity, objectivity and wholeness: read every sentence, and act on every lint hit in the brief (fix it, or decide it is right in context). The gray legacy notice stays at the top.
- A quarantined page: its top callout says why it is there, what would bring it back and who decides.
- Links: act on every problem and note in the brief.
- Open items: go through the page's open comments. Close an item with an edit when the rules allow one; carry what still needs someone into open_items, one question per item; list comments that are fully resolved under resolved_comments. A legacy page stays red while anything but gaps and polish is open.`,
}

const reviewPrompt = b => `${PRE}

Your batch is listed in .blume/review/batches/${b.key}.md: the pages, in order, each with its state, its brief, its page file, its result file and its check and preview commands. Take the pages one at a time and finish each before the next. Skip a page whose state says it only needs its second reviewer.

${TIER[b.tier]}

${SELF_CHECK}

Write each page's result to its result file, in the REVIEW.md format, with "stage": "reviewed". Run its check command, and correct the file until it prints OK. Then run its preview command and read your edits as before and after: fix any that reads worse than what it replaces.

${SCOPE}

${LIMITS} Do not use a browser.

Return the summary fields for each page you reviewed, in the order of the batch list.`

const verifyPrompt = b => `${PRE}

You are the second reviewer of the pages listed in .blume/review/batches/${b.key}.md. A first reviewer wrote a result for each (the result file in the list). Nothing has been applied yet: you are the last check before it is.

Read once: REVIEW.md from "The standard: ready to publish" to the end of "Second reviewer" (that last section is your job: follow it exactly)${b.tier === 'legacy' ? '' : ', and MESSAGING.md'}.${b.tier === 'legacy' ? ' These are legacy (dc/) or quarantined pages: REVIEW.md says how little of their product content is checked.' : ` For the UI of the Platform or Playground: ${FACTS}`}

For each page, in order:
1. Run its preview command. It prints every edit as a before and an after, and writes the page as it will read to .blume/review/preview/<slug>.md. Read the page's brief, then the edits.
2. Refute. Take the edits one by one, as "Second reviewer" says. For every edit that changes what the page says, find the proof yourself. Drop an edit that fails; correct one that is right in intent and wrong in wording; when in doubt, drop it and raise an open item.
3. Read .blume/review/preview/<slug>.md from top to bottom as a reader who has never seen the page, against the standard. Fix what still falls short, with the kinds of edit a second reviewer may add. Every lint hit in the brief must end up fixed, or right in context.
4. Check each open item: is it real (look at its evidence), does an edit within the rules close it (then make the edit and remove the item), is it a duplicate, is its kind right, can its owner act on it without opening the page? Rewrite what is unclear.
5. Check a quarantine or merge recommendation as "Second reviewer" says. If the page can be kept with edits and open items, set recommend to keep.
6. Set the flag from what is left and "stage": "verified", write the result back to the same file, and run its check command until it prints OK. Run the preview command once more: every edit must apply.

Leave alone what is right. A result you cannot fault is a good outcome: do not add edits for their own sake. If a page in the list has no result file, say so in its one_line and go on.

${SCOPE}

${LIMITS} Do not use a browser.

Return the summary fields for each page, in the order of the batch list.`

const BROWSER_RULES = `Browser:
- Load the tools in ONE ToolSearch call: "select:mcp__claude-in-chrome__tabs_context_mcp,mcp__claude-in-chrome__tabs_create_mcp,mcp__claude-in-chrome__navigate,mcp__claude-in-chrome__computer,mcp__claude-in-chrome__read_page,mcp__claude-in-chrome__find,mcp__claude-in-chrome__get_page_text,mcp__claude-in-chrome__browser_batch,mcp__claude-in-chrome__tabs_close_mcp".
- Call tabs_context_mcp, then create your own tab with tabs_create_mcp and work only in it. Other tabs belong to other reviewers. Close your tab when you finish.
- Another reviewer may be using another tab of the same window at the same moment. If a capture shows a different application, or a half-drawn screen, take it again. Do not resize the window.
- read_page with filter "interactive" lists every control of a screen by name in one call: use it, and get_page_text, for labels and menu paths. Use screenshots for layout and for captures.
- Do not use the product's AI assistant. Do not sign in or out. Do not enter keys or credentials.`

const LANE_TEXT = {
  platform: 'the Aletyx Platform (staging deployment)',
  playground: 'the Aletyx Playground',
  both: 'the Aletyx Platform (staging deployment) and the Aletyx Playground',
}

const browserPrompt = p => `${PRE}

Your page: \`${p.slug}\`. Its text has been reviewed against the facts files, and a second reviewer has confirmed the result. What is left needs the live product: ${LANE_TEXT[p.browser_lane]}.

Read REVIEW.md, sections "Result file" and "Browser pass (Platform and Playground)": they are your instructions, and they say what you must not do in the product. Then read the facts file of the product (${FACTS}), the page (.blume/review/notion/${p.slug}.md) and its result (${finalFile(p.slug)}). The result says what is left: images with current "no" and no file, and the ui_claims entries.

${BROWSER_RULES}
- The Platform address redirects to another host on the same domain. Navigate once, read the address you landed on from the tab context, and use that host from then on. Never put actions on two different hosts in one browser_batch.
- The Platform is read only, and its editors autosave: do not drag, type into or otherwise alter a model there.
- In the Playground, reuse the items earlier reviewers created (the facts file lists them) and create a new one only when you need a clean state. Delete nothing.

Do only what is left: retake each image that is not current (bring the product to the state the page needs, capture it, save it under .blume/review/screenshots/${flat(p.slug)}/ as REVIEW.md says, look at the saved file), and check each ui_claims entry. When you learn something the facts file does not say, add it there.

Before changing the result, keep the first version:
  cp ${finalFile(p.slug)} .blume/review/results/${flat(p.slug)}.verified.json
Then write the updated result back to ${finalFile(p.slug)}: add your \`ui\` edits; set current, file and caption on the images you retook; remove the open items you resolved and add one for what you could not do; clear the ui_claims you settled; set the flag from what is left; keep "stage": "verified". Run
  python3 scripts/review-notion.py check ${p.slug} ${finalFile(p.slug)}
until it prints OK.

Budget: about 40 browser calls, up to 80 for a tutorial with more than ten screenshots. If a state cannot be reached in about ten actions, record that and move on.

${LIMITS}

Return the summary fields for the page.`

const SURVEY = {
  platform: `Product: the Aletyx Platform, staging deployment, at dc-saas-stage.aletyx.services/#/ . The address redirects to another host on the same domain: navigate once, read the address you landed on from the tab context, and use that host from then on. Never write either address in any file.

The Platform is READ ONLY for you. Open, navigate, expand, hover, open menus and dialogs and cancel them. Do not create, save, publish, run, complete, delete or change anything. The editors autosave: do not drag, type into or otherwise alter a model, and do not click Blank, Sample, Empty workspace, Import, an example's open or copy action, Publish unit, Add files, Run, or anything that submits. If seeing a screen would need one of those, write that it was not seen and why.

Map, at least: the header and the home page; Build (Workspace and an open workspace, Data tables, Examples); each editor you can reach by opening an existing draft; Operate (Units, one unit with each of its tabs, Executions, one execution's record); Work (Tasks, Forms, Ask); settings, the user menu, the About dialog with the build version; where the AI assistant is reached from and what its panel offers before anything is typed.`,
  playground: `Product: the Aletyx Playground at https://playground.aletyx.ai/ .

In the Playground, files live in this browser only. Creating a file from Blank or Sample is fine, and so is editing a file you created. Do not open, change or delete the files that were there before. Do not connect a Git account and do not enter an AI Assistant key.

Map, at least: the home page; each file type from Sample: what the sample is called and contains, and its editor; how a model is run or tested, with what the result looks like; data types and included models; the item page; import, upload and download; Settings; the About dialog with the build version; where the AI assistant is reached from; what happens to work when the page is reloaded. Record plainly what is NOT there (deploy, share, Git, accelerators, sign-in, extended services), since older pages describe it.`,
}

const surveyPrompt = product => `${PRE}

Before any page is reviewed, you map the live user interface of one product, so that every reviewer after you can check a page against it without opening a browser. If .blume/review/facts/${product}-live-ui.md exists, read it, keep what still holds and bring it up to date.

${SURVEY[product]}

${BROWSER_RULES}

Write .blume/review/facts/${product}-live-ui.md: a factual map of the product as it is today, for a reader who has never seen it.
- Start with the date, the build version, and how to tell that the file is out of date.
- One section per screen, in the order a reader meets them: how to reach it, its exact title, and every visible label, button, tab, column, menu item and empty-state text, spelled as on the screen. Say what a control does only when you saw it.
- A section "Not in the product" listing what you looked for and did not find, and a section "Not seen" for what you could not open, and why.
- No opinions and no advice on the docs. No address, host name, e-mail or token.

Reference captures: for each main screen, capture it (screenshot, or zoom on a region, with save_to_disk: true), copy the saved file to .blume/review/screenshots/_live/${product}/<nn>-<screen>.jpg, Read the copy to make sure it shows the right screen, and name it in that screen's section of the facts file. Reviewers use these to replace the docs' outdated screenshots, so capture clean, typical states.

Aim for about 80 browser calls. ${LIMITS}

Return a short summary. In \`changed\`, name what differs from the earlier facts file, if there was one.`

const surveyCheckPrompt = product => `${PRE}

.blume/review/facts/${product}-live-ui.md maps the live user interface of one product, as it was on the date at its top. Reviewers check docs pages against it without opening a browser, so it must still be true. Find out whether it is, and bring it up to date where it is not.

${SURVEY[product]}

${BROWSER_RULES}

1. Read the facts file. Open the product and read its build version (the About dialog).
2. Whether or not the build changed, visit each main screen the file describes, once, and compare its title, labels, buttons, tabs and menu items with the file (read_page with filter "interactive" lists a screen's controls in one call).
3. Where the product differs, correct that section of the file and retake the screen's reference capture under the same file name (capture with save_to_disk: true, copy it over the old one, Read the copy).
4. Under the first heading of the file, add the line "Checked on ${DATE}: build <version>." followed by what changed since the date the file gives, or "No change since <that date>."
Do not rewrite sections that still hold. No address, host name, e-mail or token in the file.

Aim for about 40 browser calls; a product that changed a lot may take 80. ${LIMITS}

Return a short summary. In \`changed\`, name each screen or label that differs from what the file said (an empty list if nothing does).`

const SURVEY_SUMMARY = {
  type: 'object',
  properties: {
    product: { type: 'string' },
    build_version: { type: 'string' },
    screens: { type: 'integer' },
    captures: { type: 'integer' },
    changed: { type: 'array', items: { type: 'string' } },
    not_seen: { type: 'array', items: { type: 'string' } },
  },
  required: ['product', 'build_version', 'screens', 'captures', 'changed', 'not_seen'],
}

// One browser reviewer per product at a time. A page that needs both products waits for both lanes.
const lanes = { platform: Promise.resolve(), playground: Promise.resolve() }
const inLane = (lane, job) => {
  const keys = lane === 'both' ? ['platform', 'playground'] : [lane]
  const run = Promise.all(keys.map(k => lanes[k])).then(job, job)
  const settled = run.catch(() => null)
  keys.forEach(k => { lanes[k] = settled })
  return run
}

// At most LIMIT reviewers at once. Three queues, served in order: second reviewers first (finish what is
// started, so an interrupted run leaves verified pages), then the UI batches, then the rest.
let active = 0
const queues = [[], [], []]
const pump = () => {
  while (active < LIMIT) {
    const next = queues[0].shift() || queues[1].shift() || queues[2].shift()
    if (!next) return
    active++
    next()
  }
}
const limited = (priority, job) =>
  new Promise(resolve => {
    queues[priority].push(() => {
      Promise.resolve()
        .then(job)
        .catch(() => null)
        .then(result => {
          active--
          resolve(result)
          pump()
        })
    })
    pump()
  })
const opts = (label, phaseName, b, schema) => ({ label, phase: phaseName, schema, effort: b.effort || 'medium', ...(b.model ? { model: b.model } : {}) })

// The survey runs in the browser lanes while the Enterprise Builds and legacy batches start. The UI batches wait for it.
let survey = null
const surveyDone = args.survey
  ? Promise.all(
      LANES.map(product =>
        inLane(product, () =>
          agent(args.survey === 'check' ? surveyCheckPrompt(product) : surveyPrompt(product), {
            label: `survey:${product}`,
            phase: 'Survey',
            schema: SURVEY_SUMMARY,
            effort: 'high',
            ...SIDE,
          }),
        ).catch(() => null),
      ),
    ).then(results => {
      survey = results.filter(Boolean)
      log(`survey: ${survey.map(r => `${r.product} ${r.build_version}, ${r.changed.length} changes`).join('; ') || 'did not finish'}`)
    })
  : Promise.resolve()

const notReviewed = []
const notVerified = []
const browserJobs = []
const browserWanted = []
let browserStarted = 0

const runBatch = async b => {
  if (b.tier === 'ui') await surveyDone
  let reviewed = []
  if (b.review) {
    const r = await limited(b.tier === 'ui' ? 1 : 2, () => agent(reviewPrompt(b), opts(`review:${b.key}`, 'Review', b, BATCH_SUMMARY)))
    if (!r) {
      notReviewed.push(b.key)
      return []
    }
    reviewed = r.pages
  }
  const v = await limited(0, () => agent(verifyPrompt(b), opts(`verify:${b.key}`, 'Verify', VERIFY, BATCH_SUMMARY)))
  if (!v) {
    notVerified.push(b.key)
    return reviewed.map(p => ({ ...p, tier: b.tier, batch: b.key, verified: false }))
  }
  const pages = v.pages.map(p => ({ ...p, tier: b.tier, batch: b.key, verified: true }))
  for (const p of pages) {
    if (p.browser_lane === 'none' || p.recommend !== 'keep') continue
    browserWanted.push(p.slug)
    // A product that cannot be opened in this run is left out: a page that needs both gets the other one.
    if (p.browser_lane === 'both' && LANES.length === 1) p.browser_lane = LANES[0]
    if (!LANES.includes(p.browser_lane) && p.browser_lane !== 'both') continue
    if (browserStarted >= BROWSER_CAP) continue
    browserStarted++
    browserJobs.push(
      inLane(p.browser_lane, () => agent(browserPrompt(p), { label: `browser:${p.slug}`, phase: 'Browser', schema: PAGE_SUMMARY, effort: 'medium', ...SIDE }))
        .catch(() => null)
        .then(r => ({ slug: p.slug, done: Boolean(r), result: r })),
    )
  }
  return pages
}

const pages = (await Promise.all(BATCHES.map(runBatch))).flat()
await surveyDone
const browsed = await Promise.all(browserJobs)

const latest = Object.fromEntries(pages.map(p => [p.slug, p]))
browsed.filter(b => b.done).forEach(b => { latest[b.slug] = { ...latest[b.slug], ...b.result, browser: true } })
const all = Object.values(latest)
const count = f => all.filter(p => p.flag === f).length
const started = new Set(browsed.map(b => b.slug))
log(`${all.length} pages: ${count('green')} green, ${count('review')} review, ${count('red')} red; ${notReviewed.length} batches not reviewed, ${notVerified.length} not verified`)
return {
  survey,
  pages: all.length,
  verified: all.filter(p => p.verified).length,
  flags: { green: count('green'), review: count('review'), red: count('red') },
  edits: all.reduce((n, p) => n + (p.edits || 0), 0),
  risky_edits: all.reduce((n, p) => n + (p.risky_edits || 0), 0),
  open_items: all.reduce((n, p) => n + (p.open_items || 0), 0),
  images_replaced: all.reduce((n, p) => n + (p.images_replaced || 0), 0),
  browser_done: browsed.filter(b => b.done).map(b => b.slug),
  browser_failed: browsed.filter(b => !b.done).map(b => b.slug),
  browser_not_run: browserWanted.filter(slug => !started.has(slug)),
  batches_not_reviewed: notReviewed,
  batches_not_verified: notVerified,
  check_failed: all.filter(p => p.check_ok === false).map(p => p.slug),
  recommendations: all.filter(p => p.recommend !== 'keep').map(p => ({ slug: p.slug, recommend: p.recommend, one_line: p.one_line })),
}
