# ADR-004 — Identidad de ejecuciones por UUID y aislamiento de artefactos

- **Estado**: Aceptado
- **Fecha**: 2026-12-25
- **Contexto**: En Sprint 1, `SegmentPanelsUseCase` escribía en `<output_dir>/<stem>/`, generando colisiones y sobrescrituras cuando distintas imágenes o capítulos compartían nombre de archivo, o al reprocesar la misma imagen.

## Decisión

1. **Identificador único UUID (`run_id`) por ejecución**
   - Tanto `ExtractionRequest` como `SegmentationRequest` aceptan `run_id: str | None = None`; si se omite, el caso de uso genera un UUID v4 nuevo.
   - Los IDs locales (`panel_001`, `region_001`, `dialogue_001`) permanecen deterministas dentro de su ejecución, pero no son globalmente únicos.

2. **Estructura de rutas aisladas**
   - **Modo standalone (sin DB)**:
     - `extract`: `<output_dir>/runs/<run_id>/<stem>.ocr.json` y `<stem>.annotated.png`.
     - `segment`: `<output_dir>/runs/<run_id>/<stem>.segmentation.json`, `<stem>.annotated.png` y `panels/panel_001.png`.
   - **Modo híbrido (`--persist-db --project-id <uuid> --chapter-id <uuid>`)**:
     - `<output_dir>/projects/<project_id>/chapters/<chapter_id>/images/<image_id>/runs/<run_id>/...`
   - Todas las rutas internas del manifiesto JSON siguen siendo relativas al directorio de la ejecución.

3. **Escritura en staging y publicación atómica**
   - Cada ejecución escribe primero en `.staging_<run_id>`.
   - Solo cuando todos los artefactos se generaron correctamente se renombra a `<run_id>`.
   - Ante cualquier error se elimina únicamente `.staging_<run_id>`; las ejecuciones previas nunca se eliminan ni sobrescriben.
   - Se valida explícitamente que ninguna ruta de salida coincida con `input_path`.

4. **Compatibilidad con contratos `1.0.0`**
   - Los esquemas JSON `ocr.json` (`1.0.0`) y `segmentation.json` (`1.0.0`) se mantienen compatibles. Las métricas nuevas de memoria (`peak_python_tracked_mb`, `peak_rss_mb`, `rss_sampling_method`) son opcionales con valor por defecto `None`.
