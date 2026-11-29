# Access Analyzer (V9) reports SECURITY_WARNING STRING_LIKE_OPERATOR_WITH_ARN_CONDITION_KEYS when a String*Like operator is used
# with an ARN-typed condition key. Found on the ai boundary on 28 Nov 2026 before the bootstrap apply (weekend-rites T0). Offline;
# real policy JSON, for every managed policy and every role trust policy of this module.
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

run "no_string_like_operator_is_used_with_an_arn_condition_key" {
  command = plan

  # The operator may carry the ForAnyValue: or ForAllValues: prefix and the IfExists suffix.
  assert {
    condition = alltrue(flatten([
      for k, p in merge(
        { for k2, p2 in aws_iam_policy.ci : k2 => p2.policy },
        { "trust-plan" = aws_iam_role.plan.assume_role_policy },
        { for e, r in aws_iam_role.apply : "trust-apply-${e}" => r.assume_role_policy },
        ) : [
        for s in jsondecode(p).Statement : [
          for op, kv in try(s.Condition, {}) : [
            for key, v in kv : !(can(regex("^(ForAnyValue:|ForAllValues:)?String(Not)?Like(IfExists)?$", op)) && can(regex("(Arn|ARN)$", key)))
          ]
        ]
      ]
    ]))
    error_message = "A String*Like operator is used with a condition key ending in Arn or ARN. Use ArnLike or ArnNotLike."
  }

  # StringEquals and StringNotEquals with a wildcard on an ARN key would be a pattern in an exact-match operator.
  assert {
    condition = alltrue(flatten([
      for k, p in merge(
        { for k2, p2 in aws_iam_policy.ci : k2 => p2.policy },
        { "trust-plan" = aws_iam_role.plan.assume_role_policy },
        { for e, r in aws_iam_role.apply : "trust-apply-${e}" => r.assume_role_policy },
        ) : [
        for s in jsondecode(p).Statement : [
          for op, kv in try(s.Condition, {}) : [
            for key, v in kv : !(can(regex("^(ForAnyValue:|ForAllValues:)?String(Not)?Equals(IfExists)?$", op)) && can(regex("(Arn|ARN)$", key)) && anytrue([for x in flatten([v]) : can(regex("[*?]", x))]))
          ]
        ]
      ]
    ]))
    error_message = "A String*Equals operator holds a wildcard for a condition key ending in Arn or ARN. Use ArnLike or ArnNotLike."
  }

  # The ai boundary's exemption uses the ARN operator with the same pattern.
  assert {
    condition = alltrue([
      for e in ["dev", "prod"] :
      [for s in jsondecode(aws_iam_policy.ci["graveyard-${e}-boundary-ai"].policy).Statement : s if s.Sid == "DenyInvokeOutside"][0].Condition.ArnNotLike == { "bedrock:InferenceProfileArn" = "arn:aws:bedrock:eu-west-2:123456789012:inference-profile/eu.anthropic.claude-*" }
    ])
    error_message = "DenyInvokeOutside must use ArnNotLike on bedrock:InferenceProfileArn."
  }
}

# The rule itself: the same expression, fed a policy that breaks it, finds the break.
run "bad_sample_string_not_like_on_an_arn_key_is_found" {
  command = plan

  assert {
    condition = length(aws_iam_policy.ci) > 0 && length(flatten([
      for k, p in {
        bad          = jsonencode({ Version = "2012-10-17", Statement = [{ Sid = "Bad", Effect = "Deny", Action = ["bedrock:InvokeModel"], Resource = "*", Condition = { StringNotLike = { "bedrock:InferenceProfileArn" = "arn:aws:bedrock:*:*:inference-profile/x*" } } }] })
        bad_prefixed = jsonencode({ Version = "2012-10-17", Statement = [{ Sid = "Bad", Effect = "Allow", Action = ["route53:ChangeResourceRecordSets"], Resource = "*", Condition = { "ForAnyValue:StringLike" = { "aws:PrincipalArn" = "arn:aws:iam::*:role/x" } } }] })
        good         = jsonencode({ Version = "2012-10-17", Statement = [{ Sid = "Good", Effect = "Allow", Action = ["s3:ListBucket"], Resource = "*", Condition = { StringLike = { "s3:prefix" = "envs/*" }, ArnLike = { "aws:PrincipalArn" = "arn:aws:iam::*:role/x" } } }] })
        } : [
        for s in jsondecode(p).Statement : [
          for op, kv in try(s.Condition, {}) : [
            for key, v in kv : k if can(regex("^(ForAnyValue:|ForAllValues:)?String(Not)?Like(IfExists)?$", op)) && can(regex("(Arn|ARN)$", key))
          ]
        ]
      ]
    ])) == 2
    error_message = "The rule must flag a String*Like operator on an ARN key, with or without a set prefix, and nothing else."
  }
}
