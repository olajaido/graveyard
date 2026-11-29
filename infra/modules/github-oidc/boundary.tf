# Workload boundaries (INF-APPLY-7, INF-SHARED-1..4, design 5.2.6, amendment A8 of 28 Nov 2026, spec weekend-rites T0).
# Three per env, all on the CI path. A role carries exactly one, chosen by its kind in the env root:
#   base: every workload role that calls neither a model nor the log-delivery APIs (api, task functions, rites, canary, watch, scheduler).
#   ai:   the roles that call Bedrock (narrate, seance; rites if it ever does). Holds exception E5 and ApplyGuardrail.
#   sfn:  the state machine role. Holds exception E10.
# A boundary only caps: each role still gets its own narrower policy (PRD 13.2). Write actions are limited to the env's names
# and paths or the Project and Env tags; the exceptions that AWS cannot scope (E1, E2, E3, E5, E10) are listed as Exception*.
# Sizes are pinned by tests/boundary_split.tftest.hcl (iam-plan.md 3.2).
locals {
  bedrock_profiles = {
    narrate = var.bedrock_narrate_profile_id
    rites   = var.bedrock_rites_profile_id
  }
  # Exact ARNs (INF-SHARED-6): the inference profile in eu-west-2 and the foundation model, in each configured
  # region, that the profile routes to. The model ID is the profile ID without the eu. prefix.
  bedrock_profile_arn = { for k, id in local.bedrock_profiles : k => "arn:${local.p}:bedrock:${local.r}:${local.a}:inference-profile/${id}" }
  bedrock_model_arns = { for k, id in local.bedrock_profiles : k => [
    for region in var.bedrock_foundation_model_regions : "arn:${local.p}:bedrock:${region}::foundation-model/${trimprefix(id, "eu.")}"
  ] }
  # Region deny for the ai boundary (INF-REG-2, V20, D-IAM-3). Cross-region inference is evaluated in each destination region,
  # so the general deny would block calls routed outside eu-west-2. bedrock:InvokeModel is therefore handled only by
  # DenyInvokeOutside: denied outside the region unless the call came through an eu.anthropic.claude-* profile of this account
  # (both variables are validated to that prefix). The Allow statements still pin the two exact profile ARNs and the exact model
  # ARNs, so the pattern changes no effective access. A negated operator is true when the key is absent (IAM docs), so a direct
  # call with no bedrock:InferenceProfileArn is still denied. bedrock:InvokeModelWithResponseStream is in no boundary (D-IAM-2).
  profile_pattern = "arn:${local.p}:bedrock:${local.r}:${local.a}:inference-profile/eu.anthropic.claude-*"
  region_deny_ai = [
    merge(local.region_deny[0], { NotAction = concat(local.region_deny[0].NotAction, ["bedrock:InvokeModel"]) }),
    local.region_deny[1],
    {
      Sid      = "DenyInvokeOutside"
      Effect   = "Deny"
      Action   = ["bedrock:InvokeModel"]
      Resource = "*"
      Condition = {
        StringNotEquals = { "aws:RequestedRegion" = local.r }
        ArnNotLike      = { "bedrock:InferenceProfileArn" = local.profile_pattern }
      }
    },
  ]
  # Statements shared by the three boundaries, then the ones that make each kind different.
  boundary_common = { for e in local.env_list : e => [
    { Sid = "LogsWrite", Effect = "Allow", Action = ["logs:CreateLogStream", "logs:PutLogEvents"], Resource = slice(local.res[e].log_groups, 0, 3) },
    { Sid = "SsmRead", Effect = "Allow", Action = ["ssm:GetParameter", "ssm:GetParameters", "ssm:GetParametersByPath"], Resource = [local.res[e].parameter, trimsuffix(local.res[e].parameter, "/*")] },
    { Sid = "KmsUse", Effect = "Allow", Action = ["kms:Decrypt", "kms:GenerateDataKey", "kms:DescribeKey"], Resource = [local.gen.kms_key], Condition = local.cond_use[e] },
    { Sid = "DynamoDbItems", Effect = "Allow", Action = ["dynamodb:GetItem", "dynamodb:BatchGetItem", "dynamodb:Query", "dynamodb:PutItem", "dynamodb:UpdateItem", "dynamodb:BatchWriteItem"], Resource = [local.res[e].table] },
    { Sid = "S3Objects", Effect = "Allow", Action = ["s3:GetObject", "s3:PutObject", "s3:ListBucket"], Resource = [local.res[e].bucket] },
    # Exceptions E1 and E2 (approved 18 Nov 2026, merged 28 Nov): X-Ray has no resource-level permissions.
    { Sid = "ExceptionE1E2", Effect = "Allow", Action = ["xray:PutTraceSegments", "xray:PutTelemetryRecords"], Resource = "*" },
    # Exception E3: PutMetricData has no resource ARN; the namespace condition is the limit.
    { Sid = "ExceptionE3", Effect = "Allow", Action = ["cloudwatch:PutMetricData"], Resource = "*", Condition = { StringEquals = { "cloudwatch:namespace" = "Graveyard/${e}" } } },
    { Sid = "DenyIam", Effect = "Deny", Action = ["iam:*"], Resource = "*" },
    { Sid = "DenyCost", Effect = "Deny", Action = ["budgets:*", "ce:*"], Resource = "*" },
  ] }
  # One statement for the scan state machine and its Express children (scan-backend, merged 28 Nov 2026).
  boundary_states = { for e in local.env_list : e => {
    Sid      = "States"
    Effect   = "Allow"
    Action   = ["states:StartExecution", "states:DescribeExecution", "states:StopExecution"]
    Resource = [local.res[e].state_machine, "arn:${local.p}:states:${local.r}:${local.a}:execution:graveyard-${e}-*", "arn:${local.p}:states:${local.r}:${local.a}:express:graveyard-${e}-*"]
  } }
  boundary_base = { for e in local.env_list : e => concat(
    local.boundary_common[e],
    [
      local.boundary_states[e],
      { Sid = "LambdaInvoke", Effect = "Allow", Action = ["lambda:InvokeFunction"], Resource = [local.res[e].function] },
      { Sid = "SecretValues", Effect = "Allow", Action = ["secretsmanager:GetSecretValue"], Resource = [local.res[e].secret] },
      { Sid = "SnsPublish", Effect = "Allow", Action = ["sns:Publish"], Resource = [local.res[e].topic] },
    ],
    local.region_deny,
  ) }
  boundary_ai = { for e in local.env_list : e => concat(
    local.boundary_common[e],
    [
      { Sid = "SecretValues", Effect = "Allow", Action = ["secretsmanager:GetSecretValue"], Resource = [local.res[e].secret] },
      { Sid = "ApplyGuardrail", Effect = "Allow", Action = ["bedrock:ApplyGuardrail"], Resource = [local.gen.guardrail], Condition = local.cond_use[e] },
      # Exception E5 (approved, narrowed 18 Nov 2026; merged and streaming removed 28 Nov 2026): the exact profiles and the exact
      # foundation models behind them. No eu-* and no foundation-model/*. The model statement requires the call to come through
      # one of the two profiles; Bedrock itself ties each profile to its own models.
      { Sid = "ExceptionE5Profiles", Effect = "Allow", Action = ["bedrock:InvokeModel"], Resource = [local.bedrock_profile_arn.narrate, local.bedrock_profile_arn.rites] },
      {
        Sid       = "ExceptionE5Models"
        Effect    = "Allow"
        Action    = ["bedrock:InvokeModel"]
        Resource  = concat(local.bedrock_model_arns.narrate, local.bedrock_model_arns.rites)
        Condition = { StringEquals = { "bedrock:InferenceProfileArn" = [local.bedrock_profile_arn.narrate, local.bedrock_profile_arn.rites] } }
      },
    ],
    local.region_deny_ai,
  ) }
  boundary_sfn = { for e in local.env_list : e => concat(
    local.boundary_common[e],
    [
      local.boundary_states[e],
      { Sid = "LambdaInvoke", Effect = "Allow", Action = ["lambda:InvokeFunction"], Resource = [local.res[e].function] },
      # Exception E10 (approved 20 Nov 2026): log-delivery management for Step Functions execution logging. No resource-level
      # permissions, so the resource is *; the principal condition limits it to this env's state machine roles. Only this boundary holds it.
      {
        Sid       = "ExceptionE10"
        Effect    = "Allow"
        Action    = local.exception_actions.e10_sfn_logging
        Resource  = "*"
        Condition = { ArnLike = { "aws:PrincipalArn" = local.sfn_role_pattern[e] } }
      },
    ],
    local.region_deny,
  ) }
  boundary_kinds = {
    base = local.boundary_base
    ai   = local.boundary_ai
    sfn  = local.boundary_sfn
  }
  boundary_suffix = { base = "boundary", ai = "boundary-ai", sfn = "boundary-sfn" }
  boundary_policies = merge([
    for k, docs in local.boundary_kinds : {
      for e in local.env_list : "graveyard-${e}-${local.boundary_suffix[k]}" => jsonencode({ Version = "2012-10-17", Statement = docs[e] })
    }
  ]...)
}
