from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator, List, Optional

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse

from app.schemas import HealthResponse, SubmissionResponse
from app.storage import FileTooLargeError, SubmissionRecord, SubmissionStorage

STORAGE_DIR = Path(os.getenv("STORAGE_DIR", "/data/artifacts"))
DB_PATH = Path(os.getenv("DB_PATH", "/data/db/storing.db"))
MAX_FILE_SIZE_MB = int(os.getenv("MAX_FILE_SIZE_MB", "20"))

storage = SubmissionStorage(
    db_path=DB_PATH,
    artifacts_dir=STORAGE_DIR,
    max_file_size_bytes=MAX_FILE_SIZE_MB * 1024 * 1024,
)


def _to_response(record: SubmissionRecord) -> SubmissionResponse:
    return SubmissionResponse(
        submission_id=record.submission_id,
        student_name=record.student_name,
        assignment_id=record.assignment_id,
        attempt_number=record.attempt_number,
        filename=record.original_filename,
        content_type=record.content_type,
        size_bytes=record.size_bytes,
        sha256=record.sha256,
        created_at=record.created_at,
        download_url=f"/submissions/{record.submission_id}/file",
    )


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    storage.init_storage()
    yield


app = FastAPI(
    title="ВышBuild — File Storing Service",
    description="Микросервис хранения и выдачи артефактов домашних работ.",
    version="1.0.0",
    lifespan=lifespan,
)


@app.get("/health", response_model=HealthResponse, tags=["System"])
def health() -> HealthResponse:
    return HealthResponse(status="ok", service="file_storing_service")


@app.post(
    "/submissions",
    response_model=SubmissionResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Submissions"],
    summary="Сохранить новую сдачу и файл-артефакт",
)
def create_submission(
    student_name: str = Form(..., description="ФИО или логин студента"),
    assignment_id: str = Form(..., description="Идентификатор задания (например, hw3)"),
    file: UploadFile = File(..., description="Архив или исходный файл работы"),
) -> SubmissionResponse:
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

    try:
        record = storage.save_submission(
            student_name=clean_student,
            assignment_id=clean_assignment,
            raw_filename=file.filename,
            content_type=file.content_type,
            stream=file.file,
        )
    except FileTooLargeError as exc:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=str(exc),
        ) from exc
    finally:
        file.file.close()

    return _to_response(record)


@app.get(
    "/submissions",
    response_model=List[SubmissionResponse],
    tags=["Submissions"],
    summary="Получить список сдач с опциональной фильтрацией",
)
def list_submissions(
    assignment_id: Optional[str] = Query(default=None),
    student_name: Optional[str] = Query(default=None),
) -> List[SubmissionResponse]:
    clean_assignment = assignment_id.strip() if assignment_id else None
    clean_student = student_name.strip() if student_name else None
    records = storage.list_submissions(
        assignment_id=clean_assignment,
        student_name=clean_student,
    )
    return [_to_response(rec) for rec in records]


@app.get(
    "/submissions/{submission_id}",
    response_model=SubmissionResponse,
    tags=["Submissions"],
    summary="Получить метаданные сдачи по ID",
)
def get_submission(submission_id: str) -> SubmissionResponse:
    record = storage.get_submission(submission_id)
    if not record:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Сдача '{submission_id}' не найдена.",
        )
    return _to_response(record)


@app.get(
    "/submissions/{submission_id}/file",
    tags=["Submissions"],
    summary="Скачать сохранённый файл-артефакт",
)
def download_submission_file(submission_id: str) -> FileResponse:
    record = storage.get_submission(submission_id)
    if not record:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Сдача '{submission_id}' не найдена.",
        )

    artifact_path = storage.get_artifact_path(record)
    if not artifact_path:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Файл-артефакт для сдачи '{submission_id}' отсутствует на диске.",
        )

    return FileResponse(
        path=artifact_path,
        media_type=record.content_type or "application/octet-stream",
        filename=record.original_filename,
    )