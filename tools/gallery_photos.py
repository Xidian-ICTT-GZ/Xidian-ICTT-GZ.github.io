"""Image preparation for publishing. The Pages extractor does not need Pillow."""

import hashlib
from io import BytesIO
import os

from PIL import Image, ImageOps


MAX_BYTES = 2_000_000


def read_photo(source, *, for_web=False):
    # Read the primary frame, not the auxiliary HDR image in some phone JPEGs.
    with Image.open(source) as image:
        if for_web:
            image.draft("RGB", (1200, 900))
        oriented = ImageOps.exif_transpose(image)
        if for_web:
            # Keep the legacy resize-before-conversion order for stable asset IDs.
            oriented.thumbnail((1200, 900), Image.Resampling.LANCZOS)
        if "A" in oriented.getbands() or "transparency" in oriented.info:
            rgba = oriented.convert("RGBA")
            rgb = Image.new("RGB", rgba.size, "white")
            rgb.paste(rgba, mask=rgba.getchannel("A"))
            return rgb
        return oriented if oriented.mode == "RGB" else oriented.convert("RGB")


def check_black(image, label):
    # Require almost every pixel to be near black, so night scenes can pass.
    histogram = image.convert("L").histogram()
    if sum(histogram[:9]) >= image.width * image.height * 0.995:
        raise ValueError(f"{label}疑似黑图，请检查或重新导出原图")


def jpeg_bytes(image, quality):
    with BytesIO() as output:
        image.save(output, "JPEG", quality=quality, optimize=True)
        return output.getvalue()


def check_jpeg(data, label):
    if len(data) > MAX_BYTES:
        raise ValueError(f"{label}超过 2 MB")
    # Decode the actual output, not just the pixels passed to the encoder.
    with Image.open(BytesIO(data)) as decoded:
        check_black(decoded, label)


def compress_photo(image):
    """Keep the full resolution when possible and search for the best JPEG quality."""
    while True:
        low, high = 75, 95
        best = None
        while low <= high:
            quality = (low + high) // 2
            data = jpeg_bytes(image, quality)
            if len(data) <= MAX_BYTES:
                best = data
                low = quality + 1
            else:
                high = quality - 1
        if best is not None:
            check_jpeg(best, "压缩图")
            return best
        # Even quality 75 is too large. Reduce the pixel count before retrying.
        scale = min(0.9, (MAX_BYTES / len(data)) ** 0.5 * 0.96)
        size = tuple(max(1, int(side * scale)) for side in image.size)
        if size == image.size:
            raise ValueError("无法压缩到 2 MB 以内")
        image = image.resize(size, Image.Resampling.LANCZOS)


def public_images(image):
    thumbnail = ImageOps.fit(image, (640, 480), Image.Resampling.LANCZOS)
    return jpeg_bytes(image, 82), jpeg_bytes(thumbnail, 78)


def asset_name(relative, large, preview):
    digest = hashlib.sha256(os.fsencode(relative) + b"\0" + large + preview).hexdigest()
    return digest[:24] + ".jpg"


def prepare_photo(source, relative, known, legacy):
    """Return the public pair, any replacement JPEG, and whether the source is new."""
    # The first upgrade can recognize old photos from the two exact published
    # assets. A matching filename alone would miss same-name replacements.
    if known or legacy:
        large, preview = public_images(read_photo(source, for_web=True))
        name = asset_name(relative, large, preview)
        if known or legacy.get(f"photos/{name}") == f"thumbnails/{name}":
            return large, preview, None, False

    original = read_photo(source)
    check_black(original, "原图")
    compressed = None
    if source.stat().st_size > MAX_BYTES:
        compressed = compress_photo(original)
    # Render from the same bytes that the next run will see on disk.
    photo = BytesIO(compressed) if compressed else source
    large, preview = public_images(read_photo(photo, for_web=True))
    check_jpeg(large, "公开大图")
    check_jpeg(preview, "缩略图")
    return large, preview, compressed, True
