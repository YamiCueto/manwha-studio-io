import builtins
import hashlib
import json
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from manhwa_ocr.application.use_cases import SegmentPanelsUseCase
from manhwa_ocr.domain.models import (
    AssociationStatus,
    BoundingBox,
    DialogueCandidate,
    DialogueCandidateKind,
    Panel,
    ReadingDirection,
    SegmentationRequest,
    TextRegion,
)
from manhwa_ocr.infrastructure.imaging import PillowImageReader
from manhwa_ocr.infrastructure.persistence import JsonSegmentationResultRepository
from manhwa_ocr.infrastructure.segmentation import (
    DefaultPanelReadingOrderResolver,
    GeometricTextRegionAssociator,
    HeuristicDialogueCandidateDetector,
    OpenCvPanelDetector,
    PillowPanelImageExporter,
    PillowSegmentationAnnotator,
)
from manhwa_ocr.interfaces.cli.main import main


def _panel(idx: int, x1: int, y1: int, x2: int, y2: int) -> Panel:
    return Panel(
        id=f"panel_{idx:03d}",
        bbox=BoundingBox(x1=x1, y1=y1, x2=x2, y2=y2),
        reading_order=idx,
        confidence=0.95,
        detection_method="test",
        has_clear_border=True,
        requires_review=False,
    )


def _text(
    idx: int, text: str, x1: int, y1: int, x2: int, y2: int, conf: float = 0.95
) -> TextRegion:
    return TextRegion(
        id=f"region_{idx:03d}",
        text=text,
        confidence=conf,
        polygon=[[x1, y1], [x2, y1], [x2, y2], [x1, y2]],
        reading_order=idx,
        type="unclassified",
        speaker_id=None,
        requires_review=conf < 0.80,
    )


def test_panel_reading_order_supports_ltr_and_rtl() -> None:
    panels = [
        _panel(1, 420, 40, 760, 400),
        _panel(2, 40, 40, 380, 400),
        _panel(3, 40, 460, 760, 820),
    ]
    resolver = DefaultPanelReadingOrderResolver()

    ltr = resolver.resolve(panels, ReadingDirection.LTR)
    assert [p.bbox.x1 for p in ltr] == [40, 420, 40]
    assert [p.id for p in ltr] == ["panel_001", "panel_002", "panel_003"]

    rtl = resolver.resolve(panels, ReadingDirection.RTL)
    assert [p.bbox.x1 for p in rtl] == [420, 40, 40]
    assert [p.id for p in rtl] == ["panel_001", "panel_002", "panel_003"]


def test_associator_handles_assigned_ambiguous_unassigned_and_dialogue() -> None:
    panels = [_panel(1, 40, 40, 340, 340), _panel(2, 360, 40, 660, 340)]
    dialogue = DialogueCandidate(
        id="dialogue_001",
        bbox=BoundingBox(x1=80, y1=80, x2=240, y2=180),
        kind=DialogueCandidateKind.OVAL_BALLOON,
        confidence=0.88,
        panel_id="panel_001",
        local_bbox=BoundingBox(x1=40, y1=40, x2=200, y2=140),
        requires_review=True,
        detection_method="test",
    )
    regions = [
        _text(1, "Inside P1", 100, 100, 220, 140),
        _text(2, "Straddling", 290, 120, 410, 160),
        _text(3, "Header", 250, 5, 380, 25),
        _text(4, "Low conf", 400, 100, 520, 140, conf=0.55),
    ]

    results = GeometricTextRegionAssociator().associate(
        panels, regions, [dialogue], ReadingDirection.LTR
    )
    by_text = {item.text: item for item in results}

    p1 = by_text["Inside P1"]
    assert p1.status == AssociationStatus.ASSIGNED
    assert p1.panel_id == "panel_001"
    assert p1.dialogue_candidate_id == "dialogue_001"
    assert p1.local_bbox == BoundingBox(x1=60, y1=60, x2=181, y2=101)
    assert p1.requires_review is False

    straddle = by_text["Straddling"]
    assert straddle.status == AssociationStatus.AMBIGUOUS
    assert straddle.requires_review is True
    assert set(straddle.candidate_panel_ids) == {"panel_001", "panel_002"}
    assert sum(1 for item in results if item.text == "Straddling") == 1

    header = by_text["Header"]
    assert header.status == AssociationStatus.UNASSIGNED
    assert header.panel_id is None
    assert header.local_bbox is None
    assert header.requires_review is True

    low = by_text["Low conf"]
    assert low.status == AssociationStatus.ASSIGNED
    assert low.panel_id == "panel_002"
    assert low.requires_review is True


def test_segment_use_case_without_ocr_never_imports_paddleocr(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    image_path = tmp_path / "page.png"
    img = Image.new("RGB", (600, 800), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.rectangle([40, 40, 559, 359], fill=(100, 120, 150), outline=(20, 20, 20), width=4)
    draw.rectangle([40, 420, 559, 739], fill=(110, 130, 160), outline=(20, 20, 20), width=4)
    img.save(image_path, format="PNG")
    before_hash = hashlib.sha256(image_path.read_bytes()).hexdigest()

    real_import = builtins.__import__

    def _forbid_paddleocr(name: str, *args, **kwargs):
        if name == "paddleocr" or name.startswith("paddleocr."):
            raise AssertionError("paddleocr must not be imported when run_ocr is False.")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _forbid_paddleocr)

    use_case = SegmentPanelsUseCase(
        image_reader=PillowImageReader(),
        panel_detector=OpenCvPanelDetector(),
        panel_reading_order_resolver=DefaultPanelReadingOrderResolver(),
        dialogue_detector=HeuristicDialogueCandidateDetector(),
        text_associator=GeometricTextRegionAssociator(),
        panel_exporter=PillowPanelImageExporter(),
        result_repository=JsonSegmentationResultRepository(),
        annotator=PillowSegmentationAnnotator(),
    )
    artifacts = use_case.execute(
        SegmentationRequest(
            input_path=image_path,
            output_dir=tmp_path / "out",
            reading_order=ReadingDirection.LTR,
            detect_dialogue=True,
            run_ocr=False,
        )
    )

    assert hashlib.sha256(image_path.read_bytes()).hexdigest() == before_hash
    assert artifacts.manifest_path.exists()
    assert artifacts.annotated_image_path.exists()
    assert len(artifacts.panel_paths) == 2
    manifest = json.loads(artifacts.manifest_path.read_text(encoding="utf-8"))
    assert manifest["schema_version"] == "1.0.0"
    assert manifest["engine"] is None
    assert manifest["metrics"]["ocr_executed"] is False
    assert manifest["panels"][0]["crop_path"] == "panels/panel_001.png"


def test_cli_segment_validates_argument_combinations(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    img_path = tmp_path / "sample.png"
    Image.new("RGB", (200, 200), color=(255, 255, 255)).save(img_path, format="PNG")

    code_no_lang = main(
        ["segment", "--input", str(img_path), "--output", str(tmp_path / "o1"), "--ocr"]
    )
    assert code_no_lang == 2
    assert "--lang is required" in capsys.readouterr().err

    code_lang_no_ocr = main(
        ["segment", "--input", str(img_path), "--output", str(tmp_path / "o2"), "--lang", "es"]
    )
    assert code_lang_no_ocr == 2
    assert "cannot be used without --ocr" in capsys.readouterr().err


def test_cli_segment_offline_with_ocr_exits_4_when_cache_empty(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    empty_cache = tmp_path / "empty_cache"
    empty_cache.mkdir()
    monkeypatch.setenv("PADDLE_PDX_CACHE_HOME", str(empty_cache))

    img_path = tmp_path / "sample.png"
    img = Image.new("RGB", (400, 400), color=(255, 255, 255))
    ImageDraw.Draw(img).rectangle([40, 40, 359, 359], fill=(100, 120, 150), width=3)
    img.save(img_path, format="PNG")

    code = main(
        [
            "segment",
            "--input",
            str(img_path),
            "--output",
            str(tmp_path / "out"),
            "--ocr",
            "--lang",
            "es",
            "--offline",
        ]
    )
    err = capsys.readouterr().err
    assert code == 4
    assert "No remote download was attempted" in err
