from __future__ import annotations

import json
import random
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

INDEPENDENT_ROOT = (
    Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "segmentation_independent"
)
WINDOWS_FONTS_DIR = Path("C:/Windows/Fonts")


@dataclass(frozen=True)
class IndependentPanelGT:
    bbox: list[int]
    reading_order: int
    category: str


@dataclass(frozen=True)
class IndependentDialogueGT:
    bbox: list[int]
    kind: str
    closed: bool


@dataclass(frozen=True)
class IndependentTextGT:
    region_id: str
    bbox: list[int]
    text: str
    expected_panel_order: int | None
    status: str = "assigned"


@dataclass(frozen=True)
class IndependentFixture:
    filename: str
    category: str
    image_format: str
    width: int
    height: int
    reading_order: str
    language: str
    panels: list[IndependentPanelGT] = field(default_factory=list)
    dialogues: list[IndependentDialogueGT] = field(default_factory=list)
    texts: list[IndependentTextGT] = field(default_factory=list)


def _load_font(candidates: tuple[str, ...], size: int) -> ImageFont.FreeTypeFont:
    for name in candidates:
        path = WINDOWS_FONTS_DIR / name
        if path.exists():
            return ImageFont.truetype(str(path), size=size)
    return ImageFont.load_default()


def _complex_background(
    draw: ImageDraw.ImageDraw,
    bbox: tuple[int, int, int, int],
    seed: int,
    palette: tuple[tuple[int, int, int], ...],
) -> None:
    x1, y1, x2, y2 = bbox
    rng = random.Random(seed)
    draw.rectangle([x1, y1, x2 - 1, y2 - 1], fill=palette[0])
    for _ in range(18):
        color = rng.choice(palette)
        shape = rng.choice(("line", "poly", "ellipse"))
        if shape == "line":
            draw.line(
                [
                    (rng.randint(x1, x2 - 1), rng.randint(y1, y2 - 1)),
                    (rng.randint(x1, x2 - 1), rng.randint(y1, y2 - 1)),
                ],
                fill=color,
                width=rng.randint(2, 6),
            )
        elif shape == "poly":
            pts = [(rng.randint(x1, x2 - 1), rng.randint(y1, y2 - 1)) for _ in range(3)]
            draw.polygon(pts, fill=color)
        else:
            ex1 = rng.randint(x1, max(x1 + 1, x2 - 40))
            ey1 = rng.randint(y1, max(y1 + 1, y2 - 40))
            draw.ellipse([ex1, ey1, min(x2 - 1, ex1 + 60), min(y2 - 1, ey1 + 45)], fill=color)


def _draw_broken_oval(
    draw: ImageDraw.ImageDraw,
    bbox: tuple[int, int, int, int],
    text: str,
    font: ImageFont.FreeTypeFont,
) -> list[int]:
    x1, y1, x2, y2 = bbox
    draw.ellipse([x1, y1, x2 - 1, y2 - 1], fill=(252, 250, 245))
    for start, end in ((15, 78), (105, 165), (195, 255), (288, 345)):
        draw.arc([x1, y1, x2 - 1, y2 - 1], start=start, end=end, fill=(28, 24, 24), width=3)
    tb = draw.textbbox((0, 0), text, font=font)
    tx = x1 + ((x2 - x1) - (tb[2] - tb[0])) // 2
    ty = y1 + ((y2 - y1) - (tb[3] - tb[1])) // 2
    draw.text((tx, ty), text, fill=(18, 18, 18), font=font)
    ab = draw.textbbox((tx, ty), text, font=font)
    return [ab[0], ab[1], ab[2], ab[3]]


def _draw_solid_oval(
    draw: ImageDraw.ImageDraw,
    bbox: tuple[int, int, int, int],
    text: str,
    font: ImageFont.FreeTypeFont,
) -> list[int]:
    x1, y1, x2, y2 = bbox
    draw.ellipse([x1, y1, x2 - 1, y2 - 1], fill=(255, 255, 255), outline=(22, 22, 22), width=3)
    tb = draw.textbbox((0, 0), text, font=font)
    tx = x1 + ((x2 - x1) - (tb[2] - tb[0])) // 2
    ty = y1 + ((y2 - y1) - (tb[3] - tb[1])) // 2
    draw.text((tx, ty), text, fill=(12, 12, 12), font=font)
    ab = draw.textbbox((tx, ty), text, font=font)
    return [ab[0], ab[1], ab[2], ab[3]]


def _save(image: Image.Image, path: Path, fmt: str) -> None:
    kwargs = {"quality": 92} if fmt in {"WEBP", "JPEG"} else {}
    image.save(path, format=fmt, **kwargs)


def generate_all(output_root: Path = INDEPENDENT_ROOT) -> Path:
    output_root.mkdir(parents=True, exist_ok=True)
    font = _load_font(("georgia.ttf", "calibri.ttf", "segoeui.ttf"), 22)
    font_small = _load_font(("tahoma.ttf", "calibri.ttf"), 20)
    palette_warm = ((120, 88, 72), (168, 120, 90), (88, 60, 52), (205, 165, 125))
    palette_cool = ((62, 78, 108), (94, 118, 148), (44, 54, 78), (150, 175, 198))
    palette_forest = ((58, 86, 66), (92, 128, 94), (40, 62, 48), (146, 178, 134))

    records: list[dict[str, object]] = []

    def add(meta: IndependentFixture, draw_fn) -> None:
        img = Image.new("RGB", (meta.width, meta.height), color=(248, 246, 242))
        draw = ImageDraw.Draw(img)
        draw_fn(img, draw, meta)
        _save(img, output_root / meta.filename, meta.image_format)
        records.append(
            {
                "filename": meta.filename,
                "category": meta.category,
                "format": meta.image_format,
                "width": meta.width,
                "height": meta.height,
                "reading_order": meta.reading_order,
                "language": meta.language,
                "panels": [
                    {"bbox": p.bbox, "reading_order": p.reading_order, "category": p.category}
                    for p in meta.panels
                ],
                "dialogues": [
                    {"bbox": d.bbox, "kind": d.kind, "closed": d.closed} for d in meta.dialogues
                ],
                "texts": [
                    {
                        "region_id": t.region_id,
                        "bbox": t.bbox,
                        "text": t.text,
                        "expected_panel_order": t.expected_panel_order,
                        "status": t.status,
                    }
                    for t in meta.texts
                ],
            }
        )

    for idx in range(1, 4):
        p1, p2 = [40, 40, 740, 420], [40, 480, 740, 860]
        m = IndependentFixture(
            filename=f"ind_broken_balloon_{idx:02d}.png",
            category="broken_contour_balloon",
            image_format="PNG",
            width=780,
            height=900,
            reading_order="ltr",
            language="es",
            panels=[
                IndependentPanelGT(p1, 1, "bordered"),
                IndependentPanelGT(p2, 2, "bordered"),
            ],
        )

        def draw_broken(_i, draw, meta, seed=300 + idx, b1=p1, b2=p2):
            _complex_background(draw, tuple(b1), seed, palette_warm)
            draw.rectangle([b1[0], b1[1], b1[2] - 1, b1[3] - 1], outline=(25, 25, 25), width=4)
            d1 = [90, 90, 380, 210]
            tb1 = _draw_broken_oval(draw, tuple(d1), "Espera aqui", font)
            meta.dialogues.append(IndependentDialogueGT(d1, "oval_balloon", closed=False))
            meta.texts.append(IndependentTextGT("gt_001", tb1, "Espera aqui", 1))

            _complex_background(draw, tuple(b2), seed + 5, palette_cool)
            draw.rectangle([b2[0], b2[1], b2[2] - 1, b2[3] - 1], outline=(25, 25, 25), width=4)
            d2 = [340, 560, 660, 690]
            tb2 = _draw_broken_oval(draw, tuple(d2), "No puedo ver", font)
            meta.dialogues.append(IndependentDialogueGT(d2, "oval_balloon", closed=False))
            meta.texts.append(IndependentTextGT("gt_002", tb2, "No puedo ver", 2))

        add(m, draw_broken)

    for idx in range(1, 3):
        p1, p2 = [45, 45, 735, 415], [45, 465, 735, 835]
        m = IndependentFixture(
            filename=f"ind_crossing_balloon_{idx:02d}.webp",
            category="crossing_balloon",
            image_format="WEBP",
            width=780,
            height=880,
            reading_order="ltr",
            language="en",
            panels=[
                IndependentPanelGT(p1, 1, "bordered"),
                IndependentPanelGT(p2, 2, "bordered"),
            ],
        )

        def draw_cross(_i, draw, meta, seed=400 + idx, b1=p1, b2=p2):
            _complex_background(draw, tuple(b1), seed, palette_forest)
            draw.rectangle([b1[0], b1[1], b1[2] - 1, b1[3] - 1], outline=(18, 18, 18), width=4)
            _complex_background(draw, tuple(b2), seed + 3, palette_warm)
            draw.rectangle([b2[0], b2[1], b2[2] - 1, b2[3] - 1], outline=(18, 18, 18), width=4)
            cross = [240, 360, 540, 520]
            tb = _draw_solid_oval(draw, tuple(cross), "Stop right there", font)
            meta.dialogues.append(IndependentDialogueGT(cross, "oval_balloon", closed=True))
            meta.texts.append(
                IndependentTextGT("gt_001", tb, "Stop right there", None, "ambiguous")
            )

        add(m, draw_cross)

    for idx in range(1, 4):
        p1, p2 = [35, 35, 765, 410], [35, 470, 765, 845]
        m = IndependentFixture(
            filename=f"ind_complex_bg_{idx:02d}.jpg",
            category="complex_bg",
            image_format="JPEG",
            width=800,
            height=880,
            reading_order="ltr",
            language="en",
            panels=[
                IndependentPanelGT(p1, 1, "bordered"),
                IndependentPanelGT(p2, 2, "bordered"),
            ],
        )

        def draw_complex(_i, draw, meta, seed=500 + idx, b1=p1, b2=p2):
            _complex_background(draw, tuple(b1), seed, palette_warm)
            draw.rectangle([b1[0], b1[1], b1[2] - 1, b1[3] - 1], outline=(15, 15, 15), width=4)
            d1 = [80, 95, 390, 215]
            tb1 = _draw_solid_oval(draw, tuple(d1), "Watch out", font)
            meta.dialogues.append(IndependentDialogueGT(d1, "oval_balloon", closed=True))
            meta.texts.append(IndependentTextGT("gt_001", tb1, "Watch out", 1))

            _complex_background(draw, tuple(b2), seed + 7, palette_cool)
            draw.rectangle([b2[0], b2[1], b2[2] - 1, b2[3] - 1], outline=(15, 15, 15), width=4)
            d2 = [400, 560, 710, 680]
            tb2 = _draw_solid_oval(draw, tuple(d2), "Behind you", font)
            meta.dialogues.append(IndependentDialogueGT(d2, "oval_balloon", closed=True))
            meta.texts.append(IndependentTextGT("gt_002", tb2, "Behind you", 2))

        add(m, draw_complex)

    for idx in range(1, 3):
        m = IndependentFixture(
            filename=f"ind_irregular_sep_{idx:02d}.png",
            category="irregular_separator",
            image_format="PNG",
            width=800,
            height=900,
            reading_order="ltr",
            language="es",
            panels=[
                IndependentPanelGT([40, 40, 760, 420], 1, "irregular"),
                IndependentPanelGT([40, 450, 760, 860], 2, "irregular"),
            ],
        )

        def draw_irreg(_i, draw, _meta, seed=600 + idx):
            _complex_background(draw, (40, 40, 760, 420), seed, palette_cool)
            _complex_background(draw, (40, 450, 760, 860), seed + 9, palette_forest)
            draw.polygon([(35, 395), (765, 445), (765, 475), (35, 425)], fill=(248, 246, 242))
            draw.line([(35, 395), (765, 445)], fill=(20, 20, 20), width=3)
            draw.line([(35, 425), (765, 475)], fill=(20, 20, 20), width=3)

        add(m, draw_irreg)

    for idx in range(1, 3):
        p_bg = [40, 40, 760, 820]
        p_inset = [400, 470, 730, 790]
        m = IndependentFixture(
            filename=f"ind_overlapping_panels_{idx:02d}.png",
            category="overlapping_panels",
            image_format="PNG",
            width=800,
            height=860,
            reading_order="ltr",
            language="en",
            panels=[
                IndependentPanelGT(p_bg, 1, "overlapping"),
                IndependentPanelGT(p_inset, 2, "overlapping"),
            ],
        )

        def draw_overlap(_i, draw, meta, seed=700 + idx, bg=p_bg, inset=p_inset):
            _complex_background(draw, tuple(bg), seed, palette_cool)
            draw.rectangle(
                [bg[0], bg[1], bg[2] - 1, bg[3] - 1], outline=(15, 15, 15), width=4
            )
            _complex_background(draw, tuple(inset), seed + 4, palette_warm)
            draw.rectangle(
                [inset[0] - 6, inset[1] - 6, inset[2] + 5, inset[3] + 5],
                outline=(250, 250, 250),
                width=6,
            )
            draw.rectangle(
                [inset[0], inset[1], inset[2] - 1, inset[3] - 1],
                outline=(15, 15, 15),
                width=4,
            )
            d1 = [90, 110, 380, 230]
            tb1 = _draw_solid_oval(draw, tuple(d1), "Hold the line", font_small)
            meta.dialogues.append(IndependentDialogueGT(d1, "oval_balloon", closed=True))
            meta.texts.append(IndependentTextGT("gt_001", tb1, "Hold the line", 1))

        add(m, draw_overlap)

    for idx in range(1, 3):
        p1, p2 = [40, 40, 760, 420], [40, 480, 760, 860]
        m = IndependentFixture(
            filename=f"ind_repeated_dialogue_{idx:02d}.png",
            category="repeated_dialogue",
            image_format="PNG",
            width=800,
            height=900,
            reading_order="ltr",
            language="es",
            panels=[
                IndependentPanelGT(p1, 1, "bordered"),
                IndependentPanelGT(p2, 2, "bordered"),
            ],
        )

        def draw_repeat(_i, draw, meta, seed=800 + idx, b1=p1, b2=p2):
            _complex_background(draw, tuple(b1), seed, palette_forest)
            draw.rectangle([b1[0], b1[1], b1[2] - 1, b1[3] - 1], outline=(20, 20, 20), width=4)
            d1 = [80, 90, 320, 190]
            tb1 = _draw_solid_oval(draw, tuple(d1), "Silencio", font)
            d2 = [430, 230, 670, 330]
            tb2 = _draw_solid_oval(draw, tuple(d2), "Silencio", font)
            meta.dialogues.extend(
                [
                    IndependentDialogueGT(d1, "oval_balloon", closed=True),
                    IndependentDialogueGT(d2, "oval_balloon", closed=True),
                ]
            )
            _complex_background(draw, tuple(b2), seed + 6, palette_warm)
            draw.rectangle([b2[0], b2[1], b2[2] - 1, b2[3] - 1], outline=(20, 20, 20), width=4)
            d3 = [220, 560, 470, 670]
            tb3 = _draw_solid_oval(draw, tuple(d3), "Silencio", font)
            meta.dialogues.append(IndependentDialogueGT(d3, "oval_balloon", closed=True))
            meta.texts.extend(
                [
                    IndependentTextGT("gt_001", tb1, "Silencio", 1),
                    IndependentTextGT("gt_002", tb2, "Silencio", 1),
                    IndependentTextGT("gt_003", tb3, "Silencio", 2),
                ]
            )

        add(m, draw_repeat)

    for idx in range(1, 3):
        p1, p2 = [40, 40, 760, 420], [40, 480, 760, 860]
        m = IndependentFixture(
            filename=f"ind_no_balloons_{idx:02d}.webp",
            category="no_balloons",
            image_format="WEBP",
            width=800,
            height=900,
            reading_order="ltr",
            language="en",
            panels=[
                IndependentPanelGT(p1, 1, "bordered"),
                IndependentPanelGT(p2, 2, "bordered"),
            ],
        )

        def draw_no_balloon(_i, draw, _meta, seed=900 + idx, b1=p1, b2=p2):
            _complex_background(draw, tuple(b1), seed, palette_cool)
            draw.rectangle([b1[0], b1[1], b1[2] - 1, b1[3] - 1], outline=(20, 20, 20), width=4)
            _complex_background(draw, tuple(b2), seed + 2, palette_forest)
            draw.rectangle([b2[0], b2[1], b2[2] - 1, b2[3] - 1], outline=(20, 20, 20), width=4)

        add(m, draw_no_balloon)

    manifest_path = output_root / "manifest.json"
    manifest_path.write_text(
        json.dumps(records, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return manifest_path


if __name__ == "__main__":
    path = generate_all()
    count = len(json.loads(path.read_text(encoding="utf-8")))
    print(f"Generated {count} independent evaluation fixtures at {path}")
