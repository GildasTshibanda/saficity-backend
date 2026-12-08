from __future__ import annotations

import io
from PIL import Image, ImageOps, UnidentifiedImageError

MAX_PHOTO_SIZE = 5 * 1024 * 1024
ALLOWED_TYPES = {"image/jpeg", "image/png", "image/webp"}


def normalize_photo(content: bytes, content_type: str | None) -> bytes:
    if len(content) == 0:
        raise ValueError("Photo vide")
    if len(content) > MAX_PHOTO_SIZE:
        raise ValueError("Photo supérieure à 5 Mo")
    if content_type not in ALLOWED_TYPES:
        raise ValueError("Format accepté : JPEG, PNG ou WEBP")

    try:
        with Image.open(io.BytesIO(content)) as source:
            source.verify()
        with Image.open(io.BytesIO(content)) as image:
            image = ImageOps.exif_transpose(image)
            image = image.convert("RGB")
            output = io.BytesIO()
            image.save(output, format="JPEG", quality=85, optimize=True)
    except (UnidentifiedImageError, OSError):
        raise ValueError("Photo invalide")

    result = output.getvalue()
    if len(result) > MAX_PHOTO_SIZE:
        raise ValueError("Photo trop lourde après traitement")
    return result
