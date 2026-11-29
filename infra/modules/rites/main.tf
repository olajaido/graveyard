# The rites function (spec weekend-rites): plans a rite and opens the draft pull request. One role, the base boundary (it calls no
# model), one secret (the rites app's), the table, the rites/ prefix of the artefacts bucket. No Bedrock action; no reader secret.
locals {
  function_name = "${var.name_prefix}-rites"
  statements = [
    { Sid = "Parameters", Effect = "Allow", Action = ["ssm:GetParameter", "ssm:GetParameters"], Resource = [var.ssm_parameter_arn_pattern] },
    { Sid = "RitesSecret", Effect = "Allow", Action = ["secretsmanager:GetSecretValue"], Resource = [var.rites_secret_arn] },
    { Sid = "Table", Effect = "Allow", Action = ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem"], Resource = [var.table_arn] },
    { Sid = "Plans", Effect = "Allow", Action = ["s3:GetObject", "s3:PutObject"], Resource = ["${var.bucket_arn}/rites/*"] },
    { Sid = "Key", Effect = "Allow", Action = ["kms:Decrypt", "kms:GenerateDataKey"], Resource = [var.kms_key_arn] },
  ]
}
module "fn" {
  source               = "../lambda-function"
  name                 = local.function_name
  env                  = var.env
  account_id           = var.account_id
  partition            = var.partition
  region               = var.region
  boundary_arn         = var.boundary_arn
  handler              = "workflow.rites.handler"
  filename             = var.lambda_zip_path
  zip_sha256           = var.lambda_zip_sha256
  memory_size          = var.memory_size
  timeout              = var.timeout
  reserved_concurrency = var.reserved_concurrency
  environment = {
    GRAVEYARD_ENV                = var.env
    TABLE_NAME                   = var.table_name
    BUCKET_NAME                  = var.bucket_name
    RITES_SECRET_ID              = var.rites_secret_name
    POWERTOOLS_SERVICE_NAME      = "graveyard"
    POWERTOOLS_METRICS_NAMESPACE = "Graveyard/${var.env}"
    LOG_LEVEL                    = "INFO"
  }
  statements         = local.statements
  log_retention_days = var.log_retention_days
}
