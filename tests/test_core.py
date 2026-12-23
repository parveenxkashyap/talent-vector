import hashlib
import io
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
import pytest

import core


@pytest.fixture
def db_path(tmp_path):
    path = tmp_path / "test_resume.db"
    core.init_db(path)
    return path


def test_pbkdf2_and_legacy_password_verification():
    hashed = core.hash_password("secret123")
    assert hashed.startswith("pbkdf2_sha256$")
    assert core.verify_password(hashed, "secret123")
    assert not core.verify_password(hashed, "wrong")

    # Legacy salt$sha256 format remains verifiable
    salt = "abc123"
    legacy_digest = hashlib.sha256((salt + "legacy_pw").encode("utf-8")).hexdigest()
    legacy_stored = f"{salt}${legacy_digest}"
    assert core.verify_password(legacy_stored, "legacy_pw")
    assert not core.verify_password(legacy_stored, "bad_pw")

    assert not core.verify_password("malformed", "anything")


def test_user_lifecycle_normalizes_email(db_path):
    assert core.save_user("  Alice@Example.COM ", "pass1234", "Alice", db_path=db_path)
    assert not core.save_user("alice@example.com", "pass1234", "Alice", db_path=db_path)

    assert core.authenticate_user("ALICE@example.com", "pass1234", db_path=db_path)
    assert not core.authenticate_user("alice@example.com", "wrong", db_path=db_path)

    profile = core.get_user_profile("Alice@Example.com", db_path=db_path)
    assert profile is not None
    assert profile["email"] == "alice@example.com"
    assert profile["name"] == "Alice"

    assert core.update_profile(
        "alice@example.com", "Alice Smith", "ML Engineer", "Acme", db_path=db_path
    )
    updated = core.get_user_profile("alice@example.com", db_path=db_path)
    assert updated["job_title"] == "ML Engineer"
    assert updated["company"] == "Acme"

    ok, _ = core.change_password("alice@example.com", "pass1234", "newpass99", db_path=db_path)
    assert ok
    assert core.authenticate_user("alice@example.com", "newpass99", db_path=db_path)


def test_ranking_history_roundtrip(db_path):
    core.save_user("recruiter@example.com", "pass1234", "Recruiter", db_path=db_path)
    results_df = pd.DataFrame(
        {
            "Rank": [1],
            "Resume Name": ["candidate.pdf"],
            "Match Score": ["85.0%"],
            "Raw Score": [0.85],
        }
    )
    core.save_ranking_history(
        "recruiter@example.com", "Python Dev", "Python FastAPI", results_df, db_path=db_path
    )
    history = core.get_user_history("recruiter@example.com", db_path=db_path)
    assert len(history) == 1
    parsed = pd.read_json(io.StringIO(history.iloc[0]["results"]))
    assert parsed.iloc[0]["Resume Name"] == "candidate.pdf"


def test_rank_resumes_orders_matches_and_handles_edge_cases():
    scores = core.rank_resumes(
        "Python FastAPI machine learning engineer",
        [
            "Experienced chef and pastry baker",
            "Python developer building FastAPI and machine learning pipelines",
        ],
    )
    assert len(scores) == 2
    assert scores[1] > scores[0]

    assert core.rank_resumes("Python", []) == []
    assert core.rank_resumes("   ", ["Python developer"]) == [0.0]
    assert core.rank_resumes("the and or", ["the and or"]) == [0.0]


def test_extract_text_from_pdf_handles_empty_and_corrupt_files():
    empty_reader = SimpleNamespace(pages=[SimpleNamespace(extract_text=lambda: "   ")])
    with patch("core.PdfReader", return_value=empty_reader):
        text, error = core.extract_text_from_pdf(io.BytesIO(b"fake"))
    assert text is None
    assert error == "No readable text found."

    with patch("core.PdfReader", side_effect=ValueError("invalid pdf")):
        text_err, err_msg = core.extract_text_from_pdf(io.BytesIO(b"bad"))
    assert text_err is None
    assert "Error extracting text" in err_msg


def test_export_helpers_produce_valid_csv_and_xlsx():
    df = pd.DataFrame({"Rank": [1], "Resume Name": ["a.pdf"], "Match Score": ["90.0%"]})
    csv_bytes = core.results_to_csv_bytes(df)
    assert b"Resume Name" in csv_bytes
    assert b"a.pdf" in csv_bytes

    xlsx_bytes = core.results_to_excel_bytes(df)
    assert xlsx_bytes[:2] == b"PK"  # Valid ZIP/XLSX container header


def test_find_keyword_overlap_returns_shared_terms():
    jd = "Looking for a Python FastAPI engineer with Docker and SQLite experience."
    resume = "Built Python microservices using FastAPI, Docker, and PostgreSQL."
    overlap = core.find_keyword_overlap(jd, resume, top_n=5)
    assert "python" in overlap
    assert "fastapi" in overlap
    assert "docker" in overlap
    assert core.find_keyword_overlap("", resume) == []
