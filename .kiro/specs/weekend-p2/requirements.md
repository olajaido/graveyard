# Spec: weekend-p2 (LEAN)

> **Status:** DRAFT for the maintainer's review, 28 Nov 2026. Feature freeze: Sun 29 Nov 23:59. These are the PRD's P2 features: they are written now so that nothing is left without a spec, and they ship hidden unless finished.
> **Goal:** **Séance** (grounded Q&A on a Death Certificate), **Necromancy** (fork and patch for a Cursed package with no alternative), the **Gravedigger** Kiro Crew app, and, because it is the remaining P2 line of the PRD and the maintainer asked for all remaining features, **scheduled Vigil rescans with a digest (VG-3)**.
> **Depends on:** `weekend-rites` T0 (bootstrap) and T1 (flags); Séance also needs the guardrail from `weekend-p1` T1 and the `ai` boundary from `weekend-rites` T0; Necromancy needs `weekend-rites` T3 and T7 to T9 (app, plan, PR, modal); VG-3 needs `weekend-p1` T1 (scheduler group); Gravedigger needs the public API and the rites routes.
> **Covers PRD:** SE-1, SE-2 (F9), RR-9 (F5), §15.3 and Q8 (Crew app), VG-3 (F7), §13 T1, T5, T7.
> **Out of scope here:** everything in `weekend-rites` and `weekend-p1`.
> **Source of truth:** `docs/PRD.md`; steering (`security.md`: Séance prompts take third-party text, rite generation never does); `weekend-rites/iam-plan.md`, `weekend-rites/design.md` §3 and §4; the Kiro Crew documentation read on 28 Nov 2026 (listed in `design.md` §5).
> **Lean rules (maintainer):** as in the other two weekend specs.

## Glossary

| Term | Meaning |
|------|---------|
| **Corpus** | The text a Séance answer may come from: the package's README, changelog, last 50 issues and the advisories of its evidence. |
| **Chunk** | A piece of the corpus (about 800 characters) with an ID, a source kind and a source URL taken from the API data, not from the model. |
| **Fork** | A repository the user owns that is a GitHub fork of the package's upstream, with the Rites app installed. |
| **Fix commit** | A commit in the upstream repo that an OSV advisory names as the fix (`references[type=FIX]` or a `GIT` range `fixed`). |
| **Scratch branch** | A new branch in the fork, started at the vulnerable version's tag, holding one commit with the patch. |
| **Crew app** | A Kiro Crew application (`app.json` at the repo root) that adds agents, skills, MCP servers and crons to Kiro Crew. |

## 1. Séance (WP2-SEA)

PRD: SE-1, SE-2, T1.

| ID | Requirement |
|----|-------------|
| WP2-SEA-1 | WHEN a user asks a question (at most 300 characters) on a Death Certificate AND the flag `seance` is on THE SYSTEM SHALL answer only from that package's corpus, with citations: each citation names a chunk, its source kind (`readme`, `changelog`, `issue`, `advisory`), its source URL and a verbatim quote of at most 25 words. |
| WP2-SEA-2 | WHERE the corpus does not contain the answer, OR the retrieval finds nothing relevant, OR any validation fails, THE SYSTEM SHALL answer exactly "the dead do not speak of this." (SE-1) and SHALL show no model text. |
| WP2-SEA-3 | THE corpus SHALL be read with the reader app from fixed GitHub endpoints for the package's resolved repository, and from the OSV record of each advisory ID in the evidence; it SHALL be cached 24 hours; its size SHALL be capped (README and changelog 60 KB each, 50 issues of at most 2 KB, advisories 4 KB each). A package with no resolved repository SHALL get the "dead do not speak" answer with a note that no repository was found. |
| WP2-SEA-4 | THE SYSTEM SHALL select at most eight chunks by deterministic lexical ranking (BM25) before any model call, and SHALL NOT call the model when the best score is below a fixed threshold. |
| WP2-SEA-5 | EVERY chunk and the question SHALL be treated as untrusted: each in its own delimiter with a per-call nonce, sanitised as in `weekend-p1` WP1-NAR-3, checked with the guardrail (`ApplyGuardrail`, INPUT) before the model call, and sent with tool use disabled, no streaming, `maxTokens` 500, `temperature` 0, through the narrate profile. |
| WP2-SEA-6 | THE SYSTEM SHALL validate the model's output as strict JSON `{answer, citations}`: every cited chunk ID is among the chunks sent; every quote appears in its chunk (whitespace and case normalised); at least one citation; the answer is at most 600 characters; every URL in the answer is removed unless it equals a source URL of a cited chunk; no markdown, HTML or code. The URL of each citation SHALL come from the chunk, never from the model. |
| WP2-SEA-7 | THE SYSTEM SHALL limit use: 10 questions per scan per hour and a Séance token cap per day (`bedrock/seance-token-cap`, shared daily counter with narrate), a route throttle, and the kill switch (503). Log no question and no answer text. |
| WP2-SEA-8 | THE certificate SHALL show a Séance panel behind the flag: an input, example questions, the answer with citations as links that open with `rel="noopener noreferrer"`, a live region for the answer, and states for loading, "the dead do not speak of this.", rate limited and error. |

**MVP line.** In: all of the above with BM25. **Beyond:** embeddings (needs another Bedrock model and boundary change: a second bootstrap), multi-turn conversation, more sources (registry description, release notes), per-user history.

## 2. Necromancy (WP2-NEC)

PRD: RR-9, T1, T5.

| ID | Requirement |
|----|-------------|
| WP2-NEC-1 | THE Necromancy card SHALL be offered only for a Cursed package for which Reincarnate found no alternative, when the flags `rites` and `necromancy` are on. |
| WP2-NEC-2 | THE plan SHALL take the fork as input (`owner/name`, validated by the existing repo parser) and SHALL check: the Rites app is installed on the fork and on the project repo; the fork is a GitHub fork whose parent is the package's upstream repo; the fork's owner is the owner of the project repo (user-owned); a tag for the vulnerable version exists in the fork (`v<version>`, `<version>`, `release-<version>`). Each failure SHALL return a fixed code and a friendly text telling the user what to do (fork the repo, install the app, sync tags). Graveyard SHALL NOT create forks. |
| WP2-NEC-3 | THE **patch plan** SHALL list, from the OSV records of the package's advisories: the advisory IDs, the affected function names when the record gives them, and the fix commits. A fix commit is accepted only when its URL or repo is the package's upstream repository on `github.com`. Up to three fix commits SHALL be used. |
| WP2-NEC-4 | THE **patch** SHALL be the upstream fix commit's own diff, applied to the files of the fork at the vulnerable tag by the in-repo patch applier (exact context, bounded line offset). NO model SHALL write, adapt or choose any code. IF any hunk does not apply, or the commit has a binary file, a rename or a missing patch, THEN the plan SHALL be `INFEASIBLE` with the hunks and the fix commit link, and nothing SHALL be written. |
| WP2-NEC-5 | WHEN the user confirms, THE SYSTEM SHALL create one commit on a new scratch branch `graveyard/necromancy/<slug>-<riteId prefix>` in the fork, whose parent is the tag's commit, with the same rules as `weekend-rites` WR-PR-5 to WR-PR-9 (idempotence, digest, staleness, rate limits, path rules), never touching the fork's default branch. |
| WP2-NEC-6 | THE SYSTEM SHALL also open one **draft** PR on the project repo that points the project at the fork's commit: npm: a direct dependency's spec becomes `github:<fork>#<sha>`, a transitive dependency gets an `overrides` entry (the manifest editors of `weekend-rites` §6.4 with the same round-trip check); PyPI: the pinned line becomes `<name> @ git+https://github.com/<fork>@<sha>`. The lockfile is left for the user's CI, as in D-WR-1. |
| WP2-NEC-7 | THE PR body SHALL state the advisories, the upstream fix commit links, that the patch is the upstream diff unchanged, that installing from a git reference can run the fork's build scripts in the user's own environment so the fork commit must be reviewed first, and the rollback. It SHALL carry no third-party text beyond advisory IDs and URLs from the OSV record. |
| WP2-NEC-8 | THE PR operation SHALL apply the project repo's allow-list and both rate limits; the fork write SHALL be allowed only when the fork's owner equals the project repo's owner. |

**MVP line.** In: npm and PyPI, upstream-commit patches that apply cleanly, the fork branch and the project PR. **Beyond:** model-assisted backport of hunks that do not apply (a human-reviewed plan only, never code the model wrote, per T1); patches from advisory pull-request references; automatic fork creation after a sign-in; Go and Maven.

## 3. Gravedigger Crew app (WP2-CREW)

PRD: §15.3, §11.1 (Kiro Crew), Q8, §21.

| ID | Requirement |
|----|-------------|
| WP2-CREW-1 | THE app SHALL live in the separate repository `olajaido/graveyard-gravedigger` with `app.json` at its root (name `gravedigger`, kebab-case; `version`; `displayName`; `description`; `author`; `license`; `minKiroCrewVersion`; `tags`) as the Kiro Crew manifest requires. |
| WP2-CREW-2 | THE app SHALL watch a list of repositories (`watchlist.yaml`) and, through a cron (`crons[]`, default `enabled: false`, nightly), run a **read-only** rescan: it starts a scan for each watched repo through the public API, waits for completion, compares with the last stored result and writes the new Dead, Ailing and Cursed packages to a queue file. The cron SHALL use only read-only tools. |
| WP2-CREW-3 | WHEN the user asks, THE app SHALL draft rites in parallel with one sub-agent per dependency (each with the delegation reason `parent_parallel`), each calling the plan route only, and SHALL return one summary to the main conversation. |
| WP2-CREW-4 | THE app SHALL open no PR without the user's explicit approval in the conversation. The only action that can open a PR SHALL be one script that Crew's tool approval gates (the skill tells the user not to set it to always-allow), and the server's own limits (draft only, allow-list, rate limit) SHALL bound abuse even if approval were bypassed. |
| WP2-CREW-5 | THE app SHALL use the Graveyard MCP server (`uvx` pinned by commit, as in `powers/graveyard/mcp.json`) for package checks, and a small stdlib script for the hosted API calls. Secrets SHALL come from the Crew vault as `secret://NAME` references and SHALL NOT be written to `app.json` or the repo. |
| WP2-CREW-6 | THE app SHALL ship hidden: not listed in the Crew registry, cron disabled, until the maintainer's Q8 decision. |
| WP2-CREW-7 | THE repo SHALL have a README with the install command (`kirocrew app install <git-url>`), the watchlist format, the approval model, a demo transcript, and an offline fixture mode so the skills can be tried without the network. |

**MVP line.** In: manifest, one main agent and one drafting agent, four skills, the stdlib script, the cron (disabled by default), the fixture mode and tests, local install. **Beyond:** a Crew registry pull request (publishing); a persistent bot with goals and heartbeats (the Crew documentation read does not say that an app can ship one, so it is a manual setup); dashboard UI page; Slack approvals.

## 4. Scheduled Vigil rescans (WP2-VGS, PRD VG-3)

| ID | Requirement |
|----|-------------|
| WP2-VGS-1 | WHEN the flag `vigil-schedule` is on THE SYSTEM SHALL start a weekly rescan (Monday 07:00 Europe/London, EventBridge Scheduler) of each repository in SSM `/graveyard/<env>/vigil/watched-repos` (at most 10), through the same start function as the API, and SHALL store the scan IDs on `WATCH#<owner/repo>` items. |
| WP2-VGS-2 | THIRTY MINUTES later a second schedule SHALL compare each repo's new scan with its previous scan and publish a plain-text digest of the packages that became Dead, Ailing or Cursed to the SNS topic `graveyard-<env>-digest`, or a short "nothing new" line. A scan that has not finished SHALL be reported as such and retried next week. |
| WP2-VGS-3 | THE digest SHALL contain only package names, versions, states and evidence links on the allow-listed hosts, all escaped. |
| WP2-VGS-4 | BOTH schedules SHALL start `DISABLED` and the function SHALL be a no-op while the flag is off. The email subscription is made by the maintainer by hand. |
| WP2-VGS-5 | THE PRD says the digest goes by SES. The MVP uses SNS email because SES needs identity verification and DNS records that the CI roles' Route 53 limits do not allow (`iam-plan.md` §4.2); SES is beyond the MVP and needs its own IAM spec. |

**MVP line.** In: the two schedules, the `watch` function, the SNS digest. **Beyond:** SES HTML mail, per-user watch lists (needs authentication), Slack.

## 5. Cross-cutting

| ID | Requirement |
|----|-------------|
| WP2-X-1 | EVERY feature above SHALL sit behind its flag (`seance`, `necromancy`, `vigil-schedule`), or, for the Crew app, behind not being published. |
| WP2-X-2 | EVERY task SHALL merge and deploy to dev alone with its flag `off` (WR-FLAG-7). |
| WP2-X-3 | Séance and Necromancy SHALL need no new IAM beyond `iam-plan.md` §5; the `seance` role has no rites secret, and the `rites` role has no Bedrock permission for Necromancy (the patch is not model-written). |
| WP2-X-4 | PRD cut-lines 1 to 3 (Crew app, Séance, Necromancy) say these are dropped first; this spec keeps them buildable but each task list ends with a clear stop point, so a freeze at any task leaves the repo consistent with its flags off. |
| WP2-X-5 | Tests SHALL be normal; property tests only for the patch applier (`apply(diff(a, b), a) == b` over generated texts), the BM25 ranker (scores are non-negative and a chunk containing every query term outranks one containing none), and the Séance validators. Coverage 85% on `seance` and the new `rites` modules. |
