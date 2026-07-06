import sqlite3


def test_models_endpoint_is_public(app_client):
    client, _ = app_client

    response = client.get("/v1/models")

    assert response.status_code == 200
    body = response.json()
    assert body["object"] == "list"
    assert any(model["id"] == "gpt-4o-mini" for model in body["data"])


def test_admin_users_requires_api_key(app_client):
    client, _ = app_client

    response = client.get("/admin/users")

    assert response.status_code == 401


def test_admin_key_can_list_users(app_client):
    client, admin_key = app_client

    response = client.get(
        "/admin/users",
        headers={"Authorization": f"Bearer {admin_key}"},
    )

    assert response.status_code == 200
    assert response.json()["data"][0]["username"] == "admin"


def test_admin_key_can_create_user(app_client):
    client, admin_key = app_client

    response = client.post(
        "/admin/users",
        headers={"Authorization": f"Bearer {admin_key}"},
        json={"username": "alice"},
    )

    assert response.status_code == 200
    assert response.json()["username"] == "alice"


def test_chat_returns_503_when_no_provider_keys_are_configured(app_client):
    client, admin_key = app_client

    response = client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {admin_key}"},
        json={
            "model": "gpt-4o-mini",
            "messages": [{"role": "user", "content": "hi"}],
        },
    )

    assert response.status_code == 503
    assert "No healthy channel available" in response.json()["detail"]


def test_failed_chat_request_is_logged_with_request_id(app_client, tmp_path):
    client, admin_key = app_client

    response = client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {admin_key}"},
        json={
            "model": "gpt-4o-mini",
            "messages": [{"role": "user", "content": "hi"}],
        },
    )

    request_id = response.headers["x-request-id"]
    assert request_id.startswith("req_")

    conn = sqlite3.connect(tmp_path / "gateway.db")
    row = conn.execute(
        """SELECT request_id, provider, model, status, error
           FROM request_logs
           ORDER BY id DESC
           LIMIT 1"""
    ).fetchone()
    conn.close()

    assert row == (
        request_id,
        "",
        "gpt-4o-mini",
        "error",
        "No healthy channel available for model 'gpt-4o-mini'",
    )
