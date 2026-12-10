# ВышBuild — Учебный CI-лайт сервис проверки сдач ДЗ

> «Если зелёное — можно спать»

Микросервисная серверная часть веб-приложения **«ВышBuild»** с синхронным межсервисным HTTP-взаимодействием, контейнеризацией в Docker Compose, интерактивной документацией Swagger/OpenAPI, Postman-коллекцией и веб-визуализацией отчётов сборки.

**Технологический стек:** Python 3.11, FastAPI, Uvicorn, `httpx`, SQLite (отдельная БД в каждом бизнес-сервисе), Docker / Docker Compose.

---

## 1. Архитектура и разделение ответственности

Система состоит из **двух независимых бизнес-микросервисов** и **API Gateway**, запускаемых в **трёх отдельных Docker-контейнерах**. У каждого бизнес-сервиса собственное изолированное хранилище (отдельный Docker volume и собственная БД SQLite) — общих баз данных и общих файловых томов нет.

```text
                       HTTP (REST / HTML)
   [Клиент / Преподаватель] ──────────► [ API Gateway :8000 ]
                                           │             │
                  1. POST /submissions     │             │ 2. POST /analyze
                     (multipart file)      │             │    GET /reports, /assignments/...
                                           ▼             ▼
                         [ File Storing Service :8001 ] ◄─── [ File Analysis Service :8002 ]
                         │  - volume: storing_data    │      │  - volume: analysis_data    │
                         │  - SQLite: storing.db      │      │  - SQLite: analysis.db      │
                         │  - файлы: /data/artifacts  │      │  - эвристика сборки         │
                         └────────────────────────────┘      └─────────────────────────────┘
                                    ▲                                       │
                                    └───── 2a. GET /submissions/{id}/file ──┘
```

### Зоны ответственности компонентов

1. **`file_storing_service` (порт `8001`)** — хранение и выдача артефактов:
   * принимает файл и метаданные сдачи (`student_name`, `assignment_id`);
   * вычисляет `SHA-256`, порядковый номер попытки (`attempt_number`) и сохраняет файл на диск под безопасным именем `<submission_id>.bin` (защита от path traversal);
   * хранит метаданные сдач в собственной SQLite (`storing.db`) и отдаёт бинарный файл по запросу;
   * **не занимается анализом содержимого** (принимает даже 0-байтный файл, чтобы честный вердикт `FAILED` вынес сервис анализа; ограничивает лишь верхний лимит 20 МБ).

2. **`file_analysis_service` (порт `8002`)** — эвристический анализ и хранение отчётов:
   * по команде `POST /analyze` синхронно скачивает артефакт у `file_storing_service`;
   * прогоняет многоступенчатую проверку «на собираемость» и формирует структурированный `build report` (статус `SUCCESS`/`FAILED`, флаг `is_buildable`, список шагов проверки и построчный `build_log`);
   * хранит отчёты в собственной SQLite (`analysis.db`) и отдаёт аналитику по конкретной сдаче или сводку по заданию (`GET /assignments/{assignment_id}/reports`).

3. **`api_gateway` (порт `8000`)** — единая точка входа и оркестратор:
   * не имеет собственной БД;
   * маршрутизирует клиентские запросы к бизнес-сервисам и оркестрирует сквозной сценарий «сохранить → проанализировать»;
   * перехватывает сетевые ошибки/таймауты бизнес-сервисов и возвращает клиенту понятный JSON-ответ (`503`/`504`/`502`);
   * предоставляет интерактивный Swagger (`/docs`), агрегированный `/health` и встроенную HTML-визуализацию карточек билдов и дашборда преподавателя.

---

## 2. User Flow и End-to-End сценарий сдачи

### Сдача работы студентом (`POST /submissions`)
1. Клиент (через веб-форму `/`, Swagger `/docs`, Postman или `curl`) отправляет `multipart/form-data` (`student_name`, `assignment_id`, `file`) на **`API Gateway`**.
2. **`API Gateway`** валидирует метаданные и синхронно проксирует файл в **`File Storing Service`** (`POST /submissions`).
3. **`File Storing Service`** сохраняет файл в volume `storing_data`, рассчитывает `attempt_number` и `sha256`, записывает метаданные в `storing.db` и возвращает `201 Created` с `submission_id`.
4. **`API Gateway`** сразу синхронно вызывает **`File Analysis Service`** (`POST /analyze`), передавая `submission_id`, `student_name`, `assignment_id`, `attempt_number`, `filename`.
5. **`File Analysis Service`** синхронно запрашивает байты файла у **`File Storing Service`** (`GET /submissions/{submission_id}/file`), запускает эвристику в `analyzer.py`, сохраняет `build report` в `analysis.db` и возвращает `201 Created` с готовым отчётом.
6. **`API Gateway`** объединяет метаданные сдачи, отчёт анализа и ссылки на HTML-визуализацию (`report_view_url`, `assignment_view_url`) и отдаёт клиенту единый ответ `201 Created`.

### Просмотр сводки преподавателем (`GET /assignments/{assignment_id}/reports`)
1. Преподаватель запрашивает JSON-сводку (`GET /assignments/{assignment_id}/reports`) или открывает HTML-дашборд (`/ui/assignments/{assignment_id}`).
2. **`API Gateway`** синхронно обращается к **`File Analysis Service`**, получает статистику (`total_reports`, `passed_count`, `failed_count`, `success_rate`) и список всех отчётов с флагами `is_buildable` и ссылками на детальные карточки билдов.

---

## 3. Обработка отказов (если Store или Analyze недоступен)

Все межсервисные вызовы выполняются через `httpx.Client` с явными таймаутами подключения (`3s`) и чтения (`10s`). Вместо «голого» `500 Internal Server Error` клиент всегда получает структурированный ответ:

* **Недоступен `File Storing Service`:**
  * При сдаче (`POST /submissions`) шлюз сразу перехватывает `httpx.RequestError` / `httpx.TimeoutException` и возвращает **`503 Service Unavailable`** (или **`504 Gateway Timeout`**) с JSON-описанием `{"detail": {"error": "upstream_service_error", "service": "file_storing_service", "message": "..."}}`.
  * `GET /health` переходит в статус `"degraded"` и явно указывает `"file_storing_service": {"status": "unavailable"}`.
  * Если `File Storing Service` упал в момент, когда `File Analysis Service` пытался скачать артефакт, сервис анализа возвращает `503`, а шлюз транслирует понятную ошибку клиенту.

* **Недоступен `File Analysis Service`:**
  * На шаге сдачи файл уже сохранён в `File Storing Service`, поэтому при сбое вызова `POST /analyze` **`API Gateway`** не теряет сданную работу, а возвращает **`503 Service Unavailable`** (или `504`) с типом **`partial_failure`**, объектом сохранённой сдачи (`submission_id`) и прямой инструкцией повторить проверку через `POST /submissions/{submission_id}/reanalyze` после восстановления сервиса.
  * Запросы на получение отчётов (`/reports/{id}`, `/assignments/{id}/reports`) возвращают `503 Service Unavailable` с указанием недоступного сервиса; HTML-страницы рендерят аккуратную страницу ошибки вместо traceback.

---

## 4. Алгоритм эвристической проверки «на сборку»

Вместо выполнения произвольного кода студента (что небезопасно без изолированной песочницы) и вместо тривиальной проверки `size > 0` реализована **5-этапная безопасная эвристика** в `file_analysis_service/app/analyzer.py`:

1. **Размер артефакта:** отсекает пустые файлы (`0` байт).
2. **Целостность формата и безопасность архива (для `.zip`):** проверяет валидность ZIP (`zipfile.testzip()`), фильтрует служебный мусор (`__MACOSX`, `.DS_Store`, `__pycache__`, `.git`, `node_modules`) и защищает сервис от zip-бомб (лимит 2000 файлов и 50 МБ после распаковки).
3. **Наличие исходного кода:** проверяет, что среди файлов есть исходники поддерживаемых языков (`.py`, `.cpp`, `.c`, `.h`, `.hpp`, `.js`, `.ts`, `.java`, `.go`, `.cs`, `.rs`, `.kt`). Явно отлавливает «архив из одного README».
4. **Проверка синтаксиса и кодировки:** проверяет корректность UTF-8 и непустоту исходников; для всех `.py`-файлов запускает безопасный синтаксический разбор через стандартный `ast.parse` (ловит реальные `SyntaxError` с указанием файла и номера строки без исполнения кода).
5. **Структура проекта (для `.zip`):** проверяет наличие точки входа (`main.py`, `app.py`, `main.cpp`, `index.js`, блок `if __name__ == "__main__"` / `int main(` и др.) или файла сборки (`requirements.txt`, `pyproject.toml`, `CMakeLists.txt`, `Makefile`, `package.json`, `Dockerfile`). Для одиночного исходного файла этот шаг засчитывается автоматически.

Каждый этап фиксируется в списке `checks` и в построчном `build_log`. Итоговый статус `SUCCESS` (`is_buildable: true`) выставляется только при прохождении всех этапов.

---

## 5. Основные эндпоинты и визуализация

Через **API Gateway (`http://localhost:8000`)** доступны:

| Метод и путь | Назначение |
| :--- | :--- |
| `GET /` | Веб-форма сдачи работы и переход к сводке преподавателя (HTML) |
| `GET /docs` | Интерактивная документация Swagger / OpenAPI |
| `GET /health` | Статус шлюза и доступности обоих бизнес-микросервисов |
| `POST /submissions` | Сдача работы: сохранение артефакта + синхронный анализ |
| `POST /submissions/{submission_id}/reanalyze` | Повторный запуск анализа по сохранённому `submission_id` |
| `GET /submissions` | Список сдач (фильтры `assignment_id`, `student_name`) |
| `GET /submissions/{submission_id}` | Метаданные конкретной сдачи |
| `GET /submissions/{submission_id}/file` | Скачать сохранённый артефакт |
| `GET /submissions/{submission_id}/report` | Последний build-отчёт по ID сдачи |
| `GET /reports/{report_id}` | Build-отчёт по ID отчёта |
| `GET /assignments/{assignment_id}/reports` | Сводка преподавателя по заданию (JSON) |
| `GET /ui/reports/{report_id}` | **HTML-карточка билда** со статусом GREEN/RED, таблицей проверок и Build Log |
| `GET /ui/assignments/{assignment_id}` | **HTML-дашборд преподавателя** со статистикой и переходами к карточкам билдов |

Для ручного тестирования API также подготовлена коллекция **`postman/vyshbuild_collection.json`** (Postman v2.1.0).

---

## 6. Запуск, проверка и тестирование

### Запуск всей системы в Docker Compose

Из корневой директории проекта выполните:

```bash
docker compose up --build
```

*(или в фоновом режиме `docker compose up --build -d` и проверка статуса `docker compose ps`)*

После запуска:
* Веб-интерфейс и визуализация: `http://localhost:8000/`
* Swagger UI (API Gateway): `http://localhost:8000/docs`
* Swagger UI (File Storing / File Analysis напрямую для отладки): `http://localhost:8001/docs` и `http://localhost:8002/docs`

### Быстрая демонстрация сценариев в терминале

```bash
# 1. Зелёный билд (корректный Python-файл)
printf 'print("Hello VyshBuild")\n' > /tmp/ok_solution.py
curl -s -X POST http://localhost:8000/submissions \
  -F "student_name=Иван Петров" \
  -F "assignment_id=hw3" \
  -F "file=@/tmp/ok_solution.py" | python3 -m json.tool --no-ensure-ascii

# 2. Красный билд (пустой файл 0 байт)
: > /tmp/empty.py
curl -s -X POST http://localhost:8000/submissions \
  -F "student_name=Мария Соколова" \
  -F "assignment_id=hw3" \
  -F "file=@/tmp/empty.py" | python3 -m json.tool --no-ensure-ascii

# 3. Сводка преподавателя
curl -s http://localhost:8000/assignments/hw3/reports | python3 -m json.tool --no-ensure-ascii
```

### Проверка обработки падения сервиса

```bash
docker compose stop file_analysis_service
curl -s http://localhost:8000/health | python3 -m json.tool
curl -i -X POST http://localhost:8000/submissions \
  -F "student_name=Тест Отказа" \
  -F "assignment_id=hw3" \
  -F "file=@/tmp/ok_solution.py"
docker compose start file_analysis_service
```

### Запуск юнит-тестов эвристики

Тесты не требуют сторонних библиотек и запускаются локально на Python 3.9+:

```bash
python3 -m unittest discover -s tests -v
```

---

## 7. Структура проекта

```text
.
├── api_gateway/
│   ├── app/
│   │   ├── main.py          # REST-маршруты, оркестрация сдачи, HTML-эндпоинты
│   │   ├── clients.py       # Синхронные httpx-клиенты и обработка отказов
│   │   ├── schemas.py       # Pydantic-схемы ответов
│   │   └── templates.py     # HTML-карточка билда и сводка преподавателя
│   ├── Dockerfile
│   └── requirements.txt
├── file_storing_service/
│   ├── app/
│   │   ├── main.py          # Приём/выдача файлов и метаданных сдач
│   │   ├── storage.py       # Изолированная SQLite + хранение артефактов на диске
│   │   └── schemas.py
│   ├── Dockerfile
│   └── requirements.txt
├── file_analysis_service/
│   ├── app/
│   │   ├── main.py          # Запуск анализа и выдача отчётов/сводок
│   │   ├── analyzer.py      # 5-этапная эвристика сборки и генерация Build Log
│   │   ├── repository.py    # Изолированная SQLite для build reports
│   │   └── schemas.py
│   ├── Dockerfile
│   └── requirements.txt
├── postman/
│   └── vyshbuild_collection.json
├── tests/
│   └── test_analyzer.py
├── docker-compose.yml
├── .gitignore
└── README.md
```

---

## 8. Роль ИИ в решении

* **Роль ИИ-помощника:** Помощь в поэтапном проектировании микросервисной схемы (2 сервиса + API Gateway), генерация шаблонного кода FastAPI-роутов, Pydantic-схем, HTML-шаблонов визуализации отчётов, Postman-коллекции и набора юнит-тестов (`tests/test_analyzer.py`).
* **Что сделано и переработано самостоятельно:**
  * Выбор стека (`FastAPI` + `Uvicorn` + `httpx` + изолированные `SQLite` и Docker volumes) и разделение зон ответственности между двумя бизнес-микросервисами и шлюзом без общей БД;
  * Проработка сценария частичного сбоя (`partial_failure` с сохранением артефакта и ручным `/reanalyze`) и 5-этапного алгоритма эвристики (включая `ast.parse` для Python и фильтрацию архивов без исходников);
  * Сборка и отладка Docker-контейнеров в Docker Desktop на macOS, решение проблемы таймаутов `pip` при параллельной сборке образов (`--default-timeout=120 --retries 10` и раздельная сборка);
  * Ручная верификация сквозного user flow (зелёный билд, пустой файл 0 байт, синтаксическая ошибка, сводка по заданию), визуализации в браузере, отказоустойчивости при остановке контейнеров и прогон юнит-тестов.