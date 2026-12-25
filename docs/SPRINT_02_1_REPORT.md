# SPRINT_02_1_REPORT — Worker Ownership & Batch Hardening

- **Estado global**: **PASS** *(con las migraciones `0002` y `0003` validadas únicamente en `manhwa_studio_test`; `manhwa_studio` permanece en `0001_initial_schema` en espera de autorización explícita).*
- **Fecha**: 2026-12-25
- **Workspace**: `C:\LLM\projects\manhwa-studio-io`
- **Baseline**: `2901cd6` (78 pruebas exitosas, Ruff PASS; sin commits, tags ni push realizados).
- **Sprint 03 iniciado**: No.

## 1. Matriz de cumplimiento

| Requisito | Estado | Evidencia verificable |
|---|---|---|
| Baseline (78 tests + Ruff) | PASS | `78 passed in 58.99s` y `ruff check: All checks passed!` sobre `2901cd6`. |
| Propiedad del trabajador (`lease_owner`, `lease_expires_at`, `heartbeat_at`, `owner_generation`) | PASS | Migración `0003_worker_ownership_leases.py`, `orm.py`, `domain/models/batch.py`, `batch_repositories.py`, `_LeaseHeartbeat` en `batch_processing.py`. |
| Bloqueo de `resume`, `retry` y `reconcile` con trabajador activo | PASS | `test_resume_and_retry_rejected_while_worker_active` verifica rechazo con `PersistenceError` y preservación de `owner_generation=1`. |
| Expiración de lease, recuperación y fencing de trabajador obsoleto | PASS | `test_lease_expiration_recovery_and_stale_worker_fencing`: `renew_lease` retorna `False` para trabajador antiguo; `claim_next_item`, `attach_item_run`, `mark_item_completed`, `mark_item_failed` y `refresh_job_progress` rechazan generación obsoleta. |
| Vinculación previa de `processing_run_id` | PASS | `attach_item_run` persiste `processing_run_id` en `batch_job_items` bajo validación transaccional **antes** de ejecutar OCR/segmentación. |
| Reconciliación idempotente de ejecuciones huérfanas | PASS | `reconcile_orphaned_runs` cubre runs `completed` (confirma ítem), `failed` (solo degrada ítems `running` para preservar idempotencia), `pending`/`running` (marca run `failed` e ítem `interrupted`) y sin run (`interrupted`). Verificado por `test_reconcile_orphaned_runs_covers_completed_running_and_unlinked`. |
| Cancelación previa al reclamo inicial | PASS | `claim_job` no borra `cancel_requested`; `test_cancel_while_pending_is_preserved_on_claim` confirma `status=cancelled`, `0` páginas procesadas y `0` intentos. |
| Endurecimiento de `SafeZipArchiveExtractor` | PASS | Rechazo de duplicados exactos, colisiones `casefold()` (Windows), `./`, `\\`, nombres reservados (`CON`, `PRN`, `AUX`, `NUL`, `COM1-9`, `LPT1-9`), puntos/espacios finales, caracteres de control, `:` (ADS/unidades) y apertura exclusiva (`xb`). |
| Compatibilidad legacy Sprint 01.1 (`SourceImage.relative_path`) | PASS | `ImportChapterUseCase` detecta `relative_path` nulo, fuera de `STORAGE_ROOT`, inexistente o con SHA-256 distinto; copia y verifica SHA-256 sin modificar el archivo origen y actualiza `relative_path`. |
| Migración `0003` sin alterar `0001` ni `0002` | PASS en `test` / Pendiente en `dev` | `git diff` vacío en `0001` y `0002`. Ciclo real en `manhwa_studio_test`: `0002 → 0003 → 0002 → 0003` (`batch_jobs=10`, `batch_job_items=61` intactos). `manhwa_studio` permanece en `0001_initial_schema` (`10` tablas). |
| Suite completa, Ruff y `pip check` | PASS | **`98 passed in 57.45s`**, **0 warnings**, `RUFF_EXIT=0`, `PIP_EXIT=0`. |
| Cero brokers externos, cero comentarios, ComfyUI intacto | PASS | Sin Redis/Celery/RabbitMQ. `COMMENT_HITS=[]`. ComfyUI `127.0.0.1:8188` (PID `39832`) y MariaDB `127.0.0.1:3306` (PID `36496`). |

## 2. Hallazgo real detectado y corregido durante la validación

Durante la primera ejecución de `test_reconcile_orphaned_runs_covers_completed_running_and_unlinked` (`97/98`), se detectó un fallo de idempotencia real:

1. Primera llamada a `reconcile_orphaned_runs(job_id)` marcaba un `processing_run` huérfano (`running`) como `failed` y el ítem asociado como `interrupted`.
2. Al invocar posteriormente `resume_job(job_id)`, una segunda llamada a `reconcile_orphaned_runs(job_id)` encontraba el ítem ya `interrupted` apuntando a ese run recién marcado `failed` y lo degradaba a `failed`, provocando que `resume_job` dejara el trabajo en `partial` en lugar de `completed`.

**Corrección aplicada**: en `reconcile_orphaned_runs`, la transición `run.status == FAILED → item.status = FAILED` solo se aplica cuando `item.status == RUNNING`. Un ítem ya reconciliado a `interrupted` permanece `interrupted` para que `resume_job` lo reprocese con un nuevo `processing_run_id` UUID, conservando el `processing_run_id` previo para auditoría.

## 3. Desglose de pruebas verificadas (`98/98`)

- **Unitarias (`72`)**: incluye `14` nuevas pruebas en `tests/unit/test_sprint2_1_hardening.py` (duplicados ZIP, colisión case-insensitive, `./`, `\\`, 11 nombres reservados/ambiguos en Windows, no sobrescritura de destino existente y round-trip ORM de campos de lease/fencing).
- **Integración (`26`)**:
  - `6` OCR real offline (`test_ocr_integration.py`).
  - `7` segmentación real offline (`test_segmentation_integration.py`).
  - `4` MariaDB Sprint 01.1 (`test_mariadb_integration.py`).
  - `3` MariaDB Sprint 02 (`test_sprint2_mariadb.py`, actualizadas para `owner_generation` y lease activo).
  - `6` MariaDB Sprint 02.1 (`test_sprint2_1_mariadb.py`: rechazo de `resume`/`retry`/`reconcile` con lease activo, expiración + fencing de trabajador obsoleto, cancelación en `pending` preservada al reclamar, reconciliación de runs huérfanos `completed`/`running`/sin run, rechazo ZIP con destinos duplicados y reparación legacy de `SourceImage`).

## 4. Evidencias y migraciones generadas

- [validation_summary.json](file:///c:/LLM/projects/manhwa-studio-io/docs/evidence/sprint-02-1/validation_summary.json)
- [0003_upgrade.sql](file:///c:/LLM/projects/manhwa-studio-io/docs/evidence/sprint-02-1/migrations/0003_upgrade.sql)
- [0003_downgrade.sql](file:///c:/LLM/projects/manhwa-studio-io/docs/evidence/sprint-02-1/migrations/0003_downgrade.sql)
- [0003_worker_ownership_leases.py](file:///c:/LLM/projects/manhwa-studio-io/migrations/versions/0003_worker_ownership_leases.py)

## 5. Archivos creados y modificados

### Creados

- `migrations/versions/0003_worker_ownership_leases.py`
- `tests/unit/test_sprint2_1_hardening.py`
- `tests/integration/test_sprint2_1_mariadb.py`
- `docs/SPRINT_02_1_REPORT.md`
- `docs/evidence/sprint-02-1/validation_summary.json`
- `docs/evidence/sprint-02-1/migrations/0003_upgrade.sql`
- `docs/evidence/sprint-02-1/migrations/0003_downgrade.sql`

### Modificados

- `src/manhwa_ocr/domain/models/batch.py`
- `src/manhwa_ocr/domain/ports/batch.py`
- `src/manhwa_ocr/domain/ports/persistence.py`
- `src/manhwa_ocr/infrastructure/database/orm.py`
- `src/manhwa_ocr/infrastructure/database/repositories.py`
- `src/manhwa_ocr/infrastructure/database/batch_repositories.py`
- `src/manhwa_ocr/application/use_cases/batch_processing.py`
- `src/manhwa_ocr/application/use_cases/import_chapter.py`
- `src/manhwa_ocr/infrastructure/imaging/zip_extractor.py`
- `src/manhwa_ocr/interfaces/cli/main.py`
- `tests/integration/test_sprint2_mariadb.py`
- `AGENTS.md`, `ARCHITECTURE.md`, `README.md`, `docs/ADR-005-BATCH-PROCESSING.md`

## 6. Pendientes y recomendaciones antes de Sprint 03

1. **Autorización de migraciones en desarrollo**: `manhwa_studio` permanece en `0001_initial_schema`. Requiere autorización explícita para ejecutar `alembic upgrade head` (`0002` + `0003`) antes de iniciar el backend API local del Sprint 03.
2. **Cancelación durante inferencia OCR**: sigue siendo cooperativa entre páginas; en el Sprint 03 conviene exponer el estado `cancel_requested=true` claramente en la UI mientras concluye la página actual.
3. **Commit pendiente**: ningún commit ni push realizado; pendiente revisión y autorización del propietario.

## 7. Estado de servicios

- **ComfyUI**: `127.0.0.1:8188` (PID `39832`) intacto.
- **MariaDB**: `127.0.0.1:3306` (PID `36496`), aislado en localhost.
  - `manhwa_studio`: `0001_initial_schema` (`10` tablas).
  - `manhwa_studio_test`: `0003_worker_ownership_leases` (`13` tablas).
