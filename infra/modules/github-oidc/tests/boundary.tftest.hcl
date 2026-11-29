# Workload boundaries (INF-APPLY-7, INF-SHARED-1..4, INF-SHARED-6, INF-REG-2, decisions F5 and E1..E5; amendment A8: base, ai, sfn).
# Offline; real policy JSON.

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

run "there_are_three_boundaries_per_env_on_the_ci_path" {
  command = plan

  assert {
    condition = toset(keys({ for k2, p2 in aws_iam_policy.ci : k2 => p2 if strcontains(k2, "-boundary") })) == toset([
      "graveyard-dev-boundary", "graveyard-dev-boundary-ai", "graveyard-dev-boundary-sfn",
      "graveyard-prod-boundary", "graveyard-prod-boundary-ai", "graveyard-prod-boundary-sfn",
    ])
    error_message = "There must be exactly the base, ai and sfn boundary per env."
  }

  assert {
    condition     = alltrue([for k, p in { for k2, p2 in aws_iam_policy.ci : k2 => p2 if strcontains(k2, "-boundary") } : p.path == "/graveyard-ci/" && p.name == k && length(p.policy) <= 6144])
    error_message = "Boundaries sit on the CI path, are named by their key and stay under 6,144 characters."
  }

  assert {
    condition = output.boundary_arns == {
      dev = {
        base = "arn:aws:iam::123456789012:policy/graveyard-ci/graveyard-dev-boundary"
        ai   = "arn:aws:iam::123456789012:policy/graveyard-ci/graveyard-dev-boundary-ai"
        sfn  = "arn:aws:iam::123456789012:policy/graveyard-ci/graveyard-dev-boundary-sfn"
      }
      prod = {
        base = "arn:aws:iam::123456789012:policy/graveyard-ci/graveyard-prod-boundary"
        ai   = "arn:aws:iam::123456789012:policy/graveyard-ci/graveyard-prod-boundary-ai"
        sfn  = "arn:aws:iam::123456789012:policy/graveyard-ci/graveyard-prod-boundary-sfn"
      }
    }
    error_message = "The boundary ARNs must be built from names."
  }

  assert {
    condition = alltrue([
      for e in ["dev", "prod"] :
      [for s in jsondecode(aws_iam_policy.ci["graveyard-${e}-apply-iam"].policy).Statement : s if s.Sid == "CreateWorkloadRoles"][0].Condition.StringEquals["iam:PermissionsBoundary"] == [output.boundary_arns[e].base, output.boundary_arns[e].ai, output.boundary_arns[e].sfn]
    ])
    error_message = "The boundaries an apply role accepts must be exactly the three this module creates for its env."
  }
}

run "a_boundary_never_allows_iam_billing_or_cost_explorer_and_denies_them" {
  command = plan

  assert {
    condition = !anytrue(flatten([
      for k, p in { for k2, p2 in aws_iam_policy.ci : k2 => p2 if strcontains(k2, "-boundary") } : [
        for s in jsondecode(p.policy).Statement : [for a in flatten([try(s.Action, [])]) : contains(["iam", "budgets", "ce"], split(":", a)[0])]
        if s.Effect == "Allow"
      ]
    ]))
    error_message = "A boundary must not allow IAM, Budgets or Cost Explorer."
  }

  assert {
    condition = alltrue([
      for k, p in { for k2, p2 in aws_iam_policy.ci : k2 => p2 if strcontains(k2, "-boundary") } : (
        [for s in jsondecode(p.policy).Statement : s if s.Sid == "DenyIam"][0] == { Sid = "DenyIam", Effect = "Deny", Action = ["iam:*"], Resource = "*" } &&
        [for s in jsondecode(p.policy).Statement : s if s.Sid == "DenyCost"][0] == { Sid = "DenyCost", Effect = "Deny", Action = ["budgets:*", "ce:*"], Resource = "*" }
      )
    ])
    error_message = "Every boundary must deny iam:*, budgets:* and ce:*."
  }
}

run "the_region_denies_are_in_every_boundary_and_only_ai_exempts_invoke_model" {
  command = plan

  # base and sfn: the plain general deny.
  assert {
    condition = alltrue([
      for k in ["graveyard-dev-boundary", "graveyard-dev-boundary-sfn", "graveyard-prod-boundary", "graveyard-prod-boundary-sfn"] : (
        [for s in jsondecode(aws_iam_policy.ci[k].policy).Statement : s if s.Sid == "DenyOutsideRegion"][0] == {
          Sid       = "DenyOutsideRegion"
          Effect    = "Deny"
          NotAction = ["iam:*", "sts:*", "cloudfront:*", "wafv2:*", "acm:*", "budgets:*", "ce:*", "s3:ListAllMyBuckets", "s3:GetBucketLocation"]
          Resource  = "*"
          Condition = { StringNotEquals = { "aws:RequestedRegion" = "eu-west-2" } }
        }
      )
    ])
    error_message = "base and sfn carry the plain general region deny (no bedrock exemption: they hold no Bedrock allow)."
  }

  # ai: the same deny plus bedrock:InvokeModel in NotAction.
  assert {
    condition = alltrue([
      for k in ["graveyard-dev-boundary-ai", "graveyard-prod-boundary-ai"] : (
        [for s in jsondecode(aws_iam_policy.ci[k].policy).Statement : s if s.Sid == "DenyOutsideRegion"][0] == {
          Sid       = "DenyOutsideRegion"
          Effect    = "Deny"
          NotAction = ["iam:*", "sts:*", "cloudfront:*", "wafv2:*", "acm:*", "budgets:*", "ce:*", "s3:ListAllMyBuckets", "s3:GetBucketLocation", "bedrock:InvokeModel"]
          Resource  = "*"
          Condition = { StringNotEquals = { "aws:RequestedRegion" = "eu-west-2" } }
        }
      )
    ])
    error_message = "The ai boundary exempts exactly bedrock:InvokeModel from the general region deny (V20)."
  }

  assert {
    condition = alltrue([
      for k, p in { for k2, p2 in aws_iam_policy.ci : k2 => p2 if strcontains(k2, "-boundary") } : (
        [for s in jsondecode(p.policy).Statement : s if s.Sid == "DenyGlobalOutsideUsEast1"][0] == {
          Sid       = "DenyGlobalOutsideUsEast1"
          Effect    = "Deny"
          Action    = ["cloudfront:*", "wafv2:*", "acm:*"]
          Resource  = "*"
          Condition = { StringNotEquals = { "aws:RequestedRegion" = ["eu-west-2", "us-east-1"] } }
        }
      )
    ])
    error_message = "The global-services region deny must be in every boundary."
  }
}

# V20 and D-IAM-3: bedrock:InvokeModel outside eu-west-2 is denied unless the call came through an eu.anthropic.claude-* profile of
# this account. The negated operators are true when the key is absent, so a direct call is still denied. The Allow statements pin the
# two exact profile ARNs, so the pattern changes no effective access.
run "invoke_model_outside_the_region_is_denied_unless_it_came_through_an_approved_profile" {
  command = plan

  assert {
    condition = alltrue([
      for e in ["dev", "prod"] : (
        [for s in jsondecode(aws_iam_policy.ci["graveyard-${e}-boundary-ai"].policy).Statement : s if s.Sid == "DenyInvokeOutside"][0] == {
          Sid      = "DenyInvokeOutside"
          Effect   = "Deny"
          Action   = ["bedrock:InvokeModel"]
          Resource = "*"
          Condition = {
            StringNotEquals = { "aws:RequestedRegion" = "eu-west-2" }
            ArnNotLike      = { "bedrock:InferenceProfileArn" = "arn:aws:bedrock:eu-west-2:123456789012:inference-profile/eu.anthropic.claude-*" }
          }
        }
      )
    ])
    error_message = "The exemption must be bedrock:InvokeModel only, outside eu-west-2, unless the profile ARN matches the account's eu.anthropic.claude-* profiles."
  }

  # No other boundary holds the exemption, and the streaming call is in no boundary at all.
  assert {
    condition = alltrue([
      for k, p in { for k2, p2 in aws_iam_policy.ci : k2 => p2 if strcontains(k2, "-boundary") } : (
        (length([for s in jsondecode(p.policy).Statement : s if s.Sid == "DenyInvokeOutside"]) == 1) == endswith(k, "-boundary-ai") &&
        !strcontains(p.policy, "InvokeModelWithResponseStream")
      )
    ])
    error_message = "Only the ai boundary may carry the exemption, and no boundary may name the streaming action (D-IAM-2)."
  }

  # Exactly one action is added to the general deny's exemptions.
  assert {
    condition = alltrue([
      for e in ["dev", "prod"] : (
        setsubtract(
          toset([for s in jsondecode(aws_iam_policy.ci["graveyard-${e}-boundary-ai"].policy).Statement : s if s.Sid == "DenyOutsideRegion"][0].NotAction),
          toset(["iam:*", "sts:*", "cloudfront:*", "wafv2:*", "acm:*", "budgets:*", "ce:*", "s3:ListAllMyBuckets", "s3:GetBucketLocation"])
        ) == toset(["bedrock:InvokeModel"])
      )
    ])
    error_message = "Only bedrock:InvokeModel may be added to the general region deny's exemptions."
  }

  # The Allow side pins exact profiles: the pattern is a Deny exemption only.
  assert {
    condition = alltrue([
      for e in ["dev", "prod"] : (
        [for s in jsondecode(aws_iam_policy.ci["graveyard-${e}-boundary-ai"].policy).Statement : s if s.Sid == "ExceptionE5Profiles"][0].Resource == [
          "arn:aws:bedrock:eu-west-2:123456789012:inference-profile/eu.anthropic.claude-haiku-5-5",
          "arn:aws:bedrock:eu-west-2:123456789012:inference-profile/eu.anthropic.claude-sonnet-5-5",
        ]
      )
    ])
    error_message = "The Allow side must still name exactly the two profile ARNs."
  }
}

run "profiles_must_start_with_eu_anthropic_claude" {
  command = plan

  variables {
    bedrock_narrate_profile_id = "eu.example.narrate-1"
  }

  expect_failures = [var.bedrock_narrate_profile_id]
}

run "a_boundary_names_only_its_own_env" {
  command = plan

  assert {
    condition = !anytrue(flatten([
      for k in ["graveyard-dev-boundary", "graveyard-dev-boundary-ai", "graveyard-dev-boundary-sfn"] : [
        for s in jsondecode(aws_iam_policy.ci[k].policy).Statement : [for r in flatten([try(s.Resource, [])]) : strcontains(r, "prod")]
        if s.Effect == "Allow"
      ]
    ]))
    error_message = "A dev boundary must not allow anything named for prod."
  }

  assert {
    condition = !anytrue(flatten([
      for k in ["graveyard-prod-boundary", "graveyard-prod-boundary-ai", "graveyard-prod-boundary-sfn"] : [
        for s in jsondecode(aws_iam_policy.ci[k].policy).Statement : [for r in flatten([try(s.Resource, [])]) : strcontains(r, "dev")]
        if s.Effect == "Allow"
      ]
    ]))
    error_message = "A prod boundary must not allow anything named for dev."
  }

  assert {
    condition = alltrue([
      for k in ["graveyard-dev-boundary", "graveyard-dev-boundary-ai", "graveyard-dev-boundary-sfn"] : (
        [for s in jsondecode(aws_iam_policy.ci[k].policy).Statement : s if s.Sid == "DynamoDbItems"][0].Resource == ["arn:aws:dynamodb:eu-west-2:123456789012:table/graveyard-dev-*"] &&
        [for s in jsondecode(aws_iam_policy.ci[k].policy).Statement : s if s.Sid == "KmsUse"][0].Condition == { StringEquals = { "aws:ResourceTag/Env" = "dev", "aws:ResourceTag/Project" = "graveyard" } }
      )
    ])
    error_message = "Data access must be limited to the env's own names and tags."
  }

  assert {
    condition = (
      [for s in jsondecode(aws_iam_policy.ci["graveyard-prod-boundary"].policy).Statement : s if s.Sid == "SsmRead"][0].Resource == ["arn:aws:ssm:eu-west-2:123456789012:parameter/graveyard/prod/*", "arn:aws:ssm:eu-west-2:123456789012:parameter/graveyard/prod"] &&
      [for s in jsondecode(aws_iam_policy.ci["graveyard-dev-boundary"].policy).Statement : s if s.Sid == "SecretValues"][0].Resource == ["arn:aws:secretsmanager:eu-west-2:123456789012:secret:graveyard/dev/*"] &&
      [for s in jsondecode(aws_iam_policy.ci["graveyard-dev-boundary-ai"].policy).Statement : s if s.Sid == "SecretValues"][0].Resource == ["arn:aws:secretsmanager:eu-west-2:123456789012:secret:graveyard/dev/*"]
    )
    error_message = "Parameter and secret access must be limited to the env's own paths."
  }
}

run "the_x_ray_and_metric_exceptions_are_exactly_the_approved_ones" {
  command = plan

  assert {
    condition = alltrue([
      for k, p in { for k2, p2 in aws_iam_policy.ci : k2 => p2 if strcontains(k2, "-boundary") } : (
        [for s in jsondecode(p.policy).Statement : s if s.Sid == "ExceptionE1E2"][0] == { Sid = "ExceptionE1E2", Effect = "Allow", Action = ["xray:PutTraceSegments", "xray:PutTelemetryRecords"], Resource = "*" } &&
        [for s in jsondecode(p.policy).Statement : s if s.Sid == "ExceptionE3"][0] == {
          Sid       = "ExceptionE3"
          Effect    = "Allow"
          Action    = ["cloudwatch:PutMetricData"]
          Resource  = "*"
          Condition = { StringEquals = { "cloudwatch:namespace" = startswith(k, "graveyard-dev") ? "Graveyard/dev" : "Graveyard/prod" } }
        }
      )
    ])
    error_message = "E1 and E2 (merged) and E3 must be exactly the approved statements in every boundary."
  }

  assert {
    condition = toset(flatten([
      for k, p in { for k2, p2 in aws_iam_policy.ci : k2 => p2 if strcontains(k2, "-boundary") } : [
        for s in jsondecode(p.policy).Statement : "${k}/${s.Sid}"
        if s.Effect == "Allow" && contains(flatten([try(s.Resource, [])]), "*")
      ]
      ])) == toset([
      "graveyard-dev-boundary/ExceptionE1E2", "graveyard-dev-boundary/ExceptionE3",
      "graveyard-dev-boundary-ai/ExceptionE1E2", "graveyard-dev-boundary-ai/ExceptionE3",
      "graveyard-dev-boundary-sfn/ExceptionE1E2", "graveyard-dev-boundary-sfn/ExceptionE3", "graveyard-dev-boundary-sfn/ExceptionE10",
      "graveyard-prod-boundary/ExceptionE1E2", "graveyard-prod-boundary/ExceptionE3",
      "graveyard-prod-boundary-ai/ExceptionE1E2", "graveyard-prod-boundary-ai/ExceptionE3",
      "graveyard-prod-boundary-sfn/ExceptionE1E2", "graveyard-prod-boundary-sfn/ExceptionE3", "graveyard-prod-boundary-sfn/ExceptionE10",
    ])
    error_message = "Only E1E2, E3 and (in sfn) E10 may allow * as a resource in a boundary."
  }
}

run "bedrock_is_limited_to_the_exact_profiles_and_foundation_models" {
  command = plan

  assert {
    condition = alltrue([
      for e in ["dev", "prod"] : (
        [for s in jsondecode(aws_iam_policy.ci["graveyard-${e}-boundary-ai"].policy).Statement : s if s.Sid == "ExceptionE5Profiles"][0] == {
          Sid    = "ExceptionE5Profiles"
          Effect = "Allow"
          Action = ["bedrock:InvokeModel"]
          Resource = [
            "arn:aws:bedrock:eu-west-2:123456789012:inference-profile/eu.anthropic.claude-haiku-5-5",
            "arn:aws:bedrock:eu-west-2:123456789012:inference-profile/eu.anthropic.claude-sonnet-5-5",
          ]
        } &&
        [for s in jsondecode(aws_iam_policy.ci["graveyard-${e}-boundary-ai"].policy).Statement : s if s.Sid == "ExceptionE5Models"][0] == {
          Sid    = "ExceptionE5Models"
          Effect = "Allow"
          Action = ["bedrock:InvokeModel"]
          Resource = concat(
            ["arn:aws:bedrock:eu-central-1::foundation-model/anthropic.claude-haiku-5-5", "arn:aws:bedrock:eu-north-1::foundation-model/anthropic.claude-haiku-5-5", "arn:aws:bedrock:eu-south-1::foundation-model/anthropic.claude-haiku-5-5", "arn:aws:bedrock:eu-south-2::foundation-model/anthropic.claude-haiku-5-5", "arn:aws:bedrock:eu-west-1::foundation-model/anthropic.claude-haiku-5-5", "arn:aws:bedrock:eu-west-2::foundation-model/anthropic.claude-haiku-5-5", "arn:aws:bedrock:eu-west-3::foundation-model/anthropic.claude-haiku-5-5"],
            ["arn:aws:bedrock:eu-central-1::foundation-model/anthropic.claude-sonnet-5-5", "arn:aws:bedrock:eu-north-1::foundation-model/anthropic.claude-sonnet-5-5", "arn:aws:bedrock:eu-south-1::foundation-model/anthropic.claude-sonnet-5-5", "arn:aws:bedrock:eu-south-2::foundation-model/anthropic.claude-sonnet-5-5", "arn:aws:bedrock:eu-west-1::foundation-model/anthropic.claude-sonnet-5-5", "arn:aws:bedrock:eu-west-2::foundation-model/anthropic.claude-sonnet-5-5", "arn:aws:bedrock:eu-west-3::foundation-model/anthropic.claude-sonnet-5-5"],
          )
          Condition = {
            StringEquals = {
              "bedrock:InferenceProfileArn" = [
                "arn:aws:bedrock:eu-west-2:123456789012:inference-profile/eu.anthropic.claude-haiku-5-5",
                "arn:aws:bedrock:eu-west-2:123456789012:inference-profile/eu.anthropic.claude-sonnet-5-5",
              ]
            }
          }
        }
      )
    ])
    error_message = "E5 must name the exact PRD section 10.2 profiles and foundation models (INF-SHARED-6), InvokeModel only."
  }

  assert {
    condition = !anytrue(flatten([
      for k, p in { for k2, p2 in aws_iam_policy.ci : k2 => p2 if strcontains(k2, "-boundary") } : [
        for s in jsondecode(p.policy).Statement : [for r in flatten([try(s.Resource, [])]) : strcontains(r, "eu-*") || strcontains(r, "foundation-model/*") || strcontains(r, "inference-profile/*") || strcontains(r, "inference-profile/eu.*")]
        if startswith(s.Sid, "ExceptionE5")
      ]
    ]))
    error_message = "E5 must not use eu-* or any wildcard resource."
  }

  assert {
    condition = !anytrue(flatten([
      for k, p in { for k2, p2 in aws_iam_policy.ci : k2 => p2 if strcontains(k2, "-boundary") } : [for s in jsondecode(p.policy).Statement : [for r in flatten([try(s.Resource, [])]) : strcontains(r, "global.")]]
    ]))
    error_message = "A global. profile must never appear."
  }
}

run "bedrock_ids_and_regions_come_from_the_variables" {
  command = plan

  variables {
    bedrock_narrate_profile_id       = "eu.anthropic.claude-narrate-1"
    bedrock_rites_profile_id         = "eu.anthropic.claude-rites-2"
    bedrock_foundation_model_regions = ["eu-west-2", "eu-west-1"]
  }

  assert {
    condition     = [for s in jsondecode(aws_iam_policy.ci["graveyard-dev-boundary-ai"].policy).Statement : s if s.Sid == "ExceptionE5Profiles"][0].Resource == ["arn:aws:bedrock:eu-west-2:123456789012:inference-profile/eu.anthropic.claude-narrate-1", "arn:aws:bedrock:eu-west-2:123456789012:inference-profile/eu.anthropic.claude-rites-2"]
    error_message = "The profile ARNs must follow the variables."
  }

  assert {
    condition     = [for s in jsondecode(aws_iam_policy.ci["graveyard-dev-boundary-ai"].policy).Statement : s if s.Sid == "ExceptionE5Models"][0].Resource == ["arn:aws:bedrock:eu-west-2::foundation-model/anthropic.claude-narrate-1", "arn:aws:bedrock:eu-west-1::foundation-model/anthropic.claude-narrate-1", "arn:aws:bedrock:eu-west-2::foundation-model/anthropic.claude-rites-2", "arn:aws:bedrock:eu-west-1::foundation-model/anthropic.claude-rites-2"]
    error_message = "The foundation-model ARNs must follow the variables and cover each configured region, narrate then rites, in order."
  }
}

run "a_global_profile_is_rejected" {
  command = plan

  variables {
    bedrock_narrate_profile_id = "global.anthropic.claude-haiku-5-5"
  }

  expect_failures = [var.bedrock_narrate_profile_id]
}

run "a_wildcard_profile_is_rejected" {
  command = plan

  variables {
    bedrock_rites_profile_id = "eu.anthropic.*"
  }

  expect_failures = [var.bedrock_rites_profile_id]
}

run "a_wildcard_or_non_eu_region_is_rejected" {
  command = plan

  variables {
    bedrock_foundation_model_regions = ["eu-*"]
  }

  expect_failures = [var.bedrock_foundation_model_regions]
}

run "a_us_region_is_rejected" {
  command = plan

  variables {
    bedrock_foundation_model_regions = ["us-east-1"]
  }

  expect_failures = [var.bedrock_foundation_model_regions]
}

run "log_delivery_exception_and_the_states_statement_are_exactly_the_approved_ones" {
  command = plan

  assert {
    condition = alltrue([
      for k in ["graveyard-dev-boundary", "graveyard-dev-boundary-sfn", "graveyard-prod-boundary", "graveyard-prod-boundary-sfn"] : (
        length([for s in jsondecode(aws_iam_policy.ci[k].policy).Statement : s if s.Sid == "ExceptionE7" || s.Sid == "StatesExpressExecutions"]) == 0 &&
        [for s in jsondecode(aws_iam_policy.ci[k].policy).Statement : s if s.Sid == "States"][0] == {
          Sid    = "States"
          Effect = "Allow"
          Action = ["states:StartExecution", "states:DescribeExecution", "states:StopExecution"]
          Resource = [
            "arn:aws:states:eu-west-2:123456789012:stateMachine:graveyard-${startswith(k, "graveyard-dev") ? "dev" : "prod"}-*",
            "arn:aws:states:eu-west-2:123456789012:execution:graveyard-${startswith(k, "graveyard-dev") ? "dev" : "prod"}-*",
            "arn:aws:states:eu-west-2:123456789012:express:graveyard-${startswith(k, "graveyard-dev") ? "dev" : "prod"}-*",
          ]
        }
      )
    ])
    error_message = "E7 is not in a boundary; the scan state machine, its executions and Express children are one States statement (base and sfn only)."
  }

  assert {
    condition = alltrue([
      for k, p in { for k2, p2 in aws_iam_policy.ci : k2 => p2 if strcontains(k2, "-boundary") } : !anytrue([
        for s in jsondecode(p.policy).Statement : anytrue([for a in flatten([try(s.Action, [])]) : startswith(a, "logs:") && endswith(a, "Delivery") || a == "logs:PutResourcePolicy"])
        if s.Effect == "Allow" && s.Sid != "ExceptionE10"
      ])
    ])
    error_message = "In a boundary, log-delivery actions and logs:PutResourcePolicy appear only in E10."
  }
}

run "the_apply_roles_carry_no_boundary_and_no_boundary_holds_the_apply_only_statements" {
  command = plan

  assert {
    condition     = alltrue([for e in ["dev", "prod"] : aws_iam_role.apply[e].permissions_boundary == null])
    error_message = "A workload boundary caps the roles Terraform creates; the apply roles are not capped by it."
  }

  assert {
    condition = alltrue([
      for k, p in { for k2, p2 in aws_iam_policy.ci : k2 => p2 if strcontains(k2, "-boundary") } : !anytrue([
        for s in jsondecode(p.policy).Statement :
        anytrue([for a in flatten([try(s.Action, [])]) : startswith(a, "apigateway:") || a == "states:ValidateStateMachineDefinition" || a == "kms:Encrypt" || startswith(a, "kms:ReEncrypt")]) if s.Effect == "Allow"
      ])
    ])
    error_message = "No workload role may be allowed to manage API Gateway, validate state machines or encrypt and re-encrypt with the app key."
  }

  assert {
    condition = alltrue([
      for k, p in { for k2, p2 in aws_iam_policy.ci : k2 => p2 if strcontains(k2, "-boundary") } :
      [for s in jsondecode(p.policy).Statement : s if s.Sid == "KmsUse"][0].Action == ["kms:Decrypt", "kms:GenerateDataKey", "kms:DescribeKey"]
    ])
    error_message = "Workload roles keep kms:Decrypt, GenerateDataKey and DescribeKey on tagged keys."
  }
}

run "exception_e10_lets_only_state_machine_roles_manage_log_deliveries" {
  command = plan

  assert {
    condition = alltrue([
      for e in ["dev", "prod"] : [for s in jsondecode(aws_iam_policy.ci["graveyard-${e}-boundary-sfn"].policy).Statement : s if s.Sid == "ExceptionE10"][0] == {
        Sid       = "ExceptionE10"
        Effect    = "Allow"
        Action    = ["logs:CreateLogDelivery", "logs:GetLogDelivery", "logs:UpdateLogDelivery", "logs:DeleteLogDelivery", "logs:ListLogDeliveries", "logs:PutResourcePolicy", "logs:DescribeResourcePolicies", "logs:DescribeLogGroups"]
        Resource  = "*"
        Condition = { ArnLike = { "aws:PrincipalArn" = "arn:aws:iam::123456789012:role/graveyard-${e}/graveyard-${e}-*-sfn" } }
      }
    ])
    error_message = "E10 is the eight actions on *, limited to roles named graveyard-<env>-*-sfn, and only the sfn boundary holds it."
  }

  assert {
    condition = alltrue([
      for k, p in { for k2, p2 in aws_iam_policy.ci : k2 => p2 if strcontains(k2, "-boundary") } :
      (length([for s in jsondecode(p.policy).Statement : s if s.Sid == "ExceptionE10"]) == 1) == endswith(k, "-boundary-sfn")
    ])
    error_message = "E10 must be in the sfn boundary and in no other."
  }
}
