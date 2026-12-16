import pytest


@pytest.fixture
def a330(manager_client):
    """Aircraft A330 with ATA 21."""
    manager_client.post("/api/master/aircraft-types", json={"code": "A330", "name": "Airbus A330"})
    manager_client.post("/api/master/ata-chapters", json={"aircraft_type": "A330", "code": "21", "name": "Air Conditioning"})


def test_create_and_list_aircraft(manager_client):
    response = manager_client.post("/api/master/aircraft-types", json={"code": " a320 ", "name": " Airbus A320 "})
    assert response.status_code == 201
    assert response.json() == {"id": 1, "code": "A320", "name": "Airbus A320", "is_active": True,
                               "aircraft_type": None, "ata_chapter": None}
    assert [i["code"] for i in manager_client.get("/api/master/aircraft-types").json()] == ["A320"]


def test_ata_chapter_belongs_to_aircraft(manager_client, a330):
    manager_client.post("/api/master/aircraft-types", json={"code": "B777", "name": "Boeing 777"})
    # the same ATA code may exist for another aircraft
    response = manager_client.post("/api/master/ata-chapters", json={"aircraft_type": "B777", "code": "21", "name": "AC"})
    assert response.status_code == 201
    assert response.json()["aircraft_type"] == "B777"
    # ...but not twice for the same aircraft
    again = manager_client.post("/api/master/ata-chapters", json={"aircraft_type": "A330", "code": "21", "name": "Again"})
    assert again.status_code == 409

    a330_list = manager_client.get("/api/master/ata-chapters?aircraft_type=A330").json()
    assert [(i["aircraft_type"], i["code"]) for i in a330_list] == [("A330", "21")]
    assert len(manager_client.get("/api/master/ata-chapters").json()) == 2


@pytest.mark.parametrize("body", [
    {"code": "21", "name": "No aircraft"},
    {"aircraft_type": "XXXX", "code": "21", "name": "Unknown aircraft"},
])
def test_ata_chapter_needs_valid_aircraft(manager_client, a330, body):
    assert manager_client.post("/api/master/ata-chapters", json=body).status_code == 422


def test_missing_aircraft_has_clear_message(manager_client, a330):
    response = manager_client.post("/api/master/ata-chapters", json={"code": "21", "name": "No aircraft"})
    assert response.json()["message"] == "Choose the aircraft type first"


def test_sub_chapter_belongs_to_ata_chapter(manager_client, a330):
    body = {"aircraft_type": "A330", "ata_chapter": "21", "code": "21-50", "name": "Cooling"}
    response = manager_client.post("/api/master/ata-sub-chapters", json=body)
    assert response.status_code == 201
    assert (response.json()["aircraft_type"], response.json()["ata_chapter"]) == ("A330", "21")
    assert manager_client.post("/api/master/ata-sub-chapters", json=body).status_code == 409

    # the ATA chapter must exist for that aircraft
    wrong = {"aircraft_type": "A330", "ata_chapter": "22", "code": "22-10", "name": "X"}
    assert manager_client.post("/api/master/ata-sub-chapters", json=wrong).status_code == 422

    listed = manager_client.get("/api/master/ata-sub-chapters?aircraft_type=A330&ata_chapter=21").json()
    assert [i["code"] for i in listed] == ["21-50"]
    assert manager_client.get("/api/master/ata-sub-chapters?aircraft_type=A330&ata_chapter=99").json() == []


@pytest.mark.parametrize("code", ["A 320", "", "A320!", "A/320"])
def test_invalid_code_rejected(manager_client, code):
    response = manager_client.post("/api/master/aircraft-types", json={"code": code, "name": "X"})
    assert response.status_code == 422


def test_deactivate_hides_from_default_list(manager_client, a330):
    item = manager_client.get("/api/master/ata-chapters").json()[0]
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
    assert examiner_client.post("/api/master/aircraft-types", json={"code": "B1", "name": "X"}).status_code == 403
    assert examiner_client.put("/api/master/ata-chapters/1", json={"name": "X"}).status_code == 403


def test_requires_login(client):
    assert client.get("/api/master/ata-chapters").status_code == 401
