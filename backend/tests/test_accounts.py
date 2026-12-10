def test_manager_creates_examiner(manager_client):
    response = manager_client.post("/api/accounts", json={"id_number": " E100 ", "name": " New Examiner "})
    assert response.status_code == 201
    body = response.json()
    assert body["id_number"] == "E100"
    assert body["name"] == "New Examiner"
    assert body["role"] == "examiner"
    assert body["is_active"] is True
    assert "password_hash" not in body


def test_new_examiner_can_login(manager_client):
    manager_client.post("/api/accounts", json={"id_number": "E100", "name": "New Examiner"})
    manager_client.post("/api/auth/logout")
    assert manager_client.post("/api/auth/login", json={"id_number": "E100"}).status_code == 200


def test_duplicate_id_number_rejected(manager_client, examiner):
    response = manager_client.post("/api/accounts", json={"id_number": "E001", "name": "Copy"})
    assert response.status_code == 409
    assert response.json()["code"] == "CONFLICT"


def test_empty_fields_rejected(manager_client):
    response = manager_client.post("/api/accounts", json={"id_number": "  ", "name": "X"})
    assert response.status_code == 422
    assert response.json()["code"] == "VALIDATION_ERROR"


def test_list_filter_and_search(manager_client, examiner):
    all_accounts = manager_client.get("/api/accounts").json()
    assert {a["id_number"] for a in all_accounts} == {"M001", "E001"}

    examiners = manager_client.get("/api/accounts?role=examiner").json()
    assert [a["id_number"] for a in examiners] == ["E001"]

    found = manager_client.get("/api/accounts?search=examiner one").json()
    assert [a["id_number"] for a in found] == ["E001"]


def test_update_examiner(manager_client, examiner):
    response = manager_client.put(f"/api/accounts/{examiner.id}", json={"name": "Renamed", "is_active": False})
    assert response.status_code == 200
    assert response.json()["name"] == "Renamed"
    assert response.json()["is_active"] is False


def test_cannot_edit_manager_account(manager_client, manager):
    response = manager_client.put(f"/api/accounts/{manager.id}", json={"is_active": False})
    assert response.status_code == 403


def test_update_unknown_account(manager_client):
    assert manager_client.put("/api/accounts/9999", json={"name": "X"}).status_code == 404


def test_examiner_cannot_access_accounts(examiner_client):
    response = examiner_client.get("/api/accounts")
    assert response.status_code == 403
    assert response.json()["code"] == "FORBIDDEN"
    assert examiner_client.post("/api/accounts", json={"id_number": "E2", "name": "X"}).status_code == 403


def test_accounts_requires_login(client):
    assert client.get("/api/accounts").status_code == 401
