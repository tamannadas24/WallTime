from __future__ import annotations

import ctypes
import hashlib
import os
import sys
import tempfile
import time
import warnings
from ctypes import wintypes
from pathlib import Path
from typing import Optional

from PIL import Image, ImageOps, UnidentifiedImageError

from core.config import get_cache_dir
from core.models import WallpaperResult

# Windows SystemParametersInfo constants
SPI_GETDESKWALLPAPER = 0x0073
SPI_SETDESKWALLPAPER = 0x0014
SPIF_UPDATEINIFILE = 0x0001
SPIF_SENDCHANGE = 0x0002

# Extensions and pixel modes natively reliable with Windows SystemParametersInfoW
NATIVE_SAFE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp"}
NATIVE_SAFE_MODES = {"RGB", "L"}  # RGBA intentionally excluded to flatten transparency

# Safety limits tailored for lightweight 8 GB RAM systems
MAX_FILE_SIZE_BYTES = 50 * 1024 * 1024  # 50 MB
MAX_IMAGE_DIMENSION = 16384  # Up to 16K width or height
MAX_IMAGE_PIXELS = 40_000_000  # 40 MP (larger than 8K 7680x4320 = 33.1 MP)
TRANSPARENCY_MATTE_RGB = (24, 24, 24)  # Neutral charcoal matte for transparent images


def _get_user32() -> ctypes.WinDLL:
    """Load user32.dll with strict 64-bit Win32 argument types and last-error tracking."""
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.SystemParametersInfoW.argtypes = [
        wintypes.UINT,
        wintypes.UINT,
        wintypes.LPVOID,
        wintypes.UINT,
    ]
    user32.SystemParametersInfoW.restype = wintypes.BOOL
    return user32


def _has_transparency(img: Image.Image) -> bool:
    """Return True if the image carries an alpha channel or palette transparency."""
    if img.mode in ("RGBA", "LA", "PA", "RGBa"):
        return True
    return "transparency" in img.info


def _check_dimensions(width: int, height: int) -> Optional[str]:
    """Validate image pixel dimensions against memory safety limits."""
    if width <= 0 or height <= 0:
        return "Image has invalid dimensions."
    if width > MAX_IMAGE_DIMENSION or height > MAX_IMAGE_DIMENSION:
        return (
            f"Image dimensions ({width}x{height}) exceed the maximum supported "
            f"size of {MAX_IMAGE_DIMENSION}px per side."
        )
    if width * height > MAX_IMAGE_PIXELS:
        return (
            f"Image resolution ({width}x{height} = {width * height:,} pixels) exceeds "
            f"the {MAX_IMAGE_PIXELS:,} pixel safety limit."
        )
    return None


def validate_image(image_path: str | Path) -> WallpaperResult:
    """
    Verify that a file exists, respects size/resolution safety limits, and decodes
    cleanly without crashing on decompression bombs or corrupted files.
    """
    if not image_path or not str(image_path).strip():
        return WallpaperResult(success=False, error="No wallpaper image path has been selected.")

    path = Path(image_path)
    if not path.exists():
        return WallpaperResult(success=False, error=f"Image file not found: {path}")
    if not path.is_file():
        return WallpaperResult(success=False, error=f"Path is not a file: {path}")

    try:
        file_size = path.stat().st_size
    except OSError as exc:
        return WallpaperResult(success=False, error=f"Cannot read image metadata: {exc}")

    if file_size == 0:
        return WallpaperResult(success=False, error=f"Image file '{path.name}' is empty (0 bytes).")
    if file_size > MAX_FILE_SIZE_BYTES:
        max_mb = MAX_FILE_SIZE_BYTES // (1024 * 1024)
        return WallpaperResult(
            success=False,
            error=f"Image file '{path.name}' exceeds the {max_mb} MB size limit.",
        )

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)

            # Pass 1: Read headers, check dimensions BEFORE decoding, then verify structure
            with Image.open(path) as img:
                dim_error = _check_dimensions(*img.size)
                if dim_error:
                    return WallpaperResult(success=False, error=dim_error)
                img.verify()

            # Pass 2: Full pixel decode to catch truncated or corrupted payloads
            with Image.open(path) as img:
                dim_error = _check_dimensions(*img.size)
                if dim_error:
                    return WallpaperResult(success=False, error=dim_error)
                img.load()
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        return WallpaperResult(
            success=False,
            error=f"Image '{path.name}' was rejected because it exceeds decompression safety limits.",
        )
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError, MemoryError) as exc:
        return WallpaperResult(
            success=False,
            error=f"Invalid or corrupted image file '{path.name}': {exc}",
        )

    return WallpaperResult(success=True, applied_path=str(path.resolve()))


def _needs_conversion(path: Path, img: Image.Image) -> bool:
    """Return True if the image must be normalized into a cached opaque RGB PNG."""
    if path.suffix.lower() not in NATIVE_SAFE_EXTENSIONS:
        return True
    if img.mode not in NATIVE_SAFE_MODES:
        return True
    if _has_transparency(img):
        return True
    try:
        exif = img.getexif()
        orientation = exif.get(274, 1) if exif else 1
    except (OSError, ValueError, SyntaxError, TypeError):
        return True
    return orientation != 1


def _flatten_to_rgb(
    img: Image.Image,
    matte_rgb: tuple[int, int, int] = TRANSPARENCY_MATTE_RGB,
) -> Image.Image:
    """Apply EXIF orientation and flatten any transparency onto a solid RGB background."""
    try:
        normalized = ImageOps.exif_transpose(img)
    except (OSError, ValueError, SyntaxError, TypeError):
        normalized = img.copy()

    if _has_transparency(normalized):
        rgba = normalized.convert("RGBA")
        background = Image.new("RGBA", rgba.size, (*matte_rgb, 255))
        composited = Image.alpha_composite(background, rgba)
        return composited.convert("RGB")
    return normalized.convert("RGB")


def _prepare_windows_safe_path(
    path: str | Path,
    cache_dir: Optional[Path] = None,
    *,
    _validated: bool = False,
) -> Path:
    """
    Return the original path if natively safe for Windows, or convert and cache
    an opaque RGB PNG (e.g., for RGBA/transparent PNGs, .webp, CMYK, or EXIF-rotated photos).

    Safe to call directly: validates the file (including corruption and Pillow
    decompression-bomb protection) and raises ValueError with a clear message on
    any invalid, corrupted, or unsafe image.
    """
    target_path = Path(path)
    if not _validated:
        validation = validate_image(target_path)
        if not validation.success:
            raise ValueError(validation.error)
        resolved = Path(validation.applied_path)
    else:
        resolved = target_path.resolve()

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)

            with Image.open(resolved) as img:
                dim_error = _check_dimensions(*img.size)
                if dim_error:
                    raise ValueError(dim_error)

                if not _needs_conversion(resolved, img):
                    return resolved

                target_cache = Path(cache_dir) if cache_dir else get_cache_dir()
                target_cache.mkdir(parents=True, exist_ok=True)

                stat = resolved.stat()
                fingerprint = (
                    f"v2|{resolved}|{stat.st_mtime_ns}|{stat.st_size}|{TRANSPARENCY_MATTE_RGB}"
                ).encode("utf-8")
                digest = hashlib.sha256(fingerprint).hexdigest()[:16]
                cached_png = target_cache / f"wall_{digest}.png"

                if not cached_png.exists():
                    flattened = _flatten_to_rgb(img)
                    tmp_path: Optional[Path] = None
                    try:
                        with tempfile.NamedTemporaryFile(
                            dir=target_cache,
                            prefix=f".{cached_png.stem}.",
                            suffix=".tmp.png",
                            delete=False,
                        ) as handle:
                            tmp_path = Path(handle.name)
                        flattened.save(tmp_path, format="PNG")
                        os.replace(tmp_path, cached_png)
                        tmp_path = None
                    except Exception:
                        if tmp_path is not None:
                            try:
                                tmp_path.unlink(missing_ok=True)
                            except OSError:
                                pass
                        raise

                return cached_png.resolve()
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise ValueError(
            f"Image '{resolved.name}' was rejected because it exceeds decompression safety limits."
        ) from exc
    except ValueError:
        raise
    except (UnidentifiedImageError, OSError, SyntaxError, MemoryError) as exc:
        raise ValueError(
            f"Invalid or corrupted image file '{resolved.name}': {exc}"
        ) from exc


def get_current_wallpaper() -> str:
    """Query Windows for the currently active desktop wallpaper path."""
    if sys.platform != "win32":
        return ""
    user32 = _get_user32()
    buffer = ctypes.create_unicode_buffer(1024)
    buffer_ptr = ctypes.cast(buffer, wintypes.LPVOID)
    ok = user32.SystemParametersInfoW(SPI_GETDESKWALLPAPER, len(buffer), buffer_ptr, 0)
    return buffer.value if ok else ""


def apply_wallpaper(
    image_path: str | Path,
    cache_dir: Optional[Path] = None,
) -> WallpaperResult:
    """
    Validate an image, normalize transparency/formats if needed, and apply it
    as the Windows 11 desktop wallpaper using strictly typed ctypes pointers.
    """
    validation = validate_image(image_path)
    if not validation.success:
        return validation

    if sys.platform != "win32":
        return WallpaperResult(
            success=False,
            error="Wallpaper switching is only supported on Windows.",
        )

    try:
        safe_path = _prepare_windows_safe_path(
            Path(validation.applied_path),
            cache_dir=cache_dir,
            _validated=True,
        )
    except ValueError as exc:
        return WallpaperResult(
            success=False,
            error=f"Could not prepare image for Windows wallpaper: {exc}",
        )

    user32 = _get_user32()
    # Keep Unicode buffer alive in local scope while passing a strict LPVOID pointer
    path_buffer = ctypes.create_unicode_buffer(str(safe_path))
    path_ptr = ctypes.cast(path_buffer, wintypes.LPVOID)
    flags = SPIF_UPDATEINIFILE | SPIF_SENDCHANGE
    ok = user32.SystemParametersInfoW(SPI_SETDESKWALLPAPER, 0, path_ptr, flags)

    if not ok:
        err_code = ctypes.get_last_error()
        return WallpaperResult(
            success=False,
            error=f"Windows SystemParametersInfoW failed (Win32 error {err_code}).",
        )

    return WallpaperResult(success=True, applied_path=str(safe_path))


if __name__ == "__main__":
    # Safe CLI smoke test (use a temporary test image with --restore):
    #   python -m system.wallpaper "C:\path\to\temp_test.jpg" --restore
    if len(sys.argv) < 2:
        print("Current Windows wallpaper:", get_current_wallpaper() or "(none)")
        print('Usage: python -m system.wallpaper "<temp_image_path>" [--restore]')
        sys.exit(0)

    target_image = sys.argv[1]
    should_restore = "--restore" in sys.argv[2:]
    previous_wallpaper = get_current_wallpaper()

    print(f"Original wallpaper: {previous_wallpaper or '(unknown)'}")
    result = apply_wallpaper(target_image)
    if not result.success:
        print(f"FAILED: {result.error}")
        sys.exit(1)

    print(f"SUCCESS: Applied {result.applied_path}")
    print(f"Windows reports active wallpaper: {get_current_wallpaper()}")

    if should_restore:
        if previous_wallpaper and Path(previous_wallpaper).exists():
            print("Restoring your original wallpaper in 5 seconds...")
            time.sleep(5)
            restored = apply_wallpaper(previous_wallpaper)
            if restored.success:
                print(f"Restored! Windows now reports: {get_current_wallpaper()}")
            else:
                print(f"Restore failed: {restored.error}")
        else:
            print("Warning: Original wallpaper file path could not be located for auto-restore.")