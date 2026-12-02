output "guardrail_id" {
  description = "ID of the narrate guardrail (the GUARDRAIL_ID environment variable of the narrate function, T4.1)."
  value       = aws_bedrock_guardrail.narrate.guardrail_id
}
output "guardrail_name" {
  description = "Name of the narrate guardrail (graveyard-<env>-narrate)."
  value       = aws_bedrock_guardrail.narrate.name
}
output "guardrail_arn" {
  description = "ARN of the narrate guardrail, for the ApplyGuardrail grant of the narrate role (iam-plan 5)."
  value       = aws_bedrock_guardrail.narrate.guardrail_arn
}
output "guardrail_version" {
  description = "Pinned version of the narrate guardrail (GUARDRAIL_VERSION)."
  value       = aws_bedrock_guardrail_version.narrate.version
}
output "narrate_function_name" {
  description = "Name of the narrate function, graveyard-<env>-narrate (for the observability module's function list)."
  value       = module.narrate_fn.function_name
}
output "narrate_alias_arn" {
  description = "Live alias ARN of the narrate function, for the state machine's invoke grant (T4.1)."
  value       = module.narrate_fn.alias_arn
}
output "narrate_role_boundary_arn" {
  description = "Boundary of the narrate role: always the ai boundary (the one that calls Bedrock, amendment A8)."
  value       = module.narrate_fn.role_boundary_arn
}

output "narrate_policy_json" {
  description = "The narrate role's inline policy document (iam-plan 5), for tests and review."
  value       = module.narrate_fn.role_policy_json
}

output "narrate_environment" {
  description = "The narrate function's environment variables (names only, SB-CFG-3)."
  value       = module.narrate_fn.environment
}

output "narrate_settings" {
  description = "Memory, timeout, reserved concurrency and handler of the narrate function (T4.1)."
  value       = module.narrate_fn.settings
}
