from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from manhwa_ocr.domain.models import InvalidImageError, SegmentationResult
from manhwa_ocr.infrastructure.imaging import PillowImageReader
from manhwa_ocr.interfaces.cli.main import main

FIXTURES_ROOT = Path(__file__).resolve().parent.parent / "fixtures" / "segmentation"


@pytest.mark.integration
@pytest.mark.parametrize(
    ("split", "filename", "reading_order", "expected_panels"),
    [
        ("dev", "dev_multi_vertical_white.png", "ltr", 3),
        ("eval", "eval_black_gutter.webp", "ltr", 3),
        ("eval", "eval_two_column_rtl.webp", "rtl", 3),
        ("eval", "eval_empty_black.png", "ltr", 0),
        ("eval", "eval_tall_strip_11200.webp", "ltr", 13),
    ],
)
def test_cli_segment_without_ocr_handles_layouts_and_preserves_input(
    tmp_path: Path,
    split: str,
    filename: str,
    reading_order: str,
    expected_panels: int,
) -> None:
    input_path = FIXTURES_ROOT / split / filename
    assert input_path.exists()
    before_sha = hashlib.sha256(input_path.read_bytes()).hexdigest()

    code = main(
        [
            "segment",
            "--input",
            str(input_path),
            "--output",
            str(tmp_path),
            "--reading-order",
            reading_order,
            "--detect-dialogue",
            "--offline",
        ]
    )
    assert code == 0
    assert hashlib.sha256(input_path.read_bytes()).hexdigest() == before_sha

    stem = input_path.stem
    runs_dir = tmp_path / "runs"
    run_dirs = [p for p in runs_dir.iterdir() if p.is_dir()]
    assert len(run_dirs) == 1
    bundle_dir = run_dirs[0]
    manifest_path = bundle_dir / f"{stem}.segmentation.json"
    annotated_path = bundle_dir / f"{stem}.annotated.png"
    assert manifest_path.exists()
    assert annotated_path.exists()

    parsed = SegmentationResult.model_validate(
        json.loads(manifest_path.read_text(encoding="utf-8"))
    )
    assert parsed.metrics.panels_detected == expected_panels
    assert parsed.metrics.ocr_executed is False
    assert parsed.engine is None
    for panel in parsed.panels:
        assert panel.crop_path is not None
        assert not Path(panel.crop_path).is_absolute()
        assert (bundle_dir / panel.crop_path).exists()
        b = panel.bbox
        assert 0 <= b.x1 < b.x2 <= parsed.source.width
        assert 0 <= b.y1 < b.y2 <= parsed.source.height


@pytest.mark.integration
def test_cli_segment_with_offline_ocr_associates_spanish_text(tmp_path: Path) -> None:
    input_path = FIXTURES_ROOT / "dev" / "dev_dialogue_mixed.png"
    assert input_path.exists()

    code = main(
        [
            "segment",
            "--input",
            str(input_path),
            "--output",
            str(tmp_path),
            "--reading-order",
            "ltr",
            "--detect-dialogue",
            "--ocr",
            "--lang",
            "es",
            "--offline",
        ]
    )
    assert code == 0

    run_dirs = [p for p in (tmp_path / "runs").iterdir() if p.is_dir()]
    assert len(run_dirs) == 1
    manifest_path = run_dirs[0] / "dev_dialogue_mixed.segmentation.json"
    parsed = SegmentationResult.model_validate(
        json.loads(manifest_path.read_text(encoding="utf-8"))
    )
    assert parsed.metrics.ocr_executed is True
    assert parsed.engine is not None
    assert parsed.engine.model == "PP-OCRv5"
    assert parsed.metrics.panels_detected == 2
    assert parsed.metrics.text_regions_detected >= 3
    assert parsed.metrics.text_regions_assigned >= 3
    assert any(cand.kind.value == "text_without_balloon" for cand in parsed.dialogue_candidates)


@pytest.mark.integration
def test_corrupt_fixtures_raise_invalid_image_error() -> None:
    reader = PillowImageReader()
    with pytest.raises(InvalidImageError):
        reader.read(FIXTURES_ROOT / "dev" / "dev_corrupt.webp")
    with pytest.raises(InvalidImageError):
        reader.read(FIXTURES_ROOT / "eval" / "eval_corrupt.png")
