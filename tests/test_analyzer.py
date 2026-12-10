from __future__ import annotations

import io
import sys
import unittest
import zipfile
from pathlib import Path
from typing import Dict

ANALYSIS_SERVICE_DIR = Path(__file__).resolve().parent.parent / "file_analysis_service"
if str(ANALYSIS_SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(ANALYSIS_SERVICE_DIR))

from app.analyzer import analyze_artifact  # noqa: E402


def _make_zip(files: Dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in files.items():
            zf.writestr(name, data)
    return buffer.getvalue()


class TestBuildAnalyzer(unittest.TestCase):
    def test_empty_file_fails(self) -> None:
        result = analyze_artifact("empty.py", b"")
        self.assertFalse(result.is_buildable)
        self.assertEqual(result.status, "FAILED")
        self.assertEqual(result.size_bytes, 0)

    def test_valid_single_python_file_succeeds(self) -> None:
        result = analyze_artifact("solution.py", b'print("ok")\n')
        self.assertTrue(result.is_buildable)
        self.assertEqual(result.status, "SUCCESS")
        self.assertEqual(result.detected_project_type, "Python")
        self.assertEqual(result.source_files_count, 1)

    def test_python_syntax_error_fails(self) -> None:
        result = analyze_artifact("broken.py", b"def bad(:\n    pass\n")
        self.assertFalse(result.is_buildable)
        self.assertEqual(result.status, "FAILED")
        self.assertIn("Синтаксическая ошибка Python", result.summary)

    def test_single_readme_file_fails(self) -> None:
        result = analyze_artifact("README.md", b"# My Homework\n")
        self.assertFalse(result.is_buildable)
        self.assertEqual(result.status, "FAILED")
        self.assertEqual(result.source_files_count, 0)

    def test_corrupted_zip_fails(self) -> None:
        result = analyze_artifact("broken.zip", b"not-a-valid-zip-content")
        self.assertFalse(result.is_buildable)
        self.assertEqual(result.status, "FAILED")
        self.assertEqual(result.detected_project_type, "Invalid ZIP")

    def test_zip_with_only_readme_fails(self) -> None:
        archive = _make_zip({"README.md": b"# Only docs here\n"})
        result = analyze_artifact("only_readme.zip", archive)
        self.assertFalse(result.is_buildable)
        self.assertEqual(result.status, "FAILED")
        self.assertEqual(result.source_files_count, 0)
        self.assertIn("только документацию", result.summary)

    def test_valid_python_zip_project_succeeds(self) -> None:
        archive = _make_zip(
            {
                "README.md": b"# Project\n",
                "requirements.txt": b"fastapi\n",
                "app/main.py": b'def greet() -> str:\n    return "hi"\n\nif __name__ == "__main__":\n    print(greet())\n',
                "__MACOSX/._main.py": b"\x00\x05\x16\x07",
                ".DS_Store": b"\x00\x00\x00\x01",
            }
        )
        result = analyze_artifact("hw3_final.zip", archive)
        self.assertTrue(result.is_buildable)
        self.assertEqual(result.status, "SUCCESS")
        self.assertEqual(result.detected_project_type, "Python")
        self.assertEqual(result.files_count, 3)  # служебные файлы macOS проигнорированы
        self.assertEqual(result.source_files_count, 1)

    def test_zip_without_entrypoint_or_config_fails(self) -> None:
        archive = _make_zip({"utils/helper.py": b"def add(a, b):\n    return a + b\n"})
        result = analyze_artifact("no_entry.zip", archive)
        self.assertFalse(result.is_buildable)
        self.assertEqual(result.status, "FAILED")
        self.assertIn("Не найдены точка входа", result.summary)

    def test_valid_cpp_cmake_zip_succeeds(self) -> None:
        archive = _make_zip(
            {
                "CMakeLists.txt": b"cmake_minimum_required(VERSION 3.16)\nproject(demo)\n",
                "src/main.cpp": b'#include <iostream>\nint main() { std::cout << "ok"; return 0; }\n',
            }
        )
        result = analyze_artifact("cpp_hw.zip", archive)
        self.assertTrue(result.is_buildable)
        self.assertEqual(result.status, "SUCCESS")
        self.assertEqual(result.detected_project_type, "C/C++")

    def test_zip_with_syntax_error_inside_python_file_fails(self) -> None:
        archive = _make_zip(
            {
                "main.py": b'if __name__ == "__main__":\n    print("ok")\n',
                "broken_module.py": b"class Foo(\n",
            }
        )
        result = analyze_artifact("bad_py.zip", archive)
        self.assertFalse(result.is_buildable)
        self.assertEqual(result.status, "FAILED")
        self.assertIn("broken_module.py", result.summary)


if __name__ == "__main__":
    unittest.main()