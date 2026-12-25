from __future__ import annotations

import io
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from PIL import Image, ImageDraw

from manhwa_ocr.domain.models import (
    BatchItemStatus,
    BatchJob,
    BatchJobItem,
    BatchJobStatus,
    BatchMode,
    InvalidImageError,
    ZipSecurityLimits,
)
from manhwa_ocr.infrastructure.database.batch_repositories import (
    batch_item_from_orm,
    batch_item_to_orm,
    batch_job_from_orm,
    batch_job_to_orm,
)
from manhwa_ocr.infrastructure.imaging import SafeZipArchiveExtractor


def _png_bytes(color: tuple[int, int, int]) -> bytes:
    img = Image.new("RGB", (64, 64), color=color)
    draw = ImageDraw.Draw(img)
    draw.rectangle([8, 8, 55, 55], outline=(20, 20, 20), width=2)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_zip_rejects_exact_duplicate_and_case_colliding_entries(tmp_path: Path) -> None:
    dup_zip = tmp_path / "dup.zip"
    with zipfile.ZipFile(dup_zip, "w") as zf:
        zf.writestr("1.png", _png_bytes((10, 20, 30)))
        with pytest.warns(UserWarning, match="Duplicate name"):
            zf.writestr("1.png", _png_bytes((40, 50, 60)))
    with pytest.raises(InvalidImageError, match="duplicate or case-colliding"):
        SafeZipArchiveExtractor().extract_images(dup_zip, tmp_path / "out1", ZipSecurityLimits())

    case_zip = tmp_path / "case.zip"
    with zipfile.ZipFile(case_zip, "w") as zf:
        zf.writestr("page/1.png", _png_bytes((10, 20, 30)))
        zf.writestr("page\\1.PNG", _png_bytes((40, 50, 60)))
    with pytest.raises(InvalidImageError, match="duplicate or case-colliding"):
        SafeZipArchiveExtractor().extract_images(case_zip, tmp_path / "out2", ZipSecurityLimits())

    dot_zip = tmp_path / "dot.zip"
    with zipfile.ZipFile(dot_zip, "w") as zf:
        zf.writestr("1.png", _png_bytes((10, 20, 30)))
        zf.writestr("./1.png", _png_bytes((40, 50, 60)))
    with pytest.raises(InvalidImageError, match="duplicate or case-colliding"):
        SafeZipArchiveExtractor().extract_images(dot_zip, tmp_path / "out3", ZipSecurityLimits())


@pytest.mark.parametrize(
    "bad_name",
    [
        "CON.png",
        "nul.webp",
        "sub/AUX/1.png",
        "COM1.jpg",
        "lpt9.png",
        "1.png.",
        "1.png ",
        "dir./1.png",
        "dir /1.png",
        "1.png:stream",
        "bad\x07.png",
    ],
)
def test_zip_rejects_windows_reserved_and_ambiguous_names(tmp_path: Path, bad_name: str) -> None:
    zip_path = tmp_path / "bad.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr(bad_name, _png_bytes((100, 100, 100)))
    with pytest.raises(InvalidImageError):
        SafeZipArchiveExtractor().extract_images(zip_path, tmp_path / "out", ZipSecurityLimits())


def test_zip_refuses_overwrite_existing_destination(tmp_path: Path) -> None:
    target = tmp_path / "target"
    target.mkdir()
    existing = target / "1.png"
    existing.write_bytes(b"original-content")

    zip_path = tmp_path / "ch.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("1.png", _png_bytes((10, 20, 30)))

    with pytest.raises(InvalidImageError, match="overwrite"):
        SafeZipArchiveExtractor().extract_images(zip_path, target, ZipSecurityLimits())
    assert existing.read_bytes() == b"original-content"


def test_batch_lease_fields_round_trip_through_orm_mappers() -> None:
    now = datetime(2026, 12, 25, 16, 0, tzinfo=UTC)
    expires = datetime(2026, 12, 25, 16, 1, tzinfo=UTC)
    job = BatchJob(
        id=uuid4(),
        project_id=uuid4(),
        chapter_id=uuid4(),
        mode=BatchMode.SEGMENT_ONLY,
        status=BatchJobStatus.RUNNING,
        config_json={},
        total_pages=2,
        worker_id="worker-1",
        lease_owner="worker-1",
        lease_expires_at=expires,
        heartbeat_at=now,
        owner_generation=3,
        started_at=now,
        created_at=now,
        updated_at=now,
    )
    assert batch_job_from_orm(batch_job_to_orm(job)) == job

    item = BatchJobItem(
        id=uuid4(),
        job_id=job.id,
        chapter_page_id=uuid4(),
        source_image_id=uuid4(),
        page_number=1,
        status=BatchItemStatus.RUNNING,
        attempts=2,
        processing_run_id=uuid4(),
        worker_id="worker-1",
        owner_generation=3,
        started_at=now,
        updated_at=now,
    )
    assert batch_item_from_orm(batch_item_to_orm(item)) == item
