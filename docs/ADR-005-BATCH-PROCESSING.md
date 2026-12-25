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
   - Exclusividad entre trabajadores mediante:
     - `UPDATE ... WHERE id = :id AND status IN ('pending', 'interrupted')` (`claim_job`).
     - `SELECT ... WHERE status = 'pending' ORDER BY page_number ASC LIMIT 1 FOR UPDATE` (`claim_next_item`).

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

6. **Migración incremental `0002_chapter_batch_processing.py`**
   - No se modifica `0001_initial_schema.py`.
   - Mantiene la guarda pre-DDL fail-closed en `downgrade()`.
   - Validada exclusivamente sobre `manhwa_studio_test` (`0001 → 0002 → 0001 → 0002`); pendiente autorización explícita para aplicarla en `manhwa_studio`.

## Consecuencias

- Cero dependencias externas adicionales (sin Redis/Celery/RabbitMQ).
- La cancelación es cooperativa entre páginas (no aborta una inferencia OCR en curso).
- La escalabilidad paralela queda pospuesta hasta medir el impacto real de múltiples instancias de PaddleOCR sobre RAM y CPU.
