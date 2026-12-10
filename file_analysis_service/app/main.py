from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator

import httpx
from fastapi import FastAPI, HTTPException, status

from app.analyzer import analyze_artifact
from app.repository import BuildReportRecord, ReportRepository
from app.schemas import (
    AnalyzeRequest,
    AssignmentSummaryResponse,
    BuildReportResponse,
    CheckStepSchema,
    HealthResponse,
)

DB_PATH = Path(os.getenv("DB_PATH", "/data/db/analysis.db"))
FILE_STORING_SERVICE_URL = os.getenv(
    "FILE_STORING_SERVICE_URL",
    "http://file_storing_service:8001",
).rstrip("/")
HTTP_TIMEOUT_SECONDS = float(os.getenv("HTTP_TIMEOUT_SECONDS", "10.0"))

repository = ReportRepository(db_path=DB_PATH)


def _to_response(record: BuildReportRecord) -> BuildReportResponse:
    return BuildReportResponse(
        report_id=record.report_id,
        submission_id=record.submission_id,
        student_name=record.student_name,
        assignment_id=record.assignment_id,
        attempt_number=record.attempt_number,
        filename=record.filename,
        status=record.status,  # type: ignore[arg-type]
        is_buildable=record.is_buildable,
        detected_project_type=record.detected_project_type,
        files_count=record.files_count,
        source_files_count=record.source_files_count,
        size_bytes=record.size_bytes,
        summary=record.summary,
        checks=[
            CheckStepSchema(
                step=c.step,
                passed=c.passed,
                message=c.message,
            )
            for c in record.checks
        ],
        build_log=record.build_log,
        created_at=record.created_at,
    )


def _fetch_artifact_bytes(submission_id: str) -> bytes:
    url = f"{FILE_STORING_SERVICE_URL}/submissions/{submission_id}/file"
    try:
        with httpx.Client(timeout=HTTP_TIMEOUT_SECONDS) as client:
            response = client.get(url)
    except httpx.TimeoutException as exc:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail=(
                "File Storing Service не ответил вовремя при скачивании "
                f"артефакта '{submission_id}'."
            ),
        ) from exc
    except httpx.RequestError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "File Storing Service недоступен — невозможно загрузить "
                f"артефакт '{submission_id}' для анализа."
            ),
        ) from exc

    if response.status_code == status.HTTP_404_NOT_FOUND:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Артефакт для сдачи '{submission_id}' не найден в File Storing Service.",
        )

    if response.status_code >= 400:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=(
                f"File Storing Service вернул ошибку {response.status_code} "
                f"при выдаче артефакта '{submission_id}'."
            ),
        )

    return response.content


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    repository.init_db()
    yield


app = FastAPI(
    title="ВышBuild — File Analysis Service",
    description="Микросервис эвристической проверки сдач «на сборку» и хранения build-отчётов.",
    version="1.0.0",
    lifespan=lifespan,
)


@app.get("/health", response_model=HealthResponse, tags=["System"])
def health() -> HealthResponse:
    return HealthResponse(status="ok", service="file_analysis_service")


@app.post(
    "/analyze",
    response_model=BuildReportResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Analysis"],
    summary="Запустить синхронный анализ артефакта и сохранить отчёт",
)
def run_analysis(payload: AnalyzeRequest) -> BuildReportResponse:
    artifact_bytes = _fetch_artifact_bytes(payload.submission_id)
    analysis_result = analyze_artifact(
        filename=payload.filename,
        content=artifact_bytes,
    )
    saved = repository.save_report(
        submission_id=payload.submission_id,
        student_name=payload.student_name.strip(),
        assignment_id=payload.assignment_id.strip(),
        attempt_number=payload.attempt_number,
        filename=payload.filename,
        analysis=analysis_result,
    )
    return _to_response(saved)


@app.get(
    "/reports/{report_id}",
    response_model=BuildReportResponse,
    tags=["Reports"],
    summary="Получить build-отчёт по его ID",
)
def get_report(report_id: str) -> BuildReportResponse:
    record = repository.get_report(report_id)
    if not record:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Отчёт '{report_id}' не найден.",
        )
    return _to_response(record)


@app.get(
    "/submissions/{submission_id}/report",
    response_model=BuildReportResponse,
    tags=["Reports"],
    summary="Получить последний build-отчёт для конкретной сдачи",
)
def get_report_by_submission(submission_id: str) -> BuildReportResponse:
    record = repository.get_latest_by_submission(submission_id)
    if not record:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Для сдачи '{submission_id}' ещё нет build-отчёта.",
        )
    return _to_response(record)


@app.get(
    "/assignments/{assignment_id}/reports",
    response_model=AssignmentSummaryResponse,
    tags=["Reports"],
    summary="Получить сводку и все build-отчёты по заданию",
)
def get_assignment_reports(assignment_id: str) -> AssignmentSummaryResponse:
    records = repository.list_by_assignment(assignment_id.strip())
    total = len(records)
    passed = sum(1 for r in records if r.is_buildable)
    failed = total - passed
    success_rate = round((passed / total) * 100.0, 2) if total > 0 else 0.0

    return AssignmentSummaryResponse(
        assignment_id=assignment_id.strip(),
        total_reports=total,
        passed_count=passed,
        failed_count=failed,
        success_rate=success_rate,
        reports=[_to_response(r) for r in records],
    )