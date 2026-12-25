# AGENTS.md — Manhwa Studio IO

Guía operativa para agentes y colaboradores que trabajen en este repositorio.

## Restricciones obligatorias

1. **ComfyUI intacto**: No modificar `C:\LLM\ComfyUI_windows_portable`, su Python embebido ni sus dependencias.
2. **Aislamiento**: Instalar dependencias únicamente dentro de `.venv` del repositorio. Nunca instalar paquetes globalmente ni modificar controladores NVIDIA/CUDA.
3. **Privacidad y ejecución local**: No usar servicios externos de inferencia ni enviar imágenes o diálogos a terceros.
4. **Propiedad intelectual**: No descargar capítulos ni material protegido. Usar únicamente material propio, autorizado, sintético o de dominio público.
5. **Control de versiones**: No realizar `git commit`, tags ni `git push` sin autorización explícita.
6. **Base de datos segura**: No usar `root` desde casos de uso ni pruebas, no commitear credenciales reales (`.env`, `.env.test`), no modificar configuraciones globales de MariaDB ni bases de datos ajenas, y nunca ejecutar pruebas destructivas fuera de `manhwa_studio_test`.
7. **Código limpio**: Sin comentarios redundantes; contratos explícitos con Pydantic y `Protocol`.
8. **Evidencia verificable**: No declarar pruebas exitosas ni métricas sin ejecución real y salida verificada. Si un gate depende de autorización pendiente, declararlo `BLOCKED`.

## Arquitectura

Arquitectura hexagonal bajo `src/manhwa_ocr/`:

- `domain/`: modelos Pydantic/dataclasses (`ocr.py`, `segmentation.py`, `persistence.py`) y puertos `Protocol`. Sin dependencias de PaddleOCR, OpenCV, Pillow, SQLAlchemy ni filesystem.
- `application/`: `ExtractTextUseCase`, `SegmentPanelsUseCase`, `CatalogService`, `HybridRunPersister`.
- `infrastructure/`: `ocr/`, `imaging/`, `segmentation/`, `persistence/`, `database/` (SQLAlchemy 2.x + PyMySQL + Alembic).
- `interfaces/`: CLI (`extract`, `segment`, `project`, `chapter`, `image`, `runs`).

## Comandos habituales (PowerShell)

```powershell
# Pruebas unitarias
.\.venv\Scripts\python.exe -m pytest tests/unit -v

# Pruebas de integración offline (sin MariaDB)
.\.venv\Scripts\python.exe -m pytest tests/integration -m "integration and not mariadb" -v

# Pruebas de integración MariaDB (requieren manhwa_studio_test y .env.test)
.\.venv\Scripts\python.exe -m pytest tests/integration -m mariadb -v

# Análisis estático
.\.venv\Scripts\python.exe -m ruff check src tests scripts migrations

# Verificar dependencias
.\.venv\Scripts\python.exe -m pip check

# Compilar SQL offline de migraciones (sin tocar MariaDB)
.\.venv\Scripts\python.exe -m alembic upgrade head --sql
```

## Convenciones

- Cada ejecución `extract` o `segment` usa un `run_id` UUID y se escribe en `runs/<run_id>/` mediante staging atómico.
- Sin `--persist-db`, la CLI nunca se conecta a MariaDB ni importa SQLAlchemy.
- Sin `--ocr`, `segment` nunca importa PaddleOCR ni consulta modelos.
- Las regiones con `confidence < min_confidence` se conservan marcadas con `requires_review: true`.
- `peak_python_tracked_mb` (`tracemalloc`) y `peak_rss_mb` (muestreo `psutil`) se reportan por separado.
