# SPRINT_03_REPORT — Local API & Visual Editor

- **Estado global**: **PARTIAL** *(implementación de API FastAPI, worker independiente, fencing atómico, migración `0004`, frontend Angular 22 + Konva.js y lanzadores completada y verificada por pruebas reales y flujo HTTP E2E; **dos ítems externos pendientes**: (1) autorización explícita para migrar `manhwa_studio` de `0001` a `0004` y (2) capturas/validación visual interactiva en Chrome bloqueadas por remote debugging deshabilitado).*
- **Fecha**: 2026-12-25
- **Workspace**: `C:\LLM\projects\manhwa-studio-io`
- **Baseline**: `5150806` (sin commits, tags ni push realizados).
- **Sprint 04 iniciado**: No.

## 1. Estado por Gate

| Gate | Estado | Evidencia |
|---|---|---|
| Gate 0 — Preflight y respaldo | PASS / Pendiente autorización en `dev` | Respaldo `workspace/backups/manhwa_studio_pre_s3_20261225_151708.sql` (`30,820` bytes, SHA-256 en [manhwa_studio_backup_meta.json](file:///c:/LLM/projects/manhwa-studio-io/docs/evidence/sprint-03/manhwa_studio_backup_meta.json)). `manhwa_studio` sigue en `0001_initial_schema` (`10` tablas) hasta autorización explícita. Node `v24.19.0`, npm `11.17.0`, ComfyUI (`39832`) y MariaDB (`36496`) verificados. |
| Gate A — Estabilización atómica del worker | PASS | `HybridRunPersister` valida `assert_job_ownership` (`FOR UPDATE`) y `assert_run_active` (`status IN ('pending', 'running')`) en la **misma transacción** que guarda detalles/artefactos, finaliza `processing_run` y confirma `batch_job_items`. Verificado en `test_atomic_fencing_blocks_stale_run_completion_and_reactivation`. |
| Gate B — API REST local (`/api/v1`) | PASS | FastAPI `0.168.5` + Uvicorn `0.58.0` en `127.0.0.1:8000` (`src/manhwa_ocr/interfaces/api/`). Routers separados (`health`, `catalog`, `processing`, `reviews`), envelope uniforme de errores, CORS estricto localhost, middleware `Origin` (`403` ante origen externo), verificación `STORAGE_ROOT`, contrato OpenAPI exportado en [openapi.json](file:///c:/LLM/projects/manhwa-studio-io/docs/evidence/sprint-03/openapi.json). |
| Gate C — Trabajador independiente | PASS | `src/manhwa_ocr/interfaces/worker/main.py` (`manhwa-worker`) separado del event loop HTTP. `POST /api/v1/jobs`, `/resume` y `/retry` responden `202 Accepted`. Probado con OCR real offline (`job=b04f4c03-2a35-4817-8cff-1bdeae39a9cd`, `2/2 completed`). Sin Redis/RabbitMQ/Celery. |
| Gate D — Frontend Angular 22 + Konva.js | PASS | `apps/studio-web/` con Angular CLI `22.3.2`, TypeScript `6.0.2`, Konva `10.14.0`, standalone + lazy loading (`editor-shell-component`), Reactive Forms, Signals, `HttpClient`, `package-lock.json` local. Build producción: `260.71 kB` inicial + `284.82 kB` lazy. Vitest: `5/5 passed`. |
| Gate E — Interfaz oscura de escritorio | PASS (código y HTTP) / BLOCKED (captura Chrome) | Layout de escritorio oscuro original (`styles.css`): barra superior (proyectos/capítulos/importar/exportar/procesar), miniaturas a la izquierda, lienzo Konva al centro, inspector + orden de lectura + trabajos con polling HTTP a la derecha y barra inferior (`MariaDB conectado`, progreso, zoom, `CPU · OCR local`). |
| Gate F — Editor visual Konva.js | PASS (build + tests matemáticos) / BLOCKED (interacción Chrome) | Visualización original, zoom/pan, paneles azules, candidatos a globo punteados, regiones editables (`Transformer` move/resize), creación manual (`Crear región`), eliminación lógica, orden de lectura, clasificación y badges de baja confianza. Transformación de coordenadas verificada con `canvas-math.spec.ts` (`4/4 passed`). |
| Gate G — Revisiones y migración `0004` | PASS en `test` / Pendiente en `dev` | `migrations/versions/0004_human_reviews.py` (`page_reviews` + `page_review_revisions`, `0001`–`0003` intactas). Round-trip real en `manhwa_studio_test`: `0003 → 0004 (15 tbl) → 0003 (13 tbl) → 0004 (15 tbl)`. Control optimista `expected_version` (`409 Conflict` verificado en `test_api_full_flow_worker_reviews_conflict_and_export`). |
| Gate H — Integración real | PARTIAL | Flujo real **HTTP + MariaDB + Worker OCR offline + Export** validado (`LIVE_HTTP_E2E=PASS`, textos reales `['No podemos esperar.', 'Sigue el camino.']`, `SAVE_REVIEW=200 v1`, `EXPORT=200 reviewed_pages=1`). Validación interactiva visual en Chrome **BLOCKED**: `DevToolsActivePort` ausente (Chrome remote debugging no habilitado). |
| Gate I — Pruebas y calidad | PASS | `ruff check src tests scripts migrations` (`All checks passed!`), `pip check` (`No broken requirements found.`), `COMMENT_HITS=[]`. Python recolectadas: `103` (`75` unit + `28` integration). Corrida completa: `102 passed, 1 failed` (doble en memoria `_InMemoryRepo` sin `assert_run_active`); tras actualizar el doble, `test_sprint1_1_stabilization.py`: `8 passed in 1.91s`. Frontend: `ng build` OK y Vitest `5/5 passed`. |
| Gate J — Lanzadores PowerShell | PASS | Creados sin comentarios bajo `scripts/studio/`: `start-api.ps1`, `start-worker.ps1`, `start-web.ps1`, `start-studio.ps1`, `stop-studio.ps1`. Solo detienen PIDs propios de `.studio-pids.json` sin tocar ComfyUI ni MariaDB. |
| Gate K — Documentación y evidencias | PASS | Creados `docs/ADR-006-LOCAL-API-AND-EDITOR.md`, `docs/SPRINT_03_REPORT.md`, `docs/evidence/sprint-03/` (`openapi.json`, `migrations/0004_*.sql`, `manhwa_studio_backup_meta.json`, `e2e_api_export_sample.json`, `validation_summary.json`). Actualizados `README.md`, `ARCHITECTURE.md` y `AGENTS.md`. |

## 2. Evidencia de pruebas y E2E real

- **OpenAPI exportado**: [openapi.json](file:///c:/LLM/projects/manhwa-studio-io/docs/evidence/sprint-03/openapi.json)
- **SQL migración `0004`**: [0004_upgrade.sql](file:///c:/LLM/projects/manhwa-studio-io/docs/evidence/sprint-03/migrations/0004_upgrade.sql) y [0004_downgrade.sql](file:///c:/LLM/projects/manhwa-studio-io/docs/evidence/sprint-03/migrations/0004_downgrade.sql)
- **Muestra real de manifiesto exportado con revisión humana**: [e2e_api_export_sample.json](file:///c:/LLM/projects/manhwa-studio-io/docs/evidence/sprint-03/e2e_api_export_sample.json)
- **Resumen estructurado**: [validation_summary.json](file:///c:/LLM/projects/manhwa-studio-io/docs/evidence/sprint-03/validation_summary.json)

## 3. Bloqueos y autorizaciones pendientes

1. **Migraciones en `manhwa_studio` (desarrollo)**: la base principal sigue en `0001_initial_schema` (`10` tablas), con respaldo listo en `workspace/backups/manhwa_studio_pre_s3_20261225_151708.sql`. Se requiere autorización explícita para ejecutar `alembic upgrade head` (`0002` + `0003` + `0004`).
2. **Validación visual interactiva y capturas en Chrome**: el servidor Chrome DevTools MCP reportó `Could not find DevToolsActivePort`. Para completar el Gate H visual basta con abrir Chrome, activar `chrome://inspect/#remote-debugging`, iniciar el estudio con `scripts/studio/start-studio.ps1` y re-ejecutar el agente de navegador.

## 4. Estado de servicios

- **ComfyUI**: `127.0.0.1:8188` (PID `39832`) intacto.
- **MariaDB**: `127.0.0.1:3306` (PID `36496`), aislado en localhost.
  - `manhwa_studio`: `0001_initial_schema` (`10` tablas).
  - `manhwa_studio_test`: `0004_human_reviews` (`15` tablas).
- **Servidores temporales de prueba (`8000`, `4200`)**: detenidos limpiamente.
