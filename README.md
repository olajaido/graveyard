# Graveyard

Graveyard finds the dead dependencies hiding in your npm and PyPI lockfiles, shows the evidence for every death, and — where Last Rites is enabled (currently the dev environment and the demo) — opens a draft pull request to bury them.

**Live app:** <https://lastrites.dev> · **Demo repo:** [olajaido/haunted-house](https://github.com/olajaido/haunted-house) · Built with [Kiro](https://kiro.dev) for Kiroween 2026.

Dependabot upgrades what's alive. Graveyard deals with what's dead: the deprecated, archived and unmaintained packages that every codebase carries, with an unfixable vulnerability detection on top. No account needed: point it at a public GitHub repo and read the results.

## What it does

- **Exhume.** Paste a public repo (`owner/name`). Graveyard resolves the dependency graph across services, without ever cloning or running your code.
- **The graveyard.** Every package that is not Alive gets a grave: state (Resting, Ailing, Dead), Cursed (unfixable vulnerability) and Wounded (fixable one), sorted by exposure and blast radius. A spooky scene by default; **Lights On** is one click and gives a plain table.
- **The death certificate.** One page per package: the verdict, the deterministic **mortality score** (0–100) with every contributing signal, the raw evidence with its source URL, and the paths through which the package reaches you. Every point is traceable; nothing is hand-waved.
- **AI epitaphs.** A short, grounded narrative per grave, written by Amazon Bedrock (Claude, EU region) behind a Bedrock Guardrails prompt-attack filter, from labelled evidence only. The model never computes the score; if the LLM call fails, a template falls in.
- **Last Rites.** For the demo, Graveyard plans a deterministic replacement for a dead package that has a built-in or standard-library successor, and opens a **draft** pull request. It never merges: a human always disposes. Allow-listed repos only, rate-limited, dev environment only.

## Architecture

A scan is a Step Functions pipeline of small Lambda functions (Python 3.12, arm64):

```
validate → fetch manifests → SBOM (Syft layer) → graph → classify (score) → narrate (Bedrock) → finalise
```

- **Sources:** deps.dev, OSV.dev, GitHub GraphQL (via a read-only GitHub App), npm registry, PyPI — queried in parallel; one source failing never fails the scan.
- **Data:** DynamoDB single table, S3 (KMS-encrypted, lifecycle rules), no VPC.
- **Edge:** CloudFront + WAF, static Next.js site in S3, API via Lambda.
- **AI:** Bedrock with Guardrails, tokens capped per scan and per day.
- **Feature flags** live in SSM Parameter Store and fail **closed**: if the flag cannot be read, the feature is off.

```mermaid
flowchart LR
    W[Browser] --> CF[CloudFront + WAF]
    CF --> S3[S3 static site]
    CF --> API[API Gateway + Lambda]
    API --> SFN[Step Functions scan]
    SFN --> L1[validate / fetch / SBOM / graph]
    L1 --> DB[(DynamoDB)]
    L1 --> BR[Bedrock narrate]
    L1 --> SRC[deps.dev, OSV, GitHub, npm, PyPI]
```

The OpenAPI spec (`backend/api/openapi.yaml`) is the source of truth for the API; the web client types are generated from it.

## Graveyard inside Kiro

This repo is a Kiro-native project, and the same check that powers the site runs where dependencies actually get added: inside the agent session.

- **Dead-install blocker** (`.kiro/hooks/dead-install-blocker.json`): a `PreToolUse` hook that intercepts npm, pnpm, yarn, pip, uv and poetry install commands, autopsies each new package, and blocks the ones Graveyard can show are Dead or Cursed. Fails open.
- **MCP server** (`.kiro/settings/mcp.json`): the `graveyard` server exposes `autopsy_package` (one package URL) and `autopsy_project` (this repository's own dependency tree). Any MCP-capable agent can call it.
- **Coroner agent** (`.kiro/agents/coroner.json`): the independent labeller used to build the evaluation set, sandboxed to public package registries and one staging file.
- **Skills**: `check-before-adding-dependency` (`.kiro/skills/check-before-adding-dependency/`) runs before any new dependency is added; `reading-a-verdict` (`.kiro/skills/reading-a-verdict/`) explains the verdict words (Alive, Resting, Ailing, Dead, Cursed, Wounded).
- **Specs and steering** (`.kiro/specs/`, `.kiro/steering/`): every feature was built from a Kiro spec (requirements, design, tasks) under standing steering rules for product, security, structure, testing and Terraform. The `powers/graveyard/` folder packages the MCP server, skills and hook template as an installable Kiro Power.
- Graveyard eats its own dog food: the hook and CI autopsy the project's own dependencies.

## Local setup

Backend (Python 3.12, [uv](https://docs.astral.sh/uv/)):

```sh
cd backend
uv sync                       # core install
uv sync --extra mcp           # + the MCP server
uv run pytest -q              # tests
HYPOTHESIS_PROFILE=ci uv run pytest -m property -q
uv run ruff check && uv run ruff format --check
uv run mypy --strict core
```

The CLI is available as `uv run graveyard` (autopsy a package, check an install command).

Web (Node 22, from `web/`):

```sh
npm ci
npm run dev                   # http://localhost:5173, needs an API origin or same-origin API
npm test                      # Vitest + axe accessibility checks
```

To see the full site against the mock API (no AWS needed), the committed capture of a real scan of the demo repo drives an MSW-based mock:

```sh
npm run build:e2e             # static build with the mock API compiled in
npm start                     # serves out/ on port 5173
```

## Deploy your own copy

Everything is Terraform; CI holds no AWS keys (GitHub Actions OIDC).

1. Bootstrap the foundation once, from your workstation: [`docs/runbooks/terraform-bootstrap.md`](docs/runbooks/terraform-bootstrap.md) (state bucket, KMS, OIDC roles, budget).
2. Set up the Rites GitHub App and its secrets: [`docs/runbooks/rites-setup.md`](docs/runbooks/rites-setup.md).
3. Deploy the edge (site, API domain, certificate, WAF): [`docs/runbooks/edge.md`](docs/runbooks/edge.md).

CI flow: merge to `main` → plan dev and prod → apply dev → a required reviewer approves prod → apply prod and upload the site. Plans and applies run through pinned, SHA-verified actions; images are pinned by digest.

## Security notes

- **Least privilege:** one IAM role per Lambda, scoped to specific resource ARNs; two GitHub Apps, one read-only Reader for fetching, one Rites app with `contents:write`/`pull_requests:write` on allow-listed repos only. No user code is ever executed; resolution is metadata-only.
- **Boundaries:** the server builds every GitHub URL from a validated `owner/name`; no caller-supplied URL is fetched (no SSRF). Streamed with depth limits.
- **Untrusted by default:** third-party text (READMEs, advisories) is treated as attacker-controllable; the Bedrock Guardrails prompt-attack filter runs on every call that touches it, and the LLM never writes the remediation, it only picks a deterministic codemod rule.
- **Access Analyzer gate:** every CI apply fails if IAM Access Analyzer reports an external or unused access finding.
- **Supply chain:** every dependency pinned with a lockfile, images by digest, actions by SHA; gitleaks on every commit (allow-list in `.gitleaksignore`, reviewed findings only).

## Licence

Apache-2.0 — see [LICENSE](LICENSE). Third-party components and their licences are acknowledged in the web app (`@fontsource` typefaces) and in the evaluation set's pinned snapshots.

> Graveyard shares an AWS account with other projects and its budgets, tags and monitors are scoped accordingly. Before real production use, give it its own account.
