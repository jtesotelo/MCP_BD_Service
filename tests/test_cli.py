import sqlite3

import pytest
import yaml

from mcp_bd_service import __version__, config
from mcp_bd_service.cli import main


def test_version(capsys):
    with pytest.raises(SystemExit) as exit_info:
        main(["--version"])
    assert exit_info.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_sample_db_writes_database_and_catalog(tmp_path, capsys):
    target = tmp_path / "demo.db"
    main(["sample-db", str(target)])
    with sqlite3.connect(target) as conn:
        assert conn.execute("SELECT COUNT(*) FROM customers").fetchone()[0] == 120
    catalog = yaml.safe_load((tmp_path / "demo.catalog.yaml").read_text())
    assert "orders" in catalog["tables"]
    assert "DATABASE_URL" in capsys.readouterr().out


def test_catalog_init(configured, tmp_path, monkeypatch):
    out = tmp_path / "catalog.yaml"
    monkeypatch.setenv("CATALOG_PATH", str(out))
    config.reset()
    main(["catalog", "init"])
    data = yaml.safe_load(out.read_text())
    assert set(data["tables"]) >= {"customers", "orders"}
    with pytest.raises(FileExistsError):
        main(["catalog", "init"])
