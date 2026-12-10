from __future__ import annotations

from dataclasses import dataclass
from typing import Any, BinaryIO, Dict, List, Optional, Tuple

import httpx


@dataclass
class UpstreamServiceError(Exception):
    service_name: str
    status_code: int
    message: str

    def __str__(self) -> str:
        return f"[{self.service_name}] HTTP {self.status_code}: {self.message}"


class BaseServiceClient:
    """Базовый синхронный HTTP-клиент для межсервисного взаимодействия"""

    def __init__(
        self,
        service_name: str,
        base_url: str,
        timeout_seconds: float = 10.0,
    ) -> None:
        self.service_name = service_name
        self.base_url = base_url.rstrip("/")
        self._timeout = httpx.Timeout(timeout_seconds, connect=3.0)

    def _extract_error_detail(self, response: httpx.Response) -> str:
        try:
            payload = response.json()
            if isinstance(payload, dict) and "detail" in payload:
                return str(payload["detail"])
        except ValueError:
            pass
        text = response.text.strip()
        return text or f"Сервис вернул код {response.status_code}."

    def _request(
        self,
        method: str,
        path: str,
        **kwargs: Any,
    ) -> httpx.Response:
        url = f"{self.base_url}{path}"
        try:
            with httpx.Client(timeout=self._timeout) as client:
                response = client.request(method, url, **kwargs)
        except httpx.TimeoutException as exc:
            raise UpstreamServiceError(
                service_name=self.service_name,
                status_code=504,
                message=f"Сервис '{self.service_name}' не ответил за отведённое время.",
            ) from exc
        except httpx.RequestError as exc:
            raise UpstreamServiceError(
                service_name=self.service_name,
                status_code=503,
                message=f"Сервис '{self.service_name}' временно недоступен.",
            ) from exc

        if response.status_code >= 500:
            raise UpstreamServiceError(
                service_name=self.service_name,
                status_code=502,
                message=(
                    f"Внутренняя ошибка сервиса '{self.service_name}': "
                    f"{self._extract_error_detail(response)}"
                ),
            )

        if response.status_code >= 400:
            raise UpstreamServiceError(
                service_name=self.service_name,
                status_code=response.status_code,
                message=self._extract_error_detail(response),
            )

        return response

    def check_health(self) -> Tuple[bool, Optional[str]]:
        try:
            with httpx.Client(timeout=httpx.Timeout(2.0, connect=1.5)) as client:
                resp = client.get(f"{self.base_url}/health")
            if resp.status_code == 200:
                return True, None
            return False, f"HTTP {resp.status_code}"
        except httpx.RequestError:
            return False, "нет соединения"


class FileStoringClient(BaseServiceClient):
    def __init__(self, base_url: str, timeout_seconds: float = 10.0) -> None:
        super().__init__("file_storing_service", base_url, timeout_seconds)

    def upload_submission(
        self,
        student_name: str,
        assignment_id: str,
        filename: str,
        content_type: str,
        stream: BinaryIO,
    ) -> Dict[str, Any]:
        resp = self._request(
            "POST",
            "/submissions",
            data={
                "student_name": student_name,
                "assignment_id": assignment_id,
            },
            files={
                "file": (filename, stream, content_type),
            },
        )
        return resp.json()

    def list_submissions(
        self,
        assignment_id: Optional[str] = None,
        student_name: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        params: Dict[str, str] = {}
        if assignment_id:
            params["assignment_id"] = assignment_id
        if student_name:
            params["student_name"] = student_name
        resp = self._request("GET", "/submissions", params=params)
        return resp.json()

    def get_submission(self, submission_id: str) -> Dict[str, Any]:
        resp = self._request("GET", f"/submissions/{submission_id}")
        return resp.json()

    def download_file(self, submission_id: str) -> Tuple[bytes, str, Optional[str]]:
        resp = self._request("GET", f"/submissions/{submission_id}/file")
        media_type = resp.headers.get("content-type", "application/octet-stream")
        content_disposition = resp.headers.get("content-disposition")
        return resp.content, media_type, content_disposition


class FileAnalysisClient(BaseServiceClient):
    def __init__(self, base_url: str, timeout_seconds: float = 10.0) -> None:
        super().__init__("file_analysis_service", base_url, timeout_seconds)

    def analyze_submission(
        self,
        submission_id: str,
        student_name: str,
        assignment_id: str,
        attempt_number: int,
        filename: str,
    ) -> Dict[str, Any]:
        resp = self._request(
            "POST",
            "/analyze",
            json={
                "submission_id": submission_id,
                "student_name": student_name,
                "assignment_id": assignment_id,
                "attempt_number": attempt_number,
                "filename": filename,
            },
        )
        return resp.json()

    def get_report(self, report_id: str) -> Dict[str, Any]:
        resp = self._request("GET", f"/reports/{report_id}")
        return resp.json()

    def get_report_by_submission(self, submission_id: str) -> Dict[str, Any]:
        resp = self._request("GET", f"/submissions/{submission_id}/report")
        return resp.json()

    def get_assignment_reports(self, assignment_id: str) -> Dict[str, Any]:
        resp = self._request("GET", f"/assignments/{assignment_id}/reports")
        return resp.json()