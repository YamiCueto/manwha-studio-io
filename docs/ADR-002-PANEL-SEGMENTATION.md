# ADR-002 — Segmentación clásica de viñetas, candidatos a diálogo y asociación OCR

- **Estado**: Aceptado
- **Fecha**: 2026-12-25
- **Contexto**: `manhwa-studio-io` necesita segmentar tiras verticales de manhwa en viñetas individuales, proponer candidatos provisionales a globos de diálogo y asociar regiones OCR en CPU local, reservando la GPU RTX 5070 Ti para generación audiovisual y sin añadir nuevas dependencias ni modelos neuronales.

## Decisión

1. **Visión artificial clásica en CPU (`OpenCvPanelDetector`)**
   - Se reutilizan `opencv-contrib-python==4.10.0.84` y `numpy==2.3.5` ya presentes en `.venv` (cero dependencias nuevas).
   - Se combina: estimación de polaridad de separadores (fondo blanco/claro vs negro/oscuro), proyección horizontal y vertical recursiva con tolerancia de varianza y cobertura, umbralización por diferencia de fondo + Canny, cierre morfológico + componentes conectados (`findContours`) para sub-regiones, ajuste fino de bordes (`_tighten_region`), medición de soporte de marco en los 4 lados, consolidación por IoU/contención y detección explícita de divisores internos ambiguos (`requires_review=true`).

2. **Separación estricta entre candidatos geométricos de diálogo y texto OCR**
   - `HeuristicDialogueCandidateDetector` detecta contornos cerrados mediante `RETR_CCOMP` (huecos interiores) y máscara de regiones claras, exigiendo solidez, uniformidad de fondo interior, soporte en mapa de bordes y **contorno oscuro de tinta** (`_contour_dark_outline_ratio`).
   - En la primera corrida del benchmark, sin el filtro de contorno oscuro, bloques planos decorativos sin marco generaban falsos positivos (`precision=0.6364`, `F1=0.7778`). Al exigir contorno oscuro real y descartar franjas extremas de relación de aspecto, la precisión subió a `0.9000` (`F1=0.9474`, `eval F1=0.9014`) manteniendo `recall=1.0000`.
   - Toda detección de globo es provisional (`requires_review=true`). Cuando `--ocr` está activo, las regiones OCR sin globo coincidente se emiten explícitamente como `text_without_balloon`.

3. **Contrato de segmentación `1.0.0` independiente del contrato OCR `1.0.0`**
   - Coordenadas `BoundingBox` en formato `xyxy` con límites máximos exclusivos.
   - Rutas de artefactos relativas al directorio de salida (`<stem>/`).
   - Carga lazy de `PaddleOcrEngine`: `segment` sin `--ocr` nunca importa `paddleocr` ni consulta modelos.

4. **Asociación geométrica sin duplicación de texto**
   - Cada región OCR se asigna como máximo a una viñeta (mayor razón de contención `intersección / área_texto`).
   - Si no alcanza `min_overlap_ratio=0.25`, se conserva como `unassigned` (`requires_review=true`).
   - Si compite significativamente con una segunda viñeta, se marca `ambiguous` (`candidate_panel_ids`, `requires_review=true`) sin duplicar el texto.
   - Se preservan coordenadas globales (`global_bbox`, `polygon`) y locales (`local_bbox`, `local_polygon`).

5. **Medición de memoria con `tracemalloc`**
   - Se utiliza la biblioteca estándar para reportar `peak_memory_mb` sin añadir dependencias externas como `psutil` al dominio/aplicación. (Nota: mide asignaciones Python trazadas y puede diferir del RSS nativo total de C++/OpenCV).

## Consecuencias y evolución futura

- Excelente precisión y baja latencia en CPU (12–108 ms para páginas estándar, ~613–652 ms para tiras de 10,400–11,200 px).
- Las viñetas sin marco con fondos complejos, sangrado hasta el borde, superposición artística real o globos irregulares/sin borde seguirán requiriendo evaluación sobre material real autorizado y, potencialmente, un detector neuronal opcional detrás del mismo puerto `PanelDetector` en sprints futuros.
