# ARCHITECTURE.md — Manhwa Studio IO (Sprint 03)

## Visión general

Arquitectura hexagonal ligera que mantiene desacoplados los motores de inferencia (`PaddleOCR`, `OpenCV`), la persistencia de artefactos (`STORAGE_ROOT`), el catálogo/cola persistente en MariaDB `10.4` (`SQLAlchemy 2.x + Alembic`) y la interfaz CLI.

```mermaid
flowchart LR
    WEB["Angular 22 + Konva.js (127.0.0.1:4200)"] -->|REST + Polling| API["FastAPI /api/v1 (127.0.0.1:8000)"]
    CLI["CLI (extract | segment | project | chapter | job)"] --> UC["Use Cases"]
    API --> UC
    WORKER["Independent Local Worker"] --> BAT_UC["BatchProcessingUseCase"]
    UC --> OCR_UC["ExtractTextUseCase"]
    UC --> SEG_UC["SegmentPanelsUseCase"]
    UC --> IMP_UC["ImportChapterUseCase"]
    UC --> BAT_UC
    UC --> EXP_UC["ExportChapterUseCase"]
    BAT_UC --> OCR_UC
    BAT_UC --> SEG_UC
    UC --> UOW["SqlAlchemyUnitOfWork"]
    IMP_UC --> ZIP["SafeZipArchiveExtractor"]
    UOW --> DB["MariaDB 10.4 (127.0.0.1:3306)"]
    UC --> FS["STORAGE_ROOT/projects/.../runs/<uuid>/"]
```

## Modelo relacional completo (migraciones `0001`–`0004`)

```mermaid
erDiagram
    PROJECTS ||--o{ CHAPTERS : contains
    CHAPTERS ||--o{ SOURCE_IMAGES : owns
    CHAPTERS ||--o{ CHAPTER_PAGES : orders
    SOURCE_IMAGES ||--o{ CHAPTER_PAGES : placed_at
    SOURCE_IMAGES ||--o{ PROCESSING_RUNS : executed_as
    CHAPTERS ||--o{ BATCH_JOBS : queued_in
    BATCH_JOBS ||--o{ BATCH_JOB_ITEMS : tracks
    CHAPTER_PAGES ||--o{ BATCH_JOB_ITEMS : scheduled_as
    PROCESSING_RUNS ||--o{ BATCH_JOB_ITEMS : latest_attempt
    PROCESSING_RUNS ||--o{ PANELS : produces
    PROCESSING_RUNS ||--o{ TEXT_REGIONS : produces
    PROCESSING_RUNS ||--o{ DIALOGUE_CANDIDATES : produces
    PROCESSING_RUNS ||--o{ ARTIFACTS : metadata_for
    TEXT_REGIONS ||--o| TEXT_ASSOCIATIONS : maps_to
    CHAPTER_PAGES ||--o| PAGE_REVIEWS : reviewed_by
    PAGE_REVIEWS ||--o{ PAGE_REVIEW_REVISIONS : versioned_in
```

## Concurrencia, resiliencia y seguridad

- **Control de propiedad y fencing atómico (`0003` + Sprint 03)**: `claim_job` bloquea `batch_jobs` con `SELECT ... FOR UPDATE`, asigna `lease_owner`, `lease_expires_at`, `heartbeat_at` e incrementa `owner_generation`; `HybridRunPersister` valida `assert_job_ownership` y `assert_run_active` dentro de la misma transacción que guarda los detalles, marca la ejecución `completed` y actualiza `batch_job_items`.
- **Revisiones humanas (`0004`)**: `page_reviews` y `page_review_revisions` preservan resultados OCR originales con bloqueo optimista (`expected_version`, HTTP `409`).
- **Vinculación anticipada y reconciliación**: `processing_run_id` se enlaza en `batch_job_items` antes de iniciar OCR/segmentación. `job reconcile`, `job resume` y `job retry` rechazan operar si el lease sigue vigente y reconcilian ejecuciones huérfanas tras expiración.
- **Reutilización OCR**: una única instancia de `PaddleOcrEngine` por trabajo batch en CPU (no toca GPU de ComfyUI).
- **Cancelación cooperativa**: `job cancel` activa `cancel_requested=true`; `claim_job` nunca borra una cancelación pendiente previa al reclamo, y el worker cancela antes de procesar la primera página.
- **Reintentos y recuperación**: cada intento fallido/reintentado crea un nuevo `processing_run` UUID sin sobrescribir artefactos previos ni reprocesar páginas `completed`.
- **ZIP seguro**: pre-validación de rutas, symlinks, colisiones duplicadas/case-insensitive en Windows, nombres reservados (`CON`, `PRN`, `AUX`, `NUL`, `COM1-9`, `LPT1-9`), puntos/espacios finales, caracteres de control, `:`, límites de archivos/tamaño/razón y escritura exclusiva (`xb`).
- **Compatibilidad legacy (`Sprint 01.1`)**: al importar una imagen ya registrada en `source_images` con `relative_path` nulo o ausente/corrupto, `ImportChapterUseCase` copia y verifica SHA-256 sin modificar el archivo origen y repara `relative_path`.
- **Migraciones**: `0001_initial_schema.py` y `0002_chapter_batch_processing.py` permanecen congeladas; `0003_worker_ownership_leases.py` añade columnas/índice/checks de lease y fencing con guarda pre-DDL fail-closed en `downgrade()`.
