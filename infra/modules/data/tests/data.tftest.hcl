# Offline tests for the data module (SB-DATA-1, SB-DATA-4, SB-DATA-5, SB-CFG-1).
mock_provider "aws" {}
override_resource {
  target          = aws_kms_key.app
  override_during = plan
  values = {
    arn    = "arn:aws:kms:eu-west-2:123456789012:key/00000000-0000-0000-0000-000000000000"
    key_id = "00000000-0000-0000-0000-000000000000"
  }
}
override_resource {
  target          = aws_s3_bucket.artefacts
  override_during = plan
  values = {
    arn = "arn:aws:s3:::graveyard-dev-artefacts-20260101"
    id  = "graveyard-dev-artefacts-20260101"
  }
}
override_resource {
  target          = aws_dynamodb_table.data
  override_during = plan
  values = {
    arn = "arn:aws:dynamodb:eu-west-2:123456789012:table/graveyard-dev-data"
  }
}
variables {
  name_prefix            = "graveyard-dev"
  env                    = "dev"
  account_id             = "123456789012"
  contact                = "ops@example.org"
  upload_allowed_origins = ["https://dev.lastrites.dev"]
}
run "the_table_is_a_single_on_demand_table_with_ttl_pitr_and_the_cmk" {
  command = plan
  assert {
    condition     = aws_dynamodb_table.data.name == "graveyard-dev-data" && aws_dynamodb_table.data.billing_mode == "PAY_PER_REQUEST"
    error_message = "On-demand table graveyard-<env>-data."
  }
  assert {
    condition     = aws_dynamodb_table.data.hash_key == "pk" && aws_dynamodb_table.data.range_key == "sk"
    error_message = "pk and sk."
  }
  assert {
    condition     = one([for t in aws_dynamodb_table.data.ttl : t.attribute_name]) == "ttl" && one([for t in aws_dynamodb_table.data.ttl : t.enabled])
    error_message = "TTL on the ttl attribute."
  }
  assert {
    condition     = one([for p in aws_dynamodb_table.data.point_in_time_recovery : p.enabled]) && aws_dynamodb_table.data.deletion_protection_enabled
    error_message = "PITR and deletion protection."
  }
  assert {
    condition     = one([for s in aws_dynamodb_table.data.server_side_encryption : s.enabled])
    error_message = "SSE with the CMK."
  }
  assert {
    condition     = [for g in aws_dynamodb_table.data.global_secondary_index : g.name] == ["gsi1"]
    error_message = "One GSI, gsi1 (SB-DATA-1)."
  }
}
run "the_key_rotates_has_an_alias_and_names_this_envs_roles_only" {
  command = plan
  assert {
    condition     = aws_kms_key.app.enable_key_rotation && aws_kms_alias.app.name == "alias/graveyard-dev-app"
    error_message = "Rotation on and the alias."
  }
  assert {
    condition     = [for s in jsondecode(aws_kms_key.app.policy).Statement : s.Sid] == ["AccountRoot", "WorkloadRolesOfThisEnv"]
    error_message = "The account root and the workload roles, nothing else."
  }
  assert {
    condition     = jsondecode(aws_kms_key.app.policy).Statement[1].Condition.ArnLike["aws:PrincipalArn"] == "arn:aws:iam::123456789012:role/graveyard-dev/graveyard-dev-*"
    error_message = "The workload statement must be limited to this env's role path and names."
  }
  assert {
    condition     = toset(jsondecode(aws_kms_key.app.policy).Statement[1].Action) == toset(["kms:Decrypt", "kms:GenerateDataKey", "kms:DescribeKey"])
    error_message = "Roles may only use the key, not manage it."
  }
}
run "the_bucket_is_private_versioned_kms_encrypted_and_tls_only" {
  command = plan
  assert {
    condition     = aws_s3_bucket.artefacts.bucket_prefix == "graveyard-dev-artefacts-"
    error_message = "The bucket name starts with graveyard-<env>-."
  }
  assert {
    condition = alltrue([
      aws_s3_bucket_public_access_block.artefacts.block_public_acls,
      aws_s3_bucket_public_access_block.artefacts.block_public_policy,
      aws_s3_bucket_public_access_block.artefacts.ignore_public_acls,
      aws_s3_bucket_public_access_block.artefacts.restrict_public_buckets,
    ])
    error_message = "All four Block Public Access settings."
  }
  assert {
    condition     = aws_s3_bucket_versioning.artefacts.versioning_configuration[0].status == "Enabled"
    error_message = "Versioning on."
  }
  assert {
    condition     = one(aws_s3_bucket_server_side_encryption_configuration.artefacts.rule).apply_server_side_encryption_by_default[0].sse_algorithm == "aws:kms" && one(aws_s3_bucket_server_side_encryption_configuration.artefacts.rule).bucket_key_enabled
    error_message = "SSE-KMS with the bucket key."
  }
  assert {
    condition     = one(aws_s3_bucket_ownership_controls.artefacts.rule).object_ownership == "BucketOwnerEnforced"
    error_message = "BucketOwnerEnforced."
  }
  assert {
    condition     = [for s in jsondecode(aws_s3_bucket_policy.artefacts.policy).Statement : s.Sid] == ["DenyInsecureTransport", "DenyPutWithOtherEncryption", "DenyPutWithNoEncryptionHeader"]
    error_message = "TLS-only and KMS-only writes."
  }
}
run "lifecycle_expires_scans_and_uploads_in_7_days_and_reports_in_30" {
  command = plan
  assert {
    condition     = { for r in aws_s3_bucket_lifecycle_configuration.artefacts.rule : r.id => one(r.expiration).days if length(r.expiration) > 0 } == { "scans-7-days" = 7, "uploads-7-days" = 7, "rites-30-days" = 30, "reports-30-days" = 30 }
    error_message = "scans/ and uploads/ 7 days, rites/ and reports/ 30 days (SB-DATA-4, weekend-rites)."
  }
  assert {
    condition     = [for r in aws_s3_bucket_lifecycle_configuration.artefacts.rule : one(r.noncurrent_version_expiration).noncurrent_days if length(r.noncurrent_version_expiration) > 0] == [1]
    error_message = "Noncurrent versions expire after 1 day."
  }
  assert {
    condition     = [for r in aws_s3_bucket_lifecycle_configuration.artefacts.rule : one(r.abort_incomplete_multipart_upload).days_after_initiation if length(r.abort_incomplete_multipart_upload) > 0] == [7]
    error_message = "Incomplete multipart uploads abort after 7 days."
  }
}
run "the_parameters_are_under_the_env_path_with_the_default_limits" {
  command = plan
  assert {
    condition = { for k, p in aws_ssm_parameter.config : p.name => p.value } == {
      "/graveyard/dev/limits/max-services"        = "50"
      "/graveyard/dev/limits/max-manifest-bytes"  = "10485760"
      "/graveyard/dev/limits/max-file-bytes"      = "5242880"
      "/graveyard/dev/limits/max-purls"           = "2000"
      "/graveyard/dev/limits/max-sbom-bytes"      = "5242880"
      "/graveyard/dev/sources/contact"            = "ops@example.org"
      "/graveyard/dev/rites/allowed-repos"        = "olajaido/haunted-house"
      "/graveyard/dev/rites/pr-per-hour"          = "10"
      "/graveyard/dev/rites/pr-per-repo-per-hour" = "3"
      "/graveyard/dev/bedrock/narrate-model"      = "eu.anthropic.claude-haiku-5-5"
      "/graveyard/dev/bedrock/rites-model"        = "eu.anthropic.claude-sonnet-5-5"
    }
    error_message = "The limits, the contact and the rites limits are SSM parameters (SB-CFG-1)."
  }
  assert {
    condition     = aws_ssm_parameter.kill_switch.name == "/graveyard/dev/kill-switch" && aws_ssm_parameter.kill_switch.value == "false"
    error_message = "The kill switch starts false."
  }
  assert {
    condition     = output.ssm_parameter_arn_pattern == "arn:aws:ssm:eu-west-2:123456789012:parameter/graveyard/dev/*"
    error_message = "The read pattern covers the env's parameters only."
  }
}
run "prod_names_follow_the_prefix" {
  command = plan
  variables {
    name_prefix = "graveyard-prod"
    env         = "prod"
  }
  assert {
    condition     = aws_dynamodb_table.data.name == "graveyard-prod-data" && aws_s3_bucket.artefacts.bucket_prefix == "graveyard-prod-artefacts-"
    error_message = "Names follow the prefix."
  }
}
run "a_prefix_of_another_project_is_rejected" {
  command = plan
  variables {
    name_prefix = "other-dev"
  }
  expect_failures = [var.name_prefix]
}
run "the_nine_flags_start_off_and_the_maintainer_owns_the_value_after_creation" {
  command = plan
  assert {
    condition     = toset(keys(aws_ssm_parameter.flag)) == toset(["rites", "seal", "narrate", "report", "upload", "vigil", "seance", "necromancy", "vigil-schedule"])
    error_message = "One parameter per flag of backend/core/flags.py."
  }
  assert {
    condition     = alltrue([for k, p in aws_ssm_parameter.flag : p.value == "off" && p.name == "/graveyard/dev/flags/${k}"])
    error_message = "Every flag starts off under /graveyard/<env>/flags/<name>."
  }
  assert {
    condition     = aws_ssm_parameter.rites_pr_enabled.name == "/graveyard/dev/rites/pr-enabled" && aws_ssm_parameter.rites_pr_enabled.value == "true"
    error_message = "Pull requests are enabled by default and the maintainer can stop them."
  }
}
run "a_flag_can_start_on_in_one_env_and_only_a_known_flag_is_accepted" {
  command = plan
  variables {
    flag_initial = { rites = "on" }
  }
  assert {
    condition     = aws_ssm_parameter.flag["rites"].value == "on" && aws_ssm_parameter.flag["seal"].value == "off"
    error_message = "flag_initial sets the creation value of the named flag only."
  }
}
run "an_unknown_flag_name_is_rejected" {
  command = plan
  variables {
    flag_initial = { nope = "on" }
  }
  expect_failures = [var.flag_initial]
}
run "a_flag_value_other_than_on_or_off_is_rejected" {
  command = plan
  variables {
    flag_initial = { rites = "true" }
  }
  expect_failures = [var.flag_initial]
}
run "the_rites_limits_and_allow_list_are_parameters_and_the_plans_expire_after_30_days" {
  command = plan
  assert {
    condition = (
      aws_ssm_parameter.config["rites/allowed-repos"].value == "olajaido/haunted-house" &&
      aws_ssm_parameter.config["rites/pr-per-hour"].value == "10" &&
      aws_ssm_parameter.config["rites/pr-per-repo-per-hour"].value == "3"
    )
    error_message = "Defaults: the demo repository only, 10 pull requests per hour, 3 per repository."
  }
  assert {
    condition     = [for r in aws_s3_bucket_lifecycle_configuration.artefacts.rule : r.expiration[0].days if r.id == "rites-30-days"] == [30]
    error_message = "rites/ expires after 30 days."
  }
}
run "a_malformed_allow_list_is_rejected" {
  command = plan
  variables {
    rites_allowed_repos = "https://github.com/a/b"
  }
  expect_failures = [var.rites_allowed_repos]
}

run "the_bucket_cors_is_one_post_rule_for_the_named_origins" {
  command = plan
  assert {
    condition     = length(aws_s3_bucket_cors_configuration.artefacts.cors_rule) == 1
    error_message = "Exactly one CORS rule on the artefacts bucket (T1.5)."
  }
  assert {
    condition     = one(aws_s3_bucket_cors_configuration.artefacts.cors_rule).allowed_methods == toset(["POST"]) && one(aws_s3_bucket_cors_configuration.artefacts.cors_rule).allowed_origins == toset(["https://dev.lastrites.dev"]) && one(aws_s3_bucket_cors_configuration.artefacts.cors_rule).allowed_headers == toset(["Content-Type"]) && one(aws_s3_bucket_cors_configuration.artefacts.cors_rule).max_age_seconds == 300
    error_message = "POST only, the site origin only, the Content-Type header only, a five-minute cache (WP1-UPL-1, design 8.3)."
  }
}

run "the_bedrock_parameters_and_the_caps_are_written_with_the_env_prefix" {
  command = plan
  assert {
    condition     = aws_ssm_parameter.config["bedrock/narrate-model"].name == "/graveyard/dev/bedrock/narrate-model" && aws_ssm_parameter.config["bedrock/narrate-model"].value == "eu.anthropic.claude-haiku-5-5"
    error_message = "The narrate model parameter is under /graveyard/<env>/bedrock/ and holds the EU profile ID (WP1-NAR-2)."
  }
  assert {
    condition     = aws_ssm_parameter.config["bedrock/rites-model"].value == "eu.anthropic.claude-sonnet-5-5"
    error_message = "The reserved rites model parameter."
  }
  assert {
    condition     = aws_ssm_parameter.bedrock_scan_token_cap.name == "/graveyard/dev/bedrock/scan-token-cap" && aws_ssm_parameter.bedrock_daily_token_cap.name == "/graveyard/dev/bedrock/daily-token-cap" && aws_ssm_parameter.config["limits/max-sbom-bytes"].value == "5242880"
    error_message = "The caps and the SBOM size limit sit under /graveyard/<env>/ (WP1-NAR-7, WP1-UPL-1)."
  }
}

run "a_profile_without_the_eu_prefix_is_rejected" {
  command = plan
  variables {
    bedrock_narrate_profile_id = "global.anthropic.claude-haiku-5-5"
  }
  expect_failures = [var.bedrock_narrate_profile_id]
}

run "an_upload_origin_that_is_not_an_https_site_is_rejected" {
  command = plan
  variables {
    upload_allowed_origins = ["http://dev.lastrites.dev"]
  }
  expect_failures = [var.upload_allowed_origins]
}
