# Manhwa Studio IO — `manhwa-ocr` (Sprint 1)

Plataforma local, modular y extensible para procesamiento de ilustraciones, manga y manhwa: extracción OCR (PaddleOCR 3.x / PP-OCRv5 en CPU), segmentación de viñetas (OpenCV + NumPy), detección heurística provisional de globos/cuadros de narración y asociación geométrica texto-viñeta con arquitectura hexagonal ligera y contratos explícitos en Pydantic.

## Requisitos previos

- Windows 11 x64 (probado en build `26300`).
- Python `3.12` x64 (aislado en `.venv`; no compatible con Python `3.14` en wheels actuales de PaddlePaddle).
- Ejecución CPU local (la GPU queda reservada para generación audiovisual en ComfyUI).
- ComfyUI no se modifica ni se requiere para ejecutar este motor.

## Instalación reproducible

```powershell
uv python install 3.12
uv venv .venv --python 3.12 --seed
.\.venv\Scripts\python.exe -m pip install paddlepaddle==3.4.0 -i https://www.paddlepaddle.org.cn/packages/stable/cpu/
.\.venv\Scripts\python.exe -m pip install -r requirements.lock --extra-index-url https://www.paddlepaddle.org.cn/packages/stable/cpu/
.\.venv\Scripts\python.exe -m pip install -e . --no-deps --no-build-isolation
```

## Uso por CLI

### 1. Extracción OCR (`extract` — contrato `1.0.0`)

```powershell
.\.venv\Scripts\python.exe -m manhwa_ocr extract `
  --input "workspace/input/sample.webp" `
  --lang korean `
  --output "workspace/output" `
  --min-confidence 0.80 `
  --device cpu `
  --offline
```

Salidas: `workspace/output/<stem>.ocr.json` y `workspace/output/<stem>.annotated.png`.

### 2. Segmentación de viñetas (`segment` — contrato `1.0.0`)

Sin cargar modelos de IA (no importa `paddleocr`):

```powershell
.\.venv\Scripts\python.exe -m manhwa_ocr segment `
  --input "workspace/input/panel.webp" `
  --output "workspace/output" `
  --reading-order ltr `
  --detect-dialogue `
  --offline
```

Con OCR local y asociación de regiones de texto:

```powershell
.\.venv\Scripts\python.exe -m manhwa_ocr segment `
  --input "workspace/input/panel.webp" `
  --output "workspace/output" `
  --reading-order ltr `
  --detect-dialogue `
  --ocr `
  --lang es `
  --min-confidence 0.80 `
  --offline
```

Salidas generadas (todas las rutas internas del manifiesto son relativas a `<output>/<stem>/`):

```text
workspace/output/
└── <stem>/
    ├── <stem>.segmentation.json
    ├── <stem>.annotated.png
    └── panels/
        ├── panel_001.png
        ├── panel_002.png
        └── panel_003.png
```

### Códigos de salida CLI

| Código | Significado |
|---:|---|
| `0` | Ejecución correcta |
| `1` | Error general de dominio o validación |
| `2` | Combinación inválida de argumentos o imagen de entrada faltante/inválida/corrupta |
| `3` | Idioma no soportado |
| `4` | Fallo de inferencia OCR o modelos locales faltantes en modo `--offline` |
| `5` | Error de persistencia al escribir salidas |

Idiomas soportados: `korean`, `japan`, `en`, `es`. Direcciones de lectura de viñetas: `ltr`, `rtl`.

## Modelos OCR cacheados localmente

Ubicación: `%USERPROFILE%\.paddlex\official_models\` (variable opcional `PADDLE_PDX_CACHE_HOME`).

| Modelo | Rol | Tamaño |
|---|---|---:|
| `PP-OCRv5_server_det` | Detección (compartido) | 84.27 MB |
| `PP-OCRv5_server_rec` | Reconocimiento `japan` | 81.29 MB |
| `korean_PP-OCRv5_mobile_rec` | Reconocimiento `korean` | 13.25 MB |
| `latin_PP-OCRv5_mobile_rec` | Reconocimiento `es` | 7.84 MB |
| `en_PP-OCRv5_mobile_rec` | Reconocimiento `en` | 7.64 MB |

## Pruebas, benchmarks y calidad

```powershell
.\.venv\Scripts\python.exe scripts/generate_fixtures.py
.\.venv\Scripts\python.exe scripts/generate_segmentation_fixtures.py
.\.venv\Scripts\python.exe -m pytest tests/unit -v
.\.venv\Scripts\python.exe -m pytest tests/integration -m integration -v
.\.venv\Scripts\python.exe scripts/measure_baseline.py
.\.venv\Scripts\python.exe scripts/measure_segmentation_baseline.py
.\.venv\Scripts\python.exe -m ruff check src tests scripts
```

## Documentación

- [AGENTS.md](AGENTS.md)
- [ARCHITECTURE.md](ARCHITECTURE.md)
- [docs/ADR-001-OCR-ENGINE.md](docs/ADR-001-OCR-ENGINE.md)
- [docs/ADR-002-PANEL-SEGMENTATION.md](docs/ADR-002-PANEL-SEGMENTATION.md)
- [docs/SPRINT_00_REPORT.md](docs/SPRINT_00_REPORT.md)
- [docs/SPRINT_00_1_REPORT.md](docs/SPRINT_00_1_REPORT.md)
- [docs/SPRINT_01_REPORT.md](docs/SPRINT_01_REPORT.md)
- Evidencias conservadas: `docs/evidence/sprint-00/` y `docs/evidence/sprint-01/`.

## Alcance actual

No incluye todavía editor gráfico de diálogos, identificación de personajes, traducción automática, eliminación de texto, TTS, animación, nodos ComfyUI ni modelos neuronales de segmentación. La licencia del proyecto sigue pendiente de autorización explícita.
