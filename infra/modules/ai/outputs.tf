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
