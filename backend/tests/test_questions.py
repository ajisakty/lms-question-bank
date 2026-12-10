import io
import itertools

import pytest
from PIL import Image

from backend.app import config
from backend.app.models import Account, AircraftType, AtaChapter, Role

from .conftest import MANAGER_PASSWORD, login


# ---------- fixtures & helpers ----------

@pytest.fixture(autouse=True)
def master_data(session):
    session.add_all([
        AircraftType(code="A320", name="Airbus A320"),
        AircraftType(code="B737", name="Boeing 737"),
        AtaChapter(code="21", name="Air Conditioning"),
        AtaChapter(code="OLD", name="Old chapter", is_active=False),
    ])
    session.commit()


@pytest.fixture
def other_examiner(session):
    account = Account(id_number="E002", name="Examiner Two", role=Role.examiner)
    session.add(account)
    session.commit()
    session.refresh(account)
    return account


_code_counter = itertools.count(1)


def payload(**changes):
    data = {
        "code": f"Q-{next(_code_counter):04d}",  # unique by default
        "question_text": "What is the main function of the pack?",
        "options": {"A": "Cooling", "B": "Heating", "C": "Lighting"},
        "correct_answer": "A",
        "aircraft_type": "A320",
        "ata_chapter": "21",
        "level": 1,
    }
    data.update(changes)
    return data


def create(client, **changes):
    response = client.post("/api/questions", json=payload(**changes))
    assert response.status_code == 201, response.text
    return response.json()


def as_manager(client, manager):
    login(client, manager.id_number, MANAGER_PASSWORD)


def as_examiner(client, account):
    login(client, account.id_number)


def png_bytes(size=(10, 10)):
    buffer = io.BytesIO()
    Image.new("RGB", size, "red").save(buffer, format="PNG")
    return buffer.getvalue()


def upload(client, question_id, data, filename="photo.png"):
    return client.post(f"/api/questions/{question_id}/image", files={"file": (filename, data, "image/png")})


def actions(client, question_id):
    return [entry["action"] for entry in client.get(f"/api/questions/{question_id}/log").json()]


# ---------- create ----------

def test_create_question(examiner_client, examiner):
    q = create(examiner_client, code="  A320-21-B1-001 ")
    assert q["code"] == "A320-21-B1-001"
    assert q["status"] == "draft"
    assert q["source"] == "manual"
    assert q["option_count"] == 3
    assert q["created_by"] == examiner.id
    assert q["created_by_name"] == "Examiner One"
    assert q["image_url"] is None

    log = examiner_client.get(f"/api/questions/{q['id']}/log").json()
    assert len(log) == 1
    assert log[0]["action"] == "create"
    assert log[0]["data_before"] is None
    assert log[0]["data_after"]["code"] == "A320-21-B1-001"
    assert log[0]["performed_by"] == {"id": examiner.id, "name": "Examiner One"}


# ---------- question code (typed manually) ----------

def test_code_is_required(examiner_client):
    for code in ("", "   ", "X" * 51):
        response = examiner_client.post("/api/questions", json=payload(code=code))
        assert response.status_code == 422


def test_code_must_be_unique(client, examiner, other_examiner):
    as_examiner(client, examiner)
    create(client, code="DUP-1")
    as_examiner(client, other_examiner)  # unique across ALL examiners
    response = client.post("/api/questions", json=payload(code="DUP-1"))
    assert response.status_code == 409
    assert response.json()["code"] == "CONFLICT"


def test_code_of_retired_question_can_be_reused(client, examiner, manager):
    as_examiner(client, examiner)
    old = create(client, code="REUSE-1")
    as_manager(client, manager)
    client.put(f"/api/questions/{old['id']}/approve")
    client.put(f"/api/questions/{old['id']}/retire")
    as_examiner(client, examiner)
    assert create(client, code="REUSE-1")["code"] == "REUSE-1"


def test_edit_code(examiner_client):
    create(examiner_client, code="TAKEN")
    q = create(examiner_client, code="MINE")
    assert examiner_client.put(f"/api/questions/{q['id']}", json=payload(code="MINE")).status_code == 200
    assert examiner_client.put(f"/api/questions/{q['id']}", json=payload(code="TAKEN")).status_code == 409
    assert examiner_client.put(f"/api/questions/{q['id']}", json=payload(code="NEW-CODE")).json()["code"] == "NEW-CODE"


def test_four_options_and_lowercase_answer(examiner_client):
    q = create(examiner_client, options={"A": "1", "B": "2", "C": "3", "D": "4"}, correct_answer="d")
    assert q["option_count"] == 4
    assert q["correct_answer"] == "D"


@pytest.mark.parametrize("changes", [
    {"question_text": "   "},
    {"options": {"A": "1", "B": "2"}},
    {"options": {"A": "1", "B": "2", "D": "3"}},
    {"options": {"A": "1", "B": "2", "C": "3", "D": "4", "E": "5"}},
    {"options": {"A": "1", "B": " ", "C": "3"}},
    {"options": {"A": "Same", "B": "same", "C": "3"}},
    {"correct_answer": "D"},
    {"aircraft_type": "XXXX"},
    {"ata_chapter": "OLD"},  # inactive master data
])
def test_invalid_input_rejected(examiner_client, changes):
    response = examiner_client.post("/api/questions", json=payload(**changes))
    assert response.status_code == 422
    assert response.json()["code"] == "VALIDATION_ERROR"


def test_manager_cannot_create(manager_client):
    assert manager_client.post("/api/questions", json=payload()).status_code == 403


# ---------- list & detail ----------

def test_examiner_sees_only_own_questions(client, examiner, other_examiner, manager):
    as_examiner(client, examiner)
    mine = create(client)
    as_examiner(client, other_examiner)
    create(client)

    result = client.get(f"/api/questions?created_by={examiner.id}").json()
    assert result["total"] == 1  # created_by is ignored for examiners
    assert client.get(f"/api/questions/{mine['id']}").status_code == 403
    assert client.get(f"/api/questions/{mine['id']}/log").status_code == 403

    as_manager(client, manager)
    assert client.get("/api/questions").json()["total"] == 2
    assert client.get(f"/api/questions?created_by={examiner.id}").json()["total"] == 1


def test_filters_search_and_pagination(examiner_client):
    for i in range(5):
        create(examiner_client, code=f"A320-21-B1-00{i + 1}", question_text=f"Question number {i}")
    create(examiner_client, aircraft_type="B737", question_text="Boeing question")

    page = examiner_client.get("/api/questions?page=2&page_size=2").json()
    assert page["total"] == 6
    assert page["page"] == 2
    assert len(page["items"]) == 2

    assert examiner_client.get("/api/questions?aircraft_type=B737").json()["total"] == 1
    assert examiner_client.get("/api/questions?search=boeing").json()["total"] == 1
    assert examiner_client.get("/api/questions?search=A320-21-B1-003").json()["total"] == 1
    assert examiner_client.get("/api/questions?status=approved").json()["total"] == 0
    assert examiner_client.get("/api/questions?page_size=500").status_code == 422


def test_unknown_question_is_404(examiner_client):
    assert examiner_client.get("/api/questions/999").status_code == 404


# ---------- edit ----------

def test_edit_question(examiner_client):
    q = create(examiner_client, code="EDIT-1")
    response = examiner_client.put(f"/api/questions/{q['id']}", json=payload(code="EDIT-1", question_text="Updated text"))
    assert response.status_code == 200
    assert response.json()["question_text"] == "Updated text"
    assert response.json()["code"] == "EDIT-1"

    log = examiner_client.get(f"/api/questions/{q['id']}/log").json()
    assert [e["action"] for e in log] == ["create", "update"]
    assert log[1]["data_before"]["question_text"] == "What is the main function of the pack?"
    assert log[1]["data_after"]["question_text"] == "Updated text"


def test_other_examiner_cannot_edit(client, examiner, other_examiner):
    as_examiner(client, examiner)
    q = create(client)
    as_examiner(client, other_examiner)
    assert client.put(f"/api/questions/{q['id']}", json=payload()).status_code == 403
    assert client.delete(f"/api/questions/{q['id']}").status_code == 403


# ---------- status flow ----------

def test_revision_flow(client, examiner, manager):
    as_examiner(client, examiner)
    q = create(client)

    as_manager(client, manager)
    assert client.put(f"/api/questions/{q['id']}/request-revision", json={"revision_note": "  "}).status_code == 422
    revised = client.put(f"/api/questions/{q['id']}/request-revision", json={"revision_note": "Fix option C"}).json()
    assert revised["status"] == "needs_revision"
    assert revised["revision_note"] == "Fix option C"
    # cannot approve before the examiner fixes it
    assert client.put(f"/api/questions/{q['id']}/approve").status_code == 409

    as_examiner(client, examiner)
    fixed = client.put(f"/api/questions/{q['id']}", json=payload(question_text="Fixed")).json()
    assert fixed["status"] == "draft"  # back in the review queue

    as_manager(client, manager)
    approved = client.put(f"/api/questions/{q['id']}/approve").json()
    assert approved["status"] == "approved"
    assert approved["approved_by"] == manager.id
    assert approved["approved_at"] is not None
    assert actions(client, q["id"]) == ["create", "request_revision", "update", "approve"]


def test_approved_question_is_locked(client, examiner, manager):
    as_examiner(client, examiner)
    q = create(client)
    as_manager(client, manager)
    client.put(f"/api/questions/{q['id']}/approve")
    assert client.put(f"/api/questions/{q['id']}/approve").status_code == 409
    assert client.put(f"/api/questions/{q['id']}/request-revision", json={"revision_note": "x"}).status_code == 409

    as_examiner(client, examiner)
    for response in (
        client.put(f"/api/questions/{q['id']}", json=payload()),
        client.delete(f"/api/questions/{q['id']}"),
        upload(client, q["id"], png_bytes()),
    ):
        assert response.status_code == 409
        assert response.json()["code"] == "INVALID_STATUS_TRANSITION"


def test_retire(client, examiner, manager):
    as_examiner(client, examiner)
    q = create(client)
    as_manager(client, manager)
    assert client.put(f"/api/questions/{q['id']}/retire").status_code == 409  # draft cannot be retired
    client.put(f"/api/questions/{q['id']}/approve")
    retired = client.put(f"/api/questions/{q['id']}/retire").json()
    assert retired["status"] == "retired"
    assert retired["retired_by"] == manager.id
    assert client.put(f"/api/questions/{q['id']}/retire").status_code == 409


def test_examiner_cannot_review(examiner_client):
    q = create(examiner_client)
    assert examiner_client.put(f"/api/questions/{q['id']}/approve").status_code == 403
    assert examiner_client.put(f"/api/questions/{q['id']}/request-revision", json={"revision_note": "x"}).status_code == 403
    assert examiner_client.put(f"/api/questions/{q['id']}/retire").status_code == 403


# ---------- new version ----------

def test_new_version_retires_old_on_approve(client, examiner, manager):
    as_examiner(client, examiner)
    old = create(client)
    upload(client, old["id"], png_bytes())
    old = client.get(f"/api/questions/{old['id']}").json()
    as_manager(client, manager)
    client.put(f"/api/questions/{old['id']}/approve")

    as_examiner(client, examiner)
    new = create(client, code="IGNORED", question_text="Better wording", previous_version_id=old["id"])
    assert new["code"] == old["code"]  # a new version keeps the same code
    assert new["previous_version_id"] == old["id"]
    assert new["status"] == "draft"
    assert new["image"] == old["image"]  # same image file is reused
    assert client.get(f"/api/questions/{old['id']}").json()["status"] == "approved"  # unchanged until approval

    as_manager(client, manager)
    client.put(f"/api/questions/{new['id']}/approve")
    assert client.get(f"/api/questions/{old['id']}").json()["status"] == "retired"
    assert actions(client, old["id"])[-1] == "retire"


def test_new_version_code_is_locked_and_only_one_pending(client, examiner, manager):
    as_examiner(client, examiner)
    old = create(client, code="V-1")
    as_manager(client, manager)
    client.put(f"/api/questions/{old['id']}/approve")

    as_examiner(client, examiner)
    new = create(client, previous_version_id=old["id"])
    edited = client.put(f"/api/questions/{new['id']}", json=payload(code="OTHER")).json()
    assert edited["code"] == "V-1"  # cannot be changed
    # a second pending version of the same question would clash on the code
    assert client.post("/api/questions", json=payload(previous_version_id=old["id"])).status_code == 409


def test_new_version_only_from_approved(examiner_client):
    draft = create(examiner_client)
    response = examiner_client.post("/api/questions", json=payload(previous_version_id=draft["id"]))
    assert response.status_code == 409
    assert examiner_client.post("/api/questions", json=payload(previous_version_id=999)).status_code == 404


# ---------- delete ----------

def test_delete_draft_removes_logs_and_images(examiner_client):
    q = create(examiner_client)
    upload(examiner_client, q["id"], png_bytes())
    folder = config.IMAGE_DIR / str(q["id"])
    assert folder.exists()

    assert examiner_client.delete(f"/api/questions/{q['id']}").status_code == 204
    assert examiner_client.get(f"/api/questions/{q['id']}").status_code == 404
    assert not folder.exists()


def test_cannot_delete_needs_revision(client, examiner, manager):
    as_examiner(client, examiner)
    q = create(client)
    as_manager(client, manager)
    client.put(f"/api/questions/{q['id']}/request-revision", json={"revision_note": "x"})
    as_examiner(client, examiner)
    assert client.delete(f"/api/questions/{q['id']}").status_code == 409


# ---------- images ----------

def test_upload_image(examiner_client):
    q = create(examiner_client)
    response = upload(examiner_client, q["id"], png_bytes())
    assert response.status_code == 200
    body = response.json()
    assert body["image"].startswith(f"question_images/{q['id']}/")
    assert body["image"].endswith(".png")
    assert examiner_client.get(body["image_url"]).status_code == 200
    assert actions(examiner_client, q["id"]) == ["create", "image_upload"]


def test_replace_and_remove_image_keep_old_files(examiner_client):
    q = create(examiner_client)
    first = upload(examiner_client, q["id"], png_bytes()).json()["image"]
    second = upload(examiner_client, q["id"], png_bytes((20, 20))).json()["image"]
    assert first != second
    assert (config.STORAGE_DIR / first).exists()  # old file kept for history

    removed = examiner_client.delete(f"/api/questions/{q['id']}/image").json()
    assert removed["image"] is None
    assert (config.STORAGE_DIR / second).exists()
    assert examiner_client.delete(f"/api/questions/{q['id']}/image").status_code == 422  # nothing to remove
    assert actions(examiner_client, q["id"]) == ["create", "image_upload", "image_upload", "image_remove"]


def test_image_too_large(examiner_client):
    q = create(examiner_client)
    response = upload(examiner_client, q["id"], b"\0" * (config.MAX_IMAGE_BYTES + 1))
    assert response.status_code == 413
    assert response.json()["code"] == "IMAGE_TOO_LARGE"


def test_fake_image_rejected(examiner_client):
    q = create(examiner_client)
    response = upload(examiner_client, q["id"], b"MZ this is really an exe", filename="virus.png")
    assert response.status_code == 422
    assert response.json()["code"] == "VALIDATION_ERROR"


def test_unsupported_image_format_rejected(examiner_client):
    q = create(examiner_client)
    buffer = io.BytesIO()
    Image.new("RGB", (5, 5)).save(buffer, format="GIF")
    assert upload(examiner_client, q["id"], buffer.getvalue(), filename="a.gif").status_code == 422


def test_upload_on_needs_revision_returns_to_draft(client, examiner, manager):
    as_examiner(client, examiner)
    q = create(client)
    as_manager(client, manager)
    client.put(f"/api/questions/{q['id']}/request-revision", json={"revision_note": "add picture"})
    as_examiner(client, examiner)
    assert upload(client, q["id"], png_bytes()).json()["status"] == "draft"


# ---------- level (fixed 1/2/3) & reference ----------

@pytest.mark.parametrize("level", [0, 4, -1])
def test_level_must_be_1_to_3(examiner_client, level):
    response = examiner_client.post("/api/questions", json=payload(level=level))
    assert response.status_code == 422
    assert "Level must be 1 (Easy), 2 (Medium) or 3 (Hard)" in response.json()["message"]


def test_level_filter(examiner_client):
    create(examiner_client, level=1)
    create(examiner_client, level=3)
    assert examiner_client.get("/api/questions?level=3").json()["total"] == 1


def test_reference_saved_and_optional(examiner_client):
    with_ref = create(examiner_client, reference="  AMM 21-51-00  ")
    assert with_ref["reference"] == "AMM 21-51-00"
    assert create(examiner_client)["reference"] is None
    assert create(examiner_client, reference="   ")["reference"] is None
    edited = examiner_client.put(f"/api/questions/{with_ref['id']}", json=payload(code=with_ref["code"], reference="TM Chapter 3"))
    assert edited.json()["reference"] == "TM Chapter 3"


def test_question_stats(client, examiner, other_examiner, manager):
    as_examiner(client, examiner)
    create(client, level=1)
    create(client, level=3, ata_chapter="21")
    as_examiner(client, other_examiner)
    create(client, level=2)

    as_examiner(client, examiner)
    mine = client.get("/api/questions/stats").json()  # examiners: own questions only
    assert mine == {"total": 2, "by_level": {"1": 1, "2": 0, "3": 1},
                    "by_status": {"draft": 2, "needs_revision": 0, "approved": 0, "retired": 0},
                    "by_ata": {"21": 2}}

    as_manager(client, manager)
    everything = client.get("/api/questions/stats").json()
    assert everything["total"] == 3 and everything["by_level"] == {"1": 1, "2": 1, "3": 1}
    assert client.get(f"/api/questions/stats?created_by={examiner.id}").json()["total"] == 2
