output "topic_arn" {
  description = "ARN of the alerts topic. Subscribe to it by hand."
  value       = aws_sns_topic.alerts.arn
}
output "dashboard_name" {
  description = "Name of the overview dashboard (graveyard-<env>-overview)."
  value       = aws_cloudwatch_dashboard.overview.dashboard_name
}
output "dashboard_body" {
  description = "The dashboard body the module renders, as a plan-time value (the same expression the resource uses), so it can be rendered and validated offline (the PutDashboard failure of 2 Dec 2026)."
  value       = jsonencode({ widgets = local.dashboard_widgets })
}
output "alarm_names" {
  description = "Names of every alarm."
  value = concat(
    [for a in aws_cloudwatch_metric_alarm.lambda_errors : a.alarm_name],
    [for a in aws_cloudwatch_metric_alarm.lambda_throttles : a.alarm_name],
    [
      aws_cloudwatch_metric_alarm.scan_failed.alarm_name,
      aws_cloudwatch_metric_alarm.api_5xx.alarm_name,
      aws_cloudwatch_metric_alarm.dynamodb_throttles.alarm_name,
      aws_cloudwatch_metric_alarm.kill_switch.alarm_name,
      aws_cloudwatch_metric_alarm.bedrock_tokens.alarm_name,
    ],
  )
}
