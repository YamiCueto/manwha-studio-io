# ARCHITECTURE.md — Manhwa Studio IO (Sprint 02)

## Visión general

Arquitectura hexagonal ligera que mantiene desacoplados los motores de inferencia (`PaddleOCR`, `OpenCV`), la persistencia de artefactos (`STORAGE_ROOT`), el catálogo/cola persistente en MariaDB `10.4` (`SQLAlchemy 2.x + Alembic`) y la interfaz CLI.

```mermaid
flowchart LR
    CLI["CLI (extract | segment | project | chapter | job)"] --> UC["Use Cases"]
    UC --> OCR_UC["ExtractTextUseCase"]
    UC --> SEG_UC["SegmentPanelsUseCase"]
    UC --> IMP_UC["ImportChapterUseCase"]
    UC --> BAT_UC["BatchProcessingUseCase"]
    UC --> EXP_UC["ExportChapterUseCase"]
    BAT_UC --> OCR_UC
    BAT_UC --> SEG_UC
    UC --> UOW["SqlAlchemyUnitOfWork"]
    IMP_UC --> ZIP["SafeZipArchiveExtractor"]
    UOW --> DB["MariaDB 10.4 (127.0.0.1:3306)"]
    UC --> FS["STORAGE_ROOT/projects/.../runs/<uuid>/"]
```

## Modelo relacional completo (migración `0002`)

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
```

## Concurrencia, resiliencia y seguridad

- **Reclamo exclusivo**: `claim_job` usa `UPDATE ... WHERE status IN ('pending', 'interrupted')` y `claim_next_item` usa `SELECT ... FOR UPDATE`.
- **Reutilización OCR**: una única instancia de `PaddleOcrEngine` por trabajo batch en CPU (no toca GPU de ComfyUI).
- **Cancelación cooperativa**: `job cancel` activa `cancel_requested=true`; el worker lo consulta entre páginas y marca las restantes `cancelled`.
- **Reintentos y recuperación**: cada intento fallido/reintentado crea un nuevo `processing_run` UUID sin sobrescribir artefactos previos ni reprocesar páginas `completed`.
- **ZIP seguro**: pre-validación de rutas, symlinks, límites de archivos, tamaño expandido y razón de compresión antes de extraer en temporal.
- **Migraciones**: `0001_initial_schema.py` permanece congelada; `0002_chapter_batch_processing.py` añade las 3 tablas nuevas con guarda pre-DDL en `downgrade()`.
