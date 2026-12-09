import io
import warnings

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_PHOTO_SIZE = 5 * 1024 * 1024
MAX_IMAGE_PIXELS = 25_000_000
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}


def normalize_photo(content: bytes) -> bytes:
    if not content:
        raise ValueError("Photo vide")
    if len(content) > MAX_PHOTO_SIZE:
        raise ValueError("La photo ne doit pas dépasser 5 Mo")

    try:
        # Limite les risques liés aux images démesurément grandes.
        Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS

        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)

            with Image.open(io.BytesIO(content)) as source:
                if source.format not in ALLOWED_FORMATS:
                    raise ValueError("Formats acceptés : JPEG, PNG ou WEBP")
                source.verify()

            with Image.open(io.BytesIO(content)) as source:
                image = ImageOps.exif_transpose(source).convert("RGB")
                output = io.BytesIO()
                image.save(output, format="JPEG", quality=85, optimize=True)

    except ValueError:
        raise
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError,
            Image.DecompressionBombWarning) as exc:
        raise ValueError("Fichier image invalide ou trop volumineux") from exc

    normalized = output.getvalue()
    if len(normalized) > MAX_PHOTO_SIZE:
        raise ValueError("La photo traitée dépasse la limite de 5 Mo")

    return normalized
