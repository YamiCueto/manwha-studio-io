from __future__ import annotations

from pathlib import Path

from PIL import Image, UnidentifiedImageError

from manhwa_ocr.domain.models import SUPPORTED_IMAGE_FORMATS, InvalidImageError, LoadedImage

SUPPORTED_EXTENSIONS: frozenset[str] = frozenset({".png", ".jpg", ".jpeg", ".webp"})
DEFAULT_MAX_DIMENSION = 32768
DEFAULT_MAX_PIXELS = 100_000_000


class PillowImageReader:
    def __init__(
        self,
        max_dimension: int = DEFAULT_MAX_DIMENSION,
        max_pixels: int = DEFAULT_MAX_PIXELS,
    ) -> None:
        self._max_dimension = max_dimension
        self._max_pixels = max_pixels

    def read(self, path: Path) -> LoadedImage:
        if not path.exists():
            raise InvalidImageError(f"Input file does not exist: {path}")
        if not path.is_file():
            raise InvalidImageError(f"Input path is not a regular file: {path}")
        if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
            allowed = ", ".join(sorted(SUPPORTED_EXTENSIONS))
            raise InvalidImageError(
                f"Unsupported file extension '{path.suffix}'. Allowed: {allowed}."
            )
        if path.stat().st_size == 0:
            raise InvalidImageError(f"Input file is empty: {path}")

        previous_max = Image.MAX_IMAGE_PIXELS
        Image.MAX_IMAGE_PIXELS = self._max_pixels
        try:
            with Image.open(path) as image:
                image_format = (image.format or "").upper()
                if image_format not in SUPPORTED_IMAGE_FORMATS:
                    raise InvalidImageError(
                        f"Unsupported image format '{image_format or 'unknown'}' in {path.name}."
                    )
                width, height = image.size
                if width <= 0 or height <= 0:
                    raise InvalidImageError(
                        f"Invalid image dimensions {width}x{height} in {path.name}."
                    )
                if width > self._max_dimension or height > self._max_dimension:
                    raise InvalidImageError(
                        f"Image dimensions {width}x{height} exceed limit {self._max_dimension}px."
                    )
                if width * height > self._max_pixels:
                    raise InvalidImageError(
                        f"Image pixel count exceeds safety limit ({self._max_pixels})."
                    )
                image.load()
                rgb = image.convert("RGB")
                pixels = rgb.tobytes()
        except InvalidImageError:
            raise
        except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError) as exc:
            raise InvalidImageError(f"Corrupt or unreadable image '{path}': {exc}") from exc
        finally:
            Image.MAX_IMAGE_PIXELS = previous_max

        return LoadedImage(
            source_path=path,
            filename=path.name,
            image_format=image_format,
            width=width,
            height=height,
            pixels=pixels,
            channels=3,
        )
