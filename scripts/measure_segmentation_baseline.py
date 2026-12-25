from __future__ import annotations

import json
import time
import tracemalloc
from dataclasses import dataclass
from pathlib import Path

from manhwa_ocr.domain.models import (
    AssociationStatus,
    BoundingBox,
    ReadingDirection,
    TextRegion,
)
from manhwa_ocr.infrastructure.imaging import PillowImageReader
from manhwa_ocr.infrastructure.segmentation import (
    DefaultPanelReadingOrderResolver,
    GeometricTextRegionAssociator,
    HeuristicDialogueCandidateDetector,
    OpenCvPanelDetector,
)

ROOT = Path(__file__).resolve().parent.parent
FIXTURES_ROOT = ROOT / "tests" / "fixtures" / "segmentation"
DEFAULT_OUTPUT = ROOT / "workspace" / "output" / "segmentation_baseline"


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
    acc: MatchSummary, matched: list[tuple[int, int, float]], un_gt: list[int], un_pred: list[int]
) -> None:
    acc.tp += len(matched)
    acc.fn += len(un_gt)
    acc.fp += len(un_pred)
    acc.ious.extend(score for _, _, score in matched)


def _gt_text_to_regions(gt_texts: list[dict]) -> list[TextRegion]:
    regions: list[TextRegion] = []
    for idx, entry in enumerate(gt_texts, start=1):
        x1, y1, x2, y2 = entry["bbox"]
        regions.append(
            TextRegion(
                id=f"region_{idx:03d}",
                text=entry["text"],
                confidence=0.98,
                polygon=[[x1, y1], [x2 - 1, y1], [x2 - 1, y2 - 1], [x1, y2 - 1]],
                reading_order=idx,
                type="unclassified",
                speaker_id=None,
                requires_review=False,
            )
        )
    return regions


def run_benchmark(output_dir: Path = DEFAULT_OUTPUT) -> dict[str, object]:
    manifest = json.loads((FIXTURES_ROOT / "manifest.json").read_text(encoding="utf-8"))
    reader = PillowImageReader()
    detector = OpenCvPanelDetector()
    order_resolver = DefaultPanelReadingOrderResolver()
    dialogue_detector = HeuristicDialogueCandidateDetector()
    associator = GeometricTextRegionAssociator()

    buckets: dict[str, MatchSummary] = {
        "bordered_all": MatchSummary(),
        "bordered_eval": MatchSummary(),
        "bordered_dev": MatchSummary(),
        "frameless": MatchSummary(),
        "ambiguous": MatchSummary(),
        "tall_strip": MatchSummary(),
    }
    dialogue_summary = MatchSummary()
    dialogue_eval_summary = MatchSummary()

    order_cases_total = 0
    order_cases_exact = 0
    assoc_total = 0
    assoc_correct = 0
    oob_violations = 0
    per_fixture: list[dict[str, object]] = []

    for item in manifest:
        if item["expect_corrupt"]:
            continue
        path = FIXTURES_ROOT / item["split"] / item["filename"]
        direction = ReadingDirection(item["reading_order"])
        tracemalloc.start()
        t0 = time.perf_counter()
        loaded = reader.read(path)
        detection = detector.detect(loaded)
        ordered = order_resolver.resolve(detection.panels, direction)
        dialogues = dialogue_detector.detect(loaded, ordered)
        regions = _gt_text_to_regions(item["texts"])
        associations = associator.associate(ordered, regions, dialogues, direction)
        elapsed_ms = round((time.perf_counter() - t0) * 1000)
        _, peak_bytes = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        peak_mb = round(peak_bytes / (1024.0 * 1024.0), 2)

        for panel in ordered:
            b = panel.bbox
            if not (0 <= b.x1 < b.x2 <= loaded.width and 0 <= b.y1 < b.y2 <= loaded.height):
                oob_violations += 1

        gt_panel_boxes = [
            BoundingBox(x1=p["bbox"][0], y1=p["bbox"][1], x2=p["bbox"][2], y2=p["bbox"][3])
            for p in item["panels"]
        ]
        pred_panel_boxes = [p.bbox for p in ordered]
        p_matched, p_fn, p_fp = match_one_to_one(
            gt_panel_boxes, pred_panel_boxes, iou_threshold=0.50
        )

        cat = item["category"]
        if cat in {"bordered", "dialogue_mixed", "outside_text", "tall_strip"}:
            _merge(buckets["bordered_all"], p_matched, p_fn, p_fp)
            if item["split"] == "eval":
                _merge(buckets["bordered_eval"], p_matched, p_fn, p_fp)
            else:
                _merge(buckets["bordered_dev"], p_matched, p_fn, p_fp)
        if cat == "frameless":
            _merge(buckets["frameless"], p_matched, p_fn, p_fp)
        if cat == "ambiguous":
            _merge(buckets["ambiguous"], p_matched, p_fn, p_fp)
        if cat == "tall_strip":
            _merge(buckets["tall_strip"], p_matched, p_fn, p_fp)

        gt_order_to_pred_order: dict[int, int] = {}
        order_ok: bool | None = None
        if len(gt_panel_boxes) >= 1 and cat in {
            "bordered",
            "dialogue_mixed",
            "outside_text",
            "tall_strip",
        }:
            order_cases_total += 1
            for gi, pi, _ in p_matched:
                gt_order_to_pred_order[item["panels"][gi]["reading_order"]] = ordered[
                    pi
                ].reading_order
            if len(p_matched) == len(gt_panel_boxes) and len(p_fp) == 0:
                order_ok = all(gt_k == pred_v for gt_k, pred_v in gt_order_to_pred_order.items())
            else:
                order_ok = False
            if order_ok:
                order_cases_exact += 1

        gt_diag_boxes = [
            BoundingBox(x1=d["bbox"][0], y1=d["bbox"][1], x2=d["bbox"][2], y2=d["bbox"][3])
            for d in item["dialogues"]
            if d["closed"]
        ]
        pred_diag_boxes = [d.bbox for d in dialogues]
        d_matched, d_fn, d_fp = match_one_to_one(gt_diag_boxes, pred_diag_boxes, iou_threshold=0.50)
        if gt_diag_boxes or pred_diag_boxes:
            _merge(dialogue_summary, d_matched, d_fn, d_fp)
            if item["split"] == "eval":
                _merge(dialogue_eval_summary, d_matched, d_fn, d_fp)

        panel_id_to_order = {p.id: p.reading_order for p in ordered}
        assoc_by_region_id = {a.region_id: a for a in associations}
        fixture_assoc_correct = 0
        for gt_idx, gt_t in enumerate(item["texts"], start=1):
            assoc_total += 1
            region_id = gt_t.get("region_id", f"region_{gt_idx:03d}")
            pred_assoc = assoc_by_region_id.get(region_id)
            if pred_assoc is None:
                continue
            expected_status = gt_t["status"]
            expected_panel_order = gt_t["expected_panel_order"]
            if expected_status == "unassigned":
                if (
                    pred_assoc.status == AssociationStatus.UNASSIGNED
                    and pred_assoc.panel_id is None
                ):
                    assoc_correct += 1
                    fixture_assoc_correct += 1
            else:
                pred_order = (
                    panel_id_to_order.get(pred_assoc.panel_id) if pred_assoc.panel_id else None
                )
                mapped_expected = gt_order_to_pred_order.get(expected_panel_order)
                if (
                    pred_assoc.status == AssociationStatus.ASSIGNED
                    and pred_order is not None
                    and pred_order == mapped_expected
                ):
                    assoc_correct += 1
                    fixture_assoc_correct += 1

        per_fixture.append(
            {
                "filename": item["filename"],
                "split": item["split"],
                "category": cat,
                "size": f"{loaded.width}x{loaded.height}",
                "gt_panels": len(gt_panel_boxes),
                "pred_panels": len(pred_panel_boxes),
                "panel_tp": len(p_matched),
                "panel_fp": len(p_fp),
                "panel_fn": len(p_fn),
                "panel_mean_iou": round(sum(s for _, _, s in p_matched) / len(p_matched), 4)
                if p_matched
                else 0.0,
                "is_ambiguous": detection.is_ambiguous,
                "order_exact": order_ok,
                "gt_dialogues": len(gt_diag_boxes),
                "pred_dialogues": len(pred_diag_boxes),
                "diag_tp": len(d_matched),
                "diag_fp": len(d_fp),
                "diag_fn": len(d_fn),
                "text_assoc": f"{fixture_assoc_correct}/{len(item['texts'])}",
                "processing_time_ms": elapsed_ms,
                "peak_memory_mb": peak_mb,
            }
        )

    summary = {
        "iou_threshold": 0.50,
        "oob_violations": oob_violations,
        "panels": {k: v.to_dict() for k, v in buckets.items()},
        "dialogues_closed_all": dialogue_summary.to_dict(),
        "dialogues_closed_eval": dialogue_eval_summary.to_dict(),
        "reading_order_accuracy": {
            "exact": order_cases_exact,
            "total": order_cases_total,
            "ratio": round(order_cases_exact / order_cases_total, 4)
            if order_cases_total > 0
            else 1.0,
        },
        "text_association_accuracy": {
            "correct": assoc_correct,
            "total": assoc_total,
            "ratio": round(assoc_correct / assoc_total, 4) if assoc_total > 0 else 1.0,
        },
        "fixtures": per_fixture,
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / "segmentation_metrics.json"
    report_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return summary


if __name__ == "__main__":
    result = run_benchmark()
    print("=== PANEL METRICS ===")
    for name, metrics in result["panels"].items():
        print(f"  {name}: {metrics}")
    print(f"=== DIALOGUE (CLOSED, ALL) === {result['dialogues_closed_all']}")
    print(f"=== DIALOGUE (CLOSED, EVAL) === {result['dialogues_closed_eval']}")
    print(f"=== READING ORDER === {result['reading_order_accuracy']}")
    print(f"=== TEXT ASSOCIATION === {result['text_association_accuracy']}")
    print(f"=== OOB VIOLATIONS === {result['oob_violations']}")
