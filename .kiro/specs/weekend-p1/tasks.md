# Implementation Plan: weekend-p1 (LEAN)

## Overview

Implements `requirements.md` per `design.md`. Every task after T1 is a vertical slice that merges and deploys to dev alone with its flag `off` (WP1-X-2). **T1 comes first on purpose:** it lands the four Terraform resource types that have never been applied in this account (guardrail, scheduler group, dashboard, bucket CORS) so that any missing permission shows up on dev before a feature depends on it (`iam-plan.md` §8).

**Working rules (every task):** as in `weekend-rites/tasks.md`: no `terraform plan/apply`, no `aws` CLI, no `~/.aws` or `AWS_*`; every real apply and console step is MANUAL; permissions the roles lack are listed, never worked around; lean tests; nothing committed by the agent; new dependencies go through the `check-before-adding-dependency` skill; new backend packages follow `weekend-rites/design.md` §5.2. Python from `backend/` with `uv run`; Terraform through `scripts/ci/local-checks.sh` only.

**Prerequisite:** `weekend-rites` T0 (bootstrap applied and T0.9 merged) and T1 (flags). Seal (T11, T12) also needs `weekend-rites` T7 to T9 (plan, PR, modal). Nothing else needs the rites tasks.

## Task Dependency Graph

```mermaid
graph LR
  R0[weekend-rites T0,T1] --> T1
  T1 --> T2
  T1 --> T4
  T3 --> T4
  R0 --> T5 --> T6
  R0 --> T7 --> T8
  T1 --> T9 --> T10
  R9[weekend-rites T7..T9] --> T11 --> T12
  T4 --> T13
  T6 --> T13
  T8 --> T13
  T10 --> T13
  T12 --> T13
```

T3, T5, T7 are pure backend or CLI and can start the moment T0.9 is merged. T1 should merge before T2, T4 and T9.

## Tasks

- [ ] T1 — **First contact: the four never-applied resource types** (WP1-X-3; `iam-plan.md` §4.1 rows 8, 9, 10, 12)
  - [ ] T1.1 — Read the Bedrock Guardrails docs (tiers, Regions, prompt-attack filter) and the Terraform provider schema for `aws_bedrock_guardrail` 6.73.0 (`tier_config`); record the findings in `design.md` §3.8 (V-P1-1). If Classic is not available in eu-west-2, **stop and report** (D-IAM-4 changes).
  - [ ] T1.2 — New module `infra/modules/ai` with only the guardrail and its version (Classic tier, `PROMPT_ATTACK` input `HIGH`, no CMK, fixed blocked texts) and outputs (`guardrail_id`, `guardrail_arn`, `guardrail_version`). Module test: tier, no `kms_key_arn`, tags come from `default_tags`, the version resource exists. Env roots call it. Add the model and cap SSM parameters of design §2 to `data` (`bedrock/narrate-model` from the same variable as the boundary's profile).
  - [ ] T1.3 — `infra/modules/observability/dashboard.tf`: the dashboard with the widgets that need only existing metrics (executions, API, Lambda per function, DynamoDB, `ScanDurationSeconds`, `SourceErrors`, `AutopsyCacheHitRate`, kill switch). Test: valid JSON, size under 30,000, namespace allow-list, no query-definition resource. (`cloudwatch:ListDashboards` is added in `weekend-rites` T0.3, not here.)
  - [ ] T1.4 — New module `infra/modules/jobs`: `aws_scheduler_schedule_group` `graveyard-<env>-jobs` and the role `graveyard-<env>-sched` (trust `scheduler.amazonaws.com`, boundary `base`, a policy only when `invoke_function_arns` is non-empty). Test: the group name starts with `graveyard-<env>-` (V-IAM-3), the role path and name match the workload pattern.
  - [ ] T1.5 — `infra/modules/data`: `aws_s3_bucket_cors_configuration` on the artefacts bucket (POST from the site origin of the env; dev adds localhost). Test: methods and origins exactly. Env roots pass the site host from the edge module outputs (no literal).
  - [ ] T1.6 — **MANUAL (maintainer).** After the dev deploy, report: did all four resource types apply? If any `AccessDenied`, send the CloudTrail event name and resource (no account ID). The agent then edits the named action list in `policies_actions.tf` and a second, small bootstrap follows. Prod applies only after dev is clean.

- [ ] T2 — **Observability dashboard, alarms and canary** (WP1-OBS-1 to WP1-OBS-7)
  - [ ] T2.1 — Metrics code: `SourceRequests{source}` in `workflow/autopsy.py`; the rate-limit observer Protocol and its use in `fetch` and `autopsy` handlers (`GitHubRateLimitRemaining{app}`, `...Limit{app}`); the clients in `exhume`, `sources` and `core/sources` stay free of logging and metrics. Unit tests with fake clients.
  - [ ] T2.2 — `observability/alarms_extra.tf`: Bedrock throttles, `BedrockTokens` at `0.7 * var.bedrock_daily_token_cap`, GitHub rate limit per app, per-source error rate (`for_each` over six sources), canary. Variables `bedrock_daily_token_cap` (shared with the SSM parameter), `canary_enabled`. Test: thresholds, `treat_missing_data`, the cap relation.
  - [ ] T2.3 — Complete the dashboard: AI, GitHub, rites, canary, cross-Region CloudFront and WAF widgets, and the recent-errors log widget. Tests as in T1.3.
  - [ ] T2.4 — Package `backend/canary/` (scaffold per design 5.2; stdlib only; three GETs, no redirects; emits `CanarySuccess`). Module `canary`: the function through `lambda_function` (`base` boundary), the schedule in the `jobs` group (`rate(30 minutes)`, `DISABLED` until `canary_enabled`), the SSM parameters `canary/site-url`, `canary/api-url`, `canary/demo-scan-id`. Add the function to `observability` `function_names`. Tests: handler against a fake HTTP layer (marker present, marker absent, 500, timeout), module tests.
  - [ ] T2.5 — `infra/modules/edge-alarms`: `waf_blocked_spike` (prod only, informational). Module test.
  - [ ] T2.6 — **MANUAL (maintainer).** After deploy: set `/graveyard/<env>/canary/demo-scan-id` to the cached Haunted House scan ID; set `canary_enabled = true` in the env tfvars; confirm the first `CanarySuccess` and that the alarm is OK; confirm the alerts topic has your email subscription (PRD §12.1).

- [ ] T3 — **Narrate: pure logic** (WP1-NAR-3 to WP1-NAR-9)
  - [ ] T3.1 — Scaffold `backend/narrate/` (design 5.2). `evidence.py`, `sanitise.py`, `prompt.py` (`PROMPT_VERSION = "n1"`), `validate.py`, `template.py`, `budget.py`. Property tests: sanitised text has no control or format characters and never the nonce; any output with a number not in the evidence is rejected; the template is a pure function of the payload.
  - [ ] T3.2 — Red-team fixtures (design 3.7) and the tests that use them with a stub model and a stub guardrail. Static tests: no `converse_stream`, no `toolConfig`, no `invoke_model_with_response_stream` anywhere under `backend/narrate`.
  - [ ] T3.3 — `bedrock.py` adapter (client passed in): guardrail apply then converse, closed error-reason set, client config constants. Tests with fake clients that raise each botocore error shape.
  - [ ] T3.4 — `run.py`: select nodes (Dead, Ailing, Cursed; priority order), cache lookup, budget (per scan, per day with the conditional write protocol), call, validate, store. Tests with an in-memory table: cap reached mid-scan, cache hit, guardrail block, throttle, kill switch (template only), flag off (no-op).
  - [ ] T3.5 — CI guard: the default of `bedrock_narrate_profile_id` in `infra/envs/*` equals the default in `infra/bootstrap/variables.tf` (`scripts/ci/guards.py`, tests).

- [ ] T4 — **Narrate: deploy, certificate, live call (closes V20)** (WP1-NAR-1, WP1-NAR-10 to WP1-NAR-12)
  - [ ] T4.1 — `infra/modules/ai`: the `narrate` function (`ai` boundary; role policy of iam-plan §5; env `TABLE_NAME`, `GUARDRAIL_ID`, `GUARDRAIL_VERSION`, namespace), alias, reserved concurrency 3, 150 s timeout, 512 MB. `workflow` module: `StageNarrate` and `Narrate` states with `Catch` to `Finalise`, the state machine role's invoke grant, `NARRATE` stage. Module and ASL tests (the state exists, a `Catch` exists, nothing else moved).
  - [ ] T4.2 — `workflow/narrate.py` handler (reads the flag and the kill switch through `runtime`), `openapi.yaml` (`stage` enum, `narrative`, `narrativeSource`, `narrativeVersion`), contract test, web `stage-map.ts` and `certificate-view.tsx` (narrative and the AI label), Vitest and an updated MSW fixture.
  - [ ] T4.3 — **MANUAL (maintainer).** After the dev deploy: set the flag `narrate` to `on`; scan the haunted house; check that `narrativeSource` is `model` for at least one package, the narrative reads well, `BedrockTokens` appears, CloudTrail shows no `AccessDenied` for `bedrock:InvokeModel` or `ApplyGuardrail`. Check the Bedrock throttle alarm's metric dimension (V-P1-2) and the tokens per narration (V-P1-7); change `bedrock/*-token-cap` if needed. **If the call is denied**, send the CloudTrail event: the agent widens or removes the region-deny exemption as V20 describes (the `ai` boundary has the room).
  - [ ] T4.4 — Record the result: mark V20 closed in `.kiro/specs/infra-foundation/design.md` with the date and evidence (no account ID); journal entry.

- [ ] T5 — **Coroner's Report: backend** (WP1-REP-1 to WP1-REP-5, WP1-REP-7, WP1-REP-8)
  - [ ] T5.1 — Scaffold `backend/report/` (pure). `model.py`, `escape.py`, `markdown.py`, `cra.py`. Unit tests with a stored-scan fixture (the haunted-house scan JSON); hostile strings through `escape` (HTML, `](http://x)`, `@everyone`, long lines); the note says "not legal advice".
  - [ ] T5.2 — `cdx.py` and the fixed-point property test against `core.graph` (WP1-REP-7). Unit tests for properties, scope, and the dependency edges from stored paths.
  - [ ] T5.3 — `GET /v1/scans/{scanId}/report?format=md|cdx` in `api/routes.py` (flag `report`, `413 REPORT_TOO_LARGE`, headers), `openapi.yaml` and the `routes` variable together, contract test, a 2,000-node size test.

- [ ] T6 — **Coroner's Report: web** (WP1-REP-6)
  - [ ] T6.1 — `web/app/scan/[id]/report/page.tsx` with print styles, the Export menu, flag gating, Vitest, one Playwright smoke (open report, menu links, print stylesheet present), axe.
  - [ ] T6.2 — **MANUAL (maintainer).** Dev flag `report` on; download both formats for the haunted house; open the CycloneDX in an independent viewer or validator of your choice; print the view to PDF and check it reads. Report anything odd.

- [ ] T7 — **Vigil: CLI** (WP1-VIG-1, WP1-VIG-3, WP1-VIG-5, WP1-VIG-6)
  - [ ] T7.1 — `backend/cli/vigil.py` with the diff by `purl@version`, the gate on new packages only, the Markdown body with the marker and escaping; `args.py` and `app.py` glue. Tests: new package Dead fails, pre-existing Dead does not, `fail-on` variants, hostile names, identical trees give an empty body and exit 0.

- [ ] T8 — **Vigil: Action, dog-food, setup page** (WP1-VIG-2, WP1-VIG-4, WP1-VIG-7, WP1-VIG-8)
  - [ ] T8.1 — `actions/vigil/action.yml` and its scripts (`install-syft.sh`, `post-comment.sh`). Look up the current commit SHA of each third-party action from the GitHub API and pin it with the tag in a comment. Tests for the scripts with a fake `gh`. `actionlint` through `local-checks.sh`.
  - [ ] T8.2 — `.github/workflows/vigil.yml` (`if: vars.VIGIL_ENABLED == 'true'`, minimal permissions, lockfile `paths`). Extend `scripts/ci/tests/test_ci_workflow.py` so the workflow is pinned by SHA and has the guard.
  - [ ] T8.3 — **MANUAL (maintainer).** Set the repository variable `VIGIL_ENABLED=true`; open a PR that adds a dead package to a lockfile of this repo; check the comment, its update on a second push, the failing check; open a PR from a fork if you can and check the summary-only path (V-P1-6). Then set the variable back to `false` until you decide to ship it.
  - [ ] T8.4 — `web/app/vigil/page.tsx` and content (flag `vigil`), Vitest, axe. `docs/vigil.md` with the same snippet.

- [ ] T9 — **SBOM upload: backend** (WP1-UPL-1 to WP1-UPL-6)
  - [ ] T9.1 — `core/scan/jsonguard.py` (pure; property tests: never raises on arbitrary bytes, rejects depth above 64, rejects over-size, accepts valid JSON that `json.loads` accepts within the limits). Run `core.graph` on foreign CycloneDX fixtures (cdxgen, cyclonedx-npm, cyclonedx-python; record small fixtures) and fix the ingest if the root or directness is wrong (V-P1-3).
  - [ ] T9.2 — `scan/uploads.py` (presigned POST adapter, client passed in) and `POST /v1/uploads`; `POST /v1/scans` with `source.type == "sbom"` (`HeadObject`, ID pattern, no GSI keys); `openapi.yaml`, `routes.py`, `routes` variable; contract tests; the api role grants (iam-plan §5) in `infra/modules/api`.
  - [ ] T9.3 — `workflow/validate.py` SBOM branch (stream, guard, parse, structural checks, copy to `scans/<scanId>/sbom.json`, return `services`), the `Choice` state in the ASL, the `validate` role grants, fixed error codes and friendly texts. Tests: oversize, deep nesting, wrong `specVersion`, too many components, a valid SBOM runs `validate` then `graph` in the integration test with the recorded fixture.
  - [ ] T9.4 — Flag `upload` on both routes (404 off, kill-switch problem on).

- [ ] T10 — **SBOM upload: web, edge, live test** (WP1-UPL-7, WP1-UPL-8)
  - [ ] T10.1 — `edge-site` CSP variable `upload_origin` and the function template; update `viewer-response.test.mjs` and the module test; env roots pass the bucket host.
  - [ ] T10.2 — `web/components/landing/upload-sbom.tsx`, the "Uploaded SBOM" label in the scan header and results, content for every error code; Vitest; one Playwright smoke with the mocked three-call flow; axe.
  - [ ] T10.3 — **MANUAL (maintainer).** After the dev deploy: flag `upload` on; upload a real CycloneDX file from the UI; check the scan completes and the CORS and CSP work in the browser console; try a 6 MB file and a `.txt` (both refused); confirm the object appears under `uploads/` encrypted and is copied under `scans/` (V-P1-4). Report.

- [ ] T11 — **Seal the Crypt: backend** (WP1-SEAL-1 to WP1-SEAL-8; needs `weekend-rites` T3, T7 and T8)
  - [ ] T11.0 — **MANUAL (maintainer), GitHub settings.** Seal needs **no change** to the Rites app. Open the app page and confirm it still shows exactly Contents read and write, Pull requests read and write, Metadata read-only, with no Checks and no Workflows permission (`weekend-rites` design §4). Tell the agent "Seal permissions confirmed". If you added Checks or Workflows for any reason, remove them.
  - [ ] T11.1 — Read the ESLint flat-config and Ruff `TID251` documentation; record URLs and the verified fragment shapes in `rites/tests/fixtures/README.md` (V-P1-5). `seal/surface.py` for JS/TS and Python with unit tests (named, default, namespace, escaping, dynamic).
  - [ ] T11.2 — `seal/adapter_js.py`, `seal/adapter_py.py`, `seal/lint.py`. Property tests: the rewritten files parse and rewriting twice equals once; the adapter exports exactly the used names; "whole module" falls back with a warning.
  - [ ] T11.3 — `seal/vex.py` and its structural check (design 5, the `state` enum copied from the published CycloneDX 1.6 schema with its URL); tests that no output contains `not_affected` or `justification`, an empty-advisory package gives no vulnerability entry, advisory IDs are from the evidence only.
  - [ ] T11.4 — `seal/plan.py`, the PR body variant, the plan route accepting `seal` behind `require_flag(seal)` and `require_flag(rites)`; extend the contract and the static no-merge test to the new code.

- [ ] T12 — **Seal the Crypt: modal and end-to-end** (WP1-SEAL-1)
  - [ ] T12.1 — The Seal card in the Last Rites modal (flags `rites` and `seal`), diff preview of the added files, risk text, tests; Playwright smoke extended.
  - [ ] T12.2 — **MANUAL (maintainer).** Dev flags on; seal one haunted-house package (after the stubs of `weekend-rites` T10.1); open the draft PR; check the adapter, the rewritten imports, the lint fragment, the VEX draft says `in_triage`; close the PR. Record in the journal.

- [ ] T13 — Docs and steering (no code)
  - [ ] T13.1 — `structure.md` (new packages `narrate`, `report`, `canary`, modules `ai`, `jobs`, `canary`; narrate's adapter note), `testing.md` (coverage list: `narrate`, `report`, `canary`), `tech.md` (guardrail tier, the canary choice), PRD §8.8 and §12.1 notes (VEX state word, canary type, PDF path), README sections for Vigil and the report, `SECURITY.md` for the upload path.

## Beyond the MVP (after T13, in this order)

- [ ] T14 — Server-side PDF: a `report` Lambda (`base` boundary, role with DynamoDB read only, 512 MB) with `fpdf2` (vetted Alive 28 Nov 2026; re-check at install; measure the zip and use a layer if it grows by more than 15 MB), `format=pdf` returning base64 inline. Needs no bootstrap change; the api role gains `lambda:InvokeFunction` on the report alias.
- [ ] T15 — A CloudWatch Synthetics canary (needs its own IAM spec: `cwsyn-*` functions and layers, an artefact bucket, a canary role).
- [ ] T16 — SPDX 2.3 JSON upload (converter in `core/scan`, same size and depth guards).
- [ ] T17 — Standard-tier guardrail (needs the boundary decision of D-IAM-4).
- [ ] T18 — Narrate batching (several packages per call) and a regenerate action.
- [ ] T19 — Seal: wire the lint fragment into known ESLint and Ruff config shapes.
- [ ] T20 — Vigil: a separate `vigil` repository with a `v1` tag, SARIF upload, monorepo path filters, an accepted-risk baseline.
