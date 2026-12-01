# The Bedrock Guardrail for narrate (weekend-p1 T1.2, design 3.8, V-P1-1). One resource family here: the guardrail and
# its pinned version. Classic tier, PROMPT_ATTACK on the input only, no CMK and no cross-Region profile (decision D-IAM-4):
# the Classic tier keeps every call inside eu-west-2, so the ai boundary's region deny needs no second exemption.
#
# Verified 29 Nov 2026 (V-P1-1):
#   - Guardrails safeguard tiers are available in Europe (London): docs.aws.amazon.com/bedrock/latest/userguide/guardrails-tiers.md
#   - The PROMPT_ATTACK filter is a content-filter category on both tiers; Classic covers English (the narrate evidence is
#     English), Standard adds prompt-leakage detection and cross-Region inference: .../guardrails-prompt-attack.md, .../guardrails-tiers.md
#   - Provider 6.73.0 accepts content_policy_config.tier_config.tier_name = "CLASSIC" with a PROMPT_ATTACK filters_config
#     entry: terraform-provider-aws v6.73.0, website/docs/r/bedrock_guardrail.html.markdown.
locals {
  guardrail_name = "${var.name_prefix}-narrate"
  # The narrate evidence holds attacker-controlled strings (deprecation messages, advisory summaries) and the
  # narrative is shown publicly on certificates, so the model output is filtered too: the five harm categories
  # at output strength HIGH. PROMPT_ATTACK stays input-only (the API requires output strength NONE for it); the
  # output side is additionally covered by narrate's own deterministic validators (WP1-NAR-5).
  output_filters = ["HATE", "INSULTS", "SEXUAL", "VIOLENCE", "MISCONDUCT"]
}
resource "aws_bedrock_guardrail" "narrate" {
  name                      = local.guardrail_name
  description               = "Prompt-attack filter and output harm filters for the narrate evidence block (weekend-p1 WP1-NAR-4). Classic tier."
  blocked_input_messaging   = var.blocked_input_messaging
  blocked_outputs_messaging = var.blocked_outputs_messaging
  # No kms_key_arn and no cross_region_config (D-IAM-4): the AWS managed key, and every call stays in this region.
  content_policy_config {
    filters_config {
      type           = "PROMPT_ATTACK"
      input_strength = "HIGH"
      # The PROMPT_ATTACK filter is an input-side control: the API requires output strength NONE for it, and the
      # model output is checked by the five harm filters below plus the deterministic validators.
      output_strength = "NONE"
      input_action    = "BLOCK"
      input_enabled   = true
    }
    dynamic "filters_config" {
      for_each = toset(local.output_filters)
      content {
        type            = filters_config.value
        input_strength  = "NONE"
        output_strength = "HIGH"
        output_action   = "BLOCK"
        output_enabled  = true
      }
    }
    tier_config {
      tier_name = "CLASSIC"
    }
  }
  # Tags come from the provider's default_tags (terraform.md); they authorise the CI role's ManageGuardrails
  # statement, which requires ResourceTag Project=graveyard and ResourceTag Env=<env>.
}
# Version 1 is pinned by a resource so the Lambda receives a stable GUARDRAIL_VERSION (design 3.8); updates create a new
# version and move the pin by a reviewed change. skip_destroy keeps version 1 alive while a newer version is in use.
resource "aws_bedrock_guardrail_version" "narrate" {
  guardrail_arn = aws_bedrock_guardrail.narrate.guardrail_arn
  description   = "Prompt-attack filter, Classic tier, input HIGH (weekend-p1)."
  skip_destroy  = true
}
