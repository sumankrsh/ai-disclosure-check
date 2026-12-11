from ai_disclosure_check.media import read_marks
from tests import builders as b


def test_png_c2pa_chunk_with_generated_source_type(tmp_path):
    f = tmp_path / "a.png"
    f.write_bytes(b.add_png_chunk(b.png_bytes(), b"caBX", b.c2pa_store("trainedAlgorithmicMedia")))
    m = read_marks(f)
    assert m.c2pa and m.c2pa_where == "PNG caBX chunk"
    assert m.c2pa_source_types == ["trainedAlgorithmicMedia"] and m.declares_generated


def test_png_xmp_compressed_and_plain(tmp_path):
    for compressed in (False, True):
        f = tmp_path / f"x{compressed}.png"
        chunk = b.png_xmp_chunk(b.xmp_packet("compositeSynthetic"), compressed=compressed)
        f.write_bytes(b.add_png_chunk(b.png_bytes(), b"iTXt", chunk))
        m = read_marks(f)
        assert not m.c2pa and m.xmp and m.xmp_source_types == ["compositeSynthetic"]


def test_jpeg_app11_and_xmp_and_a_camera_capture(tmp_path):
    jpg = b.add_jpeg_segment(b.jpeg_bytes(), 0xEB, b.jpeg_app11(b.c2pa_store("algorithmicMedia")))
    jpg = b.add_jpeg_segment(jpg, 0xE1, b.jpeg_app1_xmp(b.xmp_packet("digitalCapture")))
    f = tmp_path / "a.jpg"
    f.write_bytes(jpg)
    m = read_marks(f)
    assert m.c2pa_where == "JPEG APP11" and m.c2pa_source_types == ["algorithmicMedia"]
    assert m.xmp_source_types == ["digitalCapture"]
    assert m.source_types == ["algorithmicMedia", "digitalCapture"]


def test_wav_mp4_and_mp3_containers(tmp_path):
    wav = tmp_path / "a.wav"
    wav.write_bytes(b.add_riff_chunk(b.wav_bytes(), b"C2PA", b.c2pa_store(None)))
    m = read_marks(wav)
    assert m.c2pa and m.c2pa_source_types == [] and not m.declares_generated

    mp4 = tmp_path / "a.mp4"
    mp4.write_bytes(b.mp4_bytes(b.c2pa_store("trainedAlgorithmicMedia")))
    assert read_marks(mp4).c2pa_where == "ISO BMFF uuid box"
    plain = tmp_path / "b.mp4"
    plain.write_bytes(b.mp4_bytes(None))
    assert not read_marks(plain).c2pa

    frame = b"GEOB" + (40).to_bytes(4, "big") + b"\x00\x00" + b"\x00application/c2pa\x00c2pa\x00\x00" + bytes(13)
    size = len(frame)
    syncsafe = bytes([(size >> 21) & 0x7F, (size >> 14) & 0x7F, (size >> 7) & 0x7F, size & 0x7F])
    mp3 = tmp_path / "a.mp3"
    mp3.write_bytes(b"ID3\x04\x00\x00" + syncsafe + frame + b"\xff\xfb" + bytes(20))
    assert read_marks(mp3).c2pa_where == "ID3 GEOB frame"


def test_sidecar_manifest_and_remote_manifest(tmp_path):
    f = tmp_path / "a.jpg"
    f.write_bytes(b.jpeg_bytes())
    assert not read_marks(f).c2pa
    (tmp_path / "a.jpg.c2pa").write_bytes(b.c2pa_store("trainedAlgorithmicMedia"))
    m = read_marks(f)
    assert m.c2pa_where == "sidecar a.jpg.c2pa" and m.declares_generated

    packet = b'<x:xmpmeta><rdf:Description dcterms:provenance="https://cdn.example.test/a.c2pa"/></x:xmpmeta>'
    g = tmp_path / "remote.png"
    g.write_bytes(b.add_png_chunk(b.png_bytes(), b"iTXt", b.png_xmp_chunk(packet)))
    m = read_marks(g)
    assert m.c2pa and m.remote_manifest and "not fetched" in m.c2pa_where


def test_broken_and_unsupported_files_do_not_crash(tmp_path):
    bad = tmp_path / "bad.jpg"
    bad.write_bytes(b"not a jpeg at all")
    assert "not a JPEG" in read_marks(bad).error
    truncated = tmp_path / "cut.png"
    truncated.write_bytes(b.png_bytes()[:30])
    assert not read_marks(truncated).c2pa  # read as far as it goes, without raising
    gif = tmp_path / "a.gif"
    gif.write_bytes(b"GIF89a")
    assert not read_marks(gif).supported


def test_webp_c2pa_chunk(tmp_path):
    riff = b"RIFF" + (4).to_bytes(4, "little") + b"WEBP"
    f = tmp_path / "a.webp"
    f.write_bytes(b.add_riff_chunk(riff, b"C2PA", b.c2pa_store("trainedAlgorithmicMedia")))
    m = read_marks(f)
    assert m.c2pa_where == "RIFF C2PA chunk (webp)" and m.declares_generated
