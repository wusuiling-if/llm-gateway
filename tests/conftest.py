import importlib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


PROVIDER_ENV_VARS = (
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "GOOGLE_API_KEY",
    "DEEPSEEK_API_KEY",
)


@pytest.fixture
def app_client(tmp_path, monkeypatch):
    for name in PROVIDER_ENV_VARS:
        monkeypatch.delenv(name, raising=False)

    config_path = tmp_path / "config.yaml"
    config_path.write_text(Path("config.yaml").read_text())
    monkeypatch.setenv("GATEWAY_CONFIG", str(config_path))
    monkeypatch.chdir(tmp_path)

    import src.config
    import src.store

    importlib.reload(src.config)
    importlib.reload(src.store)

    admin_key = "gw-test-admin-key"
    monkeypatch.setattr(
        src.store,
        "generate_key",
        lambda: (admin_key, admin_key[:12]),
    )

    import src.main

    importlib.reload(src.main)

    with TestClient(src.main.app) as client:
        yield client, admin_key
