from __future__ import annotations

import stat
import zipfile
from pathlib import Path, PurePosixPath

from manhwa_ocr.domain.models import InvalidImageError, ZipSecurityLimits, natural_sort_key

_ALLOWED_EXTENSIONS: frozenset[str] = frozenset({".png", ".jpg", ".jpeg", ".webp"})
_WINDOWS_RESERVED_NAMES: frozenset[str] = frozenset(
    {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }
)


def _is_symlink(info: zipfile.ZipInfo) -> bool:
    mode = info.external_attr >> 16
    return stat.S_ISLNK(mode)


def _validate_member_name(name: str, *, is_dir: bool) -> PurePosixPath:
    if any(ord(ch) < 32 for ch in name):
        raise InvalidImageError(f"ZIP entry contains control character: {name!r}")
    normalized = name.replace("\\", "/")
    if ":" in normalized:
        raise InvalidImageError(f"ZIP entry uses drive letter or alternate data stream: {name}")
    if normalized.startswith("/"):
        raise InvalidImageError(f"ZIP entry uses absolute path: {name}")
    stripped_dir = normalized.rstrip("/") if is_dir else normalized
    raw_parts = stripped_dir.split("/") if stripped_dir else []
    for part in raw_parts:
        if part == "..":
            raise InvalidImageError(f"ZIP entry escapes extraction root: {name}")
        if part == "" or part == ".":
            continue
        if part.endswith((".", " ")):
            raise InvalidImageError(f"ZIP entry has ambiguous trailing dot or space: {name!r}")
        base = part.split(".", 1)[0].upper()
        if base in _WINDOWS_RESERVED_NAMES:
            raise InvalidImageError(f"ZIP entry uses Windows reserved name: {name}")
    posix = PurePosixPath(normalized)
    if posix.is_absolute():
        raise InvalidImageError(f"ZIP entry uses absolute path: {name}")
    if ".." in posix.parts:
        raise InvalidImageError(f"ZIP entry escapes extraction root: {name}")
    return posix


class SafeZipArchiveExtractor:
    def extract_images(
        self,
        zip_path: Path,
        target_dir: Path,
        limits: ZipSecurityLimits,
    ) -> list[Path]:
        if not zip_path.exists() or not zip_path.is_file():
            raise InvalidImageError(f"ZIP archive does not exist: {zip_path}")

        target_resolved = target_dir.expanduser().resolve()
        target_resolved.mkdir(parents=True, exist_ok=True)

        try:
            with zipfile.ZipFile(zip_path, "r") as archive:
                infos = archive.infolist()
                image_entries: list[tuple[zipfile.ZipInfo, PurePosixPath]] = []
                seen_destinations: set[str] = set()
                total_expanded = 0

                for info in infos:
                    if _is_symlink(info):
                        raise InvalidImageError(
                            f"ZIP archive contains symlink entry: {info.filename}"
                        )
                    posix = _validate_member_name(info.filename, is_dir=info.is_dir())
                    if info.is_dir():
                        continue
                    rel_parts = tuple(part for part in posix.parts if part not in {"", "."})
                    if not rel_parts:
                        raise InvalidImageError(
                            f"ZIP entry resolves to empty path: {info.filename!r}"
                        )
                    canonical_key = "/".join(rel_parts).casefold()
                    if canonical_key in seen_destinations:
                        raise InvalidImageError(
                            f"ZIP archive contains duplicate or case-colliding path: "
                            f"{info.filename}"
                        )
                    seen_destinations.add(canonical_key)
                    if posix.suffix.lower() not in _ALLOWED_EXTENSIONS:
                        continue
                    if info.file_size < 0 or info.compress_size < 0:
                        raise InvalidImageError(
                            f"Invalid size metadata in ZIP entry: {info.filename}"
                        )
                    if info.file_size > limits.max_file_bytes:
                        raise InvalidImageError(
                            f"ZIP entry '{info.filename}' exceeds max_file_bytes "
                            f"({limits.max_file_bytes})."
                        )
                    if info.file_size > 0 and info.compress_size == 0:
                        raise InvalidImageError(
                            f"Suspicious compression metadata in ZIP entry: {info.filename}"
                        )
                    if info.compress_size > 0:
                        ratio = info.file_size / float(info.compress_size)
                        if ratio > limits.max_compression_ratio:
                            raise InvalidImageError(
                                f"ZIP entry '{info.filename}' exceeds max_compression_ratio "
                                f"({limits.max_compression_ratio})."
                            )
                    total_expanded += info.file_size
                    if total_expanded > limits.max_total_bytes:
                        raise InvalidImageError(
                            f"ZIP archive exceeds max_total_bytes ({limits.max_total_bytes})."
                        )
                    image_entries.append((info, PurePosixPath(*rel_parts)))
                    if len(image_entries) > limits.max_files:
                        raise InvalidImageError(
                            f"ZIP archive exceeds max_files ({limits.max_files})."
                        )

                image_entries.sort(key=lambda pair: natural_sort_key(pair[1].as_posix()))
                extracted_paths: list[Path] = []
                for info, posix in image_entries:
                    dest = (target_resolved / Path(*posix.parts)).resolve()
                    try:
                        dest.relative_to(target_resolved)
                    except ValueError as exc:
                        raise InvalidImageError(
                            f"ZIP entry escapes extraction root: {info.filename}"
                        ) from exc
                    if dest.exists():
                        raise InvalidImageError(
                            f"Refusing to overwrite existing destination file: {info.filename}"
                        )
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    written = 0
                    with archive.open(info, "r") as src, dest.open("xb") as dst:
                        while chunk := src.read(65536):
                            written += len(chunk)
                            if written > limits.max_file_bytes:
                                raise InvalidImageError(
                                    f"Expanded ZIP entry '{info.filename}' exceeded limit."
                                )
                            dst.write(chunk)
                    extracted_paths.append(dest)
                return extracted_paths
        except InvalidImageError:
            raise
        except FileExistsError as exc:
            raise InvalidImageError(
                f"ZIP archive extraction collided with an existing file: {exc}"
            ) from exc
        except (zipfile.BadZipFile, OSError, RuntimeError) as exc:
            raise InvalidImageError(
                f"Invalid or unreadable ZIP archive '{zip_path}': {exc}"
            ) from exc
