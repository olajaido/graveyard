# IAM and bootstrap plan: weekend-rites, weekend-p1, weekend-p2 (one bootstrap apply)

> **Status:** DRAFT for the maintainer's review, 28 Nov 2026. This file is the single IAM plan for all three weekend specs. It is task 0 of `weekend-rites` (`tasks.md` T0). No feature starts until the maintainer has applied the bootstrap once (T0.8).
> **How it was built:** every Terraform resource type that any of the three specs adds was listed, then each provider call was matched against `infra/modules/github-oidc/*.tf` (the real Sids, `act` lists and ARN patterns), the AWS Service Authorization Reference (read 28 Nov 2026) and the history of what has already been applied. The boundary sizes were computed with a script that reproduces today's pinned sizes exactly (dev 6,066, prod 6,084), then re-run for each proposal.
> **Rules:** §0 of the infra specs applies. The agent runs no `terraform plan/apply`, no `aws` CLI, and never reads `~/.aws` or `AWS_*`. Everything that touches real AWS is a MANUAL task for the maintainer.

## 1. Result in six lines

1. **The CI plan and apply roles need no new Allow statement for any of the three specs.** Every Terraform resource type the features add is already covered by an existing Sid, except four groups that have never been applied (Bedrock guardrail, EventBridge Scheduler, CloudWatch dashboard, S3 CORS). Those four are documented in §4 with the source that backs each action and a one-line fix if the first apply disagrees. One cheap insurance addition is proposed (`cloudwatch:ListDashboards` on `*`, metadata only).
2. **Only the apply roles' `iam` policy changes** (the boundary condition on `iam:CreateRole` becomes a list of three ARNs, about +170 characters).
3. **The workload boundary needs no new action, but it cannot take any addition today** (60 characters spare in prod, 78 in dev). A single boundary, compacted as far as safely possible, reaches 5,441/5,459 characters (about 700 spare, 11%). Splitting it into three boundaries (`base`, `ai`, `sfn`) gives 2,918, 4,500 and 3,004 characters in dev (measured by `terraform test` on the built policies; margins 3,226, 1,644 and 3,140) and also removes Bedrock and log-delivery rights from roles that never need them. Decision **D-IAM-1** below recommends the split.
4. **Role policies (the grant) need no bootstrap.** The apply roles already create workload roles and write their inline policies (`ManageWorkloadRoles`). Only the boundary (the ceiling) and the apply roles' own policies live in the bootstrap.
5. **Three features were deliberately designed to avoid new IAM** (§6): guardrail on the Classic tier, a Lambda canary instead of CloudWatch Synthetics, and a report returned inline instead of through presigned S3 GET. Each has a "beyond the MVP" path with its exact IAM cost.
6. **Expected bootstrap plan: 4 to add, 7 to change, 0 to destroy** (§7; 4 to change without D-IAM-6).

## 2. Decisions for the maintainer

| ID | Decision | Recommendation | Alternative and its cost |
|----|----------|----------------|--------------------------|
| D-IAM-1 | Split the workload boundary into `graveyard-<env>-boundary` (base), `-boundary-ai`, `-boundary-sfn`. | **Split.** Largest policy 4,511 characters (26% spare). A role cannot have two boundaries, so the split is by role kind. Roles: `ai` = narrate, seance (and rites, if it ever calls a model); `sfn` = the state machine role; `base` = everything else. | **Single compacted boundary:** merge the two E5 model statements, drop streaming, merge E1/E2 and the two States statements, use a profile pattern in the region-deny exemption: 5,441 dev / 5,459 prod, about 700 spare. It fits everything in this plan but one later addition of about 250 characters (for example a guardrail profile) would use a third of the margin. |
| D-IAM-2 | Remove `bedrock:InvokeModelWithResponseStream` from every boundary statement (no streaming, requirement 4). | Remove. It is a narrowing; no code path streams (Converse, not ConverseStream). | Keep it: costs about 120 characters and keeps a streaming path open that nothing uses. |
| D-IAM-3 | Region-deny exemption for `bedrock:InvokeModel` uses `ArnNotLike` on `arn:...:inference-profile/eu.anthropic.claude-*` (first written as `StringNotLike`; Access Analyzer reported SECURITY_WARNING STRING_LIKE_OPERATOR_WITH_ARN_CONDITION_KEYS on 28 Nov 2026, so the ARN operator is used and a test forbids String*Like on any key ending in Arn or ARN) instead of listing both profile ARNs. | Use the pattern in the `ai` boundary. The Allow statements still pin the two exact profile ARNs and the 14 exact model ARNs, so effective access does not change; only the Deny's exemption is shorter. | Keep both ARNs (about 85 characters more). |
| D-IAM-4 | Guardrail tier. | **Classic**, no customer-managed key, no guardrail profile. | **Standard** tier needs cross-Region guardrail inference. `ApplyGuardrail` is then authorised on `guardrail-profile/eu.guardrail.v1:0` in each destination Region (docs: "Permissions for using cross-Region inference with Amazon Bedrock Guardrails"), which collides with the boundary's region deny exactly as V20 did for models. It would need a second carve-out in the `ai` boundary (about 450 characters) and a maintainer decision on the region deny. Not needed for English prompt-attack filtering. |
| D-IAM-5 | Monitoring canary. | **A Lambda canary on EventBridge Scheduler** (`graveyard-<env>-canary`), alarm on a custom metric. | **CloudWatch Synthetics** (PRD §12). Synthetics creates a Lambda function named `cwsyn-<canary>-<id>` and uses Lambda layers on the caller's behalf. Neither name matches `function:graveyard-<env>-*`, so it needs new Lambda statements on `cwsyn-graveyard-<env>-*`, `lambda:GetLayerVersion` on an AWS-owned layer, a canary artefact bucket and a canary execution role. That is a second bootstrap, and it cannot be verified without AWS. Listed as beyond the MVP (§6). |
| D-IAM-6 | Insurance: add `cloudwatch:ListDashboards` to `star_reads.ops`. | Add (names only, no data). Precedent: infra-edge added two such reads before its first apply. | Omit and risk a second bootstrap if the provider lists first. |

## 3. Workload boundaries (the ceiling)

### 3.1 Content

Statements are shown by Sid. `E1E2` merges the two X-Ray exceptions (same resource, no condition). Resource patterns are today's (`graveyard-<env>-*`).

| Statement | `base` | `ai` | `sfn` | Notes |
|-----------|:-----:|:----:|:-----:|-------|
| LogsWrite, SsmRead, KmsUse (key tags), DynamoDbItems, S3Objects | yes | yes | yes | S3Objects on `graveyard-<env>-*`; the sfn role needs only `GetObject` but keeps the shared form for simplicity (its role policy narrows). |
| E1E2 (X-Ray), E3 (`cloudwatch:PutMetricData`, namespace `Graveyard/<env>`) | yes | yes | yes | Unchanged semantics. |
| States (`StartExecution`, `DescribeExecution`, `StopExecution` on the state machine, `execution:` and `express:` ARNs) | yes | no | yes | The two current statements are merged. `StartExecution` on an `express:` ARN names no real resource. |
| LambdaInvoke, SnsPublish | yes | no | invoke only | Roles that call models never invoke Lambda or publish. |
| SecretValues (`secret:graveyard/<env>/*`) | yes | yes | no | The role policy narrows to one secret (reader or rites). |
| ApplyGuardrail (guardrail ARN, key-tag condition) | no | yes | no | |
| E5Profiles + E5Models (`bedrock:InvokeModel` only) | no | yes | no | The E5ModelNarrate and E5ModelRites statements merge into one `E5M` statement: 14 model ARNs and `bedrock:InferenceProfileArn` equal to either profile. Bedrock itself ties a profile to its own models, so the cross-pairing this allows cannot occur. |
| E10 (log delivery, for `*-sfn` roles) | no | no | yes | Moves out of the shared boundary. The `aws:PrincipalArn` condition stays as a second lock. |
| DenyIam, DenyCost, DenyGlobalOutsideUsEast1 | yes | yes | yes | |
| DenyOutsideRegion | plain | with `bedrock:InvokeModel` in `NotAction` | plain | |
| DenyInvokeOutside (exemption by profile pattern) | no | yes | no | D-IAM-3. |

### 3.2 Sizes (computed, characters; limit 6,144)

| Policy | Dev | Prod | Spare (dev / prod) |
|--------|----:|-----:|--------------------|
| Today's single boundary | 6,066 | 6,084 | 78 / 60 |
| Option A: one boundary, compacted (no streaming, merges, pattern exemption) | 5,441 | 5,459 | 703 / 685 |
| **Option B: `base`** | 2,918 | 2,933 | 3,226 / 3,211 |
| **Option B: `ai`** | 4,500 | 4,511 | 1,644 / 1,633 |
| **Option B: `sfn`** | 3,004 | 3,019 | 3,140 / 3,125 |

The `ai` boundary is the largest, and it holds 14 model ARNs (about 870 characters). If the maintainer later accepts `arn:aws:bedrock:eu-*::foundation-model/<model>` (PRD §13.2's own wording; E5 was narrowed on 18 Nov), it drops by about 800 characters. This plan does not assume that.

### 3.3 Rules and tests

- Names: `graveyard-<env>-boundary` (unchanged, now `base`), `graveyard-<env>-boundary-ai`, `graveyard-<env>-boundary-sfn`. Path `/graveyard-ci/`. The existing deny `DenyCiIdentity` covers the new policies by path.
- `CreateWorkloadRoles` (apply `iam` policy) allows `iam:CreateRole` and `iam:PutRolePermissionsBoundary` when `iam:PermissionsBoundary` equals one of the three ARNs of that env. Nothing else changes in that statement.
- A role's boundary is chosen by the env root, not by IAM. `terraform test` in each env module asserts the mapping: `narrate` and `seance` take `boundary_arn_ai`, and `rites` takes the base boundary because it calls no model; the state machine role takes `boundary_arn_sfn`; everything else takes `boundary_arn`. No role name may end in `-sfn` except the state machine role (E10's principal pattern).
- `tests/boundary.tftest.hcl` asserts: no boundary allows `iam:*`, `budgets:*` or `ce:*`; `base` contains no `bedrock:` action; `ai` contains no `states:`, `lambda:` or `sns:` action and exactly the two profile ARNs and the 14 model ARNs; `sfn` contains E10 and no `secretsmanager:`; none contains `InvokeModelWithResponseStream`; each size at most 5,000 (margin of at least 1,100); dev and prod boundaries name no resource of the other env.
- `tests/edge.tftest.hcl` pins `== 6066` and `== 6084` (R9). T0 replaces that pin with the new sizes (pinned exactly, so any later change is a reviewed change).

### 3.4 Migration order (why there is a small window)

1. The maintainer applies the bootstrap (T0.8). This creates the two new boundaries and shrinks `base` in the same apply, and widens the `CreateWorkloadRoles` condition.
2. `base` no longer holds E10, E5 or `ApplyGuardrail`. No existing role except the state machine role used them. The state machine role loses log-delivery rights until step 3. Step Functions checks those rights only when a state machine is created or updated, so running scans are not affected.
3. The maintainer merges the pre-prepared env-root PR (T0.9) at once. CI (`graveyard-<env>-apply`) calls `iam:PutRolePermissionsBoundary` on the state machine role with the `-sfn` boundary, which the widened condition allows.
4. Rule for the window: no PR that updates the state machine merges between steps 1 and 3. If one does, its apply fails on the log-delivery check and is repeated after step 3. Nothing is lost.

## 4. CI roles: call-by-call audit

Columns: **Calls** are the provider's API calls by phase (C create, R read, U update, D delete). **Tag-on-create** says whether the create request carries tags, and which action authorises that. **On behalf** lists calls an AWS service makes with the caller's rights (forward access sessions) or checks against the caller. **Covered by** names the existing Sid (file in `infra/modules/github-oidc/`). **State**: E = applied successfully before (dev and/or prod), D = documented only (never applied in this account).

### 4.1 Resource types the three specs add or change

| # | Terraform resource | Calls | Tag-on-create | On behalf | Covered by | State |
|---|--------------------|-------|---------------|-----------|------------|-------|
| 1 | `aws_iam_role` (rites, narrate, seance, canary, watch, sched; names `graveyard-<env>-<x>`, path `/graveyard-<env>/`) | C `CreateRole`; R `GetRole`, `ListRolePolicies`, `ListAttachedRolePolicies`, `ListInstanceProfilesForRole`, `ListRoleTags`; U `UpdateAssumeRolePolicy`, `UpdateRole`, `PutRolePermissionsBoundary`; D `DeleteRole` | `Tags` on `CreateRole` need `iam:TagRole` | none | apply `iam`: `CreateWorkloadRoles` (**changed**: three boundary ARNs), `ManageWorkloadRoles` | E (changed condition) |
| 2 | `aws_iam_role_policy` (inline grant per role) | C/U `PutRolePolicy`; R `GetRolePolicy`; D `DeleteRolePolicy` | none | none | apply `iam`: `ManageWorkloadRoles` | E |
| 3 | `aws_lambda_function` + `aws_lambda_alias` (+ `aws_lambda_permission` for the API) | C `CreateFunction`, `PublishVersion`, `CreateAlias`, `AddPermission`, `PutFunctionConcurrency`; R `GetFunction`, `GetFunctionConfiguration`, `GetFunctionCodeSigningConfig`, `GetFunctionConcurrency`, `GetPolicy`, `GetAlias`, `ListVersionsByFunction`, `ListTags`; U `UpdateFunctionCode`, `UpdateFunctionConfiguration`, `UpdateAlias`; D `DeleteFunction`, `DeleteAlias`, `RemovePermission` | `Tags` on `CreateFunction` need `lambda:TagResource` | `iam:PassRole` of the execution role to `lambda.amazonaws.com` (checked against the caller) | apply `compute`: `Lambda`; apply `iam`: `PassWorkloadRoles` | E |
| 4 | `aws_cloudwatch_log_group` (`/aws/lambda/graveyard-<env>-<x>`) | C `CreateLogGroup`, `PutRetentionPolicy`; R `ListTagsForResource`, `ListTagsLogGroup`, `DescribeLogGroups`; D `DeleteLogGroup` | `Tags` need `logs:TagResource` | none | apply `ops`: `Logs` | E |
| 5 | `aws_secretsmanager_secret` (`graveyard/<env>/github/rites`) | C `CreateSecret`; R `DescribeSecret`, `GetResourcePolicy`, `ListSecretVersionIds`; U `UpdateSecret`; D `DeleteSecret` | `Tags` need `secretsmanager:TagResource` | Secrets Manager calls KMS as the caller: `GenerateDataKey`, `Decrypt`, `DescribeKey`, `CreateGrant` | apply `data`: `SecretContainers`, `KmsUseViaServices`, `KmsCreateGrant` | E (reader secret, same pattern) |
| 6 | `aws_ssm_parameter` (flags, caps, model IDs, allowed repos, app ID, watched repos) | C `PutParameter` (+ tags); R `GetParameter`, `ListTagsForResource`, `DescribeParameters` (on `*`); U `PutParameter`; D `DeleteParameter` | `ssm:AddTagsToResource` | none (type `String`, no KMS) | apply `data`: `Ssm`, `ReadStar` | E |
| 7 | `aws_cloudwatch_metric_alarm` (Bedrock throttles, `BedrockTokens`, GitHub rate limit, `SourceErrors` rate, canary, rites errors) | C/U `PutMetricAlarm`; R `DescribeAlarms` (on `*`), `ListTagsForResource`; D `DeleteAlarms` | `Tags` need `cloudwatch:TagResource` | alarm actions publish to the SNS topic (topic policy, not the caller) | apply `ops`: `CloudWatch`, `ReadStar` | E (including metric math, as `api_5xx`) |
| 8 | `aws_cloudwatch_dashboard` (`graveyard-<env>-overview`) | C/U `PutDashboard`; R `GetDashboard`; D `DeleteDashboards` | none (the resource has no tags) | none | apply `ops`: `CloudWatch` (resource `dashboard/graveyard-<env>-*`); plan `read-ops` | **D** (never applied). `cloudwatch:ListDashboards` added to `star_reads.ops` as insurance (D-IAM-6). Do **not** use `aws_cloudwatch_query_definition`: it is not in any list. Put queries in dashboard log widgets instead. |
| 9 | `aws_bedrock_guardrail` + `aws_bedrock_guardrail_version` (`graveyard-<env>-narrate`, Classic tier, no CMK) | C `CreateGuardrail` (request tags), `CreateGuardrailVersion`; R `GetGuardrail`, `ListTagsForResource`, `ListGuardrails` (on `*`); U `UpdateGuardrail`; D `DeleteGuardrail` | request tags `Project` and `Env` (`aws:RequestTag`); `bedrock:TagResource` | none without a CMK or a profile (D-IAM-4). With either, Bedrock would call KMS or the guardrail profile for the caller. | apply `ops`: `CreateGuardrails` (`*`: the SAR lists no `guardrail` resource for `CreateGuardrail`, only profile and policy types, so `*` is right), `TagNewGuardrails`, `ManageGuardrails` | **D** (no guardrail has ever been created). Source: Service Authorization Reference, Amazon Bedrock, read 28 Nov 2026. First-apply risk: low; if denied, the CloudTrail event names the action. |
| 10 | `aws_scheduler_schedule_group` + `aws_scheduler_schedule` (canary every 30 min; weekly watch) | C `CreateScheduleGroup` (tags), `CreateSchedule`; R `GetScheduleGroup`, `GetSchedule`, `ListTagsForResource`; U `UpdateSchedule`; D `DeleteSchedule`, `DeleteScheduleGroup` | group `Tags` need `scheduler:TagResource`; schedules take no tags | `iam:PassRole` of the schedule's role to `scheduler.amazonaws.com` (checked against the caller) | apply `compute`: `Scheduler`; apply `iam`: `PassWorkloadRoles` (`scheduler.amazonaws.com` already in `passable_services`) | **D**. **Trap, found by this audit:** a schedule's ARN is `schedule/<group>/<name>` and the pattern is `schedule/graveyard-<env>-*`. A schedule in the `default` group (`schedule/default/...`) is denied. Every schedule must be in a group named `graveyard-<env>-<x>`. A test asserts it. |
| 11 | `aws_s3_bucket_lifecycle_configuration` (new `rites/` rule, 30 days) | U `PutLifecycleConfiguration`; R `GetLifecycleConfiguration` | none | S3 calls KMS only on object writes | apply `data`: `S3Buckets` | E (resource exists; one more rule) |
| 12 | `aws_s3_bucket_cors_configuration` (browser POST of an SBOM) | U `PutBucketCORS`; R `GetBucketCORS`; D `PutBucketCORS` with empty rules (provider deletes via `DeleteBucketCors`, which is authorised by `s3:PutBucketCORS`) | none | none | apply `data`: `S3Buckets` (`s3:PutBucketCORS`, `s3:GetBucketCORS`) | **D** (CORS never set on this bucket) |
| 13 | `aws_sfn_state_machine` (adds `StageNarrate`, `Narrate`, an SBOM branch) and `aws_sfn_alias` | U `UpdateStateMachine`, `PublishStateMachineVersion`, `UpdateStateMachineAlias`, `ValidateStateMachineDefinition`; R `DescribeStateMachine` | none | `iam:PassRole` of the state machine role | apply `compute`: `StepFunctions`, `ExceptionE8` | E |
| 14 | `aws_apigatewayv2_route` and `aws_apigatewayv2_stage` (new routes, per-route throttles) | C `POST /apis/{id}/routes`; U `PATCH` on stage and routes; R `GET`; D `DELETE` | stage tags on update only | none | apply `edge`: `ManageHttpApis` (`apigateway:*` verbs on `apis/*` with the key-tag condition), `TagHttpApiChildren` | E |
| 15 | `aws_cloudfront_function` (CSP gains `connect-src` for the S3 upload host) | U `UpdateFunction`, `PublishFunction`; R `DescribeFunction`, `GetFunction` | none | `PublishFunction` is a separate call; both are in the list | apply `edge`: `ManageCloudFrontFunctions` | E |
| 16 | `aws_cloudfront_distribution` (only if a behaviour or header changes; this plan makes no such change) | U `UpdateDistribution`, `CreateInvalidation`; R `GetDistribution`, `GetDistributionConfig` | none | **CloudFront validates the viewer certificate with the caller's rights from another Region.** The `aws:ViaAWSService=false` condition on both region denies already allows this (infra-edge amendment E11, 26 Nov). | apply `edge`: `ManageDistributions`; `apply-guard` | E |
| 17 | `aws_wafv2_web_acl` (not changed by this plan: throttling is per API route; if a rate rule is added later, see right) | U `UpdateWebACL`; R `GetWebACL` | none | **`UpdateWebACL` and `CreateWebACL` are also authorised on `global/managedruleset/*/*` when the ACL references an AWS managed rule group** (E14, 27 Nov). | apply `edge-extra`: `ExceptionE14` | E |
| 18 | `aws_sns_topic` (`graveyard-<env>-digest` for the weekly digest) | C `CreateTopic`; R `GetTopicAttributes`, `ListTagsForResource`; U `SetTopicAttributes`; D `DeleteTopic` | `Tags` need `sns:TagResource` | none; the maintainer subscribes by hand (`aws_sns_topic_subscription` is **not** used) | apply `ops`: `Sns` | E |
| 19 | `aws_iam_policy` (the two new boundaries) | maintainer only: C `CreatePolicy`, `TagPolicy`; R `GetPolicy`, `GetPolicyVersion`, `ListPolicyVersions`; U `CreatePolicyVersion`, `DeletePolicyVersion`; D `DeletePolicy` | `Tags` need `iam:TagPolicy` | none | bootstrap, applied by the maintainer; CI never touches `/graveyard-ci/` (`DenyCiIdentity`) | E (same resource kind) |

### 4.2 Resource types the plan does not use, on purpose

`aws_synthetics_canary`, `aws_cloudwatch_query_definition`, `aws_ses_*`, `aws_sesv2_*`, `aws_bedrock_guardrail` with `kms_key_arn` or a profile, `aws_lambda_function_url`, `aws_secretsmanager_secret_version` (the PEM is put in by hand), `aws_sns_topic_subscription`, `aws_dynamodb_table` changes, `aws_kms_key` changes (the key policy already matches every role named `graveyard-<env>/graveyard-<env>-*`, so new roles need no key-policy edit). A guard (T0.6) fails CI when a resource type that is not in `infra/iam-audit.json` appears in `infra/modules/` or `infra/envs/`, so a later feature cannot add an unaudited type by accident.

### 4.3 Plan role

The plan role reads configuration only. Every row above has its read calls in an existing `graveyard-plan-read-*` policy: Lambda, Scheduler (`GetSchedule`, `GetScheduleGroup`), dashboards (`GetDashboard`), guardrails (`GetGuardrail`, with the tag condition `cond_read_all`), secrets (`DescribeSecret`), SSM, S3 (`GetBucketCORS`). The plan role never reads a secret value or a table item. Policy counts stay at 8 per role (limit 10); no apply policy file is added.

## 5. Workload roles (the grants, no bootstrap needed)

Created by the env roots through `module.lambda_function`. Each role gets: its own log group (write), `xray:PutTraceSegments` and `xray:PutTelemetryRecords`, `ssm:GetParameter(s)` on `parameter/graveyard/<env>/*`, `kms:Decrypt` on the app key, plus the rows below. `kms:GenerateDataKey` is added only for roles that write.

| Role (boundary) | Added grants | Notes |
|-----------------|--------------|-------|
| `rites` (`base`) | `secretsmanager:GetSecretValue` on `secret:graveyard/<env>/github/rites-*`; `dynamodb:GetItem/PutItem/UpdateItem/Query` on table; `s3:GetObject/PutObject` on `graveyard-<env>-artefacts*/rites/*`; `cloudwatch:PutMetricData` (namespace condition is in the boundary) | **No Bedrock.** Rites is deterministic, so it carries the `base` boundary (decision of 29 Nov 2026: least privilege; `base` holds everything the role needs: logs, SSM, KMS, the table, `rites/*` objects, one secret). A later task that adds LLM-proposed candidates moves the role to the `ai` boundary in the same change as the `bedrock:InvokeModel` statement. |
| `narrate` (`ai`) | `dynamodb:GetItem/Query/UpdateItem/PutItem`; `bedrock:InvokeModel` on `inference-profile/eu.anthropic.claude-haiku-5-5` and the 7 haiku foundation-model ARNs with `bedrock:InferenceProfileArn` equal to that profile; `bedrock:ApplyGuardrail` on the guardrail ARN | No streaming action, no S3, no secrets. |
| `seance` (`ai`) | `secretsmanager:GetSecretValue` on the **reader** secret; `dynamodb:GetItem/PutItem/UpdateItem/Query`; the same Bedrock and guardrail grants as `narrate` (the narrate profile, to avoid a third profile in the boundary) | |
| `canary` (`base`) | `cloudwatch:PutMetricData` | Outbound HTTPS only. |
| `watch` (`base`) | `states:StartExecution` on the state machine alias; `dynamodb:GetItem/PutItem/Query/UpdateItem`; `sns:Publish` on `graveyard-<env>-digest` | |
| `sched` (`base`) | `lambda:InvokeFunction` on the canary and watch aliases | Trust: `scheduler.amazonaws.com`. One role for both schedules. |
| `api` (`base`, existing) | adds `lambda:InvokeFunction` on the rites and seance aliases (the report is built inside `api`, so it needs nothing new; a `report` function for server-side PDF is beyond the MVP and would add one invoke grant and a `base`-boundary role); `s3:PutObject` and `s3:GetObject` on `.../uploads/*` (presigned POST and the existence check); `kms:GenerateDataKey` is already there | The presigned POST is signed with this role's session, so S3 checks these rights again when the browser posts (§6). |
| `validate`, `graph` (`base`, existing) | `validate`: `s3:GetObject` on `uploads/*`, `s3:PutObject` on `scans/*`; `graph`: no change (it reads `scans/*`) | SBOM upload copies the object into the scan's prefix so the 7-day `scans/` lifecycle applies. |
| state machine role (`sfn`, existing) | adds `lambda:InvokeFunction` on the narrate alias | |

## 6. Calls that AWS makes on a role's behalf (lessons applied)

| Situation | What happens | What the plan does |
|-----------|--------------|--------------------|
| Browser POST to a presigned URL | S3 authorises the upload as the **signing role** (the api Lambda role, via its session) and calls KMS as that role. The bucket policy denies a `PutObject` with no `x-amz-server-side-encryption` header (`DenyPutWithNoEncryptionHeader`). | The upload uses a presigned **POST** (a presigned PUT cannot enforce `content-length-range`), with the form fields `x-amz-server-side-encryption=aws:kms` fixed in the conditions, and `content-length-range` 1 to 5,242,880. The api role has `s3:PutObject` on `uploads/*` and `kms:GenerateDataKey`. Expiry 300 seconds, because the URL dies with the role session. |
| Secrets Manager `CreateSecret` with the app CMK | Secrets Manager calls KMS for the caller. | Same as the reader secret, which has been applied: `KmsUseViaServices`, `KmsCreateGrant`. |
| Bedrock call through a cross-Region profile | Bedrock evaluates the call in each destination Region. | Unchanged from V20: the `ai` boundary carves `bedrock:InvokeModel` out of the region deny only for calls through an approved profile. First live call closes V20 (`weekend-p1` narrate). |
| Guardrail on the Standard tier or with a CMK | Cross-Region guardrail inference or KMS grants run as the caller. | Avoided (D-IAM-4). |
| `CreateFunction` / `CreateSchedule` | The service checks that the caller may pass the role. | `PassWorkloadRoles` lists `lambda.amazonaws.com`, `states.amazonaws.com`, `scheduler.amazonaws.com`, `apigateway.amazonaws.com`. No new service. |
| CloudFront `UpdateDistribution` | Validates the certificate in us-east-1 with the caller's rights. | Already handled by the `aws:ViaAWSService=false` condition (E11). |
| WAF `UpdateWebACL` with managed rule groups | Authorised on the managed rule set resource too. | Already E14. This plan does not change the ACL. |
| Step Functions `UpdateStateMachine` with logging | Checks the role's log-delivery rights. | E10 moves to the `sfn` boundary (§3.4 describes the window). |
| EventBridge Scheduler runtime | Scheduler assumes the schedule's role to invoke the Lambda. | The `sched` role's trust names `scheduler.amazonaws.com`; its grant is `lambda:InvokeFunction` on two aliases. |
| CloudWatch Synthetics (not used) | Creates `cwsyn-*` Lambda functions and layers for the caller. | Avoided (D-IAM-5). |

## 7. The bootstrap apply (MANUAL, task T0.8)

**Changes in `infra/modules/github-oidc` and `infra/bootstrap`:**

1. `boundary.tf`: three documents per env (`base`, `ai`, `sfn`) built from shared locals, `InvokeModelWithResponseStream` removed, E5 statements merged, E10 only in `sfn`.
2. `policies_apply_core.tf` (`iam`): `CreateWorkloadRoles` condition is the list of the env's three boundary ARNs.
3. `policies_actions.tf`: `star_reads.ops` gains `cloudwatch:ListDashboards`.
4. `outputs.tf`: `boundary_arns = { base, ai, sfn }` per env.
5. Tests and the audit file (`infra/iam-audit.json`) and its guard.

**Expected plan (counts only; report these, no account IDs):** 4 to add (`graveyard-dev-boundary-ai`, `graveyard-dev-boundary-sfn`, and the two for prod), 7 to change (`graveyard-dev-boundary`, `graveyard-prod-boundary`, `graveyard-dev-apply-iam`, `graveyard-prod-apply-iam`, and, because D-IAM-6 is approved, `graveyard-plan-read-ops`, `graveyard-dev-apply-ops`, `graveyard-prod-apply-ops`), 0 to destroy. Without D-IAM-6 it would be 4 / 4 / 0. Any other line in the plan is a finding: stop and send it to the agent.

**Checks before the apply:** the runbook's Access Analyzer validation (V9) on the five changed or new policies; the sizes printed by `terraform test` match §3.2; the `ai` boundary names exactly the two profile ARNs and 14 model ARNs.

**After the apply:** a follow-up plan shows no changes; the maintainer merges the env-root PR (T0.9) within the hour; CI applies dev, then prod after approval. If the dev apply fails with `AccessDenied`, send the CloudTrail event name and resource (no account ID).

**Rollback:** `terraform apply` of the previous commit restores the old single boundary (the `base` document returns to its old content; the two new policies are deleted after the env roots point back). The window rules of §3.4 apply in reverse.

## 8. What can still need a second bootstrap, and what to do

| Risk | Likelihood | Detection | Fix |
|------|------------|-----------|-----|
| A `D` row (guardrail, scheduler, dashboard, CORS) is denied on its first dev apply. | Low (each backed by the SAR). | Dev apply fails; CloudTrail names the action. | Add the action to the named `act` list; one more bootstrap apply. These four land in one early PR (`weekend-p1` T1) so they surface on dev before any feature depends on them and before prod. |
| Standard-tier guardrail wanted later. | Product choice. | n/a | D-IAM-4 alternative; needs the maintainer's decision on the region deny and about 450 characters in `ai` (margin allows it). |
| Synthetics wanted later. | Product choice. | n/a | D-IAM-5 alternative; a separate IAM spec. |
| A role needs a service not in INF-APPLY-2. | None found. | The guard in T0.6. | Spec amendment first. |

## 9. Verification register

| ID | Question | How | Owner | Status |
|----|----------|-----|-------|--------|
| V-IAM-1 | The three-boundary sizes and the merged statements match §3.2. | `terraform test` in `github-oidc` (mocked provider) pins the exact sizes; the computation script reproduced 6,066 and 6,084 before any change. | agent (T0.2, T0.4) | **closed 28 Nov 2026** (106 tests pass) |
| V-IAM-2 | `CreateGuardrail` is authorised on `*` with request tags (no `guardrail` resource type for create). | SAR, Amazon Bedrock, read 28 Nov 2026. First dev apply. | agent (done for docs), maintainer (apply) | docs read; apply open |
| V-IAM-3 | A schedule in group `graveyard-<env>-jobs` matches `schedule/graveyard-<env>-*`. | ARN format `schedule/<group>/<name>` (Scheduler API reference). A module test asserts the group name (`weekend-p1` T1.4); the first dev apply confirms. | agent, maintainer | open |
| V-IAM-4 | `bedrock:InvokeModel` through the profile passes the `ai` boundary and the region deny. | First live call from `narrate` or `seance`, whichever ships first (closes V20). | maintainer (`weekend-p1` T4.3) | open |
| V-IAM-5 | Presigned POST with SSE-KMS fields is accepted by the bucket policy. | First upload on dev. | maintainer (`weekend-p1` T10.3) | open |
