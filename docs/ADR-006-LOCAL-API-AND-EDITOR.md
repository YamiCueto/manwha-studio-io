# ADR-006 — API local FastAPI, trabajador independiente y editor visual Angular + Konva.js

- **Estado**: Aceptado
- **Fecha**: 2026-12-25
- **Contexto**: Con el motor OCR, segmentación, importación segura y cola persistente en MariaDB endurecidos (Sprint 02.1), se requiere exponer una API REST local y un editor visual de escritorio sin introducir brokers externos (Redis/Celery/RabbitMQ), sin competir por la GPU de ComfyUI y preservando los resultados OCR originales.

## Decisión

1. **Estabilización transaccional final del trabajador (Gate A)**
   - `HybridRunPersister.complete_ocr_run`, `complete_segmentation_run` y `mark_failed` aceptan `owner_guard=(job_id, worker_id, owner_generation)` y `batch_item_completion=(item_id, duration_ms)`.
   - Dentro de una **única transacción** se valida `assert_job_ownership` (`FOR UPDATE`), `assert_run_active` (`status IN ('pending', 'running')`), se insertan los detalles/artefactos, se marca la ejecución `completed` y se confirma `batch_job_items` + progreso.
   - Una ejecución ya finalizada o reconciliada (`failed`/`completed`) no puede ser reactivada ni sobrescrita por un trabajador obsoleto.

2. **API REST local FastAPI (`/api/v1`)**
   - Escucha por defecto únicamente en `127.0.0.1:8000`.
   - CORS restringido a orígenes locales (`127.0.0.1:4200`, `localhost:4200`, `127.0.0.1:8000`, `localhost:8000`), más middleware que rechaza con `403` cualquier mutación con `Origin` ajeno.
   - Imágenes y artefactos servidos únicamente por UUID autorizados y rutas validadas dentro de `STORAGE_ROOT`.
   - Creación/reanudación/reintento de trabajos devuelven `202 Accepted` inmediatamente sin ejecutar OCR dentro del event loop.

3. **Trabajador local independiente**
   - Módulo `src/manhwa_ocr/interfaces/worker/main.py` (`manhwa-worker`) que consume la cola persistente `batch_jobs` con polling HTTP desde el frontend, reutilizando lease, heartbeat, fencing y reconciliación.

4. **Frontend Angular 22 + TypeScript 6 + Konva.js 10 (`apps/studio-web/`)**
   - Componentes standalone con lazy loading (`editor-shell-component`), Reactive Forms, Signals, `HttpClient` tipado estricto y `package-lock.json` local sin instalaciones globales.
   - Todas las coordenadas del editor se convierten y almacenan en el espacio entero de la imagen original (`stageToImagePoint`, `clampBBoxToImage`), independientemente del zoom o panorámica.

5. **Revisiones humanas con bloqueo optimista (migración `0004_human_reviews.py`)**
   - `page_reviews` (versión actual por `chapter_page_id`) y `page_review_revisions` (historial append-only) almacenan correcciones humanas de viñetas, regiones, texto, clasificación, orden de lectura y eliminaciones lógicas sin alterar jamás las tablas originales de OCR/segmentación.
   - Concurrencia controlada mediante `expected_version` (`SELECT ... FOR UPDATE`), respondiendo `409 Conflict` ante desajuste.
   - `ExportChapterUseCase` incorpora las revisiones humanas (`has_review`, `review_version`, `review`) junto a los resultados originales.

## Consecuencias

- La experiencia visual interactiva queda desacoplada del motor OCR en CPU.
- Los cambios humanos son auditables, reversibles y no destructivos.
- La aplicación de migraciones `0002`, `0003` y `0004` sobre `manhwa_studio` permanece sujeta a autorización explícita del propietario.
