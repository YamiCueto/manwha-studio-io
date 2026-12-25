import hashlib
import json
from pathlib import Path

from PIL import Image

from manhwa_ocr.application.use_cases import ExtractTextUseCase
from manhwa_ocr.domain.models import (
    EngineMetadata,
    ExtractionRequest,
    PreparedImage,
    RawTextDetection,
    SupportedLanguage,
)
from manhwa_ocr.infrastructure.imaging import (
    AdaptiveImagePreprocessor,
    PillowImageAnnotator,
    PillowImageReader,
    TopToBottomLeftToRightResolver,
)
from manhwa_ocr.infrastructure.persistence import JsonOcrResultRepository


class _StubEngine:
    def metadata(self, language: SupportedLanguage, device: str) -> EngineMetadata:
        return EngineMetadata(
            name="PaddleOCR",
            model="PP-OCRv5",
            device=device,
            language=language,
        )

    def recognize(
        self,
        image: PreparedImage,
        language: SupportedLanguage,
        device: str,
    ) -> list[RawTextDetection]:
        return [
            RawTextDetection(
                text="¡Hola mundo!",
                confidence=0.62,
                polygon=[(20.0, 100.0), (140.0, 100.0), (140.0, 130.0), (20.0, 130.0)],
            ),
            RawTextDetection(
                text="안녕하세요",
                confidence=0.95,
                polygon=[(20.0, 20.0), (120.0, 20.0), (120.0, 50.0), (20.0, 50.0)],
            ),
            RawTextDetection(
                text="   ",
                confidence=0.99,
                polygon=[(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)],
            ),
        ]


def test_use_case_flags_low_confidence_normalizes_coords_and_preserves_unicode(
    tmp_path: Path,
) -> None:
    input_path = tmp_path / "sample_001.webp"
    output_dir = tmp_path / "out"
    Image.new("RGB", (800, 400), color=(255, 255, 255)).save(input_path, format="WEBP")
    original_sha = hashlib.sha256(input_path.read_bytes()).hexdigest()

    use_case = ExtractTextUseCase(
        image_reader=PillowImageReader(),
        preprocessor=AdaptiveImagePreprocessor(max_side=400),
        ocr_engine=_StubEngine(),
        reading_order_resolver=TopToBottomLeftToRightResolver(),
        result_repository=JsonOcrResultRepository(),
        image_annotator=PillowImageAnnotator(),
    )
    artifacts = use_case.execute(
        ExtractionRequest(
            input_path=input_path,
            output_dir=output_dir,
            language=SupportedLanguage.KOREAN,
            min_confidence=0.80,
            device="cpu",
        )
    )

    assert artifacts.json_path == output_dir / "runs" / artifacts.run_id / "sample_001.ocr.json"
    assert (
        artifacts.annotated_image_path
        == output_dir / "runs" / artifacts.run_id / "sample_001.annotated.png"
    )
    assert artifacts.json_path.exists()
    assert artifacts.annotated_image_path.exists()

    raw_text = artifacts.json_path.read_text(encoding="utf-8")
    assert "안녕하세요" in raw_text
    assert "¡Hola mundo!" in raw_text

    payload = json.loads(raw_text)
    assert payload["schema_version"] == "1.0.0"
    assert payload["source"] == {"filename": "sample_001.webp", "width": 800, "height": 400}
    assert payload["metrics"]["regions_detected"] == 2

    first, second = payload["regions"]
    assert first["id"] == "region_001"
    assert first["reading_order"] == 1
    assert first["text"] == "안녕하세요"
    assert first["requires_review"] is False
    assert first["polygon"] == [[40, 40], [240, 40], [240, 100], [40, 100]]

    assert second["id"] == "region_002"
    assert second["reading_order"] == 2
    assert second["text"] == "¡Hola mundo!"
    assert second["requires_review"] is True
    assert second["polygon"] == [[40, 200], [280, 200], [280, 260], [40, 260]]

    assert hashlib.sha256(input_path.read_bytes()).hexdigest() == original_sha
    with Image.open(artifacts.annotated_image_path) as annotated:
        assert annotated.size == (800, 400)
        assert annotated.format == "PNG"
