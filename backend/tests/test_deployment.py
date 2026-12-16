import sqlite3

from backend.app import config, db
from backend.app.cli import main as cli_main
from backend.app.main import lan_addresses


def clear_backups():
    for file in config.BACKUP_DIR.glob("lms_*.db"):
        file.unlink()


def test_backup_is_a_valid_database(manager):
    clear_backups()
    backup = db.backup_database()
    assert backup.exists()
    conn = sqlite3.connect(backup)
    try:
        assert conn.execute("SELECT id_number FROM account").fetchall() == [("M001",)]
    finally:
        conn.close()  # "with sqlite3.connect()" does NOT close the file on Windows


def test_backup_keeps_only_newest(monkeypatch):
    clear_backups()
    for i in range(config.BACKUP_KEEP + 3):  # older backups with fake names
        (config.BACKUP_DIR / f"lms_20200101_0000{i:02d}.db").write_bytes(b"")
    db.backup_database()
    backups = sorted(config.BACKUP_DIR.glob("lms_*.db"))
    assert len(backups) == config.BACKUP_KEEP
    assert "lms_20200101_000000.db" not in [b.name for b in backups]  # oldest removed


def test_server_start_makes_backup(client):
    # the "client" fixture starts the app; startup makes a backup
    assert list(config.BACKUP_DIR.glob("lms_*.db"))


def test_cli_backup_command(capsys):
    cli_main(["backup"])
    assert "Backup saved" in capsys.readouterr().out


def test_lan_addresses_never_loopback():
    assert all(not ip.startswith("127.") for ip in lan_addresses())


def test_pages_and_static_files_are_revalidated(client):
    """Browsers must re-check pages/CSS/JS on every load, otherwise after an
    update they keep showing a cached old version (mixed old/new UI)."""
    for url in ("/login.html", "/static/css/app.css", "/static/js/api.js"):
        response = client.get(url)
        assert response.status_code == 200, url
        assert response.headers.get("cache-control") == "no-cache", url


def test_server_url_hides_the_default_port(monkeypatch):
    from backend.app.presence import server_url

    monkeypatch.setattr(config, "PORT", 80)
    assert server_url("192.168.1.10") == "http://192.168.1.10"
    monkeypatch.setattr(config, "PORT", 8000)
    assert server_url("192.168.1.10") == "http://192.168.1.10:8000"


def test_default_port_is_80():
    assert config.PORT == 80  # short address: http://<server-ip> (no ":8000")


def test_api_endpoints_are_not_async():
    """Every API endpoint is a plain `def`: FastAPI then runs it in a worker thread. An `async def`
    endpoint runs on the server's single event loop, so its blocking work (SQLite, openpyxl,
    Pillow, writing a 200 MB upload) would freeze every other computer, e.g. students saving
    answers during an exam."""
    import importlib
    import inspect
    import pkgutil

    from fastapi.routing import APIRoute

    from backend.app import routers

    endpoints = []
    for module_info in pkgutil.iter_modules(routers.__path__):
        module = importlib.import_module(f"{routers.__name__}.{module_info.name}")
        endpoints += [route for route in module.router.routes if isinstance(route, APIRoute)]
    assert len(endpoints) > 50  # all routers were found
    assert [route.path for route in endpoints if inspect.iscoroutinefunction(route.endpoint)] == []
