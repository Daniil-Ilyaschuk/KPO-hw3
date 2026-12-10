from __future__ import annotations

import html
from typing import Any, Dict, List
from urllib.parse import quote

BASE_STYLES = """
<style>
  :root {
    --bg: #0f172a;
    --card: #1e293b;
    --border: #334155;
    --text: #e2e8f0;
    --muted: #94a3b8;
    --green: #22c55e;
    --green-bg: rgba(34, 197, 94, 0.14);
    --red: #ef4444;
    --red-bg: rgba(239, 68, 68, 0.14);
    --accent: #38bdf8;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    padding: 32px 20px;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    background: var(--bg);
    color: var(--text);
    line-height: 1.5;
  }
  .container { max-width: 960px; margin: 0 auto; }
  .header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 12px;
    margin-bottom: 24px;
  }
  .brand { font-size: 24px; font-weight: 700; color: #fff; text-decoration: none; }
  .subtitle { color: var(--muted); font-size: 14px; }
  .nav a {
    color: var(--accent);
    text-decoration: none;
    margin-left: 16px;
    font-size: 14px;
  }
  .nav a:hover { text-decoration: underline; }
  .card {
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 20px 24px;
    margin-bottom: 20px;
  }
  .badge {
    display: inline-block;
    padding: 4px 12px;
    border-radius: 999px;
    font-weight: 700;
    font-size: 13px;
    letter-spacing: 0.4px;
  }
  .badge-success { background: var(--green-bg); color: var(--green); border: 1px solid var(--green); }
  .badge-failed { background: var(--red-bg); color: var(--red); border: 1px solid var(--red); }
  .meta-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
    gap: 12px;
    margin-top: 16px;
  }
  .meta-item {
    background: rgba(15, 23, 42, 0.55);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 10px 12px;
  }
  .meta-label { font-size: 12px; color: var(--muted); }
  .meta-value { font-size: 15px; font-weight: 600; word-break: break-word; }
  table { width: 100%; border-collapse: collapse; margin-top: 12px; }
  th, td {
    text-align: left;
    padding: 10px 12px;
    border-bottom: 1px solid var(--border);
    font-size: 14px;
  }
  th { color: var(--muted); font-weight: 600; }
  .log-box {
    background: #020617;
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 16px;
    font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
    font-size: 13px;
    overflow-x: auto;
    white-space: pre-wrap;
  }
  .log-pass { color: #86efac; }
  .log-fail { color: #fca5a5; }
  .log-info { color: #93c5fd; }
  .btn {
    display: inline-block;
    background: var(--accent);
    color: #0f172a;
    border: none;
    border-radius: 8px;
    padding: 9px 16px;
    font-weight: 600;
    font-size: 14px;
    cursor: pointer;
    text-decoration: none;
  }
  .btn-secondary {
    background: transparent;
    color: var(--text);
    border: 1px solid var(--border);
  }
  .form-row { margin-bottom: 14px; }
  label { display: block; font-size: 13px; color: var(--muted); margin-bottom: 4px; }
  input[type="text"], input[type="file"] {
    width: 100%;
    padding: 9px 12px;
    border-radius: 8px;
    border: 1px solid var(--border);
    background: #0f172a;
    color: var(--text);
    font-size: 14px;
  }
  .alert {
    padding: 12px 16px;
    border-radius: 8px;
    margin-top: 14px;
    font-size: 14px;
  }
  .alert-error { background: var(--red-bg); border: 1px solid var(--red); color: #fecaca; }
  .alert-ok { background: var(--green-bg); border: 1px solid var(--green); color: #bbf7d0; }
</style>
"""


def _page_layout(title: str, body_html: str) -> str:
    safe_title = html.escape(title)
    return f"""<!DOCTYPE html>
<html lang="ru">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{safe_title} — ВышBuild</title>
  {BASE_STYLES}
</head>
<body>
  <div class="container">
    <div class="header">
      <div>
        <a class="brand" href="/">ВышBuild</a>
        <div class="subtitle">Если зелёное — можно спать</div>
      </div>
      <div class="nav">
        <a href="/">Главная</a>
        <a href="/docs">Swagger / OpenAPI</a>
        <a href="/health">Health JSON</a>
      </div>
    </div>
    {body_html}
  </div>
</body>
</html>"""


def render_home_page() -> str:
    body = """
    <div class="card">
      <h2 style="margin-top:0;">Отправить работу на проверку</h2>
      <form id="upload-form">
        <div class="form-row">
          <label for="student_name">Студент (ФИО или логин)</label>
          <input id="student_name" name="student_name" type="text" placeholder="Иван Петров" required />
        </div>
        <div class="form-row">
          <label for="assignment_id">Идентификатор задания</label>
          <input id="assignment_id" name="assignment_id" type="text" value="hw3" required />
        </div>
        <div class="form-row">
          <label for="file">Файл с исходниками (.zip, .py, .cpp и др.)</label>
          <input id="file" name="file" type="file" required />
        </div>
        <button class="btn" type="submit">Загрузить и проверить сборку</button>
      </form>
      <div id="upload-result"></div>
    </div>

    <div class="card">
      <h2 style="margin-top:0;">Сводка преподавателя по заданию</h2>
      <form id="assignment-form" style="display:flex; gap:10px; align-items:flex-end; flex-wrap:wrap;">
        <div style="flex:1; min-width:220px;">
          <label for="lookup_assignment">ID задания</label>
          <input id="lookup_assignment" type="text" value="hw3" required />
        </div>
        <button class="btn btn-secondary" type="submit">Открыть сводку</button>
      </form>
    </div>

    <script>
      document.getElementById("upload-form").addEventListener("submit", async (event) => {
        event.preventDefault();
        const resultEl = document.getElementById("upload-result");
        resultEl.innerHTML = '<div class="alert">Загрузка и синхронный анализ...</div>';

        const formData = new FormData(event.target);
        try {
          const resp = await fetch("/submissions", { method: "POST", body: formData });
          const data = await resp.json();
          if (resp.ok) {
            const cls = data.report.is_buildable ? "alert-ok" : "alert-error";
            resultEl.innerHTML = `
              <div class="alert ${cls}">
                <strong>Статус: ${data.report.status}</strong> — ${data.report.summary}<br/>
                <a href="${data.report_view_url}" style="color:inherit; font-weight:700;">Открыть карточку билда →</a>
              </div>`;
          } else {
            const msg = typeof data.detail === "object" ? data.detail.message : data.detail;
            resultEl.innerHTML = `<div class="alert alert-error"><strong>Ошибка ${resp.status}:</strong> ${msg || "Не удалось обработать запрос."}</div>`;
          }
        } catch (err) {
          resultEl.innerHTML = `<div class="alert alert-error">Сетевая ошибка: ${err}</div>`;
        }
      });

      document.getElementById("assignment-form").addEventListener("submit", (event) => {
        event.preventDefault();
        const id = document.getElementById("lookup_assignment").value.trim();
        if (id) {
          window.location.href = "/ui/assignments/" + encodeURIComponent(id);
        }
      });
    </script>
    """
    return _page_layout("Главная", body)


def render_report_card(report: Dict[str, Any]) -> str:
    is_ok = bool(report["is_buildable"])
    badge_class = "badge-success" if is_ok else "badge-failed"
    badge_text = "GREEN • SUCCESS" if is_ok else "RED • FAILED"

    assignment_id = str(report["assignment_id"])
    assignment_url = f"/ui/assignments/{quote(assignment_id, safe='')}"
    submission_id = str(report["submission_id"])
    download_url = f"/submissions/{quote(submission_id, safe='')}/file"
    reanalyze_url = f"/submissions/{quote(submission_id, safe='')}/reanalyze"

    checks_rows: List[str] = []
    for item in report.get("checks", []):
        passed = bool(item["passed"])
        pill = (
            '<span class="badge badge-success">PASS</span>'
            if passed
            else '<span class="badge badge-failed">FAIL</span>'
        )
        checks_rows.append(
            f"<tr>"
            f"<td>{html.escape(str(item['step']))}</td>"
            f"<td>{pill}</td>"
            f"<td>{html.escape(str(item['message']))}</td>"
            f"</tr>"
        )

    log_lines_html: List[str] = []
    for line in report.get("build_log", []):
        safe_line = html.escape(str(line))
        if safe_line.startswith("[PASS]"):
            cls = "log-pass"
        elif safe_line.startswith("[FAIL]"):
            cls = "log-fail"
        else:
            cls = "log-info"
        log_lines_html.append(f'<div class="{cls}">{safe_line}</div>')

    body = f"""
    <div class="card">
      <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:12px;">
        <div>
          <h2 style="margin:0 0 6px 0;">Карточка билда: {html.escape(str(report["filename"]))}</h2>
          <div class="subtitle">{html.escape(str(report["summary"]))}</div>
        </div>
        <span class="badge {badge_class}">{badge_text}</span>
      </div>

      <div class="meta-grid">
        <div class="meta-item">
          <div class="meta-label">Студент</div>
          <div class="meta-value">{html.escape(str(report["student_name"]))}</div>
        </div>
        <div class="meta-item">
          <div class="meta-label">Задание / Попытка</div>
          <div class="meta-value">{html.escape(assignment_id)} (#{int(report["attempt_number"])})</div>
        </div>
        <div class="meta-item">
          <div class="meta-label">Тип проекта</div>
          <div class="meta-value">{html.escape(str(report["detected_project_type"]))}</div>
        </div>
        <div class="meta-item">
          <div class="meta-label">Файлы / Размер</div>
          <div class="meta-value">{int(report["files_count"])} шт. ({int(report["source_files_count"])} исх.) / {int(report["size_bytes"])} Б</div>
        </div>
      </div>

      <div style="margin-top:16px; display:flex; gap:10px; flex-wrap:wrap;">
        <a class="btn" href="{assignment_url}">Сводка по {html.escape(assignment_id)}</a>
        <a class="btn btn-secondary" href="{download_url}">Скачать артефакт</a>
        <button class="btn btn-secondary" id="reanalyze-btn" type="button">Перезапустить анализ</button>
      </div>
      <div id="reanalyze-status"></div>
    </div>

    <div class="card">
      <h3 style="margin-top:0;">Этапы эвристической проверки</h3>
      <table>
        <thead>
          <tr><th>Этап</th><th>Статус</th><th>Детали</th></tr>
        </thead>
        <tbody>
          {"".join(checks_rows)}
        </tbody>
      </table>
    </div>

    <div class="card">
      <h3 style="margin-top:0;">Build Log</h3>
      <div class="log-box">{"".join(log_lines_html)}</div>
      <div class="subtitle" style="margin-top:10px;">
        Report ID: {html.escape(str(report["report_id"]))} |
        Submission ID: {html.escape(submission_id)} |
        UTC: {html.escape(str(report["created_at"]))}
      </div>
    </div>

    <script>
      document.getElementById("reanalyze-btn").addEventListener("click", async () => {{
        const box = document.getElementById("reanalyze-status");
        box.innerHTML = '<div class="alert">Повторный запуск анализа...</div>';
        try {{
          const resp = await fetch("{reanalyze_url}", {{ method: "POST" }});
          const data = await resp.json();
          if (resp.ok) {{
            window.location.href = "/ui/reports/" + encodeURIComponent(data.report_id);
          }} else {{
            const msg = typeof data.detail === "object" ? data.detail.message : data.detail;
            box.innerHTML = `<div class="alert alert-error">Ошибка ${{resp.status}}: ${{msg}}</div>`;
          }}
        }} catch (err) {{
          box.innerHTML = `<div class="alert alert-error">Сетевая ошибка: ${{err}}</div>`;
        }}
      }});
    </script>
    """
    return _page_layout(f"Отчёт {report['filename']}", body)


def render_assignment_dashboard(summary: Dict[str, Any]) -> str:
    assignment_id = str(summary["assignment_id"])
    rows_html: List[str] = []

    for rep in summary.get("reports", []):
        is_ok = bool(rep["is_buildable"])
        badge = (
            '<span class="badge badge-success">SUCCESS</span>'
            if is_ok
            else '<span class="badge badge-failed">FAILED</span>'
        )
        rep_url = f"/ui/reports/{quote(str(rep['report_id']), safe='')}"
        rows_html.append(
            f"<tr>"
            f"<td>{html.escape(str(rep['student_name']))}</td>"
            f"<td>#{int(rep['attempt_number'])}</td>"
            f"<td>{html.escape(str(rep['filename']))}</td>"
            f"<td>{html.escape(str(rep['detected_project_type']))}</td>"
            f"<td>{badge}</td>"
            f"<td>{html.escape(str(rep['summary']))}</td>"
            f'<td><a style="color:var(--accent);" href="{rep_url}">Карточка →</a></td>'
            f"</tr>"
        )

    table_block = (
        f"""
        <table>
          <thead>
            <tr>
              <th>Студент</th>
              <th>Попытка</th>
              <th>Файл</th>
              <th>Тип</th>
              <th>Статус</th>
              <th>Вердикт</th>
              <th>Отчёт</th>
            </tr>
          </thead>
          <tbody>{"".join(rows_html)}</tbody>
        </table>
        """
        if rows_html
        else '<div class="subtitle">По этому заданию ещё нет проверенных сдач.</div>'
    )

    body = f"""
    <div class="card">
      <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px;">
        <h2 style="margin:0;">Сводка по заданию: {html.escape(assignment_id)}</h2>
        <a class="btn btn-secondary" href="/assignments/{quote(assignment_id, safe='')}/reports">JSON API</a>
      </div>

      <div class="meta-grid">
        <div class="meta-item">
          <div class="meta-label">Всего отчётов</div>
          <div class="meta-value">{int(summary["total_reports"])}</div>
        </div>
        <div class="meta-item">
          <div class="meta-label">Зелёные билды (SUCCESS)</div>
          <div class="meta-value" style="color:var(--green);">{int(summary["passed_count"])}</div>
        </div>
        <div class="meta-item">
          <div class="meta-label">Красные билды (FAILED)</div>
          <div class="meta-value" style="color:var(--red);">{int(summary["failed_count"])}</div>
        </div>
        <div class="meta-item">
          <div class="meta-label">Доля успешных сборок</div>
          <div class="meta-value">{float(summary["success_rate"]):.1f}%</div>
        </div>
      </div>
    </div>

    <div class="card">
      <h3 style="margin-top:0;">Список сдач</h3>
      {table_block}
    </div>
    """
    return _page_layout(f"Сводка {assignment_id}", body)


def render_error_page(title: str, status_code: int, message: str) -> str:
    body = f"""
    <div class="card">
      <span class="badge badge-failed">HTTP {status_code}</span>
      <h2 style="margin:12px 0 8px 0;">{html.escape(title)}</h2>
      <p style="color:var(--muted); margin:0 0 16px 0;">{html.escape(message)}</p>
      <a class="btn" href="/">Вернуться на главную</a>
    </div>
    """
    return _page_layout(f"Ошибка {status_code}", body)