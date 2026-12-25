# ADR-001 — Selección y configuración del motor OCR local (Sprint 0)

- **Estado**: Aceptado
- **Fecha**: 2026-12-25
- **Contexto**: `manhwa-studio-io` necesita un motor OCR independiente, ejecutable 100 % en local sobre CPU en Windows 11 x64, sin tocar `C:\LLM\ComfyUI_windows_portable` ni instalar paquetes globales, con soporte para `korean`, `japan`, `en` y `es`.

## Decisión

1. **Runtime aislado con Python 3.12.14 (`uv` + `.venv`)**
   - El Python global detectado era `3.14.6`, sin wheels oficiales de PaddlePaddle 3.x para Windows CPU.
   - Se usó `uv` para instalar un binario aislado de CPython `3.12.14` y crear `.venv` dentro del repositorio, preservando Python global y ComfyUI (`3.13.14`).

2. **PaddlePaddle CPU `3.4.0` + PaddleOCR `3.8.0` / PaddleX `3.8.0`**
   - Instalado desde el índice oficial de CPU (`https://www.paddlepaddle.org.cn/packages/stable/cpu/`), con `paddle.is_compiled_with_cuda() == False`.
   - `opencv-contrib-python==4.10.0.84` se incluyó automáticamente como dependencia transitiva de `paddlex`, evitando instalar `opencv-python` en paralelo (evita colisiones de `cv2`).

3. **Fijación explícita de `ocr_version="PP-OCRv5"`**
   - Durante la inspección de `paddleocr._pipelines.ocr.PaddleOCR._get_ocr_model_names` se comprobó que `paddleocr 3.8.0` selecciona `PP-OCRv6` por defecto para `es`, `en` y `japan`, y `PP-OCRv5` para `korean`.
   - Se decidió fijar `ocr_version="PP-OCRv5"` para cumplir exactamente la especificación del Sprint 0 y mantener consistencia de familia de modelos en los 4 idiomas:
     - Detección compartida: `PP-OCRv5_server_det`
     - `es`: `latin_PP-OCRv5_mobile_rec`
     - `en`: `en_PP-OCRv5_mobile_rec`
     - `korean`: `korean_PP-OCRv5_mobile_rec`
     - `japan`: `PP-OCRv5_server_rec`

4. **Desactivación por defecto de oneDNN/MKLDNN en Windows CPU**
   - En ejecución real, `paddlepaddle 3.4.0` con oneDNN `v3.6.2` falló durante la detección con:
     `NotImplementedError: (Unimplemented) ConvertPirAttribute2RuntimeAttribute not support [pir::ArrayAttribute<pir::DoubleAttribute>]` (`onednn_instruction.cc:118`).
   - Se activó `disable_mkldnn=True` por defecto en `PaddleOcrEngine` (`FLAGS_use_mkldnn=0`, `PADDLE_PDX_ENABLE_MKLDNN_BYDEFAULT=0`, `enable_mkldnn=False`), eliminando el error sin degradar a PaddlePaddle 2.x.

5. **Desactivación de clasificadores auxiliares innecesarios**
   - `use_doc_orientation_classify=False`, `use_doc_unwarping=False` y `use_textline_orientation=False` evitan descargas extra de modelos y reducen latencia CPU en Sprint 0.

6. **Segmentación vertical con solapamiento para tiras largas de manhwa**
   - Tiras verticales como `690x2800` se degradan cuando `limit_side_len` reduce demasiado el ancho efectivo.
   - `PaddleOcrEngine` divide automáticamente imágenes con `height > 1400` en bandas con solapamiento de `180 px`, aplica `offset_y` para devolver coordenadas en la imagen original y deduplica detecciones solapadas mediante IoU (`>= 0.5`), conservando la de mayor confianza.

## Consecuencias

- **Positivas**: Inferencia 100 % local y reproducible (`--offline`), `CER=0.0000` en los 5 fixtures con texto probados, caché total compacto (~194.3 MB) y dominio desacoplado de PaddleOCR.
- **Limitaciones / trade-offs**: Sin oneDNN la inferencia CPU ronda 4–11 s en imágenes `960x420` y ~22 s en tiras `690x2800` (con `PP-OCRv5_server_det`). Además, `PP-OCRv5_server_det` puede producir falsos positivos débiles sobre figuras geométricas (elipse en `sample_empty.png` → `"C"`, conf `0.3662`), mitigados mediante `requires_review: true`.
- **Revisión futura**: En sprints posteriores se podrá evaluar aceleración GPU aislada o `PP-OCRv6` y modelos `mobile_det` comparándolos contra esta misma línea base.
