import io

import pytest
from openpyxl import Workbook, load_workbook

from backend.app.models import Account, AircraftType, AtaChapter, AtaSubChapter, Role
from backend.app.routers.question_excel import COLUMNS

from .conftest import EXAMINER_PASSWORD, MANAGER_PASSWORD, login, make_examiner

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@pytest.fixture(autouse=True)
def master_data(session):
    session.add_all([
        AircraftType(code="A330", name="Airbus A330"),
        AtaChapter(aircraft_type="A330", code="20", name="Standard Practices"),
        AtaChapter(aircraft_type="A330", code="21", name="Air Conditioning"),
        AtaChapter(aircraft_type="A330", code="OLD", name="Old", is_active=False),
        AtaSubChapter(aircraft_type="A330", ata_chapter="20", code="20-10", name="Standard practices"),
        AtaSubChapter(aircraft_type="A330", ata_chapter="21", code="21-50", name="Cooling"),
        AtaSubChapter(aircraft_type="A330", ata_chapter="OLD", code="OLD-1", name="Old sub"),
    ])
    session.commit()


def row(code="A330-20-1-001", **changes):
    values = {
        "code": code, "aircraft_type": "A330", "ata_chapter": 20, "ata_sub_chapter": "20-10",
        "level": 1,  # numbers, like real Excel cells
        "question_text": f"Question text {code}", "option_a": "Alpha", "option_b": "Bravo",
        "option_c": "Charlie", "option_d": None, "correct_answer": "b", "reference": None,
    }
    values.update(changes)
    return [values[name] for name in COLUMNS]


def make_xlsx(rows, header=COLUMNS) -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Questions"
    sheet.append(header)
    for r in rows:
        sheet.append(r)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def do_import(client, content: bytes):
    return client.post("/api/questions/import", files={"file": ("questions.xlsx", content, XLSX)})


def read_xlsx(response):
    return load_workbook(io.BytesIO(response.content))


def by_text(client):
    return {q["question_text"]: q for q in client.get("/api/questions").json()["items"]}


# ---------- template ----------

def test_download_template(examiner_client):
    response = examiner_client.get("/api/questions/import-template")
    assert response.status_code == 200
    assert response.headers["content-type"] == XLSX
    assert "question_import_template.xlsx" in response.headers["content-disposition"]

    workbook = read_xlsx(response)
    assert workbook.sheetnames == ["Questions", "Instructions", "Master Data"]
    assert [c.value for c in workbook["Questions"][1]] == COLUMNS
    master = [[c.value for c in r] for r in workbook["Master Data"].iter_rows(min_row=2, max_col=6) if r[0].value]
    # one row per active aircraft / ATA / sub-chapter; "OLD" ATA is inactive
    assert master == [
        ["A330", "Airbus A330", "20", "Standard Practices", "20-10", "Standard practices"],
        ["A330", "Airbus A330", "21", "Air Conditioning", "21-50", "Cooling"],
    ]


def test_template_requires_login(client):
    assert client.get("/api/questions/import-template").status_code == 401


# ---------- import ----------

def test_examiner_import_creates_drafts_without_code(examiner_client):
    content = make_xlsx([
        row("IGNORED-1"),
        [None] * len(COLUMNS),
        row("", ata_chapter="21", ata_sub_chapter="21-50", option_d="Delta", correct_answer="D", question_text="Second"),
    ])
    response = do_import(examiner_client, content)
    assert response.status_code == 200, response.text
    assert response.json() == {"imported": 2, "status": "draft"}

    items = by_text(examiner_client)
    first = items["Question text IGNORED-1"]
    assert first["code"] is None  # examiners never set the code
    assert first["status"] == "draft"
    assert first["source"] == "imported"
    assert (first["ata_chapter"], first["ata_sub_chapter"], first["level"]) == ("20", "20-10", 1)
    assert first["correct_answer"] == "B"
    assert first["option_count"] == 3
    assert items["Second"]["option_count"] == 4

    log = examiner_client.get(f"/api/questions/{first['id']}/log").json()
    assert [e["action"] for e in log] == ["import"]


def test_examiner_import_without_code_column(examiner_client):
    header = [c for c in COLUMNS if c != "code"]
    content = make_xlsx([row()[1:]], header=header)
    assert do_import(examiner_client, content).json() == {"imported": 1, "status": "draft"}


def test_manager_import_creates_approved(manager_client, manager):
    response = do_import(manager_client, make_xlsx([row()]))
    assert response.json() == {"imported": 1, "status": "approved"}
    q = manager_client.get("/api/questions").json()["items"][0]
    assert q["status"] == "approved"
    assert q["code"] == "A330-20-1-001"
    assert q["approved_by"] == manager.id
    assert q["created_by"] == manager.id


def test_manager_import_requires_unique_code(manager_client):
    content = make_xlsx([
        row("OK-1"),
        row(""),        # code required for a manager import
        row("OK-1"),    # duplicate inside the file
    ])
    response = do_import(manager_client, content)
    assert response.status_code == 422
    assert [d["row"] for d in response.json()["details"]] == [3, 4]
    assert "row 2" in response.json()["details"][1]["message"]

    assert do_import(manager_client, make_xlsx([row("EXISTS")])).status_code == 200
    again = do_import(manager_client, make_xlsx([row("EXISTS")]))
    assert again.status_code == 422
    assert again.json()["details"][0]["row"] == 2


def test_import_with_errors_saves_nothing(examiner_client):
    content = make_xlsx([
        row("OK-1"),
        row("BAD-1", ata_chapter="OLD", ata_sub_chapter="OLD-1"),  # inactive ATA chapter
        row("BAD-2", option_b=None),                               # missing option
        row("BAD-3", correct_answer="D"),                          # D without option_d
        row("BAD-4", ata_sub_chapter="21-50"),                     # sub-chapter of another ATA
        row("BAD-5", ata_sub_chapter=None),                        # sub-chapter required
    ])
    response = do_import(examiner_client, content)
    assert response.status_code == 422
    body = response.json()
    assert body["message"] == "5 row(s) have errors. Nothing was imported."
    assert [d["row"] for d in body["details"]] == [3, 4, 5, 6, 7]
    assert examiner_client.get("/api/questions").json()["total"] == 0


def test_import_bad_files(examiner_client):
    assert do_import(examiner_client, b"not an excel file").status_code == 422
    missing = do_import(examiner_client, make_xlsx([], header=["code", "question_text"]))
    assert missing.status_code == 422
    assert "Missing columns" in missing.json()["message"]
    assert do_import(examiner_client, make_xlsx([])).json()["message"] == "The file has no questions"


# ---------- export ----------

def test_export_own_questions_with_filters(client, session, examiner):
    make_examiner(session, "E002", "Other")

    login(client, "E002", EXAMINER_PASSWORD)
    do_import(client, make_xlsx([row(question_text="Other examiner")]))
    login(client, "E001", EXAMINER_PASSWORD)
    assert do_import(client, make_xlsx([row(question_text="Mine 20")])).status_code == 200
    created = client.post("/api/questions", json={
        "question_text": "=1+1", "options": {"A": "1", "B": "2", "C": "3"},
        "correct_answer": "B", "aircraft_type": "A330", "ata_chapter": "21", "ata_sub_chapter": "21-50", "level": "1",
    })
    assert created.status_code == 201

    response = client.get("/api/questions/export")
    assert response.status_code == 200
    assert response.headers["content-type"] == XLSX
    sheet = read_xlsx(response)["Questions"]
    header = [c.value for c in sheet[1]]
    assert header[: len(COLUMNS)] == COLUMNS
    text_col = header.index("question_text") + 1
    texts = sorted(sheet.cell(row=r, column=text_col).value for r in range(2, sheet.max_row + 1))
    assert texts == ["=1+1", "Mine 20"]  # never another examiner's questions
    assert all(sheet.cell(row=r, column=1).value is None for r in range(2, sheet.max_row + 1))  # no code yet

    formula_cell = next(sheet.cell(row=r, column=text_col) for r in range(2, sheet.max_row + 1)
                        if sheet.cell(row=r, column=text_col).value == "=1+1")
    assert formula_cell.data_type == "s"  # stored as text, not run as a formula

    filtered = read_xlsx(client.get("/api/questions/export?ata_sub_chapter=21-50"))["Questions"]
    assert filtered.max_row == 2


def test_manager_exports_everything(client, examiner, manager):
    login(client, "E001", EXAMINER_PASSWORD)
    do_import(client, make_xlsx([row()]))
    login(client, "M001", MANAGER_PASSWORD)
    do_import(client, make_xlsx([row("M-1")]))
    sheet = read_xlsx(client.get("/api/questions/export"))["Questions"]
    assert sheet.max_row == 3


def test_import_level_and_reference(examiner_client):
    bad = do_import(examiner_client, make_xlsx([row("L4", level=4), row("LX", level="Hard")]))
    assert bad.status_code == 422
    assert [d["row"] for d in bad.json()["details"]] == [2, 3]

    good = do_import(examiner_client, make_xlsx([row("REF-1", reference="AMM 21-51-00"), row("REF-2", level=3)]))
    assert good.status_code == 200, good.text
    items = by_text(examiner_client)
    assert items["Question text REF-1"]["reference"] == "AMM 21-51-00"
    assert items["Question text REF-2"]["level"] == 3 and items["Question text REF-2"]["reference"] is None


def test_import_without_reference_column(examiner_client):
    header = [c for c in COLUMNS if c != "reference"]
    content = make_xlsx([row("OLD-1")[:-1]], header=header)  # old template without "reference"
    assert do_import(examiner_client, content).json() == {"imported": 1, "status": "draft"}
