# SiteForge
[![coverage report](https://git.latinai.de/latin-ai-software/latinmagazine/badges/main/coverage.svg)](https://git.latinai.de/latin-ai-software/latinmagazine/-/commits/main)
[![Latest Release](https://git.latinai.de/latin-ai-software/latinmagazine/-/badges/release.svg)](https://git.latinai.de/latin-ai-software/latinmagazine/-/releases)
[![pipeline status](https://git.latinai.de/latin-ai-software/latinmagazine/badges/main/pipeline.svg)](https://git.latinai.de/latin-ai-software/latinmagazine/-/commits/main)

Kundenauftrag

Website: latinai.net

Application records are stored in SophiaDB. See [docs/SOPHIADB.md](docs/SOPHIADB.md) for startup, migration, and network security details.

## ASP.NET Core gateway (incremental migration)

The optional ASP.NET Core gateway serves `/static/*` and renders the public
home page (`/`), post search (`/search`), category listings
(`/category/{category}`), and published post details (`/post/{slug}`) in C#.
The post-detail route loads approved comments with the other page data; listing
routes avoid loading the comments document. Other requests, requests with a
Flask session cookie, and setups without a completed site setup continue
through Flask.

On Windows, run `.\scripts\run_gateway.ps1` from the repository root. It starts
Flask on port 5001 and the gateway on port 5000. The gateway requires the .NET 11
runtime and SDK; set `PYTHON_BACKEND_URL` to change the Flask backend address.
Other dynamic pages and authenticated requests remain on Flask for now.

## Building a single-file executable

Run `python scripts/compile.py --platform win-x64` (or `linux-x64`,
`linux-arm64`, `osx-x64`, `osx-arm64`, or `win-arm64`) to create a self-contained
executable under `dist/`. The executable embeds the Python application sources
and assets together with the platform-specific .NET gateway. At launch it
extracts those files under the current user's application-data directory and
starts the Python backend with the active virtual environment's interpreter,
falling back to `python`/`python3` on `PATH`. Python dependencies must already
be installed in that environment.

The default runtime root is `%LOCALAPPDATA%\SiteForge\runtime` on Windows and
the corresponding user application-data directory on other platforms. Set
`--runtime-dir <path>` (or `SITEFORGE_BUNDLE_DIRECTORY`) to choose another
runtime root; application data is stored beneath its `data/` directory. The
bundle does not embed or overwrite the runtime root's `data/` directory.

For example, this listens on port 8080, loads secrets from `.env`, and passes
`--prod` to Flask:

```powershell
.\dist\SiteForge-win-x64.exe --runtime-dir "C:\SiteForge\instance" --env-file "C:\SiteForge\instance\.env" --port 8080 -- --prod
```

Pass `--env-file <path>` to load environment configuration for both the .NET
gateway and Python backend. If omitted, the runtime root's `.env` file is
loaded when present. Process environment variables take precedence over values
from the file. `SECRET_KEY` signs Flask sessions. The separate Fernet key at
`<runtime-root>/data/.encryption_key` encrypts application JSON; retain it with
the data it protects. SophiaDB also keeps its database and authentication key
under `data/`; keep the complete `data/` directory when reusing an existing
installation.

Arguments before `--` configure the gateway; for example, `--port 8080` changes
its listening port from 5000. Arguments after `--` are passed to Flask, for
example `-- --prod --port 5012` starts its private backend on port 5012 and
updates the gateway's proxy target accordingly. This also lets the executable
run alongside another service already using port 5000.

Database files, `.env`, uploads, and generated repositories are not embedded.
The `win-x64` build includes the bundled SophiaDB server; other platforms need
an externally hosted SophiaDB configured through environment variables.

Running `pytest` builds every .NET project for the current platform before
collecting tests. GitLab performs the equivalent build in an earlier CI stage.

**=== Bildnachweise ===**


- [Amboss Icons erstellt von PIXARTIST - Flaticon](https://www.flaticon.com/de/kostenlose-icons/amboss)
- [Internet Icons erstellt von srip - Flaticon](https://www.flaticon.com/de/kostenlose-icons/internet)
- [Hammer Icons erstellt von Icon Mela - Flaticon](https://www.flaticon.com/de/kostenlose-icons/hammer)

<!-- GitAds-Verify: JNNXM82VQJ25ETV3WGIAIGXPEVIFKIYX -->