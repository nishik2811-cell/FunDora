from io import BytesIO
from pathlib import Path
import os
import warnings
from PIL import Image, ImageOps, UnidentifiedImageError


class InvalidImage(ValueError):
    pass


def normalize_image(data: bytes, *, max_bytes: int, max_pixels: int) -> bytes:
    if not data or len(data) > max_bytes:
        raise InvalidImage("Image is empty or exceeds the upload limit")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(data)) as source:
                if source.format not in ("JPEG", "PNG"):
                    raise InvalidImage("Only JPEG and PNG images are supported")
                if getattr(source, "n_frames", 1) != 1:
                    raise InvalidImage("Animated images are not supported")
                if source.width * source.height > max_pixels:
                    raise InvalidImage("Image exceeds the pixel limit")
                source.verify()
            with Image.open(BytesIO(data)) as source:
                source.load()
                rgb = ImageOps.exif_transpose(source).convert("RGB")
                # Rebuild pixels to remove EXIF, comments and patient metadata.
                clean = Image.frombytes("RGB", rgb.size, rgb.tobytes())
                output = BytesIO()
                clean.save(output, format="PNG")
                return output.getvalue()
    except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise InvalidImage("Image could not be decoded safely") from exc


def store_image(root: Path, image_id: str, data: bytes, kind: str = "original") -> Path:
    if not image_id.isalnum() or kind not in ("original", "cam"):
        raise ValueError("Invalid storage key")
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = root / f"{image_id}-{kind}.png"
    # Exclusive creation prevents accidental replacement of existing medical images.
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as output:
            output.write(data)
            output.flush()
            os.fsync(output.fileno())
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return path
