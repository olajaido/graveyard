# Offline tests of the jobs module (weekend-p1 T1.4, V-IAM-3): the schedule group and the scheduler role.

mock_provider "aws" {}

override_resource {
  target          = aws_scheduler_schedule_group.jobs
  override_during = plan
  values          = { arn = "arn:aws:scheduler:eu-west-2:123456789012:schedule-group/graveyard-dev-jobs" }
}

variables {
  name_prefix  = "graveyard-dev"
  env          = "dev"
  account_id   = "123456789012"
  boundary_arn = "arn:aws:iam::123456789012:policy/graveyard-ci/graveyard-dev-boundary"
}

run "the_group_name_starts_with_the_env_prefix" {
  command = plan

  assert {
    condition     = aws_scheduler_schedule_group.jobs.name == "graveyard-dev-jobs" && startswith(aws_scheduler_schedule_group.jobs.name, "graveyard-dev-")
    error_message = "The schedule group is graveyard-<env>-jobs: the CI Scheduler statement allows graveyard-<env>-* only and the default group is denied (V-IAM-3)."
  }
  assert {
    condition     = output.schedule_group_arn == "arn:aws:scheduler:eu-west-2:123456789012:schedule-group/graveyard-dev-jobs"
    error_message = "The group ARN is exported for the schedule resources of T2."
  }
}

run "the_role_matches_the_workload_pattern_and_trusts_the_scheduler" {
  command = plan

  assert {
    condition     = aws_iam_role.sched.name == "graveyard-dev-sched" && aws_iam_role.sched.path == "/graveyard-dev/"
    error_message = "The scheduler role is graveyard-<env>-sched on the path /graveyard-<env>/, the workload pattern of the key policy and the boundary Sids."
  }
  assert {
    condition     = jsondecode(aws_iam_role.sched.assume_role_policy).Statement[0].Principal.Service == "scheduler.amazonaws.com"
    error_message = "The role is assumable by EventBridge Scheduler only."
  }
  assert {
    condition     = aws_iam_role.sched.permissions_boundary == "arn:aws:iam::123456789012:policy/graveyard-ci/graveyard-dev-boundary"
    error_message = "The scheduler role carries the base boundary: it invokes a Lambda and touches nothing else (amendment A8)."
  }
}

run "no_invoke_policy_without_a_function_and_one_exactly_when_a_function_is_named" {
  command = plan

  assert {
    condition     = length(aws_iam_role_policy.invoke) == 0
    error_message = "T1 creates no schedule, so the role carries no invoke grant while the list is empty."
  }
}

run "a_named_alias_gets_exactly_one_invoke_grant" {
  command = plan

  variables {
    invoke_function_arns = ["arn:aws:lambda:eu-west-2:123456789012:function:graveyard-dev-canary:live"]
  }

  assert {
    condition     = length(aws_iam_role_policy.invoke) == 1
    error_message = "One inline policy, however many aliases are named."
  }
  assert {
    condition     = jsondecode(one(aws_iam_role_policy.invoke).policy).Statement[0].Action == ["lambda:InvokeFunction"] && jsondecode(one(aws_iam_role_policy.invoke).policy).Statement[0].Resource == ["arn:aws:lambda:eu-west-2:123456789012:function:graveyard-dev-canary:live"]
    error_message = "The grant is lambda:InvokeFunction on the named live alias only, nothing else."
  }
}

run "a_rites_or_wildcard_alias_is_refused" {
  command = plan

  variables {
    invoke_function_arns = ["arn:aws:lambda:eu-west-2:123456789012:function:other-fn:live"]
  }

  expect_failures = [var.invoke_function_arns]
}

run "prod_gets_its_own_group_and_role" {
  command = plan

  variables {
    name_prefix  = "graveyard-prod"
    env          = "prod"
    boundary_arn = "arn:aws:iam::123456789012:policy/graveyard-ci/graveyard-prod-boundary"
  }

  override_resource {
    target          = aws_scheduler_schedule_group.jobs
    override_during = plan
    values          = { arn = "arn:aws:scheduler:eu-west-2:123456789012:schedule-group/graveyard-prod-jobs" }
  }

  assert {
    condition     = aws_scheduler_schedule_group.jobs.name == "graveyard-prod-jobs" && aws_iam_role.sched.name == "graveyard-prod-sched" && aws_iam_role.sched.path == "/graveyard-prod/"
    error_message = "Prod creates the same group and role under its own prefix; the canary schedule stays DISABLED until its flag (T2)."
  }
}
