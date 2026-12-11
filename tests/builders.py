"""Build small media files with provenance marks, for tests and the bundled examples.

The C2PA stores built here have the JUMBF box layout and labels of a real
manifest store, with a JSON assertion in place of CBOR, and no signature.
They are stand-ins for checking where marks are found, not valid manifests.
"""

from __future__ import annotations

import json
import struct
import zlib

C2PA_TYPE = bytes.fromhex("6332706100110010800000aa00389b71")
C2PA_UUID = bytes.fromhex("d8fec3d61b0e483c92975828877ec481")
IPTC = "http://cv.iptc.org/newscodes/digitalsourcetype/"


def _box(btype: bytes, body: bytes) -> bytes:
    return struct.pack(">I4s", 8 + len(body), btype) + body


def _jumd(type_uuid: bytes, label: str) -> bytes:
    return _box(b"jumd", type_uuid + b"\x03" + label.encode() + b"\x00")


def c2pa_store(source_type: str | None = "trainedAlgorithmicMedia") -> bytes:
    action: dict[str, str] = {"action": "c2pa.created"}
    if source_type:
        action["digitalSourceType"] = IPTC + source_type
    body = _box(b"json", json.dumps({"actions": [action]}).encode())
    assertion = _box(b"jumb", _jumd(b"json" + bytes(12), "c2pa.actions") + body)
    assertions = _box(b"jumb", _jumd(b"c2as" + bytes(12), "c2pa.assertions") + assertion)
    manifest = _box(b"jumb", _jumd(b"c2ma" + bytes(12), "urn:uuid:00000000-0000-4000-8000-000000000000") + assertions)
    return _box(b"jumb", _jumd(C2PA_TYPE, "c2pa") + manifest)


def xmp_packet(source_type: str) -> bytes:
    return (
        '<?xpacket begin="" id="W5M0MpCehiHzreSzNTczkc9d"?><x:xmpmeta xmlns:x="adobe:ns:meta/">'
        '<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"><rdf:Description '
        'xmlns:Iptc4xmpExt="http://iptc.org/std/Iptc4xmpExt/2008-02-29/" '
        f'Iptc4xmpExt:DigitalSourceType="{IPTC}{source_type}"/></rdf:RDF></x:xmpmeta><?xpacket end="w"?>'
    ).encode()


def png_bytes(width: int = 4, height: int = 4) -> bytes:
    rows = (b"".join(bytes([(x * 40) % 256, (y * 40) % 256, 160]) for x in range(width)) for y in range(height))
    raw = b"".join(b"\x00" + row for row in rows)

    def chunk(ctype: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + ctype + body + struct.pack(">I", zlib.crc32(ctype + body) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


def add_png_chunk(png: bytes, ctype: bytes, body: bytes) -> bytes:
    iend = png.rindex(b"IEND") - 4
    crc = struct.pack(">I", zlib.crc32(ctype + body) & 0xFFFFFFFF)
    return png[:iend] + struct.pack(">I", len(body)) + ctype + body + crc + png[iend:]


def png_xmp_chunk(packet: bytes, compressed: bool = False) -> bytes:
    text = zlib.compress(packet) if compressed else packet
    return b"XML:com.adobe.xmp\x00" + bytes([1 if compressed else 0, 0]) + b"\x00\x00" + text


def jpeg_bytes() -> bytes:
    """A JPEG header with no image data: enough for marker parsing, not for display."""
    app0 = b"\xff\xe0" + struct.pack(">H", 16) + b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
    return b"\xff\xd8" + app0 + b"\xff\xda\x00\x02\xff\xd9"


def add_jpeg_segment(jpeg: bytes, marker: int, payload: bytes) -> bytes:
    return jpeg[:2] + bytes([0xFF, marker]) + struct.pack(">H", len(payload) + 2) + payload + jpeg[2:]


def jpeg_app11(store: bytes) -> bytes:
    return b"JP" + b"\x00\x01" + b"\x00\x00\x00\x01" + store


def jpeg_app1_xmp(packet: bytes) -> bytes:
    return b"http://ns.adobe.com/xap/1.0/\x00" + packet


def add_riff_chunk(riff: bytes, cid: bytes, body: bytes) -> bytes:
    pad = b"\x00" if len(body) % 2 else b""
    out = riff + struct.pack("<4sI", cid, len(body)) + body + pad
    return out[:4] + struct.pack("<I", len(out) - 8) + out[8:]


def wav_bytes(samples: int = 800) -> bytes:
    fmt = struct.pack("<HHIIHH", 1, 1, 8000, 16000, 2, 16)
    data = b"\x00\x00" * samples
    body = b"WAVE" + struct.pack("<4sI", b"fmt ", len(fmt)) + fmt + struct.pack("<4sI", b"data", len(data)) + data
    return b"RIFF" + struct.pack("<I", len(body)) + body


def mp4_bytes(store: bytes | None) -> bytes:
    out = _box(b"ftyp", b"isom\x00\x00\x02\x00isomiso2mp41")
    if store is not None:
        out += _box(b"uuid", C2PA_UUID + b"\x00\x00\x00\x00" + b"manifest\x00" + store)
    return out + _box(b"mdat", b"\x00" * 16)
