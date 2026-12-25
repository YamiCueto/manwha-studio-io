# AGENTS.md — Manhwa Studio IO

Guía operativa para agentes y colaboradores que trabajen en este repositorio.

## Restricciones obligatorias

1. **ComfyUI intacto**: No modificar `C:\LLM\ComfyUI_windows_portable`, su Python embebido ni sus dependencias.
2. **Aislamiento**: Instalar dependencias únicamente dentro de `.venv` del repositorio. Nunca instalar paquetes globalmente ni modificar controladores NVIDIA/CUDA.
3. **Privacidad y ejecución local**: No usar servicios externos de inferencia ni enviar imágenes o diálogos a terceros. No exponer nombres de bases/usuarios ajenos ni subir contenido bajo `workspace/projects/`.
4. **Propiedad intelectual**: No descargar capítulos ni material protegido. Usar únicamente material propio, autorizado, sintético o de dominio público.
5. **Control de versiones**: No realizar `git commit`, tags ni `git push` sin autorización explícita.
6. **Base de datos segura**: No usar `root` desde casos de uso ni pruebas, no commitear credenciales reales (`.env`, `.env.test`), no modificar configuraciones globales de MariaDB ni bases de datos ajenas, y nunca ejecutar pruebas destructivas o `downgrade` fuera de `manhwa_studio_test`.
7. **Migraciones**: Nunca editar una migración ya aplicada (`0001_initial_schema.py`, `0002_chapter_batch_processing.py`, `0003_worker_ownership_leases.py`); añadir una nueva revisión con guarda pre-DDL en `downgrade()`.
8. **Código limpio**: Sin comentarios redundantes; contratos explícitos con Pydantic y `Protocol`.
9. **Evidencia verificable**: No declarar pruebas exitosas ni métricas sin ejecución real y salida verificada. Si un gate depende de autorización pendiente, declararlo `BLOCKED`.

## Arquitectura

Arquitectura hexagonal bajo `src/manhwa_ocr/`:

- `domain/`: `ocr.py`, `segmentation.py`, `persistence.py`, `batch.py` y puertos `Protocol`. Sin dependencias de PaddleOCR, OpenCV, Pillow, SQLAlchemy ni filesystem.
- `application/`: `ExtractTextUseCase`, `SegmentPanelsUseCase`, `CatalogService`, `HybridRunPersister`, `ImportChapterUseCase`, `BatchProcessingUseCase`, `ExportChapterUseCase`.
- `infrastructure/`: `ocr/`, `imaging/` (incl. `SafeZipArchiveExtractor`), `segmentation/`, `persistence/` (incl. `STORAGE_ROOT`), `database/` (SQLAlchemy 2.x + PyMySQL + Alembic).
- `interfaces/`: CLI (`extract`, `segment`, `project`, `chapter`, `image`, `runs`, `job`), API REST local (`api/`, FastAPI + Uvicorn en `127.0.0.1:8000`) y trabajador independiente (`worker/`).
- `apps/studio-web/`: Frontend Angular 22 + TypeScript + Konva.js (editor visual oscuro en `127.0.0.1:4200`).

## Comandos habituales (PowerShell)

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit -v
.\.venv\Scripts\python.exe -m pytest tests/integration -v
.\.venv\Scripts\python.exe -m ruff check src tests scripts migrations
.\.venv\Scripts\python.exe -m pip check
```

## Convenciones

- Cada ejecución `extract` o `segment` usa un `run_id` UUID y staging atómico.
- Sin `--persist-db`, la CLI nunca se conecta a MariaDB ni importa SQLAlchemy.
- Sin `--ocr`, `segment` nunca importa PaddleOCR ni consulta modelos.
- Los trabajos de capítulo usan cola persistente en MariaDB (`batch_jobs`, `batch_job_items`) con trabajador local secuencial y reutilización de `PaddleOcrEngine`.
- `peak_python_tracked_mb` (`tracemalloc`) y `peak_rss_mb` (muestreo `psutil`) se reportan por separado.
