# SPRINT_01_1_REPORT — Stabilization & Relational Persistence

- **Estado global**: **PARTIAL** (todo el software, pruebas offline, benchmark independiente, esquema ORM y migración compilada offline están en **PASS**; los pasos de **aprovisionamiento, migraciones en vivo y pruebas reales sobre MariaDB** están **`BLOCKED`** por falta de autorización explícita y porque la instancia local escucha en `::` con reglas de firewall Inbound `Allow` en perfil `Public`).
- **Fecha**: 2026-12-25
- **Repositorio**: `https://github.com/YamiCueto/manwha-studio-io`
- **Workspace**: `C:\LLM\projects\manhwa-studio-io`
- **Rama / último commit**: `main` @ `04aa31d` (sin commits, tags ni push realizados).
- **Licencia aplicada**: Ninguna.
- **Sprint 2 iniciado**: No.

## 1. Estado por Gate

| Gate | Estado | Evidencia / motivo |
|---|---|---|
| Gate 0 — Preflight | PASS | `main` @ `04aa31d`, Python `3.12.14`, `pip check` limpio, ComfyUI `0.37.0` intacto (PID `39832`). `37` unitarias (`0.47s`), `13` integración offline (`58.56s`) y Ruff en verde. |
| Gate A — Correcciones de auditoría | PASS | A.1 UUID `run_id` + staging atómico en `extract` y `segment`; A.2 benchmark corregido por `region_id`; A.3 16 fixtures independientes evaluados con detector congelado + OCR offline real; A.4 `opencv-contrib-python`, `numpy` y `psutil` declarados en `pyproject.toml`; A.5 `peak_python_tracked_mb` (`tracemalloc`) separado de `peak_rss_mb` muestreado (`psutil`). |
| Gate B — Auditoría MariaDB (solo lectura) | PASS (con alerta de aislamiento) | Detectado MariaDB `10.4.32` (EOL), `bind_address=NULL` (`::` puerto `3306`), `have_ssl=DISABLED` y 2 reglas de firewall Inbound `Allow` en perfil `Public` para `mysqld`. Cero escrituras y cero credenciales expuestas. |
| Gate C — Aprovisionamiento MariaDB | **BLOCKED** | Scripts SQL idempotentes preparados en `scripts/sql/` (`provision_databases.sql`, `provision_users.template.sql` sin contraseñas reales). **No ejecutados**: requiere autorización explícita y decisión sobre aislamiento de red. |
| Gate D — Dependencias y configuración | PASS | Instalados `SQLAlchemy==2.1.10`, `alembic==1.20.1`, `PyMySQL==1.2.4`, `pydantic-settings==2.16.4` en `.venv`. `requirements.lock` actualizado (`84` paquetes), `pip check` limpio. Configuración tipada con secretos redactados y guarda estricta `manhwa_studio_test`. `.env.example` creado; `.env` y `.env.test` ignorados. |
| Gate E — Modelo relacional | PASS | 9 tablas (`projects`, `chapters`, `source_images`, `processing_runs`, `panels`, `text_regions`, `dialogue_candidates`, `text_associations`, `artifacts`) compatibles con MariaDB `10.4` (`CHAR(36)`, `LONGTEXT`, `DATETIME`, `InnoDB`, `utf8mb4_unicode_ci`) y FKs compuestas anti-cruce de ejecuciones. |
| Gate F — Arquitectura hexagonal | PASS | Modelos y puertos `Protocol` puros en `domain/` (`ProjectRepository`, `ChapterRepository`, `SourceImageRepository`, `ProcessingRunRepository`, `ArtifactRepository`, `UnitOfWork`), ORM y mappers explícitos separados, `SqlAlchemyUnitOfWork` sin commits individuales en repositorios. |
| Gate G — Migraciones Alembic | **BLOCKED** (compilación offline PASS) | `migrations/env.py` y `0001_initial_schema.py` creados y validados offline (`upgrade_head.sql`: `211` líneas, `downgrade_base.sql`: `22` líneas). **Validación en vivo `upgrade -> downgrade -> upgrade` sobre `manhwa_studio_test`: BLOCKED** hasta aprovisionamiento autorizado. |
| Gate H — Persistencia híbrida | PASS (flujo software) | `CatalogService` y `HybridRunPersister` con estados `pending`, `running`, `completed`, `failed`, SHA-256 de archivos y rutas relativas sin BLOBs multimedia. Staging limpio ante errores sin borrar ejecuciones previas. |
| Gate I — Integración CLI | PASS | Añadidos `--persist-db`, `--project-id`, `--chapter-id` a `extract` y `segment`, más subcomandos `project`, `chapter`, `image`, `runs`. Sin `--persist-db` no importa `sqlalchemy` ni se conecta a MariaDB. |
| Gate J — Pruebas | **PARTIAL** | **45 unitarias PASS (`0.91s`)**, **13 integración offline PASS (`57.10s`)**, Ruff PASS. **`1` prueba real MariaDB (`@pytest.mark.mariadb`): SKIPPED / BLOCKED** por falta de `manhwa_studio_test` y `.env.test`. |
| Gate K — Documentación y evidencias | PASS | Actualizados `README.md`, `ARCHITECTURE.md`, `AGENTS.md`, `pyproject.toml`, `requirements.lock`. Creados `ADR-003`, `ADR-004`, `SPRINT_01_1_REPORT.md`, `.env.example`, `migrations/`, `scripts/sql/`, `docs/evidence/sprint-01-1/`. |

## 2. Hallazgos críticos de la auditoría MariaDB (solo lectura)

- **Servidor**: `10.4.32-MariaDB` (XAMPP, **fuera de mantenimiento / EOL** — uso exclusivo para desarrollo local aislado).
- **Configuración de red**: `bind_address=NULL` (escucha en `::` puerto `3306`), `skip_networking=0`, `have_ssl=DISABLED`.
- **Charset/Collation de servidor**: `utf8mb4` / `utf8mb4_general_ci` (las bases `manhwa_studio` y `manhwa_studio_test` se crearán con `utf8mb4_unicode_ci`).
- **Firewall de Windows**: detectadas **2 reglas Inbound `Allow` en perfil `Public` para `mysqld`** — el aislamiento de red **NO está garantizado**.
- **Bases preexistentes (intactas, no tocadas)**: `cfa_migration_test`, `cfa_tickets`, `cfa_tickets_test`, `u687381347_juridicos`, `phpmyadmin`, `test`, más esquemas de sistema.
- **Usuarios preexistentes (intactos, sin exponer hashes ni contraseñas)**: `root` en `127.0.0.1`/`::1`/`localhost`, `cfa_app_user` en `%`/`localhost`, `u687381347_root` en `127.0.0.1`/`localhost`, `pma` en `localhost`.

## 3. Comparación con Sprint 01 y benchmark independiente (16 fixtures nuevos, detector congelado)

### Línea base Sprint 01 reverificada con clave `region_id` (`docs/evidence/sprint-01-1/baseline_reverified/segmentation_metrics.json`)

- `bordered_all`: `F1=1.0000`, `IoU=1.0000` (`65/65`).
- `bordered_eval`: `F1=1.0000`, `IoU=1.0000` (`33/33`).
- `frameless`: `F1=1.0000`, `IoU=1.0000` (`4/4`).
- `ambiguous`: `P=0.6667`, `R=1.0000`, `F1=0.8000`, `IoU=0.7701`.
- `dialogues_closed_eval`: `P=0.8205`, `R=1.0000`, `F1=0.9014`, `IoU=0.9287`.
- `reading_order_accuracy`: `18/18` (`1.0000`).
- `text_association_accuracy` (por `region_id`): `69/69` (`1.0000`).

### Benchmark independiente — 16 fixtures originales (`docs/evidence/sprint-01-1/independent_benchmark/independent_metrics.json`)

Detector **congelado** (sin ajustes tras ver resultados):

| Grupo | TP | FP | FN | Precision | Recall | F1 | IoU medio |
|---|---:|---:|---:|---:|---:|---:|---:|
| Viñetas `all` | 22 | 4 | 10 | 0.8462 | 0.6875 | 0.7586 | 1.0000 |
| Viñetas `bordered` (incl. globos cruzando borde) | 20 | 2 | 4 | 0.9091 | 0.8333 | 0.8696 | 1.0000 |
| Viñetas `irregular_separator` (diagonales) | 0 | 2 | 4 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| Viñetas `overlapping_panels` (viñeta insertada) | 2 | 0 | 2 | 1.0000 | 0.5000 | 0.6667 | 1.0000 |
| Globos `all` | 22 | 6 | 0 | 0.7857 | 1.0000 | 0.8800 | 0.9489 |
| Globos `closed` | 16 | 3 | 0 | 0.8421 | 1.0000 | 0.9143 | 0.9298 |
| Globos `broken_contour` | 6 | 3 | 0 | 0.6667 | 1.0000 | 0.8000 | 1.0000 |
| Globos `no_balloons_fp` | 0 | 0 | 0 | 1.0000 | 1.0000 | 1.0000 | — |

- **Asociación geométrica (regiones GT por `region_id`)**: **`20 / 22` (`0.9091`)**.
- **Asociación E2E con OCR real offline (`PaddleOcrEngine`)**: **`20 / 22` (`0.9091`)**, con **`22 / 22` regiones GT detectadas por OCR**.

### Limitaciones reales reveladas por el benchmark independiente

1. **Separadores diagonales / irregulares** (`F1=0.0000`): la proyección H/V solo separa huecos rectilíneos alineados a ejes.
2. **Globos que cruzan separadores**: unen dos viñetas adyacentes en la proyección de filas (explica los 4 FN de `bordered` y las 2 asociaciones fallidas).
3. **Viñetas superpuestas / insertadas** (`R=0.5000`): la consolidación suprime cajas contenidas dentro de una viñeta con borde claro.
4. **Globos con contorno discontinuo**: `R=1.0000` pero menor precisión (`0.6667`) por artefactos de cierre morfológico en fondos complejos.

## 4. Pruebas, migración offline y calidad

- `pytest tests/unit -v`: **48 passed in 0.86s** (cero warnings; incluye las 3 nuevas pruebas de cierre: guarda fail-closed, `STORAGE_ROOT` entre `cwd` distintos y bloqueo de path traversal).
- `pytest tests/integration -m "integration and not mariadb" -v`: **13 passed, 4 deselected in 56.72s** (cero warnings).
- `pytest tests/integration/test_mariadb_integration.py -m mariadb -v -rs`: **4 skipped in 0.49s** (`BLOCKED: manhwa_studio_test is not provisioned (.env.test missing).`).
- `ruff check src tests scripts migrations`: **All checks passed!**.
- `pip check`: **No broken requirements found.**.
- `alembic upgrade head --sql` → `docs/evidence/sprint-01-1/migrations/upgrade_head.sql`.
- `alembic downgrade 0001_initial_schema:base --sql` → `docs/evidence/sprint-01-1/migrations/downgrade_base.sql`.
- Auditoría `.gitignore`: `0` archivos de código/pruebas/scripts/docs/migraciones excluidos accidentalmente.

## 4.1 Correcciones de cierre de auditoría (sobre `612c532`)

1. **Pruebas reales MariaDB (`tests/integration/test_mariadb_integration.py`)**:
   - Eliminada la prueba insuficiente `add + rollback` sin `flush()`.
   - Implementadas **4 pruebas reales**:
     - `test_mariadb_insert_select_update_delete_and_cross_session_commit` (INSERT + SELECT + commit + UPDATE + SELECT en sesión nueva + DELETE + verificación de ausencia + Unicode `한글 日本語 Español`).
     - `test_mariadb_rollback_after_flush_leaves_no_row` (`flush()` + verificación + `rollback()` + confirmación en sesión nueva).
     - `test_mariadb_foreign_key_and_cross_run_association_rejected` (FK de capítulo huérfano + FK compuesta rechazando asociación `text_region` de `run_b` con `panel` de `run_a`).
     - `test_mariadb_full_ocr_and_segmentation_persistence` (persistencia completa de `processing_runs`, `panels`, `text_regions`, `dialogue_candidates`, `text_associations`, `artifacts` y recuperación vía `resolve_artifact_path(storage_root, ...)`).
2. **Protección fail-closed para migraciones destructivas**:
   - Añadido `src/manhwa_ocr/infrastructure/database/migration_guard.py` (`assert_destructive_migration_allowed`), permitiendo `downgrade` exclusivamente cuando `SELECT DATABASE() == 'manhwa_studio_test'`.
   - Doble bloqueo: integrado en `migrations/env.py` (`on_version_apply` cuando `step.is_downgrade`) y en `downgrade()` de `migrations/versions/0001_initial_schema.py` cuando `not context.is_offline_mode()`.
3. **Raíz de almacenamiento estable (`STORAGE_ROOT`)**:
   - Añadido `StorageSettings` (`STORAGE_ROOT`, por defecto `./workspace`) y utilidades `to_storage_relative_path` / `resolve_artifact_path` (`src/manhwa_ocr/infrastructure/persistence/storage.py`).
   - Rechaza rutas absolutas y secuencias `..` que escapen de `STORAGE_ROOT`.
   - `HybridRunPersister` y la CLI persisten todas las rutas relativas respecto a `STORAGE_ROOT`, permitiendo recuperar artefactos desde cualquier directorio de trabajo o futura GUI.
4. **Auditoría de colisiones (solo lectura)**:
   - `information_schema.SCHEMATA` para `manhwa_studio`, `manhwa_studio_test`: **0 colisiones**.
   - `mysql.user` para `manhwa%`: **0 colisiones**.
5. **Propuesta de aislamiento localhost para MariaDB (NO ejecutada)**:
   - Archivo real del servicio Windows `mysql`: `c:\xampp\mysql\bin\my.ini` (`PathName: C:\xampp\mysql\bin\mysqld.exe --defaults-file=c:\xampp\mysql\bin\my.ini mysql`).
   - Línea 46 actual: `# bind-address="127.0.0.1"` (comentada bajo `[mysqld]` línea 28).
   - Procedimiento propuesto tras aprobación explícita del propietario:
     1. Respaldar `C:\xampp\mysql\bin\my.ini` con copia fechada (`my.ini.bak_YYYYMMDD_HHMMSS`).
     2. Descomentar `bind-address=127.0.0.1` bajo `[mysqld]`.
     3. Reiniciar el servicio `mysql` (advertencia: interrumpe brevemente otros proyectos locales que usen MariaDB y bloquea conexiones TCP desde red externa).
     4. Verificar con `Get-NetTCPConnection -LocalPort 3306` que escucha únicamente en `127.0.0.1:3306`.
   - **Nota**: No se modificó `my.ini` ni se reinició `mysql`.

## 5. ComfyUI y MariaDB

- **ComfyUI**: `C:\LLM\ComfyUI_windows_portable`, versión `0.37.0`, `127.0.0.1:8188` (`Listen`, PID `39832`) intacto.
- **MariaDB**: servicio `mysql` (`10.4.32-MariaDB`, PID `8796`) sin modificaciones ni escrituras.

## 6. Acciones requeridas para desbloquear Gates C, G y J (MariaDB)

1. Confirmar si deseas restringir las reglas de firewall de `mysqld` (o `bind-address=127.0.0.1`) antes de crear usuarios/bases de datos.
2. Autorizar la ejecución de `scripts/sql/provision_databases.sql` y `scripts/sql/provision_users.template.sql` (con contraseñas locales definidas fuera de Git en `.env` y `.env.test`).
3. Ejecutar y evidenciar en `manhwa_studio_test`:
   - `alembic upgrade head` → `alembic downgrade base` → `alembic upgrade head`.
   - `pytest tests/integration -m mariadb -v` (CRUD, Unicode `korean`/`japan`/`es`, FKs compuestas anti-cruce, rollback, desconexión y permisos mínimos de usuario).

## 7. Recomendaciones para Sprint 02

1. Cerrar primero la verificación en vivo sobre `manhwa_studio_test` para pasar Gates C/G/J a `PASS`.
2. Evaluar detector de viñetas híbrido (líneas diagonales / Hough + detección opcional basada en aprendizaje) detrás de `PanelDetector` para resolver separadores irregulares, globos cruzando bordes y viñetas insertadas.
3. Avanzar al editor/API de revisión humana sobre el contrato relacional + `runs/<run_id>/`.
