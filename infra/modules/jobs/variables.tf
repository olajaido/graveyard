variable "name_prefix" {
  type        = string
  description = "graveyard-<env>. Every named resource starts with it (INF-NAME-1)."
  validation {
    condition     = can(regex("^graveyard-(dev|prod)$", var.name_prefix))
    error_message = "name_prefix must be graveyard-dev or prod."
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
  description = "AWS account ID, from the root's aws_caller_identity. Only used to build the invoke grant's ARNs."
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
variable "boundary_arn" {
  type        = string
  description = "The env's base workload boundary, made by the bootstrap root. The scheduler role invokes a Lambda and touches nothing else, so it never needs the ai or sfn boundary."
  validation {
    condition     = can(regex("^arn:aws:iam::[0-9]{12}:policy/graveyard-ci/graveyard-(dev|prod)-boundary$", var.boundary_arn))
    error_message = "The base boundary ARN of this env (amendment A8)."
  }
}
variable "invoke_function_arns" {
  type        = list(string)
  default     = []
  description = "Alias ARNs of the functions the schedules in this group may invoke (the canary in weekend-p1 T2, a weekly watch in weekend-p2). Empty in T1: the group and the role exist, no schedule does."
  validation {
    condition     = alltrue([for a in var.invoke_function_arns : can(regex("^arn:aws:lambda:eu-west-2:[0-9]{12}:function:graveyard-(dev|prod)-[a-z0-9-]+:live$", a))])
    error_message = "Invoke grants name the live alias of a graveyard-<env>- function in eu-west-2."
  }
}
