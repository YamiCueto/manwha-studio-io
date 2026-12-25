# SPRINT_00_1_REPORT — Higiene Git, modo offline estricto y evidencias

- **Estado global**: **PASS**
- **Fecha**: 2026-12-25
- **Repositorio**: `c:\LLM\projects\manhwa-studio-io`
- **Commits / push realizados**: Ninguno (según restricción obligatoria).
- **Licencia aplicada**: Ninguna (solo propuesta para autorización).

## 1. Corrección y auditoría de `.gitignore`

### Hallazgo corregido

La regla `models/` en la línea 16 de `.gitignore` coincidía recursivamente y excluía accidentalmente el paquete de dominio `src/manhwa_ocr/domain/models/`:

- Antes:
  - `src/manhwa_ocr/domain/models/errors.py` → `.gitignore:16:models/`
  - `src/manhwa_ocr/domain/models/ocr.py` → `.gitignore:16:models/`
  - `src/manhwa_ocr/domain/models/__init__.py` → `.gitignore:16:models/`
- Cambio aplicado: `models/` → `/models/`.
- Después (`git check-ignore -v` + `git status -uall --short`):
  - `?? src/manhwa_ocr/domain/models/__init__.py` (`TRACKABLE`)
  - `?? src/manhwa_ocr/domain/models/errors.py` (`TRACKABLE`)
  - `?? src/manhwa_ocr/domain/models/ocr.py` (`TRACKABLE`)

### Auditoría de las reglas restantes de `.gitignore`

Se comprobó cada archivo bajo `src/`, `tests/`, `scripts/` y `docs/` (excluyendo `__pycache__`): **`Total accidentally ignored source/test/script/doc files: 0`**.

| Regla | Tipo | Riesgo actual | Riesgo futuro / recomendación |
|---|---|---|---|
| `.venv/` | Directorio sin anclar | Ninguno | Seguro; opcional anclar como `/.venv/` en futura limpieza. |
| `__pycache__/`, `*.py[cod]`, `*$py.class` | Recursiva | Ninguno | Correcto para artefactos Python. |
| `*.egg-info/` | Recursiva | Ninguno | Correcto para metadatos de empaquetado. |
| `dist/`, `build/` | Sin anclar | Ninguno hoy | Si en sprints futuros se crea un paquete llamado `build/` o `dist/` bajo `src/`, quedaría ignorado. Recomendado anclar como `/dist/` y `/build/` cuando se decida tocar estilo de `.gitignore`. |
| `.pytest_cache/`, `.ruff_cache/`, `.coverage`, `htmlcov/` | Herramientas | Ninguno | `htmlcov/` puede anclarse como `/htmlcov/` si se desea máxima precisión. |
| `workspace/input/*`, `!workspace/input/.gitkeep`, `workspace/output/*`, `!workspace/output/.gitkeep` | Ya ancladas (contienen `/`) | Ninguno | Correcto. |
| `/models/` | Anclada a raíz | Ninguno (corregido) | Solo excluye `./models/` en la raíz. |
| `.paddlex/`, `.paddleocr/` | Sin anclar | Ninguno | Seguro; opcional anclar a raíz (`/.paddlex/`, `/.paddleocr/`). |
| `*.log`, `.DS_Store`, `Thumbs.db` | Recursiva | Ninguno | Correcto. |

No se realizaron modificaciones adicionales sobre `.gitignore` fuera de `models/` → `/models/` para mantener el cambio mínimo y auditado.

## 2. Fallo controlado en modo `--offline`

En el Sprint 0, `--offline` configuraba `PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True`, lo cual omite la comprobación de conectividad, pero no impedía que PaddleX intentara descargar un modelo si faltaba en caché.

### Cambios en `src/manhwa_ocr/infrastructure/ocr/paddle_engine.py`

1. Mapa explícito de modelos requeridos para `PP-OCRv5` (`_PP_OCRV5_MODELS`):
   - `es`: `PP-OCRv5_server_det`, `latin_PP-OCRv5_mobile_rec`
   - `en`: `PP-OCRv5_server_det`, `en_PP-OCRv5_mobile_rec`
   - `korean`: `PP-OCRv5_server_det`, `korean_PP-OCRv5_mobile_rec`
   - `japan`: `PP-OCRv5_server_det`, `PP-OCRv5_server_rec`
2. Helpers exportados: `resolve_model_cache_dir`, `resolve_expected_model_names` y `find_missing_local_models` (verifica existencia de `inference.json`, `inference.pdiparams` e `inference.yml`).
3. En `_get_pipeline(...)` con `offline=True`:
   - Resuelve `PADDLE_PDX_CACHE_HOME` (o `~/.paddlex` por defecto).
   - Comprueba la integridad de los modelos locales **antes de importar `paddleocr`**.
   - Si falta algún modelo, o está incompleto, o la versión `ocr_version` no tiene mapa verificable, lanza `OcrInferenceError` indicando explícitamente que **no se intentó ninguna descarga remota** (la CLI sale con código `4` y no escribe archivos parciales).
   - Si ambos modelos existen, pasa explícitamente `text_detection_model_dir` y `text_recognition_model_dir` apuntando a disco local junto con `PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True`.

### Evidencia directa de fallo controlado por CLI

Con `PADDLE_PDX_CACHE_HOME` apuntando a un directorio temporal vacío:

```text
Error (ocr): Offline mode failed: missing local model(s) [PP-OCRv5_server_det, korean_PP-OCRv5_mobile_rec] under 'C:\Users\YAMI\AppData\Local\Temp\manhwa_empty_cache_check\official_models'. No remote download was attempted.
EXIT_CODE=4
```

## 3. Pruebas añadidas para comportamiento offline

Archivo nuevo: `tests/unit/test_offline_mode.py` (5 pruebas):

1. `test_offline_fails_before_importing_paddleocr_when_models_are_missing`: bloquea `__import__("paddleocr")` y confirma que falla con `OcrInferenceError` antes de intentar importarlo.
2. `test_offline_detects_incomplete_local_model_directory`: detecta archivos faltantes (`inference.pdiparams`, `inference.yml`).
3. `test_offline_rejects_unmapped_ocr_version`: rechaza versiones sin mapa local verificable (`PP-OCRv4`).
4. `test_resolve_model_cache_dir_honors_env_var`: verifica respeto a `PADDLE_PDX_CACHE_HOME`.
5. `test_cli_offline_exits_with_code_4_when_cache_is_empty`: verifica código `4`, mensaje comprensible y ausencia de artefactos parciales en salida.

## 4. Evidencias de ejecución verificadas

### Suite de pruebas y Ruff

- Unitarias (`pytest tests/unit -v`): **27 passed in 0.36s** (22 originales + 5 nuevas offline).
- Análisis estático (`ruff check src tests scripts`): **All checks passed!**.
- Integración offline estricta (`pytest tests/integration -m integration -v`): **6 passed in 48.24s** (`sample_es.png`, `sample_en.png`, `sample_korean.webp`, `sample_japan.png`, `sample_tall_manhwa.webp`, `sample_empty.png`).

### ComfyUI intacto

- Ruta: `C:\LLM\ComfyUI_windows_portable`
- Versión (`comfyui_version.py`): `0.37.0`
- Python embebido: `Python 3.13.14`
- Proceso activo: `127.0.0.1:8188`, `Listen`, PID `39832` (sin cambios desde Sprint 0).

## 5. Evidencias conservadas del Sprint 0

Copiadas desde `workspace/output/` (excluida de Git) hacia `docs/evidence/sprint-00/` (rastreable en Git):

| Archivo | Bytes | SHA-256 (prefijo) |
|---|---:|---|
| `docs/evidence/sprint-00/baseline/baseline_metrics.json` | 3820 | `3C92D0049F06` |
| `docs/evidence/sprint-00/baseline/sample_empty.annotated.png` | 7562 | `57BCA88A5CC6` |
| `docs/evidence/sprint-00/baseline/sample_empty.ocr.json` | 802 | `87B741E5E343` |
| `docs/evidence/sprint-00/baseline/sample_en.annotated.png` | 17804 | `837350A68B87` |
| `docs/evidence/sprint-00/baseline/sample_en.ocr.json` | 1309 | `72B084F0EA4B` |
| `docs/evidence/sprint-00/baseline/sample_es.annotated.png` | 18617 | `1B656F6841A9` |
| `docs/evidence/sprint-00/baseline/sample_es.ocr.json` | 1327 | `72A5F738BEB8` |
| `docs/evidence/sprint-00/baseline/sample_japan.annotated.png` | 18536 | `E857E31ADC3D` |
| `docs/evidence/sprint-00/baseline/sample_japan.ocr.json` | 1300 | `784954E08836` |
| `docs/evidence/sprint-00/baseline/sample_korean.annotated.png` | 23867 | `2817310F6F8A` |
| `docs/evidence/sprint-00/baseline/sample_korean.ocr.json` | 1332 | `01FB04C9BFD9` |
| `docs/evidence/sprint-00/baseline/sample_tall_manhwa.annotated.png` | 56133 | `59B19A17E501` |
| `docs/evidence/sprint-00/baseline/sample_tall_manhwa.ocr.json` | 1816 | `891A037A68F6` |
| `docs/evidence/sprint-00/cli/sample.annotated.png` | 23867 | `2817310F6F8A` |
| `docs/evidence/sprint-00/cli/sample.ocr.json` | 1325 | `12D3020F224C` |

## 6. Propuesta de licencia de código abierto (NO aplicada)

### Recomendación principal: **Apache License 2.0 (`Apache-2.0`)**

Motivos:

1. **Alineación con el ecosistema**: `PaddlePaddle` y `PaddleOCR` (dependencias centrales del proyecto) se distribuyen bajo `Apache-2.0`.
2. **Concesión explícita de patentes**: a diferencia de MIT, `Apache-2.0` protege tanto al proyecto como a sus contribuyentes/usuarios comunitarios en temas de patentes, relevante para pipelines de IA y visión por computador.
3. **Permisiva y apta para investigación y comunidad**: permite uso educativo, investigación, modificación y redistribución (incluyendo futura integración con nodos ComfyUI) manteniendo atribución y aviso de cambios.
4. **Compatibilidad con `NOTICE`**: permite documentar claramente que el proyecto no incluye obras protegidas ni pesos de modelos redistribuidos.

### Alternativas consideradas

| Licencia | Ventaja | Desventaja para este proyecto |
|---|---|---|
| **MIT** | Mínima y universalmente conocida. | No incluye concesión explícita de patentes ni aviso de modificaciones. |
| **GPL-3.0** | Garantiza copyleft fuerte. | Dificulta la adopción modular e integración con plugins/entornos mixtos (p. ej., ComfyUI usa GPL-3.0, pero librerías OCR permisivas suelen preferir `Apache-2.0` para máxima reutilización). |

**Acción pendiente**: no se creó `LICENSE` ni se añadió campo `license` a `pyproject.toml` hasta recibir autorización explícita sobre qué licencia aplicar y el titular del copyright.
