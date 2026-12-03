# Offline tests of the ai module: the guardrail of weekend-p1 T1.2 (WP1-NAR-4, design 3.8, D-IAM-4).

mock_provider "aws" {}

override_resource {
  target          = aws_bedrock_guardrail.narrate
  override_during = plan
  values = {
    guardrail_arn = "arn:aws:bedrock:eu-west-2:123456789012:guardrail/aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
    guardrail_id  = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
    version       = "DRAFT"
  }
}

variables {
  name_prefix = "graveyard-dev"
  env         = "dev"
  # The narrate function (T4.1). The zip fixture is the one the workflow module's tests use.
  account_id                 = "123456789012"
  partition                  = "aws"
  region                     = "eu-west-2"
  boundary_arn_ai            = "arn:aws:iam::123456789012:policy/graveyard-ci/graveyard-dev-boundary-ai"
  table_name                 = "graveyard-dev-data"
  table_arn                  = "arn:aws:dynamodb:eu-west-2:123456789012:table/graveyard-dev-data"
  kms_key_arn                = "arn:aws:kms:eu-west-2:123456789012:key/00000000-0000-0000-0000-000000000000"
  ssm_parameter_arn_pattern  = "arn:aws:ssm:eu-west-2:123456789012:parameter/graveyard/dev/*"
  bedrock_narrate_profile_id = "eu.anthropic.claude-haiku-5-5"
  lambda_zip_path            = "../workflow/tests/fixtures/lambda.zip"
  lambda_zip_sha256          = "9940df3df16c98c88fcc166e2fe9bd3fb6c2dc3c4e7b36254445ea3cae987a5d"
}

run "the_narrate_function_carries_the_ai_boundary_and_only_the_bedrock_grants" {
  command = plan

  assert {
    condition     = module.narrate_fn.function_name == "graveyard-dev-narrate" && output.narrate_function_name == "graveyard-dev-narrate"
    error_message = "The function is graveyard-<env>-narrate (INF-NAME-1)."
  }
  assert {
    # The alias ARN is only known after apply; the workflow module's test pins the
    # state machine to the live alias, and the env root passes this module's output.
    condition     = output.narrate_function_name == "graveyard-dev-narrate" && output.narrate_settings.handler == "workflow.narrate.handler"
    error_message = "The function name and handler come through; the live alias is the one the state machine invokes (terraform.md)."
  }
  assert {
    condition     = output.narrate_settings.reserved_concurrency == 3 && output.narrate_settings.timeout == 150 && output.narrate_settings.memory_size == 512
    error_message = "Reserved concurrency 3, timeout 150 s, 512 MB (T4.1)."
  }
  assert {
    condition     = output.narrate_settings.handler == "workflow.narrate.handler"
    error_message = "The narrate task handler."
  }
  assert {
    condition     = module.narrate_fn.role_boundary_arn == "arn:aws:iam::123456789012:policy/graveyard-ci/graveyard-dev-boundary-ai"
    error_message = "The narrate role carries the ai boundary (amendment A8): it is the one that calls Bedrock."
  }
  assert {
    condition = alltrue([
      for s in jsondecode(output.narrate_policy_json).Statement : !contains(["*"], s.Sid)
    ])
    error_message = "No unnamed statement."
  }
  assert {
    condition     = toset([for s in jsondecode(output.narrate_policy_json).Statement : s.Sid]) == toset(["Logs", "XRay", "Parameters", "Table", "Key", "BedrockProfile", "BedrockModels", "Guardrail"])
    error_message = "Exactly the iam-plan 5 statements: Logs, XRay (base), SSM, the table, the key, the two Bedrock model statements and the guardrail."
  }
  assert {
    condition = !anytrue([
      for s in jsondecode(output.narrate_policy_json).Statement : contains(s.Action, "bedrock:InvokeModelWithResponseStream") || contains(s.Action, "s3:*") || contains(s.Action, "secretsmanager:GetSecretValue")
    ])
    error_message = "No streaming action, no S3, no secret (iam-plan 5, D-IAM-2)."
  }
  assert {
    condition     = contains(flatten([for s in jsondecode(output.narrate_policy_json).Statement : s.Resource if s.Sid == "BedrockProfile"]), "arn:aws:bedrock:eu-west-2:123456789012:inference-profile/eu.anthropic.claude-haiku-5-5")
    error_message = "InvokeModel on the narrate profile only."
  }
  assert {
    condition     = length(one([for s in jsondecode(output.narrate_policy_json).Statement : s.Resource if s.Sid == "BedrockModels"])) == 7
    error_message = "The seven haiku foundation-model ARNs behind the profile, no more."
  }
  assert {
    condition     = contains(flatten([for s in jsondecode(output.narrate_policy_json).Statement : s.Resource if s.Sid == "Guardrail"]), "arn:aws:bedrock:eu-west-2:123456789012:guardrail/aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee")
    error_message = "ApplyGuardrail on this module's guardrail only."
  }
  assert {
    condition     = output.narrate_environment["TABLE_NAME"] == "graveyard-dev-data" && contains(keys(output.narrate_environment), "GUARDRAIL_ID") && contains(keys(output.narrate_environment), "GUARDRAIL_VERSION")
    error_message = "TABLE_NAME, GUARDRAIL_ID and GUARDRAIL_VERSION as names only (SB-CFG-3)."
  }
}

run "the_table_statement_grants_exactly_what_the_narrate_store_calls_use" {
  command = plan

  # The live Lambda failure of 3 Dec 2026: set_narrative reached the table through
  # batch_writer (dynamodb:BatchWriteItem), which the role was never granted
  # (IAM simulator: implicitDeny; 100/100 succeeded locally as admin, 0/100 in the
  # function). The store now writes its single node with put_item, and this pin keeps
  # the Table statement at exactly the four actions those calls issue: GetItem, Query,
  # UpdateItem, PutItem. The Python-side derivation lives in
  # backend/scan/tests/test_narrate_store.py.
  assert {
    condition     = toset(one([for s in jsondecode(output.narrate_policy_json).Statement : s.Action if s.Sid == "Table"])) == toset(["dynamodb:GetItem", "dynamodb:Query", "dynamodb:UpdateItem", "dynamodb:PutItem"])
    error_message = "Exactly GetItem, Query, UpdateItem and PutItem: the actions the narrate store issues, no BatchWriteItem, nothing more."
  }
  assert {
    condition     = !contains(one([for s in jsondecode(output.narrate_policy_json).Statement : s.Action if s.Sid == "Table"]), "dynamodb:BatchWriteItem")
    error_message = "The narrate role holds no BatchWriteItem (least privilege: set_narrative is one put_item)."
  }
  assert {
    condition     = toset(one([for s in jsondecode(output.narrate_policy_json).Statement : s.Resource if s.Sid == "Table"])) == toset(["arn:aws:dynamodb:eu-west-2:123456789012:table/graveyard-dev-data"])
    error_message = "The table ARN only, never an index or a wildcard."
  }
}

run "the_guardrail_is_classic_tier_prompt_attack_on_the_input_and_harm_filters_on_the_output" {
  command = plan

  assert {
    condition     = aws_bedrock_guardrail.narrate.name == "graveyard-dev-narrate"
    error_message = "The guardrail is named graveyard-<env>-narrate (INF-NAME-1, design 3.8)."
  }
  assert {
    condition     = one([for f in one(aws_bedrock_guardrail.narrate.content_policy_config).filters_config : f if f.type == "PROMPT_ATTACK"]).input_strength == "HIGH"
    error_message = "PROMPT_ATTACK input strength HIGH (WP1-NAR-4)."
  }
  assert {
    condition     = one([for f in one(aws_bedrock_guardrail.narrate.content_policy_config).filters_config : f if f.type == "PROMPT_ATTACK"]).output_strength == "NONE"
    error_message = "PROMPT_ATTACK output strength NONE, as the API requires for that filter (design 3.8)."
  }
  assert {
    condition     = one([for f in one(aws_bedrock_guardrail.narrate.content_policy_config).filters_config : f if f.type == "PROMPT_ATTACK"]).input_action == "BLOCK"
    error_message = "A detected prompt attack blocks the input (ApplyGuardrail, source INPUT)."
  }
  assert {
    condition     = one([for f in one(aws_bedrock_guardrail.narrate.content_policy_config).filters_config : f if f.type == "PROMPT_ATTACK"]).input_enabled
    error_message = "Guardrail evaluation on the input is enabled."
  }
  assert {
    condition     = toset([for f in one(aws_bedrock_guardrail.narrate.content_policy_config).filters_config : f.type]) == toset(["PROMPT_ATTACK", "HATE", "INSULTS", "SEXUAL", "VIOLENCE", "MISCONDUCT"])
    error_message = "PROMPT_ATTACK on the input and the five harm categories on the output, nothing else."
  }
  assert {
    condition     = alltrue([for f in one(aws_bedrock_guardrail.narrate.content_policy_config).filters_config : f.type == "PROMPT_ATTACK" ? true : (f.input_strength == "NONE" && f.output_strength == "HIGH" && f.output_action == "BLOCK" && f.output_enabled)])
    error_message = "Every harm filter: input NONE, output HIGH, BLOCK, output evaluation on (the narrative is public)."
  }
  assert {
    condition     = one(one(aws_bedrock_guardrail.narrate.content_policy_config).tier_config).tier_name == "CLASSIC"
    error_message = "Classic tier: no cross-Region inference, so the ai boundary's region deny needs no second exemption (D-IAM-4)."
  }
}

run "the_guardrail_has_no_cmk_no_cross_region_and_fixed_messaging" {
  command = plan

  assert {
    condition     = aws_bedrock_guardrail.narrate.kms_key_arn == null
    error_message = "No customer-managed key (D-IAM-4): a CMK would add KMS calls on the caller's behalf."
  }
  assert {
    condition     = length(aws_bedrock_guardrail.narrate.blocked_input_messaging) >= 10 && length(aws_bedrock_guardrail.narrate.blocked_outputs_messaging) >= 10
    error_message = "Both blocked messages are fixed text (a guardrail needs at least one policy and its messaging)."
  }
  assert {
    condition     = length(one(aws_bedrock_guardrail.narrate.content_policy_config).filters_config) == 6
    error_message = "Six content filters (one prompt attack, five harm categories). Only the content policy is configured: no topic, word or sensitive-information policy (each would add calls and cost)."
  }
}

run "the_version_resource_exists_and_the_outputs_name_the_guardrail" {
  command = plan

  assert {
    condition     = aws_bedrock_guardrail_version.narrate.guardrail_arn == "arn:aws:bedrock:eu-west-2:123456789012:guardrail/aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee" && aws_bedrock_guardrail_version.narrate.skip_destroy
    error_message = "The version resource pins the guardrail and keeps old versions alive."
  }
  assert {
    condition     = output.guardrail_id == "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee" && output.guardrail_arn == "arn:aws:bedrock:eu-west-2:123456789012:guardrail/aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
    error_message = "The module exports the guardrail's ID and ARN for the narrate role (GUARDRAIL_ID, ApplyGuardrail grant)."
  }
}

run "prod_gets_the_same_guardrail_with_the_prod_env_tag" {
  command = plan

  variables {
    name_prefix = "graveyard-prod"
    env         = "prod"
  }

  assert {
    condition     = aws_bedrock_guardrail.narrate.name == "graveyard-prod-narrate"
    error_message = "Prod creates the same guardrail; the narrate feature itself stays behind its flag (WP1-X-2)."
  }
}
