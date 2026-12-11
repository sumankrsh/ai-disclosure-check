"""Write the synthetic media files in examples/corvane-web/media/generated/.

Run from the project root:  python scripts/make_examples.py   (needs Pillow)

The images are plain shapes drawn by Pillow, and the audio is a short tone, all
standing in for generated campaign assets. Each file gets a different kind of
mark (or none) so that every media rule has an example. The C2PA stores are
unsigned stand-ins built by tests/builders.py.
"""

from __future__ import annotations

import io
import math
import struct
import sys
from pathlib import Path

from PIL import Image, ImageDraw
from PIL.PngImagePlugin import PngInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tests import builders  # noqa: E402

OUT = ROOT / "examples" / "corvane-web" / "media" / "generated"


def picture(seed: int) -> Image.Image:
    img = Image.new("RGB", (160, 100), (240, 236, 228))
    draw = ImageDraw.Draw(img)
    for i in range(6):
        x = (seed * 37 + i * 29) % 140
        y = (seed * 13 + i * 17) % 80
        shade = (60 + i * 25, 90 + seed * 20 % 120, 120 + i * 15)
        draw.ellipse([x, y, x + 30, y + 30], fill=shade)
    return img


def png(seed: int, info: PngInfo | None = None) -> bytes:
    buf = io.BytesIO()
    picture(seed).save(buf, "PNG", pnginfo=info)
    return buf.getvalue()


def jpeg(seed: int) -> bytes:
    buf = io.BytesIO()
    picture(seed).save(buf, "JPEG", quality=70)
    return buf.getvalue()


def tone() -> bytes:
    rate, seconds = 8000, 0.4
    frames = b"".join(
        struct.pack("<h", int(6000 * math.sin(2 * math.pi * 440 * n / rate))) for n in range(int(rate * seconds))
    )
    fmt = struct.pack("<HHIIHH", 1, 1, rate, rate * 2, 2, 16)
    body = b"WAVE" + struct.pack("<4sI", b"fmt ", len(fmt)) + fmt + struct.pack("<4sI", b"data", len(frames)) + frames
    return b"RIFF" + struct.pack("<I", len(body)) + body


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    files = {
        # C2PA store that declares trainedAlgorithmicMedia: passes.
        "hero-family.png": builders.add_png_chunk(png(1), b"caBX", builders.c2pa_store("trainedAlgorithmicMedia")),
        # XMP digital source type only: ADC202.
        "claim-guide-cover.jpg": builders.add_jpeg_segment(
            jpeg(2), 0xE1, builders.jpeg_app1_xmp(builders.xmp_packet("trainedAlgorithmicMedia"))
        ),
        # No mark at all: ADC201.
        "office-scene.jpg": jpeg(3),
        # XMP says it is a camera capture: ADC204.
        "advisor-portrait.jpg": builders.add_jpeg_segment(
            jpeg(4), 0xE1, builders.jpeg_app1_xmp(builders.xmp_packet("digitalCapture"))
        ),
        # Generator settings in a PNG text chunk, which is not a mark: ADC201.
        "banner-draft.png": png(5, _generator_info()),
        # C2PA store with no digital source type: ADC203.
        "renewal-reminder.wav": builders.add_riff_chunk(tone(), b"C2PA", builders.c2pa_store(None)),
        # C2PA store in a JPEG APP11 segment, generated composite: passes.
        "team-collage.jpg": builders.add_jpeg_segment(
            jpeg(6), 0xEB, builders.jpeg_app11(builders.c2pa_store("compositeWithTrainedAlgorithmicMedia"))
        ),
    }
    for name, data in files.items():
        (OUT / name).write_bytes(data)
        print(f"wrote {OUT.relative_to(ROOT) / name} ({len(data):,} bytes)")


def _generator_info() -> PngInfo:
    info = PngInfo()
    info.add_text("parameters", "family at kitchen table, warm light, Steps: 30, Sampler: example, Seed: 1234")
    return info


if __name__ == "__main__":
    main()
