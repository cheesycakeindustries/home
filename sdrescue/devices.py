"""Best-effort-Auflistung angeschlossener Laufwerke (Linux, macOS, Windows)."""

import json
import subprocess
import sys


def _run(cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=15).stdout
    except Exception:
        return ""


def _gb(size):
    try:
        return f"{int(size) / 1e9:.1f} GB"
    except (TypeError, ValueError):
        return "?"


def list_devices():
    """Liefert eine Liste von (pfad, beschreibung)."""
    out = []
    if sys.platform.startswith("linux"):
        data = _run(["lsblk", "-b", "-J", "-o", "PATH,SIZE,RM,TRAN,MODEL,TYPE"])
        try:
            for dev in json.loads(data).get("blockdevices", []):
                if dev.get("type") != "disk":
                    continue
                extra = "Wechseldatentraeger" if dev.get("rm") in (True, "1", 1) else (dev.get("tran") or "")
                out.append((dev["path"], f"{dev['path']}  {_gb(dev.get('size'))}  {dev.get('model') or ''} {extra}".strip()))
        except (ValueError, KeyError):
            pass
    elif sys.platform == "darwin":
        for line in _run(["diskutil", "list"]).splitlines():
            if line.startswith("/dev/disk"):
                dev = line.split()[0]
                raw = dev.replace("/dev/disk", "/dev/rdisk")
                out.append((raw, f"{raw}  {line[len(dev):].strip()}"))
    elif sys.platform == "win32":
        ps = ("Get-Disk | Select-Object Number,FriendlyName,Size,BusType | ConvertTo-Json")
        data = _run(["powershell", "-NoProfile", "-Command", ps])
        try:
            disks = json.loads(data) if data.strip() else []
            if isinstance(disks, dict):
                disks = [disks]
            for d in disks:
                path = rf"\\.\PhysicalDrive{d['Number']}"
                out.append((path, f"{path}  {_gb(d.get('Size'))}  {d.get('FriendlyName', '')}  ({d.get('BusType', '')})"))
        except (ValueError, KeyError, TypeError):
            pass
    return out
