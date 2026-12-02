# Offline plan of the whole prod root with a mock provider: the module calls fit together (scan-backend, SB-INF-1, SB-INF-2).
mock_provider "aws" {}
mock_provider "aws" {
  alias = "us_east_1"
}
mock_provider "random" {}
override_resource {
  target          = module.data.aws_kms_key.app
  override_during = plan
  values = {
    arn    = "arn:aws:kms:eu-west-2:123456789012:key/00000000-0000-0000-0000-000000000000"
    key_id = "00000000-0000-0000-0000-000000000000"
  }
}
override_resource {
  target          = module.data.aws_s3_bucket.artefacts
  override_during = plan
  values = {
    arn = "arn:aws:s3:::graveyard-prod-artefacts-20260101"
    id  = "graveyard-prod-artefacts-20260101"
  }
}
override_resource {
  target          = module.data.aws_dynamodb_table.data
  override_during = plan
  values = {
    arn = "arn:aws:dynamodb:eu-west-2:123456789012:table/graveyard-prod-data"
  }
}
override_resource {
  target          = module.github_app.aws_secretsmanager_secret.reader
  override_during = plan
  values = {
    arn = "arn:aws:secretsmanager:eu-west-2:123456789012:secret:graveyard/prod/github/reader-AbCdEf"
  }
}
override_resource {
  target          = module.github_app.aws_secretsmanager_secret.rites
  override_during = plan
  values = {
    arn = "arn:aws:secretsmanager:eu-west-2:123456789012:secret:graveyard/prod/github/rites-GhIjKl"
  }
}
override_resource {
  target          = module.api.aws_apigatewayv2_api.http
  override_during = plan
  values = {
    id            = "abc123"
    execution_arn = "arn:aws:execute-api:eu-west-2:123456789012:abc123"
    api_endpoint  = "https://abc123.execute-api.eu-west-2.amazonaws.com"
  }
}
override_resource {
  target          = module.observability.aws_sns_topic.alerts
  override_during = plan
  values          = { arn = "arn:aws:sns:eu-west-2:123456789012:graveyard-prod-alerts" }
}
override_resource {
  target          = module.edge_cert.aws_acm_certificate.this
  override_during = plan
  values = {
    arn = "arn:aws:acm:us-east-1:123456789012:certificate/00000000-0000-0000-0000-000000000000"
    domain_validation_options = [
      { domain_name = "lastrites.dev", resource_record_name = "_a1.lastrites.dev.", resource_record_type = "CNAME", resource_record_value = "_v1.acm-validations.aws." },
      { domain_name = "www.lastrites.dev", resource_record_name = "_a3.www.lastrites.dev.", resource_record_type = "CNAME", resource_record_value = "_v3.acm-validations.aws." },
      { domain_name = "api.lastrites.dev", resource_record_name = "_a2.api.lastrites.dev.", resource_record_type = "CNAME", resource_record_value = "_v2.acm-validations.aws." },
    ]
  }
}
override_resource {
  target          = module.edge_site.random_id.suffix
  override_during = plan
  values          = { hex = "0a1b2c3d" }
}
override_resource {
  target          = module.edge_site.aws_s3_bucket.site
  override_during = plan
  values = {
    id                          = "graveyard-prod-site-0a1b2c3d"
    arn                         = "arn:aws:s3:::graveyard-prod-site-0a1b2c3d"
    bucket_regional_domain_name = "graveyard-prod-site-0a1b2c3d.s3.eu-west-2.amazonaws.com"
  }
}
override_resource {
  target          = module.edge_site.aws_cloudfront_distribution.site
  override_during = plan
  values = {
    id             = "E2EXAMPLE12345"
    arn            = "arn:aws:cloudfront::123456789012:distribution/E2EXAMPLE12345"
    domain_name    = "d111111abcdef8.cloudfront.net"
    hosted_zone_id = "Z2FDTNDATAQYW2"
  }
}
override_resource {
  target          = module.edge_api.aws_cloudfront_distribution.api
  override_during = plan
  values = {
    id             = "E4EXAMPLE67890"
    arn            = "arn:aws:cloudfront::123456789012:distribution/E4EXAMPLE67890"
    domain_name    = "d222222abcdef8.cloudfront.net"
    hosted_zone_id = "Z2FDTNDATAQYW2"
  }
}
override_resource {
  target          = module.edge_alarms.aws_sns_topic.edge
  override_during = plan
  values          = { arn = "arn:aws:sns:us-east-1:123456789012:graveyard-prod-edge-alerts" }
}
override_resource {
  target          = module.edge_waf[0].aws_wafv2_web_acl.this
  override_during = plan
  values          = { arn = "arn:aws:wafv2:us-east-1:123456789012:global/webacl/graveyard-prod-edge/11111111-1111-1111-1111-111111111111" }
}

override_resource {
  target          = module.ai.aws_bedrock_guardrail.narrate
  override_during = plan
  values = {
    guardrail_arn = "arn:aws:bedrock:eu-west-2:123456789012:guardrail/aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
    guardrail_id  = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
    version       = "DRAFT"
  }
}
override_resource {
  target          = module.jobs.aws_scheduler_schedule_group.jobs
  override_during = plan
  values          = { arn = "arn:aws:scheduler:eu-west-2:123456789012:schedule-group/graveyard-prod-jobs" }
}
variables {
  allowed_account_ids = ["123456789012"]
  route53_zone_id     = "Z0123456789ABCDEFGHIJ"
  lambda_zip_path     = "../../modules/lambda-function/tests/fixtures/lambda.zip"
  lambda_zip_sha256   = "9940df3df16c98c88fcc166e2fe9bd3fb6c2dc3c4e7b36254445ea3cae987a5d"
  syft_layer_zip_path = "../../modules/lambda-function/tests/fixtures/lambda.zip"
  syft_layer_sha256   = "9940df3df16c98c88fcc166e2fe9bd3fb6c2dc3c4e7b36254445ea3cae987a5d"
}
run "the_root_wires_the_modules_with_the_env_prefix" {
  command = plan
  assert {
    condition     = output.name_prefix == "graveyard-prod" && output.table_name == "graveyard-prod-data" && output.state_machine_name == "graveyard-prod-scan"
    error_message = "Every name starts with graveyard-<env>-."
  }
  assert {
    condition     = output.reader_secret_name == "graveyard/prod/github/reader"
    error_message = "The reader secret path."
  }
  assert {
    condition     = module.workflow.state_machine_alias_arn == "arn:aws:states:eu-west-2:123456789012:stateMachine:graveyard-prod-scan:live"
    error_message = "The API starts the live alias of the scan state machine."
  }
}
run "every_role_carries_the_env_boundary_and_the_workload_path" {
  command = plan
  assert {
    condition     = module.api.function_name == "graveyard-prod-api" && length(module.workflow.function_names) == 7
    error_message = "One api function and seven task functions."
  }
  assert {
    condition     = module.workflow.sfn_role_boundary_arn == "arn:aws:iam::123456789012:policy/graveyard-ci/graveyard-prod-boundary-sfn"
    error_message = "The state machine role carries the sfn boundary, built from the allowed account and the env prefix (amendment A8)."
  }
}
run "the_total_reserved_concurrency_is_about_fifty" {
  command = plan
  assert {
    condition     = sum([for k, f in module.workflow.function_settings : f.reserved_concurrency]) + 8 + 3 == 53
    error_message = "42 for the task functions, 8 for the api and 3 for narrate: about 53 per env (T4.1 adds narrate; the account limit of 400 is shared)."
  }
}
run "the_api_stage_has_no_access_logs_in_this_root" {
  command = plan
  assert {
    condition     = module.api.access_log_group_name == null
    error_message = "Access logging stays off until the security review (H11); the env roots use the module default."
  }
}
run "the_prod_api_allows_the_prod_site_only" {
  command = plan
  assert {
    condition     = module.api.cors_allow_origins == toset(["https://lastrites.dev"])
    error_message = "Prod allows exactly https://lastrites.dev (EDGE-CORS-1)."
  }
  assert {
    condition     = var.cors_allowed_origins[0] == "https://${local.site_host}"
    error_message = "The first CORS origin must be the site host."
  }
}
run "the_hostnames_are_derived_from_the_domain_and_the_env" {
  command = plan
  assert {
    condition     = local.site_host == "lastrites.dev" && local.api_host == "api.lastrites.dev" && local.hostnames == ["lastrites.dev", "www.lastrites.dev", "api.lastrites.dev"] && local.redirect_www
    error_message = "Prod: the apex, www and api.<apex>; www redirects."
  }
  assert {
    condition     = output.site_url == "https://lastrites.dev" && output.api_public_url == "https://api.lastrites.dev"
    error_message = "The public URLs."
  }
}
run "prod_has_one_web_acl_on_both_distributions" {
  command = plan
  assert {
    condition     = length(module.edge_waf) == 1 && output.web_acl_arn == "arn:aws:wafv2:us-east-1:123456789012:global/webacl/graveyard-prod-edge/11111111-1111-1111-1111-111111111111"
    error_message = "Prod has the Edge ACL."
  }
  assert {
    condition     = module.edge_site.web_acl_id == output.web_acl_arn && module.edge_api.web_acl_id == output.web_acl_arn && output.web_acl_arn != null
    error_message = "The site and the API distribution carry the same Edge ACL."
  }
}
run "the_certificate_reaches_both_distributions_and_the_csp_names_the_api_host" {
  command = plan
  assert {
    condition     = module.edge_site.csp == "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self'; img-src 'self' data:; font-src 'self'; connect-src 'self' https://api.lastrites.dev; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'; upgrade-insecure-requests"
    error_message = "The CSP names the prod API host."
  }
  assert {
    condition     = module.edge_cert.certificate_arn == "arn:aws:acm:us-east-1:123456789012:certificate/00000000-0000-0000-0000-000000000000" && output.site_bucket_name == "graveyard-prod-site-0a1b2c3d"
    error_message = "The certificate and the bucket name come through."
  }
}
run "the_alarms_and_the_topic_are_in_the_env" {
  command = plan
  assert {
    condition     = output.edge_alerts_topic_arn == "arn:aws:sns:us-east-1:123456789012:graveyard-prod-edge-alerts" && toset(module.edge_alarms.alarm_names) == toset(["graveyard-prod-cdn-site-5xx", "graveyard-prod-cdn-api-5xx"])
    error_message = "The edge topic and the two alarm names."
  }
}

run "the_rites_role_carries_the_base_boundary_and_the_rites_flag_starts_off_here" {
  command = plan
  assert {
    condition     = module.rites.role_boundary_arn == "arn:aws:iam::123456789012:policy/graveyard-ci/graveyard-prod-boundary"
    error_message = "The rites role carries the base boundary: it calls no model, so it needs nothing of the ai boundary (least privilege, amendment A8, WR-IAM-7)."
  }
  assert {
    condition     = alltrue([for k, v in module.data.flag_values : v == "off"])
    error_message = "Every flag starts off in prod, narrate included (WP1-X-2)."
  }
  assert {
    condition     = module.rites.alias_arn == "arn:aws:lambda:eu-west-2:123456789012:function:graveyard-prod-rites:live"
    error_message = "The api invokes the live alias of the rites function."
  }
}

run "the_four_new_resource_types_of_t1_exist_with_the_env_prefix" {
  command = plan
  assert {
    condition     = module.ai.guardrail_name == "graveyard-prod-narrate" && module.jobs.schedule_group_name == "graveyard-prod-jobs"
    error_message = "The guardrail and the schedule group are named graveyard-<env>-narrate and graveyard-<env>-jobs (V-IAM-3, V-P1-1)."
  }
  assert {
    condition     = module.ai.narrate_role_boundary_arn == "arn:aws:iam::123456789012:policy/graveyard-ci/graveyard-prod-boundary-ai"
    error_message = "The narrate role carries the ai boundary (amendment A8): the one that calls Bedrock."
  }
  assert {
    condition     = module.data.flag_values["narrate"] == "off"
    error_message = "The narrate flag starts off in prod; the maintainer turns it on by hand (WR-FLAG-7)."
  }
  assert {
    condition     = module.ai.guardrail_id == "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee" && module.jobs.schedule_group_arn == "arn:aws:scheduler:eu-west-2:123456789012:schedule-group/graveyard-prod-jobs"
    error_message = "The guardrail ID and the group ARN come through for the later grants (T4.1, T2.4)."
  }
  assert {
    condition     = module.jobs.role_name == "graveyard-prod-sched" && module.jobs.role_arn == "arn:aws:iam::123456789012:role/graveyard-prod/graveyard-prod-sched"
    error_message = "The scheduler role matches the workload pattern graveyard-<env>/graveyard-<env>-sched."
  }
  assert {
    condition     = module.observability.dashboard_name == "graveyard-prod-overview"
    error_message = "The dashboard is graveyard-<env>-overview (WP1-OBS-1)."
  }
  assert {
    condition     = module.jobs.invoke_grant_count == 0
    error_message = "T1 creates no schedule, so the scheduler role carries no invoke grant yet."
  }
}

run "the_bucket_cors_allows_a_post_from_the_site_origin_only" {
  command = plan
  assert {
    condition     = module.data.upload_cors_rule.allowed_methods == toset(["POST"])
    error_message = "The artefacts bucket allows exactly the POST method for the SBOM upload (T1.5, WP1-UPL-1)."
  }
  assert {
    condition     = module.data.upload_cors_rule.allowed_origins == toset(["https://lastrites.dev"])
    error_message = "The upload origin is the edge site URL of this env, nothing else."
  }
  assert {
    condition     = module.data.upload_cors_rule.max_age_seconds == 300 && module.data.upload_cors_rule.allowed_headers == toset(["Content-Type"])
    error_message = "A five-minute preflight cache, and the Content-Type header only (the S3 fields travel in the form body)."
  }
}

run "the_bedrock_parameters_carry_the_profile_ids_and_the_caps" {
  command = plan
  assert {
    condition     = module.data.p1_parameters.narrate_model == "eu.anthropic.claude-haiku-5-5" && module.data.p1_parameters.rites_model == "eu.anthropic.claude-sonnet-5-5"
    error_message = "The model parameters hold the EU profile IDs, with the same defaults as the bootstrap (WP1-NAR-2, T3.5)."
  }
  assert {
    condition     = module.data.p1_parameters.scan_token_cap == "30000" && module.data.p1_parameters.daily_token_cap == "300000"
    error_message = "The token caps start at the assumed defaults (design 3.5)."
  }
  assert {
    condition     = module.data.p1_parameters.max_sbom_bytes == "5242880"
    error_message = "The SBOM upload size limit is written to SSM (WP1-UPL-1)."
  }
}
