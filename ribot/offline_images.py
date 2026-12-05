"""Preserve archive bytes and create bounded, non-generative inspection views."""

import hashlib
import io
import os
import re
from pathlib import Path
from tempfile import NamedTemporaryFile

from PIL import Image, ImageFilter, ImageOps, ImageStat

from .private_paths import private_path
from .visuals import MAX_IMAGE_BYTES, MAX_PIXELS, RASTER

METHODS = ("Auto", "Line drawing", "Photograph")
SCALES = (2, 4)
MAX_OUTPUT_PIXELS = 6_000_000
MAX_DERIVED_BYTES = 12_000_000
REVISION = "pillow-v1"


def cache_bytes(path, data):
    if path.is_file():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    scratch = None
    try:
        with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            scratch = Path(stream.name)
            stream.write(data)
        os.replace(scratch, path)
    finally:
        if scratch is not None:
            scratch.unlink(missing_ok=True)


def remember_original(profile, item):
    raw = item.get("raw")
    if not isinstance(raw, bytes) or not 0 < len(raw) <= MAX_IMAGE_BYTES:
        return {}
    identity = hashlib.sha256(raw).hexdigest()
    cache_bytes(private_path(profile, "research-visuals", "originals", identity + ".asset"), raw)
    return {key: item.get(key) for key in ("dimensions", "source_dimensions", "format", "animated", "asset")} | {
        "original_id": identity,
    }


def source_image(profile, identity, preview):
    if isinstance(identity, str) and re.fullmatch(r"[0-9a-f]{64}", identity):
        candidate = private_path(profile, "research-visuals", "originals", identity + ".asset")
        if candidate.is_file():
            return candidate
    return preview


def read_image(path):
    with path.open("rb") as stream:
        raw = stream.read(MAX_IMAGE_BYTES + 1)
    if not 0 < len(raw) <= MAX_IMAGE_BYTES:
        raise ValueError("Archived image exceeds the byte limit.")
    with Image.open(io.BytesIO(raw), formats=RASTER) as image:
        if not 1 <= image.width * image.height <= MAX_PIXELS:
            raise ValueError("Archived image exceeds the pixel limit.")
        return ImageOps.exif_transpose(image).convert("RGBA")


def recommend(dimensions, source_dimensions):
    if not dimensions or len(dimensions) != 2:
        return False
    with_source = source_dimensions or ()
    return min(dimensions) <= 220 or (len(with_source) == 2 and all(
        isinstance(size, (str, int)) and str(size).isdigit() and len(str(size)) <= 6
        and int(size) > actual * 1.35 for size, actual in zip(with_source, dimensions)))


def suggested_profile(image):
    sample = image.convert("RGB")
    sample.thumbnail((96, 96))
    color = ImageStat.Stat(sample.convert("HSV").getchannel("S")).mean[0]
    white = sum(sample.convert("L").histogram()[240:]) / (sample.width * sample.height)
    return "Line drawing" if color < 9 or white > .52 else "Photograph"


def enhance(image, scale, method):
    if scale not in SCALES or method not in METHODS:
        raise ValueError("Choose a supported image mode and scale.")
    width, height = image.size
    if width * height * scale * scale > MAX_OUTPUT_PIXELS:
        raise ValueError("This image is too large at the selected scale. Try 2× or use the original.")
    scaled = image.resize((width * scale, height * scale), Image.Resampling.LANCZOS)
    rgb = scaled.convert("RGB")
    sample = rgb.copy()
    sample.thumbnail((96, 96))
    grayscale = ImageStat.Stat(sample.convert("HSV").getchannel("S")).mean[0] < 9
    photo = method == "Photograph" or (method == "Auto" and suggested_profile(image) == "Photograph")
    y, cb, cr = rgb.convert("YCbCr").split()
    if photo:
        y = Image.blend(y, y.filter(ImageFilter.MedianFilter(3)), .20)
    contrast = ImageOps.autocontrast(y, cutoff=.5)
    y = Image.blend(y, contrast, .10 if photo else .20)
    y = y.filter(ImageFilter.UnsharpMask(radius=.8, percent=42 if photo else 58, threshold=4))
    result = Image.merge("YCbCr", (y, cb, cr)).convert("RGBA")
    if grayscale and not photo and sample.getchannel("R").tobytes() == sample.getchannel("B").tobytes() == sample.getchannel("G").tobytes():
        result = y.convert("RGBA")
    result.putalpha(scaled.getchannel("A"))
    return result


def enhanced_view(profile, source, scale, method):
    if scale not in SCALES or method not in METHODS:
        raise ValueError("Choose a supported image mode and scale.")
    mode = METHODS.index(method)
    path = private_path(profile, "research-visuals", "derived", f"{source.stem}-{REVISION}-{mode}-{scale}.png")
    if not path.is_file():
        output = io.BytesIO()
        enhance(read_image(source), scale, method).save(output, format="PNG", compress_level=3)
        if output.tell() > MAX_DERIVED_BYTES:
            raise ValueError("The enhanced view exceeds the cache size limit.")
        cache_bytes(path, output.getvalue())
    return path


def vector_trace(image):
    """Represent the exact ink mask of small black-and-white drawings as vector runs."""
    if image.width * image.height > 400_000 or image.getchannel("A").getextrema() != (255, 255):
        return None
    colors = image.getcolors(maxcolors=2)
    if colors is None or {color for _, color in colors} != {(0, 0, 0, 255), (255, 255, 255, 255)}:
        return None
    pixels = image.convert("L").tobytes()
    if pixels.count(0) > len(pixels) * .55:
        return None
    width, height = image.size
    segments = []
    for y in range(height):
        for run in re.finditer(b"\x00+", pixels[y * width:(y + 1) * width]):
            length = run.end() - run.start()
            segments.append(f"M{run.start()} {y}h{length}v1h-{length}z")
            if len(segments) > 6000:
                return None
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
            f'width="{width}" height="{height}" shape-rendering="crispEdges">'
            f'<rect width="{width}" height="{height}" fill="white"/><path d="'
            f'{"".join(segments)}"/></svg>')


def vector_view(profile, source):
    path = private_path(profile, "research-visuals", "derived", f"{source.stem}-ink-v1.svg")
    if not path.is_file():
        result = vector_trace(read_image(source))
        if result is None:
            return None
        cache_bytes(path, result.encode("ascii"))
    return path
