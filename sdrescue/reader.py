"""Nur-lesender Zugriff auf Geraete (SD-Karte) oder Abbilddateien.

- liest immer an Sektorgrenzen ausgerichtet (noetig fuer Rohgeraete unter Windows)
- defekte Sektoren werden mit Nullen gefuellt statt abzubrechen
- kleiner Block-Cache, damit die Parser viele kleine Lesezugriffe machen koennen
"""

import os
import sys
from collections import OrderedDict

SECTOR = 512
BLOCK = 1 << 20  # 1 MiB


def _windows_device_size(fd):
    try:
        import ctypes
        import msvcrt
        from ctypes import wintypes

        handle = msvcrt.get_osfhandle(fd)
        length = ctypes.c_longlong(0)
        returned = wintypes.DWORD(0)
        IOCTL_DISK_GET_LENGTH_INFO = 0x0007405C
        ok = ctypes.windll.kernel32.DeviceIoControl(
            wintypes.HANDLE(handle), IOCTL_DISK_GET_LENGTH_INFO, None, 0,
            ctypes.byref(length), ctypes.sizeof(length), ctypes.byref(returned), None)
        if ok and length.value > 0:
            return length.value
    except Exception:
        pass
    return None


class Source:
    def __init__(self, path, cache_blocks=64):
        self.path = path
        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0)
        self.fd = os.open(path, flags)
        self.size = self._detect_size()
        self.bad_sectors = 0
        self._cache = OrderedDict()
        self._cache_blocks = cache_blocks

    def _detect_size(self):
        size = None
        try:
            size = os.lseek(self.fd, 0, os.SEEK_END)
            os.lseek(self.fd, 0, os.SEEK_SET)
        except OSError:
            size = None
        if not size and sys.platform == "win32":
            size = _windows_device_size(self.fd)
        return size or None

    def close(self):
        try:
            os.close(self.fd)
        except OSError:
            pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    # ------------------------------------------------------------------
    def _raw_read(self, offset, length):
        os.lseek(self.fd, offset, os.SEEK_SET)
        out = bytearray()
        while len(out) < length:
            chunk = os.read(self.fd, length - len(out))
            if not chunk:
                break
            out += chunk
        return bytes(out)

    def _load_block(self, index):
        offset = index * BLOCK
        length = BLOCK
        if self.size is not None:
            if offset >= self.size:
                return b""
            length = min(BLOCK, self.size - offset)
            # Rohgeraete verlangen Vielfache der Sektorgroesse
            length = (length + SECTOR - 1) // SECTOR * SECTOR
        try:
            data = self._raw_read(offset, length)
        except OSError:
            data = self._read_sector_by_sector(offset, length)
        if self.size is not None:
            data = data[: self.size - offset]
        return data

    def _read_sector_by_sector(self, offset, length):
        out = bytearray()
        failed = 0
        for pos in range(offset, offset + length, SECTOR):
            try:
                chunk = self._raw_read(pos, SECTOR)
            except OSError:
                chunk = None
            if chunk is None:
                failed += 1
                out += b"\0" * SECTOR
                continue
            if not chunk:  # Ende des Mediums
                break
            out += chunk
        if failed and self.size is None and failed * SECTOR >= length:
            # Groesse unbekannt und kompletter Block unlesbar: als Ende werten
            return b""
        self.bad_sectors += failed
        return bytes(out)

    def _block(self, index):
        blk = self._cache.get(index)
        if blk is not None:
            self._cache.move_to_end(index)
            return blk
        blk = self._load_block(index)
        self._cache[index] = blk
        if len(self._cache) > self._cache_blocks:
            self._cache.popitem(last=False)
        return blk

    def read(self, offset, length):
        """Liest length Bytes ab offset (kuerzer am Ende des Mediums)."""
        if length <= 0:
            return b""
        parts = []
        end = offset + length
        pos = offset
        while pos < end:
            index = pos // BLOCK
            blk = self._block(index)
            start = pos - index * BLOCK
            if start >= len(blk):
                break
            piece = blk[start: start + (end - pos)]
            parts.append(piece)
            pos += len(piece)
            if len(blk) < BLOCK:  # letzter Block
                break
        return b"".join(parts)
