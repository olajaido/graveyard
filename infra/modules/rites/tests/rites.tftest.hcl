# Offline tests for the rites module (weekend-rites WR-SEC-3, WR-GH-5, iam-plan.md 5).
mock_provider "aws" {}
variables {
  name_prefix               = "graveyard-dev"
  env                       = "dev"
  account_id                = "123456789012"
  boundary_arn              = "arn:aws:iam::123456789012:policy/graveyard-ci/graveyard-dev-boundary"
  table_name                = "graveyard-dev-data"
  table_arn                 = "arn:aws:dynamodb:eu-west-2:123456789012:table/graveyard-dev-data"
  bucket_name               = "graveyard-dev-artefacts-20260101"
  bucket_arn                = "arn:aws:s3:::graveyard-dev-artefacts-20260101"
  kms_key_arn               = "arn:aws:kms:eu-west-2:123456789012:key/00000000-0000-0000-0000-000000000000"
  rites_secret_arn          = "arn:aws:secretsmanager:eu-west-2:123456789012:secret:graveyard/dev/github/rites-AbCdEf"
  rites_secret_name         = "graveyard/dev/github/rites"
  ssm_parameter_arn_pattern = "arn:aws:ssm:eu-west-2:123456789012:parameter/graveyard/dev/*"
  lambda_zip_path           = "tests/fixtures/lambda.zip"
  lambda_zip_sha256         = "9940df3df16c98c88fcc166e2fe9bd3fb6c2dc3c4e7b36254445ea3cae987a5d"
}
run "the_function_is_the_rites_handler_with_the_base_boundary_and_a_live_alias" {
  command = plan
  assert {
    condition     = module.fn.function_name == "graveyard-dev-rites" && output.alias_arn == "arn:aws:lambda:eu-west-2:123456789012:function:graveyard-dev-rites:live"
    error_message = "graveyard-<env>-rites with the live alias."
  }
  assert {
    condition     = module.fn.environment["RITES_SECRET_ID"] == "graveyard/dev/github/rites" && !contains(keys(module.fn.environment), "READER_SECRET_ID")
    error_message = "The function knows its own secret's name and not the reader's."
  }
}
run "the_role_has_no_bedrock_no_reader_secret_and_no_wildcard_resource_except_xray" {
  command = plan
  assert {
    condition     = !strcontains(module.fn.role_policy_json, "bedrock:") && !strcontains(module.fn.role_policy_json, "github/reader")
    error_message = "WR-SEC-3: no Bedrock action and no reader secret at the MVP."
  }
  assert {
    condition = alltrue([
      for s in jsondecode(module.fn.role_policy_json).Statement : s.Sid == "XRay" || !contains(flatten([s.Resource]), "*")
    ])
    error_message = "Only the X-Ray exception may use * as a resource."
  }
}
run "the_role_reads_exactly_one_secret_and_writes_only_the_rites_prefix_and_the_table" {
  command = plan
  assert {
    condition     = [for s in jsondecode(module.fn.role_policy_json).Statement : s if s.Sid == "RitesSecret"][0].Resource == ["arn:aws:secretsmanager:eu-west-2:123456789012:secret:graveyard/dev/github/rites-AbCdEf"]
    error_message = "GetSecretValue on the rites secret only."
  }
  assert {
    condition     = [for s in jsondecode(module.fn.role_policy_json).Statement : s if s.Sid == "Plans"][0].Resource == ["arn:aws:s3:::graveyard-dev-artefacts-20260101/rites/*"] && [for s in jsondecode(module.fn.role_policy_json).Statement : s if s.Sid == "Plans"][0].Action == ["s3:GetObject", "s3:PutObject"]
    error_message = "Object read and write on rites/* only."
  }
  assert {
    condition     = [for s in jsondecode(module.fn.role_policy_json).Statement : s if s.Sid == "Table"][0].Action == ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem"]
    error_message = "The table: get, put and update an item; no query, no batch, no delete."
  }
}
run "the_function_finishes_inside_the_api_call_and_has_few_concurrent_runs" {
  command = plan
  assert {
    condition     = module.fn.function_name != "" && var.timeout < 29 && var.reserved_concurrency <= 5
    error_message = "Under the 29 s of an API Gateway call; at most 5 at once."
  }
}
run "the_ai_boundary_is_refused_because_the_function_calls_no_model" {
  command = plan
  variables {
    boundary_arn = "arn:aws:iam::123456789012:policy/graveyard-ci/graveyard-dev-boundary-ai"
  }
  expect_failures = [var.boundary_arn]
}
run "the_sfn_boundary_is_refused_too" {
  command = plan
  variables {
    boundary_arn = "arn:aws:iam::123456789012:policy/graveyard-ci/graveyard-dev-boundary-sfn"
  }
  expect_failures = [var.boundary_arn]
}
