#!/usr/bin/env python3
import os
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from lib.application import create_app


def main():
    application = create_app()
    port = int(os.environ.get("PORT", "5000"))
    host = os.environ.get("HOST", "0.0.0.0")
    application.run(
        host=host,
        port=port,
        debug=application.config["DEBUG"],
    )


if __name__ == "__main__":
    main()