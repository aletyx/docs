# Aletyx messaging specification

How the docs say what Aletyx is, what it does, and what its products are called. The source is the company site, [aletyx.ai](https://aletyx.ai/). The docs use the same terms and make the same claims, so a reader who arrives from the site finds the same company.

- **Source read on:** 2026-11-25.
- **Pages read:** home, Aletyx Platform, Aletyx AI Assistant, Pricing, Our Story, Modernization, Mortgage AI Governance, the three Enterprise Build pages, Community tools, and the article "The enterprise harness: putting business logic to work".
- **When the site changes,** re-read it, update this file, and change the date above. The site wins over this file.

## Positioning

- **Tagline:** "The harness for regulated industries."
- **What Aletyx does, in one line:** "Aletyx makes AI agents follow your rules. And proves it."
- **The problem:** "The gap isn't capability. It's accountability." Agents are shipping in regulated industries, but most only draft and assist, because nobody can defend what they decide.
- **The call:** "Move AI agents into core business."
- **The company:** "the harness company for regulated industries", and "the team behind Drools, jBPM, KIE Server and Kogito".

Standard description, for a page that has to say what Aletyx is:

> The harness for regulated industries. Aletyx turns your PDFs and spreadsheets into executable rules. AI agents follow them, and your auditor can check why.

Short form, for descriptions and cards:

> The harness for regulated industries. Turn PDFs and spreadsheets into executable rules that AI agents follow, with an audit record for each execution.

In the docs, both descriptions say "documents and spreadsheets" where the site says "PDFs and spreadsheets" (see Words to use).

What "harness" means: an enterprise harness connects intelligence to how a company works, giving agents the context, identity, access and operational controls they need. Aletyx's part is company-owned executable business logic: rules that people can review, test, approve, and use to understand the decisions made in their name.

## How it works

The site always tells the story in three steps. Docs that explain the product end to end follow the same order.

1. **Capture the rules.** Your policies, from PDFs to spreadsheets, become executable rules, drafted by Aletyx AI Assistant.
2. **Review and approve the rules.** Your team reviews, tests and versions the rules before anything runs, with permissions and release approvals you control. Then it publishes a version.
3. **Execute the approved rules.** AI agents and applications run the published version. Every answer carries an audit record: the inputs, the version, the rule, and the result.

## Propositions

Each line is a claim the site makes. Docs may make the same claim in the same words. Docs must not make a stronger one.

| Proposition | How the site says it |
| --- | --- |
| Documents become rules | "Start with the document you already have." "Your document becomes rules your systems can run." |
| People approve before anything runs | "Your team reviews the rules before anything runs." "You approve every edit." |
| Agents cannot talk their way around the rules | "Even the CEO has to follow the rules." A request in the conversation does not change the published rules. To change the outcome, the team changes the model and publishes a new version. |
| Every execution is recorded | "Every answer comes with an audit record." "Your auditor can check why." |
| Repeatable results | "Same inputs, same outputs." |
| The right version answers | "A 2022 loan runs on 2022 rules." Every published version stays available, and each request runs the version that applies to it. |
| The rules outlast the model | "Change AI models. Keep your business rules." "Your business rules belong to you." |
| People stay in the loop | "Some requests need a person. Your rules say which." |
| Bring your own agent | "Connect the agent you already use through MCP." Published skills let any agent run your rules and return the result with its audit record. |
| It runs where you run | "On your own infrastructure." Rules and audit records stay with you. |
| No rewrite | "If it runs on Drools or KIE Server, it runs on Aletyx." "Swap your runtime, not your code." A drop-in upgrade, no rewrite required. |
| The team | Nearly two decades contributing to Drools, jBPM and Kogito, and leading the portfolio at Red Hat and IBM. The open-source technology has 8M+ monthly downloads. |

## Product names

Write the full name on first mention in a page. The site usually writes it without "the" ("in Aletyx Platform", "ask Aletyx AI Assistant"), though "the Aletyx Playground" and "the Platform" also appear. There is no "Aletyx build of jBPM".

| Name | What the site calls it | Notes |
| --- | --- | --- |
| Aletyx Platform | "Rules, workflows, and AI agents that follow them" | The main product. Short form: "the Platform". Decision Control and Decision Control Tower are now part of it. |
| Aletyx AI Assistant | "AI that drafts rules you approve" | Motto: "Trust, but verify." It drafts, validates and tests rules, and shows what it changed. Short form: "the assistant". |
| Aletyx Playground | Free, in the browser, no installation | Short form: "Playground". |
| Enterprise Build of Drools, of Kogito, of KIE Server | "Enterprise-supported builds of Drools, Kogito and KIE Server" | Together: "the Enterprise Builds". Site shorthand: Enterprise Drools, Enterprise Kogito, Enterprise KIE Server. |
| Flow | "A visual map of how work moves" | Capitalized. BPMN is also supported for teams that use it. |
| Editions | Origin, Innovator, Horizon, Keystone | Link to [pricing](https://aletyx.ai/pricing/) instead of repeating prices or edition limits, which change. |

Platform vocabulary used on the site: workspace, unit, version, publish, skill, native MCP, task inbox, human task, form, data table, audit record, router, effective date.

## Words to use

| Write | Instead of | Why |
| --- | --- | --- |
| rules, business rules, executable rules | decision logic, decision intelligence, business automation | The site's word for what the customer owns is "rules". Use DMN, DRL, BPMN or "decision table" when the page is about that format. |
| AI agents, agents | AI, GenAI, bots, LLMs (when the actor is an agent) | "Agent" is who follows the rules. Name the language model only when the page is about the model. |
| follow the rules, run the rules, execute the published rules | enforce, constrain, guardrail | The site says agents "follow" rules. |
| review, test, approve, publish | deploy (for rules), govern (as a vague verb) | "Governance" on the site means one thing: who changes and releases rules. |
| audit record | audit trail, audit log, trace | One record per execution: inputs, version, rule, result. |
| accountability; "your auditor can check why" | Accountable AI, explainable AI, trustworthy AI | The site no longer uses "Accountable AI" as a term, and neither do the docs (Julio, 2026-11-25). |
| same inputs, same outputs | deterministic | See CLAUDE.md. "Predictable" also works. |
| workflows; Flow for the Platform feature | process automation, orchestration (as a product category) | "Process" is right for BPMN, jBPM and KIE Server. |
| documents and spreadsheets | PDFs and spreadsheets | The one place the docs differ from the site (Julio, 2026-11-25): "Turn documents and spreadsheets into executable rules". |
| drop-in upgrade, no rewrite | migration | Migration is what the site says the customer avoids. |
| your team, your rules, your auditor | users, the business, stakeholders | The site speaks to the reader in the second person. |
| a person, human approval, human task | human-in-the-loop (as jargon) | |

## Voice

- Short sentences that say one thing. No hype words and no exclamation marks.
- Second person: "your rules", "your team", "your auditor".
- Show a concrete case. The site's running example: a discount policy returns 10% for a Business customer with a five-item order; the CEO asks for 25%; the answer stays 10%, and the audit record shows why.
- Claims the docs can't back up stay out: no "enterprises worldwide", no customer counts. The site's named proof is the Pennymac quote, the Paul Vincent quote, and 8M+ monthly downloads.
- Calls to action on the site: "Talk to a founder" (aletyx.ai/contact) and "See an agent follow the rules".

## Applying this to the docs

- A page that says what Aletyx is uses the tagline once, then the standard description or its short form. Don't repeat the tagline in both the Description and the first sentence.
- Docs teach. Use the terms above in instructions, but don't paste slogans into how-to steps.
- Keep the exact technical name where precision matters: a DMN decision, a DRL rule, a BPMN process, a KIE Server container.
- Product pages describe the product with the line from "Product names", not with the company tagline.
- The CLAUDE.md writing rules still apply: no em dashes, never "deterministic", no staging addresses.

## Open questions

- **The slug `platform/05-faq/accountable-ai`.** The page is now titled "What does accountability mean for AI agents?" and the term is gone from the docs, but the slug still carries it. Renaming it needs a 301 redirect.
- **Mortgage page vocabulary.** The Mortgage AI Governance page still says "explainable", "guardrails" and "audit trails". It reads as older copy. The docs follow the home and Platform pages.
