variable "name_prefix" {
  type        = string
  description = "graveyard-<env>. Every named resource starts with it (INF-NAME-1)."
  validation {
    condition     = can(regex("^graveyard-(dev|prod)$", var.name_prefix)) && var.name_prefix == "graveyard-${var.env}"
    error_message = "name_prefix must be graveyard-dev or graveyard-prod and match env."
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
variable "boundary_arn_ai" {
  type        = string
  description = "ARN of the graveyard-<env>-boundary-ai policy (amendment A8): the boundary of the narrate role, the one that calls Bedrock."
  validation {
    condition     = can(regex("^arn:[a-z-]+:iam::[0-9]{12}:policy/graveyard-ci/graveyard-(dev|prod)-boundary-ai$", var.boundary_arn_ai))
    error_message = "boundary_arn_ai must be a graveyard-<env>-boundary-ai policy ARN."
  }
}
variable "table_name" {
  type        = string
  description = "Name of the DynamoDB single table."
}
variable "table_arn" {
  type        = string
  description = "ARN of the table."
}
variable "kms_key_arn" {
  type        = string
  description = "ARN of the app CMK (DynamoDB decrypt)."
}
variable "ssm_parameter_arn_pattern" {
  type        = string
  description = "ARN pattern of the env's SSM parameters (limits, caps, flags)."
}
variable "bedrock_narrate_profile_id" {
  type        = string
  description = "The EU inference profile narrate calls through (WP1-NAR-2). Same value as the boundary's and the SSM parameter's."
  validation {
    condition     = can(regex("^eu\\.anthropic\\.claude-[A-Za-z0-9._:-]+$", var.bedrock_narrate_profile_id))
    error_message = "The profile ID must start with eu.anthropic.claude- (never global.) and contain no wildcard."
  }
}
variable "bedrock_foundation_model_regions" {
  type        = list(string)
  default     = ["eu-central-1", "eu-north-1", "eu-south-1", "eu-south-2", "eu-west-1", "eu-west-2", "eu-west-3"]
  description = "Regions of the haiku foundation-model ARNs the profile routes to. Same list as the ai boundary's (iam-plan 3.1)."
  validation {
    condition     = length(var.bedrock_foundation_model_regions) > 0 && alltrue([for r in var.bedrock_foundation_model_regions : can(regex("^eu-[a-z]+-[0-9]+$", r))])
    error_message = "Give at least one exact EU region such as eu-west-2, with no wildcard."
  }
}
variable "lambda_zip_path" {
  type        = string
  description = "Path of lambda.zip (scripts/build/build_lambda_zip.py)."
}
variable "lambda_zip_sha256" {
  type        = string
  description = "Hex SHA-256 of lambda.zip, from the CI build step (SB-CI-2)."
  validation {
    condition     = can(regex("^[0-9a-f]{64}$", var.lambda_zip_sha256))
    error_message = "lambda_zip_sha256 must be 64 lower-case hex characters."
  }
}
variable "log_retention_days" {
  type        = number
  default     = 30
  description = "Retention of the narrate function's log group."
}
variable "blocked_input_messaging" {
  type        = string
  default     = "This content was blocked by Graveyard's safety filter."
  description = "Fixed text returned when the guardrail blocks a prompt. Not configurable per environment on purpose: the message is part of the reviewed prompt-attack policy (WP1-NAR-4)."
  validation {
    condition     = length(var.blocked_input_messaging) >= 10 && length(var.blocked_input_messaging) <= 200
    error_message = "The blocked-input message must be 10 to 200 characters."
  }
}
variable "blocked_outputs_messaging" {
  type        = string
  default     = "This content was blocked by Graveyard's safety filter."
  description = "Fixed text returned when the guardrail blocks a model response."
  validation {
    condition     = length(var.blocked_outputs_messaging) >= 10 && length(var.blocked_outputs_messaging) <= 200
    error_message = "The blocked-outputs message must be 10 to 200 characters."
  }
}
