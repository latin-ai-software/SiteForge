import argparse
import platform
import shutil
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
SUPPORTED_RIDS = {
    "linux-arm64",
    "linux-x64",
    "osx-arm64",
    "osx-x64",
    "win-arm64",
    "win-x64",
}


def current_runtime_identifier():
    system = platform.system().lower()
    operating_system = {
        "darwin": "osx",
        "linux": "linux",
        "windows": "win",
    }.get(system)
    if operating_system is None:
        raise ValueError(f"Unsupported operating system: {system}")

    machine = platform.machine().lower()
    architecture = {
        "amd64": "x64",
        "aarch64": "arm64",
        "arm64": "arm64",
        "x86_64": "x64",
    }.get(machine)
    if architecture is None:
        raise ValueError(f"Unsupported processor architecture: {machine}")
    return f"{operating_system}-{architecture}"


def build_projects(runtime_identifier, configuration):
    dotnet = shutil.which("dotnet")
    if dotnet is None:
        raise RuntimeError(".NET SDK was not found on PATH.")

    projects = sorted((ROOT / "dotnet").rglob("*.csproj"))
    if not projects:
        raise RuntimeError(f"No .NET projects were found under {ROOT / 'dotnet'}.")

    for project in projects:
        relative_project = project.relative_to(ROOT)
        command = [
            dotnet,
            "build",
            str(relative_project),
            "--configuration",
            configuration,
            "--runtime",
            runtime_identifier,
            "--self-contained",
            "false",
        ]
        print(f"Building {relative_project} for {runtime_identifier}...", flush=True)
        result = subprocess.run(command, cwd=ROOT, check=False)
        if result.returncode:
            return result.returncode
    return 0


def main():
    parser = argparse.ArgumentParser(description="Build all .NET projects for a runtime identifier.")
    parser.add_argument("--platform", choices=sorted(SUPPORTED_RIDS), default=None)
    parser.add_argument("--configuration", default="Release")
    args = parser.parse_args()

    try:
        runtime_identifier = args.platform or current_runtime_identifier()
        return build_projects(runtime_identifier, args.configuration)
    except (OSError, RuntimeError, ValueError) as error:
        print(f".NET build failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
