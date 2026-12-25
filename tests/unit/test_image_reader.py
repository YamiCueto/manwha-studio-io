import hashlib
from pathlib import Path

import pytest
from PIL import Image

from manhwa_ocr.domain.models import InvalidImageError
from manhwa_ocr.infrastructure.imaging import AdaptiveImagePreprocessor, PillowImageReader


@pytest.mark.parametrize(
    ("filename", "fmt"),
    [
        ("sample.png", "PNG"),
        ("sample.jpg", "JPEG"),
        ("sample.webp", "WEBP"),
    ],
)
def test_reader_loads_supported_formats_and_preserves_original_file(
    tmp_path: Path, filename: str, fmt: str
) -> None:
    path = tmp_path / filename
    Image.new("RGB", (320, 180), color=(240, 240, 240)).save(path, format=fmt)
    before_hash = hashlib.sha256(path.read_bytes()).hexdigest()

    loaded = PillowImageReader().read(path)
    after_hash = hashlib.sha256(path.read_bytes()).hexdigest()

    assert loaded.width == 320
    assert loaded.height == 180
    assert loaded.image_format == fmt
    assert loaded.channels == 3
    assert len(loaded.pixels) == 320 * 180 * 3
    assert before_hash == after_hash


def test_reader_rejects_missing_file(tmp_path: Path) -> None:
    with pytest.raises(InvalidImageError, match="does not exist"):
        PillowImageReader().read(tmp_path / "missing.png")


def test_reader_rejects_unsupported_extension(tmp_path: Path) -> None:
    path = tmp_path / "sample.bmp"
    Image.new("RGB", (64, 64)).save(path, format="BMP")
    with pytest.raises(InvalidImageError, match="Unsupported file extension"):
        PillowImageReader().read(path)


def test_reader_rejects_corrupt_and_empty_files(tmp_path: Path) -> None:
    empty = tmp_path / "empty.png"
    empty.write_bytes(b"")
    with pytest.raises(InvalidImageError, match="empty"):
        PillowImageReader().read(empty)

    corrupt = tmp_path / "corrupt.webp"
    corrupt.write_bytes(b"not-a-valid-webp-file")
    with pytest.raises(InvalidImageError, match="Corrupt"):
        PillowImageReader().read(corrupt)


def test_reader_rejects_spoofed_format(tmp_path: Path) -> None:
    spoofed = tmp_path / "fake.png"
    Image.new("RGB", (64, 64)).save(spoofed, format="BMP")
    with pytest.raises(InvalidImageError, match="Unsupported image format"):
        PillowImageReader().read(spoofed)


def test_reader_rejects_excessive_dimensions(tmp_path: Path) -> None:
    path = tmp_path / "wide.png"
    Image.new("RGB", (400, 100)).save(path, format="PNG")
    with pytest.raises(InvalidImageError, match="exceed limit"):
        PillowImageReader(max_dimension=300).read(path)


def test_preprocessor_downscales_and_reports_exact_scale(tmp_path: Path) -> None:
    path = tmp_path / "large.png"
    Image.new("RGB", (1000, 500)).save(path, format="PNG")
    loaded = PillowImageReader().read(path)

    prepared = AdaptiveImagePreprocessor(max_side=500).prepare(loaded)
    assert prepared.width == 500
    assert prepared.height == 250
    assert prepared.original_width == 1000
    assert prepared.original_height == 500
    assert prepared.transform.scale_x == pytest.approx(0.5)
    assert prepared.transform.scale_y == pytest.approx(0.5)
