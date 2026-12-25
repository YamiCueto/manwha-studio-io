# AGENTS.md — Manhwa Studio IO

Guía operativa para agentes y colaboradores que trabajen en este repositorio.

## Restricciones obligatorias

1. **ComfyUI intacto**: No modificar `C:\LLM\ComfyUI_windows_portable`, su Python embebido ni sus dependencias.
2. **Aislamiento**: Instalar dependencias únicamente dentro de `.venv` del repositorio. Nunca instalar paquetes globalmente ni modificar controladores NVIDIA/CUDA.
3. **Privacidad y ejecución local**: No usar servicios externos de inferencia ni enviar imágenes o diálogos a terceros.
4. **Propiedad intelectual**: No descargar capítulos ni material protegido. Usar únicamente material propio, autorizado, sintético o de dominio público.
5. **Control de versiones**: No realizar `git commit`, tags ni `git push` sin autorización explícita.
6. **Código limpio**: Sin comentarios redundantes; contratos explícitos con Pydantic y `Protocol`.
7. **Evidencia verificable**: No declarar pruebas exitosas ni métricas sin ejecución real y salida verificada.

## Arquitectura

Arquitectura hexagonal ligera bajo `src/manhwa_ocr/`:

- `domain/`: modelos Pydantic/dataclasses y puertos `Protocol`. Sin dependencias de PaddleOCR, OpenCV, Pillow ni filesystem.
- `application/`: casos de uso (`ExtractTextUseCase`).
- `infrastructure/`: adaptadores concretos (`ocr/`, `imaging/`, `persistence/`).
- `interfaces/`: CLI (`python -m manhwa_ocr extract ...`).

## Comandos habituales (PowerShell)

```powershell
# Pruebas unitarias
.\.venv\Scripts\python.exe -m pytest tests/unit

# Pruebas de integración (requieren modelos cacheados)
.\.venv\Scripts\python.exe -m pytest tests/integration -m integration

# Análisis estático
.\.venv\Scripts\python.exe -m ruff check src tests scripts

# Generar fixtures sintéticos
.\.venv\Scripts\python.exe scripts/generate_fixtures.py

# Medir línea base OCR
.\.venv\Scripts\python.exe scripts/measure_baseline.py
```

## Convenciones

- Idiomas soportados en Sprint 0: `korean`, `japan`, `en`, `es`.
- Las coordenadas del JSON siempre referencian la imagen original.
- Las regiones con `confidence < min_confidence` no se descartan: se marcan con `requires_review: true`.
- Toda región detectada inicia como `type: "unclassified"` y `speaker_id: null`.
