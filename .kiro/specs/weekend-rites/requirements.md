# Spec: weekend-rites (LEAN)

> **Status:** DRAFT for the maintainer's review, 28 Nov 2026. Feature freeze: Sun 29 Nov 23:59.
> **Goal:** a user on the Death Certificate of a dead package opens the **Last Rites** modal, sees a deterministic diff that replaces the package, confirms, and Graveyard opens a **draft** pull request on the user's repo through the Graveyard Rites GitHub App. Demo target: `olajaido/haunted-house`.
> **Covers PRD:** F5 Reincarnate (RR-1 to RR-6), §9.3 screen 5 (Last Rites modal), §13 T1, T5, T6, T7, §10.4 (`RITE#`, `RL#`), §10.5 (rites routes), Appendix B, and the cross-cutting plan for all three weekend specs (`iam-plan.md`, feature flags).
> **Features (the three the maintainer named):** `rite-reincarnate`, `github-app-pull-requests`, `last-rites-modal`.
> **Out of scope here (other specs):** Seal the Crypt, narrate, report, Vigil, SBOM upload, observability dashboard (`weekend-p1`); Séance, Necromancy, Gravedigger (`weekend-p2`).
> **Source of truth:** `docs/PRD.md` §8.5, §9.3, §13; `.kiro/steering/{product,security,tech,structure,terraform,testing,pr-voice}.md`; specs `infra-foundation`, `infra-edge`, `scan-backend`, `ui-core`; `iam-plan.md` (this directory).
> **Lean rules (maintainer):** normal tests only (pytest, Vitest, `terraform test` with mocks, one Playwright smoke); no mutation checks. The agent never runs `terraform plan/apply`, `terraform init` against a backend or the `aws` CLI, and never reads `~/.aws` or `AWS_*` (§0). Every real apply and every AWS or GitHub console step is a MANUAL task. Nothing is committed by the agent.

## Glossary

| Term | Meaning |
|------|---------|
| **Rite** | One planned change for one dead package in one scan, stored as `RITE#<riteId>`. |
| **Plan** | The rite's computed result: classification, files, unified diff, warnings. Produced without writing to GitHub. |
| **Class** | `native` (a built-in replaces it), `removal` (the dependency is not needed), `drop-in` (same API, new name), `migration` (API differs; plan only). |
| **Lockfile mode** | `edited` (Graveyard changed the lockfile by a safe, deterministic edit), `instructions` (the PR tells the user which command to run in their own CI), `none` (no lockfile). |
| **Allowed repo** | A repository listed in SSM `/graveyard/<env>/rites/allowed-repos`. In the public demo it is `olajaido/haunted-house` only. |
| **Flag** | An SSM parameter `/graveyard/<env>/flags/<name>` with the value `on` or `off`. |
| **MVP line** | The smallest version that meets the PRD's intent. Everything below the line in each section is "beyond the MVP" and is still in `tasks.md`, after the MVP tasks. |

## 1. Bootstrap and IAM (WR-IAM)

| ID | Requirement |
|----|-------------|
| WR-IAM-1 | THE bootstrap SHALL be applied **once**, before any feature work, and SHALL contain every CI-role and boundary change that `iam-plan.md` lists for all three weekend specs. |
| WR-IAM-2 | THE workload boundary SHALL be restructured into three policies per env (`base`, `ai`, `sfn`) as in `iam-plan.md` §3, each at most 5,000 characters (at least 1,100 spare). The sizes SHALL be pinned by a test. |
| WR-IAM-3 | THE apply roles' `CreateWorkloadRoles` condition SHALL list exactly the three boundary ARNs of the role's own env, and no other change SHALL be made to the CI roles unless `iam-plan.md` §4 lists it. |
| WR-IAM-4 | `bedrock:InvokeModelWithResponseStream` SHALL appear in no boundary and no role policy. |
| WR-IAM-5 | THE repository SHALL contain `infra/iam-audit.json` (every Terraform resource type used under `infra/modules` and `infra/envs`, with its provider calls and the Sid that covers it) and a CI guard that fails when a type is used that the file does not list. |
| WR-IAM-6 | EVERY task that adds a Terraform resource type that was never applied before SHALL be scheduled so that the type reaches dev in an early PR that precedes every feature needing it (`weekend-p1` T1; iam-plan §8). |
| WR-IAM-7 | THE env roots SHALL assign boundaries by role kind (iam-plan §3.3) and a test SHALL assert the mapping. |

## 2. Feature flags (WR-FLAG)

| ID | Requirement |
|----|-------------|
| WR-FLAG-1 | EVERY user-visible feature of the three weekend specs SHALL sit behind a flag named in `design.md` §3: `rites`, `seal`, `narrate`, `report`, `upload`, `vigil`, `seance`, `necromancy`, `vigil-schedule`. An unfinished feature SHALL ship with its flag `off` and SHALL then be invisible and unreachable. |
| WR-FLAG-2 | Flags SHALL live in SSM `/graveyard/<env>/flags/<name>`, created by Terraform with the value `off` and `ignore_changes = [value]`, so the maintainer flips a flag by hand without a deploy. |
| WR-FLAG-3 | A flag read that fails, or a value other than `on`, SHALL mean `off` (fail closed). |
| WR-FLAG-4 | THE API SHALL expose `GET /v1/features` returning `{flags: {<name>: boolean}}`, and every route of a flagged feature SHALL answer `404` `application/problem+json` when its flag is off, as if the route did not exist. |
| WR-FLAG-5 | THE web app SHALL read `/v1/features` once per session and SHALL hide every entry point of a feature whose flag is off. IF the request fails THEN every flag SHALL be treated as off. |
| WR-FLAG-6 | WHILE the existing kill switch (`kill-switch` = `true`) is on, THE rites, upload and Séance features SHALL behave as off and SHALL return the kill-switch problem the scan route already uses; narrate SHALL write fallback narratives only (WP1-NAR-10); the report, which reads stored data, SHALL keep working (WP1-REP-8). |
| WR-FLAG-7 | Each task of the three `tasks.md` files SHALL be mergeable and deployable to dev on its own, with its flag `off`, without breaking an earlier task. |

## 3. GitHub App, secret and manual setup (WR-GH)

| ID | Requirement |
|----|-------------|
| WR-GH-1 | THE Graveyard Rites app SHALL have exactly these permissions: **Contents: Read and write**, **Pull requests: Read and write**, **Metadata: Read-only** (mandatory). It SHALL have no other permission (no Checks, Workflows, Issues, Actions, Administration, Members) and no webhook (Active unchecked). Seal the Crypt and Necromancy need nothing more (`design.md` §4). |
| WR-GH-2 | THE app SHALL be installed on **selected repositories** only. Today: `olajaido/haunted-house`. |
| WR-GH-3 | THE app's private key SHALL be stored in Secrets Manager as `graveyard/<env>/github/rites`, as the raw PEM text (not JSON), loaded by the maintainer with `file://`. Terraform SHALL create the empty container only. |
| WR-GH-4 | THE app ID SHALL be stored in SSM `/graveyard/<env>/github/rites/app-id`. The installation ID SHALL NOT be stored: it is looked up per repository at run time. |
| WR-GH-5 | THE reader app and the rites app SHALL stay separate (security.md): `fetch`, `autopsy` and `seance` use the reader secret, only `rites` uses the rites secret. |
| WR-GH-6 | THE rotation runbook `docs/runbooks/rotate-github-app-key.md` SHALL exist before the flag `rites` is turned on in prod. |

## 4. rite-reincarnate (WR-RITE)

PRD: RR-1 to RR-4.

| ID | Requirement |
|----|-------------|
| WR-RITE-1 | WHEN a rite is requested for a dead package THE SYSTEM SHALL propose alternatives in this order: the vendored e18e **module-replacements** snapshot (npm), then the curated `alternatives.yaml` (PyPI, and npm overrides). (RR-1 1 and 2; LLM candidates, RR-1 3, are beyond the MVP.) |
| WR-RITE-2 | THE e18e snapshot and `alternatives.yaml` SHALL be vendored in the repo with their licence, source commit and SHA-256. The system SHALL NOT fetch either at run time. |
| WR-RITE-3 | THE SYSTEM SHALL autopsy every proposed alternative that is a package, through the existing scoring entry point (`core.verdict`), and SHALL discard any that is not Alive or Resting, is Cursed, is absent from its registry, or has no resolvable latest version. (RR-2) |
| WR-RITE-4 | THE SYSTEM SHALL read each candidate's licence from registry metadata. A permissive original with a copyleft candidate SHALL be flagged in the plan and ranked below every non-flagged candidate. An unknown licence SHALL be flagged. |
| WR-RITE-5 | WHERE the replacement is `native`, `removal` or `drop-in` and a curated codemod rule exists THE SYSTEM SHALL produce a complete unified diff: the manifest change, the lockfile change or instructions, and the import and call-site rewrites. (RR-3) |
| WR-RITE-6 | WHERE the replacement is a `migration` or no rule exists THE SYSTEM SHALL produce a **plan**: affected files with line numbers, an API mapping table from the curated entry (never invented), and a risk rating. The PR for a plan SHALL add `TODO(graveyard)` markers at the call sites and SHALL NOT change the manifest. (RR-4) |
| WR-RITE-7 | CODEMODS SHALL be deterministic rules (ast-grep for JS/TS, LibCST for Python). The rewritten file SHALL parse. Applying a rule twice SHALL equal applying it once. No language model SHALL write or choose any code in the MVP. |
| WR-RITE-8 | THE manifest and lockfile edits SHALL follow `design.md` §6: no install, no script, no network call to a registry other than metadata reads. A file whose text does not round-trip through the editor unchanged SHALL NOT be edited (`UNSUPPORTED_FORMAT`). |
| WR-RITE-9 | A rite SHALL be generated only for a scan whose ref is the repository's default branch (or unspecified), and only for a repo where the Rites app is installed. Otherwise the plan SHALL fail with `REF_NOT_DEFAULT` or `APP_NOT_INSTALLED`. |
| WR-RITE-10 | THE plan SHALL be idempotent: the same scan, package, type and alternative SHALL return the same `riteId` and the same diff. |
| WR-RITE-11 | Limits SHALL be: at most 50 files per rite, 200 KB per file read, 1 MB of diff, 25 seconds of work. A breach SHALL fail with a fixed code (`RITE_TOO_LARGE`, `RITE_TIMEOUT`). |

**MVP line for WR-RITE.** In: npm (`package.json` with `package-lock.json` v2/v3) and PyPI (`requirements.txt` with pinned lines); alternatives from the e18e snapshot and a curated `alternatives.yaml` seeded for the haunted-house packages; classes `native`, `removal`, `drop-in`, `migration`; codemod rule kinds `module_rename`, `call_rewrite`, `removal`; plan-only output for everything else. **Beyond the MVP:** pnpm, yarn, poetry and uv lockfile edits; `requirements.txt` with `--hash` lines; LLM-proposed candidates (RR-1 3) and LLM-assisted migration text; a rule library beyond the seed set; preview for repos where the app is not installed.

## 5. github-app-pull-requests (WR-PR)

PRD: RR-5, RR-6, T5, T6, T7.

| ID | Requirement |
|----|-------------|
| WR-PR-1 | WHEN the user confirms a plan THE SYSTEM SHALL open a **draft** pull request from a new branch `graveyard/<type>/<slug>-<riteId prefix>` to the repository's default branch, with one commit. It SHALL NOT push to the default branch, SHALL NOT merge, SHALL NOT mark the PR ready, and SHALL NOT call any merge or ready endpoint. |
| WR-PR-2 | THE target repo SHALL be the scan's own repo, taken from the stored scan. The request body SHALL NOT choose a repo, a branch or a path. |
| WR-PR-3 | THE PR SHALL open only if the repo is in the allowed list **and** the Rites app is installed on it (found with `GET /repos/{owner}/{repo}/installation`). The installation token SHALL be scoped to that one repository with `contents: write` and `pull_requests: write` only. |
| WR-PR-4 | THE PR body SHALL follow Appendix B and `pr-voice.md`: sober, no theme, with the factual cause of death, evidence links, what changed, how to test, a rollback note, the lockfile note, and the stamp "Draft opened by Graveyard (mortality model v2). Review before merging." No third-party text (README, issue, changelog, advisory description, deprecation message) SHALL appear in the body. |
| WR-PR-5 | THE operation SHALL be idempotent: confirming the same rite twice, or retrying after a timeout, SHALL return the same PR. It SHALL find an existing open PR from the rite's branch before creating a branch. |
| WR-PR-6 | THE request SHALL carry `confirm: true` and the `planDigest` the user saw. IF the digest differs from the stored plan THEN the system SHALL refuse with `409 PLAN_CHANGED`. |
| WR-PR-7 | BEFORE writing, THE SYSTEM SHALL re-read every file it will change and SHALL refuse with `409 PLAN_STALE` if any blob SHA differs from the plan's, so the diff always applies cleanly. |
| WR-PR-8 | THE system SHALL refuse any path that is outside the repo, contains `..`, starts with `.git/` or `.github/`, or exceeds the limits of WR-RITE-11. The app has no `workflows` permission, and this rule keeps it from ever trying. |
| WR-PR-9 | THE system SHALL be rate limited with a DynamoDB counter: at most 10 PRs per hour globally and 3 per hour per repo (both in SSM), answering `429` with `Retry-After`. A conditional write SHALL make the check atomic. (RR-6) |
| WR-PR-10 | WHILE the kill switch is on, OR the flag `rites` is off, THE PR route SHALL not open a PR. A separate SSM parameter `rites/pr-enabled` (default `true`) SHALL let the maintainer stop PRs while leaving plans available. |
| WR-PR-11 | THE rites function SHALL emit `RitesPlanned`, `RitesPrOpened`, `RitesPrRefused{reason}` and `GitHubRateLimitRemaining` metrics in namespace `Graveyard/<env>`, and SHALL never log a token, a PEM, file contents or a diff. |
| WR-PR-12 | THE installation token SHALL live only in memory for the call. It SHALL be wrapped (`SecretToken`) so `repr` and `str` cannot leak it. |

**MVP line for WR-PR.** In: allow-list plus installation check; one commit through the Git Data API; draft PR; idempotence; stale and digest checks; both rate limits; metrics. **Beyond the MVP:** opening PRs on any installed repo for a signed-in owner (GitHub user-to-server sign-in with a push-permission check); labels and assignees; PR update on re-plan; a second commit for lockfile regeneration by the user's own workflow.

## 6. last-rites-modal (WR-UI)

PRD: §9.3 screen 5, DC-1 "Last Rites".

| ID | Requirement |
|----|-------------|
| WR-UI-1 | WHEN the flag `rites` is on THE Death Certificate SHALL show a **Last Rites** panel for every Dead, Ailing or Cursed package, with a button that opens the modal. WHEN the flag is off THE panel SHALL NOT render. |
| WR-UI-2 | THE modal SHALL show rite cards for the rite types whose flags are on (Reincarnate at the MVP; Seal and Necromancy appear when their flags are on), each with feasibility (class), effort (S, M or L) and risk. A card with no feasible rite SHALL say why in plain words. |
| WR-UI-3 | WHEN the user picks a card THE modal SHALL request the plan, show a loading state, then a **read-only diff preview** with file names, a unified diff and counts of additions and deletions. Colour SHALL NOT be the only marker (each line has `+` or `-`). |
| WR-UI-4 | THE modal SHALL show the target repo and branch, the lockfile mode with its instruction when it is `instructions`, and every plan warning (copyleft, Node version, risk). |
| WR-UI-5 | THE **Open draft PR** button SHALL stay disabled until the user ticks "I understand this opens a draft pull request on `<owner/repo>`". WHEN the plan is not eligible (repo not allowed, app not installed) THE button SHALL be absent and the modal SHALL offer **Download patch** (client-side) and the reason. |
| WR-UI-6 | AFTER the PR opens THE modal SHALL show the PR link, the PR number and a note that the PR is a draft; every later open of the same rite SHALL show the same PR. |
| WR-UI-7 | THE modal SHALL show explicit states for: loading, plan failed (with the fixed code's friendly text), stale plan (offer "Refresh plan"), rate limited (with the wait), kill switch ("The crypt is resting"), and network error with retry. |
| WR-UI-8 | THE modal SHALL meet WCAG 2.2 AA: `role="dialog"` with `aria-modal`, an accessible name, a focus trap, Esc to close, focus returned to the opening button, keyboard-only use, reduced-motion respected, 4.5:1 contrast, and the diff as a table with a caption. It SHALL work from 360 px to 4K. |
| WR-UI-9 | In-app text MAY be themed. Everything that becomes PR text SHALL come from the server and SHALL be sober. |

**MVP line for WR-UI.** In: the three-step modal (cards, diff, confirm), a lightweight read-only diff renderer built in the repo (no new dependency, CSP-safe), download patch, all states of WR-UI-7. **Beyond the MVP:** the Monaco diff editor named in PRD §9.3 (loaded lazily from the bundle, not a CDN), split view, per-file collapse, syntax highlighting.

## 7. Security and cost (WR-SEC)

| ID | Requirement |
|----|-------------|
| WR-SEC-1 | Third-party text SHALL NOT enter any rite generation step. The MVP rites call no model. (security.md, T1) |
| WR-SEC-2 | Repository files read for a rite are untrusted data. They SHALL be parsed only by ast-grep and LibCST under the size and time limits of WR-RITE-11, SHALL never be executed, and SHALL never be written outside the diff. (T9) |
| WR-SEC-3 | THE rites role SHALL have no Bedrock permission at the MVP, no reader secret, and no table or bucket access beyond `iam-plan.md` §5. |
| WR-SEC-4 | The GitHub API base URL SHALL be fixed (`https://api.github.com`). Owner and repo SHALL pass the existing `exhume.validate.parse_repo` before any URL is built. (T2) |
| WR-SEC-5 | A `riteId` SHALL be derived from the unguessable `scanId`, so only a holder of the scan link can read or confirm a rite. (T4) |

## 8. Testing (WR-TEST)

| ID | Requirement |
|----|-------------|
| WR-TEST-1 | `backend/rites` SHALL have at least 85% line coverage (testing.md gate). |
| WR-TEST-2 | PROPERTY tests SHALL cover: codemod output parses and is idempotent; the package.json and lockfile editors preserve every untouched byte; `requirements.txt` line editing preserves untouched lines; `riteId` is deterministic. |
| WR-TEST-3 | UNIT tests SHALL cover each refusal of WR-PR-3 to WR-PR-9 with a recorded GitHub fixture (httpx `MockTransport`), and a static test SHALL assert the rites code contains no merge, ready-for-review or default-branch write call. |
| WR-TEST-4 | `terraform test` SHALL assert the boundary properties of `iam-plan.md` §3.3 and the boundary mapping per role. |
| WR-TEST-5 | Vitest SHALL cover the modal states of WR-UI-7 and the flag gating; ONE Playwright smoke SHALL run landing to certificate to modal with the mocked API, plus axe-core with zero serious violations. |
| WR-TEST-6 | THE end-to-end result (a real draft PR on `olajaido/haunted-house` from dev) SHALL be recorded by the maintainer (MANUAL) in `docs/KIRO_JOURNAL.md`. |

## 9. Beyond the MVP, in one list (tasks come after the MVP tasks)

pnpm, yarn, poetry and uv lockfile edits; `--hash` requirements lines; LLM-proposed candidates and LLM-written migration text (adds Bedrock to the rites role policy; no boundary change); signed-in owners opening PRs on any installed repo; plan preview for repos without the app; Monaco diff; PR labels.
