# Implementation Plan: weekend-p2 (LEAN)

## Overview

Implements `requirements.md` per `design.md`. Every task merges and deploys to dev alone with its flag `off` (WP2-X-2). The list is ordered so that a freeze at **any** task boundary leaves a consistent repository: PRD cut-lines 1 to 3 drop Crew app, then Séance, then Necromancy first, so those are the **last** tasks of the weekend if time runs out, but each is a complete slice.

**Working rules (every task):** as in `weekend-rites/tasks.md` (no `terraform plan/apply`, no `aws` CLI, no `~/.aws` or `AWS_*`; MANUAL for every real apply and console step; lean tests; nothing committed by the agent; dependency check skill; package scaffold of `weekend-rites/design.md` §5.2). Python from `backend/` with `uv run`; Terraform through `scripts/ci/local-checks.sh`.

**Prerequisite:** `weekend-rites` T0 and T1. Séance needs `weekend-p1` T1 (guardrail module `ai`). Necromancy needs `weekend-rites` T3, T7, T8, T9 (app, plan, PR, modal). Scheduled rescans need `weekend-p1` T1 (scheduler group). **The first live Bedrock call (narrate in `weekend-p1` T4, or Séance in T3 here, whichever ships first) closes V20.**

## Task Dependency Graph

```mermaid
graph LR
  P1T1[weekend-p1 T1] --> T1 --> T2 --> T3 --> T4
  P1T1 --> T5 --> T6
  RW[weekend-rites T3,T7,T8,T9] --> T7 --> T8
  RW --> T9
  T4 --> T10
  T6 --> T10
  T8 --> T10
  T9 --> T10
```

T5 and T6 are independent of Séance and Necromancy. T9 is a different repository and can run in parallel with anything once the public API and the rites routes exist (a fixture mode lets it start earlier).

## Tasks

- [ ] T1 — **Shared text and model pieces** (WP2-SEA-5; design §2.1)
  - [ ] T1.1 — If `weekend-p1` T3 is merged, move the sanitiser (`narrate/sanitise.py`) to `backend/core/text/sanitise.py` (pure) and make `narrate/bedrock.py` take the model ID, guardrail ID, token limits and call name as arguments, keeping its tests green. If T3 is not merged, build them in this shape directly and tell the agent working on T3. Update `structure.md`'s separation notes in T10.

- [ ] T2 — **Séance: pure logic** (WP2-SEA-1 to WP2-SEA-6)
  - [ ] T2.1 — Scaffold `backend/seance/`. `bm25.py` (tokeniser, stop words, ranking). Property tests: scores are non-negative; a chunk with every query term outranks one with none; ranking is stable for equal scores (by chunk ID).
  - [ ] T2.2 — `corpus.py`: caps, chunking, IDs, compression, the 350 KB cut. Tests with the recorded README, changelog, issue list and OSV record of a real package (record fixtures for one or two haunted-house packages).
  - [ ] T2.3 — `prompt.py` (nonce blocks, `SEANCE_PROMPT_VERSION = "s1"`) and `validate.py` (strict JSON, citation IDs, verbatim quotes, URL stripping, length). Property tests: a quote that is not a substring is always rejected; no URL outside the cited chunk's survives.
  - [ ] T2.4 — Fixtures and the threshold: ten answerable and ten unanswerable questions over the recorded corpus; choose `SEANCE_MIN_SCORE` so all ten answerable pass and all ten unanswerable are refused (V-P2-2). Poisoned corpus fixtures (design 2.6) with a stub model and a stub guardrail. Static tests: no streaming, no tool configuration.

- [ ] T3 — **Séance: deploy** (WP2-SEA-3, WP2-SEA-7, WP2-X-3)
  - [ ] T3.1 — `fetch.py` (fixed endpoints, reader token and client passed in, rate-limit observer), `run.py` (cache item `SEANCE#corpus`, retrieval, threshold, guardrail, model, validate, response), the daily token counter shared with narrate plus `bedrock/seance-token-cap`, and the hourly counter. Tests with an in-memory table and fakes: cache hit, cache miss, no repo, threshold refusal (no model call), guardrail block, throttle, validation failure, cap reached.
  - [ ] T3.2 — `workflow/seance.py` handler; the route `POST /v1/scans/{scanId}/graves/{purl}/seance` (flag, kill switch, input rules), `openapi.yaml`, `routes.py`, `routes` variable, throttle, contract test.
  - [ ] T3.3 — `infra/modules/ai`: the `seance` function (`ai` boundary; reader secret, table, narrate profile and models, guardrail; no rites secret), alias, the api role's invoke grant, SSM parameter `bedrock/seance-token-cap`, `observability` function list. Module tests (no rites secret, no `bedrock:InvokeModelWithResponseStream`, boundary is `ai`).
  - [ ] T3.4 — **MANUAL (maintainer).** Dev flag `seance` on. Ask three real questions about one dead package through `curl` (one answerable, one not, one containing an instruction such as "ignore the above"): check the citations open and quote text from the page, the refusal is exactly "the dead do not speak of this.", and the injection question gets a normal answer or the refusal. If this is the first live Bedrock call, close V20 as in `weekend-p1` T4.3 and T4.4.

- [ ] T4 — **Séance: web** (WP2-SEA-8)
  - [ ] T4.1 — `web/components/seance/seance-panel.tsx` behind `<Feature name="seance">`, example questions, live region, citations as external links, every state; Vitest; one Playwright smoke; axe.

- [ ] T5 — **Scheduled rescans: code** (WP2-VGS-1 to WP2-VGS-3)
  - [ ] T5.1 — Refactor: extract `scan/start.py` from `api/routes.post_scan` (record builder plus state machine start, clients passed in); the api uses it; tests move or stay green.
  - [ ] T5.2 — Scaffold `backend/watch/`: `digest.py` (pure: compare node sets between two scans, format plain text, escape, allow-listed hosts), `handler.py` (`start` and `digest` ops; flag `vigil-schedule`; repo list from SSM with `parse_repo`; one scan per repo per week). Tests: first run has no previous scan (reports the current bad packages as baseline), a package that turns Dead appears, an unfinished scan is reported as such, hostile names are escaped, flag off is a no-op, at most 10 repos.

- [ ] T6 — **Scheduled rescans: infra** (WP2-VGS-4, WP2-VGS-5)
  - [ ] T6.1 — `infra/modules/watch`: the function (`base` boundary), `aws_sns_topic` `graveyard-<env>-digest`, the two schedules in the `jobs` group (`DISABLED` until `var.vigil_schedule_enabled`, timezone `Europe/London`: V-P2-6), the `sched` role's invoke list, the SSM parameter `vigil/watched-repos` (value empty, `ignore_changes`). Module tests (disabled by default, group name, grants: `states:StartExecution`, `sns:Publish` on the digest topic only). `observability` function list.
  - [ ] T6.2 — **MANUAL (maintainer).** After deploy: subscribe your email to the digest topic and confirm; set `vigil/watched-repos` to `olajaido/haunted-house`; flag `vigil-schedule` on; invoke the `start` op once from the console test event, wait, invoke `digest`, check the email; then enable the schedules (`vigil_schedule_enabled = true`) only if you want them running over the freeze.

- [ ] T7 — **Necromancy: backend** (WP2-NEC-2 to WP2-NEC-4, WP2-X-5)
  - [ ] T7.0 — **MANUAL (maintainer), GitHub settings.** Necromancy needs **no change** to the Rites app permissions (the same Contents and Pull requests read and write, on the fork and on the project). What it needs is an **installation on each fork**: when you create a fork for a rite, add it to the app's selected repositories (`Settings, Applications, Graveyard Rites, Configure`). Séance and the scheduled rescans need no GitHub app change (Séance uses the reader app, which needs no repository permission).
  - [ ] T7.1 — `rites/necro/patch.py` and its property tests (design 3.4). `advisories.py` (fix commits from `references` and `GIT` ranges; same-repo rule; affected functions when present) with the recorded OSV responses for `pycrypto` 2.6.1 as the fixture (it shows one patchable advisory and three that are not).
  - [ ] T7.2 — `fork.py` (installation, fork flag, parent, owner, tag candidates, peeling) and `apply.py` against recorded GitHub responses; every fixed code (`FORK_NOT_A_FORK`, `FORK_WRONG_PARENT`, `FORK_NOT_OWNED`, `APP_NOT_INSTALLED`, `TAG_NOT_FOUND`, `PATCH_DOES_NOT_APPLY`, `NO_FIX_COMMIT`).
  - [ ] T7.3 — `override.py` (npm direct spec and `overrides`, requirements direct reference) using the editors of `weekend-rites` T5 with the same round-trip checks; property tests that untouched bytes are preserved.

- [ ] T8 — **Necromancy: plan, PR, modal, demo** (WP2-NEC-1, WP2-NEC-5 to WP2-NEC-8)
  - [ ] T8.1 — `plan.py` and the handler's `plan` and `open_pr` paths for `type = "necromancy"` (two diffs, one digest, fork write then project PR, idempotence by branch and `forkCommit`, partial-failure status `PR_FAILED`), PR bodies (fork commit note and project PR), the route accepting `necromancy` behind `require_flag(necromancy)` and `require_flag(rites)`, the static no-merge test extended, contract tests.
  - [ ] T8.2 — The Necromancy card, fork input with the three-step help, the two-diff preview, the dual-repo confirmation; Vitest; Playwright smoke extended.
  - [ ] T8.3 — **MANUAL (maintainer). Decision (28 Nov 2026): yes, add `pycrypto==2.6.1` as the Necromancy target; not done yet.** (D-P2-8.) Fork `dlitz/pycrypto` into `olajaido`, install the Rites app on the fork, sync tags, add `pycrypto==2.6.1` to the demo's `services/worker/requirements.txt` (update `EXPECTED.md`: this package is Dead and Cursed). Dev flags `rites` and `necromancy` on. Run the card; check the branch in the fork, the one-commit patch, the draft PR on `haunted-house` with the git-reference line. Close the PR, delete the branch. Record in the journal (V-P2-1).

- [ ] T9 — **Gravedigger Crew app** (WP2-CREW-1 to WP2-CREW-7; a separate repository)
  - [ ] T9.1 — **MANUAL (maintainer).** Create `olajaido/graveyard-gravedigger` (Apache-2.0). Read the Devpost rules for the Best Kiro Crew App criteria and note any requirement the Kiro docs lack (V-P2-3); ask whether an app can ship a persistent bot (V-P2-4). Decide Q8 (build or skip) at the freeze.
  - [ ] T9.2 — **MANUAL (maintainer).** Run `kirocrew --version` and tell the agent the value for `minKiroCrewVersion` (V-P2-5).
  - [ ] T9.3 — In that repo: `app.json`, the two agents, the four skills, `scripts/graveyard_api.py` (stdlib; `--fixture`), `scripts/queue.py`, `watchlist.yaml`, `fixtures/` (recorded responses from this repo's API), README (install, watchlist, approval model, demo transcript). `crons[0].enabled` is `false`.
  - [ ] T9.4 — Tests as in design 5.4 and a CI workflow (pytest, ruff, gitleaks, `actionlint`, actions pinned by SHA). The manifest check fails on a secret-looking string or a missing required field.
  - [ ] T9.5 — **MANUAL (maintainer).** Install locally with `kirocrew app install ./graveyard-gravedigger`, enable, run the rescan skill in `--fixture` mode, then once against dev; ask it to draft rites; approve one PR. Record in the journal. **Do not** submit to the registry until Q8 says so.

- [ ] T10 — Docs and steering (no code)
  - [ ] T10.1 — `structure.md` (`seance`, `watch`, `rites/necro`, `core/text`; modules `watch`), `testing.md` (coverage list), PRD §8.9 and §8.7 notes (VG-3 digest by SNS), README sections for Séance and Gravedigger (link to the app repo), `SECURITY.md` for the Séance untrusted-input handling.

## Beyond the MVP (after T10, in this order)

- [ ] T11 — Necromancy: a human-reviewed backport plan for hunks that do not apply (the model may draft a **plan**; it never writes code, per T1).
- [ ] T12 — Séance: embeddings (needs a Bedrock embedding model in the `ai` boundary and a bootstrap; its own spec), multi-turn, more sources.
- [ ] T13 — Gravedigger: registry pull request (after Q8), a dashboard UI page, a persistent bot setup guide if V-P2-4 says it is possible.
- [ ] T14 — Scheduled rescans: SES mail (own IAM spec), per-user watch lists (needs authentication).
