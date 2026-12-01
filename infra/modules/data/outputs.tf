output "kms_key_arn" {
  description = "ARN of the app CMK."
  value       = aws_kms_key.app.arn
}
output "table_name" {
  description = "Name of the DynamoDB single table."
  value       = aws_dynamodb_table.data.name
}
output "table_arn" {
  description = "ARN of the table."
  value       = aws_dynamodb_table.data.arn
}
output "table_index_arn" {
  description = "ARN of GSI1."
  value       = "${aws_dynamodb_table.data.arn}/index/gsi1"
}
output "bucket_name" {
  description = "Name of the artefacts bucket."
  value       = aws_s3_bucket.artefacts.id
}
output "bucket_arn" {
  description = "ARN of the artefacts bucket."
  value       = aws_s3_bucket.artefacts.arn
}
output "ssm_parameter_arn_pattern" {
  description = "ARN pattern of the env's SSM parameters, for read policies."
  value       = "arn:${var.partition}:ssm:${var.region}:${var.account_id}:parameter/graveyard/${var.env}/*"
}
output "flag_values" {
  description = "The feature flags and their value at creation (the env root tests read it)."
  value       = { for k in local.flag_names : k => lookup(var.flag_initial, k, "off") }
}
output "upload_cors_rule" {
  description = "The one CORS rule of the artefacts bucket, for the env root tests (T1.5)."
  value       = one(aws_s3_bucket_cors_configuration.artefacts.cors_rule)
}
output "p1_parameters" {
  description = "The weekend-p1 SSM values the env root tests check (T1.2): model IDs, the token caps and the SBOM size limit. Built from the variables (the parameter value attribute is sensitive in the provider)."
  value = {
    narrate_model   = var.bedrock_narrate_profile_id
    rites_model     = var.bedrock_rites_profile_id
    scan_token_cap  = tostring(var.bedrock_scan_token_cap)
    daily_token_cap = tostring(var.bedrock_daily_token_cap)
    max_sbom_bytes  = tostring(var.limits.max_sbom_bytes)
  }
}
