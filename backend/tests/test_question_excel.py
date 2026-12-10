import io

import pytest
from openpyxl import Workbook, load_workbook

from backend.app.models import Account, AircraftType, AtaChapter, Role
from backend.app.routers.question_excel import COLUMNS

from .conftest import MANAGER_PASSWORD, login

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@pytest.fixture(autouse=True)
def master_data(session):
    session.add_all([
        AircraftType(code="A330", name="Airbus A330"),
        AtaChapter(code="20", name="Standard Practices"),
        AtaChapter(code="21", name="Air Conditioning"),
        AtaChapter(code="OLD", name="Old", is_active=False),
    ])
    session.commit()


def row(code="A330-20-1-001", **changes):
    values = {
        "code": code, "aircraft_type": "A330", "ata_chapter": 20, "level": 1,  # numbers, like real Excel cells
        "question_text": "Question text", "option_a": "Alpha", "option_b": "Bravo",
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


# ---------- template ----------

def test_download_template(examiner_client):
    response = examiner_client.get("/api/questions/import-template")
    assert response.status_code == 200
    assert response.headers["content-type"] == XLSX
    assert "question_import_template.xlsx" in response.headers["content-disposition"]

    workbook = read_xlsx(response)
    assert workbook.sheetnames == ["Questions", "Instructions", "Master Data"]
    assert [c.value for c in workbook["Questions"][1]] == COLUMNS
    master_codes = [c.value for c in workbook["Master Data"]["D"]]
    assert "20" in master_codes and "OLD" not in master_codes  # only active master data


def test_template_requires_login(client):
    assert client.get("/api/questions/import-template").status_code == 401


# ---------- import ----------

def test_examiner_import_creates_drafts(examiner_client):
    content = make_xlsx([row("A330-20-1-001"), [None] * 10, row("A330-21-1-001", ata_chapter="21", option_d="Delta", correct_answer="D")])
    response = do_import(examiner_client, content)
    assert response.status_code == 200, response.text
    assert response.json() == {"imported": 2, "status": "draft"}

    items = examiner_client.get("/api/questions").json()["items"]
    first = next(q for q in items if q["code"] == "A330-20-1-001")
    assert first["status"] == "draft"
    assert first["source"] == "imported"
    assert first["ata_chapter"] == "20" and first["level"] == 1
    assert first["correct_answer"] == "B"
    assert first["option_count"] == 3
    second = next(q for q in items if q["code"] == "A330-21-1-001")
    assert second["option_count"] == 4

    log = examiner_client.get(f"/api/questions/{first['id']}/log").json()
    assert [e["action"] for e in log] == ["import"]


def test_manager_import_creates_approved(manager_client, manager):
    response = do_import(manager_client, make_xlsx([row()]))
    assert response.json() == {"imported": 1, "status": "approved"}
    q = manager_client.get("/api/questions").json()["items"][0]
    assert q["status"] == "approved"
    assert q["approved_by"] == manager.id
    assert q["created_by"] == manager.id


def test_import_with_errors_saves_nothing(examiner_client):
    content = make_xlsx([
        row("OK-1"),
        row("BAD-1", ata_chapter="OLD"),        # inactive master data
        row("BAD-2", option_b=None),            # missing option
        row("BAD-3", correct_answer="D"),       # D without option_d
        row("OK-1"),                            # duplicate inside the file
        row("", question_text="no code"),       # code required
    ])
    response = do_import(examiner_client, content)
    assert response.status_code == 422
    body = response.json()
    assert body["message"] == "5 row(s) have errors. Nothing was imported."
    assert [d["row"] for d in body["details"]] == [3, 4, 5, 6, 7]
    assert "row 2" in body["details"][3]["message"]
    assert examiner_client.get("/api/questions").json()["total"] == 0


def test_import_code_already_in_use(examiner_client):
    do_import(examiner_client, make_xlsx([row("EXISTS")]))
    response = do_import(examiner_client, make_xlsx([row("EXISTS")]))
    assert response.status_code == 422
    assert response.json()["details"][0]["row"] == 2


def test_import_bad_files(examiner_client):
    assert do_import(examiner_client, b"not an excel file").status_code == 422
    missing = do_import(examiner_client, make_xlsx([], header=["code", "question_text"]))
    assert missing.status_code == 422
    assert "Missing columns" in missing.json()["message"]
    assert do_import(examiner_client, make_xlsx([])).json()["message"] == "The file has no questions"


# ---------- export ----------

def test_export_own_questions_with_filters(client, session, examiner):
    other = Account(id_number="E002", name="Other", role=Role.examiner)
    session.add(other)
    session.commit()

    login(client, "E002")
    do_import(client, make_xlsx([row("OTHER-1")]))
    login(client, "E001")
    assert do_import(client, make_xlsx([row("MINE-20")])).status_code == 200
    created = client.post("/api/questions", json={
        "code": "MINE-21", "question_text": "=1+1", "options": {"A": "1", "B": "2", "C": "3"},
        "correct_answer": "B", "aircraft_type": "A330", "ata_chapter": "21", "level": "1",
    })
    assert created.status_code == 201

    response = client.get("/api/questions/export")
    assert response.status_code == 200
    assert response.headers["content-type"] == XLSX
    sheet = read_xlsx(response)["Questions"]
    assert [c.value for c in sheet[1]][: len(COLUMNS)] == COLUMNS
    codes = sorted(sheet.cell(row=r, column=1).value for r in range(2, sheet.max_row + 1))
    assert codes == ["MINE-20", "MINE-21"]  # never another examiner's questions

    formula_cell = next(sheet.cell(row=r, column=5) for r in range(2, sheet.max_row + 1)
                        if sheet.cell(row=r, column=1).value == "MINE-21")
    assert formula_cell.data_type == "s"  # stored as text, not run as a formula

    filtered = read_xlsx(client.get("/api/questions/export?ata_chapter=21"))["Questions"]
    assert filtered.max_row == 2


def test_manager_exports_everything(client, examiner, manager):
    login(client, "E001")
    do_import(client, make_xlsx([row("E-1")]))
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
    items = {q["code"]: q for q in examiner_client.get("/api/questions").json()["items"]}
    assert items["REF-1"]["reference"] == "AMM 21-51-00"
    assert items["REF-2"]["level"] == 3 and items["REF-2"]["reference"] is None

    sheet = read_xlsx(examiner_client.get("/api/questions/export"))["Questions"]
    header = [c.value for c in sheet[1]]
    ref_col = header.index("reference") + 1
    exported = {sheet.cell(row=r, column=1).value: sheet.cell(row=r, column=ref_col).value for r in range(2, sheet.max_row + 1)}
    assert exported["REF-1"] == "AMM 21-51-00"


def test_import_without_reference_column(examiner_client):
    header = [c for c in COLUMNS if c != "reference"]
    content = make_xlsx([row("OLD-1")[:-1]], header=header)  # old template without "reference"
    assert do_import(examiner_client, content).json() == {"imported": 1, "status": "draft"}
