# The scan backend (spec scan-backend): data, the GitHub App secret container, the workflow, the API and the alarms.
# The roots call the same modules and differ only in the env name (INF-LAY-4). This root declares no resource and no
# data source (INF-LAY-2): the account ID is the one allowed account (INF-CFG-2), and the partition is aws.
# The edge (spec infra-edge) is at the end: certificate, Edge ACL (prod only by default), site, API distribution, alarms.
module "data" {
  source = "../../modules/data"

  name_prefix                = local.name_prefix
  env                        = local.env
  account_id                 = local.account_id
  partition                  = local.partition
  region                     = var.region
  contact                    = var.sources_contact
  flag_initial               = local.flag_initial
  bedrock_narrate_profile_id = var.bedrock_narrate_profile_id
  bedrock_rites_profile_id   = var.bedrock_rites_profile_id
  bedrock_daily_token_cap    = var.bedrock_daily_token_cap
  # The upload origin is the site URL of this env, from the edge module's output, never a literal (T1.5).
  upload_allowed_origins = [module.edge_site.site_url]
}
module "github_app" {
  source = "../../modules/github-app"

  env         = local.env
  kms_key_arn = module.data.kms_key_arn
}
module "workflow" {
  source = "../../modules/workflow"

  name_prefix               = local.name_prefix
  env                       = local.env
  account_id                = local.account_id
  partition                 = local.partition
  region                    = var.region
  boundary_arn              = local.boundary_arn
  sfn_boundary_arn          = local.boundary_arn_sfn
  table_name                = module.data.table_name
  table_arn                 = module.data.table_arn
  bucket_name               = module.data.bucket_name
  bucket_arn                = module.data.bucket_arn
  kms_key_arn               = module.data.kms_key_arn
  reader_secret_arn         = module.github_app.secret_arn
  reader_secret_name        = module.github_app.secret_name
  ssm_parameter_arn_pattern = module.data.ssm_parameter_arn_pattern
  lambda_zip_path           = var.lambda_zip_path
  lambda_zip_sha256         = var.lambda_zip_sha256
  syft_layer_zip_path       = var.syft_layer_zip_path
  syft_layer_sha256         = var.syft_layer_sha256
  # The narrate function lives in the ai module (T4.1); the state machine invokes its live alias.
  narrate_function_alias_arn = module.ai.narrate_alias_arn
}
module "rites" {
  source                    = "../../modules/rites"
  name_prefix               = local.name_prefix
  env                       = local.env
  account_id                = local.account_id
  partition                 = local.partition
  region                    = var.region
  boundary_arn              = local.boundary_arn
  table_name                = module.data.table_name
  table_arn                 = module.data.table_arn
  bucket_name               = module.data.bucket_name
  bucket_arn                = module.data.bucket_arn
  kms_key_arn               = module.data.kms_key_arn
  rites_secret_arn          = module.github_app.rites_secret_arn
  rites_secret_name         = module.github_app.rites_secret_name
  ssm_parameter_arn_pattern = module.data.ssm_parameter_arn_pattern
  lambda_zip_path           = var.lambda_zip_path
  lambda_zip_sha256         = var.lambda_zip_sha256
}
module "api" {
  source = "../../modules/api"

  name_prefix               = local.name_prefix
  env                       = local.env
  account_id                = local.account_id
  partition                 = local.partition
  region                    = var.region
  boundary_arn              = local.boundary_arn
  table_name                = module.data.table_name
  table_arn                 = module.data.table_arn
  table_index_arn           = module.data.table_index_arn
  kms_key_arn               = module.data.kms_key_arn
  ssm_parameter_arn_pattern = module.data.ssm_parameter_arn_pattern
  state_machine_arn         = module.workflow.state_machine_arn
  state_machine_alias_arn   = module.workflow.state_machine_alias_arn
  rites_function_alias_arn  = module.rites.alias_arn
  lambda_zip_path           = var.lambda_zip_path
  lambda_zip_sha256         = var.lambda_zip_sha256
  cors_allowed_origins      = var.cors_allowed_origins
}
module "jobs" {
  source = "../../modules/jobs"

  name_prefix  = local.name_prefix
  env          = local.env
  account_id   = local.account_id
  partition    = local.partition
  boundary_arn = local.boundary_arn
  # T1 creates the group and the role only; the canary schedule and its alias come with T2.
  invoke_function_arns = []
}
# The Bedrock guardrail of narrate (weekend-p1 T1.2). Created in both envs; the narrate feature itself stays behind its flag.
module "ai" {
  source = "../../modules/ai"

  name_prefix                = local.name_prefix
  env                        = local.env
  account_id                 = local.account_id
  partition                  = local.partition
  region                     = var.region
  boundary_arn_ai            = local.boundary_arn_ai
  table_name                 = module.data.table_name
  table_arn                  = module.data.table_arn
  kms_key_arn                = module.data.kms_key_arn
  ssm_parameter_arn_pattern  = module.data.ssm_parameter_arn_pattern
  bedrock_narrate_profile_id = var.bedrock_narrate_profile_id
  lambda_zip_path            = var.lambda_zip_path
  lambda_zip_sha256          = var.lambda_zip_sha256
}
module "observability" {
  source = "../../modules/observability"

  name_prefix             = local.name_prefix
  env                     = local.env
  account_id              = local.account_id
  partition               = local.partition
  region                  = var.region
  function_names          = concat(module.workflow.function_names, [module.api.function_name, module.rites.function_name, module.ai.narrate_function_name])
  api_function_name       = module.api.function_name
  state_machine_name      = module.workflow.state_machine_name
  api_id                  = module.api.api_id
  table_name              = module.data.table_name
  bedrock_daily_token_cap = var.bedrock_daily_token_cap
}
# ACM for CloudFront must be in us-east-1, and Route 53 is global, so the one provider of this module is the us-east-1 one.
module "edge_cert" {
  source = "../../modules/edge-cert"
  providers = {
    aws = aws.us_east_1
  }
  domain_names = local.hostnames
  zone_id      = var.route53_zone_id
}
# The Edge ACL exists in prod only by default (decision R7). It is a CLOUDFRONT-scope ACL, so it is made in us-east-1.
module "edge_waf" {
  source = "../../modules/edge-waf"
  count  = local.enable_waf ? 1 : 0
  providers = {
    aws = aws.us_east_1
  }
  name_prefix     = local.name_prefix
  scan_rate_limit = var.scan_rate_limit
}
module "edge_site" {
  source          = "../../modules/edge-site"
  name_prefix     = local.name_prefix
  site_host       = local.site_host
  redirect_www    = local.redirect_www
  api_host        = local.api_host
  certificate_arn = module.edge_cert.certificate_arn
  web_acl_arn     = one(module.edge_waf[*].web_acl_arn)
  zone_id         = var.route53_zone_id
  price_class     = var.price_class
}
module "edge_api" {
  source          = "../../modules/edge-api"
  name_prefix     = local.name_prefix
  api_host        = local.api_host
  api_endpoint    = module.api.api_url
  certificate_arn = module.edge_cert.certificate_arn
  web_acl_arn     = one(module.edge_waf[*].web_acl_arn)
  zone_id         = var.route53_zone_id
  price_class     = var.price_class
}
# CloudFront publishes its metrics in us-east-1 only, so the alarms and their topic are made there (R1).
module "edge_alarms" {
  source = "../../modules/edge-alarms"
  providers = {
    aws = aws.us_east_1
  }
  name_prefix          = local.name_prefix
  site_distribution_id = module.edge_site.distribution_id
  api_distribution_id  = module.edge_api.distribution_id
}
