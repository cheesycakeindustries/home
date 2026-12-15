"""Minimaler TIFF/EXIF-Parser.

Wird gebraucht, um
- das Dateiende TIFF-basierter RAW-Dateien (Sony ARW, Nikon NEF, Canon CR2, DNG)
  zu bestimmen: das Ende ist der hoechste Offset aller Datenbloecke,
- Aufnahmedatum, Hersteller und Modell aus EXIF zu lesen.
"""

import struct

TYPE_SIZES = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8,
              11: 4, 12: 8, 13: 4, 16: 8, 17: 8, 18: 8}

IFD_POINTER_TAGS = {0x8769, 0x8825, 0xA005, 0x014A}  # Exif, GPS, Interop, SubIFDs
DATA_PAIRS = [(0x0111, 0x0117),  # StripOffsets / StripByteCounts
              (0x0144, 0x0145),  # TileOffsets / TileByteCounts
              (0x0201, 0x0202),  # JPEGInterchangeFormat / ...Length (Vorschau)
              (0x7200, 0x7201)]  # Sony SR2SubIFDOffset / Length
TAG_MAKE, TAG_MODEL, TAG_DATETIME, TAG_DATETIME_ORIG = 0x010F, 0x0110, 0x0132, 0x9003
TAG_DNG_VERSION, TAG_DNG_PRIVATE = 0xC612, 0xC634

MAX_IFDS = 64
MAX_ENTRIES = 1000


class TiffInfo:
    def __init__(self):
        self.end = 0          # relativ zum TIFF-Header
        self.make = ""
        self.model = ""
        self.datetime = ""
        self.is_dng = False
        self.is_cr2 = False
        self.ifds = 0


def _ascii(raw):
    return raw.split(b"\0", 1)[0].decode("ascii", "replace").strip()


def parse_tiff(read, base, limit):
    """Parst ein TIFF ab absolutem Offset base.

    read(offset, length) liest absolute Bytes, limit ist die maximal erlaubte
    relative Groesse. Gibt TiffInfo oder None (kein gueltiges TIFF) zurueck.
    """
    hdr = read(base, 16)
    if len(hdr) < 8:
        return None
    if hdr[:4] == b"II*\0":
        e = "<"
    elif hdr[:4] == b"MM\0*":
        e = ">"
    else:
        return None
    info = TiffInfo()
    info.is_cr2 = hdr[8:10] == b"CR"
    first = struct.unpack(e + "I", hdr[4:8])[0]
    if first < 8 or first >= limit:
        return None

    u16 = struct.Struct(e + "H")
    u32 = struct.Struct(e + "I")
    entry_struct = struct.Struct(e + "HHI4s")

    def values(typ, count, raw_value):
        """Liest Ganzzahl-Arrays (SHORT/LONG) eines Eintrags."""
        if typ not in (3, 4, 13) or count == 0 or count > 100000:
            return []
        size = TYPE_SIZES[typ]
        total = size * count
        if total <= 4:
            data = raw_value[:total]
        else:
            off = u32.unpack(raw_value)[0]
            if off + total > limit:
                return []
            data = read(base + off, total)
            if len(data) < total:
                return []
        fmt = e + ("H" if size == 2 else "I") * count
        return list(struct.unpack(fmt, data))

    max_end = 8
    queue = [first]
    seen = set()
    bad_entries = good_entries = 0
    while queue and len(seen) < MAX_IFDS:
        ifd = queue.pop(0)
        if ifd in seen or ifd < 8 or ifd + 2 > limit:
            continue
        seen.add(ifd)
        n_raw = read(base + ifd, 2)
        if len(n_raw) < 2:
            continue
        n = u16.unpack(n_raw)[0]
        if n == 0 or n > MAX_ENTRIES:
            bad_entries += 1
            continue
        table = read(base + ifd + 2, n * 12 + 4)
        if len(table) < n * 12 + 4:
            continue
        max_end = max(max_end, ifd + 2 + n * 12 + 4)
        tags = {}
        for i in range(n):
            tag, typ, count, raw_value = entry_struct.unpack_from(table, i * 12)
            if typ not in TYPE_SIZES:
                bad_entries += 1
                continue
            size = TYPE_SIZES[typ] * count
            if size > 4:
                off = u32.unpack(raw_value)[0]
                if off + size > limit:
                    bad_entries += 1
                    continue
                max_end = max(max_end, off + size)
            good_entries += 1
            tags[tag] = (typ, count, raw_value)

            if tag in (TAG_MAKE, TAG_MODEL, TAG_DATETIME, TAG_DATETIME_ORIG) and typ == 2:
                raw = raw_value[:count] if size <= 4 else read(base + u32.unpack(raw_value)[0], min(count, 64))
                text = _ascii(raw)
                if tag == TAG_MAKE:
                    info.make = text
                elif tag == TAG_MODEL:
                    info.model = text
                elif tag == TAG_DATETIME_ORIG or (tag == TAG_DATETIME and not info.datetime):
                    info.datetime = text
            elif tag == TAG_DNG_VERSION:
                info.is_dng = True

            if tag in IFD_POINTER_TAGS:
                queue.extend(v for v in values(typ, count, raw_value) if 8 <= v < limit)
            elif tag == TAG_DNG_PRIVATE and count == 1 and typ in (4, 13):
                # bei Sony zeigt DNGPrivateData auf das SR2Private-IFD
                queue.append(u32.unpack(raw_value)[0])

        for off_tag, len_tag in DATA_PAIRS:
            if off_tag in tags and len_tag in tags:
                offs = values(*tags[off_tag])
                lens = values(*tags[len_tag])
                for o, l in zip(offs, lens):
                    if 0 < o and o + l <= limit:
                        max_end = max(max_end, o + l)

        nxt = u32.unpack(table[n * 12: n * 12 + 4])[0]
        if nxt:
            queue.append(nxt)

    if good_entries < 3 or bad_entries > good_entries:
        return None
    info.end = max_end
    info.ifds = len(seen)
    return info
