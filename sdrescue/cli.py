"""Kommandozeile: python -m sdrescue <befehl> ..."""

import argparse
import os
import sys
import time

from . import __version__
from .carvers import FILE_TYPES
from .devices import list_devices
from .scanner import scan, make_image


def _fmt_bytes(n):
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1000 or unit == "TB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{n} B"
        n /= 1000


def _progress_line(stats, prefix=""):
    elapsed = max(time.time() - stats.started, 1e-6)
    speed = stats.position / elapsed
    if stats.total:
        pct = 100.0 * stats.position / stats.total
        rest = (stats.total - stats.position) / speed if speed else 0
        line = f"{prefix}{pct:5.1f} %  {_fmt_bytes(stats.position)} / {_fmt_bytes(stats.total)}  " \
               f"{_fmt_bytes(speed)}/s  noch ~{int(rest // 60)} min"
    else:
        line = f"{prefix}{_fmt_bytes(stats.position)}  {_fmt_bytes(speed)}/s"
    if stats.found:
        line += f"  | gefunden: {stats.found}"
    if stats.bad_sectors:
        line += f"  | defekte Sektoren: {stats.bad_sectors}"
    sys.stderr.write("\r" + line.ljust(110))
    sys.stderr.flush()


def _same_device_warning(source, out_dir):
    """Warnt, wenn das Ziel auf der Quelle selbst liegen koennte."""
    try:
        if os.path.isfile(source):
            return
        src_real = os.path.realpath(source)
        out_real = os.path.realpath(out_dir)
        if sys.platform.startswith("linux"):
            with open("/proc/mounts") as f:
                for line in f:
                    dev, mnt = line.split()[:2]
                    if os.path.realpath(dev).startswith(src_real) and \
                            (out_real + "/").startswith(mnt.rstrip("/") + "/"):
                        sys.exit("FEHLER: Der Zielordner liegt auf der Karte selbst! "
                                 "Das wuerde die Daten ueberschreiben. Bitte anderes Ziel waehlen.")
    except OSError:
        pass


def main(argv=None):
    p = argparse.ArgumentParser(
        prog="sdrescue",
        description="Stellt Fotos und Videos von formatierten SD-Karten wieder her (File Carving).")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd")

    sub.add_parser("geraete", help="angeschlossene Laufwerke auflisten")

    s = sub.add_parser("scan", help="Quelle durchsuchen und Dateien wiederherstellen")
    s.add_argument("quelle", help="Geraet (z.B. /dev/sdb, \\\\.\\PhysicalDrive2, /dev/rdisk4) oder Abbilddatei")
    s.add_argument("ziel", nargs="?", help="Zielordner (NICHT auf der Karte!)")
    s.add_argument("-t", "--typen", default=",".join(FILE_TYPES),
                   help=f"Dateitypen, kommagetrennt: {','.join(FILE_TYPES)} (Standard: alle)")
    s.add_argument("--min-kb", type=int, default=0, help="kleinere Dateien ignorieren (in KB)")
    s.add_argument("--nur-auflisten", action="store_true", help="nichts speichern, nur anzeigen")

    i = sub.add_parser("abbild", help="1:1-Abbild der Karte als Datei sichern (empfohlen vor dem Scan)")
    i.add_argument("quelle")
    i.add_argument("abbilddatei")

    sub.add_parser("gui", help="grafische Oberflaeche starten")

    args = p.parse_args(argv)

    if args.cmd in (None, "gui"):
        from .gui import run_gui
        return run_gui()

    if args.cmd == "geraete":
        devs = list_devices()
        if not devs:
            print("Keine Laufwerke gefunden (evtl. fehlen Rechte).")
        for _, desc in devs:
            print(desc)
        return 0

    try:
        if args.cmd == "abbild":
            if os.path.exists(args.abbilddatei):
                sys.exit(f"FEHLER: {args.abbilddatei} existiert bereits - wird nicht ueberschrieben.")
            st = make_image(args.quelle, args.abbilddatei, on_progress=lambda s: _progress_line(s, "Abbild: "))
            print(f"\nFertig: {_fmt_bytes(st.position)} gesichert, defekte Sektoren: {st.bad_sectors}")
            return 0

        if args.cmd == "scan":
            enabled = {t.strip() for t in args.typen.split(",") if t.strip()}
            unknown = enabled - set(FILE_TYPES)
            if unknown:
                sys.exit(f"Unbekannte Typen: {', '.join(unknown)}")
            dry = args.nur_auflisten or not args.ziel
            if not dry:
                _same_device_warning(args.quelle, args.ziel)

            def found(off, res, path):
                info = f"{res.ext:5} {_fmt_bytes(res.size):>10}  @ {off:#014x}"
                if res.date:
                    info += f"  {res.date}"
                if res.camera:
                    info += f"  {res.camera}"
                if res.note:
                    info += f"  [{res.note}]"
                sys.stderr.write("\r" + " " * 110 + "\r")
                print(info, flush=True)

            st = scan(args.quelle, args.ziel, enabled, args.min_kb * 1024,
                      on_progress=_progress_line, on_found=found, dry_run=dry)
            print(f"\nFertig: {st.found} Dateien ({_fmt_bytes(st.bytes_found)})  "
                  + ", ".join(f"{k}: {v}" for k, v in sorted(st.by_ext.items())))
            if st.bad_sectors:
                print(f"Achtung: {st.bad_sectors} unlesbare Sektoren (durch Nullen ersetzt).")
            if not dry:
                print(f"Gespeichert in: {os.path.abspath(args.ziel)}  (Uebersicht: bericht.csv)")
            return 0
    except PermissionError:
        sys.exit("FEHLER: Keine Berechtigung. Unter Linux/macOS mit sudo starten, "
                 "unter Windows die Eingabeaufforderung 'Als Administrator ausfuehren'.")
    except FileNotFoundError as e:
        sys.exit(f"FEHLER: nicht gefunden: {e.filename}")
    except KeyboardInterrupt:
        print("\nAbgebrochen.")
        return 130
    return 0
