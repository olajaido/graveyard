output "function_name" {
  description = "Name of the rites function."
  value       = module.fn.function_name
}
output "alias_arn" {
  description = "ARN of the live alias. The api function invokes it."
  value       = "arn:${var.partition}:lambda:${var.region}:${var.account_id}:function:${local.function_name}:live"
}
output "role_arn" {
  description = "ARN of the rites role."
  value       = module.fn.role_arn
}
output "role_boundary_arn" {
  description = "The permissions boundary of the rites role."
  value       = module.fn.role_boundary_arn
}
