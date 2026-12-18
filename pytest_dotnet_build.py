import os
import subprocess
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parent


def pytest_sessionstart(session):
    if os.environ.get("SITEFORGE_DOTNET_BUILD_DONE", "").lower() == "true":
        return

    build_script = ROOT / "scripts" / "dotnet_build.py"
    result = subprocess.run(
        [sys.executable, str(build_script), "--configuration", "Release"],
        cwd=ROOT,
        check=False,
    )
    if result.returncode:
        raise pytest.UsageError(
            "The .NET project build failed before Python tests could start."
        )
