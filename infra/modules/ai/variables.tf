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
