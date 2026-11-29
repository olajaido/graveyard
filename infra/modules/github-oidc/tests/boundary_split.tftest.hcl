# Amendment A6 (weekend-rites T0, iam-plan.md 3): the workload boundary is split in three per env, by role kind.
# Offline; real policy JSON. The sizes are pinned exactly, so any later change to a boundary is a reviewed change here.
# Before the split the boundaries were 6,066 (dev) and 6,084 (prod) characters, 78 and 60 under the limit.

mock_provider "aws" {}

variables {
  account_id        = "123456789012"
  partition         = "aws"
  repo_owner        = "olajaido"
  repo_name         = "graveyard"
  repo_owner_id     = "102736714"
  repo_id           = "1443508961"
  state_bucket_name = "graveyard-tfstate-abcd1234"
  state_kms_key_arn = "arn:aws:kms:eu-west-2:123456789012:key/00000000-0000-0000-0000-000000000000"
  route53_zone_id   = "Z0123456789ABCDEFGHIJ"
}

run "boundary_sizes_are_pinned_and_leave_at_least_1100_characters" {
  command = plan

  assert {
    condition = (
      length(aws_iam_policy.ci["graveyard-dev-boundary"].policy) == 2918 &&
      length(aws_iam_policy.ci["graveyard-dev-boundary-ai"].policy) == 4500 &&
      length(aws_iam_policy.ci["graveyard-dev-boundary-sfn"].policy) == 3004 &&
      length(aws_iam_policy.ci["graveyard-prod-boundary"].policy) == 2933 &&
      length(aws_iam_policy.ci["graveyard-prod-boundary-ai"].policy) == 4511 &&
      length(aws_iam_policy.ci["graveyard-prod-boundary-sfn"].policy) == 3019
    )
    error_message = "A boundary changed size. If the change is intended, update this pin and re-check the 6,144 limit and the margin of 1,100."
  }

  assert {
    condition     = alltrue([for k, p in { for k2, p2 in aws_iam_policy.ci : k2 => p2 if strcontains(k2, "-boundary") } : length(p.policy) <= 5000])
    error_message = "Every boundary must stay at most 5,000 characters (at least 1,144 spare)."
  }

  assert {
    condition     = alltrue([for k, p in aws_iam_policy.ci : length(p.policy) <= 6144])
    error_message = "Every managed policy must stay at most 6,144 characters."
  }
}

run "base_holds_no_bedrock_and_no_log_delivery" {
  command = plan

  assert {
    condition = alltrue([
      for k in ["graveyard-dev-boundary", "graveyard-prod-boundary"] : !anytrue(flatten([
        for s in jsondecode(aws_iam_policy.ci[k].policy).Statement : [for a in flatten([try(s.Action, [])]) : startswith(a, "bedrock:") || (startswith(a, "logs:") && !contains(["logs:CreateLogStream", "logs:PutLogEvents"], a))]
        if s.Effect == "Allow"
      ]))
    ])
    error_message = "The base boundary must not allow any bedrock: or log-delivery action."
  }

  assert {
    condition = alltrue([
      for k in ["graveyard-dev-boundary", "graveyard-prod-boundary"] : (
        length([for s in jsondecode(aws_iam_policy.ci[k].policy).Statement : s if s.Sid == "States"]) == 1 &&
        length([for s in jsondecode(aws_iam_policy.ci[k].policy).Statement : s if s.Sid == "LambdaInvoke"]) == 1 &&
        length([for s in jsondecode(aws_iam_policy.ci[k].policy).Statement : s if s.Sid == "SnsPublish"]) == 1 &&
        length([for s in jsondecode(aws_iam_policy.ci[k].policy).Statement : s if s.Sid == "SecretValues"]) == 1
      )
    ])
    error_message = "The base boundary keeps the states, lambda, sns and secret statements that the existing roles use."
  }
}

run "ai_holds_the_model_rights_and_nothing_that_starts_or_publishes" {
  command = plan

  assert {
    condition = alltrue([
      for k in ["graveyard-dev-boundary-ai", "graveyard-prod-boundary-ai"] : !anytrue(flatten([
        for s in jsondecode(aws_iam_policy.ci[k].policy).Statement : [for a in flatten([try(s.Action, [])]) : startswith(a, "states:") || startswith(a, "lambda:") || startswith(a, "sns:") || (startswith(a, "logs:") && !contains(["logs:CreateLogStream", "logs:PutLogEvents"], a))]
        if s.Effect == "Allow"
      ]))
    ])
    error_message = "The ai boundary must not allow states:, lambda:, sns: or logs: actions."
  }

  assert {
    condition = alltrue([
      for k in ["graveyard-dev-boundary-ai", "graveyard-prod-boundary-ai"] : (
        length([for s in jsondecode(aws_iam_policy.ci[k].policy).Statement : s if s.Sid == "ApplyGuardrail"]) == 1 &&
        length([for s in jsondecode(aws_iam_policy.ci[k].policy).Statement : s if s.Sid == "ExceptionE5Models"][0].Resource) == 14 &&
        length([for s in jsondecode(aws_iam_policy.ci[k].policy).Statement : s if s.Sid == "ExceptionE5Profiles"][0].Resource) == 2
      )
    ])
    error_message = "The ai boundary names ApplyGuardrail, exactly 14 model ARNs and exactly 2 profile ARNs."
  }

  assert {
    condition = alltrue([
      for k in ["graveyard-dev-boundary-ai", "graveyard-prod-boundary-ai"] :
      [for s in jsondecode(aws_iam_policy.ci[k].policy).Statement : s if s.Sid == "ApplyGuardrail"][0].Action == ["bedrock:ApplyGuardrail"]
    ])
    error_message = "The guardrail statement allows ApplyGuardrail only."
  }
}

run "sfn_holds_log_delivery_and_no_secrets_and_no_bedrock" {
  command = plan

  assert {
    condition = alltrue([
      for k in ["graveyard-dev-boundary-sfn", "graveyard-prod-boundary-sfn"] : !anytrue(flatten([
        for s in jsondecode(aws_iam_policy.ci[k].policy).Statement : [for a in flatten([try(s.Action, [])]) : startswith(a, "bedrock:") || startswith(a, "secretsmanager:") || startswith(a, "sns:")]
        if s.Effect == "Allow"
      ]))
    ])
    error_message = "The sfn boundary must not allow bedrock:, secretsmanager: or sns: actions."
  }
}

run "the_apply_iam_policy_stays_small_and_nothing_else_in_the_apply_roles_grew" {
  command = plan

  # apply-iam: 1,754 and 1,767 before; the boundary condition lists three ARNs now.
  assert {
    condition     = length(aws_iam_policy.ci["graveyard-dev-apply-iam"].policy) == 1905 && length(aws_iam_policy.ci["graveyard-prod-apply-iam"].policy) == 1920
    error_message = "apply-iam changed size unexpectedly (pinned: dev 1,905, prod 1,920)."
  }

  # apply-ops and plan-read-ops gain cloudwatch:ListDashboards (D-IAM-6); the other CI policies are unchanged from infra-edge.
  assert {
    condition = (
      length(aws_iam_policy.ci["graveyard-dev-apply-ops"].policy) == 3189 && length(aws_iam_policy.ci["graveyard-prod-apply-ops"].policy) == 3200 &&
      length(aws_iam_policy.ci["graveyard-plan-read-ops"].policy) == 2197 &&
      length(aws_iam_policy.ci["graveyard-dev-apply-edge"].policy) == 5720 && length(aws_iam_policy.ci["graveyard-prod-apply-edge"].policy) == 5739 &&
      length(aws_iam_policy.ci["graveyard-dev-apply-guard"].policy) == 3116 && length(aws_iam_policy.ci["graveyard-prod-apply-guard"].policy) == 3347 &&
      length(aws_iam_policy.ci["graveyard-plan-guard"].policy) == 2049
    )
    error_message = "A CI policy changed size that this change did not intend to touch."
  }

  assert {
    condition = alltrue([
      for k, p in aws_iam_policy.ci : contains(["graveyard-dev-apply-ops", "graveyard-prod-apply-ops", "graveyard-plan-read-ops"], k) ? contains(jsondecode(p.policy).Statement[length(jsondecode(p.policy).Statement) - 1].Action, "cloudwatch:ListDashboards") : true
    ])
    error_message = "cloudwatch:ListDashboards belongs to the ReadStar statement of the ops policies."
  }
}

run "each_role_keeps_at_most_ten_managed_policies" {
  command = plan

  assert {
    condition     = alltrue([for e in ["dev", "prod"] : length([for k, a in aws_iam_role_policy_attachment.apply : k if startswith(k, "${e}/")]) == 8])
    error_message = "Each apply role keeps 8 managed policies (limit 10): this change adds no policy file to a CI role."
  }
}
