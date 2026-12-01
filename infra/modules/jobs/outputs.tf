output "schedule_group_name" {
  description = "Name of the schedule group; every schedule of this env must name it in group_name (V-IAM-3)."
  value       = aws_scheduler_schedule_group.jobs.name
}
output "schedule_group_arn" {
  description = "ARN of the schedule group."
  value       = aws_scheduler_schedule_group.jobs.arn
}
output "role_name" {
  description = "Name of the scheduler role (graveyard-<env>-sched)."
  value       = aws_iam_role.sched.name
}
output "role_arn" {
  description = "ARN of the scheduler role, the role a schedule passes with iam:PassRole to scheduler.amazonaws.com. Built from the parts (the plan-time ARN of a role is unknown offline)."
  value       = "arn:${var.partition}:iam::${var.account_id}:role${local.role_path}${local.role_name}"
}
output "invoke_grant_count" {
  description = "How many inline invoke policies the role carries (0 while no function alias is named)."
  value       = length(aws_iam_role_policy.invoke)
}
