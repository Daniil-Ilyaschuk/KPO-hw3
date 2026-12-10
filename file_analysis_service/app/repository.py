from __future__ import annotations

import json
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

from app.analyzer import AnalysisResult, CheckStep


@dataclass(frozen=True)
class BuildReportRecord:
    report_id: str
    submission_id: str
    student_name: str
    assignment_id: str
    attempt_number: int
    filename: str
    status: str
    is_buildable: bool
    detected_project_type: str
    files_count: int
    source_files_count: int
    size_bytes: int
    summary: str
    checks: List[CheckStep]
    build_log: List[str]
    created_at: str


class ReportRepository:
    """Изолированное SQLite-хранилище отчётов File Analysis Service"""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path

    def init_db(self) -> None:
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = self._connect()
        try:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS build_reports (
                    report_id TEXT PRIMARY KEY,
                    submission_id TEXT NOT NULL,
                    student_name TEXT NOT NULL,
                    assignment_id TEXT NOT NULL,
                    attempt_number INTEGER NOT NULL,
                    filename TEXT NOT NULL,
                    status TEXT NOT NULL,
                    is_buildable INTEGER NOT NULL,
                    detected_project_type TEXT NOT NULL,
                    files_count INTEGER NOT NULL,
                    source_files_count INTEGER NOT NULL,
                    size_bytes INTEGER NOT NULL,
                    summary TEXT NOT NULL,
                    checks_json TEXT NOT NULL,
                    build_log_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_reports_assignment
                ON build_reports (assignment_id, created_at DESC)
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_reports_submission
                ON build_reports (submission_id, created_at DESC)
                """
            )
        finally:
            conn.close()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path, timeout=10.0)
        conn.row_factory = sqlite3.Row
        return conn

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> BuildReportRecord:
        raw_checks = json.loads(row["checks_json"])
        checks = [
            CheckStep(
                step=item["step"],
                passed=bool(item["passed"]),
                message=item["message"],
            )
            for item in raw_checks
        ]
        build_log = json.loads(row["build_log_json"])
        return BuildReportRecord(
            report_id=row["report_id"],
            submission_id=row["submission_id"],
            student_name=row["student_name"],
            assignment_id=row["assignment_id"],
            attempt_number=row["attempt_number"],
            filename=row["filename"],
            status=row["status"],
            is_buildable=bool(row["is_buildable"]),
            detected_project_type=row["detected_project_type"],
            files_count=row["files_count"],
            source_files_count=row["source_files_count"],
            size_bytes=row["size_bytes"],
            summary=row["summary"],
            checks=checks,
            build_log=build_log,
            created_at=row["created_at"],
        )

    def save_report(
        self,
        submission_id: str,
        student_name: str,
        assignment_id: str,
        attempt_number: int,
        filename: str,
        analysis: AnalysisResult,
    ) -> BuildReportRecord:
        report_id = str(uuid.uuid4())
        created_at = datetime.now(timezone.utc).isoformat()
        checks_json = json.dumps(
            [
                {"step": c.step, "passed": c.passed, "message": c.message}
                for c in analysis.checks
            ],
            ensure_ascii=False,
        )
        build_log_json = json.dumps(analysis.build_log, ensure_ascii=False)

        conn = self._connect()
        try:
            with conn:
                conn.execute(
                    """
                    INSERT INTO build_reports (
                        report_id,
                        submission_id,
                        student_name,
                        assignment_id,
                        attempt_number,
                        filename,
                        status,
                        is_buildable,
                        detected_project_type,
                        files_count,
                        source_files_count,
                        size_bytes,
                        summary,
                        checks_json,
                        build_log_json,
                        created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        report_id,
                        submission_id,
                        student_name,
                        assignment_id,
                        attempt_number,
                        filename,
                        analysis.status,
                        1 if analysis.is_buildable else 0,
                        analysis.detected_project_type,
                        analysis.files_count,
                        analysis.source_files_count,
                        analysis.size_bytes,
                        analysis.summary,
                        checks_json,
                        build_log_json,
                        created_at,
                    ),
                )
        finally:
            conn.close()

        return BuildReportRecord(
            report_id=report_id,
            submission_id=submission_id,
            student_name=student_name,
            assignment_id=assignment_id,
            attempt_number=attempt_number,
            filename=filename,
            status=analysis.status,
            is_buildable=analysis.is_buildable,
            detected_project_type=analysis.detected_project_type,
            files_count=analysis.files_count,
            source_files_count=analysis.source_files_count,
            size_bytes=analysis.size_bytes,
            summary=analysis.summary,
            checks=analysis.checks,
            build_log=analysis.build_log,
            created_at=created_at,
        )

    def get_report(self, report_id: str) -> Optional[BuildReportRecord]:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT * FROM build_reports WHERE report_id = ?",
                (report_id,),
            ).fetchone()
            return self._row_to_record(row) if row else None
        finally:
            conn.close()

    def get_latest_by_submission(self, submission_id: str) -> Optional[BuildReportRecord]:
        conn = self._connect()
        try:
            row = conn.execute(
                """
                SELECT * FROM build_reports
                WHERE submission_id = ?
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (submission_id,),
            ).fetchone()
            return self._row_to_record(row) if row else None
        finally:
            conn.close()

    def list_by_assignment(self, assignment_id: str) -> List[BuildReportRecord]:
        conn = self._connect()
        try:
            rows = conn.execute(
                """
                SELECT * FROM build_reports
                WHERE assignment_id = ?
                ORDER BY created_at DESC
                """,
                (assignment_id,),
            ).fetchall()
            return [self._row_to_record(row) for row in rows]
        finally:
            conn.close()