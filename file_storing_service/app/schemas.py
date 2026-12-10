from __future__ import annotations

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: str = Field(..., examples=["ok"])
    service: str = Field(..., examples=["file_storing_service"])


class SubmissionResponse(BaseModel):
    submission_id: str = Field(..., description="Уникальный ID сдачи")
    student_name: str = Field(..., description="Имя или идентификатор студента")
    assignment_id: str = Field(..., description="Идентификатор задания (например, hw1)")
    attempt_number: int = Field(..., ge=1, description="Порядковый номер попытки")
    filename: str = Field(..., description="Исходное имя загруженного файла")
    content_type: str = Field(..., description="MIME-тип файла")
    size_bytes: int = Field(..., ge=0, description="Размер файла в байтах")
    sha256: str = Field(..., description="Контрольная сумма SHA-256")
    created_at: str = Field(..., description="Время загрузки в формате UTC ISO-8601")
    download_url: str = Field(..., description="Внутренний путь для скачивания артефакта")