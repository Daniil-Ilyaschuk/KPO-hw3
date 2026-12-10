from __future__ import annotations

import os
from typing import Any, Dict, List, Optional
from urllib.parse import quote

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import HTMLResponse, JSONResponse, Response

from app.clients import FileAnalysisClient, FileStoringClient, UpstreamServiceError
from app.schemas import (
    AssignmentSummarySchema,
    BuildReportSchema,
    GatewayHealthResponse,
    ServiceHealthItem,
    SubmissionSchema,
    SubmissionWithReportResponse,
)
from app.templates import (
    render_assignment_dashboard,
    render_error_page,
    render_home_page,
    render_report_card,
)

FILE_STORING_SERVICE_URL = os.getenv(
    "FILE_STORING_SERVICE_URL",
    "http://file_storing_service:8001",
)
FILE_ANALYSIS_SERVICE_URL = os.getenv(
    "FILE_ANALYSIS_SERVICE_URL",
    "http://file_analysis_service:8002",
)
HTTP_TIMEOUT_SECONDS = float(os.getenv("HTTP_TIMEOUT_SECONDS", "10.0"))

storing_client = FileStoringClient(
    base_url=FILE_STORING_SERVICE_URL,
    timeout_seconds=HTTP_TIMEOUT_SECONDS,
)
analysis_client = FileAnalysisClient(
    base_url=FILE_ANALYSIS_SERVICE_URL,
    timeout_seconds=HTTP_TIMEOUT_SECONDS,
)

app = FastAPI(
    title="ВышBuild — API Gateway",
    description=(
        "Единая точка входа учебного CI-лайт сервиса «ВышBuild»."
        "Оркестрирует синхронное взаимодействие между File Storing Service и File Analysis Service."
    ),
    version="1.0.0",
)


@app.exception_handler(UpstreamServiceError)
def upstream_error_handler(_: Request, exc: UpstreamServiceError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "detail": {
                "error": "upstream_service_error",
                "service": exc.service_name,
                "message": exc.message,
            }
        },
    )


@app.get("/health", response_model=GatewayHealthResponse, tags=["System"])
def health() -> GatewayHealthResponse:
    store_ok, store_err = storing_client.check_health()
    analysis_ok, analysis_err = analysis_client.check_health()

    overall = "ok" if (store_ok and analysis_ok) else "degraded"
    return GatewayHealthResponse(
        status=overall,  # type: ignore[arg-type]
        dependencies={
            "file_storing_service": ServiceHealthItem(
                status="ok" if store_ok else "unavailable",
                detail=store_err,
            ),
            "file_analysis_service": ServiceHealthItem(
                status="ok" if analysis_ok else "unavailable",
                detail=analysis_err,
            ),
        },
    )


# --- Основные REST API сценарии ---

@app.post(
    "/submissions",
    response_model=SubmissionWithReportResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Submissions"],
    summary="Сдать работу: синхронно сохранить файл и выполнить проверку сборки",
)
def submit_homework(
    student_name: str = Form(..., description="ФИО или логин студента"),
    assignment_id: str = Form(..., description="Идентификатор задания (например, hw3)"),
    file: UploadFile = File(..., description="Архив .zip или файл с исходным кодом"),
) -> Any:
    clean_student = student_name.strip()
    clean_assignment = assignment_id.strip()

    if not clean_student:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Поле student_name не может быть пустым.",
        )
    if not clean_assignment:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Поле assignment_id не может быть пустым.",
        )

    #1 Синхронное сохранение артефакта в File Storing Service
    try:
        submission_data: Dict[str, Any] = storing_client.upload_submission(
            student_name=clean_student,
            assignment_id=clean_assignment,
            filename=file.filename or "artifact.bin",
            content_type=file.content_type or "application/octet-stream",
            stream=file.file,
        )
    finally:
        file.file.close()

    #2 Синхронный запуск анализа в File Analysis Service
    try:
        report_data: Dict[str, Any] = analysis_client.analyze_submission(
            submission_id=submission_data["submission_id"],
            student_name=submission_data["student_name"],
            assignment_id=submission_data["assignment_id"],
            attempt_number=submission_data["attempt_number"],
            filename=submission_data["filename"],
        )
    except UpstreamServiceError as exc:
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "detail": {
                    "error": "partial_failure",
                    "failed_service": exc.service_name,
                    "message": (
                        f"Файл успешно сохранён (submission_id='{submission_data['submission_id']}'), "
                        f"но этап анализа не выполнен: {exc.message} "
                        f"Повторите проверку через POST /submissions/{submission_data['submission_id']}/reanalyze."
                    ),
                    "submission": submission_data,
                }
            },
        )

    report_id = report_data["report_id"]
    encoded_assignment = quote(submission_data["assignment_id"], safe="")

    return SubmissionWithReportResponse(
        submission=SubmissionSchema(**submission_data),
        report=BuildReportSchema(**report_data),
        report_view_url=f"/ui/reports/{report_id}",
        assignment_view_url=f"/ui/assignments/{encoded_assignment}",
    )


@app.post(
    "/submissions/{submission_id}/reanalyze",
    response_model=BuildReportSchema,
    status_code=status.HTTP_201_CREATED,
    tags=["Submissions"],
    summary="Повторно запустить анализ для уже сохранённой сдачи",
)
def reanalyze_submission(submission_id: str) -> BuildReportSchema:
    submission_data = storing_client.get_submission(submission_id)
    report_data = analysis_client.analyze_submission(
        submission_id=submission_data["submission_id"],
        student_name=submission_data["student_name"],
        assignment_id=submission_data["assignment_id"],
        attempt_number=submission_data["attempt_number"],
        filename=submission_data["filename"],
    )
    return BuildReportSchema(**report_data)


@app.get(
    "/submissions",
    response_model=List[SubmissionSchema],
    tags=["Submissions"],
    summary="Получить список всех сдач (с опциональной фильтрацией)",
)
def list_submissions(
    assignment_id: Optional[str] = Query(default=None),
    student_name: Optional[str] = Query(default=None),
) -> List[SubmissionSchema]:
    items = storing_client.list_submissions(
        assignment_id=assignment_id,
        student_name=student_name,
    )
    return [SubmissionSchema(**item) for item in items]


@app.get(
    "/submissions/{submission_id}",
    response_model=SubmissionSchema,
    tags=["Submissions"],
    summary="Получить метаданные сдачи по ID",
)
def get_submission(submission_id: str) -> SubmissionSchema:
    return SubmissionSchema(**storing_client.get_submission(submission_id))


@app.get(
    "/submissions/{submission_id}/file",
    tags=["Submissions"],
    summary="Скачать сохранённый файл-артефакт",
)
def download_submission_file(submission_id: str) -> Response:
    content, media_type, content_disposition = storing_client.download_file(submission_id)
    headers: Dict[str, str] = {}
    if content_disposition:
        headers["Content-Disposition"] = content_disposition
    return Response(content=content, media_type=media_type, headers=headers)


@app.get(
    "/submissions/{submission_id}/report",
    response_model=BuildReportSchema,
    tags=["Reports"],
    summary="Получить последний build-отчёт по ID сдачи",
)
def get_report_by_submission(submission_id: str) -> BuildReportSchema:
    return BuildReportSchema(**analysis_client.get_report_by_submission(submission_id))


@app.get(
    "/reports/{report_id}",
    response_model=BuildReportSchema,
    tags=["Reports"],
    summary="Получить build-отчёт по его ID",
)
def get_report(report_id: str) -> BuildReportSchema:
    return BuildReportSchema(**analysis_client.get_report(report_id))


@app.get(
    "/assignments/{assignment_id}/reports",
    response_model=AssignmentSummarySchema,
    tags=["Reports"],
    summary="Сводка преподавателя: статусы и отчёты по всем сдачам задания",
)
def get_assignment_reports(assignment_id: str) -> AssignmentSummarySchema:
    return AssignmentSummarySchema(
        **analysis_client.get_assignment_reports(assignment_id)
    )


# --- HTML-визуализация (карточка билда и дашборд преподавателя) ---

@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def ui_home() -> HTMLResponse:
    return HTMLResponse(content=render_home_page())


@app.get("/ui/reports/{report_id}", response_class=HTMLResponse, include_in_schema=False)
def ui_report_card(report_id: str) -> HTMLResponse:
    try:
        report = analysis_client.get_report(report_id)
    except UpstreamServiceError as exc:
        return HTMLResponse(
            status_code=exc.status_code,
            content=render_error_page(
                title="Не удалось загрузить карточку билда",
                status_code=exc.status_code,
                message=exc.message,
            ),
        )
    return HTMLResponse(content=render_report_card(report))


@app.get("/ui/assignments/{assignment_id}", response_class=HTMLResponse, include_in_schema=False)
def ui_assignment_dashboard(assignment_id: str) -> HTMLResponse:
    try:
        summary = analysis_client.get_assignment_reports(assignment_id)
    except UpstreamServiceError as exc:
        return HTMLResponse(
            status_code=exc.status_code,
            content=render_error_page(
                title="Не удалось загрузить сводку по заданию",
                status_code=exc.status_code,
                message=exc.message,
            ),
        )
    return HTMLResponse(content=render_assignment_dashboard(summary))