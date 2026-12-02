# The narrate function (weekend-p1 T4.1, WP1-NAR-1): the one role that calls Bedrock, so it
# carries the graveyard-<env>-boundary-ai boundary (iam-plan 5): InvokeModel only on the narrate
# profile and the haiku foundation models behind it (never a streaming action), ApplyGuardrail on
# the guardrail of this module, the table, SSM limits and the app key for DynamoDB. No S3, no secret.
locals {
  narrate_function_name = "${var.name_prefix}-narrate"
  # Exact ARNs (INF-SHARED-6): the inference profile in eu-west-2 and the haiku foundation model,
  # in each configured region, that the profile routes to. The model ID is the profile ID without eu.
  narrate_profile_arn = "arn:${var.partition}:bedrock:${var.region}:${var.account_id}:inference-profile/${var.bedrock_narrate_profile_id}"
  narrate_model_arns = [
    for region in var.bedrock_foundation_model_regions :
    "arn:${var.partition}:bedrock:${region}::foundation-model/${trimprefix(var.bedrock_narrate_profile_id, "eu.")}"
  ]
  narrate_statements = [
    { Sid = "Parameters", Effect = "Allow", Action = ["ssm:GetParameter", "ssm:GetParameters"], Resource = [var.ssm_parameter_arn_pattern] },
    { Sid = "Table", Effect = "Allow", Action = ["dynamodb:GetItem", "dynamodb:Query", "dynamodb:UpdateItem", "dynamodb:PutItem"], Resource = [var.table_arn] },
    { Sid = "Key", Effect = "Allow", Action = ["kms:Decrypt"], Resource = [var.kms_key_arn] },
    # InvokeModel on the profile, and on the haiku models behind it only when the call came through
    # the profile (iam-plan 5; the ai boundary pins the same ARNs).
    { Sid = "BedrockProfile", Effect = "Allow", Action = ["bedrock:InvokeModel"], Resource = [local.narrate_profile_arn] },
    {
      Sid       = "BedrockModels"
      Effect    = "Allow"
      Action    = ["bedrock:InvokeModel"]
      Resource  = local.narrate_model_arns
      Condition = { StringEquals = { "bedrock:InferenceProfileArn" = [local.narrate_profile_arn] } }
    },
    { Sid = "Guardrail", Effect = "Allow", Action = ["bedrock:ApplyGuardrail"], Resource = [aws_bedrock_guardrail.narrate.guardrail_arn] },
  ]
}
module "narrate_fn" {
  source = "../lambda-function"

  name                 = local.narrate_function_name
  env                  = var.env
  account_id           = var.account_id
  partition            = var.partition
  region               = var.region
  boundary_arn         = var.boundary_arn_ai
  handler              = "workflow.narrate.handler"
  filename             = var.lambda_zip_path
  zip_sha256           = var.lambda_zip_sha256
  memory_size          = 512
  timeout              = 150
  reserved_concurrency = 3
  environment = {
    GRAVEYARD_ENV                = var.env
    TABLE_NAME                   = var.table_name
    GUARDRAIL_ID                 = aws_bedrock_guardrail.narrate.guardrail_id
    GUARDRAIL_VERSION            = aws_bedrock_guardrail_version.narrate.version
    POWERTOOLS_SERVICE_NAME      = "graveyard"
    POWERTOOLS_METRICS_NAMESPACE = "Graveyard/${var.env}"
    LOG_LEVEL                    = "INFO"
  }
  statements         = local.narrate_statements
  log_retention_days = var.log_retention_days
}
