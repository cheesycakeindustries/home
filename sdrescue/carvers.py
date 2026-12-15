"""Erkennung von Dateianfaengen und Bestimmung des Dateiendes.

Jeder Carver bekommt read(offset, length), den absoluten Startoffset und die
maximale Groesse. Er liefert ein Carved-Objekt oder None.
"""

import struct

from .tiff import parse_tiff

MiB = 1 << 20


class Carved:
    def __init__(self, ext, size, kind, date="", camera="", note=""):
        self.ext = ext
        self.size = size
        self.kind = kind      # Gruppe: foto, raw, video
        self.date = date      # "YYYY:MM:DD HH:MM:SS" aus EXIF, falls vorhanden
        self.camera = camera
        self.note = note      # z.B. "unvollstaendig"


# ---------------------------------------------------------------- JPEG
JPEG_MAX = 100 * MiB


def carve_jpeg(read, off, limit):
    if read(off, 3) != b"\xff\xd8\xff":
        return None
    limit = min(limit, JPEG_MAX)
    pos = off + 2
    exif = None
    saw_sos = False
    # 1) Header-Segmente bis zum ersten Start-of-Scan
    while pos - off < limit:
        m = read(pos, 4)
        if len(m) < 4 or m[0] != 0xFF:
            return None
        marker = m[1]
        if marker == 0xFF:
            pos += 1
            continue
        if marker in (0x01,) or 0xD0 <= marker <= 0xD7:
            pos += 2
            continue
        if marker in (0xD8, 0xD9):
            return None
        length = struct.unpack(">H", m[2:4])[0]
        if length < 2:
            return None
        if marker == 0xE1 and exif is None:
            head = read(pos + 4, 6)
            if head == b"Exif\0\0":
                tiff_base = pos + 10
                exif = parse_tiff(read, tiff_base, length - 8)
        pos += 2 + length
        if marker == 0xDA:
            saw_sos = True
            break
    if not saw_sos:
        return None

    # 2) Entropie-codierte Daten bis zum End-of-Image (FFD9) durchsuchen
    BLK = 256 * 1024
    note = ""
    end = None
    while end is None and pos - off < limit:
        buf = read(pos, BLK)
        n = len(buf)
        if n < 2:
            break
        i = 0
        advance = None
        while True:
            i = buf.find(b"\xff", i)
            if i < 0:
                advance = n
                break
            if i >= n - 1:
                advance = i
                break
            b = buf[i + 1]
            if b == 0x00 or 0xD0 <= b <= 0xD7:
                i += 2
                continue
            if b == 0xFF:
                i += 1
                continue
            if b == 0xD9:
                end = pos + i + 2
                break
            if b == 0xD8:
                # neuer Bildanfang -> diese Datei ist abgeschnitten/fragmentiert
                end = pos + i
                note = "unvollstaendig"
                break
            # weiteres Segment (z.B. progressive JPEGs: DHT, SOS ...)
            if i + 4 > n:
                advance = i
                break
            seg_len = struct.unpack(">H", buf[i + 2:i + 4])[0]
            if seg_len < 2:
                return None
            nxt = i + 2 + seg_len
            if nxt >= n:
                advance = nxt
                break
            i = nxt
        if end is None:
            if advance == 0:
                break
            pos += advance
    if end is None:
        return None
    size = end - off
    if size < 512:
        return None
    date = exif.datetime if exif else ""
    camera = (exif.make + " " + exif.model).strip() if exif else ""
    return Carved("jpg", size, "foto", date, camera, note)


# ---------------------------------------------------------------- TIFF / RAW
RAW_MAX = 400 * MiB

MAKE_EXT = {
    "SONY": "arw",
    "NIKON": "nef",
    "PENTAX": "pef",
    "RICOH": "pef",
    "SAMSUNG": "srw",
    "LEICA": "dng",
}


def carve_tiff(read, off, limit):
    info = parse_tiff(read, off, min(limit, RAW_MAX))
    if info is None or info.end < 1024:
        return None
    make = info.make.upper()
    if info.is_cr2:
        ext = "cr2"
    elif info.is_dng:
        ext = "dng"
    else:
        ext = next((v for k, v in MAKE_EXT.items() if make.startswith(k)), "tif")
    kind = "raw" if ext != "tif" else "foto"
    camera = (info.make + " " + info.model).strip()
    return Carved(ext, info.end, kind, info.datetime, camera)


# ---------------------------------------------------------------- PNG
PNG_SIG = b"\x89PNG\r\n\x1a\n"
PNG_MAX = 200 * MiB


def carve_png(read, off, limit):
    if read(off, 8) != PNG_SIG:
        return None
    limit = min(limit, PNG_MAX)
    pos = off + 8
    first = True
    while pos - off < limit:
        hdr = read(pos, 8)
        if len(hdr) < 8:
            return None
        length = struct.unpack(">I", hdr[:4])[0]
        ctype = hdr[4:8]
        if not ctype.isalpha() or (first and ctype != b"IHDR"):
            return None
        first = False
        pos += 12 + length
        if ctype == b"IEND":
            return Carved("png", pos - off, "foto")
    return None


# ---------------------------------------------------------------- MP4 / MOV / HEIC / CR3
BMFF_MAX = 64 * 1024 * MiB
BMFF_TOP = {b"ftyp", b"moov", b"mdat", b"free", b"skip", b"wide", b"uuid", b"meta",
            b"pdin", b"moof", b"mfra", b"styp", b"sidx", b"prft", b"emsg", b"udta",
            b"pnot", b"junk", b"PICT", b"mfro"}


def carve_bmff(read, off, limit):
    hdr = read(off, 16)
    if len(hdr) < 16 or hdr[4:8] != b"ftyp":
        return None
    brand = hdr[8:12]
    limit = min(limit, BMFF_MAX)
    pos = off
    seen = set()
    while pos - off < limit:
        h = read(pos, 16)
        if len(h) < 8:
            break
        size = struct.unpack(">I", h[:4])[0]
        typ = h[4:8]
        if typ not in BMFF_TOP:
            break
        if size == 1:
            if len(h) < 16:
                break
            size = struct.unpack(">Q", h[8:16])[0]
        elif size == 0:
            break  # "bis Dateiende" - beim Carving nicht bestimmbar
        if size < 8 or pos + size - off > limit:
            break
        seen.add(typ)
        pos += size
    size = pos - off
    if brand in (b"heic", b"heix", b"mif1", b"msf1", b"heim", b"heis"):
        ext, kind, ok = "heic", "foto", b"meta" in seen
    elif brand == b"crx ":
        ext, kind, ok = "cr3", "raw", b"moov" in seen
    elif brand == b"qt  ":
        ext, kind, ok = "mov", "video", b"mdat" in seen
    else:
        ext, kind, ok = "mp4", "video", b"mdat" in seen
    if not ok:
        return None
    note = "" if b"moov" in seen or b"meta" in seen else "unvollstaendig"
    return Carved(ext, size, kind, note=note)


# ---------------------------------------------------------------- Registry
FILE_TYPES = {
    "jpg": "JPEG-Fotos",
    "raw": "RAW-Fotos (ARW, NEF, CR2, DNG, CR3 ...)",
    "png": "PNG-Bilder",
    "video": "Videos (MP4, MOV) und HEIC",
}


def detect(read, buf, k, off, limit, enabled):
    """Prueft die Signatur am Sektoranfang buf[k:] und ruft den passenden Carver."""
    head = buf[k:k + 12]
    if head[:3] == b"\xff\xd8\xff" and "jpg" in enabled:
        return carve_jpeg(read, off, limit)
    if head[:4] in (b"II*\0", b"MM\0*") and ("raw" in enabled or "jpg" in enabled):
        res = carve_tiff(read, off, limit)
        if res and ((res.kind == "raw" and "raw" in enabled) or (res.kind == "foto" and "jpg" in enabled)):
            return res
        return None
    if head[:8] == PNG_SIG and "png" in enabled:
        return carve_png(read, off, limit)
    if head[4:8] == b"ftyp" and ("video" in enabled or "raw" in enabled):
        res = carve_bmff(read, off, limit)
        if res and ((res.ext == "cr3" and "raw" in enabled) or (res.ext != "cr3" and "video" in enabled)):
            return res
    return None
