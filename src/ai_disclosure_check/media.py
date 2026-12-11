"""Find machine-readable provenance marks in media files, without third-party libraries.

Looks for two kinds of mark:

* a C2PA manifest store, embedded where the C2PA specification puts it
  (JPEG APP11 JUMBF segments, the PNG caBX chunk, a RIFF "C2PA" chunk in WAV
  and WebP, an ID3 GEOB frame in MP3, a C2PA uuid box in MP4/MOV), or as a
  sidecar `<file>.c2pa`;
* an IPTC digital source type in an XMP packet.

A remote manifest (an XMP dcterms:provenance URL) counts as a C2PA mark, but is
not fetched, so its source types are unknown.

It reads which digital source types the marks declare. It does not validate
C2PA signatures or certificates; use the C2PA tools for that.
"""

from __future__ import annotations

import re
import struct
import zlib
from dataclasses import dataclass, field
from pathlib import Path

C2PA_UUID = bytes.fromhex("d8fec3d61b0e483c92975828877ec481")
XMP_UUID = bytes.fromhex("be7acfcb97a942e89c71999491e3afac")
XMP_JPEG_HEADER = b"http://ns.adobe.com/xap/1.0/\x00"

SOURCE_TYPE = re.compile(rb"digitalsourcetype/([A-Za-z]+)")
XMP_SOURCE_TYPE = re.compile(
    r"DigitalSourceType\s*(?:=\s*[\"']|>\s*)\s*(?:https?://cv\.iptc\.org/newscodes/digitalsourcetype/)?([A-Za-z]+)"
)
REMOTE_MANIFEST = re.compile(r"dcterms:provenance\s*(?:=\s*[\"']|>\s*)\s*(https?://[^\"'<\s]+)")
GENERATOR_HINT = re.compile(rb"(?i)(stable[ -]?diffusion|midjourney|dall-?e|comfyui|automatic1111|firefly|imagen)")

# IPTC digital source types that describe generated or synthetic content.
GENERATED_TYPES = {
    "trainedAlgorithmicMedia",
    "compositeWithTrainedAlgorithmicMedia",
    "algorithmicMedia",
    "compositeSynthetic",
}

SUPPORTED = {".jpg", ".jpeg", ".png", ".webp", ".wav", ".mp3", ".mp4", ".m4a", ".mov"}


@dataclass
class Marks:
    path: Path
    format: str
    supported: bool = True
    c2pa: bool = False
    c2pa_where: str = ""
    c2pa_source_types: list[str] = field(default_factory=list)
    xmp: bool = False
    xmp_source_types: list[str] = field(default_factory=list)
    generator_hint: str = ""
    remote_manifest: bool = False
    error: str = ""

    @property
    def source_types(self) -> list[str]:
        return list(dict.fromkeys([*self.c2pa_source_types, *self.xmp_source_types]))

    @property
    def declares_generated(self) -> bool:
        return any(t in GENERATED_TYPES for t in self.source_types)


def _source_types(blob: bytes) -> list[str]:
    return list(dict.fromkeys(m.decode("ascii") for m in SOURCE_TYPE.findall(blob)))


def _add_xmp(marks: Marks, packet: bytes) -> None:
    marks.xmp = True
    text = packet.decode("utf-8", errors="ignore")
    for value in XMP_SOURCE_TYPE.findall(text):
        if value not in marks.xmp_source_types:
            marks.xmp_source_types.append(value)
    remote = REMOTE_MANIFEST.search(text)
    if remote and not marks.c2pa:
        marks.c2pa = True
        marks.c2pa_where = f"remote manifest {remote.group(1)} (not fetched)"
        marks.remote_manifest = True


def _add_c2pa(marks: Marks, blob: bytes, where: str) -> None:
    marks.c2pa = True
    marks.c2pa_where = marks.c2pa_where or where
    for t in _source_types(blob):
        if t not in marks.c2pa_source_types:
            marks.c2pa_source_types.append(t)


def _jpeg(data: bytes, marks: Marks) -> None:
    if not data.startswith(b"\xff\xd8"):
        raise ValueError("not a JPEG (no start-of-image marker)")
    pos = 2
    c2pa = bytearray()
    while pos + 4 <= len(data):
        if data[pos] != 0xFF:
            raise ValueError(f"bad JPEG segment marker at byte {pos}")
        marker = data[pos + 1]
        if marker == 0xFF:  # fill byte
            pos += 1
            continue
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
            pos += 2
            continue
        if marker in (0xDA, 0xD9):  # start of scan or end of image: no more metadata
            break
        (length,) = struct.unpack(">H", data[pos + 2 : pos + 4])
        payload = data[pos + 4 : pos + 2 + length]
        if marker == 0xEB and payload[:2] == b"JP":  # APP11 JUMBF
            c2pa += payload[8:]
        elif marker == 0xE1 and payload.startswith(XMP_JPEG_HEADER):
            _add_xmp(marks, payload[len(XMP_JPEG_HEADER) :])
        pos += 2 + length
    if c2pa and b"c2pa" in c2pa:
        _add_c2pa(marks, bytes(c2pa), "JPEG APP11")


def _png(data: bytes, marks: Marks) -> None:
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("not a PNG (bad signature)")
    pos = 8
    while pos + 8 <= len(data):
        length, ctype = struct.unpack(">I4s", data[pos : pos + 8])
        body = data[pos + 8 : pos + 8 + length]
        if ctype == b"caBX":
            _add_c2pa(marks, body, "PNG caBX chunk")
        elif ctype == b"iTXt":
            keyword, _, rest = body.partition(b"\x00")
            if keyword == b"XML:com.adobe.xmp" and len(rest) >= 2:
                compressed = rest[0] == 1
                # skip compression flag, method, language tag and translated keyword
                text = rest[2:].split(b"\x00", 2)[-1]
                _add_xmp(marks, zlib.decompress(text) if compressed else text)
            elif GENERATOR_HINT.search(body):
                marks.generator_hint = marks.generator_hint or f"iTXt {keyword.decode('latin-1')}"
        elif ctype == b"tEXt":
            keyword = body.partition(b"\x00")[0].decode("latin-1")
            if keyword.lower() in {"parameters", "prompt", "workflow"} or GENERATOR_HINT.search(body):
                marks.generator_hint = marks.generator_hint or f"tEXt {keyword}"
        elif ctype == b"IEND":
            break
        pos += 12 + length


def _riff(data: bytes, marks: Marks) -> None:
    if data[:4] != b"RIFF" or len(data) < 12:
        raise ValueError("not a RIFF file")
    pos = 12
    while pos + 8 <= len(data):
        cid, size = struct.unpack("<4sI", data[pos : pos + 8])
        body = data[pos + 8 : pos + 8 + size]
        if cid == b"C2PA":
            _add_c2pa(marks, body, f"RIFF C2PA chunk ({marks.format})")
        elif cid in (b"XMP ", b"_PMX", b"iXML") and b"xmpmeta" in body:
            _add_xmp(marks, body)
        pos += 8 + size + (size & 1)


def _mp3(data: bytes, marks: Marks) -> None:
    if data[:3] != b"ID3":
        return  # no ID3v2 tag, so nowhere for a mark to be
    size = (data[6] << 21) | (data[7] << 14) | (data[8] << 7) | data[9]
    tag = data[10 : 10 + size]
    if b"application/c2pa" in tag or b"application/x-c2pa-manifest-store" in tag:
        _add_c2pa(marks, tag, "ID3 GEOB frame")
    if b"xmpmeta" in tag:
        _add_xmp(marks, tag)


def _bmff(data: bytes, marks: Marks, end: int | None = None, pos: int = 0) -> None:
    end = len(data) if end is None else end
    while pos + 8 <= end:
        size, btype = struct.unpack(">I4s", data[pos : pos + 8])
        header = 8
        if size == 1:
            (size,) = struct.unpack(">Q", data[pos + 8 : pos + 16])
            header = 16
        elif size == 0:
            size = end - pos
        if size < header:
            raise ValueError(f"bad box size at byte {pos}")
        if btype == b"uuid":
            uid = data[pos + header : pos + header + 16]
            body = data[pos + header + 16 : pos + size]
            if uid == C2PA_UUID:
                _add_c2pa(marks, body, "ISO BMFF uuid box")
            elif uid == XMP_UUID:
                _add_xmp(marks, body)
        elif btype in (b"moov", b"udta", b"meta"):
            inner = pos + header + (4 if btype == b"meta" else 0)
            _bmff(data, marks, pos + size, inner)
        elif btype == b"XMP_":
            _add_xmp(marks, data[pos + header : pos + size])
        pos += size


def read_marks(path: Path) -> Marks:
    suffix = path.suffix.lower()
    marks = Marks(path, suffix.lstrip(".") or "unknown", supported=suffix in SUPPORTED)
    sidecar = path.with_name(path.name + ".c2pa")
    if sidecar.is_file():
        _add_c2pa(marks, sidecar.read_bytes(), f"sidecar {sidecar.name}")
    if not marks.supported:
        return marks
    data = path.read_bytes()
    try:
        if suffix in (".jpg", ".jpeg"):
            _jpeg(data, marks)
        elif suffix == ".png":
            _png(data, marks)
        elif suffix in (".wav", ".webp"):
            _riff(data, marks)
        elif suffix == ".mp3":
            _mp3(data, marks)
        else:
            _bmff(data, marks)
    except (ValueError, struct.error, zlib.error) as exc:
        marks.error = str(exc)
    return marks
