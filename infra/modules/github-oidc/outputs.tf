output "oidc_provider_arn" {
  description = "ARN of the GitHub OIDC provider, built from account_id and partition. The provider is the shared account's existing one unless create_oidc_provider is true."
  value       = local.arn.oidc
}

output "plan_role_arn" {
  description = "ARN of the read-only plan role."
  value       = aws_iam_role.plan.arn
}

output "apply_role_arns" {
  description = "ARNs of the apply roles, by env."
  value       = { for e, r in aws_iam_role.apply : e => r.arn }
}

output "boundary_arns" {
  description = "ARNs of the three workload permissions boundaries (base, ai, sfn), by env. Every workload role of an env carries exactly one of its env's three, chosen by the role's kind (iam-plan.md 3.3)."
  value       = local.boundary_arns
}

output "plan_role_name" {
  description = "Name of the plan role. Known at plan time, unlike the ARN."
  value       = aws_iam_role.plan.name
}

output "apply_role_names" {
  description = "Names of the apply roles, by env."
  value       = { for e, r in aws_iam_role.apply : e => r.name }
}
