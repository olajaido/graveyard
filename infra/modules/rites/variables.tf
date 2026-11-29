variable "name_prefix" {
  type        = string
  description = "graveyard-<env>. Every named resource starts with it (INF-NAME-1)."
  validation {
    condition     = can(regex("^graveyard-(dev|prod)$", var.name_prefix))
    error_message = "name_prefix must be graveyard-dev or graveyard-prod."
  }
}
variable "env" {
  type        = string
  description = "dev or prod."
  validation {
    condition     = contains(["dev", "prod"], var.env)
    error_message = "env must be dev or prod."
  }
}
variable "account_id" {
  type        = string
  description = "AWS account ID, from the root's aws_caller_identity. Only used to build ARNs."
  validation {
    condition     = can(regex("^[0-9]{12}$", var.account_id))
    error_message = "Give a 12-digit account ID."
  }
}
variable "partition" {
  type        = string
  default     = "aws"
  description = "AWS partition, from the root's aws_partition."
}
variable "region" {
  type        = string
  default     = "eu-west-2"
  description = "AWS region. Only eu-west-2 is allowed."
  validation {
    condition     = var.region == "eu-west-2"
    error_message = "Graveyard runs in eu-west-2 only."
  }
}
variable "boundary_arn" {
  type        = string
  description = "ARN of the env's base boundary, graveyard-<env>-boundary. The rites function calls no model, so it carries the base boundary (least privilege). If a later task gives it a Bedrock call, it moves to graveyard-<env>-boundary-ai in the same change."
  validation {
    condition     = can(regex("^arn:[a-z-]+:iam::[0-9]{12}:policy/graveyard-ci/graveyard-(dev|prod)-boundary$", var.boundary_arn))
    error_message = "boundary_arn must be a graveyard-<env>-boundary policy ARN (the base boundary)."
  }
}
variable "table_name" {
  type        = string
  description = "Name of the DynamoDB single table."
}
variable "table_arn" {
  type        = string
  description = "ARN of the table (rite items, rate counters, scans and nodes)."
}
variable "bucket_name" {
  type        = string
  description = "Name of the artefacts bucket (the rites/ prefix holds the plans)."
}
variable "bucket_arn" {
  type        = string
  description = "ARN of the artefacts bucket."
}
variable "kms_key_arn" {
  type        = string
  description = "ARN of the app CMK."
}
variable "rites_secret_arn" {
  type        = string
  description = "ARN of the rites app secret. The only secret this role may read."
}
variable "rites_secret_name" {
  type        = string
  description = "Name of the rites app secret, graveyard/<env>/github/rites."
}
variable "ssm_parameter_arn_pattern" {
  type        = string
  description = "ARN pattern of the env's SSM parameters."
}
variable "lambda_zip_path" {
  type        = string
  description = "Path of lambda.zip (scripts/build/build_lambda_zip.py)."
}
variable "lambda_zip_sha256" {
  type        = string
  description = "Hex SHA-256 of lambda.zip, from the CI build step (SB-CI-2)."
}
variable "memory_size" {
  type        = number
  default     = 512
  description = "Memory of the rites function in MB."
}
variable "timeout" {
  type        = number
  default     = 25
  description = "Timeout of the rites function in seconds. The api function waits for it, so it stays under the 29 s of an API Gateway call."
}
variable "reserved_concurrency" {
  type        = number
  default     = 3
  description = "Reserved concurrency of the rites function."
}
variable "log_retention_days" {
  type        = number
  default     = 30
  description = "Retention of the function log group."
}
