# Manhwa Studio IO — `manhwa-ocr` (Sprint 1.1)

Plataforma local para extracción OCR (`PaddleOCR 3.x / PP-OCRv5` CPU), segmentación clásica de viñetas (`OpenCV + NumPy`), detección heurística provisional de globos y persistencia relacional híbrida opcional en MariaDB `10.4` (`SQLAlchemy 2.x + Alembic`).

## Instalación reproducible (`.venv` Python 3.12)

```powershell
uv python install 3.12
uv venv .venv --python 3.12 --seed
.\.venv\Scripts\python.exe -m pip install paddlepaddle==3.4.0 -i https://www.paddlepaddle.org.cn/packages/stable/cpu/
.\.venv\Scripts\python.exe -m pip install -r requirements.lock --extra-index-url https://www.paddlepaddle.org.cn/packages/stable/cpu/
.\.venv\Scripts\python.exe -m pip install -e . --no-deps --no-build-isolation
.\.venv\Scripts\python.exe -m pip check
```

## Configuración de base de datos (opcional)

1. Revisar y ejecutar manualmente (tras autorizar y asegurar el firewall) los scripts bajo `scripts/sql/`:
   - `scripts/sql/provision_databases.sql`
   - `scripts/sql/provision_users.template.sql` (reemplazar placeholders localmente; no commitear contraseñas reales).
2. Copiar `.env.example` a `.env` (y `.env.test` para pruebas sobre `manhwa_studio_test`). Ambos archivos están excluidos en `.gitignore`.
3. Ejecutar migraciones sobre el esquema objetivo con usuario migrador (nunca `root`):

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
```

## Uso por CLI

### Modo standalone (sin MariaDB)

```powershell
.\.venv\Scripts\python.exe -m manhwa_ocr extract --input "workspace/input/sample.webp" --lang korean --output "workspace/output" --offline
.\.venv\Scripts\python.exe -m manhwa_ocr segment --input "workspace/input/panel.webp" --output "workspace/output" --reading-order ltr --detect-dialogue --offline
.\.venv\Scripts\python.exe -m manhwa_ocr segment --input "workspace/input/panel.webp" --output "workspace/output" --reading-order ltr --detect-dialogue --ocr --lang es --offline
```

Salidas aisladas por UUID (`runs/<run_id>/`):

```text
workspace/output/runs/<run_id>/
├── <stem>.segmentation.json
├── <stem>.annotated.png
└── panels/
    └── panel_001.png
```

### Modo catálogo + persistencia híbrida (`--persist-db`)

```powershell
.\.venv\Scripts\python.exe -m manhwa_ocr project create --name "Mi Obra" --slug "mi-obra"
.\.venv\Scripts\python.exe -m manhwa_ocr project list
.\.venv\Scripts\python.exe -m manhwa_ocr chapter create --project-id <project_uuid> --number "001" --title "Inicio"
.\.venv\Scripts\python.exe -m manhwa_ocr chapter list --project-id <project_uuid>
.\.venv\Scripts\python.exe -m manhwa_ocr image register --chapter-id <chapter_uuid> --input "workspace/input/page.webp"
.\.venv\Scripts\python.exe -m manhwa_ocr runs list --image-id <image_uuid>
.\.venv\Scripts\python.exe -m manhwa_ocr segment --input "workspace/input/page.webp" --output "workspace" --detect-dialogue --ocr --lang es --offline --persist-db --project-id <project_uuid> --chapter-id <chapter_uuid>
```

## Pruebas, benchmarks y calidad

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit -v
.\.venv\Scripts\python.exe -m pytest tests/integration -m "integration and not mariadb" -v
.\.venv\Scripts\python.exe -m pytest tests/integration -m mariadb -v
.\.venv\Scripts\python.exe -m ruff check src tests scripts migrations
.\.venv\Scripts\python.exe scripts/measure_segmentation_baseline.py
.\.venv\Scripts\python.exe scripts/measure_independent_segmentation.py
```

## Documentación

- [AGENTS.md](AGENTS.md)
- [ARCHITECTURE.md](ARCHITECTURE.md)
- [docs/ADR-001-OCR-ENGINE.md](docs/ADR-001-OCR-ENGINE.md)
- [docs/ADR-002-PANEL-SEGMENTATION.md](docs/ADR-002-PANEL-SEGMENTATION.md)
- [docs/ADR-003-RELATIONAL-PERSISTENCE.md](docs/ADR-003-RELATIONAL-PERSISTENCE.md)
- [docs/ADR-004-EXECUTION-IDENTITY.md](docs/ADR-004-EXECUTION-IDENTITY.md)
- [docs/SPRINT_00_REPORT.md](docs/SPRINT_00_REPORT.md)
- [docs/SPRINT_00_1_REPORT.md](docs/SPRINT_00_1_REPORT.md)
- [docs/SPRINT_01_REPORT.md](docs/SPRINT_01_REPORT.md)
- [docs/SPRINT_01_1_REPORT.md](docs/SPRINT_01_1_REPORT.md)
