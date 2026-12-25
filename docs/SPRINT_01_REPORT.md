# SPRINT_01_REPORT — Panel Segmentation & Text Region Association

- **Estado global**: **PASS**
- **Fecha**: 2026-12-25
- **Repositorio**: `https://github.com/YamiCueto/manwha-studio-io`
- **Workspace**: `C:\LLM\projects\manhwa-studio-io`
- **Rama / último commit**: `main` @ `9f0add0` (sin nuevos commits, tags ni push).
- **Licencia aplicada**: Ninguna (pendiente de autorización explícita).
- **Dependencias nuevas instaladas**: **Ninguna** (`requirements.lock` y `pyproject.toml` no requirieron paquetes adicionales; `opencv-contrib-python==4.10.0.84` y `numpy==2.3.5` ya estaban fijados desde Sprint 0).

## 1. Estado por Gate

| Gate | Estado | Evidencia principal |
|---|---|---|
| Fase 0 — Preflight | PASS | Clon limpio temporal de `origin` con **72 archivos** verificados (`ocr.py`, `baseline_metrics.json`, `requirements.lock`). Python `3.12.14`. `27` unitarias (`0.36s`), `6` integración offline (`47.03s`) y `ruff check` en verde. ComfyUI `0.37.0` intacto (PID `39832`). |
| Gate A — Modelos y contratos | PASS | `BoundingBox` (`xyxy` máximo exclusivo), `Panel`, `PanelDetectionResult`, `DialogueCandidate`, `PanelTextAssociation`, `SegmentationRequest`, `SegmentationResult`, `SegmentationMetrics` y 7 puertos `Protocol` en `domain/` sin dependencias de OpenCV, NumPy, Pillow ni PaddleOCR. |
| Gate B — Segmentación de viñetas | PASS | `OpenCvPanelDetector` con polaridad de separadores blanco/negro, proyecciones H/V recursivas, ajuste de bordes, componentes conectados + morfología, consolidación y marcado de ambigüedad (`requires_review=true`). |
| Gate C — Regiones de diálogo | PASS | `HeuristicDialogueCandidateDetector` provisional (`oval_balloon`, `rectangular_balloon`, `narration_box`) + `text_without_balloon` cuando `--ocr` detecta texto sin globo. Reutiliza `PaddleOcrEngine` sin duplicar motor OCR. |
| Gate D — Asociación y orden | PASS | `DefaultPanelReadingOrderResolver` (`ltr`/`rtl` determinista) y `GeometricTextRegionAssociator` (`assigned`, `ambiguous`, `unassigned`), coordenadas globales y locales diferenciadas y sin duplicación de texto entre viñetas. |
| Gate E — Caso de uso y persistencia | PASS | `SegmentPanelsUseCase`, `PillowPanelImageExporter`, `JsonSegmentationResultRepository`, `PillowSegmentationAnnotator`. Contrato `schema_version="1.0.0"` separado de OCR `1.0.0`. Rutas relativas POSIX en manifiesto. Carga lazy: sin `--ocr` no importa `paddleocr`. |
| Gate F — Interfaz CLI | PASS | Subcomando `segment` con `--input`, `--output`, `--reading-order`, `--detect-dialogue`, `--ocr`, `--lang`, `--offline`, `--min-confidence` y validación de combinaciones inválidas. Subcomando `extract` intacto. |
| Gate G — Pruebas y benchmark | PASS | **26 fixtures sintéticos** (`dev=13`, `eval=13`, incluyendo tiras de `10400 px` y `11200 px`, dos columnas LTR/RTL, separadores blanco/negro, sin marco, ambiguos, vacíos y corruptos). **37 unitarias (`0.66s`)**, **13 integración offline (`58.94s`)**, `ruff check` en verde. |
| Gate H — Documentación y evidencias | PASS | Actualizados `README.md`, `ARCHITECTURE.md`. Creados `docs/ADR-002-PANEL-SEGMENTATION.md`, `docs/SPRINT_01_REPORT.md`, `docs/evidence/sprint-01/`, `scripts/generate_segmentation_fixtures.py`, `scripts/measure_segmentation_baseline.py`. Auditoría `.gitignore`: `0` exclusiones accidentales. |

## 2. Archivos creados y modificados

### Creados

- `src/manhwa_ocr/domain/models/segmentation.py`
- `src/manhwa_ocr/domain/ports/segmentation.py`
- `src/manhwa_ocr/application/use_cases/segment_panels.py`
- `src/manhwa_ocr/infrastructure/segmentation/__init__.py`
- `src/manhwa_ocr/infrastructure/segmentation/panel_detector.py`
- `src/manhwa_ocr/infrastructure/segmentation/dialogue_detector.py`
- `src/manhwa_ocr/infrastructure/segmentation/reading_order.py`
- `src/manhwa_ocr/infrastructure/segmentation/associator.py`
- `src/manhwa_ocr/infrastructure/segmentation/exporter.py`
- `src/manhwa_ocr/infrastructure/segmentation/annotator.py`
- `src/manhwa_ocr/infrastructure/persistence/segmentation_repository.py`
- `scripts/generate_segmentation_fixtures.py`
- `scripts/measure_segmentation_baseline.py`
- `tests/unit/test_segmentation_models.py`
- `tests/unit/test_segmentation_logic.py`
- `tests/integration/test_segmentation_integration.py`
- `tests/fixtures/segmentation/` (`manifest.json` + 26 fixtures `dev`/`eval`)
- `docs/ADR-002-PANEL-SEGMENTATION.md`
- `docs/SPRINT_01_REPORT.md`
- `docs/evidence/sprint-01/` (`benchmark/segmentation_metrics.json` y salidas CLI de 4 casos)

### Modificados

- `src/manhwa_ocr/domain/models/__init__.py`
- `src/manhwa_ocr/domain/ports/__init__.py`
- `src/manhwa_ocr/application/__init__.py`
- `src/manhwa_ocr/application/use_cases/__init__.py`
- `src/manhwa_ocr/infrastructure/persistence/__init__.py`
- `src/manhwa_ocr/interfaces/cli/main.py`
- `README.md`
- `ARCHITECTURE.md`

Nota: `src/manhwa_ocr/domain/models/ocr.py` y el contrato OCR `1.0.0` no sufrieron cambios incompatibles. `docs/evidence/sprint-00/` permanece intacto.

## 3. Métricas reales de segmentación y asociación

Fuente: `docs/evidence/sprint-01/benchmark/segmentation_metrics.json` (correspondencia uno a uno con `IoU >= 0.50`).

### Viñetas (reportadas por categoría)

| Conjunto | TP | FP | FN | Precision | Recall | F1 | IoU medio | Objetivo |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| `bordered_all` | 65 | 0 | 0 | 1.0000 | 1.0000 | **1.0000** | **1.0000** | F1 ≥ 0.90, IoU ≥ 0.85 |
| `bordered_eval` | 33 | 0 | 0 | 1.0000 | 1.0000 | **1.0000** | **1.0000** | F1 ≥ 0.90, IoU ≥ 0.85 |
| `bordered_dev` | 32 | 0 | 0 | 1.0000 | 1.0000 | **1.0000** | **1.0000** | F1 ≥ 0.90, IoU ≥ 0.85 |
| `frameless` | 4 | 0 | 0 | 1.0000 | 1.0000 | **1.0000** | **1.0000** | Informativo |
| `tall_strip` (`10400` y `11200 px`) | 25 | 0 | 0 | 1.0000 | 1.0000 | **1.0000** | **1.0000** | F1 ≥ 0.90, IoU ≥ 0.85 |
| `ambiguous` | 2 | 1 | 0 | 0.6667 | 1.0000 | 0.8000 | 0.7701 | Reportado aparte |

### Candidatos a globos cerrados

| Iteración | Conjunto | TP | FP | FN | Precision | Recall | F1 | IoU medio |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Inicial (sin filtro de tinta) | `all` | 63 | 36 | 0 | 0.6364 | 1.0000 | 0.7778 | 0.9282 |
| Inicial (sin filtro de tinta) | `eval` | 32 | 22 | 0 | 0.5926 | 1.0000 | 0.7442 | 0.9287 |
| Final (con filtro de contorno oscuro y relación de aspecto) | `all` | 63 | 7 | 0 | **0.9000** | **1.0000** | **0.9474** | **0.9282** |
| Final (con filtro de contorno oscuro y relación de aspecto) | `eval` | 32 | 7 | 0 | **0.8205** | **1.0000** | **0.9014** | **0.9287** |

### Orden de lectura, asociación y límites

- **Orden de lectura exacto**: **`18 / 18` (`1.0000`)**.
- **Exactitud de asociación de texto** (incluye texto fuera de viñetas como `unassigned`): **`69 / 69` (`1.0000`)**.
- **Coordenadas fuera de límites (`oob_violations`)**: **`0`**.
- **Modificaciones a archivos de entrada**: **`0`** (verificado por SHA-256 en pruebas).
- **Descargas en ejecución `--offline`**: **`0`**.

## 4. Evidencias de ejecución CLI y pruebas

### Pruebas automatizadas y análisis estático

- `pytest tests/unit -v`: **37 passed in 0.66s** (27 de Sprint 0/0.1 + 10 nuevas de Sprint 1).
- `pytest tests/integration -m integration -v`: **13 passed in 58.94s** (6 de Sprint 0 + 7 nuevas de Sprint 1).
- `ruff format src tests scripts` + `ruff check src tests scripts`: **All checks passed!**.
- Auditoría `.gitignore` sobre `src/`, `tests/`, `scripts/` y `docs/`: **`Total accidentally ignored files: 0`**.

### Ejecuciones CLI conservadas en `docs/evidence/sprint-01/cli/`

| Caso | Flags | Resultado |
|---|---|---|
| `eval_two_column_rtl.webp` | `--reading-order rtl --detect-dialogue --offline` | `Panels: 3 (review: 0) \| Dialogue: 3 \| Time: 161 ms \| Peak RAM: 14.24 MB` |
| `eval_dialogue_mixed.png` | `--reading-order ltr --detect-dialogue --ocr --lang es --offline` | `Panels: 2 (review: 0) \| Dialogue: 4 \| Text: 4 (assigned: 4) \| Time: 14092 ms \| Peak RAM: 145.06 MB` |
| `dev_ambiguous_divider.png` | `--detect-dialogue --offline` | `Panels: 1 (review: 1) \| Dialogue: 0 \| Time: 117 ms \| Peak RAM: 21.57 MB` |
| `eval_tall_strip_11200.webp` | `--detect-dialogue --offline` | `Panels: 13 (review: 0) \| Dialogue: 15 \| Time: 842 ms \| Peak RAM: 127.75 MB` |

Inspección visual confirmada sobre:
- `docs/evidence/sprint-01/cli/eval_two_column_rtl/eval_two_column_rtl.annotated.png` (RTL exacto `#1` arriba-derecha, `#2` arriba-izquierda, `#3` abajo; 3/3 globos ovalados sin falsos positivos).
- `docs/evidence/sprint-01/cli/eval_dialogue_mixed/eval_dialogue_mixed.annotated.png` (`Vamos ya` → `dialogue_001:oval_balloon`, `BOOM` → `dialogue_004:text_without_balloon`, `Al dia siguiente` → `dialogue_002:narration_box`, `Entendido` → `dialogue_003:rectangular_balloon`, 4/4 asignaciones exactas con `overlap_ratio=1.0`).
- `docs/evidence/sprint-01/cli/dev_ambiguous_divider/dev_ambiguous_divider.annotated.png` (viñeta marcada en ámbar `?` con `requires_review: true` y `0` globos falsos).

## 5. Limitaciones técnicas detectadas

1. **Fixtures sintéticos**: los resultados perfectos en `bordered` y `frameless` corresponden a separadores uniformes sintéticos. En manhwa/manga real con degradados continuos, escenas a sangre (bleed), arte superpuesto entre viñetas o colas de globos que cruzan separadores, se espera menor recall/precisión.
2. **Caso ambiguo en `eval`**: `eval_ambiguous_divider.png` se dividió en 2 regiones (`TP=1, FP=1, IoU=0.5416`), aunque correctamente marcada con `is_ambiguous=true` y `requires_review=true`.
3. **Falsos positivos residuales en globos**: en `eval` quedaron `7` FP (`precision=0.8205`) producidos principalmente por regiones internas con contorno oscuro en arte denso o patrones rectangulares (por eso todos los `DialogueCandidate` se emiten con `requires_review=true`).
4. **Latencia y RAM con `--ocr`**: la etapa OCR (`PP-OCRv5_server_det` CPU sin oneDNN) domina el tiempo total (~`13.88 s` de `14.09 s` en `eval_dialogue_mixed.png`). `peak_memory_mb` se mide con `tracemalloc` (asignaciones Python, no RSS nativo total de OpenCV/Paddle).
5. **Clasificación de texto y hablantes**: sigue fuera de alcance (`type="unclassified"`, `speaker_id=null`).

## 6. Dependencias y ComfyUI

- **Dependencias añadidas**: ninguna (`requirements.lock` y `pyproject.toml` no necesitaron cambios).
- **ComfyUI**: `C:\LLM\ComfyUI_windows_portable`, versión `0.37.0`, proceso activo en `127.0.0.1:8188` (PID `39832`) intacto.

## 7. Recomendaciones para Sprint 2

1. Evaluar `OpenCvPanelDetector` y `HeuristicDialogueCandidateDetector` sobre páginas reales propias/autorizadas o de dominio público con viñetas a sangre, colas que cruzan bordes y texto vertical japonés.
2. Incorporar un adaptador de revisión/edición humana (editor de diálogos/viñetas) que consuma `segmentation.json` y permita corregir `bbox`, `reading_order`, `type` (`dialogue`, `narration`, `sfx`, `watermark`) y `speaker_id`.
3. Evaluar si conviene mantener `OpenCvPanelDetector` como baseline CPU y añadir un segundo adaptador neuronal opcional detrás de `PanelDetector` únicamente si el conjunto real lo requiere.
4. Decidir la licencia del repositorio (`Apache-2.0` propuesta en Sprint 0.1) antes de abrir contribuciones externas.
