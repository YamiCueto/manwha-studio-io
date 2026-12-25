# ARCHITECTURE.md — Manhwa Studio IO (Sprint 0)

## Visión general

`manhwa-ocr` implementa una arquitectura hexagonal ligera (Ports & Adapters) orientada a reutilización futura desde una API local y nodos personalizados de ComfyUI sin acoplar la lógica de dominio al motor de inferencia ni al sistema de archivos.

```mermaid
flowchart LR
    CLI["interfaces/cli (argparse)"] --> UC["application/use_cases (ExtractTextUseCase)"]
    UC --> P1["domain/ports: ImageReader"]
    UC --> P2["domain/ports: ImagePreprocessor"]
    UC --> P3["domain/ports: OcrEngine"]
    UC --> P4["domain/ports: ReadingOrderResolver"]
    UC --> P5["domain/ports: OcrResultRepository"]
    UC --> P6["domain/ports: ImageAnnotator"]
    P1 -.-> A1["PillowImageReader"]
    P2 -.-> A2["AdaptiveImagePreprocessor"]
    P3 -.-> A3["PaddleOcrEngine (PP-OCRv5 CPU)"]
    P4 -.-> A4["TopToBottomLeftToRightResolver"]
    P5 -.-> A5["JsonOcrResultRepository"]
    P6 -.-> A6["PillowImageAnnotator"]
```

## Separación de responsabilidades

| Capa | Ruta | Responsabilidad | Dependencias permitidas |
|---|---|---|---|
| Dominio | `src/manhwa_ocr/domain/` | Entidades inmutables, errores, normalización de coordenadas y puertos (`Protocol`). | Stdlib + Pydantic |
| Aplicación | `src/manhwa_ocr/application/` | Orquestación (`ExtractTextUseCase`), medición de tiempo, reglas de revisión y numeración. | Dominio |
| Infraestructura | `src/manhwa_ocr/infrastructure/` | Adaptadores concretos para PaddleOCR 3.x, Pillow/NumPy y JSON UTF-8. | Dominio + librerías externas |
| Interfaces | `src/manhwa_ocr/interfaces/` | Punto de entrada CLI, parseo de argumentos y mapeo de códigos de salida. | Aplicación + infraestructura (wiring) |

## Flujo de datos

1. `PillowImageReader` valida existencia, extensión, formato real (`PNG`, `JPEG`, `WEBP`), dimensiones y ausencia de corrupción. Lee el archivo en modo solo lectura y entrega bytes RGB inmutables.
2. `AdaptiveImagePreprocessor` conserva la imagen original o escala proporcionalmente si se configura `--max-side`, devolviendo `CoordinateTransform(scale_x, scale_y, offset_x, offset_y)`.
3. `PaddleOcrEngine` ejecuta PaddleOCR 3.x / PP-OCRv5 en CPU. Para tiras verticales extensas (típicas de manhwa), segmenta verticalmente con solapamiento y deduplica detecciones en zonas superpuestas para evitar degradación por `limit_side_len`.
4. `ExtractTextUseCase` normaliza todos los polígonos al espacio de coordenadas original, acota la confianza a `[0.0, 1.0]` y marca `requires_review = confidence < min_confidence`.
5. `TopToBottomLeftToRightResolver` agrupa regiones por fila mediante solapamiento vertical y ordena cada fila de izquierda a derecha.
6. `JsonOcrResultRepository` exporta el contrato JSON `1.0.0` en UTF-8 (`ensure_ascii=False`) de forma atómica.
7. `PillowImageAnnotator` renderiza una copia diagnóstica PNG con polígonos, `#orden`, `id`, confianza y color diferenciado para revisión humana.

## Contratos clave

- **Idiomas soportados**: `korean`, `japan`, `en`, `es`.
- **Estado de clasificación en Sprint 0**: `type="unclassified"`, `speaker_id=null`.
- **Inmutabilidad de entrada**: el archivo de origen nunca se sobrescribe ni modifica.
- **Modo offline**: `--offline` configura `PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True` para operar estrictamente con modelos locales ya cacheados.

## Extensibilidad futura (fuera del alcance del Sprint 0)

- Un futuro servicio HTTP (FastAPI) o nodo ComfyUI solo necesitará invocar `ExtractTextUseCase` inyectando los mismos adaptadores o nuevos (p. ej. GPU, segmentador de viñetas o clasificador de diálogos/onomatopeyas).
- `ReadingOrderResolver` puede reemplazarse por un resolvedor específico para manga vertical (derecha a izquierda) sin tocar dominio ni caso de uso.
