# Offline tests for the observability module (SB-OBS-1).
mock_provider "aws" {}
override_resource {
  target          = aws_sns_topic.alerts
  override_during = plan
  values          = { arn = "arn:aws:sns:eu-west-2:123456789012:graveyard-dev-alerts" }
}
variables {
  name_prefix             = "graveyard-dev"
  env                     = "dev"
  account_id              = "123456789012"
  function_names          = ["graveyard-dev-fetch", "graveyard-dev-api", "graveyard-dev-narrate"]
  api_function_name       = "graveyard-dev-api"
  state_machine_name      = "graveyard-dev-scan"
  api_id                  = "abc123"
  table_name              = "graveyard-dev-data"
  bedrock_daily_token_cap = 300000
}
run "every_alarm_notifies_the_topic_and_is_named_with_the_prefix" {
  command = plan
  assert {
    condition = alltrue(concat(
      [for a in aws_cloudwatch_metric_alarm.lambda_errors : one(a.alarm_actions) == "arn:aws:sns:eu-west-2:123456789012:graveyard-dev-alerts" && startswith(a.alarm_name, "graveyard-dev-")],
      [for a in aws_cloudwatch_metric_alarm.lambda_throttles : one(a.alarm_actions) == "arn:aws:sns:eu-west-2:123456789012:graveyard-dev-alerts" && startswith(a.alarm_name, "graveyard-dev-")],
      [for a in [aws_cloudwatch_metric_alarm.scan_failed, aws_cloudwatch_metric_alarm.api_5xx, aws_cloudwatch_metric_alarm.dynamodb_throttles, aws_cloudwatch_metric_alarm.kill_switch] : one(a.alarm_actions) == "arn:aws:sns:eu-west-2:123456789012:graveyard-dev-alerts" && startswith(a.alarm_name, "graveyard-dev-")],
    ))
    error_message = "Every alarm goes to the topic (PRD section 12.1) and starts with graveyard-<env>-."
  }
  assert {
    condition     = aws_sns_topic.alerts.name == "graveyard-dev-alerts"
    error_message = "graveyard-<env>-alerts."
  }
}
run "lambda_alarms_use_the_thresholds_of_the_requirement" {
  command = plan
  assert {
    condition     = aws_cloudwatch_metric_alarm.lambda_errors["graveyard-dev-fetch"].threshold == 5 && aws_cloudwatch_metric_alarm.lambda_errors["graveyard-dev-fetch"].period == 300 && aws_cloudwatch_metric_alarm.lambda_errors["graveyard-dev-fetch"].comparison_operator == "GreaterThanThreshold"
    error_message = "Errors greater than 5 in 5 minutes."
  }
  assert {
    condition     = aws_cloudwatch_metric_alarm.lambda_throttles["graveyard-dev-api"].threshold == 0 && aws_cloudwatch_metric_alarm.lambda_throttles["graveyard-dev-api"].metric_name == "Throttles"
    error_message = "Any throttle."
  }
  assert {
    condition     = toset(keys(aws_cloudwatch_metric_alarm.lambda_errors)) == toset(var.function_names) && toset(keys(aws_cloudwatch_metric_alarm.lambda_throttles)) == toset(var.function_names)
    error_message = "One errors alarm and one throttles alarm per function."
  }
}
run "the_state_machine_alarm_is_more_than_two_failures_in_fifteen_minutes" {
  command = plan
  assert {
    condition     = aws_cloudwatch_metric_alarm.scan_failed.metric_name == "ExecutionsFailed" && aws_cloudwatch_metric_alarm.scan_failed.threshold == 2 && aws_cloudwatch_metric_alarm.scan_failed.period == 900
    error_message = "ExecutionsFailed greater than 2 in 15 minutes."
  }
  assert {
    condition     = aws_cloudwatch_metric_alarm.scan_failed.dimensions["StateMachineArn"] == "arn:aws:states:eu-west-2:123456789012:stateMachine:graveyard-dev-scan"
    error_message = "The dimension is the state machine ARN."
  }
}
run "the_api_and_table_alarms_use_metric_math" {
  command = plan
  assert {
    condition     = aws_cloudwatch_metric_alarm.api_5xx.threshold == 2 && [for q in aws_cloudwatch_metric_alarm.api_5xx.metric_query : q.id if try(q.return_data, false) == true] == ["rate"]
    error_message = "A 5xx rate above 2 percent."
  }
  assert {
    condition     = aws_cloudwatch_metric_alarm.dynamodb_throttles.threshold == 0 && [for q in aws_cloudwatch_metric_alarm.dynamodb_throttles.metric_query : q.id if try(q.return_data, false) == true] == ["throttled"]
    error_message = "Any throttle on the table."
  }
}
run "the_kill_switch_has_a_metric_filter_on_the_api_log_group_and_an_alarm" {
  command = plan
  assert {
    condition     = aws_cloudwatch_log_metric_filter.kill_switch.log_group_name == "/aws/lambda/graveyard-dev-api" && aws_cloudwatch_log_metric_filter.kill_switch.pattern == "{ $.killSwitch = true }"
    error_message = "A filter on killSwitch = true in the api log group."
  }
  assert {
    condition     = one(aws_cloudwatch_log_metric_filter.kill_switch.metric_transformation).namespace == "Graveyard/dev"
    error_message = "The metric goes to Graveyard/<env>."
  }
  assert {
    condition     = aws_cloudwatch_metric_alarm.kill_switch.namespace == "Graveyard/dev" && aws_cloudwatch_metric_alarm.kill_switch.threshold == 1 && aws_cloudwatch_metric_alarm.kill_switch.comparison_operator == "GreaterThanOrEqualToThreshold"
    error_message = "At least one refusal in 5 minutes."
  }
}
run "a_prefix_of_another_project_is_rejected" {
  command = plan
  variables {
    name_prefix = "other-dev"
  }
  expect_failures = [var.name_prefix]
}

# The overview dashboard of weekend-p1 T1.3 (WP1-OBS-1, WP1-OBS-7): valid JSON, under the size limit, allowed
# namespaces only, and no query-definition resource.
run "the_dashboard_is_valid_json_under_the_size_limit_with_allowed_namespaces_only" {
  command = plan

  assert {
    condition     = aws_cloudwatch_dashboard.overview.dashboard_name == "graveyard-dev-overview"
    error_message = "The dashboard is graveyard-<env>-overview."
  }
  assert {
    condition     = try(jsondecode(aws_cloudwatch_dashboard.overview.dashboard_body), false) != false
    error_message = "The dashboard body must be valid JSON."
  }
  assert {
    condition     = length(aws_cloudwatch_dashboard.overview.dashboard_body) < 30000
    error_message = "The dashboard body stays under 30,000 characters (the API limit is 40,960)."
  }
  assert {
    condition = alltrue([
      for w in jsondecode(aws_cloudwatch_dashboard.overview.dashboard_body).widgets :
      w.type != "metric" ? true : alltrue([
        for m in try(w.properties.metrics, []) :
        contains(["AWS/States", "AWS/ApiGateway", "AWS/Lambda", "AWS/DynamoDB", "AWS/Bedrock", "AWS/CloudFront", "AWS/WAFV2", "Graveyard/dev"], m[0])
      ])
    ])
    error_message = "Every metric widget namespace is in the allow-list (AWS namespaces and Graveyard/<env> only)."
  }
  assert {
    # Every metrics row is fully expanded: no "." or "..." continuation shorthand (the first apply failed on them,
    # CloudWatch InvalidParameterInput "Should NOT have more than 2 items"), and the items after namespace and
    # metric name are name/value pairs, all strings, with an optional trailing options object.
    condition = alltrue(flatten([
      for w in jsondecode(aws_cloudwatch_dashboard.overview.dashboard_body).widgets : [
        for m in try(w.properties.metrics, []) : [
          m[0] != "." && m[0] != "..." && length(m) >= 2,
          (can(keys(element(m, length(m) - 1))) ? length(m) - 3 : length(m) - 2) % 2 == 0,
          alltrue([for item in slice(m, 2, length(m)) : can(keys(item)) ? true : item == tostring(item)]),
        ]
      ] if w.type == "metric"
    ]))
    error_message = "Every metrics row is fully expanded: a real namespace first (never \".\" or \"...\"), then even-length dimension name/value pairs of strings, with an optional trailing options object."
  }
  assert {
    condition     = !anytrue([for r in jsondecode(aws_cloudwatch_dashboard.overview.dashboard_body).widgets : r.type == "metric" && contains(flatten([for m in try(r.properties.metrics, []) : m]), "*")])
    error_message = "No wildcard in a metric row."
  }
  assert {
    condition     = length([for w in jsondecode(aws_cloudwatch_dashboard.overview.dashboard_body).widgets : w if w.type == "log"]) == 1
    error_message = "Exactly one log widget: the recent-errors query lives inside the dashboard, never in a query-definition resource."
  }
}

run "the_dashboard_covers_the_metrics_that_exist_today" {
  command = plan
  assert {
    condition = (
      alltrue([
        for title in ["Scan executions", "API requests, 4xx, 5xx", "Lambda errors per function", "DynamoDB throttle events", "Source errors by source", "Autopsy cache hit rate (percent, average)", "Kill-switch refusals"] :
        contains([for w in jsondecode(aws_cloudwatch_dashboard.overview.dashboard_body).widgets : try(w.properties.title, "")], title)
      ])
    )
    error_message = "The first slice of the dashboard shows executions, API, Lambda per function, DynamoDB, SourceErrors, the cache hit rate and the kill switch (T1.3)."
  }
  assert {
    condition     = alltrue([for f in var.function_names : contains(flatten([for w in jsondecode(aws_cloudwatch_dashboard.overview.dashboard_body).widgets : flatten(try(w.properties.metrics, []))]), f)])
    error_message = "Every function name appears in a Lambda widget row."
  }
  assert {
    condition     = !contains([for w in jsondecode(aws_cloudwatch_dashboard.overview.dashboard_body).widgets : try(w.properties.title, "")], "GitHub rate limit")
    error_message = "The GitHub, Bedrock, rites and canary widgets come in T2.3 with the metrics that need them."
  }
}

# The Bedrock token alarm and the narrate widgets of weekend-p1 T4 (WP1-NAR-9, WP1-OBS-2,
# WP1-OBS-5): the threshold is 70 percent of the same variable that writes the SSM parameter,
# and the dashboard shows the tokens and the fallback reasons in fully expanded rows.
run "the_bedrock_token_alarm_sits_at_70_percent_of_the_cap" {
  command = plan

  assert {
    condition     = aws_cloudwatch_metric_alarm.bedrock_tokens.metric_name == "BedrockTokens" && aws_cloudwatch_metric_alarm.bedrock_tokens.namespace == "Graveyard/dev"
    error_message = "The alarm watches the BedrockTokens custom metric of the narrate function."
  }
  assert {
    condition     = aws_cloudwatch_metric_alarm.bedrock_tokens.threshold == 210000 && aws_cloudwatch_metric_alarm.bedrock_tokens.period == 86400 && aws_cloudwatch_metric_alarm.bedrock_tokens.statistic == "Sum"
    error_message = "The daily sum above 70 percent of the 300,000 cap (WP1-OBS-2, PRD 12.1)."
  }
  assert {
    condition     = one(aws_cloudwatch_metric_alarm.bedrock_tokens.alarm_actions) == "arn:aws:sns:eu-west-2:123456789012:graveyard-dev-alerts" && aws_cloudwatch_metric_alarm.bedrock_tokens.treat_missing_data == "notBreaching"
    error_message = "Routed to the topic; no data yet is not breaching (WP1-OBS-6)."
  }
  assert {
    condition     = alltrue([for a in [aws_cloudwatch_metric_alarm.bedrock_tokens] : one(a.alarm_actions) != ""])
    error_message = "The new alarm notifies the alerts topic (PRD 12.1)."
  }
}

run "the_dashboard_shows_the_bedrock_tokens_and_the_narrate_fallbacks" {
  command = plan

  assert {
    condition     = contains([for w in jsondecode(aws_cloudwatch_dashboard.overview.dashboard_body).widgets : try(w.properties.title, "")], "Bedrock tokens per day (sum)")
    error_message = "The tokens widget exists (T4, WP1-NAR-9)."
  }
  assert {
    condition     = contains([for w in jsondecode(aws_cloudwatch_dashboard.overview.dashboard_body).widgets : try(w.properties.title, "")], "Narrate fallbacks by reason")
    error_message = "The fallback-reasons widget exists."
  }
  assert {
    condition     = one([for w in jsondecode(aws_cloudwatch_dashboard.overview.dashboard_body).widgets : w.properties if try(w.properties.title, "") == "Bedrock tokens per day (sum)"]).metrics == [["Graveyard/dev", "BedrockTokens"]]
    error_message = "The tokens row is fully expanded: namespace and metric name, no shorthand."
  }
  assert {
    condition     = alltrue([for m in one([for w in jsondecode(aws_cloudwatch_dashboard.overview.dashboard_body).widgets : w.properties if try(w.properties.title, "") == "Narrate fallbacks by reason"]).metrics : m[0] == "Graveyard/dev" && m[1] == "NarrateFallback" && m[2] == "reason" && length(m) == 4])
    error_message = "Every fallback row is fully expanded with its reason dimension pair."
  }
  assert {
    condition     = contains([for w in jsondecode(aws_cloudwatch_dashboard.overview.dashboard_body).widgets : try(w.properties.title, "")], "Recent api errors")
    error_message = "The log widget is unchanged."
  }
}
