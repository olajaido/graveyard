# Spec: weekend-p1 (LEAN)

> **Status:** DRAFT for the maintainer's review, 28 Nov 2026. Feature freeze: Sun 29 Nov 23:59.
> **Goal:** the six P1 features of the PRD, each behind a flag, each deployable alone: **narrate**, **observability dashboard**, **Seal the Crypt**, **Coroner's Report**, **Vigil**, **SBOM upload**.
> **Depends on:** `weekend-rites` T0 (bootstrap, one apply) and T1 (feature flags). Seal also needs the app and secret (`weekend-rites` T3) and the plan, PR and modal tasks (T7 to T9).
> **Covers PRD:** AU-6 and §12.1 (narrate, alarms), §12 (observability, availability), RR-7 and RR-8 (Seal), CR-1 to CR-3 (report), VG-1, VG-2, VG-4 (Vigil), EX-3 and T3 (upload), LD-1 (upload entry), §9.3 screens 6 and 7.
> **Out of scope here:** Séance, Necromancy, scheduled Vigil rescans and the Crew app (`weekend-p2`); server-side PDF, SPDX upload and Synthetics (beyond the MVP lines below).
> **Source of truth:** `docs/PRD.md`; steering (`security.md` untrusted-input rules; `product.md`; `tech.md`; `testing.md`); `weekend-rites/iam-plan.md` (IAM) and `weekend-rites/design.md` §3 (flags), §5.2 (new package checklist); specs `scan-backend`, `mortality-model-v2`, `graveyard-cli`, `dependency-graph`.
> **Lean rules (maintainer):** as in `weekend-rites`: normal tests only; the agent never runs `terraform plan/apply` or the `aws` CLI and never reads `~/.aws` or `AWS_*`; every real apply and console step is MANUAL; nothing is committed by the agent.

## Glossary

| Term | Meaning |
|------|---------|
| **Narrative** | The two-sentence "cause of death" shown on a certificate. `narrativeSource` is `model` (written by the model and validated) or `template` (written by deterministic code). |
| **Evidence payload** | The allow-listed JSON built from a node's signals. The only input to the model. |
| **Untrusted block** | The evidence payload inside random-nonce delimiters, treated as data in every prompt. |
| **Fallback** | The deterministic template used when the model, the guardrail, a validator or a cap says no. |
| **VEX draft** | A CycloneDX document with `vulnerabilities[].analysis.state = "in_triage"`. A human may change it; Graveyard never writes `not_affected`. |
| **Flag** | As in `weekend-rites` (`/graveyard/<env>/flags/<name>`, `on` or `off`). |

## 1. Narrate (WP1-NAR)

PRD: AU-6, §10.6 step 7, §12.1 (Bedrock alarms), `security.md`.

| ID | Requirement |
|----|-------------|
| WP1-NAR-1 | WHEN a scan has been classified AND the flag `narrate` is on THE SYSTEM SHALL write a two-sentence narrative for every Dead, Ailing or Cursed package, using only that package's evidence payload as input. |
| WP1-NAR-2 | THE SYSTEM SHALL call Amazon Bedrock through the EU inference profile named in SSM `/graveyard/<env>/bedrock/narrate-model` (default `eu.anthropic.claude-haiku-5-5`), with the non-streaming Converse API. It SHALL NOT use a `global.` profile, a streaming call, a tool configuration or a managed agent. |
| WP1-NAR-3 | EVERY value in the evidence payload that is not a date, a number, a boolean, a purl or a value from a fixed list SHALL be treated as untrusted: stripped of control and formatting characters, cut to 200 characters, and placed only inside the untrusted block. The block's delimiters SHALL contain a per-call random nonce, and any occurrence of the nonce or of the delimiter text inside a value SHALL be removed. |
| WP1-NAR-4 | BEFORE the model call THE SYSTEM SHALL apply the Bedrock Guardrail (prompt-attack filter, Classic tier) to the untrusted block with `ApplyGuardrail` (source INPUT). IF the guardrail intervenes THEN the package SHALL get the fallback and the metric `NarrateGuardrailBlocked` SHALL be emitted. |
| WP1-NAR-5 | THE SYSTEM SHALL validate every model output and fall back when any check fails: at most two sentences and 320 characters; no URL, no markdown, no HTML, no code, no command; every number in the output appears in the evidence payload (including the derived numbers the code computed, such as years since the last release); the package name, if mentioned, is the right one; the text contains none of the nonce or delimiters. |
| WP1-NAR-6 | THE fallback SHALL be a deterministic template over the state, the dead reason and the dated facts of the evidence, with no free text from a third party, and SHALL be used whenever the model is unavailable, throttled, slow, capped or blocked. A scan SHALL NEVER fail because narration failed (AU-4). |
| WP1-NAR-7 | THE SYSTEM SHALL cap cost: a per-scan token cap and a per-day token cap, both in SSM (`bedrock/scan-token-cap`, `bedrock/daily-token-cap`), the daily counter in DynamoDB with an atomic conditional write. Packages are narrated in priority order until the cap; the rest get the fallback. |
| WP1-NAR-8 | THE SYSTEM SHALL cache a narrative by a hash of (evidence payload, prompt version, model ID) for 24 hours, and SHALL reuse it across scans. |
| WP1-NAR-9 | THE SYSTEM SHALL emit `BedrockTokens`, `NarrateFallback{reason}`, `NarrateGuardrailBlocked`, `NarrateCacheHit` metrics in namespace `Graveyard/<env>`, and SHALL log no evidence text and no model output. |
| WP1-NAR-10 | WHILE the kill switch is on THE SYSTEM SHALL write fallback narratives only and SHALL make no Bedrock call. WHILE the flag is off THE step SHALL do nothing and the certificate SHALL show the existing deterministic cause. |
| WP1-NAR-11 | THE grave route SHALL return `narrative`, `narrativeSource` and `narrativeVersion` when present. THE certificate SHALL show the narrative where "Cause of death" is shown, and SHALL label a `model` narrative as written by an AI from the evidence below. |
| WP1-NAR-12 | THE first successful live call from the `narrate` function with the `ai` boundary attached SHALL close verification item V20 (`infra-foundation` design), and the result SHALL be recorded there. |

**MVP line.** In: all of the above, one model call per package (Haiku profile), Classic-tier guardrail, red-team fixtures, template fallback, caps, cache, flag. **Beyond:** batching several packages per call to cut cost; a second profile for Cursed packages; narrating Resting packages on request; an output-side guardrail; Standard-tier guardrail (needs a boundary decision, `iam-plan.md` D-IAM-4); regenerate button.

## 2. Observability dashboard (WP1-OBS)

PRD: §12 (Observability, Availability), §12.1, `tech.md` (Logging and Observability, Alarms).

| ID | Requirement |
|----|-------------|
| WP1-OBS-1 | THE SYSTEM SHALL provide one CloudWatch dashboard per env, `graveyard-<env>-overview`, built in Terraform, with widgets for: scan executions (started, succeeded, failed) and `ScanDurationSeconds`; API requests, 4xx, 5xx and latency; Lambda errors, throttles and duration per function; DynamoDB throttles; `SourceErrors{source}` and the source error rate; `AutopsyCacheHitRate`; GitHub rate limit remaining per app; `BedrockTokens` against the daily cap; `NarrateFallback` by reason; Bedrock throttles; rites planned, opened and refused; canary success; kill-switch activations; CloudFront 5xx and WAF blocked requests (cross-Region widgets); and a recent-errors log widget. |
| WP1-OBS-2 | THE SYSTEM SHALL provide the alarms of PRD §12.1 that do not exist yet, each routed to the alerts topic: Bedrock `InvocationThrottles` greater than zero; `BedrockTokens` above 70% of the daily cap; GitHub rate limit remaining below 20% (per app); per-source error rate above 10% over 15 minutes (per source); canary failure; WAF `BlockedRequests` spike (informational, in the edge alarms topic). Lambda errors and throttles for the new functions SHALL come from the existing per-function alarms by adding the functions to the list. |
| WP1-OBS-3 | THE SYSTEM SHALL emit the metrics those alarms need: `SourceRequests{source}` next to `SourceErrors{source}`, `GitHubRateLimitRemaining{app}` and `GitHubRateLimitLimit{app}` from the handlers that call GitHub, and `CanarySuccess`. The `core/sources`, `sources` and `exhume` packages SHALL stay free of logging and metrics (structure.md): handlers publish what the clients return. |
| WP1-OBS-4 | THE SYSTEM SHALL run a canary every 30 minutes: a Lambda (`graveyard-<env>-canary`) started by EventBridge Scheduler that fetches the landing page, `GET /v1/features` and the cached demo scan (first grave page), checks status and a body marker, and emits `CanarySuccess` (1 or 0). Missing data SHALL count as failure for its alarm. The schedule SHALL start `DISABLED` and the maintainer SHALL enable it after setting the demo scan ID. |
| WP1-OBS-5 | THE alarm thresholds that depend on a cap SHALL be derived from the same Terraform variable that writes the SSM parameter, so they cannot drift. |
| WP1-OBS-6 | NO alarm SHALL page for a metric that has no data yet, except the canary (WP1-OBS-4). |
| WP1-OBS-7 | THE module SHALL use no Terraform resource type outside `infra/iam-audit.json` (no `aws_cloudwatch_query_definition`, no Synthetics). |

**MVP line.** In: the dashboard, the missing alarms, the new metrics, the Lambda canary. **Beyond:** a real CloudWatch Synthetics canary (needs a separate IAM spec, `iam-plan.md` D-IAM-5); X-Ray groups and sampling rules; anomaly-detection alarms; WAF and CloudFront access logs (H12 and H16); a second dashboard for the product metrics of PRD §18.2.

## 3. Seal the Crypt (WP1-SEAL)

PRD: RR-7, RR-8, DC-1 (Last Rites).

| ID | Requirement |
|----|-------------|
| WP1-SEAL-1 | WHEN the flags `rites` and `seal` are on THE Last Rites modal SHALL offer a **Seal** card for a Dead, Ailing or Cursed package, and the plan route SHALL accept `{type: "seal"}` and use the same checks, limits, idempotence, confirmation, rate limits and PR operation as Reincarnate (`weekend-rites` WR-PR, WR-RITE-9 to 11). |
| WP1-SEAL-2 | THE SYSTEM SHALL generate an **adapter module** that re-exports the API surface of the package that the repo actually uses (found by ast-grep for JS/TS and LibCST for Python), and SHALL rewrite the repo's imports of the package to the adapter. WHERE the surface cannot be determined (the module object escapes, dynamic access) THE adapter SHALL export the whole module, the plan SHALL carry a warning and the risk SHALL be high. |
| WP1-SEAL-3 | THE SYSTEM SHALL generate a **lint rule** that forbids new direct imports of the package: an ESLint flat-config fragment with `no-restricted-imports` for JS/TS, and a Ruff `banned-api` fragment (`TID251`) for Python. It SHALL write the fragment as a new file and state in the PR how to enable it. It SHALL NOT edit an existing lint configuration in the MVP. |
| WP1-SEAL-4 | THE SYSTEM SHALL generate a **CycloneDX VEX draft** (spec version 1.6) with one `vulnerabilities[]` entry per advisory ID in the package's evidence (`source.url` is the OSV record, `affects[].ref` is the package's purl) and `analysis.state = "in_triage"`. WHERE the evidence has no advisory THE draft SHALL hold no vulnerability entry and SHALL say so in `metadata.properties`. Graveyard SHALL NOT invent an identifier. |
| WP1-SEAL-5 | THE SYSTEM SHALL NEVER write the state `not_affected` or any `justification`, in the VEX draft, the PR body or anywhere else (RR-8). The PR body SHALL tell the reviewer that only a human may change the state, and what a justification needs. |
| WP1-SEAL-6 | Every file Seal adds SHALL live under one directory per package (`src/graveyard/seal/<pkg>/` or `<service>/graveyard_seal/<pkg>/`, plus `.graveyard/vex/<pkg>.cdx.json` and `eslint.graveyard-seal.<pkg>.mjs` or `ruff.graveyard-seal.<pkg>.toml`), so a revert removes everything. |
| WP1-SEAL-7 | Codemod outputs SHALL parse and applying them twice SHALL equal applying them once (same properties as `weekend-rites` WR-TEST-2). The VEX draft SHALL pass a structural check against the CycloneDX 1.6 shape and its `state` enum, and no output of Seal SHALL contain the text `not_affected`. |
| WP1-SEAL-8 | Seal needs **no GitHub permission beyond Contents and Pull requests** (read and write) and no check run (`weekend-rites` design §4). |

**MVP line.** In: adapter, import rewrite, new-file lint fragment, VEX draft, for JS/TS and Python, through the existing PR path. **Beyond:** wiring the lint fragment into an existing ESLint or Ruff config when its shape is known; type declarations for the adapter; adapter methods that add a deprecation warning; Seal for other languages.

## 4. Coroner's Report (WP1-REP)

PRD: CR-1 to CR-3, §9.3 screen 6.

| ID | Requirement |
|----|-------------|
| WP1-REP-1 | `GET /v1/scans/{scanId}/report?format=md` SHALL return the report as Markdown: an executive summary (counts by state, top 10 by priority), the methodology (model version, data sources with the fetch timestamps found in the evidence, scan date), the CRA-readiness note, and a per-package appendix with every signal and its evidence link. |
| WP1-REP-2 | `format=cdx` SHALL return a CycloneDX 1.6 JSON SBOM of the scan: components keyed by purl with the properties `graveyard:mortality`, `graveyard:state`, `graveyard:confidence`, `graveyard:priority`, `graveyard:cursed`, and the dependency edges taken from the stored paths. It SHALL include human-approved VEX statements when the scan carries any (none exist in the MVP) and SHALL NOT emit a VEX statement of its own. |
| WP1-REP-3 | THE CRA-readiness note SHALL list the components for which no fix is expected (Dead by declaration, and Cursed), say that it supports vulnerability-handling documentation, and say it is **not legal advice**. |
| WP1-REP-4 | THE report SHALL be built only from the stored scan (no live source call), so the same scan always gives the same bytes. |
| WP1-REP-5 | EVERY third-party string in the report (names, deprecation messages, advisory IDs, URLs) SHALL be escaped for Markdown and HTML; URLs SHALL be `https` links on the hosts of the evidence allow-list; `@` mentions SHALL be neutralised. |
| WP1-REP-6 | THE web app SHALL offer a printable report view `/scan/<id>/report` (screen 6) built from the existing scan and graves data with print styles, so the browser's "Save as PDF" produces the PDF export of CR-1, and an Export menu with Markdown and CycloneDX downloads. |
| WP1-REP-7 | PROPERTY: ingesting a scan, exporting CycloneDX and ingesting the export again SHALL give the same graph (nodes, edges, direct or transitive, scope) as the first ingest (the fixed point named in `testing.md`). |
| WP1-REP-8 | THE routes SHALL sit behind the flag `report`, and the kill switch SHALL NOT disable them (they read stored data only). |

**MVP line.** In: Markdown and CycloneDX through the API, a printable view for PDF, the fixed-point property. **Beyond:** a server-side PDF (a `report` Lambda with a pinned PDF library, vetted: `fpdf2` 2.9.0 was Alive on 28 Nov 2026) returning bytes inline; carrying human-approved VEX from Seal PRs into the export; S3 caching with presigned download; SPDX export.

## 5. Vigil (WP1-VIG)

PRD: VG-1, VG-2, VG-4, §9.3 screen 7.

| ID | Requirement |
|----|-------------|
| WP1-VIG-1 | THE repository SHALL ship a composite GitHub Action `actions/vigil` that, on a pull request, scans the base and the head of the repo with the Graveyard CLI in the runner, finds the packages that the head adds (a new `purl@version` that the base lacks) and reports any that is Dead, Ailing or Cursed. |
| WP1-VIG-2 | THE Action SHALL post one comment on the PR and update it in place on later runs (a hidden marker), and SHALL write the same text to the job summary. IF the token cannot write (a pull request from a fork) THEN it SHALL write the summary only and SHALL not fail for that reason. |
| WP1-VIG-3 | THE Action SHALL fail the check when the head adds a Dead or Cursed package, configurable with `fail-on` (comma list of `dead`, `cursed`, `ailing`, `wounded`; default `dead,cursed`). Packages already in the base SHALL NOT fail the check. |
| WP1-VIG-4 | THE Action SHALL not run any install script, SHALL not install the project's dependencies, and SHALL pin every third-party action by commit SHA, the Syft binary by SHA-256 (`scripts/build/syft-pin.json`) and the CLI's dependencies by `uv.lock`. |
| WP1-VIG-5 | THE comment text SHALL escape every package name and message from the PR's lockfiles (they are attacker-controlled in a pull request) and SHALL contain no `@` mention. |
| WP1-VIG-6 | THE diff and the comment SHALL be produced by a new CLI command `graveyard vigil` (glue in `backend/cli/`, no scoring, no HTTP of its own), so they are unit-testable without GitHub. Exit codes SHALL follow the existing gate convention. |
| WP1-VIG-7 | Graveyard's own repo SHALL run the Action on itself (VG-4): `.github/workflows/vigil.yml`, enabled by the repository variable `VIGIL_ENABLED = true`, so it ships hidden. |
| WP1-VIG-8 | THE web app SHALL have a Vigil setup page (screen 7) behind the flag `vigil`, with copy-paste snippets for the Action (pinned by SHA) and the Kiro Power install. |

**MVP line.** In: the CLI command, the composite action, comment and summary, `fail-on`, dog-fooding, the setup page. **Beyond:** a separate `vigil` repository tagged `v1` (PRD wording `graveyard/vigil@v1`; the MVP path is `olajaido/graveyard/actions/vigil@<sha>`); SARIF upload; path filters for monorepos; an accepted-risk baseline file; scheduled rescans (`weekend-p2`).

## 6. SBOM upload (WP1-UPL)

PRD: EX-3, T3, LD-1, §10.5 `POST /v1/uploads`.

| ID | Requirement |
|----|-------------|
| WP1-UPL-1 | `POST /v1/uploads` SHALL return a presigned **POST** (url, fields, expiry 300 seconds, `uploadId`) for `uploads/<uploadId>.json`, with the conditions `content-length-range` 1 to 5,242,880, `Content-Type` equal to `application/json`, and `x-amz-server-side-encryption` equal to `aws:kms`. `uploadId` SHALL be unguessable (ULID plus 64 random bits). |
| WP1-UPL-2 | `POST /v1/scans` SHALL accept `{source: {type: "sbom", uploadId}}`, verify with a `HeadObject` that the object exists and is within the size range, and start the scan. It SHALL accept no other source type than `github` and `sbom`. |
| WP1-UPL-3 | THE `validate` step SHALL stream the object once to enforce a nesting depth of at most 64 and a size of at most 5 MB before it parses, SHALL accept only CycloneDX JSON with `specVersion` 1.5, 1.6 or 1.7, SHALL reject a component count above the SSM limit with `TOO_MANY_PACKAGES`, and SHALL fail with `SBOM_INVALID` for anything else. Only fixed error codes SHALL be stored. |
| WP1-UPL-4 | THE system SHALL copy the validated object to `scans/<scanId>/sbom.json` so the 7-day lifecycle of `scans/` applies, and SHALL delete nothing else. `uploads/` keeps its 7-day lifecycle. |
| WP1-UPL-5 | THE workflow SHALL skip `FetchManifests` and `GenerateSBOM` for an `sbom` source and SHALL build the graph from the uploaded SBOM with the existing CycloneDX ingest (EX-4): direct and transitive from its `dependencies`, scope runtime unless the SBOM says otherwise. The scan SHALL show one service named "Uploaded SBOM". |
| WP1-UPL-6 | THE system SHALL never fetch a URL taken from the SBOM (SB-SEC-2). Package metadata SHALL come from the fixed registries only. |
| WP1-UPL-7 | THE bucket SHALL have a CORS rule that allows `POST` from the site origin of the env only, and the CloudFront function SHALL add the bucket's regional host to `connect-src`. |
| WP1-UPL-8 | THE landing page SHALL offer **Upload SBOM** (LD-1) behind the flag `upload`: file picker with client-side checks (`.json`, at most 5 MB), the three-step upload, and friendly texts for every fixed error code. Routes SHALL return `404` when the flag is off and the kill-switch problem when it is on. |

**MVP line.** In: CycloneDX 1.5 to 1.7 JSON, the flow above. **Beyond:** SPDX 2.3 JSON (EX-3 names it; PRD `product.md` scope says CycloneDX only, so the PRD itself is inconsistent), drag and drop, an SBOM that carries VEX (merging human statements into the report).

## 7. Cross-cutting

| ID | Requirement |
|----|-------------|
| WP1-X-1 | EVERY user-visible feature above SHALL sit behind its flag (`narrate`, `seal`, `report`, `vigil`, `upload`); the dashboard and alarms are infrastructure and need none (WR-FLAG-1). |
| WP1-X-2 | EVERY task SHALL merge and deploy to dev alone with its flag `off` (WR-FLAG-7). |
| WP1-X-3 | THE four Terraform resource types that were never applied (guardrail, scheduler schedule group, dashboard, bucket CORS) SHALL land in the **first** task (T1), on dev, ahead of the features that need them (`iam-plan.md` §8). |
| WP1-X-4 | Tests SHALL be normal (pytest, Vitest, `terraform test`, one Playwright smoke per UI feature); property tests only where `testing.md` names them or the design says so (codemods, CycloneDX fixed point, narrate validators). Coverage SHALL stay at 85% on the new backend packages. |
| WP1-X-5 | `narrate/` SHALL contain prompts, validators, the template and the Bedrock adapter (client passed in), and no environment read; `report/` SHALL be pure; the handlers live in `workflow/` or `api/` (structure.md). |
