from __future__ import annotations

import ast
import io
import zipfile
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Dict, List, Set, Tuple

SOURCE_EXTENSIONS: Set[str] = {
    ".py",
    ".cpp",
    ".cc",
    ".cxx",
    ".c",
    ".h",
    ".hpp",
    ".js",
    ".ts",
    ".jsx",
    ".tsx",
    ".java",
    ".go",
    ".cs",
    ".rs",
    ".kt",
}

DOC_EXTENSIONS: Set[str] = {
    ".md",
    ".txt",
    ".rst",
    ".pdf",
    ".docx",
}

BUILD_CONFIG_FILENAMES: Set[str] = {
    "requirements.txt",
    "pyproject.toml",
    "setup.py",
    "cmakelists.txt",
    "makefile",
    "package.json",
    "pom.xml",
    "build.gradle",
    "go.mod",
    "cargo.toml",
    "dockerfile",
    "docker-compose.yml",
    "docker-compose.yaml",
}

ENTRYPOINT_FILENAMES: Set[str] = {
    "main.py",
    "app.py",
    "run.py",
    "manage.py",
    "main.cpp",
    "main.c",
    "index.js",
    "index.ts",
    "app.js",
    "app.ts",
    "main.go",
    "main.java",
    "program.cs",
    "main.rs",
}

IGNORED_PATH_PARTS: Set[str] = {
    "__macosx",
    "__pycache__",
    ".git",
    ".idea",
    ".vscode",
    "node_modules",
    ".venv",
    "venv",
}

MAX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024  # 50 МБ защита от zip-бомбы
MAX_ARCHIVE_FILES = 2000


@dataclass(frozen=True)
class CheckStep:
    step: str
    passed: bool
    message: str


@dataclass(frozen=True)
class AnalysisResult:
    status: str  # "SUCCESS" | "FAILED"
    is_buildable: bool
    detected_project_type: str
    files_count: int
    source_files_count: int
    size_bytes: int
    summary: str
    checks: List[CheckStep]
    build_log: List[str]


def _is_ignored_member(path_str: str) -> bool:
    parts = [p.lower() for p in PurePosixPath(path_str).parts]
    if not parts:
        return True
    filename = parts[-1]
    if filename in {".ds_store", "thumbs.db"}:
        return True
    return any(part in IGNORED_PATH_PARTS for part in parts)


def _detect_project_type(extensions: Set[str], config_names: Set[str]) -> str:
    if ".py" in extensions or "requirements.txt" in config_names or "pyproject.toml" in config_names:
        return "Python"
    if extensions.intersection({".cpp", ".cc", ".cxx", ".c", ".h", ".hpp"}) or "cmakelists.txt" in config_names:
        return "C/C++"
    if extensions.intersection({".ts", ".tsx", ".js", ".jsx"}) or "package.json" in config_names:
        return "JavaScript/TypeScript"
    if ".java" in extensions or "pom.xml" in config_names or "build.gradle" in config_names:
        return "Java"
    if ".go" in extensions or "go.mod" in config_names:
        return "Go"
    if ".cs" in extensions:
        return "C#"
    if ".rs" in extensions or "cargo.toml" in config_names:
        return "Rust"
    return "Unknown"


def _validate_source_file(path_label: str, raw_bytes: bytes) -> Tuple[bool, str, bool]:
    """
    Проверяет один исходный файл
    Возвращает кортеж: (валиден ли, сообщение, найден ли маркер точки входа)
    """
    ext = PurePosixPath(path_label).suffix.lower()
    try:
        text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError:
        return False, f"Файл '{path_label}' не читается как UTF-8 текст.", False

    if not text.strip():
        return False, f"Исходный файл '{path_label}' пуст.", False

    has_main_marker = (
        '__name__ == "__main__"' in text
        or "__name__ == '__main__'" in text
        or "int main(" in text
        or "func main(" in text
        or "public static void main(" in text
    )

    if ext == ".py":
        try:
            ast.parse(text, filename=path_label)
        except SyntaxError as exc:
            line_info = f"строка {exc.lineno}" if exc.lineno else "неизвестная строка"
            return (
                False,
                f"Синтаксическая ошибка Python в '{path_label}' ({line_info}): {exc.msg}.",
                has_main_marker,
            )

    return True, f"Файл '{path_label}' прошёл проверку.", has_main_marker


def _build_result(
    checks: List[CheckStep],
    detected_project_type: str,
    files_count: int,
    source_files_count: int,
    size_bytes: int,
) -> AnalysisResult:
    is_buildable = all(step.passed for step in checks)
    status = "SUCCESS" if is_buildable else "FAILED"

    if is_buildable:
        summary = (
            f"Сборка зелёная ({detected_project_type}): "
            f"проверено файлов — {files_count}, исходников — {source_files_count}."
        )
    else:
        failed_steps = [c for c in checks if not c.passed]
        first_reason = failed_steps[0].message if failed_steps else "Не пройдены проверки."
        summary = f"Сборка красная: {first_reason}"

    build_log: List[str] = [
        f"[INFO] Тип проекта: {detected_project_type} | Размер: {size_bytes} байт | Файлов: {files_count}"
    ]
    for check in checks:
        marker = "PASS" if check.passed else "FAIL"
        build_log.append(f"[{marker}] {check.step}: {check.message}")
    build_log.append(f"[RESULT] {status} — {summary}")

    return AnalysisResult(
        status=status,
        is_buildable=is_buildable,
        detected_project_type=detected_project_type,
        files_count=files_count,
        source_files_count=source_files_count,
        size_bytes=size_bytes,
        summary=summary,
        checks=checks,
        build_log=build_log,
    )


def _analyze_zip_archive(content: bytes) -> AnalysisResult:
    checks: List[CheckStep] = [
        CheckStep("Размер артефакта", True, f"Файл не пуст ({len(content)} байт).")
    ]

    try:
        zf = zipfile.ZipFile(io.BytesIO(content))
    except zipfile.BadZipFile:
        checks.append(
            CheckStep(
                "Целостность архива",
                False,
                "Архив повреждён или не является корректным ZIP-файлом.",
            )
        )
        return _build_result(checks, "Invalid ZIP", 0, 0, len(content))

    with zf:
        bad_member = zf.testzip()
        if bad_member is not None:
            checks.append(
                CheckStep(
                    "Целостность архива",
                    False,
                    f"Повреждённый элемент внутри ZIP-архива: '{bad_member}'.",
                )
            )
            return _build_result(checks, "Corrupted ZIP", 0, 0, len(content))

        members = [
            info
            for info in zf.infolist()
            if not info.is_dir() and not _is_ignored_member(info.filename)
        ]

        if len(members) > MAX_ARCHIVE_FILES:
            checks.append(
                CheckStep(
                    "Целостность архива",
                    False,
                    f"Слишком много файлов в архиве ({len(members)} > {MAX_ARCHIVE_FILES}).",
                )
            )
            return _build_result(checks, "ZIP", len(members), 0, len(content))

        total_uncompressed = sum(info.file_size for info in members)
        if total_uncompressed > MAX_UNCOMPRESSED_BYTES:
            checks.append(
                CheckStep(
                    "Целостность архива",
                    False,
                    "Распакованный размер архива превышает лимит 50 МБ.",
                )
            )
            return _build_result(checks, "ZIP", len(members), 0, len(content))

        checks.append(
            CheckStep(
                "Целостность архива",
                True,
                f"Корректный ZIP-архив (файлов без служебного мусора: {len(members)}).",
            )
        )

        if not members:
            checks.append(
                CheckStep(
                    "Наличие исходного кода",
                    False,
                    "Архив не содержит файлов.",
                )
            )
            return _build_result(checks, "Empty ZIP", 0, 0, len(content))

        source_members: List[zipfile.ZipInfo] = []
        found_extensions: Set[str] = set()
        found_configs: Set[str] = set()
        found_entrypoints: List[str] = []
        only_docs = True

        for info in members:
            posix_path = PurePosixPath(info.filename)
            name_lower = posix_path.name.lower()
            ext_lower = posix_path.suffix.lower()

            if ext_lower not in DOC_EXTENSIONS:
                only_docs = False
            if name_lower in BUILD_CONFIG_FILENAMES:
                found_configs.add(name_lower)
            if name_lower in ENTRYPOINT_FILENAMES:
                found_entrypoints.append(info.filename)
            if ext_lower in SOURCE_EXTENSIONS:
                source_members.append(info)
                found_extensions.add(ext_lower)

        project_type = _detect_project_type(found_extensions, found_configs)

        if not source_members:
            reason = (
                "Архив содержит только документацию (README/текстовые файлы), исходный код отсутствует."
                if only_docs
                else "В архиве не найдено ни одного файла исходного кода поддерживаемых языков."
            )
            checks.append(CheckStep("Наличие исходного кода", False, reason))
            return _build_result(checks, project_type, len(members), 0, len(content))

        checks.append(
            CheckStep(
                "Наличие исходного кода",
                True,
                f"Найдено исходных файлов: {len(source_members)} ({', '.join(sorted(found_extensions))}).",
            )
        )

        syntax_errors: List[str] = []
        has_main_marker = False
        for info in source_members:
            raw_bytes = zf.read(info.filename)
            ok, msg, main_marker = _validate_source_file(info.filename, raw_bytes)
            if main_marker:
                has_main_marker = True
            if not ok:
                syntax_errors.append(msg)

        if syntax_errors:
            checks.append(
                CheckStep(
                    "Проверка синтаксиса и кодировки",
                    False,
                    " | ".join(syntax_errors[:3]),
                )
            )
        else:
            checks.append(
                CheckStep(
                    "Проверка синтаксиса и кодировки",
                    True,
                    f"Все {len(source_members)} исходных файлов прошли проверку (включая Python AST).",
                )
            )

        has_structure = bool(found_entrypoints or found_configs or has_main_marker)
        if has_structure:
            markers: List[str] = []
            if found_entrypoints:
                markers.append(f"точки входа: {', '.join(found_entrypoints[:3])}")
            if found_configs:
                markers.append(f"конфиги: {', '.join(sorted(found_configs)[:3])}")
            if has_main_marker and not found_entrypoints:
                markers.append("обнаружена функция/блок main")
            checks.append(
                CheckStep(
                    "Структура проекта",
                    True,
                    f"Проект похож на собираемый ({'; '.join(markers)}).",
                )
            )
        else:
            checks.append(
                CheckStep(
                    "Структура проекта",
                    False,
                    "Не найдены точка входа (main.py/main.cpp/index.js и т.п.) "
                    "и файлы сборки (requirements.txt/CMakeLists.txt/Makefile/package.json).",
                )
            )

        return _build_result(
            checks=checks,
            detected_project_type=project_type,
            files_count=len(members),
            source_files_count=len(source_members),
            size_bytes=len(content),
        )


def _analyze_single_file(filename: str, content: bytes) -> AnalysisResult:
    checks: List[CheckStep] = [
        CheckStep("Размер артефакта", True, f"Файл не пуст ({len(content)} байт).")
    ]

    ext = PurePosixPath(filename).suffix.lower()
    project_type = _detect_project_type({ext}, set())

    if ext not in SOURCE_EXTENSIONS:
        reason = (
            f"Загружен файл документации '{filename}', исходный код отсутствует."
            if ext in DOC_EXTENSIONS
            else f"Расширение '{ext or 'без расширения'}' не поддерживается для проверки сборки (ожидается .zip или исходный код)."
        )
        checks.append(CheckStep("Наличие исходного кода", False, reason))
        return _build_result(checks, project_type, 1, 0, len(content))

    checks.append(
        CheckStep(
            "Наличие исходного кода",
            True,
            f"Загружен одиночный файл исходного кода '{filename}'.",
        )
    )

    ok, msg, _ = _validate_source_file(filename, content)
    checks.append(CheckStep("Проверка синтаксиса и кодировки", ok, msg))

    if ok:
        checks.append(
            CheckStep(
                "Структура проекта",
                True,
                "Одиночный исходный файл принят как минимальная единица сборки.",
            )
        )

    return _build_result(
        checks=checks,
        detected_project_type=project_type,
        files_count=1,
        source_files_count=1,
        size_bytes=len(content),
    )


def analyze_artifact(filename: str, content: bytes) -> AnalysisResult:
    """Главная точка эвристического анализа артефакта «на собираемость»"""
    size_bytes = len(content)
    if size_bytes == 0:
        checks = [
            CheckStep(
                "Размер артефакта",
                False,
                f"Файл '{filename}' пуст (0 байт) — проект не может быть собран.",
            )
        ]
        return _build_result(checks, "Empty File", 1, 0, 0)

    ext = PurePosixPath(filename).suffix.lower()
    if ext == ".zip":
        return _analyze_zip_archive(content)

    return _analyze_single_file(filename, content)