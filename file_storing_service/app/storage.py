from __future__ import annotations

import hashlib
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import BinaryIO, List, Optional

CHUNK_SIZE = 1024 * 1024  # 1 МБ


class FileTooLargeError(Exception):
    """Загружаемый файл превышает допустимый лимит размера."""


@dataclass(frozen=True)
class SubmissionRecord:
    submission_id: str
    student_name: str
    assignment_id: str
    attempt_number: int
    original_filename: str
    stored_filename: str
    content_type: str
    size_bytes: int
    sha256: str
    created_at: str


class SubmissionStorage:
    """
    Изолированное хранилище File Storing Service:
    бинарные артефакты лежат на диске (Docker volume),
    метаданные сдач — в собственной БД SQLite
    """

    def __init__(
        self,
        db_path: Path,
        artifacts_dir: Path,
        max_file_size_bytes: int,
    ) -> None:
        self._db_path = db_path
        self._artifacts_dir = artifacts_dir.resolve()
        self._max_file_size_bytes = max_file_size_bytes

    def init_storage(self) -> None:
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._artifacts_dir.mkdir(parents=True, exist_ok=True)

        conn = self._connect()
        try:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS submissions (
                    submission_id TEXT PRIMARY KEY,
                    student_name TEXT NOT NULL,
                    assignment_id TEXT NOT NULL,
                    attempt_number INTEGER NOT NULL,
                    original_filename TEXT NOT NULL,
                    stored_filename TEXT NOT NULL,
                    content_type TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL,
                    sha256 TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_submissions_assignment_student
                ON submissions (assignment_id, student_name)
                """
            )
        finally:
            conn.close()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path, timeout=10.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        return conn

    @staticmethod
    def _sanitize_filename(raw_name: Optional[str]) -> str:
        if not raw_name:
            return "artifact.bin"
        cleaned = raw_name.replace("\\", "/").split("/")[-1].strip()
        return cleaned or "artifact.bin"

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> SubmissionRecord:
        return SubmissionRecord(
            submission_id=row["submission_id"],
            student_name=row["student_name"],
            assignment_id=row["assignment_id"],
            attempt_number=row["attempt_number"],
            original_filename=row["original_filename"],
            stored_filename=row["stored_filename"],
            content_type=row["content_type"],
            size_bytes=row["size_bytes"],
            sha256=row["sha256"],
            created_at=row["created_at"],
        )

    def save_submission(
        self,
        student_name: str,
        assignment_id: str,
        raw_filename: Optional[str],
        content_type: Optional[str],
        stream: BinaryIO,
    ) -> SubmissionRecord:
        submission_id = str(uuid.uuid4())
        original_filename = self._sanitize_filename(raw_filename)
        stored_filename = f"{submission_id}.bin"
        stored_path = self._artifacts_dir / stored_filename
        safe_content_type = (content_type or "application/octet-stream").strip()
        created_at = datetime.now(timezone.utc).isoformat()

        hasher = hashlib.sha256()
        total_bytes = 0

        try:
            with stored_path.open("wb") as target:
                while True:
                    chunk = stream.read(CHUNK_SIZE)
                    if not chunk:
                        break
                    total_bytes += len(chunk)
                    if total_bytes > self._max_file_size_bytes:
                        raise FileTooLargeError(
                            f"Размер файла превышает лимит "
                            f"{self._max_file_size_bytes // (1024 * 1024)} МБ."
                        )
                    hasher.update(chunk)
                    target.write(chunk)
        except Exception:
            stored_path.unlink(missing_ok=True)
            raise

        digest = hasher.hexdigest()

        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                """
                SELECT COALESCE(MAX(attempt_number), 0) AS max_attempt
                FROM submissions
                WHERE assignment_id = ? AND student_name = ?
                """,
                (assignment_id, student_name),
            ).fetchone()
            attempt_number = int(row["max_attempt"]) + 1

            conn.execute(
                """
                INSERT INTO submissions (
                    submission_id,
                    student_name,
                    assignment_id,
                    attempt_number,
                    original_filename,
                    stored_filename,
                    content_type,
                    size_bytes,
                    sha256,
                    created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    submission_id,
                    student_name,
                    assignment_id,
                    attempt_number,
                    original_filename,
                    stored_filename,
                    safe_content_type,
                    total_bytes,
                    digest,
                    created_at,
                ),
            )
            conn.commit()
        except Exception:
            conn.rollback()
            stored_path.unlink(missing_ok=True)
            raise
        finally:
            conn.close()

        return SubmissionRecord(
            submission_id=submission_id,
            student_name=student_name,
            assignment_id=assignment_id,
            attempt_number=attempt_number,
            original_filename=original_filename,
            stored_filename=stored_filename,
            content_type=safe_content_type,
            size_bytes=total_bytes,
            sha256=digest,
            created_at=created_at,
        )

    def get_submission(self, submission_id: str) -> Optional[SubmissionRecord]:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT * FROM submissions WHERE submission_id = ?",
                (submission_id,),
            ).fetchone()
            return self._row_to_record(row) if row else None
        finally:
            conn.close()

    def list_submissions(
        self,
        assignment_id: Optional[str] = None,
        student_name: Optional[str] = None,
    ) -> List[SubmissionRecord]:
        clauses: List[str] = []
        params: List[str] = []

        if assignment_id:
            clauses.append("assignment_id = ?")
            params.append(assignment_id)
        if student_name:
            clauses.append("student_name = ?")
            params.append(student_name)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        query = f"SELECT * FROM submissions {where_sql} ORDER BY created_at DESC"

        conn = self._connect()
        try:
            rows = conn.execute(query, params).fetchall()
            return [self._row_to_record(row) for row in rows]
        finally:
            conn.close()

    def get_artifact_path(self, record: SubmissionRecord) -> Optional[Path]:
        candidate = (self._artifacts_dir / record.stored_filename).resolve()
        if candidate.parent != self._artifacts_dir or not candidate.is_file():
            return None
        return candidate