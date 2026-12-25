# SPRINT_00_REPORT — Foundation & Local OCR Engine

- **Estado global**: **PASS**
- **Fecha**: 2026-12-25
- **Repositorio**: `c:\LLM\projects\manhwa-studio-io`
- **Commits / push realizados**: Ninguno (según restricción obligatoria).

## 1. Resumen por Gate

| Gate | Estado | Evidencia principal |
|---|---|---|
| Gate A — Auditoría del entorno | PASS | Windows 11 build `26300`, CPU Intel Core Ultra 9 275HX (24 núcleos), RAM `31.38 GB`, GPU RTX 5070 Ti Laptop (`621.47`, `12227 MiB`), disco `C:` libre `153.6 GB`, Git `2.56.1.windows.2`, Python global `3.14.6` (no compatible con PaddlePaddle 3.x), ComfyUI `0.37.0` intacto en `127.0.0.1:8188` (PID `39832`). |
| Gate B — Inicialización del proyecto | PASS | Entorno `.venv` con Python `3.12.14` (aislado vía `uv`), `paddlepaddle==3.4.0` (CPU, `cuda: False`), `paddleocr==3.8.0`, `paddlex==3.8.0`, `opencv-contrib-python==4.10.0.84`, `numpy==2.3.5`, `pillow==12.1.0`, `pydantic==2.14.4`, `pytest==9.2.0`, `ruff==0.17.8`. `requirements.lock` generado (77 paquetes fijados). Solo se descargaron los 5 modelos PP-OCRv5 necesarios (`194.29 MB`). |
| Gate C — Implementación | PASS | Arquitectura hexagonal ligera (`domain/`, `application/`, `infrastructure/`, `interfaces/`). Puertos explícitos con `Protocol` (`OcrEngine`, `ImageReader`, `ImagePreprocessor`, `ReadingOrderResolver`, `OcrResultRepository`, `ImageAnnotator`) y `ExtractTextUseCase`. CLI `python -m manhwa_ocr extract ...` con `--help`, `--offline`, `--max-side` y códigos de salida coherentes. |
| Gate D — Pruebas | PASS | `pytest tests/unit -v`: **22 passed in 0.58s**. `pytest tests/integration -m integration -v` (ejecución real **offline**): **6 passed in 47.73s**. Línea base CER y tiempos medidos con `scripts/measure_baseline.py`. |
| Gate E — Validación final | PASS | `ruff check src tests scripts`: **All checks passed!**. CLI ejecutado offline sobre `workspace/input/sample.webp` generando `sample.ocr.json` y `sample.annotated.png`. Imágenes anotadas inspeccionadas visualmente. ComfyUI verificado intacto (`0.37.0`, PID `39832`, escuchando en `127.0.0.1:8188`). |

## 2. Entorno y modelos verificados

### Stack fijado en `.venv`

- Python: `3.12.14`
- `paddlepaddle`: `3.4.0` (CPU, índice oficial `https://www.paddlepaddle.org.cn/packages/stable/cpu/`)
- `paddleocr`: `3.8.0`
- `paddlex`: `3.8.0`
- `opencv-contrib-python`: `4.10.0.84` (instalado por `paddlex`, sin duplicar `opencv-python`)
- `numpy`: `2.3.5`
- `pillow`: `12.1.0`
- `pydantic`: `2.14.4`
- `pytest`: `9.2.0`
- `ruff`: `0.17.8`

### Modelos PP-OCRv5 cacheados localmente

Ubicación: `C:\Users\YAMI\.paddlex\official_models\`

| Modelo | Rol | Tamaño (MB) |
|---|---|---:|
| `PP-OCRv5_server_det` | Detección compartida | 84.27 |
| `PP-OCRv5_server_rec` | Reconocimiento `japan` | 81.29 |
| `korean_PP-OCRv5_mobile_rec` | Reconocimiento `korean` | 13.25 |
| `latin_PP-OCRv5_mobile_rec` | Reconocimiento `es` | 7.84 |
| `en_PP-OCRv5_mobile_rec` | Reconocimiento `en` | 7.64 |

Total: **194.29 MB**. No se descargaron clasificadores de orientación ni de unwarping.

## 3. Línea base real (CPU, `PP-OCRv5`, fixtures sintéticos)

Fuente: `workspace/output/baseline/baseline_metrics.json` (generada con `scripts/measure_baseline.py`).

| Fixture | Idioma | Resolución | Regiones | Conf. media | CER | Tiempo proc. (ms) | Observación |
|---|---|---|---:|---:|---:|---:|---|
| `sample_es.png` | `es` | `960x420` | 2 | 0.9950 | `0.0000` | 8896 | Exacto (incluye `¿`, acentos y `ñ`). |
| `sample_en.png` | `en` | `960x420` | 2 | 0.9854 | `0.0000` | 11564 | Exacto. |
| `sample_korean.webp` | `korean` | `960x420` | 2 | 0.9977 | `0.0000` | 6579 | Exacto en WebP y Hangul UTF-8. |
| `sample_japan.png` | `japan` | `960x420` | 2 | 0.9994 | `0.0000` | 8160 | Exacto (hiragana, kanji y puntuación CJK `、`). |
| `sample_tall_manhwa.webp` | `korean` | `690x2800` | 3 | 0.9957 | `0.0000` | 22267 | Tiling vertical con solapamiento y deduplicación; 3/3 bocadillos exactos en orden `#1→#2→#3`. |
| `sample_empty.png` | `en` | `800x600` | 1 | 0.3662 | `1.0000`\* | 4221 | Falso positivo débil (`"C"`) sobre elipse geométrica; marcado correctamente con `requires_review: true` (rojo en imagen anotada). |

\* En imágenes vacías la fórmula `CER` asigna `1.0000` si existe cualquier carácter detectado con referencia vacía. El criterio funcional relevante cumplido es **0 regiones de alta confianza** (`requires_review: false`).

## 4. Validación CLI extremo a extremo (`--offline`)

Comando ejecutado:

```powershell
.\.venv\Scripts\python.exe -m manhwa_ocr extract `
  --input "workspace/input/sample.webp" `
  --lang korean `
  --output "workspace/output" `
  --min-confidence 0.80 `
  --device cpu `
  --offline
```

Resultado verificado:
- `workspace/output/sample.ocr.json` (`1325 bytes`, UTF-8, `schema_version: "1.0.0"`, `regions_detected: 2`, `requires_review: 0`, `type: "unclassified"`, `speaker_id: null`).
- `workspace/output/sample.annotated.png` (`23867 bytes`, inspeccionada visualmente: polígonos verdes ajustados y etiquetas `#1 region_001 (1.00)` / `#2 region_002 (1.00)`).
- Tiempo reportado: `6929 ms`.

## 5. Incidencias encontradas y resoluciones

1. **Python global `3.14.6` incompatible con wheels de PaddlePaddle 3.x**: se creó `.venv` aislado con Python `3.12.14` vía `uv`, sin alterar Python global ni ComfyUI.
2. **Selección por defecto de `PP-OCRv6` en `paddleocr 3.8.0`**: para `es`, `en` y `japan`, `PaddleOCR` habría usado `PP-OCRv6`. Se fijó explícitamente `ocr_version="PP-OCRv5"` para garantizar cumplimiento con el Sprint 0.
3. **Bug oneDNN/PIR en Windows CPU (`paddlepaddle 3.4.0`)**: la primera inferencia falló con `ConvertPirAttribute2RuntimeAttribute not support [pir::ArrayAttribute<pir::DoubleAttribute>]` (`onednn_instruction.cc:118`). Se activó `disable_mkldnn=True` por defecto en `PaddleOcrEngine` (`FLAGS_use_mkldnn=0`, `PADDLE_PDX_ENABLE_MKLDNN_BYDEFAULT=0`, `enable_mkldnn=False`).
4. **Falso positivo geométrico en imagen sin texto**: `PP-OCRv5_server_det` detectó el borde de la elipse en `sample_empty.png` como `"C"` con confianza `0.3662`. Conforme a RF-013, no se descarta sino que se marca `requires_review: true` para revisión humana.
5. **Reproducibilidad de `requirements.lock` en pip**: al reinstalar desde cero conviene instalar `paddlepaddle==3.4.0` desde el índice oficial de CPU o pasar `--extra-index-url https://www.paddlepaddle.org.cn/packages/stable/cpu/`.

## 6. Limitaciones conocidas

- Los fixtures actuales son sintéticos y de alto contraste; el CER real en manhwa/manga con tipografías estilizadas, fondos complejos, texto inclinado o texto vertical japonés requerirá evaluación dedicada en sprints posteriores.
- La latencia en CPU sin oneDNN oscila entre ~4 s y ~22 s por imagen/tira usando `PP-OCRv5_server_det`.
- El orden de lectura actual (`TopToBottomLeftToRightResolver`) asume contenido horizontal; el orden derecha-a-izquierda vertical para manga japonés queda para un adaptador futuro.
- No hay clasificación semántica de regiones (`dialogue`, `narration`, `sfx`, `watermark`): todas salen como `unclassified`.

## 7. Verificación de integridad de ComfyUI

- Ruta: `C:\LLM\ComfyUI_windows_portable`
- Versión (`comfyui_version.py`): `0.37.0`
- Estado: escuchando en `127.0.0.1:8188`, PID `39832` (mismo proceso que al inicio de la auditoría).
- Sin archivos, dependencias ni Python embebido modificados.
