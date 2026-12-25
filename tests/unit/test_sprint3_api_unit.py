from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from manhwa_ocr.domain.models import (
    ReviewedBBox,
    ReviewedPanel,
    ReviewedRegion,
    TextClassification,
)
from manhwa_ocr.interfaces.api import create_app
from manhwa_ocr.interfaces.api.deps import ApiContainer


def test_reviewed_bbox_and_region_validation() -> None:
    with pytest.raises(ValueError, match="x2 > x1"):
        ReviewedBBox(x1=50, y1=10, x2=50, y2=40)
    with pytest.raises(ValueError, match="y2 > y1"):
        ReviewedBBox(x1=10, y1=40, x2=50, y2=20)
    region = ReviewedRegion(
        id="reg_1",
        reading_order=1,
        original_text="Hola",
        corrected_text="Hola mundo",
        classification=TextClassification.DIALOGUE,
        bbox=ReviewedBBox(x1=10, y1=20, x2=120, y2=80),
        confidence=0.72,
        requires_review=True,
    )
    panel = ReviewedPanel(
        id="panel_1",
        reading_order=1,
        bbox=ReviewedBBox(x1=0, y1=0, x2=300, y2=400),
    )
    assert region.classification == TextClassification.DIALOGUE
    assert panel.deleted is False


def test_api_rejects_disallowed_origin_on_mutations(tmp_path: Path) -> None:
    mock_engine = MagicMock()
    app = create_app(engine=mock_engine, storage_root=tmp_path)
    with TestClient(app) as client:
        resp = client.post(
            "/api/v1/projects",
            json={"name": "Bad Origin", "slug": "bad-origin"},
            headers={"Origin": "https://evil.example.com"},
        )
        assert resp.status_code == 403
        assert resp.json()["error"]["code"] == "forbidden_origin"

        openapi = client.get("/api/v1/openapi.json")
        assert openapi.status_code == 200
        paths = openapi.json()["paths"]
        assert "/api/v1/health" in paths
        assert "/api/v1/projects" in paths
        assert "/api/v1/jobs" in paths
        assert "/api/v1/pages/{chapter_page_id}/review" in paths


def test_api_container_blocks_storage_root_escape(tmp_path: Path) -> None:
    storage = tmp_path / "storage"
    storage.mkdir()
    outside = tmp_path / "secret.png"
    outside.write_bytes(b"secret")
    container = ApiContainer(
        engine=MagicMock(),
        uow_factory=MagicMock(),
        storage_root=storage,
    )
    with pytest.raises(Exception, match="traversal|escapes|STORAGE_ROOT"):
        container.resolve_safe_storage_file("../secret.png")
