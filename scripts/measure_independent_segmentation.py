from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path

from manhwa_ocr.domain.models import (
    AssociationStatus,
    BoundingBox,
    ReadingDirection,
    SupportedLanguage,
    TextRegion,
    normalize_polygon,
)
from manhwa_ocr.infrastructure.imaging import (
    AdaptiveImagePreprocessor,
    PillowImageReader,
    TopToBottomLeftToRightResolver,
)
from manhwa_ocr.infrastructure.imaging.memory_monitor import MemorySampler
from manhwa_ocr.infrastructure.ocr import PaddleOcrEngine
from manhwa_ocr.infrastructure.segmentation import (
    DefaultPanelReadingOrderResolver,
    GeometricTextRegionAssociator,
    HeuristicDialogueCandidateDetector,
    OpenCvPanelDetector,
)

ROOT = Path(__file__).resolve().parent.parent
INDEPENDENT_ROOT = ROOT / "tests" / "fixtures" / "segmentation_independent"
DEFAULT_OUTPUT = ROOT / "docs" / "evidence" / "sprint-01-1" / "independent_benchmark"


@dataclass
class MatchSummary:
    tp: int = 0
    fp: int = 0
    fn: int = 0
    ious: list[float] | None = None

    def __post_init__(self) -> None:
        if self.ious is None:
            self.ious = []

    @property
    def precision(self) -> float:
        denom = self.tp + self.fp
        return self.tp / denom if denom > 0 else 1.0

    @property
    def recall(self) -> float:
        denom = self.tp + self.fn
        return self.tp / denom if denom > 0 else 1.0

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return (2.0 * p * r / (p + r)) if (p + r) > 0 else 0.0

    @property
    def mean_iou(self) -> float:
        return sum(self.ious) / len(self.ious) if self.ious else 0.0

    def to_dict(self) -> dict[str, object]:
        return {
            "tp": self.tp,
            "fp": self.fp,
            "fn": self.fn,
            "precision": round(self.precision, 4),
            "recall": round(self.recall, 4),
            "f1": round(self.f1, 4),
            "mean_iou": round(self.mean_iou, 4),
        }


def match_one_to_one(
    gt_boxes: list[BoundingBox],
    pred_boxes: list[BoundingBox],
    iou_threshold: float = 0.50,
) -> tuple[list[tuple[int, int, float]], list[int], list[int]]:
    pairs: list[tuple[float, int, int]] = []
    for gi, gbox in enumerate(gt_boxes):
        for pi, pbox in enumerate(pred_boxes):
            score = gbox.iou(pbox)
            if score >= iou_threshold:
                pairs.append((score, gi, pi))
    pairs.sort(reverse=True)
    used_gt: set[int] = set()
    used_pred: set[int] = set()
    matched: list[tuple[int, int, float]] = []
    for score, gi, pi in pairs:
        if gi in used_gt or pi in used_pred:
            continue
        used_gt.add(gi)
        used_pred.add(pi)
        matched.append((gi, pi, score))
    unmatched_gt = [i for i in range(len(gt_boxes)) if i not in used_gt]
    unmatched_pred = [i for i in range(len(pred_boxes)) if i not in used_pred]
    return matched, unmatched_gt, unmatched_pred


def _merge(
    acc: MatchSummary,
    matched: list[tuple[int, int, float]],
    un_gt: list[int],
    un_pred: list[int],
) -> None:
    acc.tp += len(matched)
    acc.fn += len(un_gt)
    acc.fp += len(un_pred)
    acc.ious.extend(score for _, _, score in matched)


def _gt_regions(texts: list[dict]) -> tuple[list[TextRegion], dict[str, dict]]:
    regions: list[TextRegion] = []
    gt_by_id: dict[str, dict] = {}
    for idx, entry in enumerate(texts, start=1):
        rid = f"region_{idx:03d}"
        x1, y1, x2, y2 = entry["bbox"]
        regions.append(
            TextRegion(
                id=rid,
                text=entry["text"],
                confidence=0.98,
                polygon=[[x1, y1], [x2 - 1, y1], [x2 - 1, y2 - 1], [x1, y2 - 1]],
                reading_order=idx,
                type="unclassified",
                speaker_id=None,
                requires_review=False,
            )
        )
        gt_by_id[rid] = entry
    return regions, gt_by_id


def run_independent_benchmark(output_dir: Path = DEFAULT_OUTPUT) -> dict[str, object]:
    manifest = json.loads((INDEPENDENT_ROOT / "manifest.json").read_text(encoding="utf-8"))
    reader = PillowImageReader()
    panel_detector = OpenCvPanelDetector()
    order_resolver = DefaultPanelReadingOrderResolver()
    dialogue_detector = HeuristicDialogueCandidateDetector()
    associator = GeometricTextRegionAssociator()
    preprocessor = AdaptiveImagePreprocessor()
    text_order_resolver = TopToBottomLeftToRightResolver()
    ocr_engine = PaddleOcrEngine(offline=True)

    panel_buckets = {
        "all": MatchSummary(),
        "bordered": MatchSummary(),
        "irregular_separator": MatchSummary(),
        "overlapping_panels": MatchSummary(),
    }
    dialogue_buckets = {
        "all": MatchSummary(),
        "closed": MatchSummary(),
        "broken_contour": MatchSummary(),
        "no_balloons_fp": MatchSummary(),
    }
    geom_assoc_correct = 0
    geom_assoc_total = 0
    ocr_assoc_correct = 0
    ocr_assoc_total = 0
    ocr_matched_gt = 0
    per_fixture: list[dict[str, object]] = []

    for item in manifest:
        path = INDEPENDENT_ROOT / item["filename"]
        direction = ReadingDirection(item["reading_order"])
        with MemorySampler() as sampler:
            t0 = time.perf_counter()
            loaded = reader.read(path)
            detection = panel_detector.detect(loaded)
            ordered = order_resolver.resolve(detection.panels, direction)
            dialogues = dialogue_detector.detect(loaded, ordered)
            gt_regs, gt_by_id = _gt_regions(item["texts"])
            geom_assocs = associator.associate(ordered, gt_regs, dialogues, direction)
            seg_ms = max(round((time.perf_counter() - t0) * 1000), 0)

        gt_panel_boxes = [
            BoundingBox(x1=p["bbox"][0], y1=p["bbox"][1], x2=p["bbox"][2], y2=p["bbox"][3])
            for p in item["panels"]
        ]
        pred_panel_boxes = [p.bbox for p in ordered]
        p_matched, p_fn, p_fp = match_one_to_one(gt_panel_boxes, pred_panel_boxes, 0.50)
        _merge(panel_buckets["all"], p_matched, p_fn, p_fp)
        cat = item["category"]
        if cat in {"irregular_separator", "overlapping_panels"}:
            _merge(panel_buckets[cat], p_matched, p_fn, p_fp)
        else:
            _merge(panel_buckets["bordered"], p_matched, p_fn, p_fp)

        gt_diag_all = [
            BoundingBox(x1=d["bbox"][0], y1=d["bbox"][1], x2=d["bbox"][2], y2=d["bbox"][3])
            for d in item["dialogues"]
        ]
        gt_diag_closed = [
            BoundingBox(x1=d["bbox"][0], y1=d["bbox"][1], x2=d["bbox"][2], y2=d["bbox"][3])
            for d in item["dialogues"]
            if d["closed"]
        ]
        gt_diag_broken = [
            BoundingBox(x1=d["bbox"][0], y1=d["bbox"][1], x2=d["bbox"][2], y2=d["bbox"][3])
            for d in item["dialogues"]
            if not d["closed"]
        ]
        pred_diag = [d.bbox for d in dialogues]
        da_m, da_fn, da_fp = match_one_to_one(gt_diag_all, pred_diag, 0.50)
        _merge(dialogue_buckets["all"], da_m, da_fn, da_fp)
        if cat == "no_balloons":
            _merge(dialogue_buckets["no_balloons_fp"], da_m, da_fn, da_fp)
        elif cat == "broken_contour_balloon":
            db_m, db_fn, db_fp = match_one_to_one(gt_diag_broken, pred_diag, 0.50)
            _merge(dialogue_buckets["broken_contour"], db_m, db_fn, db_fp)
        elif gt_diag_closed:
            dc_m, dc_fn, dc_fp = match_one_to_one(gt_diag_closed, pred_diag, 0.50)
            _merge(dialogue_buckets["closed"], dc_m, dc_fn, dc_fp)

        gt_order_to_pred = {
            item["panels"][gi]["reading_order"]: ordered[pi].reading_order
            for gi, pi, _ in p_matched
        }
        panel_id_to_order = {p.id: p.reading_order for p in ordered}
        geom_by_id = {a.region_id: a for a in geom_assocs}
        fx_geom_ok = 0
        for rid, gt_t in gt_by_id.items():
            geom_assoc_total += 1
            pred = geom_by_id.get(rid)
            if pred is None:
                continue
            if gt_t["status"] == "ambiguous":
                if pred.status == AssociationStatus.AMBIGUOUS and pred.requires_review:
                    geom_assoc_correct += 1
                    fx_geom_ok += 1
            elif gt_t["status"] == "unassigned":
                if pred.status == AssociationStatus.UNASSIGNED and pred.panel_id is None:
                    geom_assoc_correct += 1
                    fx_geom_ok += 1
            else:
                pred_order = panel_id_to_order.get(pred.panel_id) if pred.panel_id else None
                if pred.status == AssociationStatus.ASSIGNED and pred_order == gt_order_to_pred.get(
                    gt_t["expected_panel_order"]
                ):
                    geom_assoc_correct += 1
                    fx_geom_ok += 1

        fx_ocr_ok = 0
        fx_ocr_total = len(item["texts"])
        ocr_ms = 0
        if item["texts"]:
            t_ocr = time.perf_counter()
            prepared = preprocessor.prepare(loaded)
            raw_ocr = ocr_engine.recognize(
                prepared,
                language=SupportedLanguage(item["language"]),
                device="cpu",
            )
            tr = prepared.transform
            ocr_regions: list[TextRegion] = []
            for idx, det in enumerate(raw_ocr, start=1):
                txt = det.text.strip()
                if not txt or len(det.polygon) < 3:
                    continue
                poly = normalize_polygon(
                    det.polygon,
                    scale_x=tr.scale_x,
                    scale_y=tr.scale_y,
                    max_width=loaded.width,
                    max_height=loaded.height,
                    offset_x=tr.offset_x + det.offset_x,
                    offset_y=tr.offset_y + det.offset_y,
                )
                ocr_regions.append(
                    TextRegion(
                        id=f"region_{idx:03d}",
                        text=txt,
                        confidence=round(min(max(float(det.confidence), 0.0), 1.0), 4),
                        polygon=[[x, y] for x, y in poly],
                        reading_order=idx,
                        type="unclassified",
                        speaker_id=None,
                        requires_review=det.confidence < 0.80,
                    )
                )
            ocr_regions = [
                r.model_copy(update={"id": f"region_{i:03d}", "reading_order": i})
                for i, r in enumerate(text_order_resolver.resolve(ocr_regions), start=1)
            ]
            ocr_assocs = associator.associate(ordered, ocr_regions, dialogues, direction)
            ocr_ms = max(round((time.perf_counter() - t_ocr) * 1000), 0)

            gt_text_boxes = [
                BoundingBox(x1=t["bbox"][0], y1=t["bbox"][1], x2=t["bbox"][2], y2=t["bbox"][3])
                for t in item["texts"]
            ]
            ocr_boxes = [a.global_bbox for a in ocr_assocs]
            t_matched, _, _ = match_one_to_one(gt_text_boxes, ocr_boxes, 0.30)
            ocr_matched_gt += len(t_matched)
            ocr_assoc_total += fx_ocr_total
            for gi, pi, _ in t_matched:
                gt_t = item["texts"][gi]
                pred = ocr_assocs[pi]
                if gt_t["status"] == "ambiguous":
                    if pred.status == AssociationStatus.AMBIGUOUS and pred.requires_review:
                        ocr_assoc_correct += 1
                        fx_ocr_ok += 1
                elif gt_t["status"] == "unassigned":
                    if pred.status == AssociationStatus.UNASSIGNED and pred.panel_id is None:
                        ocr_assoc_correct += 1
                        fx_ocr_ok += 1
                else:
                    pred_order = panel_id_to_order.get(pred.panel_id) if pred.panel_id else None
                    if (
                        pred.status == AssociationStatus.ASSIGNED
                        and pred_order == gt_order_to_pred.get(gt_t["expected_panel_order"])
                    ):
                        ocr_assoc_correct += 1
                        fx_ocr_ok += 1

        per_fixture.append(
            {
                "filename": item["filename"],
                "category": cat,
                "size": f"{loaded.width}x{loaded.height}",
                "panels_tp_fp_fn": [len(p_matched), len(p_fp), len(p_fn)],
                "dialogues_tp_fp_fn": [len(da_m), len(da_fp), len(da_fn)],
                "geom_assoc": f"{fx_geom_ok}/{len(item['texts'])}",
                "ocr_assoc": f"{fx_ocr_ok}/{fx_ocr_total}",
                "seg_time_ms": seg_ms,
                "ocr_time_ms": ocr_ms,
                "peak_python_tracked_mb": sampler.snapshot.peak_python_tracked_mb,
                "peak_rss_mb": sampler.snapshot.peak_rss_mb,
                "rss_sampling_method": sampler.snapshot.rss_sampling_method,
            }
        )

    report = {
        "dataset": "segmentation_independent",
        "fixture_count": len(manifest),
        "detector_frozen": True,
        "panel_detection": {k: v.to_dict() for k, v in panel_buckets.items()},
        "dialogue_detection": {k: v.to_dict() for k, v in dialogue_buckets.items()},
        "geometric_association": {
            "correct": geom_assoc_correct,
            "total": geom_assoc_total,
            "ratio": round(geom_assoc_correct / geom_assoc_total, 4) if geom_assoc_total else 1.0,
        },
        "ocr_end_to_end_association": {
            "correct": ocr_assoc_correct,
            "ocr_matched_gt_regions": ocr_matched_gt,
            "total": ocr_assoc_total,
            "ratio": round(ocr_assoc_correct / ocr_assoc_total, 4) if ocr_assoc_total else 1.0,
        },
        "fixtures": per_fixture,
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "independent_metrics.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return report


if __name__ == "__main__":
    data = run_independent_benchmark()
    print("=== INDEPENDENT PANELS ===")
    for k, v in data["panel_detection"].items():
        print(f"  {k}: {v}")
    print("=== INDEPENDENT DIALOGUES ===")
    for k, v in data["dialogue_detection"].items():
        print(f"  {k}: {v}")
    print("=== GEOM ASSOC ===", data["geometric_association"])
    print("=== OCR E2E ASSOC ===", data["ocr_end_to_end_association"])
