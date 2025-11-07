import io
import json
import pytest
from unittest.mock import patch

from app import (
    allowed_file,
    basic_validate_template,
    clean_json_text,
    parse_json_from_text,
    extract_text_from_docx,
    app,
)

# ---------- Allowed File Tests ----------
def test_allowed_json_file():
    assert allowed_file("template.json") is True
    assert allowed_file("template.txt") is True
    assert allowed_file("template.docx") is True
    assert allowed_file("template.pdf") is False


# ---------- Template Validation Tests ----------
def test_template_validation_valid_and_invalid():
    valid = {
        "templateRef": "v1",
        "rootQuestion": "q1",
        "questions": [{"id": "q1", "question": "Test?"}],
    }
    errors = basic_validate_template(valid)
    assert len(errors) == 0

    invalid = {"questions": []}
    errors = basic_validate_template(invalid)
    # should catch missing templateRef & rootQuestion
    assert "templateRef" in str(errors[0]) or "rootQuestion" in str(errors[0])


def test_template_validation_with_wrong_types():
    bad = {"templateRef": 123, "rootQuestion": [], "questions": "oops"}
    errors = basic_validate_template(bad)
    assert any("invalid" in e for e in errors)
    assert isinstance(errors, list)


# ---------- clean_json_text ----------
def test_clean_json_text_removes_special_chars():
    messy = "“key”: “value”—\u200b"
    cleaned = clean_json_text(messy)
    assert "“" not in cleaned
    assert "—" not in cleaned
    assert "\u200b" not in cleaned


# ---------- parse_json_from_text ----------
def test_parse_json_from_text_valid():
    text = '{"templateRef":"v1","rootQuestion":"q1","questions":[{"id":"q1","question":"Test?"}]}'
    result = parse_json_from_text(text)
    assert isinstance(result, dict)
    assert result["rootQuestion"] == "q1"


def test_parse_json_from_text_invalid():
    with pytest.raises(json.JSONDecodeError):
        parse_json_from_text("{invalid json}")


# ---------- extract_text_from_docx ----------
def test_extract_text_from_docx(tmp_path):
    from docx import Document

    # Create a temporary docx file
    docx_path = tmp_path / "sample.docx"
    doc = Document()
    doc.add_paragraph("Hello World")
    doc.save(docx_path)

    with open(docx_path, "rb") as f:
        text = extract_text_from_docx(f)
    assert "Hello World" in text


# ---------- Flask Route Tests ----------
@pytest.fixture
def client():
    app.config["TESTING"] = True
    with app.test_client() as client:
        yield client


def test_index_route(client):
    """GET / should return HTML"""
    response = client.get("/")
    assert response.status_code == 200
    assert b"Upload Branching Logic" in response.data


def test_upload_branching_logic_no_file(client):
    """POST /upload-branching-logic without file"""
    resp = client.post("/upload-branching-logic", data={})
    assert resp.status_code == 400
    data = resp.get_json()
    assert data["ok"] is False
    assert "No file" in data["error"] or "No selected" in data["error"]

def test_upload_no_file_key(client):
    """Case: POST with no 'file' field at all"""
    resp = client.post("/upload-branching-logic", data={})
    assert resp.status_code == 400
    data = resp.get_json()
    assert "No file" in data["error"]


def test_upload_empty_filename(client):
    """Case: file key exists but no filename"""
    data = {"file": (io.BytesIO(b"{}"), "")}
    resp = client.post("/upload-branching-logic", data=data, content_type="multipart/form-data")
    assert resp.status_code == 400
    assert "No selected file" in resp.get_json()["error"]


def test_upload_invalid_filetype(client):
    """Case: disallowed file type"""
    data = {"file": (io.BytesIO(b"{}"), "test.pdf")}
    resp = client.post("/upload-branching-logic", data=data, content_type="multipart/form-data")
    assert resp.status_code == 400
    assert "File type not allowed" in resp.get_json()["error"]


def test_upload_invalid_json_parse(client):
    """Case: invalid JSON inside allowed file type"""
    bad_json = b"{invalid json}"
    data = {"file": (io.BytesIO(bad_json), "test.json")}
    resp = client.post("/upload-branching-logic", data=data, content_type="multipart/form-data")
    # Should hit JSONDecodeError block
    assert resp.status_code == 400
    assert "JSON parse error" in resp.get_json()["error"]


@patch("app.templates_col.insert_one")
def test_upload_valid_json(mock_insert, client):
    """Case: valid JSON → should save and return 201"""
    valid_json = {
        "templateRef": "v1",
        "rootQuestion": "q1",
        "questions": [{"id": "q1", "question": "Test?"}],
    }
    mock_insert.return_value.inserted_id = "mock123"

    data = {"file": (io.BytesIO(json.dumps(valid_json).encode()), "test.json")}
    resp = client.post("/upload-branching-logic", data=data, content_type="multipart/form-data")

    assert resp.status_code == 201
    body = resp.get_json()
    assert body["ok"] is True
    assert body["id"] == "mock123"
