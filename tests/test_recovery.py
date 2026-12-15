"""End-to-end-Test: baut ein kuenstliches Karten-Abbild (Zufallsdaten + Dateien
an Sektorgrenzen, wie nach einem Schnellformat) und prueft, ob alle Dateien
bitgenau wiederhergestellt werden."""

import io
import os
import random
import shutil
import subprocess

import pytest
from PIL import Image

from sdrescue.scanner import scan

SECTOR = 512


def _photo(w, h, seed):
    rnd = random.Random(seed)
    img = Image.new("RGB", (w, h))
    img.putdata([(rnd.randrange(256), (x * 7) % 256, (x * 3) % 256) for x in range(w * h)])
    return img


def _jpeg(seed, progressive=False):
    img = _photo(400, 300, seed)
    exif = Image.Exif()
    exif[0x010F] = "SONY"
    exif[0x0110] = "ILCE-7"
    exif[0x0132] = "2026:05:14 15:30:12"
    thumb = io.BytesIO()
    img.resize((80, 60)).save(thumb, "JPEG")
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=90, exif=exif, progressive=progressive)
    return buf.getvalue()


def _fake_arw(seed):
    img = _photo(300, 200, seed)
    buf = io.BytesIO()
    img.save(buf, "TIFF", tiffinfo={0x010F: "SONY", 0x0110: "ILCE-7M3", 0x0132: "2026:06:01 10:00:00"})
    return buf.getvalue()


def _png(seed):
    buf = io.BytesIO()
    _photo(200, 150, seed).save(buf, "PNG")
    return buf.getvalue()


def _mp4(tmp_path):
    if not shutil.which("ffmpeg"):
        return None
    out = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=duration=2:size=320x240:rate=25",
                    "-pix_fmt", "yuv420p", str(out)], check=True)
    return out.read_bytes()


@pytest.fixture
def card(tmp_path):
    rnd = random.Random(1)
    files = [("jpg", _jpeg(1)), ("jpg", _jpeg(2, progressive=True)), ("arw", _fake_arw(3)), ("png", _png(4))]
    mp4 = _mp4(tmp_path)
    if mp4:
        files.append(("mp4", mp4))
    image = bytearray(rnd.randbytes(64 * 1024))  # "neues" Dateisystem am Anfang
    placed = []
    for ext, data in files:
        image += rnd.randbytes(rnd.randrange(1, 40) * SECTOR)  # alter Datenmuell
        placed.append((len(image), ext, data))
        image += data
        image += b"\0" * (-len(image) % SECTOR)
    image += rnd.randbytes(100 * SECTOR)
    path = tmp_path / "card.img"
    path.write_bytes(bytes(image))
    return path, placed


def test_recovers_all_files_bit_exact(card, tmp_path):
    path, placed = card
    out = tmp_path / "out"
    stats = scan(str(path), str(out))
    recovered = {}
    for ext_dir in os.listdir(out):
        d = out / ext_dir
        if d.is_dir():
            for f in os.listdir(d):
                recovered[f] = (d / f).read_bytes()
    datas = list(recovered.values())
    for off, ext, data in placed:
        assert data in datas, f"{ext} bei {off} nicht (bitgenau) gefunden"
    assert stats.found == len(placed)
    assert (out / "bericht.csv").exists()
    names = " ".join(recovered)
    assert "20260514_153012" in names   # Datum aus EXIF im Dateinamen
    assert any(n.endswith(".arw") for n in recovered)


def test_truncated_jpeg_is_marked(tmp_path):
    a, b = _jpeg(5), _jpeg(6)
    cut = (len(a) // 2) // SECTOR * SECTOR
    image = a[:cut] + b + b"\0" * 4096   # Datei a wurde durch b ueberschrieben
    p = tmp_path / "c.img"
    p.write_bytes(image)
    found = []
    scan(str(p), None, on_found=lambda off, res, path: found.append((off, res)))
    assert found[0][1].note == "unvollstaendig"
    assert found[1][0] == cut and found[1][1].size == len(b)
