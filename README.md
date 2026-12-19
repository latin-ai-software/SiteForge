# SiteForge
[![coverage report](https://git.latinai.de/latin-ai-software/latinmagazine/badges/main/coverage.svg)](https://git.latinai.de/latin-ai-software/latinmagazine/-/commits/main)
[![Latest Release](https://git.latinai.de/latin-ai-software/latinmagazine/-/badges/release.svg)](https://git.latinai.de/latin-ai-software/latinmagazine/-/releases)
[![pipeline status](https://git.latinai.de/latin-ai-software/latinmagazine/badges/main/pipeline.svg)](https://git.latinai.de/latin-ai-software/latinmagazine/-/commits/main)

Kundenauftrag

Website: latinai.net

## Bare-metal website engine

SiteForge separates CMS data from public design. The CMS owns posts, users,
media, comments, and system state. A design package owns the public templates,
CSS, JavaScript, and assets.

The built-in `classic-2000s` design is deliberately simple: system fonts,
visible borders, basic navigation, and modest 2000s-era page structure. It is
the default public design and is stored in `designs/classic-2000s/`.

The `terminal` design demonstrates that a package can use an entirely different
structure and interaction language. It uses a monospaced command-line layout,
custom navigation labels, and the same public page context without application
code changes.

A design package contains:

- `design.json` with its ID, name, version, description, templates, and static
  directory;
- a `templates/` directory for public page templates;
- a `static/` directory for CSS, JavaScript, and assets.

The design manifest declares its admin stylesheet. The active design's admin
stylesheet is loaded by the CMS shell and post editor, so switching designs
changes the public site and the administration UI together. The manifest also
defines template paths and the static-directory name, so a design can use a
different package layout without application code changes.

The `newspaper` package demonstrates manifest-driven paths: it keeps templates
under `pages/`, assets under `assets/`, and names its admin stylesheet
`cms.css`. The engine reads those paths from `design.json`; it does not assume
the package's folder layout.

The active design is stored in `data/site_engine.json`. Existing
`data/settings.json` files remain supported as a migration source. The Website
> Design administration page switches between valid installed design packages;
it does not expose a list of visual presets.

The same page also exposes the public engine configuration as JSON. It controls
custom navigation, homepage module order, enabled public features, robots and
sitemap behavior, analytics, metadata, and footer text. Designs receive this
configuration through the public page context; they do not read application
files or database documents directly.

Application records are stored in SophiaDB. See [docs/SOPHIADB.md](docs/SOPHIADB.md) for startup, migration, and network security details.

## ASP.NET Core application host

The ASP.NET Core host is the primary front door for public traffic. It serves
`/static/*` and proxies public pages and application routes to Flask. Flask
renders public pages through the active design package. The host exposes
`/health` for liveness and `/ready` for Flask backend readiness.

On Windows, run `.\scripts\run_gateway.ps1` from the repository root. It starts
Flask on port 5001 and the host on port 5000. The host requires the .NET 11
runtime and SDK; set `PYTHON_BACKEND_URL` to change the Flask backend address.
Dynamic pages, authenticated requests, and application administration remain on
Flask.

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