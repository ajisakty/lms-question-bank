"""Phase 3a: course materials — upload (type by content, size limit), edit, secure file serving."""

import pytest
from sqlmodel import select

from backend.app import config
from backend.app.models import Account, AircraftType, AtaChapter, Course, CourseStudent, MaterialView, Role

from .conftest import EXAMINER_PASSWORD, MANAGER_PASSWORD, login

PDF = b"%PDF-1.4 test document"
MP4 = b"\x00\x00\x00\x18ftypmp42" + b"x" * 100


@pytest.fixture
def setup(session, manager):
    session.add_all([
        AircraftType(code="A330", name="Airbus A330"),
        AtaChapter(aircraft_type="A330", code="21", name="Air Conditioning"),
        AtaChapter(aircraft_type="A330", code="32", name="Landing Gear"),
    ])
    s1 = Account(id_number="S1", name="Student One", role=Role.student)
    s2 = Account(id_number="S2", name="Student Two", role=Role.student)
    course = Course(aircraft_type="A330", title="Batch 7", course_code="JCT-1", created_by=manager.id)
    session.add_all([s1, s2, course])
    session.commit()
    session.add(CourseStudent(course_id=course.id, student_id=s1.id))
    session.commit()
    return {"course": course.id, "s1": s1.id, "s2": s2.id}


def as_manager(client):
    login(client, "M001", MANAGER_PASSWORD)


def upload(client, course_id, data=PDF, filename="notes.pdf", title="Pack notes", ata="21"):
    form = {"title": title}
    if ata is not None:
        form["ata_chapter"] = ata
    return client.post(f"/api/courses/{course_id}/materials", data=form,
                       files={"file": (filename, data, "application/octet-stream")})


def course_files(course_id):
    folder = config.MATERIAL_DIR / str(course_id)
    return sorted(folder.iterdir()) if folder.exists() else []


def test_upload_pdf_and_list(client, setup):
    as_manager(client)
    response = upload(client, setup["course"])
    assert response.status_code == 201, response.text
    material = response.json()
    assert material["content_type"] == "application/pdf"
    assert material["ata_chapter"] == "21"
    assert material["original_name"] == "notes.pdf"
    assert material["file_url"] == f"/api/materials/{material['id']}/file"
    assert len(course_files(setup["course"])) == 1
    listed = client.get(f"/api/courses/{setup['course']}/materials").json()
    assert [m["id"] for m in listed] == [material["id"]]


def test_upload_rejects_fake_file(client, setup):
    as_manager(client)
    before = course_files(setup["course"])
    response = upload(client, setup["course"], data=b"MZ\x90\x00 not a pdf", filename="fake.pdf")
    assert response.status_code == 422
    assert response.json()["message"] == "Only PDF, PNG, JPEG, WEBP and MP4 files are allowed"
    assert course_files(setup["course"]) == before


def test_upload_too_large(client, setup, monkeypatch):
    as_manager(client)
    monkeypatch.setattr(config, "MAX_MATERIAL_BYTES", 10)
    before = course_files(setup["course"])
    response = upload(client, setup["course"], data=PDF + b"x" * 20)
    assert response.status_code == 413
    assert response.json()["message"] == "File must be 200 MB or smaller"
    assert course_files(setup["course"]) == before


def test_upload_ata_must_belong_to_course_aircraft(client, setup):
    as_manager(client)
    assert upload(client, setup["course"], ata="24").status_code == 422
    assert upload(client, setup["course"], ata=None).json()["ata_chapter"] is None  # "General"


def test_title_required(client, setup):
    as_manager(client)
    assert upload(client, setup["course"], title="  ").status_code == 422


def test_enrolled_student_opens_file_and_view_is_recorded(client, session, setup):
    as_manager(client)
    material = upload(client, setup["course"]).json()
    login(client, "S1")
    for _ in range(2):
        response = client.get(material["file_url"])
        assert response.status_code == 200
        assert response.content == PDF
        assert response.headers["content-type"] == "application/pdf"
        assert response.headers["content-disposition"].startswith("inline")
    views = session.exec(select(MaterialView).where(MaterialView.student_id == setup["s1"])).all()
    assert len(views) == 1 and views[0].open_count == 2


def test_not_enrolled_or_removed_or_archived_gets_403(client, setup):
    as_manager(client)
    material = upload(client, setup["course"]).json()
    course_url = f"/api/courses/{setup['course']}"

    login(client, "S2")  # never enrolled
    assert client.get(material["file_url"]).status_code == 403

    as_manager(client)
    client.delete(f"{course_url}/students/{setup['s1']}")
    login(client, "S1")  # removed from the course (e.g. a bookmarked link)
    assert client.get(material["file_url"]).status_code == 403

    as_manager(client)
    client.post(f"{course_url}/students", json={"account_ids": [setup["s1"]]})
    client.post(f"{course_url}/archive")
    login(client, "S1")  # course archived
    assert client.get(material["file_url"]).status_code == 403


def test_examiner_cannot_upload_or_open(client, setup, examiner):
    as_manager(client)
    material = upload(client, setup["course"]).json()
    login(client, "E001", EXAMINER_PASSWORD)
    assert upload(client, setup["course"]).status_code == 403
    assert client.get(material["file_url"]).status_code == 403


def test_inactive_material_hidden_from_student(client, setup):
    as_manager(client)
    material = upload(client, setup["course"]).json()
    edited = client.put(f"/api/materials/{material['id']}", json={"is_active": False, "title": "Old notes"})
    assert edited.json()["is_active"] is False and edited.json()["title"] == "Old notes"
    assert client.get(material["file_url"]).status_code == 200  # manager still can
    assert client.get(f"/api/courses/{setup['course']}/materials?include_inactive=false").json() == []
    login(client, "S1")
    assert client.get(material["file_url"]).status_code == 404


def test_edit_ata_must_belong_to_course_aircraft(client, setup):
    as_manager(client)
    material = upload(client, setup["course"]).json()
    assert client.put(f"/api/materials/{material['id']}", json={"ata_chapter": "24"}).status_code == 422
    assert client.put(f"/api/materials/{material['id']}", json={"ata_chapter": "32"}).json()["ata_chapter"] == "32"


def test_sort_order_and_grouping(client, setup):
    as_manager(client)
    first = upload(client, setup["course"], title="B").json()
    second = upload(client, setup["course"], title="A").json()
    general = upload(client, setup["course"], title="Intro", ata=None).json()
    assert second["sort_order"] == first["sort_order"] + 1
    titles = [m["title"] for m in client.get(f"/api/courses/{setup['course']}/materials").json()]
    assert titles == ["Intro", "B", "A"]  # General first, then ATA, then sort order
    client.put(f"/api/materials/{second['id']}", json={"sort_order": first["sort_order"] - 1})
    titles = [m["title"] for m in client.get(f"/api/courses/{setup['course']}/materials").json()]
    assert titles == ["Intro", "A", "B"]
    assert general["ata_chapter"] is None


def test_range_request_for_video(client, setup):
    as_manager(client)
    material = upload(client, setup["course"], data=MP4, filename="clip.mp4").json()
    assert material["content_type"] == "video/mp4"
    response = client.get(material["file_url"], headers={"Range": "bytes=0-9"})
    assert response.status_code == 206
    assert response.content == MP4[:10]


# ---------- final review fixes ----------

def test_material_file_is_not_cached_by_the_browser(client, setup):
    """Without it a removed student could re-open a cached copy instead of getting 403."""
    as_manager(client)
    material = upload(client, setup["course"]).json()
    login(client, "S1")
    assert client.get(material["file_url"]).headers["cache-control"] == "private, no-store"


def test_materials_blocked_during_an_exam(client, session, setup, manager):
    from datetime import timedelta

    from backend.app.models import ExamSession, ParticipantSession, ParticipantStatus, utcnow

    as_manager(client)
    material = upload(client, setup["course"]).json()
    exam = ExamSession(aircraft_type="A330", title="Exam", exam_number="1", course_code="X", created_by=manager.id)
    session.add(exam)
    session.commit()
    session.add(ParticipantSession(session_id=exam.id, account_id=setup["s1"], status=ParticipantStatus.in_progress,
                                   started_at=utcnow(), deadline_at=utcnow() + timedelta(minutes=30)))
    session.commit()

    login(client, "S1")
    response = client.get(material["file_url"])
    assert response.status_code == 403
    assert response.json()["message"] == "Materials are not available during an exam"
    assert client.get(f"/api/my-courses/{setup['course']}").status_code == 403


def test_first_open_race_does_not_fail(session, setup):
    """Two tabs opened at once: the second insert must not crash on the unique constraint."""
    from backend.app.models import CourseMaterial
    from backend.app.routers.materials import record_view

    material = CourseMaterial(course_id=setup["course"], title="T", file_path="x", original_name="x.pdf",
                              content_type="application/pdf", size_bytes=1, uploaded_by=1)
    session.add(material)
    session.commit()
    student = session.get(Account, setup["s1"])
    session.add(MaterialView(material_id=material.id, student_id=student.id))
    session.commit()

    class StaleRead:  # what the second request saw before the first one committed
        def __init__(self, real):
            self.real = real

        def exec(self, statement):
            class Empty:
                def first(self):
                    return None
            return Empty()

        def __getattr__(self, name):
            return getattr(self.real, name)

    record_view(StaleRead(session), material, student)
    view = session.exec(select(MaterialView).where(MaterialView.material_id == material.id)).one()
    session.refresh(view)
    assert view.open_count == 2
