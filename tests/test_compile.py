from scripts.compile import ROOT, collect_payload_files


def test_payload_contains_application_code_and_assets_without_runtime_data():
    files = {
        path.relative_to(ROOT).as_posix()
        for path in collect_payload_files("linux-x64")
    }

    assert "app.py" in files
    assert "lib/data/sophia_db.py" in files
    assert "static/theme.css" in files
    assert "templates/base.html" in files
    assert "translations/messages.en-US.yaml" in files
    assert "designs/classic-2000s/design.json" in files
    assert "designs/classic-2000s/templates/home.html" in files
    assert not any(path.startswith("designs/newspaper/") for path in files)
    assert not any(path.startswith("designs/terminal/") for path in files)
    assert not any(path.startswith("data/") for path in files)
    assert not any(path.startswith("static/uploads/") for path in files)
    assert not any(path.endswith((".db", ".key", ".log", ".sqlite", ".sqlite3")) for path in files)


def test_windows_x64_payload_includes_its_bundled_database_server():
    files = {
        path.relative_to(ROOT).as_posix()
        for path in collect_payload_files("win-x64")
    }

    assert "vendor/SophiaDB/sophiaDB-windows-amd64.exe" in files
