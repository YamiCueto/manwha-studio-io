# ARCHITECTURE.md — Manhwa Studio IO (Sprint 1.1)

## Visión general

Plataforma local con arquitectura hexagonal ligera que mantiene **independencia total** entre:

- Motores de procesamiento (`PaddleOcrEngine`, `OpenCvPanelDetector`, `HeuristicDialogueCandidateDetector`).
- Persistencia JSON/archivos (siempre disponible sin base de datos).
- Persistencia relacional opcional en MariaDB `10.4` mediante SQLAlchemy 2.x, Alembic y `UnitOfWork`.

```mermaid
flowchart LR
    CLI["CLI / Futura GUI"] --> UC["Use Cases (Extract | Segment | Catalog)"]
    UC --> DP["Domain Ports (Protocol)"]
    DP -.-> OCR["PaddleOcrEngine (CPU offline)"]
    DP -.-> CV["OpenCvPanelDetector + DialogueDetector"]
    DP -.-> UOW["SqlAlchemyUnitOfWork (opcional)"]
    DP -.-> FS["Artifact Storage (staging + runs/<uuid>/)"]
    UOW --> DB["MariaDB 10.4 (InnoDB utf8mb4_unicode_ci)"]
    AL["Alembic Migrations"] --> DB
```

## Modelo relacional (MariaDB 10.4)

```mermaid
erDiagram
    PROJECTS ||--o{ CHAPTERS : contains
    CHAPTERS ||--o{ SOURCE_IMAGES : contains
    SOURCE_IMAGES ||--o{ PROCESSING_RUNS : executed_as
    PROCESSING_RUNS ||--o{ PANELS : produces
    PROCESSING_RUNS ||--o{ TEXT_REGIONS : produces
    PROCESSING_RUNS ||--o{ DIALOGUE_CANDIDATES : produces
    PROCESSING_RUNS ||--o{ ARTIFACTS : stores_meta
    PANELS ||--o{ DIALOGUE_CANDIDATES : bounds
    TEXT_REGIONS ||--o| TEXT_ASSOCIATION : maps_to
    PANELS ||--o{ TEXT_ASSOCIATION : receives
    DIALOGUE_CANDIDATES ||--o{ TEXT_ASSOCIATION : links
```

Integridad anti-cruce de ejecuciones:
- `panels`, `text_regions` y `dialogue_candidates` tienen `UNIQUE (run_id, id)` y `UNIQUE (run_id, local_id)`.
- `text_associations` y `dialogue_candidates` usan FKs compuestas incluyendo `run_id`, impidiendo asociar entidades de ejecuciones diferentes a nivel de InnoDB.

## Organización de artefactos por ejecución (ADR-004)

- **Standalone**:
  - `<output_dir>/runs/<run_id>/<stem>.ocr.json` y `<stem>.annotated.png`.
  - `<output_dir>/runs/<run_id>/<stem>.segmentation.json`, `<stem>.annotated.png` y `panels/panel_001.png`.
- **Con `--persist-db --project-id <uuid> --chapter-id <uuid>`**:
  - `<output_dir>/projects/<project_id>/chapters/<chapter_id>/images/<image_id>/runs/<run_id>/...`

## Secuencia de persistencia híbrida y recuperación ante fallos

```mermaid
sequenceDiagram
    participant CLI
    participant Cat as CatalogService
    participant DB as MariaDB (UoW)
    participant UC as Extract/Segment UseCase
    participant FS as Filesystem (.staging -> run_id)

    CLI->>Cat: validate_project_chapter + register_image
    Cat->>DB: COMMIT source_image (idempotente por chapter+sha256)
    CLI->>DB: create_pending_run(pending) -> mark_running(running)
    CLI->>UC: execute(request con run_id)
    UC->>FS: escribir en .staging_<run_id> y renombrar atómico a <run_id>
    alt éxito en FS y DB
        CLI->>DB: save_run_details + artifacts + status=completed (COMMIT único)
    else error en FS o DB
        UC->>FS: eliminar solo .staging_<run_id> (sin tocar runs previos)
        CLI->>DB: mark_failed(status=failed, error_message)
    end
```

## Compatibilidad de memoria y contratos

- Contratos JSON `ocr` (`1.0.0`) y `segmentation` (`1.0.0`) compatibles hacia atrás.
- `peak_python_tracked_mb` reporta `tracemalloc`; `peak_rss_mb` reporta pico RSS muestreado con `psutil` (`rss_sampling_method="sampled"`).
