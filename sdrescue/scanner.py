"""Durchsucht eine Quelle Sektor fuer Sektor und speichert gefundene Dateien."""

import csv
import os
import re
import time

from .carvers import detect, FILE_TYPES
from .reader import Source, SECTOR

CHUNK = 8 << 20  # 8 MiB pro Durchgang
_FIRST_BYTE = re.compile(rb"[\xffIM\x89]")


class Stats:
    def __init__(self):
        self.position = 0
        self.total = None
        self.found = 0
        self.bytes_found = 0
        self.by_ext = {}
        self.started = time.time()
        self.bad_sectors = 0


def _filename(off, res):
    if res.date and len(res.date) >= 19 and res.date[:4].isdigit() and res.date[:4] != "0000":
        d = res.date[:19].replace(":", "").replace(" ", "_")  # 20260514_153012
        name = f"{d}_{off:010x}"
    else:
        name = f"f{off:010x}"
    if res.note:
        name += "_" + res.note
    return f"{name}.{res.ext}"


def _copy(src, off, size, path):
    with open(path, "wb") as out:
        pos = off
        end = off + size
        while pos < end:
            data = src.read(pos, min(4 << 20, end - pos))
            if not data:
                break
            out.write(data)
            pos += len(data)


def scan(source_path, out_dir=None, enabled=None, min_size=0, start=0,
         on_progress=None, on_found=None, should_stop=None, dry_run=False):
    """Hauptfunktion. out_dir=None oder dry_run=True: nur auflisten.

    on_progress(stats), on_found(offset, carved, path) und should_stop() sind
    optionale Callbacks (fuer GUI/CLI).
    """
    enabled = set(enabled or FILE_TYPES)
    stats = Stats()
    report = None
    if out_dir and not dry_run:
        os.makedirs(out_dir, exist_ok=True)
        report_file = open(os.path.join(out_dir, "bericht.csv"), "w", newline="", encoding="utf-8")
        report = csv.writer(report_file, delimiter=";")
        report.writerow(["datei", "typ", "offset", "groesse_bytes", "aufnahmedatum", "kamera", "hinweis"])

    try:
        with Source(source_path) as src:
            stats.total = src.size
            limit_total = src.size
            pos = start - start % SECTOR
            skip_until = pos
            last_report = 0.0
            while True:
                if should_stop and should_stop():
                    break
                buf = src.read(pos, CHUNK)
                if not buf:
                    break
                n = len(buf)
                cand = {m.start() for m in _FIRST_BYTE.finditer(buf[0::SECTOR])}
                byte4 = buf[4::SECTOR]
                i = byte4.find(b"f")
                while i >= 0:
                    cand.add(i)
                    i = byte4.find(b"f", i + 1)
                for idx in sorted(cand):
                    k = idx * SECTOR
                    off = pos + k
                    if off < skip_until:
                        continue
                    limit = (limit_total - off) if limit_total else (1 << 40)
                    try:
                        res = detect(src.read, buf, k, off, limit, enabled)
                    except Exception:
                        res = None
                    if res is None or res.size < min_size:
                        continue
                    path = None
                    if report is not None:
                        sub = os.path.join(out_dir, res.ext)
                        os.makedirs(sub, exist_ok=True)
                        path = os.path.join(sub, _filename(off, res))
                        _copy(src, off, res.size, path)
                        report.writerow([os.path.relpath(path, out_dir), res.ext, off, res.size,
                                         res.date, res.camera, res.note])
                        report_file.flush()
                    stats.found += 1
                    stats.bytes_found += res.size
                    stats.by_ext[res.ext] = stats.by_ext.get(res.ext, 0) + 1
                    if on_found:
                        on_found(off, res, path)
                    end = off + res.size
                    skip_until = (end + SECTOR - 1) // SECTOR * SECTOR
                    if should_stop and should_stop():
                        break
                pos = max(pos + n, skip_until)
                stats.position = pos
                stats.bad_sectors = src.bad_sectors
                now = time.time()
                if on_progress and now - last_report > 0.3:
                    last_report = now
                    on_progress(stats)
                if limit_total and pos >= limit_total:
                    break
            stats.bad_sectors = src.bad_sectors
            if on_progress:
                on_progress(stats)
    finally:
        if report is not None:
            report_file.close()
    return stats


def make_image(source_path, image_path, on_progress=None, should_stop=None):
    """Erstellt eine 1:1-Kopie (Abbild) der Karte. Unlesbare Sektoren -> Nullen."""
    stats = Stats()
    with Source(source_path, cache_blocks=4) as src, open(image_path, "wb") as out:
        stats.total = src.size
        pos = 0
        last = 0.0
        while True:
            if should_stop and should_stop():
                break
            data = src.read(pos, 4 << 20)
            if not data:
                break
            out.write(data)
            pos += len(data)
            stats.position = pos
            stats.bad_sectors = src.bad_sectors
            if on_progress and time.time() - last > 0.3:
                last = time.time()
                on_progress(stats)
        if on_progress:
            on_progress(stats)
    return stats
