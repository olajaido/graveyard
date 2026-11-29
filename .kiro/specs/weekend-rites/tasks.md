# Implementation Plan: weekend-rites (LEAN)

## Overview

Implements `requirements.md` per `design.md`. **T0 is the one bootstrap for all three weekend specs** (`iam-plan.md`); nothing else starts until the maintainer has applied it (T0.8) and merged the follow-up (T0.9). After T0, tasks are vertical slices: each task merges and deploys to dev on its own with its flag `off` (WR-FLAG-7).

**Working rules (every task):**
- **The agent never runs `terraform init` against a backend, `terraform plan`, `terraform apply` or the `aws` CLI**, and never reads `~/.aws` or `AWS_*`. Terraform checks run only through `scripts/ci/local-checks.sh`. CI deploys. Every real apply and every AWS or GitHub console step is a MANUAL task.
- Before each task read the requirement IDs it names. Requirements win over the design.
- Lean: normal tests (pytest, Vitest, `terraform test` with mocks, one Playwright smoke). No mutation checks, no verification register beyond the ones in the design files.
- A permission the roles lack is **listed**, never worked around. If a task finds a call that `iam-plan.md` missed, stop and report it to the maintainer.
- Python tools run from `backend/` with `uv run` (`uv run pytest -q`, `uv run ruff check`, `uv run ruff format --check`, `uv run mypy --strict core`). Property tests: `HYPOTHESIS_PROFILE=ci uv run pytest -m property -q`.
- Nothing is committed by the agent. No account ID, token or zone ID in any file; tests use `123456789012`.
- **New dependency:** run the `check-before-adding-dependency` skill (the Graveyard autopsy) on the exact version first, and report the verdict.
- New backend package: follow the scaffold checklist in `design.md` §5.2.

## Task Dependency Graph

```mermaid
graph LR
  T0 --> T1
  T0 --> T2 --> T3
  T1 --> T7
  T4 --> T5 --> T6 --> T7 --> T8 --> T9 --> T10 --> T11 --> T12
  T3 --> T8
  T1 --> T9
```

T1 and T2 can proceed in parallel after T0. T4 to T6 are pure backend and can start the moment T0.9 is merged (they need no AWS). `weekend-p1` and `weekend-p2` tasks depend only on T0 and T1.

## Tasks

- [ ] T0 — **Bootstrap for all three weekend specs (one apply)** (WR-IAM-1 to WR-IAM-7; `iam-plan.md`)
  - [x] T0.1 — Spec bookkeeping. Append "Amendment A8" (A6 and A7 already exist) to `.kiro/specs/infra-foundation/requirements.md` and `design.md`: INF-APPLY-4 and INF-SHARED name three boundaries per env; E5 loses `InvokeModelWithResponseStream`; E10 moves to the `sfn` boundary; V20's "no room" note is closed by the `ai` boundary margin. Update `.kiro/steering/terraform.md` ("one boundary per env" becomes three) and the exception list reference. Record decisions D-IAM-1 to D-IAM-6 as approved or changed by the maintainer.
  - [x] T0.2 — `infra/modules/github-oidc/boundary.tf`: build `base`, `ai` and `sfn` documents per env from shared locals (`iam-plan.md` §3.1: merged `E1E2`, one `States`, merged `E5M`, `E5P` with `bedrock:InvokeModel` only, `DenyInvokeOutside` with `ArnNotLike` on `inference-profile/eu.anthropic.claude-*`, E10 only in `sfn`). Names `graveyard-<env>-boundary`, `-boundary-ai`, `-boundary-sfn`. `outputs.tf`: `boundary_arns = {base, ai, sfn}` per env. `bootstrap/outputs.tf` passes them through.
  - [x] T0.3 — `policies_apply_core.tf` (`iam`): `CreateWorkloadRoles` condition lists the env's three ARNs. `policies_actions.tf`: add `cloudwatch:ListDashboards` to `star_reads.ops` (D-IAM-6, if approved). No other CI-role change.
  - [x] T0.4 — Tests. New `tests/boundary_split.tftest.hcl` (iam-plan §3.3: every property listed there, sizes pinned **exactly** to the measured values and each at most 5,000, dev and prod name no resource of the other env, no boundary allows `iam:*`, `budgets:*`, `ce:*`). Update `tests/edge.tftest.hcl` (replace the `== 6066`/`== 6084` pin), `boundary.tftest.hcl`, `services.tftest.hcl` (apply-iam size and the `*` list), `shared_account.tftest.hcl` (E5 wording), `apply_core.tftest.hcl` (the condition list). Print the measured sizes in the task report.
  - [x] T0.5 — `infra/iam-audit.json`: one entry per Terraform resource type used under `infra/modules`, `infra/envs` and `infra/bootstrap`, plus the types of §4.1 that the three specs will add (marked `planned`). Fields: `type`, `calls` (C/R/U/D), `tagOnCreate`, `onBehalf`, `coveredBy` (policy file and Sid), `state` (`applied` or `documented`). Seeded from `iam-plan.md` §4.1.
  - [x] T0.6 — `scripts/ci/guards.py`: new guard `iam-audit`: every `resource "aws_..."` type found under `infra/modules`, `infra/envs` and `infra/bootstrap` is in the file with a non-empty `coveredBy`. Wire it into `ci.yml` next to the other guards. Tests in `scripts/ci/tests/` (a listed type passes; an unlisted type fails; a `planned` entry does not satisfy the guard until its resource appears, so it cannot hide a missing entry).
  - [x] T0.7 — `docs/runbooks/terraform-bootstrap.md`: steps for this apply (expected plan: 4 to add, 7 to change, 0 to destroy with D-IAM-6; 4 to change without it), the Access Analyzer check on the five policies, the window rules of `iam-plan.md` §3.4, the rollback. 
  - [ ] T0.8 — **MANUAL (maintainer).** Review `iam-plan.md`, answer D-IAM-1 to D-IAM-6. Run the bootstrap plan locally as in the runbook. Compare the counts with the runbook section 18 (4 add, 7 change, 0 destroy); any other line is a finding. Run Access Analyzer. Apply. Run a second plan: no changes. Tell the agent the counts and any finding (no account IDs).
  - [x] T0.9 — **Prepared in the same branch (do not merge before T0.8).** Env roots (`infra/envs/dev`, `infra/envs/prod`), prepared before T0.8 and merged right after it: `locals` for `boundary_arn_ai` and `boundary_arn_sfn` built from the naming convention (no data source); the `workflow` module gets `sfn_boundary_arn` for the state machine role; tests assert the mapping per role kind (WR-IAM-7). Merge within the hour of T0.8 (iam-plan §3.4). CI applies dev, then prod after approval.
  - [ ] T0.10 — **MANUAL (maintainer).** Confirm the dev and prod applies were green and the scan still runs on dev (run the haunted-house scan once). Tell the agent. Only then do T1 and T2 start.

- [ ] T1 — Feature flags and `/v1/features` (WR-FLAG-1 to WR-FLAG-7)
  - [ ] T1.1 — `backend/core/flags.py` (names, `parse_flag`) and `backend/scan/config.py` `flag_on(get, name)` (catches all errors, returns `False`). Tests: exact value `on` only; `ON`, `true`, empty, a read error all off; the tuple of names equals the list in `requirements.md` WR-FLAG-1.
  - [ ] T1.2 — API: `require_flag(deps, name)` helper (404 problem, 30-second in-process cache), `GET /v1/features`, kill-switch behaviour of WR-FLAG-6 as a helper that the later routes call. `routes.py`, `openapi.yaml` and the Terraform `routes` variable change together (CI guard `api-routes`). A test enumerates `HANDLERS` and asserts every route of a flagged feature calls `require_flag`.
  - [ ] T1.3 — `infra/modules/data`: the `flags` `for_each` parameters (`off`, `ignore_changes`), module test (all nine exist, value `off`). Env roots unchanged except the route list.
  - [ ] T1.4 — Web: `web/lib/features/` (provider default all off, `Feature` component, tests), mounted in `app/layout.tsx`; regenerate `web/lib/api/schema.d.ts`; MSW handler returns all flags off by default and a test helper turns one on.
  - [ ] T1.5 — **MANUAL (maintainer).** After the dev deploy, check `GET https://api.dev.lastrites.dev/v1/features` returns every flag `false`.

- [ ] T2 — Rites secret container and app ID parameter (WR-GH-3, WR-GH-4, WR-GH-5)
  - [ ] T2.1 — `infra/modules/github-app`: add `aws_secretsmanager_secret.rites` (`graveyard/<env>/github/rites`, same KMS key, same recovery window) and `aws_ssm_parameter` `.../github/rites/app-id` (`UNSET`, `ignore_changes`). Outputs `rites_secret_arn`, `rites_secret_name`. Module test updated (two secrets, the reader's name unchanged). Env roots pass the outputs along.
  - [ ] T2.2 — `docs/runbooks/rotate-github-app-key.md` (WR-GH-6): steps for both apps, the `file://` form, deleting the PEM from disk, the 90-day reminder, verification by a plan call.

- [ ] T3 — **MANUAL: GitHub App and secret** (WR-GH-1 to WR-GH-4; needs T2 deployed to dev)
  - [ ] T3.1 — **MANUAL (maintainer), GitHub settings.** On the Graveyard Rites app: permissions exactly Contents read/write, Pull requests read/write, Metadata read-only; no other permission; webhook inactive; no event subscriptions; installable only on this account. Installation: selected repositories, `olajaido/haunted-house`. Accept the permission update on the installation if GitHub asks.
  - [ ] T3.2 — **MANUAL (maintainer).** Generate a private key. Put it in the secret as the raw PEM: `aws secretsmanager put-secret-value --secret-id graveyard/dev/github/rites --secret-string file://./graveyard-rites.pem`. Delete the file. Repeat for `prod` when T12 comes. (The agent never runs this and never sees the key.)
  - [ ] T3.3 — **MANUAL (maintainer).** Set `/graveyard/dev/github/rites/app-id` to the numeric app ID (console or CLI). Tell the agent "T3 done" (no IDs in the message).

- [ ] T4 — `backend/rites`: dataset, classification, candidates (WR-RITE-1 to WR-RITE-4, WR-RITE-9 to WR-RITE-11, WR-TEST-1)
  - [ ] T4.1 — Scaffold the package (design §5.2), add `ast-grep-py` and `libcst` (run the dependency check on the versions `uv lock` resolves; report verdicts), confirm the aarch64 wheels (V-WR-1) and the zip size (V-WR-2). **If `ast-grep-py` has no cp312 aarch64 wheel, stop and report; use the layer fallback in the design.**
  - [ ] T4.2 — `scripts/data/update_module_replacements.py` (pinned commit, writes `rites/data/module-replacements.json`, `LICENSE`, `SOURCE.md` with the SHA-256) and a test that the vendored file's hash equals `SOURCE.md` and its shape matches design §6.2 (V-WR-6). Seed `alternatives.yaml` for the haunted-house direct dependencies (design §6.2).
  - [ ] T4.3 — `dataset.py`, `classify.py`, `licence.py`, `candidates.py` with fakes for the verdict and the registry. Tests per class; the curated entry overrides e18e; Ailing and Cursed candidates are dropped; a copyleft candidate for a permissive original is flagged and ranked last; unknown licence flagged.

- [ ] T5 — Manifest and lockfile editors (WR-RITE-8, WR-TEST-2)
  - [ ] T5.1 — `manifest_npm.py` with the round-trip check; `lock_npm.py` leaf removal (v2 and v3) and the instruction text for every other case. Property tests: untouched bytes are preserved; an edit then the inverse edit returns the original; a refusal leaves the input unchanged. Fixtures: the real `package.json` and `package-lock.json` of haunted-house (copied into `rites/tests/fixtures/`, 87 KB lock is fine).
  - [ ] T5.2 — `manifest_py.py`: PEP 503 name match, comments, markers, hash continuation lines (removal handles them; replacement refuses). Property tests with generated `requirements.txt` content.

- [ ] T6 — Codemods (WR-RITE-5 to WR-RITE-7, WR-TEST-2)
  - [ ] T6.1 — `codemod_js.py` and the rule files for `left-pad`, `node-uuid`, `querystring`, `coffee-script`: binding resolution, `module_rename`, `call_rewrite`, `removal` with TODO markers. Property tests: output parses, idempotent, no-match returns the input byte for byte. Unit tests for every import form (`require`, default import, named import, side-effect import, dynamic import).
  - [ ] T6.2 — `codemod_py.py` (LibCST): `module_rename` with `attr_map` for `typed_ast`, `appdirs`; `removal` for `argparse`. Same properties.

- [ ] T7 — **Merge unit 1: plan generation, dark** (WR-RITE-1 to WR-RITE-11, WR-SEC-1 to WR-SEC-5)
  - [ ] T7.1 — `plan.py`, `diffing.py`, `body.py` (body is used in T8), `riteId` derivation, `planDigest`, limits, error codes. Tests: same inputs give the same id, digest and diff; every limit; hostile names in the body.
  - [ ] T7.2 — `github.py` read half (installation lookup, repo tree, blobs) with a JWT from `exhume.github_app` (generalised: it already takes the app ID and the PEM; add a function that takes `repositories` and `permissions` for the token). Recorded-response tests; a 404 on installation gives `APP_NOT_INSTALLED`.
  - [ ] T7.3 — `workflow/rites.py` with op `plan`; `scan/rites_store.py` (items, S3 `rites/`); the api route `POST /v1/scans/{scanId}/graves/{purl}/rites` (flag `rites`, kill switch, scan and node lookup, Lambda invoke); `GET /v1/scans/{scanId}/rites/{riteId}`; `openapi.yaml`, `routes.py` and the `routes` variable together; contract test paths.
  - [ ] T7.4 — `infra/modules/rites` (new) and the api changes of design §9, the `data` parameters (`rites/allowed-repos`, limits, `pr-enabled`, lifecycle rule), `observability` function list. Module tests: the role has no `bedrock:` action and no reader secret, the boundary variable is the `ai` ARN, reserved concurrency, alias. `scripts/ci/local-checks.sh all` for the touched directories.
  - [ ] T7.5 — **MANUAL (maintainer).** After the dev deploy: turn the dev flag `rites` on (`aws ssm put-parameter --overwrite --name /graveyard/dev/flags/rites --value on --type String`), call the plan route for a haunted-house scan with a `curl`, and check the diff. Turn the flag off again if anything looks wrong. Report the result.

- [ ] T8 — **Merge unit 2: draft PRs** (WR-PR-1 to WR-PR-12, WR-TEST-3)
  - [ ] T8.1 — Read the GitHub REST docs for the git data, pulls and installation endpoints and record the exact request and response fields used in `rites/tests/fixtures/README.md` (V-WR-3). `github.py` write half: blobs, tree, commit, ref, find-open-PR, create PR (draft). Recorded-response tests including the 422 "reference exists" path.
  - [ ] T8.2 — `limits.py` and the DynamoDB counters (conditional `ADD`), SSM limits. `pr.py` with the order of design §7.1; one unit test per refusal (`REPO_NOT_ALLOWED`, `APP_NOT_INSTALLED`, `PLAN_CHANGED`, `PLAN_STALE`, `BRANCH_CONFLICT`, global and per-repo `429`, `rites/pr-enabled=false`, kill switch). The static no-merge test (WR-TEST-3).
  - [ ] T8.3 — Handler op `open_pr`; the api route `POST /v1/scans/{scanId}/rites/{riteId}/pull-request`; per-route throttles; metrics `RitesPlanned`, `RitesPrOpened`, `RitesPrRefused{reason}`, `GitHubRateLimitRemaining` (the last one from the response header via a small observer argument, never from a client that logs). Contract tests.
  - [ ] T8.4 — **MANUAL (maintainer).** Dev flag on. `curl` the plan then the PR route for one haunted-house rite. Check: one draft PR, from `graveyard/...`, base `main`, body per `pr-voice.md`, nothing else changed. Call the route twice to see the same PR. Close the PR by hand. Report.

- [ ] T9 — **Merge unit 3: Last Rites modal** (WR-UI-1 to WR-UI-9, WR-TEST-5)
  - [ ] T9.1 — `web/components/rites/`: panel, cards, `diff-view.tsx`, modal state machine, `use-rite.ts`, friendly copy per problem code in `content/`. Vitest: every state of WR-UI-7, the disabled button until the box is ticked, the ineligible case with Download patch, flag off renders nothing.
  - [ ] T9.2 — Certificate integration (behind `<Feature name="rites">`), regenerated API types, MSW fixtures for plan and PR, one Playwright smoke (landing, certificate, modal, preview) and axe. Keyboard test: open with Enter, Tab order, Esc returns focus.
  - [ ] T9.3 — `scripts/ci/local-checks.sh` and the web CI job green.

- [ ] T10 — **MANUAL: demo repo and the end-to-end run** (WR-TEST-6, D-WR-7)
  - [ ] T10.1 — **MANUAL (maintainer).** In `olajaido/haunted-house`, add inert source stubs that are never run: `services/worker/app.py` (`import argparse`, `from typed_ast import ast3`, `import appdirs`) and `src/index.js` (`const qs = require('querystring'); qs.stringify({a: 1})`, `require('coffee-script')`). Update `EXPECTED.md` to say the stubs exist and are not executed. Re-scan on dev.
  - [ ] T10.2 — **MANUAL (maintainer).** Dev flag `rites` on. In the UI open Last Rites for `querystring` and `argparse`, preview, confirm, open the draft PR. Record the PR link, the diff and any surprise in `docs/KIRO_JOURNAL.md`. Close the PRs.

- [ ] T11 — Docs and steering (no code)
  - [ ] T11.1 — `structure.md`: new packages and separation rules (`rites/`, `core/flags.py`, `scan/rites_store.py`; the `workflow/rites.py` handler; boundary names). `testing.md`: coverage list. `product.md` and PRD §10.5: the scan-scoped rite paths; PRD §15.2: the actual haunted-house packages. `security.md`: the three boundaries replace "one role" wording where it names the boundary.
  - [ ] T11.2 — `README.md` section "Rites" (what the app can and cannot do, the allow-list), `SECURITY.md` note on the PR capability, the pr-voice stamp (`mortality model v2`).

- [ ] T12 — Prod promotion (MANUAL)
  - [ ] T12.1 — **MANUAL (maintainer).** Repeat T3.2 and T3.3 for prod. Install the app on the prod target if different. Turn `rites` on in prod **only if** the maintainer decides to ship it at the freeze; otherwise leave it off (the feature then ships hidden).

## Beyond the MVP (after T12, in this order)

- [ ] T13 — Lockfile edits for pnpm, yarn, poetry, uv (reuses `lock_*` modules; new editors with round-trip checks). Needs no IAM change.
- [ ] T14 — LLM-proposed candidates (RR-1 3): a role-policy statement `bedrock:InvokeModel` on the rites profile and models (no bootstrap), input is the ecosystem and package name only, output is a list of names that then pass the same gate (WR-RITE-3). A red-team fixture asserts a poisoned name cannot change the prompt.
- [ ] T15 — Monaco diff (bundled, lazy, no CDN, no CSP change unless a worker needs `worker-src blob:`; if it does, that is an `edge-site` change and a decision).
- [ ] T16 — Signed-in owners (GitHub user-to-server sign-in, a push-permission check) so any installed repo can receive a PR. Needs a spec of its own (sessions, IDOR checks).
- [ ] T17 — `requirements.txt` with hashes (compute from the PyPI JSON `digests`), PR labels, preview for repos without the app (reader token).

## Implementation record: the smallest demoable path (branch `feat/rites-mvp`, 29 Nov 2026)

Decision of the maintainer: freeze at 23:59 with a demoable Rites MVP, flag `rites` on in dev and off in prod. Built: T1 (flags), T2 (secret container and app ID), T4 to T9 in their smallest form, T11 (runbook `docs/runbooks/rites-setup.md`). The first MANUAL step is T3.2 and T3.3 (the secret value and the app ID); the commands are in the runbook.

**Done**
- Flags: `core/flags.py`, `flag_on`, `GET /v1/features`, nine SSM parameters (`flag_initial`: `rites` starts `on` in dev only, by a root expression that is the same text in both roots), `FeaturesProvider` in the web layout.
- `backend/rites`: curated `alternatives.yaml` (`querystring`, `argparse`, `typed-ast`), `package.json` editor with the round-trip check, `package-lock.json` leaf removal (v2, v3), `requirements.txt` editor, call-site search, plan, PR body, GitHub client, `plan` and `open_pr` operations with every refusal of WR-PR-3 to WR-PR-9, idempotence, the two hourly limits and the static no-merge test.
- Infra: `rites` module (base boundary: it calls no model), rites secret and app ID, `rites/` lifecycle rule, allow-list and limit parameters, api invoke grant, route throttles, api timeout 29 s.
- Web: Last Rites panel on the certificate, modal (plan, diff table, tick, open draft PR, link, every refusal), patch download, features provider.

**Deviations from the design (recorded in `openapi.yaml`)**
- The plan route is `POST /v1/scans/{scanId}/rites` with the package URL in the body: API Gateway allows a greedy variable only as the last segment, so `/graves/{purl+}/rites` cannot exist.
- The e18e dataset, licence and autopsy gate (RR-1 1, RR-2), and codemods (RR-3 call-site rewrites) are not built: the catalog holds packages whose replacement is a built-in or nothing (class `native` or `removal`), and a rite is refused (`CALL_SITES_FOUND`) while the repository imports the package. The haunted-house repo has no source files, so the demo needs no stubs (T10.1 is not needed for this path).
- The diff is a table, as D-WR-5 decided; Monaco is deferred.

**Deferred (not needed for the path)**: the e18e snapshot and `alternatives.yaml` for packages that are replaced by another package; the autopsy and licence gate of candidates; ast-grep and LibCST codemods and migration plans (RR-3, RR-4); pnpm, yarn, poetry and uv lockfile edits; `requirements.txt` with hashes; LLM candidates; per-repo `GET /v1/scans/{scanId}/rites/{riteId}`; rite cards for Seal and Necromancy in the modal; Playwright smoke for the modal (Vitest and axe cover it); the `GitHubRateLimitRemaining` alarm; signed-in owners; Monaco; PR labels. They stay in the list above (T13 to T17).
