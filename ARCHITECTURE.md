# ARCHITECTURE.md — Manhwa Studio IO (Sprint 1)

## Visión general

`manhwa-ocr` mantiene una arquitectura hexagonal ligera (Ports & Adapters) con dos casos de uso desacoplados:

- `ExtractTextUseCase` (Sprint 0 — contrato OCR `1.0.0`, sin cambios incompatibles).
- `SegmentPanelsUseCase` (Sprint 1 — contrato de segmentación `1.0.0`, separado del OCR).

```mermaid
flowchart LR
    CLI["interfaces/cli (extract | segment)"] --> UC_OCR["ExtractTextUseCase"]
    CLI --> UC_SEG["SegmentPanelsUseCase"]

    UC_SEG --> IR["ImageReader"]
    UC_SEG --> PD["PanelDetector"]
    UC_SEG --> PR["PanelReadingOrderResolver"]
    UC_SEG --> DD["DialogueCandidateDetector"]
    UC_SEG --> OE["OcrEngine (opcional, lazy)"]
    UC_SEG --> TA["TextRegionAssociator"]
    UC_SEG --> PE["PanelImageExporter"]
    UC_SEG --> SR["SegmentationResultRepository"]
    UC_SEG --> SA["SegmentationAnnotator"]

    IR -.-> A_IR["PillowImageReader"]
    PD -.-> A_PD["OpenCvPanelDetector"]
    PR -.-> A_PR["DefaultPanelReadingOrderResolver"]
    DD -.-> A_DD["HeuristicDialogueCandidateDetector"]
    OE -.-> A_OE["PaddleOcrEngine (PP-OCRv5 CPU)"]
    TA -.-> A_TA["GeometricTextRegionAssociator"]
    PE -.-> A_PE["PillowPanelImageExporter"]
    SR -.-> A_SR["JsonSegmentationResultRepository"]
    SA -.-> A_SA["PillowSegmentationAnnotator"]
```

## Capas y reglas de dependencia

| Capa | Ruta | Responsabilidad | Dependencias permitidas |
|---|---|---|---|
| Dominio | `src/manhwa_ocr/domain/` | Modelos inmutables (`ocr.py`, `segmentation.py`), errores y puertos `Protocol`. | Stdlib + Pydantic |
| Aplicación | `src/manhwa_ocr/application/` | Casos de uso `ExtractTextUseCase` y `SegmentPanelsUseCase`. | Dominio |
| Infraestructura | `src/manhwa_ocr/infrastructure/` | Adaptadores `ocr/`, `imaging/`, `segmentation/` y `persistence/`. | Dominio + librerías externas |
| Interfaces | `src/manhwa_ocr/interfaces/` | CLI `argparse` con subcomandos `extract` y `segment`, validación de flags y códigos de salida. | Aplicación + wiring lazy de infraestructura |

## Contratos principales

### Coordenadas

- **OCR `1.0.0`**: polígonos de puntos enteros `[[x, y], ...]` en espacio global de la imagen original.
- **Segmentación `1.0.0`**: `BoundingBox` en formato `xyxy` con límites máximos exclusivos (`0 <= x1 < x2 <= width`, `0 <= y1 < y2 <= height`).
- Cada `PanelTextAssociation` diferencia explícitamente:
  - `global_bbox` y `polygon` (imagen original).
  - `local_bbox` y `local_polygon` (recorte de su `panel_id`, cuando está asignada o ambigua).

### Aislamiento lazy de PaddleOCR

- En `segment` sin `--ocr`, el factory nunca se invoca y `paddleocr` ni siquiera se importa.
- En `segment` con `--ocr --offline`, se reutilizan `PaddleOcrEngine` y las validaciones estrictas de caché local del Sprint 0.1 (`PADDLE_PDX_CACHE_HOME` / `~/.paddlex/official_models/`).

### Política de revisión y no duplicación

- Viñetas sin marco claro o con divisores internos ambiguos se marcan `requires_review=true`.
- Todos los `DialogueCandidate` se emiten como provisionales (`requires_review=true`), diferenciando candidatos geométricos (`oval_balloon`, `rectangular_balloon`, `narration_box`) de `text_without_balloon`.
- Regiones de texto fuera de viñetas se conservan como `status="unassigned"`, `panel_id=null`, `requires_review=true`.
- Regiones solapando múltiples viñetas se marcan `status="ambiguous"` con `candidate_panel_ids` sin duplicar texto entre viñetas.

### Paquete de salida de segmentación

Todas las rutas dentro de `<stem>.segmentation.json` son relativas a `<output>/<stem>/` en formato POSIX (`panels/panel_001.png`, `<stem>.annotated.png`).
