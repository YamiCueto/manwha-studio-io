# Manhwa Studio IO — `manhwa-ocr` (Sprint 0)

Motor OCR local, modular y extensible para procesar ilustraciones, manga y manhwa mediante PaddleOCR 3.x / PP-OCRv5 sobre CPU, con arquitectura hexagonal ligera y contratos explícitos en Pydantic.

## Requisitos previos

- Windows 11 x64 (probado en build `26300`).
- Python `3.12` x64 (aislado en `.venv`; no compatible con Python `3.14` en wheels actuales de PaddlePaddle).
- Sin GPU requerida para inferencia OCR (ejecución CPU local).
- ComfyUI no se modifica ni se requiere para ejecutar este motor.

## Instalación reproducible

```powershell
# Opcional si no tienes Python 3.12 instalado localmente:
uv python install 3.12

# Crear entorno virtual aislado
uv venv .venv --python 3.12 --seed

# Instalar PaddlePaddle CPU desde el índice oficial
.\.venv\Scripts\python.exe -m pip install paddlepaddle==3.4.0 -i https://www.paddlepaddle.org.cn/packages/stable/cpu/

# Instalar dependencias fijadas (excluir paddlepaddle si ya se instaló desde índice oficial)
.\.venv\Scripts\python.exe -m pip install -r requirements.lock --extra-index-url https://www.paddlepaddle.org.cn/packages/stable/cpu/

# Instalar el paquete en modo editable sin re-resolver versiones
.\.venv\Scripts\python.exe -m pip install -e . --no-deps --no-build-isolation
```

## Uso por CLI

```powershell
.\.venv\Scripts\python.exe -m manhwa_ocr extract `
  --input "workspace/input/sample.webp" `
  --lang korean `
  --output "workspace/output" `
  --min-confidence 0.80 `
  --device cpu
```

Opciones adicionales:

- `--max-side N`: escala proporcionalmente la imagen antes del OCR si excede `N` px (las coordenadas del JSON siempre referencian la imagen original).
- `--offline`: omite comprobaciones de hosters remotos (`PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True`) y exige modelos cacheados en local.
- `--help`: muestra la ayuda completa.

Salidas generadas:

```text
workspace/output/
├── sample.ocr.json
└── sample.annotated.png
```

Idiomas soportados en Sprint 0: `korean`, `japan`, `en`, `es`.

## Modelos locales cacheados

Ubicación: `%USERPROFILE%\.paddlex\official_models\`

| Modelo | Rol | Tamaño |
|---|---|---:|
| `PP-OCRv5_server_det` | Detección (compartido) | 84.27 MB |
| `PP-OCRv5_server_rec` | Reconocimiento `japan` | 81.29 MB |
| `korean_PP-OCRv5_mobile_rec` | Reconocimiento `korean` | 13.25 MB |
| `latin_PP-OCRv5_mobile_rec` | Reconocimiento `es` | 7.84 MB |
| `en_PP-OCRv5_mobile_rec` | Reconocimiento `en` | 7.64 MB |

## Pruebas y calidad

```powershell
# Generar fixtures sintéticos
.\.venv\Scripts\python.exe scripts/generate_fixtures.py

# Pruebas unitarias
.\.venv\Scripts\python.exe -m pytest tests/unit -v

# Pruebas de integración (inferencia real offline)
.\.venv\Scripts\python.exe -m pytest tests/integration -m integration -v

# Medir línea base CER y tiempos
.\.venv\Scripts\python.exe scripts/measure_baseline.py

# Análisis estático
.\.venv\Scripts\python.exe -m ruff check src tests scripts
```

## Documentación

- [AGENTS.md](AGENTS.md) — reglas operativas y convenciones.
- [ARCHITECTURE.md](ARCHITECTURE.md) — capas, puertos y flujo de datos.
- [docs/ADR-001-OCR-ENGINE.md](docs/ADR-001-OCR-ENGINE.md) — decisiones técnicas de PaddleOCR 3.x / PP-OCRv5.
- [docs/SPRINT_00_REPORT.md](docs/SPRINT_00_REPORT.md) — auditoría, métricas reales, incidencias y validación final.

## Alcance

No incluye todavía segmentación de viñetas, detección de bocadillos, identificación de personajes, traducción, inpainting, TTS, animación, nodos ComfyUI ni interfaz gráfica. Toda región exportada inicia como `type: "unclassified"` y `speaker_id: null`.
