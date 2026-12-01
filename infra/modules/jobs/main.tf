# EventBridge Scheduler resources (weekend-p1 T1.4, design 4.3). One resource family: the schedule group of this env
# and the role its schedules run under. The schedules themselves (the canary in T2) live in the module that owns them.
locals {
  group_name = "${var.name_prefix}-jobs"
  role_name  = "${var.name_prefix}-sched"
  role_path  = "/graveyard-${var.env}/"
  assume_role = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "scheduler.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
  # The invoke grant exists only when a function is named (T1 creates the role with no schedule to run yet).
  invoke_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid      = "InvokeLiveAliases"
      Effect   = "Allow"
      Action   = ["lambda:InvokeFunction"]
      Resource = var.invoke_function_arns
    }]
  })
}
# The group name must start with graveyard-<env>- (V-IAM-3): the CI apply role's Scheduler statement allows
# schedule-group/graveyard-<env>-* only, and a schedule's ARN is schedule/<group>/<name>, so a schedule in the
# default group is denied. A test asserts the name.
resource "aws_scheduler_schedule_group" "jobs" {
  name = local.group_name
}
# The role the schedules of this group assume (iam-plan 5, the sched row). Base boundary: it invokes a Lambda and
# touches nothing else. Path and name match the workload pattern graveyard-<env>/graveyard-<env>-* (the KMS key
# policy and the boundary Sids are written against that pattern).
resource "aws_iam_role" "sched" {
  name                 = local.role_name
  path                 = local.role_path
  permissions_boundary = var.boundary_arn
  assume_role_policy   = local.assume_role
}
resource "aws_iam_role_policy" "invoke" {
  count  = length(var.invoke_function_arns) > 0 ? 1 : 0
  name   = local.role_name
  role   = aws_iam_role.sched.name
  policy = local.invoke_policy
}
