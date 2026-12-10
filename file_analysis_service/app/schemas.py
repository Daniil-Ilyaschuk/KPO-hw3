from __future__ import annotations

from typing import List, Literal

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: str = Field(..., examples=["ok"])
    service: str = Field(..., examples=["file_analysis_service"])


class AnalyzeRequest(BaseModel):
    submission_id: str = Field(..., min_length=1, description="ID сдачи из File Storing Service")
    student_name: str = Field(..., min_length=1, description="ФИО или логин студента")
    assignment_id: str = Field(..., min_length=1, description="Идентификатор задания (например, hw3)")
    attempt_number: int = Field(default=1, ge=1, description="Номер попытки сдачи")
    filename: str = Field(..., min_length=1, description="Исходное имя загруженного файла")


class CheckStepSchema(BaseModel):
    step: str = Field(..., description="Название этапа проверки")
    passed: bool = Field(..., description="Успешно ли пройден этап")
    message: str = Field(..., description="Подробный результат проверки")


class BuildReportResponse(BaseModel):
    report_id: str = Field(..., description="Уникальный ID отчёта анализа")
    submission_id: str = Field(..., description="ID связанной сдачи")
    student_name: str = Field(..., description="Студент")
    assignment_id: str = Field(..., description="Задание")
    attempt_number: int = Field(..., ge=1, description="Номер попытки")
    filename: str = Field(..., description="Имя проверенного файла")
    status: Literal["SUCCESS", "FAILED"] = Field(..., description="Статус сборки")
    is_buildable: bool = Field(..., description="Итоговый флаг «собралось / не собралось»")
    detected_project_type: str = Field(..., description="Определённый тип проекта")
    files_count: int = Field(..., ge=0, description="Общее число файлов в артефакте")
    source_files_count: int = Field(..., ge=0, description="Число файлов исходного кода")
    size_bytes: int = Field(..., ge=0, description="Размер артефакта в байтах")
    summary: str = Field(..., description="Краткий вердикт проверки")
    checks: List[CheckStepSchema] = Field(..., description="Детализация шагов проверки")
    build_log: List[str] = Field(..., description="Построчный лог проверки")
    created_at: str = Field(..., description="Время формирования отчёта (UTC ISO-8601)")


class AssignmentSummaryResponse(BaseModel):
    assignment_id: str = Field(..., description="Идентификатор задания")
    total_reports: int = Field(..., ge=0, description="Всего проверенных сдач")
    passed_count: int = Field(..., ge=0, description="Количество зелёных билдов (SUCCESS)")
    failed_count: int = Field(..., ge=0, description="Количество красных билдов (FAILED)")
    success_rate: float = Field(..., ge=0.0, le=100.0, description="Процент успешных сборок")
    reports: List[BuildReportResponse] = Field(..., description="Список отчётов по заданию")