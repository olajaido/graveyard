# Offline tests for the github-app module (SB-CFG-1, SB-CFG-2, SB-SEC-3).
mock_provider "aws" {}
variables {
  env         = "dev"
  kms_key_arn = "arn:aws:kms:eu-west-2:123456789012:key/00000000-0000-0000-0000-000000000000"
}
run "the_secret_is_an_empty_container_under_the_env_path" {
  command = plan
  assert {
    condition     = aws_secretsmanager_secret.reader.name == "graveyard/dev/github/reader" && aws_secretsmanager_secret.reader.recovery_window_in_days == 7
    error_message = "graveyard/<env>/github/reader with a 7 day recovery window."
  }
  assert {
    condition     = aws_secretsmanager_secret.reader.kms_key_id == "arn:aws:kms:eu-west-2:123456789012:key/00000000-0000-0000-0000-000000000000"
    error_message = "Encrypted with the app CMK."
  }
}
run "the_identifiers_start_unset_under_the_env_path" {
  command = plan
  assert {
    condition     = { for k, p in aws_ssm_parameter.identifier : p.name => p.value } == { "/graveyard/dev/github/reader/app-id" = "UNSET", "/graveyard/dev/github/reader/installation-id" = "UNSET" }
    error_message = "Two parameters, both UNSET."
  }
}
run "prod_follows_the_env" {
  command = plan
  variables {
    env = "prod"
  }
  assert {
    condition     = aws_secretsmanager_secret.reader.name == "graveyard/prod/github/reader"
    error_message = "graveyard/prod/github/reader."
  }
}

# Terraform makes the container and the UNSET placeholder only. That the placeholder is never overwritten (lifecycle ignore_changes on
# value) and that no aws_secretsmanager_secret_version exists anywhere is checked by the guard `manual-values` (scripts/ci/guards.py),
# because terraform test cannot read a lifecycle block or list the resource types of a module.
run "the_rites_secret_is_its_own_empty_container_and_the_app_id_starts_unset" {
  command = plan
  assert {
    condition     = aws_secretsmanager_secret.rites.name == "graveyard/dev/github/rites" && aws_secretsmanager_secret.rites.name != aws_secretsmanager_secret.reader.name
    error_message = "graveyard/<env>/github/rites, separate from the reader (WR-GH-5)."
  }
  assert {
    condition     = aws_ssm_parameter.rites_app_id.name == "/graveyard/dev/github/rites/app-id" && aws_ssm_parameter.rites_app_id.value == "UNSET"
    error_message = "The rites app ID is a parameter, UNSET until set by hand; there is no installation ID parameter."
  }
  assert {
    condition     = !contains(keys(aws_ssm_parameter.identifier), "rites")
    error_message = "The reader identifiers are not shared with the rites app."
  }
}
