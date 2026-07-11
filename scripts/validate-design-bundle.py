from __future__ import annotations

from pathlib import Path
import csv
import hashlib
import json
import re
import sqlite3
import subprocess
import sys
import tomllib
import xml.etree.ElementTree as ET

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

ROOT = Path(__file__).resolve().parents[1]
errors: list[str] = []


def bundle_files() -> dict[str, Path]:
    """The bundle's file set: git-tracked plus untracked-but-not-ignored files.

    A raw ``ROOT.rglob("*")`` walk would pick up ``.git/`` internals (which mutate
    on every commit, so a committed manifest built from that walk goes stale the
    moment it's committed) and any locally gitignored build artifact. ``git
    ls-files`` already encodes exactly which files belong to the bundle via
    .gitignore, so defer to it instead of re-deriving the same exclusion list.
    """
    output = subprocess.run(
        ["git", "-C", str(ROOT), "ls-files", "--cached", "--others", "--exclude-standard"],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    ).stdout
    return {
        relative: ROOT / relative
        for relative in output.splitlines()
        if relative != "BUNDLE_MANIFEST.json"
    }


def fail(message: str) -> None:
    errors.append(message)


def ids(text: str, prefix: str) -> set[str]:
    output: set[str] = set()
    for start, end in re.findall(
        rf"(?<![A-Z])({prefix}-\d{{3}})\s*[–-]\s*({prefix}-\d{{3}})", text
    ):
        output.update(
            f"{prefix}-{number:03d}"
            for number in range(int(start[-3:]), int(end[-3:]) + 1)
        )
    output.update(re.findall(rf"(?<![A-Z]){prefix}-\d{{3}}", text))
    return output


# Basic syntax.
for path in ROOT.rglob("*.json"):
    try:
        json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001 - validation aggregator
        fail(f"JSON {path.relative_to(ROOT)}: {exc}")
for path in ROOT.rglob("*.toml"):
    try:
        tomllib.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        fail(f"TOML {path.relative_to(ROOT)}: {exc}")
for pattern in ("*.props", "*.targets", "*.config"):
    for path in ROOT.rglob(pattern):
        try:
            ET.parse(path)
        except Exception as exc:  # noqa: BLE001
            fail(f"XML {path.relative_to(ROOT)}: {exc}")

# JSON Schema and examples.
resources: list[tuple[str, Resource[object]]] = []
for path in ROOT.rglob("*.schema.json"):
    schema = json.loads(path.read_text(encoding="utf-8"))
    try:
        Draft202012Validator.check_schema(schema)
    except Exception as exc:  # noqa: BLE001
        fail(f"Schema {path.relative_to(ROOT)}: {exc}")
    if schema.get("$id"):
        resources.append((schema["$id"], Resource.from_contents(schema)))
registry = Registry().with_resources(resources)
pairs = [
    ("contracts/analysis-result-v1.schema.json", "contracts/analysis-result-v1.example.json"),
    ("contracts/download-plan-v1.schema.json", "contracts/download-plan-v1.example.json"),
    ("contracts/worker-execution-v1.schema.json", "contracts/worker-execution-v1.example.json"),
    ("contracts/site-rule.schema.json", "contracts/site-rule.example.json"),
    ("contracts/app-error-v1.schema.json", "contracts/app-error-v1.example.json"),
    (
        "contracts/diagnostic-package-manifest-v1.schema.json",
        "contracts/diagnostic-package-manifest-v1.example.json",
    ),
    ("config/appsettings.schema.json", "config/appsettings.example.json"),
    ("contracts/toolchain-lock.schema.json", "config/toolchain-lock.example.json"),
    ("contracts/worker-handshake-v1.schema.json", "contracts/worker-handshake-v1.example.json"),
    ("contracts/worker-envelope-v1.schema.json", "contracts/worker-envelope-v1.example.json"),
]
for schema_rel, example_rel in pairs:
    schema = json.loads((ROOT / schema_rel).read_text(encoding="utf-8"))
    example = json.loads((ROOT / example_rel).read_text(encoding="utf-8"))
    validator = Draft202012Validator(
        schema, registry=registry, format_checker=FormatChecker()
    )
    for error in validator.iter_errors(example):
        fail(f"{example_rel}: {list(error.path)} {error.message}")

# SQLite canonical schema and migration.
for sql_rel in ("database/schema.sql", "database/migrations/0001_initial.sql"):
    connection = sqlite3.connect(":memory:")
    try:
        connection.executescript((ROOT / sql_rel).read_text(encoding="utf-8"))
        foreign_key_errors = connection.execute("PRAGMA foreign_key_check").fetchall()
        if foreign_key_errors:
            fail(f"SQL {sql_rel}: foreign key check failed {foreign_key_errors}")
    except Exception as exc:  # noqa: BLE001
        fail(f"SQL {sql_rel}: {exc}")
    finally:
        connection.close()
if "UNIQUE(id, plan_hash)" in (ROOT / "database/schema.sql").read_text(encoding="utf-8"):
    fail("database still contains redundant UNIQUE(id, plan_hash)")

# Requirement/backlog/test traceability.
requirements = dict(
    re.findall(
        r"^\|\s*((?:FR|NFR)-\d{3})\s*\|\s*(.*?)\s*\|$",
        (ROOT / "01-requirements.md").read_text(encoding="utf-8"),
        re.M,
    )
)
trace: dict[str, list[str]] = {}
for line in (ROOT / "21-traceability-matrix.md").read_text(encoding="utf-8").splitlines():
    if re.match(r"^\|\s*(?:FR|NFR)-\d{3}\s*\|", line):
        columns = [item.strip() for item in line.strip("|").split("|")]
        if len(columns) != 6:
            fail(f"trace row malformed: {line}")
        else:
            trace[columns[0]] = columns
if set(requirements) != set(trace):
    fail(
        f"trace mismatch missing={set(requirements)-set(trace)} "
        f"extra={set(trace)-set(requirements)}"
    )
with (ROOT / "backlog/implementation-backlog.csv").open(encoding="utf-8", newline="") as handle:
    backlog_rows = list(csv.DictReader(handle))
issue_set = {row["issue_id"] for row in backlog_rows}
test_set = set(
    re.findall(
        r"^\|\s*(AT-\d{3})\s*\|",
        (ROOT / "12-testing-strategy.md").read_text(encoding="utf-8"),
        re.M,
    )
)
if len(issue_set) != len(backlog_rows):
    fail("duplicate issue IDs")
for requirement_id, columns in trace.items():
    if columns[1] != requirements[requirement_id]:
        fail(f"trace summary mismatch {requirement_id}")
    if not ids(columns[3], "MT") <= issue_set:
        fail(f"unknown issue in {requirement_id}: {ids(columns[3], 'MT')-issue_set}")
    if not ids(columns[4], "AT") <= test_set:
        fail(f"unknown test in {requirement_id}: {ids(columns[4], 'AT')-test_set}")
for row in backlog_rows:
    referenced_requirements = ids(row["requirements"], "FR") | ids(row["requirements"], "NFR")
    if not referenced_requirements <= set(requirements):
        fail(f"unknown requirement in {row['issue_id']}: {referenced_requirements-set(requirements)}")
    if not ids(row["acceptance_tests"], "AT") <= test_set:
        fail(f"unknown test in {row['issue_id']}: {ids(row['acceptance_tests'], 'AT')-test_set}")

# Version/toolchain baselines.
version = json.loads((ROOT / "DESIGN_VERSION.json").read_text(encoding="utf-8"))
if version.get("designRevision") != "4.0":
    fail("revision is not 4.0")
if version.get("securityProfile") != "private-v1-hardened":
    fail("security profile mismatch")
pyproject = tomllib.loads((ROOT / "python/pyproject.toml").read_text(encoding="utf-8"))
if pyproject["project"]["requires-python"] != ">=3.13,<3.14":
    fail("Python baseline mismatch")
if pyproject["project"]["version"] != "0.1.0":
    fail("worker version mismatch")
lock_path = ROOT / "python/uv.lock"
if not lock_path.is_file():
    fail("python/uv.lock is required")
else:
    lock_text = lock_path.read_text(encoding="utf-8")
    internal_markers = ("internal.api." + "openai", "applied-" + "caas")
    if any(marker in lock_text for marker in internal_markers):
        fail("uv.lock contains an internal package mirror URL")
    if 'source = { registry = "https://pypi.org/simple" }' not in lock_text:
        fail("uv.lock is not normalized to the approved public index")

# Compile Python and PyInstaller spec.
for source in (ROOT / "python").rglob("*.py"):
    try:
        compile(source.read_text(encoding="utf-8"), str(source), "exec")
    except SyntaxError as exc:
        fail(f"Python syntax {source.relative_to(ROOT)}: {exc}")
for source in (ROOT / "python").glob("*.spec"):
    try:
        compile(source.read_text(encoding="utf-8"), str(source), "exec")
    except SyntaxError as exc:
        fail(f"PyInstaller spec syntax {source.relative_to(ROOT)}: {exc}")

# Canonical enum registry alignment.
enums = json.loads((ROOT / "contracts/enum-registry-v1.json").read_text(encoding="utf-8"))
analysis_schema = json.loads(
    (ROOT / "contracts/analysis-result-v1.schema.json").read_text(encoding="utf-8")
)
download_schema = json.loads(
    (ROOT / "contracts/download-plan-v1.schema.json").read_text(encoding="utf-8")
)
if analysis_schema["$defs"]["stageRun"]["properties"]["analyzer"]["enum"] != enums[
    "analysisStages"
]:
    fail("analysis stage enum differs from canonical registry")
if download_schema["properties"]["engine"]["enum"] != enums["downloadEngines"]:
    fail("download engine enum differs from canonical registry")
if analysis_schema["$defs"]["format"]["properties"]["trackKind"]["enum"] != enums[
    "mediaTrackKinds"
]:
    fail("media track kind enum differs from canonical registry")
if download_schema["$defs"]["track"]["properties"]["trackKind"]["enum"] != enums[
    "downloadTrackKinds"
]:
    fail("download track kind enum differs from canonical registry")
if analysis_schema["properties"]["protectionStatus"]["enum"] != enums[
    "protectionStatuses"
]:
    fail("protection status enum differs from canonical registry")
if "freshSourcePolicy" not in download_schema["required"]:
    fail("freshSourcePolicy is not mandatory")
worker_execution_schema = json.loads(
    (ROOT / "contracts/worker-execution-v1.schema.json").read_text(encoding="utf-8")
)
if "rootDirectory" in json.dumps(worker_execution_schema):
    fail("worker execution contract exposes final output root")

# Toolchain lock semantics.
toolchain = json.loads((ROOT / "config/toolchain-lock.example.json").read_text(encoding="utf-8"))
expected_tools = {
    "python-worker": ("managed-worker", "directory-manifest"),
    "ffmpeg": ("native-tool", "file"),
    "ffprobe": ("native-tool", "file"),
    "chromium": ("browser", "directory-manifest"),
    "uv": ("build-tool", "file"),
}
actual_tools = {entry["id"]: entry for entry in toolchain["tools"]}
if set(actual_tools) != set(expected_tools) or len(toolchain["tools"]) != len(actual_tools):
    fail("toolchain must contain exactly one required private-v1 tool entry")
for tool_id, (kind, scope) in expected_tools.items():
    entry = actual_tools.get(tool_id)
    if not entry:
        continue
    if entry["kind"] != kind or entry["integrity"]["scope"] != scope:
        fail(f"toolchain kind/scope mismatch for {tool_id}")
if actual_tools.get("uv", {}).get("version") != "0.10.0":
    fail("uv version is not pinned to 0.10.0")

# Bootstrap/build invariants.
bootstrap = (ROOT / "scripts/bootstrap-repository.ps1").read_text(encoding="utf-8")
for invariant in (
    "PowerShell 7.4",
    "MediaTrace.PythonBridge'; Template = 'classlib'; Framework = 'net10.0-windows'",
    "MediaTrace.Downloads'; Template = 'classlib'; Framework = 'net10.0-windows'",
    "--format",
    "slnx",
    "foreach ($directory in @('python'",
):
    if invariant not in bootstrap:
        fail(f"bootstrap invariant missing: {invariant}")
if "Get-ChildItem $bundleRoot -Force | ForEach-Object" in bootstrap:
    fail("bootstrap still duplicates the entire design bundle")
build_script = (ROOT / "scripts/build-python-worker.ps1").read_text(encoding="utf-8")
for invariant in (
    "PowerShell 7.4",
    "uv 0.10.0",
    "UV_NO_BUILD",
    "--no-install-project",
    "MediaTrace.Worker.spec",
    "smoke-test-packaged-worker.py",
    "Invoke-Uv -Arguments",
):
    if invariant not in build_script:
        fail(f"Python build invariant missing: {invariant}")
for forbidden in ("EnableYoutubeEjs", "yt-dlp-ejs", "deno.exe"):
    if forbidden in build_script:
        fail(f"private-v1 build script contains forbidden runtime: {forbidden}")

# Security source invariants.
source_text = "\n".join(
    path.read_text(encoding="utf-8")
    for path in (ROOT / "python/src/mediatrace_worker").rglob("*.py")
)
for invariant in (
    'YTDLP_NO_PLUGINS"] = "1"',
    "trust_env=False",
    '"accept_downloads": False',
    '"chromium_sandbox": True',
    "build_protocol_whitelist",
    "_read_exactly",
    "packageMetadataSha256",
):
    if invariant not in source_text:
        fail(f"security source invariant missing: {invariant}")
for forbidden in ("import pluggy", "yt_dlp_ejs", "subprocess.run(shell=True", "eval("):
    if forbidden in source_text:
        fail(f"forbidden private-v1 source pattern: {forbidden}")
if re.search(r"(?m)^\s*exec\(", source_text):
    fail("forbidden private-v1 source pattern: direct exec(")
critical_dependencies = {
    "yt-dlp",
    "streamlink",
    "playwright",
    "m3u8",
    "httpx[http2,brotli,zstd]",
    "truststore",
    "selectolax",
    "lxml",
    "defusedxml",
    "isodate",
    "jmespath",
    "rapidfuzz",
    "tenacity",
    "ijson",
    "aiofiles",
}
dependency_names = {
    re.split(r"[<>=!~ ]", item, maxsplit=1)[0].casefold()
    for item in pyproject["project"]["dependencies"]
}
if not critical_dependencies <= dependency_names:
    fail(f"missing critical Python dependencies: {sorted(critical_dependencies-dependency_names)}")
if {"pluggy", "yt-dlp-ejs"} & dependency_names:
    fail("private-v1 pyproject contains external plugin/EJS dependency")

# Appsettings secure constants.
appsettings = json.loads((ROOT / "config/appsettings.example.json").read_text(encoding="utf-8"))
secure_expected = {
    ("Browser", "DefaultProfileMode"): "Ephemeral",
    ("Browser", "AcceptDownloads"): False,
    ("Browser", "ChromiumSandbox"): True,
    ("Security", "DisableYtDlpPlugins"): True,
    ("Security", "AllowExternalPythonPlugins"): False,
    ("Security", "EnableDeno"): False,
    ("Security", "WorkerWritesFinalDestination"): False,
    ("Network", "TrustEnvironmentProxy"): False,
}
for (section, key), expected in secure_expected.items():
    if appsettings.get(section, {}).get(key) != expected:
        fail(f"secure appsetting mismatch: {section}.{key}")

# Local document references.
for markdown in ROOT.rglob("*.md"):
    for target in re.findall(r"`([^`\n]+)`", markdown.read_text(encoding="utf-8")):
        target = target.strip().replace("\\", "/")
        if any(character.isspace() for character in target) or target.startswith(
            ("http:", "https:", "FR-", "NFR-", "AT-", "MT-", "D:/", "%")
        ):
            continue
        if any(
            target.endswith(extension)
            for extension in (
                ".md",
                ".json",
                ".sql",
                ".csv",
                ".mmd",
                ".ps1",
                ".py",
                ".toml",
                ".props",
                ".config",
                ".slnx",
                ".lock",
            )
        ):
            allowed = {
                "packages.lock.json",
                "IMPLEMENTATION_STATUS.md",
                "MediaTrace.slnx",
                "config/toolchain-lock.json",
                "sbom-dotnet.cdx.json",
                "sbom-python.cdx.json",
                "sbom-binaries.cdx.json",
                "THIRD_PARTY_NOTICES.txt",
                "dependency-inventory.json",
            }
            if "*" in target or target.startswith("NNNN_"):
                continue
            candidates = [(markdown.parent / target).resolve(), (ROOT / target).resolve()]
            if "/" not in target:
                candidates.extend(ROOT.rglob(target))
            generated = {"fixtures-manifest.json"}
            if not any(candidate.exists() for candidate in candidates) and target not in allowed and target not in generated:
                fail(f"missing reference {markdown.relative_to(ROOT)}: {target}")

# Text/control and bundle hygiene.
for path in ROOT.rglob("*"):
    if not path.is_file() or path.name == "BUNDLE_MANIFEST.json":
        continue
    try:
        content = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        continue
    if any(ord(character) < 32 and character not in "\n\r\t" for character in content):
        fail(f"control character in {path.relative_to(ROOT)}")
    if any(marker in content for marker in ("internal.api." + "openai", "applied-" + "caas")):
        fail(f"internal environment reference in {path.relative_to(ROOT)}")
for path in ROOT.rglob("*"):
    if any(part in {".pytest_cache", ".ruff_cache", "__pycache__", ".venv", "dist", "build"} for part in path.parts):
        fail(f"transient artifact included: {path.relative_to(ROOT)}")
for required in (
    "python/MediaTrace.Worker.spec",
    "python/uv.lock",
    "35-python-adapter-implementation-blueprint.md",
    "36-runtime-compatibility-matrix.md",
    "37-optional-python-capability-packs.md",
    "scripts/smoke-test-packaged-worker.py",
    "scripts/export-python-inventory.py",
    "contracts/enum-registry-v1.json",
    "contracts/worker-execution-v1.schema.json",
):
    if not (ROOT / required).is_file():
        fail(f"missing required private-v1 artifact {required}")

# Manifest.
manifest_path = ROOT / "BUNDLE_MANIFEST.json"
if manifest_path.exists():
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    actual = bundle_files()
    declared = {entry["path"]: entry for entry in manifest["files"]}
    if set(actual) != set(declared):
        fail(f"manifest path mismatch missing={set(actual)-set(declared)} extra={set(declared)-set(actual)}")
    # Only hash-check paths declared in the manifest - a path mismatch (reported above)
    # already covers anything missing/extra; indexing declared[relative] for a path
    # that isn't in it would raise instead of reporting a clean failure list.
    for relative, path in actual.items():
        if relative not in declared:
            continue
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest != declared[relative]["sha256"]:
            fail(f"manifest hash mismatch {relative}")
else:
    fail("missing manifest")

if errors:
    print("DESIGN VALIDATION FAILED")
    for error in errors:
        print("-", error)
    sys.exit(1)
print("DESIGN VALIDATION PASSED")
print(f"Requirements: {len(requirements)}")
print(f"Backlog issues: {len(backlog_rows)}")
print(f"Acceptance tests: {len(test_set)}")
print(f"Files: {len([path for path in ROOT.rglob('*') if path.is_file()])}")
