import pytest

TYPES = ["aircraft-types", "ata-chapters"]


@pytest.mark.parametrize("master_type", TYPES)
def test_create_and_list(manager_client, master_type):
    response = manager_client.post(f"/api/master/{master_type}", json={"code": " a320 ", "name": " Airbus A320 "})
    assert response.status_code == 201
    assert response.json() == {"id": 1, "code": "A320", "name": "Airbus A320", "is_active": True}
    assert [i["code"] for i in manager_client.get(f"/api/master/{master_type}").json()] == ["A320"]


def test_duplicate_code_rejected(manager_client):
    manager_client.post("/api/master/ata-chapters", json={"code": "B1", "name": "Category B1"})
    response = manager_client.post("/api/master/ata-chapters", json={"code": "b1", "name": "Again"})
    assert response.status_code == 409
    assert response.json()["code"] == "CONFLICT"


@pytest.mark.parametrize("code", ["A 320", "", "A320!", "A/320"])
def test_invalid_code_rejected(manager_client, code):
    response = manager_client.post("/api/master/aircraft-types", json={"code": code, "name": "X"})
    assert response.status_code == 422


def test_deactivate_hides_from_default_list(manager_client):
    item = manager_client.post("/api/master/ata-chapters", json={"code": "21", "name": "Air Conditioning"}).json()
    response = manager_client.put(f"/api/master/ata-chapters/{item['id']}", json={"is_active": False, "name": "AC"})
    assert response.json()["is_active"] is False
    assert response.json()["code"] == "21"  # code never changes
    assert manager_client.get("/api/master/ata-chapters").json() == []
    assert len(manager_client.get("/api/master/ata-chapters?active_only=false").json()) == 1


def test_unknown_type_is_404(manager_client):
    assert manager_client.get("/api/master/colors").status_code == 404
    assert manager_client.get("/api/master/levels").status_code == 404  # levels are fixed, not master data


def test_examiner_can_read_but_not_write(examiner_client):
    assert examiner_client.get("/api/master/ata-chapters").status_code == 200
    assert examiner_client.post("/api/master/ata-chapters", json={"code": "B1", "name": "X"}).status_code == 403
    assert examiner_client.put("/api/master/ata-chapters/1", json={"name": "X"}).status_code == 403


def test_requires_login(client):
    assert client.get("/api/master/ata-chapters").status_code == 401
