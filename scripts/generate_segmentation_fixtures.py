from __future__ import annotations

import json
import random
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FIXTURES_ROOT = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "segmentation"
WINDOWS_FONTS_DIR = Path("C:/Windows/Fonts")


@dataclass(frozen=True)
class PanelGT:
    bbox: list[int]
    reading_order: int
    has_clear_border: bool = True
    category: str = "bordered"


@dataclass(frozen=True)
class DialogueGT:
    bbox: list[int]
    kind: str
    closed: bool = True


@dataclass(frozen=True)
class TextGT:
    bbox: list[int]
    text: str
    expected_panel_order: int | None
    status: str = "assigned"


@dataclass(frozen=True)
class FixtureMeta:
    filename: str
    split: str
    category: str
    image_format: str
    width: int
    height: int
    reading_order: str
    language: str
    panels: list[PanelGT] = field(default_factory=list)
    dialogues: list[DialogueGT] = field(default_factory=list)
    texts: list[TextGT] = field(default_factory=list)
    expect_corrupt: bool = False
    expect_ambiguous: bool = False
    is_tall_strip: bool = False


def _load_font(candidates: tuple[str, ...], size: int) -> ImageFont.FreeTypeFont:
    for name in candidates:
        path = WINDOWS_FONTS_DIR / name
        if path.exists():
            return ImageFont.truetype(str(path), size=size)
    return ImageFont.load_default()


def _fill_art_pattern(
    draw: ImageDraw.ImageDraw,
    bbox: tuple[int, int, int, int],
    base_rgb: tuple[int, int, int],
    accent_rgb: tuple[int, int, int],
    seed: int,
) -> None:
    x1, y1, x2, y2 = bbox
    rng = random.Random(seed)
    draw.rectangle([x1, y1, x2 - 1, y2 - 1], fill=base_rgb)
    w = x2 - x1
    h = y2 - y1
    for _ in range(max(4, (w * h) // 32000)):
        px1 = x1 + rng.randint(0, max(1, w // 2))
        py1 = y1 + rng.randint(0, max(1, h // 2))
        px2 = min(x2 - 1, px1 + rng.randint(max(12, w // 10), max(24, w // 2)))
        py2 = min(y2 - 1, py1 + rng.randint(max(12, h // 10), max(24, h // 2)))
        shade = tuple(min(255, max(0, c + rng.randint(-28, 28))) for c in accent_rgb)
        draw.rectangle([px1, py1, px2, py2], fill=shade)


def _draw_bordered_panel(
    draw: ImageDraw.ImageDraw,
    bbox: tuple[int, int, int, int],
    base_rgb: tuple[int, int, int],
    accent_rgb: tuple[int, int, int],
    border_rgb: tuple[int, int, int],
    seed: int,
    border_width: int = 4,
) -> None:
    _fill_art_pattern(draw, bbox, base_rgb, accent_rgb, seed)
    x1, y1, x2, y2 = bbox
    draw.rectangle([x1, y1, x2 - 1, y2 - 1], outline=border_rgb, width=border_width)


def _draw_oval_balloon(
    draw: ImageDraw.ImageDraw,
    bbox: tuple[int, int, int, int],
    text: str,
    font: ImageFont.FreeTypeFont,
) -> tuple[list[int], list[int]]:
    x1, y1, x2, y2 = bbox
    draw.ellipse([x1, y1, x2 - 1, y2 - 1], fill=(255, 255, 255), outline=(25, 25, 25), width=3)
    tb = draw.textbbox((0, 0), text, font=font)
    tw, th = tb[2] - tb[0], tb[3] - tb[1]
    tx = x1 + ((x2 - x1) - tw) // 2
    ty = y1 + ((y2 - y1) - th) // 2
    draw.text((tx, ty), text, fill=(15, 15, 15), font=font)
    actual_tb = draw.textbbox((tx, ty), text, font=font)
    return [x1, y1, x2, y2], [actual_tb[0], actual_tb[1], actual_tb[2], actual_tb[3]]


def _draw_rect_balloon(
    draw: ImageDraw.ImageDraw,
    bbox: tuple[int, int, int, int],
    text: str,
    font: ImageFont.FreeTypeFont,
    fill: tuple[int, int, int] = (255, 255, 255),
) -> tuple[list[int], list[int]]:
    x1, y1, x2, y2 = bbox
    draw.rectangle([x1, y1, x2 - 1, y2 - 1], fill=fill, outline=(20, 20, 20), width=3)
    tb = draw.textbbox((0, 0), text, font=font)
    tw, th = tb[2] - tb[0], tb[3] - tb[1]
    tx = x1 + ((x2 - x1) - tw) // 2
    ty = y1 + ((y2 - y1) - th) // 2
    draw.text((tx, ty), text, fill=(15, 15, 15), font=font)
    actual_tb = draw.textbbox((tx, ty), text, font=font)
    return [x1, y1, x2, y2], [actual_tb[0], actual_tb[1], actual_tb[2], actual_tb[3]]


def _save_image(image: Image.Image, path: Path, fmt: str) -> None:
    kwargs = {"quality": 95} if fmt in {"WEBP", "JPEG"} else {}
    image.save(path, format=fmt, **kwargs)


def _build_fixture(
    out_dir: Path,
    meta: FixtureMeta,
    drawer,
) -> dict[str, object]:
    path = out_dir / meta.filename
    if meta.expect_corrupt:
        path.write_bytes(b"corrupt-manhwa-fixture-bytes")
    else:
        image = Image.new("RGB", (meta.width, meta.height), color=(255, 255, 255))
        draw = ImageDraw.Draw(image)
        drawer(image, draw, meta)
        _save_image(image, path, meta.image_format)

    return {
        "filename": meta.filename,
        "split": meta.split,
        "category": meta.category,
        "format": meta.image_format,
        "width": meta.width,
        "height": meta.height,
        "reading_order": meta.reading_order,
        "language": meta.language,
        "expect_corrupt": meta.expect_corrupt,
        "expect_ambiguous": meta.expect_ambiguous,
        "is_tall_strip": meta.is_tall_strip,
        "panels": [
            {
                "bbox": p.bbox,
                "reading_order": p.reading_order,
                "has_clear_border": p.has_clear_border,
                "category": p.category,
            }
            for p in meta.panels
        ],
        "dialogues": [{"bbox": d.bbox, "kind": d.kind, "closed": d.closed} for d in meta.dialogues],
        "texts": [
            {
                "bbox": t.bbox,
                "text": t.text,
                "expected_panel_order": t.expected_panel_order,
                "status": t.status,
            }
            for t in meta.texts
        ],
    }


def generate_all(output_root: Path = FIXTURES_ROOT) -> Path:
    dev_dir = output_root / "dev"
    eval_dir = output_root / "eval"
    dev_dir.mkdir(parents=True, exist_ok=True)
    eval_dir.mkdir(parents=True, exist_ok=True)

    latin_font = _load_font(("arial.ttf", "segoeui.ttf"), 24)
    korean_font = _load_font(("malgun.ttf", "malgunbd.ttf"), 24)
    japan_font = _load_font(("YuGothM.ttc", "YuGothR.ttc"), 24)

    entries: list[dict[str, object]] = []

    def add(meta: FixtureMeta, drawer) -> None:
        target = dev_dir if meta.split == "dev" else eval_dir
        entries.append(_build_fixture(target, meta, drawer))

    def single_white(meta_name: str, split: str, fmt: str, seed: int) -> None:
        p = [40, 40, 760, 560]
        d_box = [120, 100, 480, 250]
        meta = FixtureMeta(
            filename=meta_name,
            split=split,
            category="bordered",
            image_format=fmt,
            width=800,
            height=600,
            reading_order="ltr",
            language="es",
            panels=[PanelGT(p, 1)],
            dialogues=[DialogueGT(d_box, "oval_balloon")],
        )

        def draw_fn(_img, draw, _m):
            _draw_bordered_panel(
                draw, tuple(p), (95, 115, 145), (125, 145, 180), (20, 20, 20), seed
            )
            _, tb = _draw_oval_balloon(draw, tuple(d_box), "Hola mundo", latin_font)
            meta.texts.append(TextGT(tb, "Hola mundo", 1))

        add(meta, draw_fn)

    single_white("dev_single_panel.png", "dev", "PNG", 1)
    single_white("eval_single_panel.webp", "eval", "WEBP", 101)

    def multi_vertical_white(
        name: str,
        split: str,
        fmt: str,
        boxes: list[list[int]],
        seed: int,
        lang: str = "es",
        texts: list[str] | None = None,
    ) -> None:
        font = korean_font if lang == "korean" else (japan_font if lang == "japan" else latin_font)
        msgs = texts or ["Primera viñeta", "Segunda viñeta", "Tercera viñeta"]
        meta = FixtureMeta(
            filename=name,
            split=split,
            category="bordered",
            image_format=fmt,
            width=800,
            height=max(b[3] for b in boxes) + 60,
            reading_order="ltr",
            language=lang,
            panels=[PanelGT(b, i) for i, b in enumerate(boxes, start=1)],
        )

        def draw_fn(_img, draw, _m):
            for i, b in enumerate(boxes):
                _draw_bordered_panel(
                    draw,
                    tuple(b),
                    (78 + i * 16, 98 + i * 12, 130 + i * 10),
                    (118 + i * 10, 128 + i * 8, 165),
                    (18, 18, 18),
                    seed + i,
                )
                d = [b[0] + 60, b[1] + 45, b[0] + 420, b[1] + 155]
                msg = msgs[i % len(msgs)]
                if i % 2 == 0:
                    _, tb = _draw_oval_balloon(draw, tuple(d), msg, font)
                    meta.dialogues.append(DialogueGT(d, "oval_balloon"))
                else:
                    _, tb = _draw_rect_balloon(draw, tuple(d), msg, font, fill=(215, 224, 240))
                    meta.dialogues.append(DialogueGT(d, "narration_box"))
                meta.texts.append(TextGT(tb, msg, i + 1))

        add(meta, draw_fn)

    multi_vertical_white(
        "dev_multi_vertical_white.png",
        "dev",
        "PNG",
        [[40, 40, 760, 420], [40, 480, 760, 860], [40, 920, 760, 1300]],
        2,
    )
    multi_vertical_white(
        "eval_multi_vertical_white.webp",
        "eval",
        "WEBP",
        [[40, 40, 760, 400], [40, 460, 760, 820], [40, 880, 760, 1260]],
        102,
    )

    multi_vertical_white(
        "dev_varied_sizes.jpg",
        "dev",
        "JPEG",
        [[40, 40, 760, 260], [40, 320, 760, 860], [40, 920, 760, 1180]],
        3,
        lang="en",
        texts=["Wake up now", "The city is changing fast", "Let us go"],
    )
    multi_vertical_white(
        "eval_varied_sizes.png",
        "eval",
        "PNG",
        [[40, 40, 760, 300], [40, 360, 760, 980], [40, 1040, 760, 1260]],
        103,
        lang="en",
        texts=["Hold on", "Something approaches from above", "Run fast"],
    )

    def black_gutter_panels(name: str, split: str, fmt: str, seed: int) -> None:
        boxes = [[40, 40, 760, 400], [40, 460, 760, 820], [40, 880, 760, 1240]]
        meta = FixtureMeta(
            filename=name,
            split=split,
            category="bordered",
            image_format=fmt,
            width=800,
            height=1300,
            reading_order="ltr",
            language="en",
            panels=[PanelGT(b, i) for i, b in enumerate(boxes, start=1)],
        )

        def draw_fn(_img, draw, _m):
            draw.rectangle([0, 0, 799, 1299], fill=(0, 0, 0))
            for i, b in enumerate(boxes):
                _draw_bordered_panel(
                    draw,
                    tuple(b),
                    (75, 85, 115),
                    (110, 125, 155),
                    (240, 240, 240),
                    seed + i,
                )
                d = [b[0] + 70, b[1] + 50, b[0] + 420, b[1] + 150]
                msg = f"Dark panel {i + 1}"
                _, tb = _draw_rect_balloon(draw, tuple(d), msg, latin_font, fill=(255, 255, 255))
                meta.dialogues.append(DialogueGT(d, "rectangular_balloon"))
                meta.texts.append(TextGT(tb, msg, i + 1))

        add(meta, draw_fn)

    black_gutter_panels("dev_black_gutter.png", "dev", "PNG", 4)
    black_gutter_panels("eval_black_gutter.webp", "eval", "WEBP", 104)

    def two_column(
        name: str,
        split: str,
        fmt: str,
        direction: str,
        seed: int,
    ) -> None:
        tl = [40, 40, 380, 420]
        tr = [420, 40, 760, 420]
        bt = [40, 470, 760, 860]
        ordered = [tr, tl, bt] if direction == "rtl" else [tl, tr, bt]
        meta = FixtureMeta(
            filename=name,
            split=split,
            category="bordered",
            image_format=fmt,
            width=800,
            height=920,
            reading_order=direction,
            language="en",
            panels=[PanelGT(b, i) for i, b in enumerate(ordered, start=1)],
        )

        def draw_fn(_img, draw, _m):
            for i, b in enumerate(ordered):
                _draw_bordered_panel(
                    draw,
                    tuple(b),
                    (80 + i * 18, 100 + i * 10, 125),
                    (130, 140, 175),
                    (18, 18, 18),
                    seed + i,
                )
                d = [b[0] + 30, b[1] + 40, min(b[2] - 30, b[0] + 290), b[1] + 135]
                msg = f"P{i + 1}"
                _, tb = _draw_oval_balloon(draw, tuple(d), msg, latin_font)
                meta.dialogues.append(DialogueGT(d, "oval_balloon"))
                meta.texts.append(TextGT(tb, msg, i + 1))

        add(meta, draw_fn)

    two_column("dev_two_column_ltr.png", "dev", "PNG", "ltr", 5)
    two_column("eval_two_column_ltr.png", "eval", "PNG", "ltr", 105)
    two_column("dev_two_column_rtl.webp", "dev", "WEBP", "rtl", 6)
    two_column("eval_two_column_rtl.webp", "eval", "WEBP", "rtl", 106)

    def frameless(name: str, split: str, fmt: str, seed: int) -> None:
        boxes = [[50, 40, 750, 380], [50, 460, 750, 820]]
        meta = FixtureMeta(
            filename=name,
            split=split,
            category="frameless",
            image_format=fmt,
            width=800,
            height=900,
            reading_order="ltr",
            language="es",
            panels=[
                PanelGT(b, i, has_clear_border=False, category="frameless")
                for i, b in enumerate(boxes, start=1)
            ],
        )

        def draw_fn(_img, draw, _m):
            for i, b in enumerate(boxes):
                _fill_art_pattern(draw, tuple(b), (165, 180, 205), (120, 145, 175), seed + i)

        add(meta, draw_fn)

    frameless("dev_frameless.png", "dev", "PNG", 7)
    frameless("eval_frameless.webp", "eval", "WEBP", 107)

    def dialogue_mixed(name: str, split: str, fmt: str, seed: int) -> None:
        boxes = [[40, 40, 760, 480], [40, 540, 760, 980]]
        meta = FixtureMeta(
            filename=name,
            split=split,
            category="dialogue_mixed",
            image_format=fmt,
            width=800,
            height=1040,
            reading_order="ltr",
            language="es",
            panels=[PanelGT(b, i) for i, b in enumerate(boxes, start=1)],
        )

        def draw_fn(_img, draw, _m):
            _draw_bordered_panel(
                draw, tuple(boxes[0]), (75, 95, 130), (105, 130, 165), (20, 20, 20), seed
            )
            d1 = [80, 80, 410, 210]
            _, tb1 = _draw_oval_balloon(draw, tuple(d1), "Vamos ya", latin_font)
            meta.dialogues.append(DialogueGT(d1, "oval_balloon"))
            meta.texts.append(TextGT(tb1, "Vamos ya", 1))

            free_text = "BOOM"
            draw.text((520, 320), free_text, fill=(250, 230, 100), font=latin_font)
            ftb = draw.textbbox((520, 320), free_text, font=latin_font)
            meta.texts.append(TextGT([ftb[0], ftb[1], ftb[2], ftb[3]], free_text, 1))

            _draw_bordered_panel(
                draw, tuple(boxes[1]), (85, 80, 110), (125, 115, 145), (20, 20, 20), seed + 1
            )
            d2 = [80, 590, 560, 680]
            _, tb2 = _draw_rect_balloon(
                draw, tuple(d2), "Al dia siguiente", latin_font, fill=(215, 220, 232)
            )
            meta.dialogues.append(DialogueGT(d2, "narration_box"))
            meta.texts.append(TextGT(tb2, "Al dia siguiente", 2))

            d3 = [420, 740, 720, 910]
            _, tb3 = _draw_rect_balloon(
                draw, tuple(d3), "Entendido", latin_font, fill=(255, 255, 255)
            )
            meta.dialogues.append(DialogueGT(d3, "rectangular_balloon"))
            meta.texts.append(TextGT(tb3, "Entendido", 2))

        add(meta, draw_fn)

    dialogue_mixed("dev_dialogue_mixed.png", "dev", "PNG", 8)
    dialogue_mixed("eval_dialogue_mixed.png", "eval", "PNG", 108)

    def outside_text(name: str, split: str, fmt: str, seed: int) -> None:
        boxes = [[60, 90, 740, 470], [60, 560, 740, 940]]
        meta = FixtureMeta(
            filename=name,
            split=split,
            category="outside_text",
            image_format=fmt,
            width=800,
            height=1020,
            reading_order="ltr",
            language="en",
            panels=[PanelGT(b, i) for i, b in enumerate(boxes, start=1)],
        )

        def draw_fn(_img, draw, _m):
            for i, b in enumerate(boxes):
                _draw_bordered_panel(
                    draw, tuple(b), (95, 105, 130), (130, 140, 170), (20, 20, 20), seed + i
                )
            header = "Chapter 1"
            draw.text((310, 24), header, fill=(20, 20, 20), font=latin_font)
            hb = draw.textbbox((310, 24), header, font=latin_font)
            meta.texts.append(
                TextGT([hb[0], hb[1], hb[2], hb[3]], header, None, status="unassigned")
            )

            footer = "To be continued"
            draw.text((280, 962), footer, fill=(20, 20, 20), font=latin_font)
            fb = draw.textbbox((280, 962), footer, font=latin_font)
            meta.texts.append(
                TextGT([fb[0], fb[1], fb[2], fb[3]], footer, None, status="unassigned")
            )

        add(meta, draw_fn)

    outside_text("dev_outside_text.png", "dev", "PNG", 9)
    outside_text("eval_outside_text.webp", "eval", "WEBP", 109)

    def empty_fixture(name: str, split: str, color: tuple[int, int, int]) -> None:
        meta = FixtureMeta(
            filename=name,
            split=split,
            category="empty",
            image_format="PNG",
            width=600,
            height=800,
            reading_order="ltr",
            language="en",
            panels=[],
        )

        def draw_fn(_img, draw, _m):
            draw.rectangle([0, 0, 599, 799], fill=color)

        add(meta, draw_fn)

    empty_fixture("dev_empty_white.png", "dev", (255, 255, 255))
    empty_fixture("eval_empty_black.png", "eval", (0, 0, 0))

    def ambiguous_gradient(name: str, split: str, seed: int) -> None:
        meta = FixtureMeta(
            filename=name,
            split=split,
            category="ambiguous",
            image_format="PNG",
            width=800,
            height=1200,
            reading_order="ltr",
            language="en",
            panels=[PanelGT([40, 40, 760, 1160], 1, has_clear_border=False, category="ambiguous")],
            expect_ambiguous=True,
        )

        def draw_fn(_img, draw, _m):
            rng = random.Random(seed)
            for y in range(40, 1160):
                t = (y - 40) / 1120.0
                if 540 <= y <= 575:
                    shade = (242, 242, 242)
                else:
                    shade = (
                        int(120 + 60 * t),
                        int(130 + 40 * (1 - t)),
                        int(150 + 30 * t),
                    )
                draw.line([(40, y), (760, y)], fill=shade)
            for _ in range(8):
                px = rng.randint(60, 680)
                py = rng.randint(60, 1080)
                draw.rectangle([px, py, px + 50, py + 40], fill=(95, 110, 130))

        add(meta, draw_fn)

    ambiguous_gradient("dev_ambiguous_divider.png", "dev", 10)
    ambiguous_gradient("eval_ambiguous_divider.png", "eval", 110)

    def tall_strip(name: str, split: str, height: int, count: int, seed: int) -> None:
        panel_h = 720
        gap = 120
        boxes: list[list[int]] = []
        y = 80
        for _ in range(count):
            if y + panel_h + 60 > height:
                break
            boxes.append([45, y, 645, y + panel_h])
            y += panel_h + gap
        meta = FixtureMeta(
            filename=name,
            split=split,
            category="tall_strip",
            image_format="WEBP",
            width=690,
            height=height,
            reading_order="ltr",
            language="korean",
            panels=[PanelGT(b, i) for i, b in enumerate(boxes, start=1)],
            is_tall_strip=True,
        )

        def draw_fn(_img, draw, _m):
            for i, b in enumerate(boxes):
                _draw_bordered_panel(
                    draw,
                    tuple(b),
                    (75 + (i % 4) * 14, 95 + (i % 3) * 16, 130),
                    (115, 128, 162),
                    (20, 20, 20),
                    seed + i,
                )
                d = [b[0] + 60, b[1] + 55, b[0] + 430, b[1] + 155]
                msg = f"장면 {i + 1}"
                _, tb = _draw_oval_balloon(draw, tuple(d), msg, korean_font)
                meta.dialogues.append(DialogueGT(d, "oval_balloon"))
                meta.texts.append(TextGT(tb, msg, i + 1))

        add(meta, draw_fn)

    tall_strip("dev_tall_strip_10400.webp", "dev", 10400, 12, 11)
    tall_strip("eval_tall_strip_11200.webp", "eval", 11200, 13, 111)

    add(
        FixtureMeta(
            filename="dev_corrupt.webp",
            split="dev",
            category="corrupt",
            image_format="WEBP",
            width=0,
            height=0,
            reading_order="ltr",
            language="en",
            expect_corrupt=True,
        ),
        lambda *_args: None,
    )
    add(
        FixtureMeta(
            filename="eval_corrupt.png",
            split="eval",
            category="corrupt",
            image_format="PNG",
            width=0,
            height=0,
            reading_order="ltr",
            language="en",
            expect_corrupt=True,
        ),
        lambda *_args: None,
    )

    manifest_path = output_root / "manifest.json"
    manifest_path.write_text(
        json.dumps(entries, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return manifest_path


if __name__ == "__main__":
    manifest = generate_all()
    data = json.loads(manifest.read_text(encoding="utf-8"))
    dev_n = sum(1 for item in data if item["split"] == "dev")
    eval_n = sum(1 for item in data if item["split"] == "eval")
    print(f"Generated {len(data)} segmentation fixtures (dev={dev_n}, eval={eval_n}) at {manifest}")
