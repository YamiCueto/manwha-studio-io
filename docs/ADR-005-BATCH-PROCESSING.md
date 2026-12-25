# ADR-005 — Cola persistente en MariaDB y procesamiento por lotes secuencial

- **Estado**: Aceptado
- **Fecha**: 2026-12-25
- **Contexto**: `manhwa-studio-io` requiere pasar del procesamiento por imagen individual al procesamiento recuperable de capítulos completos (importación multipágina, progreso persistente, cancelación cooperativa, reintentos y exportación consolidada) sin añadir infraestructura pesada (Redis, Celery o RabbitMQ) ni competir por la GPU reservada para ComfyUI.

## Decisión

1. **Separación entre imagen física y posición de lectura (`chapter_pages`)**
   - `source_images` sigue deduplicando por `(chapter_id, sha256)`.
   - `chapter_pages` representa la posición ordinal (`page_number >= 1`) dentro del capítulo y conserva `original_filename`, `source_kind` (`directory`, `zip`, `files`) e `is_duplicate`. Así una misma imagen física deduplicada puede aparecer en varias posiciones sin duplicar archivos en disco.

2. **Cola persistente en MariaDB sin brokers externos (`batch_jobs`, `batch_job_items`)**
   - MariaDB es la fuente de verdad de los estados de trabajos (`pending`, `running`, `completed`, `partial`, `failed`, `cancelled`, `interrupted`) y páginas (`pending`, `running`, `completed`, `failed`, `cancelled`, `interrupted`).
   - Exclusividad y control de propiedad entre trabajadores (actualizado en Sprint 02.1, migración `0003_worker_ownership_leases.py`):
     - `lease_owner`, `lease_expires_at`, `heartbeat_at` y token monótono `owner_generation` en `batch_jobs`, más `owner_generation` en `batch_job_items`.
     - Reclamo transaccional `SELECT ... FOR UPDATE` en `claim_job` (admite `pending`, `interrupted` o `running` con lease expirado), incrementando `owner_generation` y **sin limpiar `cancel_requested`**.
     - Heartbeat en hilo daemon que renueva el lease únicamente si coincide `worker_id`, `owner_generation` y el lease no expiró.
     - Validación transaccional de propiedad antes de reclamar página, vincular `processing_run_id`, completar, fallar, cancelar restantes o finalizar el trabajo.
     - `resume`, `retry` y `reconcile` se rechazan si existe un trabajador activo con lease vigente; tras expiración se reconcilian ejecuciones huérfanas (`completed` → confirma página, `failed` → falla página, `pending`/`running` → marca run `failed` y página `interrupted`, sin run → `interrupted`).

3. **Trabajador local secuencial con reutilización de `PaddleOcrEngine`**
   - Reutiliza `ExtractTextUseCase`, `SegmentPanelsUseCase`, `PaddleOcrEngine` y `HybridRunPersister` sin duplicar motores.
   - Una única instancia de `PaddleOcrEngine` se crea de forma lazy al procesar la primera página que requiere OCR y se reutiliza en todas las páginas siguientes del trabajo, manteniendo CPU como dispositivo por defecto y protegiendo la VRAM de ComfyUI.

4. **Importación segura y orden natural**
   - Ordenamiento natural (`natural_sort_key`: `1.webp`, `2.webp`, `10.webp`).
   - Extracción ZIP en directorio temporal con validación previa: bloqueo de rutas absolutas, letras de unidad, `..`, bytes nulos, symlinks, límites de archivos, tamaño por archivo, tamaño total expandido y razón de compresión (`zip bomb`).
   - Los archivos originales nunca se modifican ni se eliminan; la reimportación es idempotente.

5. **Resiliencia y checkpoints por página**
   - Cada página ejecuta commit de progreso al terminar; un fallo individual marca `failed` sin abortar el resto del capítulo (estado final `partial`).
   - Cancelación cooperativa mediante `cancel_requested` leído entre páginas.
   - Los reintentos (`job retry`) y reanudaciones (`job resume`) generan nuevos `processing_run` UUID sin sobrescribir artefactos anteriores ni reprocesar páginas `completed` salvo `--include-completed`.

6. **Migraciones incrementales `0002` y `0003`**
   - No se modifican `0001_initial_schema.py` ni `0002_chapter_batch_processing.py`.
   - Ambas mantienen la guarda pre-DDL fail-closed en `downgrade()`.
   - Validadas exclusivamente sobre `manhwa_studio_test` (`0001 → 0002 → 0001 → 0002 → 0003 → 0002 → 0003`); pendiente autorización explícita para aplicar `0002` y `0003` en `manhwa_studio`.

## Consecuencias

- Cero dependencias externas adicionales (sin Redis/Celery/RabbitMQ).
- La cancelación es cooperativa entre páginas (no aborta una inferencia OCR en curso).
- La escalabilidad paralela queda pospuesta hasta medir el impacto real de múltiples instancias de PaddleOCR sobre RAM y CPU.
