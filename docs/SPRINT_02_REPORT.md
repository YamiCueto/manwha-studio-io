# SPRINT_02_REPORT — Chapter Processing Engine

- **Estado global**: **PASS** *(con aplicación de migración `0002` en `manhwa_studio` dejada intencionalmente en espera de autorización explícita, conforme a Gate H).*
- **Fecha**: 2026-12-25
- **Workspace**: `C:\LLM\projects\manhwa-studio-io`
- **Baseline**: `main` @ `4391c33` (sin commits, tags ni push realizados).
- **Sprint 03 iniciado**: No.

## 1. Estado por Gate

| Gate | Estado | Evidencia |
|---|---|---|
| Gate 0 — Preflight e higiene | PASS | `65/65` pruebas base (`58.69s`), `ruff` y `pip check` en verde. Excluidos `/workspace/projects/`, `/workspace/imports/` y `/workspace/private/` en `.gitignore`. Anonimizados nombres de bases/usuarios ajenos en `SPRINT_01_1_REPORT.md`, `validation_summary.json` y `test_sprint1_1_closure.py` (`PRIVACY_CLEAN=True`). Secciones previas etiquetadas como evidencia histórica. ComfyUI (`0.37.0`, PID `39832`) y MariaDB (`127.0.0.1:3306`, PID `36496`) verificados. |
| Gate A — Modelo de capítulos | PASS | Nuevas entidades `ChapterPage`, `BatchJob`, `BatchJobItem` (`domain/models/batch.py`), puertos `Protocol` (`domain/ports/batch.py`), ORM/mappers/repositorios (`batch_repositories.py`) y migración incremental `0002_chapter_batch_processing.py` sin duplicar entidades previas. |
| Gate B — Importación multipágina | PASS | `ImportChapterUseCase` y `SafeZipArchiveExtractor` (directorios, ZIP, lista de archivos; orden natural `1.webp, 2.webp, 10.webp`; SHA-256 + deduplicación; copia dentro de `STORAGE_ROOT` sin modificar originales; reimportación idempotente; protección ZIP contra traversal, rutas absolutas, bytes nulos, symlinks, límites de archivos, tamaño y razón de compresión). |
| Gate C — Cola persistente | PASS | `batch_jobs` y `batch_job_items` en MariaDB con los 7 estados de trabajo (`pending`, `running`, `completed`, `partial`, `failed`, `cancelled`, `interrupted`) y 6 estados de página. |
| Gate D — Ejecución secuencial | PASS | `BatchProcessingUseCase` reutiliza `ExtractTextUseCase`, `SegmentPanelsUseCase`, `PaddleOcrEngine` (instancia compartida en CPU para todo el trabajo) y `HybridRunPersister`. Soporta `ocr_only`, `segment_only`, `segment_ocr`, `segment_dialogue_ocr`. Reclamo exclusivo transaccional (`UPDATE` condicional en `claim_job` y `SELECT ... FOR UPDATE` en `claim_next_item`). |
| Gate E — Resiliencia | PASS | Checkpoints por página, cancelación cooperativa (`cancel_requested`), continuación ante fallo individual (`partial`), recuperación de trabajos interrumpidos (`interrupted`), reanudación sin reprocesar páginas `completed`, y reintentos con nuevos UUID `processing_run` sin sobrescribir artefactos previos. |
| Gate F — Interfaz CLI | PASS | Añadidos `chapter import|pages|status|process|export` y `job list|status|cancel|resume|retry`. Conservados `extract` y `segment` individuales y modo `--offline`. |
| Gate G — Exportación | PASS | `ExportChapterUseCase` genera manifiesto de capítulo versionado (`schema_version="1.0.0"`) con orden de lectura, páginas fallidas preservadas, `is_partial`, referencias a ejecuciones, viñetas, regiones OCR, globos, asociaciones, pendientes de revisión, rutas relativas desde `STORAGE_ROOT` y métricas agregadas. |
| Gate H — Migraciones | PASS en `test` / Pendiente autorización en `dev` | `0001_initial_schema.py` intacta. Ciclo validado en `manhwa_studio_test`: `0001` (`6` proyectos) → `0002` (`13` tablas, `6` proyectos) → `0001` (`10` tablas, `6` proyectos) → `0002` (`13` tablas). `manhwa_studio` permanece en `0001_initial_schema` hasta autorización explícita. |
| Gate I — Pruebas | PASS | **`78 passed in 58.12s`** (0 fallos, 0 omits, 0 warnings): **58 unitarias + 4 integración MariaDB S1.1 + 3 integración MariaDB S2 + 13 integración OCR/segmentación offline**. |
| Gate J — Benchmark | PASS | Capítulos sintéticos de `5`, `10` y `20` páginas (`segment_only`) + `5` páginas `segment_dialogue_ocr` con `PaddleOcrEngine` reutilizado en `docs/evidence/sprint-02/benchmark/batch_metrics.json`. |
| Gate K — Documentación | PASS | Creados `docs/ADR-005-BATCH-PROCESSING.md`, `docs/SPRINT_02_REPORT.md`, `docs/evidence/sprint-02/` (`migrations/`, `benchmark/`). Actualizados `README.md`, `ARCHITECTURE.md`, `AGENTS.md`. |

## 2. Benchmarks reales (CPU, `manhwa_studio_test`)

Fuente: `docs/evidence/sprint-02/benchmark/batch_metrics.json`.

| Modo | Páginas | Instancias OCR | Tiempo total (ms) | Promedio (ms/pág) | Py tracked (MB) | Peak RSS muestreado (MB) | Disco (bytes) | Estado |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| `segment_only` | 5 | 0 | 502 | 100.4 | 8.68 | 105.92 | 214,682 | `completed` |
| `segment_only` | 10 | 0 | 868 | 86.8 | 8.19 | 109.95 | 429,870 | `completed` |
| `segment_only` | 20 | 0 | 1718 | 85.9 | 8.21 | 109.98 | 861,938 | `completed` |
| `segment_dialogue_ocr_reused_engine` | 5 | **1** | 28911 | 5782.2 | 125.96 | 649.20 | 228,185 | `completed` |

## 3. Archivos creados y modificados

### Creados

- `src/manhwa_ocr/domain/models/batch.py`
- `src/manhwa_ocr/domain/ports/batch.py`
- `src/manhwa_ocr/infrastructure/imaging/zip_extractor.py`
- `src/manhwa_ocr/infrastructure/database/batch_repositories.py`
- `src/manhwa_ocr/application/use_cases/import_chapter.py`
- `src/manhwa_ocr/application/use_cases/batch_processing.py`
- `src/manhwa_ocr/application/use_cases/export_chapter.py`
- `migrations/versions/0002_chapter_batch_processing.py`
- `tests/unit/test_sprint2_batch.py`
- `tests/integration/test_sprint2_mariadb.py`
- `scripts/benchmark_sprint2_batch.py`
- `docs/ADR-005-BATCH-PROCESSING.md`
- `docs/SPRINT_02_REPORT.md`
- `docs/evidence/sprint-02/migrations/0002_upgrade.sql`
- `docs/evidence/sprint-02/migrations/0002_downgrade.sql`
- `docs/evidence/sprint-02/benchmark/batch_metrics.json`

### Modificados

- `.gitignore`
- `AGENTS.md`, `ARCHITECTURE.md`, `README.md`
- `src/manhwa_ocr/domain/models/__init__.py`, `src/manhwa_ocr/domain/ports/__init__.py`, `src/manhwa_ocr/domain/ports/persistence.py`
- `src/manhwa_ocr/application/use_cases/__init__.py`
- `src/manhwa_ocr/infrastructure/imaging/__init__.py`
- `src/manhwa_ocr/infrastructure/database/orm.py`, `repositories.py`, `unit_of_work.py`
- `src/manhwa_ocr/interfaces/cli/main.py`
- `tests/unit/test_sprint1_1_closure.py`
- `docs/SPRINT_01_1_REPORT.md` (anonimización y etiquetas históricas)
- `docs/evidence/sprint-01-1/mariadb/validation_summary.json` (anonimización)

## 4. Limitaciones y pendientes

1. **Migración `0002` en `manhwa_studio` (desarrollo)**: pendiente tu autorización explícita para ejecutar `alembic upgrade head` en `manhwa_studio` (actualmente sigue en `0001_initial_schema`).
2. **Cancelación cooperativa**: se aplica entre páginas; no interrumpe una inferencia OCR CPU ya en curso (~5.8 s/página).
3. **Procesamiento paralelo**: no implementado aún intencionalmente para proteger la RAM (una instancia OCR ya usa ~649 MB RSS) y evitar contención CPU.
4. **Calidad visual de segmentación/OCR**: las limitaciones en separadores diagonales, viñetas superpuestas y globos discontinuos documentadas en Sprint 01.1 permanecen iguales en este sprint.
5. **Revisión de historial Git**: las evidencias actuales están anonimizadas (`PRIVACY_CLEAN=True`), pero no se reescribió el historial de commits previos sin autorización.

## 5. Estado de servicios

- **ComfyUI**: `0.37.0`, `127.0.0.1:8188` (PID `39832`) intacto.
- **MariaDB**: `10.4.32-MariaDB`, `127.0.0.1:3306` (PID `36496`).
  - `manhwa_studio`: `0001_initial_schema` (intacta).
  - `manhwa_studio_test`: `0002_chapter_batch_processing` (`13` tablas).
