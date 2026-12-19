import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lib.site_engine.constants import DEFAULT_DESIGN_ID

GATEWAY_PROJECT = ROOT / "dotnet" / "SiteForge.Gateway" / "SiteForge.Gateway.csproj"
SUPPORTED_RIDS = (
    "linux-arm64",
    "linux-x64",
    "osx-arm64",
    "osx-x64",
    "win-arm64",
    "win-x64",
)
PAYLOAD_DIRECTORIES = (
    "lib",
    "plugins",
    "static",
    "templates",
    "tools",
    "translations",
    "updater",
    "vendor/Identitas",
    "vendor/Intermediarium",
    f"designs/{DEFAULT_DESIGN_ID}",
)
PAYLOAD_FILES = (
    "app.py",
    "config.py",
    "logging_config.py",
    "_license_check.py",
)
EXCLUDED_DIRECTORIES = {
    ".git",
    "__pycache__",
}
EXCLUDED_SUFFIXES = {
    ".db",
    ".key",
    ".log",
    ".pem",
    ".pyc",
    ".pyo",
    ".sqlite",
    ".sqlite3",
}


def is_payload_file(path):
    if path.name == ".git" or path.name.startswith(".env"):
        return False
    if path.suffix.lower() in EXCLUDED_SUFFIXES:
        return False
    relative_parts = path.relative_to(ROOT).parts
    if any(part in EXCLUDED_DIRECTORIES for part in relative_parts):
        return False
    if relative_parts[0] == "data":
        return False
    if relative_parts[:2] == ("updater", "backups"):
        return False
    if relative_parts[0] == "static" and len(relative_parts) > 1:
        if relative_parts[1] in {"git", "uploads"}:
            return False
    return path.is_file() and not path.is_symlink()


def collect_payload_files(runtime_identifier):
    files = []
    for relative_directory in PAYLOAD_DIRECTORIES:
        directory = ROOT / relative_directory
        if not directory.is_dir():
            raise FileNotFoundError(f"Required application directory is missing: {directory}")
        files.extend(path for path in directory.rglob("*") if is_payload_file(path))

    for relative_file in PAYLOAD_FILES:
        path = ROOT / relative_file
        if not path.is_file():
            raise FileNotFoundError(f"Required application file is missing: {path}")
        files.append(path)

    if runtime_identifier == "win-x64":
        sophia_db = ROOT / "vendor" / "SophiaDB" / "sophiaDB-windows-amd64.exe"
        if not sophia_db.is_file():
            raise FileNotFoundError(f"Windows SophiaDB runtime is missing: {sophia_db}")
        files.append(sophia_db)

    return sorted(set(files))


def create_payload_archive(runtime_identifier, destination):
    files = collect_payload_files(runtime_identifier)
    digest = hashlib.sha256()
    for path in files:
        digest.update(path.relative_to(ROOT).as_posix().encode("utf-8"))
        with path.open("rb") as source:
            while chunk := source.read(1024 * 1024):
                digest.update(chunk)

    with zipfile.ZipFile(
        destination,
        mode="w",
        compression=zipfile.ZIP_DEFLATED,
        compresslevel=6,
    ) as archive:
        for path in files:
            archive.write(path, path.relative_to(ROOT).as_posix())
        archive.writestr(".siteforge_payload_hash", digest.hexdigest())


def publish(runtime_identifier, output_directory):
    dotnet = shutil.which("dotnet")
    if dotnet is None:
        raise RuntimeError(".NET SDK was not found on PATH.")
    if not GATEWAY_PROJECT.is_file():
        raise FileNotFoundError(f".NET gateway project is missing: {GATEWAY_PROJECT}")

    output_directory.mkdir(parents=True, exist_ok=True)
    executable_name = "SiteForge.exe" if runtime_identifier.startswith("win-") else "SiteForge"

    with tempfile.TemporaryDirectory(prefix="siteforge-publish-") as temporary_directory:
        temporary_root = Path(temporary_directory)
        payload = temporary_root / "siteforge-payload.zip"
        publish_directory = temporary_root / "publish"
        create_payload_archive(runtime_identifier, payload)

        command = [
            dotnet,
            "publish",
            str(GATEWAY_PROJECT),
            "--configuration",
            "Release",
            "--runtime",
            runtime_identifier,
            "--self-contained",
            "true",
            "--output",
            str(publish_directory),
            "-p:AssemblyName=SiteForge",
            "-p:PublishSingleFile=true",
            "-p:IncludeNativeLibrariesForSelfExtract=true",
            "-p:EnableCompressionInSingleFile=true",
            "-p:DebugType=None",
            "-p:DebugSymbols=false",
            f"-p:SiteForgePayload={payload}",
        ]
        result = subprocess.run(command, cwd=ROOT, check=False)
        if result.returncode:
            return result.returncode

        published_executable = publish_directory / executable_name
        if not published_executable.is_file():
            raise FileNotFoundError(
                f"Expected published executable was not created: {published_executable}"
            )
        destination = output_directory / f"SiteForge-{runtime_identifier}{published_executable.suffix}"
        shutil.copy2(published_executable, destination)
        if os.name != "nt":
            destination.chmod(destination.stat().st_mode | 0o111)

    print(f"Created single-file executable: {destination}")
    return 0


def main():
    parser = argparse.ArgumentParser(
        description="Publish SiteForge as a self-contained executable for a .NET runtime identifier."
    )
    parser.add_argument("--platform", required=True, choices=SUPPORTED_RIDS)
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "dist",
        help="Directory for the executable (default: repository dist directory).",
    )
    args = parser.parse_args()

    try:
        return publish(args.platform, args.output.resolve())
    except (OSError, RuntimeError, zipfile.BadZipFile) as error:
        print(f"Compilation failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
