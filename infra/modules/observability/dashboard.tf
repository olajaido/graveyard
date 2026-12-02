# The overview dashboard of WP1-OBS-1 (weekend-p1 T1.3, D-P1-9). This first slice shows only metrics that exist today;
# T2.3 completes it with the AI, GitHub, rites, canary and cross-Region widgets. No aws_cloudwatch_query_definition
# anywhere: the type is not in the iam audit (WP1-OBS-7), so saved queries live in the log widget's Insights query.

locals {
  dashboard_name = "${var.name_prefix}-overview"
  source_names   = ["depsdev", "osv", "github", "npm", "pypi", "scorecard"]
  # The closed reason set of narrate.run (design 3.5): every fallback the dashboard can show.
  narrate_fallback_reasons = [
    "kill-switch",
    "disabled",
    "oversize",
    "cap",
    "blocked",
    "error",
    "throttled",
    "timeout",
    "access",
    "invalid",
    "length",
    "empty",
    "nonce",
    "delimiters",
    "url",
    "formatting",
    "command",
    "sentences",
    "number",
    "name",
  ]

  # The full widget list, built with small builders so the dashboard stays one screen of code.
  dashboard_widgets = concat(
    [
      # Scan executions and duration.
      local.w_scan_executions,
      local.w_scan_duration,
    ],
    [local.w_api_traffic, local.w_api_latency],
    [local.w_lambda_errors, local.w_lambda_throttles, local.w_lambda_duration],
    [local.w_dynamodb],
    [local.w_source_errors, local.w_autopsy_cache, local.w_kill_switch],
    [local.w_bedrock_tokens, local.w_narrate_fallback],
    [local.w_recent_errors]
  )

  w_scan_executions = {
    type   = "metric"
    x      = 0
    y      = 0
    width  = 12
    height = 6
    properties = {
      title  = "Scan executions"
      region = var.region
      period = 300
      stat   = "Sum"
      view   = "timeSeries"
      metrics = [
        # Every row is fully expanded: [namespace, metric, dimension-name, dimension-value, ...]. No "." or "..."
        # shorthand: CloudWatch's PutDashboard rejects the continuation forms this widget used on the first apply
        # (InvalidParameterInput, "Should NOT have more than 2 items"), so the dimension pair is written out in
        # each row instead.
        ["AWS/States", "ExecutionsStarted", "StateMachineArn", local.machine_arn],
        ["AWS/States", "ExecutionsSucceeded", "StateMachineArn", local.machine_arn],
        ["AWS/States", "ExecutionsFailed", "StateMachineArn", local.machine_arn],
      ]
    }
  }
  w_scan_duration = {
    type   = "metric"
    x      = 12
    y      = 0
    width  = 12
    height = 6
    properties = {
      title  = "Scan duration (seconds, average)"
      region = var.region
      period = 300
      stat   = "Average"
      view   = "timeSeries"
      metrics = [
        [local.namespace, "ScanDurationSeconds"],
      ]
    }
  }
  w_api_traffic = {
    type   = "metric"
    x      = 0
    y      = 6
    width  = 12
    height = 6
    properties = {
      title  = "API requests, 4xx, 5xx"
      region = var.region
      period = 300
      stat   = "Sum"
      view   = "timeSeries"
      metrics = [
        ["AWS/ApiGateway", "Count", "ApiId", var.api_id],
        ["AWS/ApiGateway", "4xx", "ApiId", var.api_id],
        ["AWS/ApiGateway", "5xx", "ApiId", var.api_id],
      ]
    }
  }
  w_api_latency = {
    type   = "metric"
    x      = 12
    y      = 6
    width  = 12
    height = 6
    properties = {
      title  = "API latency (ms, average)"
      region = var.region
      period = 300
      stat   = "Average"
      view   = "timeSeries"
      metrics = [
        ["AWS/ApiGateway", "Latency", "ApiId", var.api_id],
      ]
    }
  }
  w_lambda_errors = {
    type   = "metric"
    x      = 0
    y      = 12
    width  = 8
    height = 6
    properties = {
      title   = "Lambda errors per function"
      region  = var.region
      period  = 300
      stat    = "Sum"
      view    = "timeSeries"
      stacked = false
      metrics = [for f in var.function_names : ["AWS/Lambda", "Errors", "FunctionName", f]]
    }
  }
  w_lambda_throttles = {
    type   = "metric"
    x      = 8
    y      = 12
    width  = 8
    height = 6
    properties = {
      title   = "Lambda throttles per function"
      region  = var.region
      period  = 300
      stat    = "Sum"
      view    = "timeSeries"
      metrics = [for f in var.function_names : ["AWS/Lambda", "Throttles", "FunctionName", f]]
    }
  }
  w_lambda_duration = {
    type   = "metric"
    x      = 16
    y      = 12
    width  = 8
    height = 6
    properties = {
      title   = "Lambda duration per function (ms, average)"
      region  = var.region
      period  = 300
      stat    = "Average"
      view    = "timeSeries"
      metrics = [for f in var.function_names : ["AWS/Lambda", "Duration", "FunctionName", f]]
    }
  }
  w_dynamodb = {
    type   = "metric"
    x      = 0
    y      = 18
    width  = 8
    height = 6
    properties = {
      title  = "DynamoDB throttle events"
      region = var.region
      period = 300
      stat   = "Sum"
      view   = "timeSeries"
      metrics = [
        ["AWS/DynamoDB", "ReadThrottleEvents", "TableName", var.table_name],
        ["AWS/DynamoDB", "WriteThrottleEvents", "TableName", var.table_name],
      ]
    }
  }
  w_source_errors = {
    type   = "metric"
    x      = 8
    y      = 18
    width  = 8
    height = 6
    properties = {
      title   = "Source errors by source"
      region  = var.region
      period  = 300
      stat    = "Sum"
      view    = "timeSeries"
      metrics = [for s in local.source_names : [local.namespace, "SourceErrors", "source", s]]
    }
  }
  w_autopsy_cache = {
    type   = "metric"
    x      = 16
    y      = 18
    width  = 8
    height = 6
    properties = {
      title  = "Autopsy cache hit rate (percent, average)"
      region = var.region
      period = 300
      stat   = "Average"
      view   = "timeSeries"
      metrics = [
        [local.namespace, "AutopsyCacheHitRate"],
      ]
    }
  }
  w_kill_switch = {
    type   = "metric"
    x      = 0
    y      = 24
    width  = 8
    height = 6
    properties = {
      title  = "Kill-switch refusals"
      region = var.region
      period = 300
      stat   = "Sum"
      view   = "timeSeries"
      metrics = [
        [local.namespace, "KillSwitchRefusals"],
      ]
    }
  }
  # The narrate widgets (weekend-p1 T4): the tokens the scans spend against the daily cap, and
  # the fallback reasons. Every row is fully expanded (see the note in w_scan_executions).
  w_bedrock_tokens = {
    type   = "metric"
    x      = 0
    y      = 30
    width  = 12
    height = 6
    properties = {
      title  = "Bedrock tokens per day (sum)"
      region = var.region
      period = 86400
      stat   = "Sum"
      view   = "timeSeries"
      annotations = {
        horizontal = [
          { label = "daily cap", value = tostring(var.bedrock_daily_token_cap) },
          { label = "alarm at 70% of the cap", value = tostring(var.bedrock_daily_token_cap * 0.7) },
        ]
      }
      metrics = [
        [local.namespace, "BedrockTokens"],
      ]
    }
  }
  w_narrate_fallback = {
    type   = "metric"
    x      = 12
    y      = 30
    width  = 12
    height = 6
    properties = {
      title   = "Narrate fallbacks by reason"
      region  = var.region
      period  = 300
      stat    = "Sum"
      view    = "timeSeries"
      stacked = true
      metrics = [for reason in local.narrate_fallback_reasons : [local.namespace, "NarrateFallback", "reason", reason]]
    }
  }
  # The only non-metric widget: the recent errors of the api function, as a Logs Insights query inside the dashboard
  # (no aws_cloudwatch_query_definition, WP1-OBS-7).
  w_recent_errors = {
    type   = "log"
    x      = 8
    y      = 24
    width  = 16
    height = 6
    properties = {
      title   = "Recent api errors"
      region  = var.region
      view    = "table"
      stacked = false
      query   = "SOURCE('${local.api_log}') | fields @timestamp, level, message | filter level = \"ERROR\" | sort @timestamp desc | limit 20"
    }
  }
}

resource "aws_cloudwatch_dashboard" "overview" {
  dashboard_name = local.dashboard_name
  # jsonencode keeps the body a plan-time value; a test checks it parses, stays under 30,000 characters and uses only
  # allowed namespaces (the API limit is 40,960).
  dashboard_body = jsonencode({ widgets = local.dashboard_widgets })
}
