from __future__ import annotations

import builtins
from pathlib import Path

import pytest
from PIL import Image

from manhwa_ocr.domain.models import (
    CoordinateTransform,
    OcrInferenceError,
    PreparedImage,
    SupportedLanguage,
)
from manhwa_ocr.infrastructure.ocr import (
    REQUIRED_MODEL_FILES,
    PaddleOcrEngine,
    find_missing_local_models,
    resolve_expected_model_names,
    resolve_model_cache_dir,
)
from manhwa_ocr.interfaces.cli.main import main


def _dummy_prepared_image() -> PreparedImage:
    pixels = bytes([255]) * (64 * 64 * 3)
    return PreparedImage(
        width=64,
        height=64,
        pixels=pixels,
        channels=3,
        transform=CoordinateTransform(),
        original_width=64,
        original_height=64,
    )


def _seed_fake_model(
    cache_dir: Path, model_name: str, files: tuple[str, ...] = REQUIRED_MODEL_FILES
) -> Path:
    model_dir = cache_dir / "official_models" / model_name
    model_dir.mkdir(parents=True, exist_ok=True)
    for name in files:
        (model_dir / name).write_bytes(b"stub")
    return model_dir


def test_offline_fails_before_importing_paddleocr_when_models_are_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_import = builtins.__import__

    def _forbid_paddleocr(name: str, *args, **kwargs):
        if name == "paddleocr" or name.startswith("paddleocr."):
            raise AssertionError("paddleocr must not be imported when offline models are missing.")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _forbid_paddleocr)
    engine = PaddleOcrEngine(offline=True, model_cache_dir=tmp_path)

    with pytest.raises(OcrInferenceError, match="No remote download was attempted"):
        engine.recognize(_dummy_prepared_image(), SupportedLanguage.KOREAN, "cpu")


def test_offline_detects_incomplete_local_model_directory(tmp_path: Path) -> None:
    _seed_fake_model(tmp_path, "PP-OCRv5_server_det")
    _seed_fake_model(tmp_path, "korean_PP-OCRv5_mobile_rec", files=("inference.json",))

    expected = resolve_expected_model_names(SupportedLanguage.KOREAN, "PP-OCRv5")
    assert expected == ("PP-OCRv5_server_det", "korean_PP-OCRv5_mobile_rec")

    missing, resolved = find_missing_local_models(expected, tmp_path)
    assert "PP-OCRv5_server_det" in resolved
    assert len(missing) == 1
    assert "korean_PP-OCRv5_mobile_rec" in missing[0]
    assert "inference.pdiparams" in missing[0]
    assert "inference.yml" in missing[0]


def test_offline_rejects_unmapped_ocr_version(tmp_path: Path) -> None:
    engine = PaddleOcrEngine(ocr_version="PP-OCRv4", offline=True, model_cache_dir=tmp_path)
    with pytest.raises(OcrInferenceError, match="cannot verify local models"):
        engine.recognize(_dummy_prepared_image(), SupportedLanguage.KOREAN, "cpu")


def test_resolve_model_cache_dir_honors_env_var(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PADDLE_PDX_CACHE_HOME", str(tmp_path))
    assert resolve_model_cache_dir() == tmp_path


def test_cli_offline_exits_with_code_4_when_cache_is_empty(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    empty_cache = tmp_path / "empty_cache"
    empty_cache.mkdir()
    monkeypatch.setenv("PADDLE_PDX_CACHE_HOME", str(empty_cache))

    input_path = tmp_path / "sample.png"
    Image.new("RGB", (64, 64), color=(255, 255, 255)).save(input_path, format="PNG")
    output_dir = tmp_path / "out"

    exit_code = main(
        [
            "extract",
            "--input",
            str(input_path),
            "--lang",
            "korean",
            "--output",
            str(output_dir),
            "--offline",
        ]
    )
    captured = capsys.readouterr()

    assert exit_code == 4
    assert "missing local model" in captured.err
    assert "No remote download was attempted" in captured.err
    assert not (output_dir / "sample.ocr.json").exists()
    assert not (output_dir / "sample.annotated.png").exists()
