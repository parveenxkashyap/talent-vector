from contextlib import closing
from datetime import datetime
import hashlib
import hmac
import io
import os
from pathlib import Path
import re
import sqlite3
import uuid

import pandas as pd
from pypdf import PdfReader
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


DB_PATH = os.getenv("TALENTVECTOR_DB_PATH", "Resume.db")
PBKDF2_PREFIX = "pbkdf2_sha256"
PBKDF2_ITERATIONS = 100_000


def normalize_email(email: str) -> str:
    """Normalize email addresses for consistent lookup and storage."""
    return (email or "").strip().lower()


def _connect(db_path: str | Path = DB_PATH) -> sqlite3.Connection:
    return sqlite3.connect(str(db_path))


def init_db(db_path: str | Path = DB_PATH) -> None:
    """Initialize SQLite database with necessary tables."""
    with closing(_connect(db_path)) as conn:
        with conn:
            c = conn.cursor()
            c.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    email TEXT PRIMARY KEY,
                    password TEXT NOT NULL,
                    name TEXT,
                    job_title TEXT,
                    company TEXT,
                    date_joined TEXT,
                    last_login TEXT
                )
                """
            )
            c.execute(
                """
                CREATE TABLE IF NOT EXISTS ranking_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    email TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    job_title TEXT,
                    description TEXT,
                    results TEXT,
                    FOREIGN KEY (email) REFERENCES users (email)
                )
                """
            )


def hash_password(password: str, salt: str | None = None) -> str:
    """Hash a password using PBKDF2-HMAC-SHA256 with a unique salt."""
    if salt is None:
        salt = uuid.uuid4().hex
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        PBKDF2_ITERATIONS,
    ).hex()
    return f"{PBKDF2_PREFIX}${salt}${digest}"


def verify_password(stored_password: str, provided_password: str) -> bool:
    """Verify a stored password (PBKDF2 or legacy salted SHA-256) against user input."""
    if not stored_password:
        return False
    parts = stored_password.split("$")
    if len(parts) == 3 and parts[0] == PBKDF2_PREFIX:
        _, salt, expected = parts
        actual = hashlib.pbkdf2_hmac(
            "sha256",
            provided_password.encode("utf-8"),
            salt.encode("utf-8"),
            PBKDF2_ITERATIONS,
        ).hex()
        return hmac.compare_digest(expected, actual)
    if len(parts) == 2:
        salt, expected = parts
        actual = hashlib.sha256(
            salt.encode("utf-8") + provided_password.encode("utf-8")
        ).hexdigest()
        return hmac.compare_digest(expected, actual)
    return False


def save_user(
    email: str, password: str, name: str = "", db_path: str | Path = DB_PATH
) -> bool:
    """Register a new user in the database. Returns False if the email already exists."""
    normalized = normalize_email(email)
    if not normalized:
        return False

    with closing(_connect(db_path)) as conn:
        with conn:
            c = conn.cursor()
            c.execute("SELECT email FROM users WHERE email = ?", (normalized,))
            if c.fetchone():
                return False

            hashed_password = hash_password(password)
            current_date = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            c.execute(
                "INSERT INTO users VALUES (?, ?, ?, ?, ?, ?, ?)",
                (normalized, hashed_password, name.strip(), "", "", current_date, current_date),
            )
    return True


def authenticate_user(
    email: str, password: str, db_path: str | Path = DB_PATH
) -> bool:
    """Authenticate a user with email and password."""
    normalized = normalize_email(email)
    if not normalized or not password:
        return False

    with closing(_connect(db_path)) as conn:
        with conn:
            c = conn.cursor()
            c.execute("SELECT password FROM users WHERE email = ?", (normalized,))
            result = c.fetchone()
            if not result:
                return False

            if not verify_password(result[0], password):
                return False

            current_date = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            c.execute(
                "UPDATE users SET last_login = ? WHERE email = ?",
                (current_date, normalized),
            )
    return True


def update_profile(
    email: str,
    name: str,
    job_title: str,
    company: str,
    db_path: str | Path = DB_PATH,
) -> bool:
    """Update user profile information."""
    normalized = normalize_email(email)
    with closing(_connect(db_path)) as conn:
        with conn:
            c = conn.cursor()
            c.execute(
                "UPDATE users SET name = ?, job_title = ?, company = ? WHERE email = ?",
                (name.strip(), job_title.strip(), company.strip(), normalized),
            )
            return c.rowcount > 0


def get_user_profile(
    email: str, db_path: str | Path = DB_PATH
) -> dict[str, str] | None:
    """Get user profile data."""
    normalized = normalize_email(email)
    with closing(_connect(db_path)) as conn:
        c = conn.cursor()
        c.execute(
            "SELECT email, name, job_title, company, date_joined, last_login FROM users WHERE email = ?",
            (normalized,),
        )
        result = c.fetchone()

    if not result:
        return None

    return {
        "email": result[0],
        "name": result[1],
        "job_title": result[2],
        "company": result[3],
        "date_joined": result[4],
        "last_login": result[5],
    }


def change_password(
    email: str,
    current_password: str,
    new_password: str,
    db_path: str | Path = DB_PATH,
) -> tuple[bool, str]:
    """Change user password after verifying the current password."""
    normalized = normalize_email(email)
    with closing(_connect(db_path)) as conn:
        with conn:
            c = conn.cursor()
            c.execute("SELECT password FROM users WHERE email = ?", (normalized,))
            result = c.fetchone()
            if not result:
                return False, "User not found"

            if not verify_password(result[0], current_password):
                return False, "Current password is incorrect"

            hashed_password = hash_password(new_password)
            c.execute(
                "UPDATE users SET password = ? WHERE email = ?",
                (hashed_password, normalized),
            )
    return True, "Password changed successfully"


def save_ranking_history(
    email: str,
    job_title: str,
    description: str,
    results: pd.DataFrame,
    db_path: str | Path = DB_PATH,
) -> None:
    """Save resume ranking history for the user."""
    normalized = normalize_email(email)
    with closing(_connect(db_path)) as conn:
        with conn:
            c = conn.cursor()
            c.execute(
                "INSERT INTO ranking_history (email, timestamp, job_title, description, results) VALUES (?, ?, ?, ?, ?)",
                (
                    normalized,
                    datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    job_title,
                    description,
                    results.to_json(),
                ),
            )


def get_user_history(
    email: str, db_path: str | Path = DB_PATH
) -> pd.DataFrame:
    """Get resume ranking history for the user."""
    normalized = normalize_email(email)
    query = (
        "SELECT id, timestamp, job_title, description, results "
        "FROM ranking_history WHERE email = ? ORDER BY timestamp DESC"
    )
    with closing(_connect(db_path)) as conn:
        return pd.read_sql_query(query, conn, params=(normalized,))


def extract_text_from_pdf(file) -> tuple[str | None, str | None]:
    """Extract text from a PDF file. Returns (text, error_message)."""
    try:
        pdf = PdfReader(file)
        pages = []
        for page in pdf.pages:
            page_text = page.extract_text()
            if page_text and page_text.strip():
                pages.append(page_text.strip())
        text = "\n".join(pages).strip()
        if not text:
            return None, "No readable text found."
        return text, None
    except Exception as exc:
        return None, f"Error extracting text: {exc}"


def rank_resumes(job_description: str, resumes: list[str]) -> list[float]:
    """Rank resumes based on TF-IDF cosine similarity to the job description."""
    if not resumes:
        return []
    if not job_description or not job_description.strip():
        return [0.0] * len(resumes)

    documents = [job_description] + resumes
    try:
        vectors = TfidfVectorizer(stop_words="english").fit_transform(documents).toarray()
    except ValueError:
        return [0.0] * len(resumes)

    job_vector = vectors[0]
    resume_vectors = vectors[1:]
    scores = cosine_similarity([job_vector], resume_vectors).flatten()
    return [float(score) for score in scores]


def results_to_csv_bytes(results_df: pd.DataFrame) -> bytes:
    """Serialize ranked resume results to UTF-8 CSV bytes."""
    return results_df.to_csv(index=False).encode("utf-8")


def results_to_excel_bytes(results_df: pd.DataFrame) -> bytes:
    """Serialize ranked resume results to XLSX bytes."""
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        results_df.to_excel(writer, index=False)
    buffer.seek(0)
    return buffer.getvalue()


def find_keyword_overlap(
    job_description: str, resume_text: str, top_n: int = 8
) -> list[str]:
    """Return up to top_n shared non-trivial terms between job_description and resume_text."""
    if not job_description or not resume_text or top_n <= 0:
        return []
    try:
        vec = TfidfVectorizer(stop_words="english")
        matrix = vec.fit_transform([job_description, resume_text]).toarray()
    except ValueError:
        return []

    features = vec.get_feature_names_out()
    jd_weights, res_weights = matrix[0], matrix[1]
    shared = [
        (features[i], float(jd_weights[i] * res_weights[i]))
        for i in range(len(features))
        if jd_weights[i] > 0 and res_weights[i] > 0
    ]
    shared.sort(key=lambda item: (-item[1], item[0]))
    return [term for term, _ in shared[:top_n]]
