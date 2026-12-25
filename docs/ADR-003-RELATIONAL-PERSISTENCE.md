# ADR-003 — Persistencia relacional híbrida en MariaDB 10.4

- **Estado**: Aceptado (ejecución de aprovisionamiento y migraciones en vivo: **BLOCKED** hasta autorización explícita y aislamiento de firewall)
- **Fecha**: 2026-12-25
- **Contexto**: Se requiere persistencia relacional del catálogo (proyectos, capítulos, imágenes), historial de ejecuciones, detecciones, asociaciones y metadatos de artefactos sobre la instancia local existente de MariaDB `10.4.32` (XAMPP), manteniendo los motores OCR y de segmentación 100 % desacoplados de la base de datos.

## Decisión

1. **Arquitectura híbrida (MariaDB + sistema de archivos)**
   - MariaDB almacena únicamente metadatos relacionales, textos UTF-8 (`utf8mb4_unicode_ci`), coordenadas, métricas y hashes SHA-256.
   - El sistema de archivos almacena imágenes originales, recortes de viñetas, imágenes anotadas y JSON `1.0.0`. No se almacenan BLOB multimedia.

2. **Compatibilidad explícita con MariaDB `10.4.32`**
   - Motor `InnoDB`, charset `utf8mb4`, collation `utf8mb4_unicode_ci`.
   - UUIDs almacenados como `CHAR(36)` (sin tipos nativos `UUID` introducidos en MariaDB 10.7+).
   - Cargas JSON almacenadas como `LONGTEXT` (MariaDB 10.4 implementa `JSON` como alias de `LONGTEXT`).
   - Fechas UTC almacenadas como `DATETIME` naive normalizadas a UTC en los mappers explícitos.
   - **Advertencia**: MariaDB `10.4` está fuera de mantenimiento (EOL) y se usa exclusivamente para desarrollo local aislado.

3. **Integridad anti-asociaciones cruzadas entre ejecuciones**
   - `panels`, `text_regions` y `dialogue_candidates` definen `UNIQUE (run_id, id)` además de su PK UUID y `UNIQUE (run_id, local_id)`.
   - `text_associations` y `dialogue_candidates` utilizan claves foráneas compuestas `(run_id, panel_id)`, `(run_id, text_region_id)` y `(run_id, dialogue_candidate_id)`. Así es imposible a nivel de motor InnoDB vincular entidades pertenecientes a ejecuciones distintas.

4. **Hexagonal y transacciones atómicas**
   - `domain/models/persistence.py` y `domain/ports/persistence.py` no importan SQLAlchemy, PyMySQL ni Alembic.
   - Los repositorios SQLAlchemy no hacen `commit()` individuales; la atomicidad pertenece a `SqlAlchemyUnitOfWork`, con `pool_pre_ping=True`, timeout de conexión, rollback automático ante excepciones y cierre determinista de sesión.

5. **Seguridad, migraciones destructivas y aislamiento de pruebas**
   - Credenciales separadas para ejecución (`manhwa_app`), migraciones (`manhwa_migrator`) y pruebas (`manhwa_test_app`, `manhwa_test_migrator`), sin usar `root` desde casos de uso ni pruebas.
   - `TestDatabaseSettings` rechaza cualquier `TEST_DB_NAME` distinto de `manhwa_studio_test`.
   - La protección fail-closed `assert_destructive_migration_allowed(SELECT DATABASE())` se ejecuta **antes de cualquier DDL destructivo** directamente al inicio de `downgrade()` en `0001_initial_schema.py` y se incluye en `migrations/script.py.mako` para toda migración futura. No se confía en `on_version_apply` porque en Alembic `1.20.1` dicho callback se ejecuta después del paso de migración.
   - Auditoría read-only detectó `bind_address=NULL` (`::`, puerto `3306`) y reglas de firewall Inbound `Allow` en perfil `Public` para `mysqld`.

## Alternativas descartadas

- **Acoplar `ExtractTextUseCase`/`SegmentPanelsUseCase` a SQLAlchemy**: rompería el uso offline/CLI sin DB y dificultaría la integración futura en ComfyUI.
- **Usar SQLite en pruebas de integración y declararlo equivalente a MariaDB**: ocultaría diferencias de FK compuestas, collations `utf8mb4_unicode_ci` y tipos `CHAR(36)`/`LONGTEXT`.
