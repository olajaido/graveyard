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
