# Aletyx messaging specification

How the docs say what Aletyx is, what it does, and what its products are called. The source is the company site, [aletyx.ai](https://aletyx.ai/). The docs use the same terms and make the same claims, so a reader who arrives from the site finds the same company.

- **Source read on:** 2026-12-09 (changes since 2026-12-03: the assistant's price is published, BAMOE v8 is "sunsetting" instead of end of life, a new Modernization headline, and new GSE sources on the mortgage page).
- **Pages read:** home, Aletyx Platform and its walkthroughs (aletyx.ai/platform/walkthroughs), Aletyx AI Assistant, Pricing, Free trial, Contact, Our Story, Modernization, the RHPAM end-of-life page, "Red Hat Process Automation Manager alternatives, compared", "IBM BAMOE v8 vs v9", the comparison page "Aletyx vs BAMOE vs Apache KIE", Mortgage AI Governance, the three Enterprise Build pages, Community tools, Consulting, Training, Partners, Resources, the DMN topic page, and the articles "The enterprise harness: putting business logic to work", "AI agents for regulated industries: making them accountable" (titled "Making AI Agents Suitable for Regulated Industries" until December 2026), "RHPAM migration checklist" and "Is Drools 7 Still Supported?".
- **When the site changes,** re-read it, update this file, and change the date above. The site wins over this file. `scripts/review-site.py` saves today's copy and prints what changed since the last one.

## Positioning

- **Tagline:** "The harness for regulated industries."
- **Category, for a reader who does not know the word "harness":** "A business rules engine for AI agents in regulated industries." (the home page headline and title since December 2026).
- **What Aletyx does, in one line:** "Aletyx makes AI agents follow your rules. And proves it."
- **The problem:** "The gap isn't capability. It's accountability." Agents are shipping in regulated industries, but most only draft and assist, because nobody can defend what they decide.
- **The fix:** "Move the decision out of the language model and into something a human can review, version, and defend."
- **The call:** "Move AI agents into core business."
- **The company:** "the harness company for regulated industries", and "the team behind Drools, jBPM, KIE Server and Kogito".

Standard description, for a page that has to say what Aletyx is:

> The harness for regulated industries. Aletyx turns your PDFs and spreadsheets into executable rules that AI agents follow, with an audit record for each execution.

Short form, for descriptions and cards:

> A business rules engine for AI agents in regulated industries. Turn policies into executable rules agents follow, with an audit record for each execution.

In the docs, the standard description says "documents and spreadsheets" where the site says "PDFs and spreadsheets" (see Words to use). The earlier standard description ended "AI agents follow them, and your auditor can check why."; the site changed it in December 2026, and "your auditor can check why" stays in use on Our Story.

What "harness" means: an enterprise harness connects intelligence to how a company works, giving agents the context, identity, access and operational controls they need. Aletyx's part is company-owned executable business logic: rules that people can review, test, approve, and use to understand the decisions made in their name.

Not shipped yet: the same article says Aletyx is "implementing Verified Decision Gates that check evidence before an action is committed". Docs do not present gates, or any check that blocks an action, as available.

Not available now: the site says of its December 2025 announcement of Decision Control Sandbox on AWS, "Update, December 2026: the Sandbox is temporarily unavailable on AWS Marketplace." Docs do not tell readers to subscribe to, launch or buy anything on AWS Marketplace as if it were available (see Open questions).

## How it works

The site tells the story in one order: capture, approve, execute, record. Our Story names the three steps below. The home demo groups them as "Capture and approve the rules", "The agent executes them" and "The audit record". Docs that explain the product end to end follow the same order and finish on the audit record.

1. **Capture the rules.** Your policies, from PDFs to spreadsheets, become executable rules, drafted by Aletyx AI Assistant.
2. **Review and approve the rules.** Your team reviews, tests and versions the rules before anything runs, with permissions and release approvals you control. Then it publishes a version.
3. **Execute the approved rules.** AI agents and applications run the published version. Every answer carries an audit record: the inputs, the version, the rule, and the result.

Moving Drools, jBPM or KIE Server workloads to an Enterprise Build has its own three steps ("Migration in three steps.", "Map it. Swap it. Prove it."). Docs that explain that move follow them:

1. **Diagnose.** Aletyx tools map the dependencies and versions in your repositories. No code changes.
2. **Swap.** Replace the runtime with the Enterprise Build. Your code and rule assets stay untouched.
3. **Validate.** Replay production inputs or regression tests and confirm the results are the same as before.

## Propositions

Each line is a claim the site makes. Docs may make the same claim in the same words. Docs must not make a stronger one.

| Proposition | How the site says it |
| --- | --- |
| Documents become rules | "Start with the document you already have." "Your document becomes rules your systems can run." The assistant also starts from a spreadsheet, an existing model or a prompt: "Have a spreadsheet, a policy document, or an existing model? Start there." |
| Your team writes the rules | "You write the rules. Agents follow them." "Your team writes the rules. Applications and agents run them: same inputs, same outputs." |
| People approve before anything runs | "Your team reviews the rules before anything runs." "Review the rules and run saved tests before anything is published." "You approve every edit." (said of the assistant's edits). The assistant or your own agent can also build, test and publish in one request when asked ("One request. Models, tests, and a published application."), so docs don't say that nothing can be published without a review. |
| Agents cannot talk their way around the rules | "Even the CEO has to follow the rules." A request in the conversation does not change the published rules. To change the outcome, the team changes the model and publishes a new version. A skill guides the agent to make the call. It does not block other paths: "A Skill can guide an agent toward the right call. If another path can commit an action without that call, the guidance alone cannot require it." Docs don't say that Aletyx stops an agent from acting without the rules. |
| Every execution is recorded | "Every answer comes with an audit record." "With an audit record for each execution." "Your auditor can check why." |
| Repeatable results | "Same inputs, same outputs." |
| The right version answers | "A 2022 loan runs on 2022 rules." Every published version stays available, and each request runs the version that applies to it. |
| The rules outlast the model | "Change AI models. Keep your business rules." "Your business rules belong to you." "Keep what you build. Download your models and choose where they run." The assistant works with the DMN standard: you can "download your models and run them in any compatible DMN runtime". |
| People stay in the loop | "Some requests need a person. Your rules say which." |
| Your team builds together | "People and agents work in the same flow, and your team builds it together." "Live multi-user editing and shared data tables keep everyone on the same version." |
| Bring your own agent | "Connect the agent you already use through MCP." On the Platform, MCP is how the agent builds: "Native MCP connects your agent to Aletyx Platform so it can create workspaces, build models, test, and publish." A skill is how it runs published rules: "To run published rules, your agent loads their skill. Aletyx evaluates the rules, and the agent returns the result with links to the model and audit record." The agent keeps the model provider you already use. |
| It runs where you run | "On your own infrastructure." "Aletyx Platform ships as a container that you deploy and operate in your environment." Rules and audit records stay with you. The exception is Aletyx AI Assistant: "what they submit goes to Aletyx to produce the answer, and that is all it is used for." "We don't train on it, and we don't let our model providers train on it." "Keep personal data out of it." Docs don't say that nothing leaves your infrastructure on a page that uses the assistant. |
| No rewrite | "If it runs on Drools or KIE Server, it runs on Aletyx." "Swap your runtime, not your code." "Modernize Drools and jBPM: enterprise support, no rewrite." "A drop-in upgrade for Drools, jBPM, KIE Server, RHPAM, RHDM and BAMOE v8, with CVEs patched and no rewrite required." jBPM workloads run on the Enterprise Build of KIE Server. The claim is no rewrite, not no testing: the move ends with a validation step, and the site's own article says "MVEL expressions still need testing". KIE Server and Drools 7 compatibility depend on the edition (see Editions). |
| Where the alternatives stand | "Red Hat PAM is end of life. Standard support for IBM BAMOE v8 ends September 2027." The site calls BAMOE v8 "sunsetting", "winding down" and "on borrowed time" (standard support ends September 30, 2027), and says BAMOE v9 replaces KIE Server with Kogito. Docs never call BAMOE v8 end of life, and give the date only as the site does. |
| The team | Nearly two decades contributing to Drools, jBPM and Kogito, and leading the portfolio at Red Hat and IBM. The open-source technology has 8M+ monthly downloads. "Aletyx is listed as a commercial support vendor by the Apache KIE project" ([kie.apache.org/community/commercial-support](https://kie.apache.org/community/commercial-support/)). |

## Product names

Write the full name on first mention in a page. The site usually writes it without "the" ("in Aletyx Platform", "ask Aletyx AI Assistant"), though "the Aletyx Playground" and "the Platform" also appear. There is no "Aletyx build of jBPM".

| Name | What the site calls it | Notes |
| --- | --- | --- |
| Aletyx Platform | "Rules, workflows, and AI agents that follow them" | The main product. Short form: "the Platform". Longer line: "Turn PDFs and spreadsheets into executable rules your team can review and approve. Agents and applications run those rules through Aletyx, with an audit record for each execution." (in the docs, "documents and spreadsheets"). Every edition includes "rules, Flow, collaborative modeling, forms, data tables, a unified task inbox, and native MCP", and the Enterprise Builds of Drools and Kogito. Decision Control and Decision Control Tower are now part of it. It is "not a Business Central replacement". |
| Aletyx AI Assistant | "AI that drafts rules you approve" | Motto: "Trust, but verify." It drafts, explains, validates and tests rules, shows what it changed, and keeps each rule linked to its source. It can also build a Flow and publish when asked. Its tests are a draft: "generated tests still need your review". Built into Aletyx Platform and usable in Aletyx Playground. It is optional: your team can turn it on or off, and it needs its own subscription, "priced separately per user", with a free 14-day trial. The pricing page now gives the price ("$95 per user a month"); docs still link to it instead of repeating it, since prices change. A step that uses the assistant says so and links to [aletyx.ai/ai-assistant](https://aletyx.ai/ai-assistant/) for the price; where the task can be done without it, give that path too. Short form: "the assistant". |
| Aletyx Playground | Free, in the browser, no installation | Short form: "Playground". The Playground is free, the assistant inside it is not: "The Playground costs nothing; the assistant itself needs a subscription." |
| Aletyx Enterprise Build of Drools, of Kogito, of KIE Server | "Enterprise-supported builds of Drools, Kogito and KIE Server" | Full names, for the first mention: Aletyx Enterprise Build of Drools ("Drools with v7 and v8 compatibility restored"), Aletyx Enterprise Build of Kogito ("Kogito, hardened, patched and supported"), Aletyx Enterprise Build of KIE Server ("Drop-in KIE Server on Java 21 and Spring Boot 4"). After that: "the Enterprise Build of Drools", "the Enterprise Build". Together: "the Enterprise Builds". Site shorthand, on home and Platform cards: Enterprise Drools, Enterprise Kogito, Enterprise KIE Server. jBPM v7, KIE Server, RHPAM and BAMOE v8 workloads go to the Enterprise Build of KIE Server. The Enterprise Build of Kogito is for Kogito workloads and is not a replacement for jBPM v7. |
| Flow | "A visual map of how work moves" | Capitalized. What it does: "It connects your enterprise systems, calls your rules, and orchestrates the next action." BPMN is also supported for teams that use it. |
| Editions | Origin, Innovator, Horizon, Keystone | Link to [pricing](https://aletyx.ai/pricing/) instead of repeating prices or edition limits, which change. Three things depend on the edition, so docs don't promise them to every reader: "Enterprise governance" (who changes and releases rules), the Enterprise Build of KIE Server, and "Drools 7 compatibility". |
| Aletyx Extension | "Use the Aletyx extension to edit DMN and BPMN models in VS Code, IntelliJ or Cursor." | The IDE extension, also a way to use the assistant. The stores list it as "automation-design": keep that ID in links and install commands only. |
| KIE CVE Monitoring | "Free CVE monitoring for the open source community" | The footer's name for kiecve.aletyx.ai. |

Platform vocabulary used on the site: workspace, unit, model (the file that holds the rules, such as discount-rules.dmn; "decision model" in full, and not an AI model), draft, version, publish, saved tests, skill, native MCP, environment, task inbox, human task, form, data table, audit record, router, effective date.

## Words to use

| Write | Instead of | Why |
| --- | --- | --- |
| rules, business rules, executable rules | decision logic, decision intelligence, business automation | The site's word for what the customer owns is "rules". The file that holds them is a "model" or "decision model". Use DMN, DRL, BPMN or "decision table" when the page is about that format. |
| AI agents, agents | AI, GenAI, bots, LLMs (when the actor is an agent) | "Agent" is who follows the rules. Name the language model only when the page is about the model. |
| follow the rules, run the rules, execute the published rules, under your rules | enforce, constrain, guardrail | The site says agents "follow" rules and work "under your rules". Who does what: the agent collects the facts and calls Aletyx, and "Aletyx evaluates the rules". |
| review, test, approve, publish | deploy (for rules on the Platform), govern (as a vague verb) | "Publish" is the Platform's word for releasing rules. "Deploy" is right for the Platform container, a KJAR, a runtime or an application. Rules can govern ("Your rules governed the action."); a team or Aletyx does not. In the product, governance means who changes and releases rules, and pricing calls it "Enterprise governance". "Mortgage AI Governance" is a solution name. |
| audit record | audit trail, audit log, trace | One record per execution: caller, inputs, version, rule, result. |
| accountability; "your auditor can check why" | Accountable AI, explainable AI, trustworthy AI | The site no longer uses "Accountable AI" as a term, and neither do the docs (Julio, 2026-11-25). |
| same inputs, same outputs | deterministic | See CLAUDE.md. "Predictable" also works. |
| workflows; Flow for the Platform feature | process automation, orchestration (as a product category) | "Process" is right for BPMN, jBPM and KIE Server. The verb is fine: a Flow "orchestrates the next action". "BPMN rules orchestration" is a feature of the Enterprise Build of Drools. |
| documents and spreadsheets | PDFs and spreadsheets | The one place the docs differ from the site (Julio, 2026-11-25): "Turn documents and spreadsheets into executable rules". |
| drop-in upgrade, drop-in replacement, no rewrite; migration for the move to an Enterprise Build | rewrite (as something Aletyx asks of the customer) | A rewrite is what the site says the customer avoids: "Migration in three steps. No rewrite." "Moving to Kogito isn't a migration. It's a rewrite." |
| your team, your rules, your auditor | users, the business, stakeholders | The site speaks to the reader in the second person. |
| a person, human approval, human task | human-in-the-loop (as jargon) | |

## Voice

- Short sentences that say one thing. No hype words and no exclamation marks.
- Second person: "your rules", "your team", "your auditor".
- Show a concrete case. The site's running example is a discount policy in two versions, and a docs page uses one of them, never both. Rules v1.0 (home page): Business under 10 items 10%, Business 10 or more 15%, Private 5%. Revised rules v2.0 (Platform page and walkthroughs): 15%, 20% and 10%. A Business customer orders five items; the CEO asks for 25%; the answer stays 10% under v1.0, or 15% under v2.0, and the audit record shows why.
- Claims the docs can't back up stay out: no "enterprises worldwide", no customer counts. The site's named proof is the Pennymac quote, the Paul Vincent quote, and 8M+ monthly downloads. The home and Enterprise Drools pages also show customer logos: see Open questions.
- Calls to action on the site: "Talk to a founder" (aletyx.ai/contact), "See an agent follow the rules" and "See the drop-in upgrade" (aletyx.ai/modernization). The site has two free trials, so never write "free trial" without saying which: "Start a free 14-day trial" of Aletyx AI Assistant (aletyx.ai/ai-assistant, self-serve, card required) and "Start a free 60-day trial" of Aletyx Platform and the Enterprise Builds (aletyx.ai/free-trial, by request, "No credit card."). Enterprise Build pages point to the 60-day trial.

## Applying this to the docs

- A page that says what Aletyx is uses the tagline once, then the standard description or its short form. Don't repeat the tagline in both the Description and the first sentence.
- Docs teach. Use the terms above in instructions, but don't paste slogans into how-to steps.
- Keep the exact technical name where precision matters: a DMN decision, a DRL rule, a BPMN process, a KIE Server container.
- Product pages describe the product with the line from "Product names", not with the company tagline.
- The CLAUDE.md writing rules still apply: no em dashes, never "deterministic", no staging addresses.

## Open questions

- **The slug `faq/concepts/accountable-ai`.** The page is now titled "What does accountability mean for AI agents?" and the term is gone from the docs, but the slug still carries it. It is the address the page had on the Mintlify site (its Canonical URL), so renaming it means leaving that address and needs a 301 redirect.
- **Mortgage page vocabulary.** The Mortgage AI Governance page still says "explainable", "guardrails" and "audit trails". It reads as older copy. The docs follow the home and Platform pages. Its sources changed on 2026-12-08: Fannie Mae's Information Security and Business Resiliency Supplement, Section 4 ("Effective January 18, 2027. Replaces Lender Letter LL-2026-04") and Freddie Mac Seller/Servicer Guide Section 1302.8. A docs page that cites the GSE rules cites these, not LL-2026-04.
- **AWS Marketplace pages.** The site says the Sandbox is temporarily unavailable on AWS Marketplace (December 2026). The docs pages that walk through an AWS Marketplace deployment or troubleshoot one describe something a reader cannot get today. Decide whether they are quarantined until it returns or keep a notice at the top.
- **Customer logos.** The home and Enterprise Drools pages show the logos of Pennymac, JPMorgan Chase, Dubai Islamic Bank, Omron and UNIR. Whether the docs may name them is not decided. Until it is, the docs name only Pennymac, which the site quotes.
- **The banned word in generated skills.** The SKILL.md that the Platform generates for a published unit contains the word CLAUDE.md bans (it is in the generated skill shown on the walkthroughs page). Decide whether a docs page may show a generated SKILL.md word for word in a code block, and whether to ask product to change the generated text. Docs prose never uses the word.
