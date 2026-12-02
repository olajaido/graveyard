"""Tests for scripts/ci/guards.py (infra-foundation T4). Every rule has a passing and a failing sample."""

from __future__ import annotations

import io
import unittest
from contextlib import redirect_stderr

from helpers import FAKE_ACCOUNT, PLACEHOLDER, REPO_ROOT, RepoCase, git  # noqa: E402  (helpers fixes sys.path)

import guards  # noqa: E402

SHA40 = "a1b2c3d4e5" * 4
SHA64 = "0123456789abcdef" * 4


class GuardCase(RepoCase):
    def findings(self, *names: str) -> list:
        return guards.run(self.repo, list(names) or list(guards.CHECKS))

    def reasons(self, check: str) -> list:
        return [f.render() for f in self.findings(check)]


class AccountIds(GuardCase):
    def test_account_id_in_terraform_fails(self) -> None:
        self.write("infra/main.tf", f'account = "{FAKE_ACCOUNT}"\n')
        self.assertEqual(len(self.findings("account-ids")), 1)

    def test_account_id_in_any_tracked_tf_file_fails(self) -> None:
        self.write("backend/other.tf", f'x = "{FAKE_ACCOUNT}"\n')
        self.assertEqual(len(self.findings("account-ids")), 1)

    def test_account_id_in_runbook_fails(self) -> None:
        self.write("docs/runbooks/a.md", f"the account is {FAKE_ACCOUNT}\n")
        self.assertEqual(len(self.findings("account-ids")), 1)

    def test_arn_with_account_in_workflow_fails(self) -> None:
        self.write(".github/workflows/x.yml", f"role: arn:aws:iam::{FAKE_ACCOUNT}:role/x\n")
        found = self.findings("account-ids")
        self.assertEqual(len(found), 1)
        self.assertIn("ARN", found[0].reason)

    def test_arn_in_other_partition_fails(self) -> None:
        self.write("infra/a.tf", f'a = "arn:aws-us-gov:iam::{FAKE_ACCOUNT}:role/x"\n')
        self.assertEqual(len(self.findings("account-ids")), 1)

    def test_placeholder_outside_a_test_file_fails(self) -> None:
        self.write("infra/main.tf", f'account = "{PLACEHOLDER}"\n')
        self.assertEqual(len(self.findings("account-ids")), 1)

    def test_placeholder_in_tftest_passes(self) -> None:
        self.write("infra/modules/m/tests/a.tftest.hcl", f'account_id = "{PLACEHOLDER}"\nx = "arn:aws:iam::{PLACEHOLDER}:role/y"\n')
        self.assertEqual(self.findings("account-ids"), [])

    def test_placeholder_in_example_file_passes(self) -> None:
        self.write("infra/bootstrap/terraform.tfvars.example", f'allowed_account_ids = ["{PLACEHOLDER}"]\n')
        self.write("infra/bootstrap/backend.hcl.example", f'kms_key_id = "arn:aws:kms:eu-west-2:{PLACEHOLDER}:key/x"\n')
        self.assertEqual(self.findings("account-ids"), [])

    def test_placeholder_in_ci_test_directory_passes(self) -> None:
        self.write("scripts/ci/tests/t.py", f"x = '{PLACEHOLDER}'\n")
        self.assertEqual(self.findings("account-ids"), [])

    def test_a_different_id_in_a_test_file_still_fails(self) -> None:
        self.write("infra/modules/m/tests/a.tftest.hcl", f'account_id = "{FAKE_ACCOUNT}"\n')
        self.assertEqual(len(self.findings("account-ids")), 1)

    def test_lock_file_hashes_pass(self) -> None:
        digits_inside_hex = "a" + "9" * 12 + "b" + "c" * 51
        self.write("infra/.terraform.lock.hcl", f'hashes = [\n  "zh:{digits_inside_hex}",\n  "h1:abc+/{"9" * 12}x=",\n]\n')
        self.assertEqual(self.findings("account-ids"), [])

    def test_a_uuid_ending_in_twelve_digits_passes(self) -> None:
        self.write("infra/modules/m/tests/a.tftest.hcl", 'key_id = "00000000-0000-0000-0000-000000000000"\n')
        self.write("infra/b.tf", f'id = "1b2c3d4e-5f60-4a1b-8c2d-{FAKE_ACCOUNT}"\n')
        self.assertEqual(self.findings("account-ids"), [])

    def test_an_account_id_glued_to_a_name_still_fails(self) -> None:
        self.write("infra/a.tf", f'bucket = "graveyard-tfstate-{FAKE_ACCOUNT}"\n')
        self.write("infra/b.tf", f'x = "1b2c3d4e-5f60-4a1b-8c2d-{FAKE_ACCOUNT}-{FAKE_ACCOUNT}"\n')
        self.assertEqual(sorted(f.path for f in self.findings("account-ids")), ["infra/a.tf", "infra/b.tf"])

    def test_other_digit_lengths_pass(self) -> None:
        self.write("infra/a.tf", f"a = {'9' * 11}\nb = {'9' * 13}\nc = x{'9' * 12}\nd = {'9' * 12}x\n")
        self.assertEqual(self.findings("account-ids"), [])

    def test_files_outside_the_scope_pass(self) -> None:
        self.write("backend/data.json", f'{{"n": {FAKE_ACCOUNT}}}\n')
        self.write("docs/PRD.md", f"{FAKE_ACCOUNT}\n")
        self.assertEqual(self.findings("account-ids"), [])

    def test_git_ignored_files_are_not_scanned(self) -> None:
        self.write(".gitignore", "*.tfvars\n!*.tfvars.example\n")
        self.write("infra/bootstrap/terraform.tfvars", f'allowed_account_ids = ["{FAKE_ACCOUNT}"]\n', add=False)
        self.assertEqual(self.findings("account-ids"), [])

    def test_a_new_untracked_file_is_scanned(self) -> None:
        self.write("infra/new.tf", f'x = "{FAKE_ACCOUNT}"\n', add=False)
        self.assertEqual(len(self.findings("account-ids")), 1)


class TrackedFiles(GuardCase):
    def test_forbidden_names_fail(self) -> None:
        for name in (
            "infra/bootstrap/terraform.tfstate",
            "infra/bootstrap/terraform.tfstate.backup",
            "x/a.tfplan",
            "infra/bootstrap/backend.hcl",
            "infra/bootstrap/local_backend_override.tf",
            "infra/bootstrap/terraform.tfvars",
        ):
            with self.subTest(name=name):
                self.write(name, "x", force=True)
                self.assertEqual([f.path for f in self.findings("tracked-files")], [name])
                (self.repo / name).unlink()
                git(self.repo, "rm", "-q", "--cached", "--", name)

    def test_example_files_pass(self) -> None:
        self.write("infra/bootstrap/backend.hcl.example", "bucket = \"x\"\n")
        self.write("infra/bootstrap/terraform.tfvars.example", "a = 1\n")
        self.write("infra/main.tf", "a = 1\n")
        self.assertEqual(self.findings("tracked-files"), [])

    def test_ignored_untracked_files_pass(self) -> None:
        self.write(".gitignore", "backend.hcl\n*_override.tf\n*.tfstate\n")
        self.write("infra/bootstrap/backend.hcl", "x", add=False)
        self.write("infra/bootstrap/local_backend_override.tf", "x", add=False)
        self.assertEqual(self.findings("tracked-files"), [])

    def test_force_added_ignored_file_fails(self) -> None:
        self.write(".gitignore", "backend.hcl\n")
        self.write("infra/bootstrap/backend.hcl", "x", force=True)
        self.assertEqual(len(self.findings("tracked-files")), 1)


class WorkflowTriggers(GuardCase):
    def test_every_form_of_pull_request_target_fails(self) -> None:
        forms = {
            "inline": "on: pull_request_target\njobs: {}\n",
            "flow list": "on: [push, pull_request_target]\njobs: {}\n",
            "block list": "on:\n  - push\n  - pull_request_target\njobs: {}\n",
            "map": "on:\n  pull_request_target:\n    branches: [main]\njobs: {}\n",
            "map with types": "on:\n  pull_request_target:\n    types: [opened]\n",
        }
        for label, text in forms.items():
            with self.subTest(form=label):
                self.write(".github/workflows/w.yml", text)
                self.assertEqual(len(self.findings("workflow-triggers")), 1, label)

    def test_safe_triggers_pass(self) -> None:
        self.write(".github/workflows/w.yml", "on:\n  pull_request:\n  push:\n    branches: [main]\n")
        self.assertEqual(self.findings("workflow-triggers"), [])

    def test_a_comment_that_names_it_passes(self) -> None:
        self.write(".github/workflows/w.yml", "# never pull_request_target\non: pull_request # not pull_request_target\n")
        self.assertEqual(self.findings("workflow-triggers"), [])

    def test_yaml_extension_is_scanned(self) -> None:
        self.write(".github/workflows/w.yaml", "on: pull_request_target\n")
        self.assertEqual(len(self.findings("workflow-triggers")), 1)

    def test_files_outside_workflows_are_ignored(self) -> None:
        self.write("docs/x.yml", "on: pull_request_target\n")
        self.assertEqual(self.findings("workflow-triggers"), [])


class ActionPins(GuardCase):
    def test_tag_pinned_action_fails(self) -> None:
        self.write(".github/workflows/w.yml", "jobs:\n  a:\n    steps:\n      - uses: actions/checkout@v4\n")
        self.assertEqual(len(self.findings("action-pins")), 1)

    def test_branch_pinned_action_fails(self) -> None:
        self.write(".github/workflows/w.yml", "      - uses: actions/checkout@main\n")
        self.assertEqual(len(self.findings("action-pins")), 1)

    def test_short_sha_fails(self) -> None:
        self.write(".github/workflows/w.yml", f"      - uses: a/b@{SHA40[:39]}\n")
        self.assertEqual(len(self.findings("action-pins")), 1)

    def test_unpinned_action_fails(self) -> None:
        self.write(".github/workflows/w.yml", "      - uses: a/b\n")
        self.assertEqual(len(self.findings("action-pins")), 1)

    def test_sha_pinned_with_version_comment_passes(self) -> None:
        self.write(".github/workflows/w.yml", f"      - uses: actions/checkout@{SHA40} # v7.0.1\n")
        self.assertEqual(self.findings("action-pins"), [])

    def test_quoted_sha_pin_passes(self) -> None:
        self.write(".github/workflows/w.yml", f"      uses: 'a/b@{SHA40}'\n")
        self.assertEqual(self.findings("action-pins"), [])

    def test_local_actions_and_workflows_pass(self) -> None:
        self.write(".github/workflows/w.yml", "      - uses: ./.github/actions/terraform-init\n    uses: ./.github/workflows/deploy.yml\n")
        self.assertEqual(self.findings("action-pins"), [])

    def test_docker_digest_passes_and_tag_fails(self) -> None:
        self.write(".github/workflows/w.yml", f"      - uses: docker://alpine@sha256:{SHA64}\n")
        self.assertEqual(self.findings("action-pins"), [])
        self.write(".github/workflows/w.yml", "      - uses: docker://alpine:3\n")
        self.assertEqual(len(self.findings("action-pins")), 1)

    def test_composite_action_files_are_scanned(self) -> None:
        self.write(".github/actions/x/action.yml", "runs:\n  steps:\n    - uses: a/b@v1\n")
        self.assertEqual(len(self.findings("action-pins")), 1)

    def test_commented_uses_passes(self) -> None:
        self.write(".github/workflows/w.yml", "      # uses: a/b@v1\n")
        self.assertEqual(self.findings("action-pins"), [])


class ArnSegments(GuardCase):
    def test_wildcard_service_fails(self) -> None:
        self.write("infra/modules/m/p.tf", 'r = "arn:${local.p}:*:*:*:*graveyard-x-*"\n')
        self.assertEqual(len(self.findings("arn-segments")), 1)
    def test_wildcard_partition_and_question_mark_fail(self) -> None:
        self.write("infra/modules/m/p.tf", 'a = "arn:*:s3:::b"\nb = "arn:aws:s3?:::b"\nc = "arn:aws*:s3:::b"\n')
        self.assertEqual(len(self.findings("arn-segments")), 3)
    def test_partial_arn_with_a_wildcard_service_fails(self) -> None:
        self.write("infra/modules/m/p.tf", 'a = "arn:${local.p}:*"\n')
        self.assertEqual(len(self.findings("arn-segments")), 1)
    def test_wildcards_in_later_segments_pass(self) -> None:
        self.write(
            "infra/modules/m/p.tf",
            'a = "arn:${local.p}:${svc}:*:*:*graveyard-x-*"\nb = "arn:${local.p}:s3:::bucket/*"\nc = "arn:${local.p}:iam::${local.a}:role/*"\nd = "*"\n',
        )
        self.assertEqual(self.findings("arn-segments"), [])
    def test_comments_and_tests_are_not_scanned(self) -> None:
        self.write("infra/modules/m/p.tf", '# "arn:aws:*:*:*:*x"\n')
        self.write("infra/modules/m/tests/a.tftest.hcl", 'r = "arn:aws:*:*:*:*x"\n')
        self.assertEqual(self.findings("arn-segments"), [])
class ModulePolicies(GuardCase):
    def test_data_source_in_a_module_fails(self) -> None:
        self.write("infra/modules/x/main.tf", 'data "aws_caller_identity" "current" {}\n')
        self.assertEqual(len(self.findings("module-policies")), 1)

    def test_data_source_in_a_root_passes(self) -> None:
        self.write("infra/bootstrap/main.tf", 'data "aws_caller_identity" "current" {}\n')
        self.assertEqual(self.findings("module-policies"), [])

    def test_policy_document_anywhere_in_infra_fails(self) -> None:
        self.write("infra/bootstrap/p.tf", 'data "aws_iam_policy_document" "x" {}\n')
        self.write("infra/modules/m/p.tf", 'resource "x" "y" { p = data.aws_iam_policy_document.x.json }\n')
        self.assertEqual(sorted(f.path for f in self.findings("module-policies")), ["infra/bootstrap/p.tf", "infra/modules/m/p.tf"])
        self.write("infra/modules/m/q.tf", 'data "aws_iam_policy_document" "y" {}\n')
        self.assertEqual(len([f for f in self.findings("module-policies") if f.path.endswith("q.tf")]), 2)

    def test_comments_and_strings_that_mention_it_pass(self) -> None:
        self.write(
            "infra/modules/m/a.tf",
            '# we do not use aws_iam_policy_document here\n// nor data "x" "y" {}\n/* data "a" "b" {} */\ndescription = "reads data from the table"\n',
        )
        self.assertEqual(self.findings("module-policies"), [])

    def test_indented_data_block_in_a_module_fails(self) -> None:
        self.write("infra/modules/x/main.tf", '  data   "aws_partition" "current" {}\n')
        self.assertEqual(len(self.findings("module-policies")), 1)

    def test_tftest_files_are_not_scanned(self) -> None:
        self.write("infra/modules/x/tests/a.tftest.hcl", 'mock_provider "aws" {}\n')
        self.assertEqual(self.findings("module-policies"), [])


class Runner(GuardCase):
    def test_all_runs_every_check(self) -> None:
        self.write("infra/modules/x/main.tf", f'data "a" "b" {{}}\nx = "{FAKE_ACCOUNT}"\ny = "arn:aws:*:*:*:*z"\n')
        self.write("infra/bootstrap/backend.hcl", "x", force=True)
        self.write(".github/workflows/w.yml", "on: pull_request_target\njobs:\n  a:\n    steps:\n      - uses: a/b@v1\n")
        self.write("scripts/build/x.py", "x = 1\n")  # no pin file next to it
        self.write("backend/api/routes.py", 'ROUTES = ("GET /v1/a",)\n')
        self.write("infra/modules/api/variables.tf", 'default = ["GET /v1/b"]\n')
        self.write("infra/modules/edge/main.tf", 'resource "aws_route53_zone" "z" {}\nresource "aws_cloudfront_distribution" "d" {\n  enabled = true\n}\nresource "aws_secretsmanager_secret_version" "v" {}\n')
        profile = 'variable "bedrock_narrate_profile_id" {\n  default = "eu.anthropic.claude-haiku-5-9"\n}\n'
        self.write("infra/envs/dev/variables.tf", profile)
        self.write("infra/envs/prod/variables.tf", profile)
        self.write("infra/bootstrap/variables.tf", 'variable "bedrock_narrate_profile_id" {\n  default = "eu.anthropic.claude-haiku-5-5"\n}\n')
        names = {f.check for f in self.findings()}
        self.assertEqual(names, set(guards.CHECKS))

    def test_main_returns_one_on_findings_and_zero_on_clean(self) -> None:
        self.write("infra/main.tf", "a = 1\n")
        stderr = io.StringIO()
        with redirect_stderr(stderr):
            self.assertEqual(guards.main([], root=self.repo), 0)
        self.write("infra/main.tf", f'a = "{FAKE_ACCOUNT}"\n')
        with redirect_stderr(stderr):
            self.assertEqual(guards.main(["account-ids"], root=self.repo), 1)
        self.assertIn("account-ids: infra/main.tf:1:", stderr.getvalue())

    def test_main_rejects_an_unknown_check(self) -> None:
        stderr = io.StringIO()
        with redirect_stderr(stderr):
            self.assertEqual(guards.main(["nope"], root=self.repo), 2)
        self.assertIn("unknown check", stderr.getvalue())

    def test_a_directory_that_is_not_a_repository_returns_two(self) -> None:
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as plain, redirect_stderr(io.StringIO()):
            self.assertEqual(guards.main([], root=Path(plain)), 2)

    def test_binary_files_are_skipped(self) -> None:
        (self.repo / "infra").mkdir()
        (self.repo / "infra" / "blob.hcl").write_bytes(b"\0" + FAKE_ACCOUNT.encode())
        self.assertEqual(self.findings("account-ids"), [])


class RealRepository(unittest.TestCase):
    def test_all_checks_pass_on_the_real_repository(self) -> None:
        stderr = io.StringIO()
        with redirect_stderr(stderr):
            code = guards.main([], root=REPO_ROOT)
        self.assertEqual(code, 0, stderr.getvalue())


class BuildPins(GuardCase):
    GOOD = (
        '{"version": "1.56.0", "url": "https://github.com/anchore/syft/releases/download/v1.56.0/syft_1.56.0_linux_arm64.tar.gz",'
        ' "sha256": "' + SHA64 + '"}'
    )

    def test_a_complete_pin_passes(self) -> None:
        self.write("scripts/build/syft-pin.json", self.GOOD)
        self.assertEqual(self.findings("build-pins"), [])

    def test_no_build_directory_passes(self) -> None:
        self.assertEqual(self.findings("build-pins"), [])

    def test_a_short_hash_fails(self) -> None:
        self.write("scripts/build/syft-pin.json", self.GOOD.replace(SHA64, "abc"))
        self.assertEqual(len(self.findings("build-pins")), 1)

    def test_another_url_fails(self) -> None:
        self.write("scripts/build/syft-pin.json", self.GOOD.replace("anchore/syft", "evil/syft"))
        self.assertEqual(len(self.findings("build-pins")), 1)

    def test_latest_in_a_script_fails(self) -> None:
        self.write("scripts/build/syft-pin.json", self.GOOD)
        self.write("scripts/build/build_x.py", "URL = 'https://x/releases/latest/download'\n")
        self.assertEqual(len(self.findings("build-pins")), 1)


class ApiRoutes(GuardCase):
    CODE = 'ROUTES = ("POST /v1/scans", "GET /v1/scans/{scanId}")\n'

    def test_equal_sets_pass(self) -> None:
        self.write("backend/api/routes.py", self.CODE)
        self.write("infra/modules/api/variables.tf", 'default = ["GET /v1/scans/{scanId}", "POST /v1/scans"]\n')
        self.assertEqual(self.findings("api-routes"), [])

    def test_a_missing_route_fails(self) -> None:
        self.write("backend/api/routes.py", self.CODE)
        self.write("infra/modules/api/variables.tf", 'default = ["POST /v1/scans"]\n')
        self.assertEqual(len(self.findings("api-routes")), 1)

    def test_before_the_module_exists_passes(self) -> None:
        self.write("backend/api/routes.py", self.CODE)
        self.assertEqual(self.findings("api-routes"), [])


class Route53Zone(GuardCase):
    def test_a_zone_resource_fails(self) -> None:
        self.write("infra/modules/m/main.tf", 'resource "aws_route53_zone" "this" {\n  name = "x"\n}\n')
        self.assertEqual(len(self.findings("route53-zone")), 1)
    def test_a_zone_data_source_fails(self) -> None:
        self.write("infra/envs/dev/main.tf", 'data "aws_route53_zone" "this" {\n  name = "x"\n}\n')
        self.assertEqual(len(self.findings("route53-zone")), 1)
    def test_records_and_a_comment_pass(self) -> None:
        self.write("infra/modules/m/main.tf", '# no resource "aws_route53_zone" here\nresource "aws_route53_record" "a" {\n  zone_id = var.zone_id\n}\n')
        self.assertEqual(self.findings("route53-zone"), [])
    def test_files_outside_infra_pass(self) -> None:
        self.write("docs/x.tf", 'resource "aws_route53_zone" "this" {}\n')
        self.assertEqual(self.findings("route53-zone"), [])
class DistributionAcl(GuardCase):
    def test_a_distribution_without_web_acl_id_fails(self) -> None:
        self.write("infra/modules/m/main.tf", 'resource "aws_cloudfront_distribution" "site" {\n  enabled = true\n  origin {\n    origin_id = "a"\n  }\n}\n')
        self.assertEqual(len(self.findings("distribution-acl")), 1)
    def test_a_web_acl_id_in_a_comment_does_not_count(self) -> None:
        self.write("infra/modules/m/main.tf", 'resource "aws_cloudfront_distribution" "site" {\n  # web_acl_id = var.x\n  enabled = true\n}\n')
        self.assertEqual(len(self.findings("distribution-acl")), 1)
    def test_a_distribution_with_web_acl_id_passes_even_when_it_is_null(self) -> None:
        self.write("infra/modules/m/main.tf", 'resource "aws_cloudfront_distribution" "site" {\n  web_acl_id = var.web_acl_arn\n  origin {\n    origin_id = "a"\n  }\n}\nresource "aws_cloudfront_distribution" "api" {\n  web_acl_id = null\n}\n')
        self.assertEqual(self.findings("distribution-acl"), [])
    def test_only_the_distribution_without_it_is_reported(self) -> None:
        self.write("infra/modules/m/main.tf", 'resource "aws_cloudfront_distribution" "a" {\n  web_acl_id = null\n}\nresource "aws_cloudfront_distribution" "b" {\n  enabled = true\n}\n')
        found = self.findings("distribution-acl")
        self.assertEqual([f.line for f in found], [4])
    def test_other_cloudfront_resources_are_ignored(self) -> None:
        self.write("infra/modules/m/main.tf", 'resource "aws_cloudfront_function" "f" {\n  name = "x"\n}\n')
        self.assertEqual(self.findings("distribution-acl"), [])
AUDIT = '{"entries": [{"type": "aws_sns_topic", "coveredBy": "apply-ops: Sns", "state": "applied"}, {"type": "aws_cloudwatch_dashboard", "coveredBy": "apply-ops: CloudWatch", "state": "documented"}, {"type": "aws_scheduler_schedule", "coveredBy": "apply-compute: Scheduler", "state": "planned"}]}'
class IamAudit(GuardCase):
    def test_a_listed_type_passes(self) -> None:
        self.write("infra/iam-audit.json", AUDIT)
        self.write("infra/modules/m/main.tf", 'resource "aws_sns_topic" "t" {\n  name = "x"\n}\nresource "aws_cloudwatch_dashboard" "d" {}\n')
        self.assertEqual(self.findings("iam-audit"), [])
    def test_an_unlisted_type_fails(self) -> None:
        self.write("infra/iam-audit.json", AUDIT)
        self.write("infra/modules/m/main.tf", 'resource "aws_ses_email_identity" "e" {}\n')
        found = self.findings("iam-audit")
        self.assertEqual(len(found), 1)
        self.assertIn("aws_ses_email_identity", found[0].reason)
    def test_a_planned_entry_does_not_satisfy_the_guard_once_the_resource_exists(self) -> None:
        self.write("infra/iam-audit.json", AUDIT)
        self.write("infra/envs/dev/main.tf", 'resource "aws_scheduler_schedule" "s" {}\n')
        self.assertEqual(len(self.findings("iam-audit")), 1)
    def test_a_planned_entry_alone_is_fine(self) -> None:
        self.write("infra/iam-audit.json", AUDIT)
        self.assertEqual(self.findings("iam-audit"), [])
    def test_an_empty_covered_by_fails(self) -> None:
        self.write("infra/iam-audit.json", '{"entries": [{"type": "aws_sns_topic", "coveredBy": " ", "state": "applied"}]}')
        self.assertEqual(len(self.findings("iam-audit")), 1)
    def test_a_missing_file_fails_when_a_resource_exists_and_a_broken_file_fails(self) -> None:
        self.assertEqual(self.findings("iam-audit"), [])
        self.write("infra/modules/m/main.tf", 'resource "aws_sns_topic" "t" {}\n')
        self.assertEqual(len(self.findings("iam-audit")), 1)
        self.write("infra/iam-audit.json", "not json")
        self.assertEqual(len(self.findings("iam-audit")), 1)
    def test_a_commented_resource_and_data_sources_and_other_providers_are_ignored(self) -> None:
        self.write("infra/iam-audit.json", AUDIT)
        self.write("infra/modules/m/main.tf", '# resource "aws_ses_email_identity" "e" {}\ndata "aws_caller_identity" "c" {}\nresource "random_id" "r" {}\n')
        self.assertEqual(self.findings("iam-audit"), [])
    def test_files_outside_infra_and_tests_are_ignored(self) -> None:
        self.write("infra/iam-audit.json", AUDIT)
        self.write("docs/x.tf", 'resource "aws_ses_email_identity" "e" {}\n')
        self.write("infra/modules/m/tests/x.tftest.hcl", 'resource "aws_ses_email_identity" "e" {}\n')
        self.assertEqual(self.findings("iam-audit"), [])
class ManualValues(GuardCase):
    GOOD = 'resource "aws_ssm_parameter" "app_id" {\n  name  = "/x/app-id"\n  type  = "String"\n  value = "UNSET"\n  lifecycle {\n    ignore_changes = [value]\n  }\n}\n'
    def test_an_unset_parameter_that_ignores_its_value_passes(self) -> None:
        self.write("infra/modules/m/main.tf", self.GOOD)
        self.assertEqual(self.findings("manual-values"), [])
    def test_an_unset_parameter_without_ignore_changes_fails(self) -> None:
        self.write("infra/modules/m/main.tf", self.GOOD.replace("ignore_changes = [value]", "prevent_destroy = true"))
        found = self.findings("manual-values")
        self.assertEqual(len(found), 1)
        self.assertIn("UNSET", found[0].reason)
    def test_ignore_changes_of_another_attribute_is_not_enough(self) -> None:
        self.write("infra/modules/m/main.tf", self.GOOD.replace("[value]", "[tags]"))
        self.assertEqual(len(self.findings("manual-values")), 1)
    def test_ignore_changes_with_several_attributes_passes(self) -> None:
        self.write("infra/modules/m/main.tf", self.GOOD.replace("[value]", "[tags, value]"))
        self.assertEqual(self.findings("manual-values"), [])
    def test_a_parameter_with_a_real_value_needs_no_ignore(self) -> None:
        self.write("infra/modules/m/main.tf", 'resource "aws_ssm_parameter" "limit" {\n  name  = "/x/limit"\n  type  = "String"\n  value = "50"\n}\n')
        self.assertEqual(self.findings("manual-values"), [])
    def test_only_the_unset_parameter_of_two_is_checked(self) -> None:
        self.write("infra/modules/m/main.tf", self.GOOD.replace("ignore_changes = [value]", "x = 1") + 'resource "aws_ssm_parameter" "b" {\n  value = "1"\n}\n')
        self.assertEqual([f.line for f in self.findings("manual-values")], [1])
    def test_a_secret_version_resource_fails_anywhere_in_infra(self) -> None:
        self.write("infra/envs/dev/main.tf", 'resource "aws_secretsmanager_secret_version" "v" {\n  secret_id = "x"\n}\n')
        self.assertEqual(len(self.findings("manual-values")), 1)
    def test_a_secret_container_alone_and_a_commented_version_pass(self) -> None:
        self.write("infra/modules/m/main.tf", '# resource "aws_secretsmanager_secret_version" "v" {}\nresource "aws_secretsmanager_secret" "s" {\n  name = "graveyard/dev/github/rites"\n}\n')
        self.assertEqual(self.findings("manual-values"), [])

    def test_the_real_repository_passes(self) -> None:
        self.assertEqual(guards.run(REPO_ROOT, ["manual-values"]), [])


PROFILE_VAR = """
variable "bedrock_narrate_profile_id" {{
  type        = string
  default     = "{narrate}"
  description = "The EU inference profile ID the narrate path calls (weekend-p1 WP1-NAR-2)."
}}

variable "bedrock_rites_profile_id" {{
  type        = string
  default     = "{rites}"
  description = "Reserved for the later LLM task of the rites path."
}}
"""


class BedrockProfileDefaults(GuardCase):
    def _roots(self, narrate: str, rites: str) -> None:
        for env in ("dev", "prod"):
            self.write(f"infra/envs/{env}/variables.tf", PROFILE_VAR.format(narrate=narrate, rites=rites))
        self.write(
            "infra/bootstrap/variables.tf",
            PROFILE_VAR.format(narrate="eu.anthropic.claude-haiku-5-5", rites="eu.anthropic.claude-sonnet-5-5"),
        )

    def test_matching_defaults_pass(self) -> None:
        self._roots("eu.anthropic.claude-haiku-5-5", "eu.anthropic.claude-sonnet-5-5")
        self.assertEqual(self.findings("bedrock-profile-defaults"), [])

    def test_a_drifted_env_default_fails(self) -> None:
        self._roots("eu.anthropic.claude-haiku-5-9", "eu.anthropic.claude-sonnet-5-5")
        reasons = self.reasons("bedrock-profile-defaults")
        self.assertEqual(len(reasons), 2)  # dev and prod each name the drift
        self.assertIn("differs from the bootstrap default", reasons[0])

    def test_a_drifted_rites_default_fails(self) -> None:
        self._roots("eu.anthropic.claude-haiku-5-5", "eu.anthropic.claude-sonnet-5-9")
        self.assertEqual(len(self.reasons("bedrock-profile-defaults")), 2)

    def test_the_real_repository_passes(self) -> None:
        self.assertEqual(guards.run(REPO_ROOT, ["bedrock-profile-defaults"]), [])


if __name__ == "__main__":
    unittest.main()
