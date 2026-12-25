# SPRINT_03_1_REPORT — Visual Editor Stabilization & Local Acceptance

- **Estado global**: **PARTIAL** *(todos los gates técnicos A–E y el despliegue en vivo del Gate F están en **PASS**; permanece en `PARTIAL` hasta que el usuario complete el recorrido de aceptación manual en `http://127.0.0.1:4200`).*
- **Fecha**: 2026-12-25
- **Workspace**: `C:\LLM\projects\manhwa-studio-io`
- **Baseline**: `af054a8` (sin commits, tags ni push realizados).
- **Sprint 04 iniciado**: No.
- **Depuración remota de Chrome**: No habilitada.

## 1. Estado por Gate

| Gate | Estado | Evidencia verificable |
|---|---|---|
| Gate A — Reproducibilidad | PASS | `requirements.lock` actualizado con `90` paquetes fijados (`fastapi==0.168.5`, `uvicorn==0.58.0`, `starlette==1.11.2`, `python-multipart==0.0.37`, `httpx==0.28.1`, `annotated-doc==0.0.7`, `opentelemetry-api==1.46.2`). Validado en venv limpio CPython `3.12.14` (`pip check` limpio, `CLEAN_VENV_IMPORTS=PASS`, venv temporal eliminado). Frontend validado con `npm ci` (`294` paquetes, `0` vulnerabilidades), `ng build` (`260.77 kB` inicial + `294.47 kB` lazy) y Vitest (`9/9 passed`). |
| Gate B — Consistencia del editor | PASS | Cancelación explícita de `Subscription` previas + secuencias monótonas (`projectReqSeq`, `chapterReqSeq`, `pagesReqSeq`, `pageLoadReqSeq`, `saveReqSeq`) en `editor-shell.component.ts`. Limpieza inmediata de contexto al cambiar página, edición/canvas/guardado deshabilitados mientras `loadingPage() || saving()`, e ignorado de respuestas tardías de guardado si cambió página o generación. |
| Gate C — Protección de correcciones humanas | PASS | Snapshot determinista (`buildReviewSnapshot`) + `isDirty()`, sincronización automática del formulario al editar/cambiar de región (`commitActiveRegionForm()`), modal de cambios sin guardar (**Cancelar / Descartar / Guardar y continuar**) en cambios de página/capítulo/proyecto, aviso `beforeunload`, protección frente a refresco automático al finalizar trabajos (`newerRunAvailable`), vinculación de la revisión al `processing_run_id` de origen, resolución explícita de conflictos HTTP `409` (**Conservar local y reintentar / Recargar servidor**) y texto OCR original de solo lectura. |
| Gate D — Migraciones locales en `manhwa_studio` | PASS | Integridad del respaldo verificada (`SHA-256: 85d2929df8c0d9c347975296a9e099f81a94c2bc7774f7db9ed871a39780d840`, `30,820` bytes). Upgrade único `0001_initial_schema` → `0002` → `0003` → `0004_human_reviews` (`15` tablas verificadas). Sin cambios en otras bases, usuarios, firewall ni XAMPP. |
| Gate E — Pruebas y calidad | PASS | **Suite Python completa en una sola corrida**: **`103 passed in 63.79s`**, `RUFF_EXIT=0`, `PIP_EXIT=0`. **Frontend Vitest**: **`9 passed (9)`** en `1.12s` (incluye `4` regresiones nuevas en `editor-shell.component.spec.ts`: cancelación de solicitud obsoleta y bloqueo durante carga, preservación de cambios de formulario y modal de navegación, protección ante refresco automático de job y resolución explícita de HTTP `409` preservando `processing_run_id` de origen y texto OCR original). |
| Gate F — Entorno visual en vivo | PASS / Pendiente aceptación manual | API (`127.0.0.1:8000`, PID `49268`), Web (`127.0.0.1:4200`, PID `44216`), Worker independiente (activo sin aviso `runpy` gracias a `worker/__main__.py`), MariaDB (`127.0.0.1:3306`, PID `36496`, `0004_human_reviews`), ComfyUI intacto (`127.0.0.1:8188`, PID `39832`). Proyecto real `Demo Aceptación S3.1` procesado con OCR offline español (`2/2 completed`, textos `['No podemos esperar.', 'Sigue el camino.']`, `2` paneles, `4` candidatos a globo). |
| Gate G — Cierre | PASS (esperando aceptación) | Reporte y evidencias en `docs/SPRINT_03_1_REPORT.md` y `docs/evidence/sprint-03-1/validation_summary.json`. Sin comentarios en código, sin commits ni push, sin Sprint 04. |

## 2. Mejoras adicionales detectadas durante la validación

- `scripts/studio/start-studio.ps1`: ahora exporta explícitamente `$env:STUDIO_API_HOST` y `$env:STUDIO_API_PORT` antes de lanzar la API.
- `src/manhwa_ocr/interfaces/worker/__main__.py`: añadido para ejecutar `-m manhwa_ocr.interfaces.worker` sin el `RuntimeWarning` de `runpy` (`start-worker.ps1` y `start-studio.ps1` actualizados).

## 3. Recorrido de aceptación manual (entorno activo)

Abre **`http://127.0.0.1:4200`** en tu navegador (el proyecto **`Demo Aceptación S3.1`** ya está procesado en `manhwa_studio`):

1. **Conectividad**: verifica en la barra inferior `MariaDB conectado · 0004_human_reviews` y `CPU · OCR local`.
2. **Navegación y zoom**: alterna entre `Página 001` y `Página 002`; prueba `−`, `+`, `Ajustar`, rueda del ratón y herramienta `Mano`.
3. **Importación (opcional)**: crea un capítulo nuevo (`+ Capítulo`) y pulsa `Importar` con imágenes PNG/JPG/WebP o un ZIP autorizado.
4. **OCR y segmentación (opcional)**: en el capítulo nuevo pulsa `Procesar capítulo` (`Segmentación + globos + OCR`, `es`, `offline`), abre la pestaña `Trabajos` y observa el polling automático del worker hasta `completed`.
5. **Edición de diálogos y redimensionamiento**: en `Página 001`, selecciona una región en el lienzo o en `Orden de lectura`; mueve/redimensiona el recuadro amarillo con `Seleccionar` y verifica que las coordenadas `x1..y2` siguen en espacio original de imagen.
6. **Protección de cambios**: edita `Texto corregido` sin guardar y cambia a otra región (el cambio se conserva) y luego intenta cambiar a `Página 002` (debe aparecer el modal `Cambios sin guardar` con `Cancelar / Descartar / Guardar y continuar`).
7. **Guardado y recarga**: pulsa `Guardar corrección` (debe mostrar `v1`), recarga el navegador (`F5`) y confirma que `Página 001` muestra `Rev v1`, conserva tu texto corregido y mantiene intacto `Texto detectado`.
8. **Exportación**: pulsa `Exportar` y abre el JSON descargado para verificar `has_review: true`, `review_version`, `review.regions` y los datos OCR originales intactos.

Para detener únicamente los procesos del estudio cuando termines (sin tocar MariaDB ni ComfyUI), cierra las tareas daemon o ejecuta `scripts/studio/stop-studio.ps1` cuando los lances desde `start-studio.ps1`.
