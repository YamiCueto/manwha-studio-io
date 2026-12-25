from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "tests" / "fixtures"
WINDOWS_FONTS_DIR = Path("C:/Windows/Fonts")


@dataclass(frozen=True)
class FixtureSpec:
    filename: str
    image_format: str
    size: tuple[int, int]
    language: str
    font_candidates: tuple[str, ...]
    font_size: int
    blocks: tuple[tuple[int, int, str], ...]
    background: tuple[int, int, int] = (255, 255, 255)
    text_color: tuple[int, int, int] = (20, 20, 20)
    draw_bubbles: bool = True


FIXTURE_SPECS: tuple[FixtureSpec, ...] = (
    FixtureSpec(
        filename="sample_es.png",
        image_format="PNG",
        size=(960, 420),
        language="es",
        font_candidates=("arial.ttf", "segoeui.ttf", "calibri.ttf"),
        font_size=36,
        blocks=(
            (90, 90, "¿Estás listo para entrar al calabozo?"),
            (90, 240, "Mañana será nuestra última oportunidad."),
        ),
    ),
    FixtureSpec(
        filename="sample_en.png",
        image_format="PNG",
        size=(960, 420),
        language="en",
        font_candidates=("arial.ttf", "segoeui.ttf", "calibri.ttf"),
        font_size=36,
        blocks=(
            (90, 90, "We have to leave before sunrise."),
            (90, 240, "The gate is opening right now!"),
        ),
    ),
    FixtureSpec(
        filename="sample_korean.webp",
        image_format="WEBP",
        size=(960, 420),
        language="korean",
        font_candidates=("malgun.ttf", "malgunbd.ttf"),
        font_size=40,
        blocks=(
            (90, 90, "안녕하세요 만나서 반갑습니다"),
            (90, 240, "지금 바로 출발해야 합니다"),
        ),
    ),
    FixtureSpec(
        filename="sample_japan.png",
        image_format="PNG",
        size=(960, 420),
        language="japan",
        font_candidates=("YuGothM.ttc", "YuGothR.ttc", "msgothic.ttc"),
        font_size=38,
        blocks=(
            (90, 90, "こんにちは、世界"),
            (90, 240, "今すぐ出発しよう"),
        ),
    ),
    FixtureSpec(
        filename="sample_tall_manhwa.webp",
        image_format="WEBP",
        size=(690, 2800),
        language="korean",
        font_candidates=("malgun.ttf", "malgunbd.ttf"),
        font_size=38,
        blocks=(
            (80, 260, "여기는 위험한 곳입니다"),
            (110, 1280, "조심해서 따라오세요"),
            (90, 2320, "드디어 출구가 보입니다"),
        ),
    ),
    FixtureSpec(
        filename="sample_empty.png",
        image_format="PNG",
        size=(800, 600),
        language="en",
        font_candidates=("arial.ttf",),
        font_size=32,
        blocks=(),
        background=(242, 245, 250),
        draw_bubbles=False,
    ),
)


def _load_font(candidates: tuple[str, ...], size: int) -> ImageFont.FreeTypeFont:
    for name in candidates:
        font_path = WINDOWS_FONTS_DIR / name
        if font_path.exists():
            return ImageFont.truetype(str(font_path), size=size)
    raise FileNotFoundError(f"None of the required fonts were found: {candidates}")


def _render_fixture(spec: FixtureSpec, output_dir: Path) -> dict[str, object]:
    image = Image.new("RGB", spec.size, color=spec.background)
    draw = ImageDraw.Draw(image)
    font = _load_font(spec.font_candidates, spec.font_size)

    if spec.filename == "sample_empty.png":
        draw.rectangle([100, 100, 700, 500], outline=(180, 190, 210), width=4)
        draw.ellipse([280, 200, 520, 400], fill=(215, 224, 238), outline=(140, 160, 190), width=3)
    elif spec.filename == "sample_tall_manhwa.webp":
        for top in (80, 1050, 2060):
            draw.rectangle(
                [30, top, spec.size[0] - 30, top + 620],
                fill=(238, 240, 246),
                outline=(40, 44, 52),
                width=4,
            )

    expected_texts: list[str] = []
    for x, y, text in spec.blocks:
        bbox = draw.textbbox((x, y), text, font=font)
        if spec.draw_bubbles:
            pad_x, pad_y = 26, 20
            draw.rounded_rectangle(
                [bbox[0] - pad_x, bbox[1] - pad_y, bbox[2] + pad_x, bbox[3] + pad_y],
                radius=24,
                fill=(255, 255, 255),
                outline=(30, 30, 30),
                width=3,
            )
        draw.text((x, y), text, fill=spec.text_color, font=font)
        expected_texts.append(text)

    output_path = output_dir / spec.filename
    save_kwargs = {"quality": 95} if spec.image_format == "WEBP" else {}
    image.save(output_path, format=spec.image_format, **save_kwargs)
    return {
        "filename": spec.filename,
        "language": spec.language,
        "format": spec.image_format,
        "width": spec.size[0],
        "height": spec.size[1],
        "expected_texts": expected_texts,
    }


def generate_all(output_dir: Path = FIXTURES_DIR) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest = [_render_fixture(spec, output_dir) for spec in FIXTURE_SPECS]
    manifest_path = output_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return manifest_path


if __name__ == "__main__":
    path = generate_all()
    print(f"Generated synthetic fixtures manifest: {path}")
