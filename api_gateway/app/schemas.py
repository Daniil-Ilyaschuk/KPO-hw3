from __future__ import annotations

from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, Field


class ServiceHealthItem(BaseModel):
    status: Literal["ok", "unavailable"]
    detail: Optional[str] = None


class GatewayHealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    service: str = Field(default="api_gateway")
    dependencies: Dict[str, ServiceHealthItem]


class SubmissionSchema(BaseModel):
    submission_id: str
    student_name: str
    assignment_id: str
    attempt_number: int
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    created_at: str
    download_url: str


class CheckStepSchema(BaseModel):
    step: str
    passed: bool
    message: str


class BuildReportSchema(BaseModel):
    report_id: str
    submission_id: str
    student_name: str
    assignment_id: str
    attempt_number: int
    filename: str
    status: Literal["SUCCESS", "FAILED"]
    is_buildable: bool
    detected_project_type: str
    files_count: int
    source_files_count: int
    size_bytes: int
    summary: str
    checks: List[CheckStepSchema]
    build_log: List[str]
    created_at: str


class AssignmentSummarySchema(BaseModel):
    assignment_id: str
    total_reports: int
    passed_count: int
    failed_count: int
    success_rate: float
    reports: List[BuildReportSchema]


class SubmissionWithReportResponse(BaseModel):
    submission: SubmissionSchema
    report: BuildReportSchema
    report_view_url: str = Field(..., description="HTML-карточка билда")
    assignment_view_url: str = Field(..., description="HTML-сводка по заданию")