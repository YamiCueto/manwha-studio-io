# Manhwa Studio IO — `manhwa-ocr` (Sprint 03)

Plataforma local para OCR (`PaddleOCR 3.x / PP-OCRv5` CPU), segmentación clásica de viñetas (`OpenCV + NumPy`), importación multipágina segura, cola persistente y procesamiento por lotes de capítulos con MariaDB `10.4` (`SQLAlchemy 2.x + Alembic`).

## Instalación reproducible (`.venv` Python 3.12)

```powershell
uv python install 3.12
uv venv .venv --python 3.12 --seed
.\.venv\Scripts\python.exe -m pip install paddlepaddle==3.4.0 -i https://www.paddlepaddle.org.cn/packages/stable/cpu/
.\.venv\Scripts\python.exe -m pip install -r requirements.lock --extra-index-url https://www.paddlepaddle.org.cn/packages/stable/cpu/
.\.venv\Scripts\python.exe -m pip install -e . --no-deps --no-build-isolation
.\.venv\Scripts\python.exe -m pip check
```

## Uso por CLI

### Procesamiento individual (sin MariaDB)

```powershell
.\.venv\Scripts\python.exe -m manhwa_ocr extract --input "workspace/input/sample.webp" --lang korean --output "workspace/output" --offline
.\.venv\Scripts\python.exe -m manhwa_ocr segment --input "workspace/input/panel.webp" --output "workspace/output" --reading-order ltr --detect-dialogue --offline
.\.venv\Scripts\python.exe -m manhwa_ocr segment --input "workspace/input/panel.webp" --output "workspace/output" --detect-dialogue --ocr --lang es --offline
```

### Procesamiento de capítulos (MariaDB + `STORAGE_ROOT`)

```powershell
.\.venv\Scripts\python.exe -m manhwa_ocr project create --name "Mi Obra" --slug "mi-obra"
.\.venv\Scripts\python.exe -m manhwa_ocr chapter create --project-id <project_uuid> --number "001" --title "Inicio"

.\.venv\Scripts\python.exe -m manhwa_ocr chapter import --project-id <project_uuid> --chapter-id <chapter_uuid> --dir "ruta/al/capitulo"
.\.venv\Scripts\python.exe -m manhwa_ocr chapter import --project-id <project_uuid> --chapter-id <chapter_uuid> --zip "ruta/al/capitulo.zip"
.\.venv\Scripts\python.exe -m manhwa_ocr chapter import --project-id <project_uuid> --chapter-id <chapter_uuid> --files "1.webp" "2.webp" "10.webp"

.\.venv\Scripts\python.exe -m manhwa_ocr chapter pages --chapter-id <chapter_uuid>
.\.venv\Scripts\python.exe -m manhwa_ocr chapter status --chapter-id <chapter_uuid>

.\.venv\Scripts\python.exe -m manhwa_ocr chapter process --project-id <project_uuid> --chapter-id <chapter_uuid> --mode segment_dialogue_ocr --lang es --reading-order ltr --offline

.\.venv\Scripts\python.exe -m manhwa_ocr job list --chapter-id <chapter_uuid>
.\.venv\Scripts\python.exe -m manhwa_ocr job status --job-id <job_uuid>
.\.venv\Scripts\python.exe -m manhwa_ocr job cancel --job-id <job_uuid>
.\.venv\Scripts\python.exe -m manhwa_ocr job resume --job-id <job_uuid>
.\.venv\Scripts\python.exe -m manhwa_ocr job retry --job-id <job_uuid>
.\.venv\Scripts\python.exe -m manhwa_ocr job reconcile --job-id <job_uuid>

.\.venv\Scripts\python.exe -m manhwa_ocr chapter export --chapter-id <chapter_uuid> --job-id <job_uuid>
```

Modos válidos para `chapter process --mode`: `ocr_only`, `segment_only`, `segment_ocr`, `segment_dialogue_ocr`.

## Pruebas, benchmark y calidad

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit -v
.\.venv\Scripts\python.exe -m pytest tests/integration -v
.\.venv\Scripts\python.exe -m ruff check src tests scripts migrations
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe scripts/benchmark_sprint2_batch.py
```

## API local, trabajador y editor visual (`apps/studio-web`)

```powershell
.\scripts\studio\start-api.ps1
.\scripts\studio\start-worker.ps1
.\scripts\studio\start-web.ps1

.\scripts\studio\start-studio.ps1
.\scripts\studio\stop-studio.ps1
```

- API FastAPI: `http://127.0.0.1:8000` (OpenAPI: `/api/docs`, `/api/v1/openapi.json`).
- Editor Angular + Konva.js: `http://127.0.0.1:4200`.

## Documentación

- [AGENTS.md](AGENTS.md)
- [ARCHITECTURE.md](ARCHITECTURE.md)
- [docs/ADR-001-OCR-ENGINE.md](docs/ADR-001-OCR-ENGINE.md)
- [docs/ADR-002-PANEL-SEGMENTATION.md](docs/ADR-002-PANEL-SEGMENTATION.md)
- [docs/ADR-003-RELATIONAL-PERSISTENCE.md](docs/ADR-003-RELATIONAL-PERSISTENCE.md)
- [docs/ADR-004-EXECUTION-IDENTITY.md](docs/ADR-004-EXECUTION-IDENTITY.md)
- [docs/ADR-005-BATCH-PROCESSING.md](docs/ADR-005-BATCH-PROCESSING.md)
- [docs/ADR-006-LOCAL-API-AND-EDITOR.md](docs/ADR-006-LOCAL-API-AND-EDITOR.md)
- [docs/SPRINT_00_REPORT.md](docs/SPRINT_00_REPORT.md)
- [docs/SPRINT_00_1_REPORT.md](docs/SPRINT_00_1_REPORT.md)
- [docs/SPRINT_01_REPORT.md](docs/SPRINT_01_REPORT.md)
- [docs/SPRINT_01_1_REPORT.md](docs/SPRINT_01_1_REPORT.md)
- [docs/SPRINT_02_REPORT.md](docs/SPRINT_02_REPORT.md)
- [docs/SPRINT_02_1_REPORT.md](docs/SPRINT_02_1_REPORT.md)
- [docs/SPRINT_03_REPORT.md](docs/SPRINT_03_REPORT.md)
- [docs/SPRINT_03_1_REPORT.md](docs/SPRINT_03_1_REPORT.md)
