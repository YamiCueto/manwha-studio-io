from __future__ import annotations

import stat
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from PIL import Image, ImageDraw

from manhwa_ocr.application.use_cases import BatchExecutionOptions
from manhwa_ocr.domain.models import (
    BatchItemStatus,
    BatchJob,
    BatchJobItem,
    BatchJobStatus,
    BatchMode,
    ChapterPage,
    ImportChapterRequest,
    ImportSourceKind,
    InvalidImageError,
    SupportedLanguage,
    ZipSecurityLimits,
    natural_sort_key,
)
from manhwa_ocr.infrastructure.database.batch_repositories import (
    batch_item_from_orm,
    batch_item_to_orm,
    batch_job_from_orm,
    batch_job_to_orm,
    chapter_page_from_orm,
    chapter_page_to_orm,
)
from manhwa_ocr.infrastructure.imaging import SafeZipArchiveExtractor


def _make_png_bytes(color: tuple[int, int, int]) -> bytes:
    import io

    img = Image.new("RGB", (120, 160), color=color)
    draw = ImageDraw.Draw(img)
    draw.rectangle([15, 15, 104, 144], outline=(20, 20, 20), width=3)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_natural_sort_orders_numeric_filenames_properly() -> None:
    names = ["10.webp", "2.webp", "1.webp", "page_20.png", "page_3.png", "page_100.png"]
    assert sorted(names, key=natural_sort_key) == [
        "1.webp",
        "2.webp",
        "10.webp",
        "page_3.png",
        "page_20.png",
        "page_100.png",
    ]


def test_zip_extractor_valid_archive_uses_natural_order(tmp_path: Path) -> None:
    zip_path = tmp_path / "chapter.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("10.png", _make_png_bytes((100, 120, 140)))
        zf.writestr("2.png", _make_png_bytes((120, 100, 140)))
        zf.writestr("1.png", _make_png_bytes((140, 120, 100)))
        zf.writestr("notes.txt", b"ignored")

    extracted = SafeZipArchiveExtractor().extract_images(
        zip_path, tmp_path / "out", ZipSecurityLimits()
    )
    assert [p.name for p in extracted] == ["1.png", "2.png", "10.png"]


@pytest.mark.parametrize(
    "bad_name",
    ["../evil.png", "sub/../../evil.png", "/etc/evil.png", "C:/evil.png", "dir\\..\\evil.png"],
)
def test_zip_extractor_rejects_traversal_and_absolute_paths(tmp_path: Path, bad_name: str) -> None:
    zip_path = tmp_path / "bad.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr(bad_name, _make_png_bytes((100, 100, 100)))

    with pytest.raises(InvalidImageError):
        SafeZipArchiveExtractor().extract_images(zip_path, tmp_path / "out", ZipSecurityLimits())


def test_zip_extractor_rejects_symlink_and_limits(tmp_path: Path) -> None:
    symlink_zip = tmp_path / "symlink.zip"
    with zipfile.ZipFile(symlink_zip, "w") as zf:
        info = zipfile.ZipInfo("link.png")
        info.create_system = 3
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        zf.writestr(info, b"/etc/passwd")
    with pytest.raises(InvalidImageError, match="symlink"):
        SafeZipArchiveExtractor().extract_images(
            symlink_zip, tmp_path / "out1", ZipSecurityLimits()
        )

    bomb_zip = tmp_path / "ratio.zip"
    with zipfile.ZipFile(bomb_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("big.png", b"\x00" * 50000)
    with pytest.raises(InvalidImageError, match="max_compression_ratio"):
        SafeZipArchiveExtractor().extract_images(
            bomb_zip,
            tmp_path / "out2",
            ZipSecurityLimits(max_compression_ratio=5.0),
        )

    count_zip = tmp_path / "many.zip"
    with zipfile.ZipFile(count_zip, "w") as zf:
        zf.writestr("1.png", _make_png_bytes((10, 20, 30)))
        zf.writestr("2.png", _make_png_bytes((40, 50, 60)))
    with pytest.raises(InvalidImageError, match="max_files"):
        SafeZipArchiveExtractor().extract_images(
            count_zip,
            tmp_path / "out3",
            ZipSecurityLimits(max_files=1),
        )


def test_import_request_and_batch_options_validation(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Exactly one"):
        ImportChapterRequest(
            project_id=uuid4(),
            chapter_id=uuid4(),
            storage_root=tmp_path,
        )
    with pytest.raises(ValueError, match="language is required"):
        BatchExecutionOptions(mode=BatchMode.SEGMENT_OCR, language=None)
    ok = BatchExecutionOptions(mode=BatchMode.SEGMENT_ONLY)
    assert ok.language is None
    with_lang = BatchExecutionOptions(mode=BatchMode.OCR_ONLY, language=SupportedLanguage.SPANISH)
    assert (
        BatchExecutionOptions.from_config_dict(BatchMode.OCR_ONLY, with_lang.to_config_dict())
        == with_lang
    )


def test_batch_orm_mappers_round_trip() -> None:
    now = datetime(2026, 12, 25, 15, 0, tzinfo=UTC)
    page = ChapterPage(
        id=uuid4(),
        chapter_id=uuid4(),
        source_image_id=uuid4(),
        page_number=1,
        original_filename="1.webp",
        source_kind=ImportSourceKind.DIRECTORY,
        is_duplicate=False,
        created_at=now,
    )
    assert chapter_page_from_orm(chapter_page_to_orm(page)) == page

    job = BatchJob(
        id=uuid4(),
        project_id=uuid4(),
        chapter_id=page.chapter_id,
        mode=BatchMode.SEGMENT_DIALOGUE_OCR,
        status=BatchJobStatus.PARTIAL,
        config_json={"language": "es"},
        total_pages=3,
        processed_pages=3,
        succeeded_pages=2,
        failed_pages=1,
        created_at=now,
        updated_at=now,
    )
    assert batch_job_from_orm(batch_job_to_orm(job)) == job

    item = BatchJobItem(
        id=uuid4(),
        job_id=job.id,
        chapter_page_id=page.id,
        source_image_id=page.source_image_id,
        page_number=1,
        status=BatchItemStatus.COMPLETED,
        attempts=1,
        processing_run_id=uuid4(),
        duration_ms=250,
        updated_at=now,
    )
    assert batch_item_from_orm(batch_item_to_orm(item)) == item
