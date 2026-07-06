def test_app_starts_without_provider_keys(app_client):
    client, _ = app_client

    assert client.get("/health").status_code == 200
    assert client.get("/").status_code == 200
