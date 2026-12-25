from __future__ import annotations

from PIL import Image

from manhwa_ocr.domain.models import CoordinateTransform, LoadedImage, PreparedImage


class AdaptiveImagePreprocessor:
    def __init__(self, max_side: int | None = None) -> None:
        if max_side is not None and max_side <= 0:
            raise ValueError("max_side must be positive when provided.")
        self._max_side = max_side

    def prepare(self, image: LoadedImage) -> PreparedImage:
        if self._max_side is None or max(image.width, image.height) <= self._max_side:
            return PreparedImage(
                width=image.width,
                height=image.height,
                pixels=image.pixels,
                channels=image.channels,
                transform=CoordinateTransform(scale_x=1.0, scale_y=1.0),
                original_width=image.width,
                original_height=image.height,
            )

        scale = self._max_side / float(max(image.width, image.height))
        new_width = max(round(image.width * scale), 1)
        new_height = max(round(image.height * scale), 1)
        pil_image = Image.frombytes("RGB", (image.width, image.height), image.pixels)
        resized = pil_image.resize((new_width, new_height), Image.Resampling.LANCZOS)
        return PreparedImage(
            width=new_width,
            height=new_height,
            pixels=resized.tobytes(),
            channels=3,
            transform=CoordinateTransform(
                scale_x=new_width / float(image.width),
                scale_y=new_height / float(image.height),
            ),
            original_width=image.width,
            original_height=image.height,
        )
