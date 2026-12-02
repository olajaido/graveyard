#!/usr/bin/env python3
"""Repository guards for the infrastructure files (infra-foundation, design section 9).

Checks (each one is a subcommand; `all` is the default):

  account-ids       no AWS account ID, and no ARN with an account ID, in infra files
  tracked-files     no state, plan, backend or override file in the repository
  workflow-triggers no workflow uses the pull_request_target trigger
  action-pins       every third-party action is pinned by a full commit SHA
  module-policies   no data source in a module and no aws_iam_policy_document in infra/
  route53-zone      no aws_route53_zone resource or data source in infra/: the hosted zone is made by hand (infra-edge EDGE-DNS-1)
  distribution-acl  every aws_cloudfront_distribution sets web_acl_id (null is allowed, omitting it is not; infra-edge EDGE-WAF-1)
  manual-values     a value that a person puts in by hand is never written by Terraform: no aws_secretsmanager_secret_version, and
                    every aws_ssm_parameter whose value is "UNSET" ignores changes to its value (weekend-rites WR-GH-3, WR-GH-4)
  bedrock-profile-defaults  the env roots' bedrock_*_profile_id defaults equal the bootstrap default, so the profile in IAM and the
                    one in SSM cannot differ (weekend-p1 T3.5)
  iam-audit         every aws_* resource type under infra/modules, infra/envs and infra/bootstrap is in infra/iam-audit.json with a
                    covering policy statement and the state applied or documented (weekend-rites WR-IAM-5; a planned entry does not count)

The file list is `git ls-files --cached --others --exclude-standard`: tracked files plus new
files that are not git-ignored, which is what a commit would contain. On a CI checkout that
is exactly the tracked set. Git-ignored local files (terraform.tfvars, backend.hcl) are not
scanned.

Standard library only. Exit codes: 0 pass, 1 findings, 2 usage or git error.
Findings go to stderr as `<check>: <path>:<line>: <reason>`.
"""

from __future__ import annotations

import fnmatch
import json
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence

# The AWS documentation placeholder account. Built from two parts so that this file does not
# contain a 12-digit number itself.
PLACEHOLDER_ACCOUNT = "123456789" + "012"

ACCOUNT_SCAN_PREFIXES = ("infra/", ".github/", "scripts/ci/", "docs/runbooks/")
ACCOUNT_SCAN_SUFFIXES = (".tf", ".hcl")
PLACEHOLDER_ALLOWED_SUFFIXES = (".tftest.hcl", ".example")
PLACEHOLDER_ALLOWED_PREFIXES = ("scripts/ci/tests/",)

ACCOUNT_ID = re.compile(r"(?<![0-9A-Za-z])[0-9]{12}(?![0-9A-Za-z])")
# A UUID (a KMS key ID, for example) can end in a group of 12 digits. It is not an account ID.
UUID = re.compile(r"(?<![0-9A-Za-z])[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}(?![0-9A-Za-z])")
ARN_WITH_ACCOUNT = re.compile(r"arn:aws[a-z-]*:[a-z0-9-]*:[a-z0-9-]*:([0-9]{12}):")

FORBIDDEN_TRACKED = (
    "*.tfstate",
    "*.tfstate.*",
    "*.tfplan",
    "backend.hcl",
    "*_override.tf",
    "terraform.tfvars",
)

PULL_REQUEST_TARGET = re.compile(r"\bpull_request_target\b")
USES_LINE = re.compile(r"^\s*(?:-\s*)?uses:\s*(\S+)")
SHA_PIN = re.compile(r"^[^@\s]+@[0-9a-f]{40}$")
DOCKER_PIN = re.compile(r"^docker://[^@\s]+@sha256:[0-9a-f]{64}$")
DATA_BLOCK = re.compile(r'^\s*data\s+"')

COMMENT = re.compile(r"(^|\s)(#|//).*$")


@dataclass(frozen=True)
class Finding:
    check: str
    path: str
    line: int
    reason: str

    def render(self) -> str:
        return f"{self.check}: {self.path}:{self.line}: {self.reason}"


Files = Dict[str, str]


def strip_comment(line: str) -> str:
    """Remove a trailing or whole-line # or // comment (comment start at line start or after space)."""
    return COMMENT.sub(r"\1", line)


def _git(root: Path, *args: str) -> bytes:
    done = subprocess.run(["git", *args], cwd=root, capture_output=True, check=False)
    if done.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {done.stderr.decode(errors='replace').strip()}")
    return done.stdout


def repository_root(start: Path) -> Path:
    out = _git(start, "rev-parse", "--show-toplevel").decode().strip()
    return Path(out)


def load_files(root: Path) -> Files:
    """Path (POSIX, relative) -> text, for tracked plus new non-ignored files. Binary files are skipped."""
    raw = _git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard")
    files: Files = {}
    for name in raw.decode("utf-8", errors="surrogateescape").split("\0"):
        if not name:
            continue
        path = root / name
        if not path.is_file() or path.is_symlink():
            files[name] = ""
            continue
        data = path.read_bytes()
        if b"\0" in data[:8000]:
            files[name] = ""
            continue
        files[name] = data.decode("utf-8", errors="replace")
    return files


def _basename(path: str) -> str:
    return path.rsplit("/", 1)[-1]


def _in_account_scope(path: str) -> bool:
    base = _basename(path)
    return (
        path.startswith(ACCOUNT_SCAN_PREFIXES)
        or base.endswith(ACCOUNT_SCAN_SUFFIXES)
        or ".tfvars" in base
    )


def _placeholder_allowed(path: str) -> bool:
    return path.endswith(PLACEHOLDER_ALLOWED_SUFFIXES) or path.startswith(PLACEHOLDER_ALLOWED_PREFIXES)


def check_account_ids(files: Files) -> List[Finding]:
    found: List[Finding] = []
    for path, text in sorted(files.items()):
        if not _in_account_scope(path):
            continue
        for number, raw_line in enumerate(text.splitlines(), 1):
            line = UUID.sub(" ", raw_line)
            reported = False
            for match in ARN_WITH_ACCOUNT.finditer(line):
                if match.group(1) == PLACEHOLDER_ACCOUNT and _placeholder_allowed(path):
                    continue
                found.append(Finding("account-ids", path, number, "ARN contains an AWS account ID"))
                reported = True
                break
            if reported:
                continue
            for match in ACCOUNT_ID.finditer(line):
                if match.group(0) == PLACEHOLDER_ACCOUNT and _placeholder_allowed(path):
                    continue
                found.append(Finding("account-ids", path, number, "looks like an AWS account ID (12 digits)"))
                break
    return found


def check_tracked_files(files: Files) -> List[Finding]:
    found: List[Finding] = []
    for path in sorted(files):
        base = _basename(path)
        for pattern in FORBIDDEN_TRACKED:
            if fnmatch.fnmatchcase(base, pattern):
                found.append(Finding("tracked-files", path, 1, f"file matches {pattern}; it must not be committed"))
                break
    return found


def check_workflow_triggers(files: Files) -> List[Finding]:
    found: List[Finding] = []
    for path, text in sorted(files.items()):
        if not path.startswith(".github/workflows/") or not path.endswith((".yml", ".yaml")):
            continue
        for number, line in enumerate(text.splitlines(), 1):
            if PULL_REQUEST_TARGET.search(strip_comment(line)):
                found.append(Finding("workflow-triggers", path, number, "pull_request_target is not allowed"))
    return found


def check_action_pins(files: Files) -> List[Finding]:
    found: List[Finding] = []
    for path, text in sorted(files.items()):
        if not path.startswith(".github/") or not path.endswith((".yml", ".yaml")):
            continue
        for number, line in enumerate(text.splitlines(), 1):
            match = USES_LINE.match(strip_comment(line))
            if not match:
                continue
            ref = match.group(1).strip("'\"")
            if ref.startswith("./"):
                continue
            if ref.startswith("docker://"):
                if not DOCKER_PIN.match(ref):
                    found.append(Finding("action-pins", path, number, f"{ref} is not pinned by an sha256 digest"))
                continue
            if not SHA_PIN.match(ref):
                found.append(Finding("action-pins", path, number, f"{ref} is not pinned by a 40-character commit SHA"))
    return found


def _strip_block_comments(text: str) -> str:
    return re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group(0).count("\n"), text, flags=re.DOTALL)


def check_module_policies(files: Files) -> List[Finding]:
    found: List[Finding] = []
    for path, text in sorted(files.items()):
        if not path.startswith("infra/") or not path.endswith(".tf"):
            continue
        in_module = path.startswith("infra/modules/")
        for number, line in enumerate(_strip_block_comments(text).splitlines(), 1):
            code = strip_comment(line)
            if "aws_iam_policy_document" in code:
                found.append(Finding("module-policies", path, number, "aws_iam_policy_document is not allowed; use jsonencode in locals"))
            if in_module and DATA_BLOCK.match(code):
                found.append(Finding("module-policies", path, number, "a module must not declare a data source; pass the value in as a variable"))
    return found


# IAM: "Resource vendor must be fully qualified and cannot contain regexes". The partition and service segments of an
# ARN in a policy may be a literal or an interpolation, never contain * or ? (found when CreatePolicy rejected the
# apply guards). Interpolations are checked by the terraform tests, which see the rendered JSON.
ARN_HEAD = re.compile(r'"arn:((?:\$\{[^}]*\}|[^:"$])*):((?:\$\{[^}]*\}|[^:"$])*)(?=[:"])')
INTERPOLATION = re.compile(r"\$\{[^}]*\}")
def check_arn_segments(files: Files) -> List[Finding]:
    found: List[Finding] = []
    for path, text in sorted(files.items()):
        if not path.startswith("infra/") or not path.endswith(".tf"):
            continue
        for number, line in enumerate(_strip_block_comments(text).splitlines(), 1):
            for match in ARN_HEAD.finditer(strip_comment(line)):
                for label, segment in (("partition", match.group(1)), ("service", match.group(2))):
                    if re.search(r"[*?]", INTERPOLATION.sub("", segment)):
                        found.append(Finding("arn-segments", path, number, f"the {label} segment of an ARN must not contain * or ?: {match.group(0)[1:]}"))
    return found
ROUTE53_ZONE = re.compile(r'^\s*(?:resource|data)\s+"aws_route53_zone"')
def check_route53_zone(files: Files) -> List[Finding]:
    """The hosted zone is made by hand and only its records are managed; Terraform must not create, import or read it."""
    found: List[Finding] = []
    for path, text in sorted(files.items()):
        if not path.startswith("infra/") or not path.endswith(".tf"):
            continue
        for number, line in enumerate(_strip_block_comments(text).splitlines(), 1):
            if ROUTE53_ZONE.match(strip_comment(line)):
                found.append(Finding("route53-zone", path, number, "the hosted zone is not managed here: no aws_route53_zone resource or data source"))
    return found
DISTRIBUTION = re.compile(r'^\s*resource\s+"aws_cloudfront_distribution"\s+"[^"]+"\s*\{')
WEB_ACL_ID = re.compile(r"^\s*web_acl_id\s*=")
def check_distribution_acl(files: Files) -> List[Finding]:
    """A distribution that does not mention web_acl_id could silently go without the Edge ACL. null is a decision; absence is not."""
    found: List[Finding] = []
    for path, text in sorted(files.items()):
        if not path.startswith("infra/") or not path.endswith(".tf"):
            continue
        lines = [strip_comment(line) for line in _strip_block_comments(text).splitlines()]
        for start, line in enumerate(lines):
            if not DISTRIBUTION.match(line):
                continue
            depth, end = 0, start
            for end in range(start, len(lines)):
                depth += lines[end].count("{") - lines[end].count("}")
                if depth <= 0:
                    break
            if not any(WEB_ACL_ID.match(body) for body in lines[start : end + 1]):
                found.append(Finding("distribution-acl", path, start + 1, "an aws_cloudfront_distribution must set web_acl_id (to the Edge ACL or to null)"))
    return found
SYFT_PIN = "scripts/build/syft-pin.json"
ROUTE_KEY = re.compile(r'"((?:GET|POST|PUT|PATCH|DELETE) /v1/[^"]*)"')


def check_build_pins(files: Files) -> List[Finding]:
    """The Syft layer pin is complete and nothing under scripts/build/ says "latest" (scan-backend SB-SBOM-3)."""
    found: List[Finding] = []
    pin_text = files.get(SYFT_PIN)
    if pin_text is None:
        if any(path.startswith("scripts/build/") for path in files):
            return [Finding("build-pins", SYFT_PIN, 1, "the Syft pin file is missing")]
        return []
    try:
        pin = json.loads(pin_text)
    except ValueError:
        return [Finding("build-pins", SYFT_PIN, 1, "the Syft pin file is not JSON")]
    if not isinstance(pin, dict) or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", str(pin.get("version", ""))):
        found.append(Finding("build-pins", SYFT_PIN, 1, "version must be an exact x.y.z"))
    if not str(pin.get("url", "")).startswith("https://github.com/anchore/syft/releases/download/v"):
        found.append(Finding("build-pins", SYFT_PIN, 1, "url must be a pinned anchore/syft release download"))
    if not re.fullmatch(r"[0-9a-f]{64}", str(pin.get("sha256", ""))):
        found.append(Finding("build-pins", SYFT_PIN, 1, "sha256 must be 64 hex characters"))
    for path, text in sorted(files.items()):
        if path.startswith("scripts/build/") and not path.startswith("scripts/build/tests/"):
            for number, line in enumerate(text.splitlines(), 1):
                if re.search(r"\blatest\b", line, re.IGNORECASE):
                    found.append(Finding("build-pins", path, number, '"latest" is not allowed in a build script'))
    return found


def _route_keys(text: str) -> set:
    return set(ROUTE_KEY.findall(text))


def check_api_routes(files: Files) -> List[Finding]:
    """The route keys of backend/api/routes.py equal those of the api Terraform module (SB-API-7)."""
    code = files.get("backend/api/routes.py")
    module = files.get("infra/modules/api/variables.tf")
    if code is None or module is None:
        return []  # the spec has not reached these files yet
    in_code, in_module = _route_keys(code), _route_keys(module)
    if in_code == in_module:
        return []
    differ = ", ".join(sorted(in_code ^ in_module))
    return [Finding("api-routes", "infra/modules/api/variables.tf", 1, f"route keys differ from backend/api/routes.py: {differ}")]


SECRET_VERSION = re.compile(r'^\s*resource\s+"aws_secretsmanager_secret_version"')
SSM_BLOCK = re.compile(r'^\s*resource\s+"aws_ssm_parameter"\s+"([^"]+)"')
UNSET_VALUE = re.compile(r'^\s*value\s*=\s*"UNSET"\s*$')
IGNORE_VALUE = re.compile(r"ignore_changes\s*=\s*\[[^\]]*\bvalue\b[^\]]*\]")
def check_manual_values(files: Files) -> List[Finding]:
    """Terraform makes the empty container of a secret and the ``UNSET`` placeholder of an identifier; a person sets both (MANUAL)."""
    found: List[Finding] = []
    for path, text in sorted(files.items()):
        if not path.startswith("infra/") or not path.endswith(".tf") or "/.terraform/" in path:
            continue
        lines = _strip_block_comments(text).splitlines()
        for number, line in enumerate(lines, 1):
            code = strip_comment(line)
            if SECRET_VERSION.match(code):
                found.append(Finding("manual-values", path, number, "aws_secretsmanager_secret_version would write a secret value; a person puts the value in by hand"))
            if SSM_BLOCK.match(code) is None:
                continue
            depth, end = 0, number - 1
            for end in range(number - 1, len(lines)):
                depth += strip_comment(lines[end]).count("{") - strip_comment(lines[end]).count("}")
                if depth <= 0:
                    break
            block = [strip_comment(x) for x in lines[number - 1 : end + 1]]
            if any(UNSET_VALUE.match(x) for x in block) and not IGNORE_VALUE.search(" ".join(block)):
                found.append(Finding("manual-values", path, number, "an aws_ssm_parameter set to UNSET must have lifecycle { ignore_changes = [value] }, or Terraform would overwrite the value a person set"))
    return found
AUDIT_FILE = "infra/iam-audit.json"
AUDIT_SCAN_PREFIXES = ("infra/modules/", "infra/envs/", "infra/bootstrap/")
AWS_RESOURCE = re.compile(r'^\s*resource\s+"(aws_[a-z0-9_]+)"')
AUDIT_USABLE_STATES = ("applied", "documented")
def check_iam_audit(files: Files) -> List[Finding]:
    """Every AWS resource type in the Terraform code is audited: its calls are matched to a policy statement (iam-plan.md section 4)."""
    text = files.get(AUDIT_FILE)
    try:
        entries = [] if text is None else json.loads(text)["entries"]  # no file: every resource type found is unaudited
        known = {e["type"]: e for e in entries}
    except (ValueError, KeyError, TypeError):
        return [Finding("iam-audit", AUDIT_FILE, 1, "the audit file is not valid JSON with an entries list of objects with a type")]
    found: List[Finding] = []
    for entry in entries:
        if not str(entry.get("coveredBy", "")).strip():
            found.append(Finding("iam-audit", AUDIT_FILE, 1, f"{entry.get('type')}: coveredBy is empty"))
    for path, body in sorted(files.items()):
        if not path.endswith(".tf") or not path.startswith(AUDIT_SCAN_PREFIXES) or "/.terraform/" in path:
            continue
        for number, line in enumerate(_strip_block_comments(body).splitlines(), 1):
            match = AWS_RESOURCE.match(strip_comment(line))
            if match is None:
                continue
            kind = match.group(1)
            entry = known.get(kind)
            if entry is None:
                found.append(Finding("iam-audit", path, number, f"{kind} is not in {AUDIT_FILE}; audit its calls against iam-plan.md first"))
            elif entry.get("state") not in AUDIT_USABLE_STATES:
                found.append(Finding("iam-audit", path, number, f"{kind} is in {AUDIT_FILE} with state {entry.get('state')!r}; set applied or documented once its calls are matched"))
    return found
BEDROCK_VARIABLE_BLOCK = re.compile(
    r'variable\s+"bedrock_(narrate|rites)_profile_id"\s*\{(.*?)^\}', re.M | re.S
)
DEFAULT_VALUE = re.compile(r'default\s*=\s*"([^"]+)"')
PROFILE_FILES = ("infra/envs/dev/variables.tf", "infra/envs/prod/variables.tf", "infra/bootstrap/variables.tf")


def _profile_defaults(text: str) -> Dict[str, str]:
    found: Dict[str, str] = {}
    for match in BEDROCK_VARIABLE_BLOCK.finditer(text):
        value = DEFAULT_VALUE.search(match.group(2))
        if value is not None:
            found[match.group(1)] = value.group(1)
    return found


def check_bedrock_profile_defaults(files: Files) -> List[Finding]:
    """weekend-p1 T3.5: the env roots' default profile IDs equal the bootstrap default, so the
    profile the ai boundary pins and the one the code calls through SSM cannot differ."""
    found: List[Finding] = []
    bootstrap = _profile_defaults(files.get("infra/bootstrap/variables.tf", ""))
    if not bootstrap:
        return found
    for path in PROFILE_FILES[:2]:
        defaults = _profile_defaults(files.get(path, ""))
        for kind, value in sorted(defaults.items()):
            if kind in bootstrap and value != bootstrap[kind]:
                line = next(
                    (
                        number
                        for number, text_line in enumerate(files.get(path, "").splitlines(), 1)
                        if f'bedrock_{kind}_profile_id' in text_line and "variable" in text_line
                    ),
                    1,
                )
                found.append(
                    Finding(
                        "bedrock-profile-defaults",
                        path,
                        line,
                        f"bedrock_{kind}_profile_id default {value!r} differs from the bootstrap default {bootstrap[kind]!r}",
                    )
                )
    return found


CHECKS: Dict[str, Callable[[Files], List[Finding]]] = {
    "account-ids": check_account_ids,
    "tracked-files": check_tracked_files,
    "workflow-triggers": check_workflow_triggers,
    "action-pins": check_action_pins,
    "module-policies": check_module_policies,
    "route53-zone": check_route53_zone,
    "distribution-acl": check_distribution_acl,
    "arn-segments": check_arn_segments,
    "build-pins": check_build_pins,
    "api-routes": check_api_routes,
    "iam-audit": check_iam_audit,
    "manual-values": check_manual_values,
    "bedrock-profile-defaults": check_bedrock_profile_defaults,
}


def run(root: Path, names: Sequence[str]) -> List[Finding]:
    files = load_files(root)
    findings: List[Finding] = []
    for name in names:
        findings.extend(CHECKS[name](files))
    return findings


def main(argv: Optional[Sequence[str]] = None, root: Optional[Path] = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    names = args or ["all"]
    if names == ["all"]:
        names = list(CHECKS)
    unknown = [n for n in names if n not in CHECKS]
    if unknown:
        sys.stderr.write(f"unknown check: {', '.join(unknown)}; choose from {', '.join(CHECKS)} or all\n")
        return 2
    try:
        repo = root if root is not None else repository_root(Path(__file__).resolve().parent)
        findings = run(repo, names)
    except RuntimeError as error:
        sys.stderr.write(f"{error}\n")
        return 2
    for finding in findings:
        sys.stderr.write(finding.render() + "\n")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
