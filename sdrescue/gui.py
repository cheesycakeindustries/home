"""Einfache grafische Oberflaeche (tkinter, in Python enthalten)."""

import os
import queue
import threading
import time


def run_gui():
    try:
        import tkinter as tk
        from tkinter import ttk, filedialog, messagebox
    except ImportError:
        print("tkinter ist nicht installiert. Bitte die Kommandozeile nutzen: python -m sdrescue scan --help")
        return 1

    from .carvers import FILE_TYPES
    from .devices import list_devices
    from .scanner import scan

    root = tk.Tk()
    root.title("SD-Rescue - Fotos von formatierten Karten retten")
    root.geometry("760x560")

    msgs = queue.Queue()
    state = {"stop": False, "running": False}

    frm = ttk.Frame(root, padding=10)
    frm.pack(fill="both", expand=True)
    frm.columnconfigure(1, weight=1)

    # Quelle
    ttk.Label(frm, text="Quelle (Karte):").grid(row=0, column=0, sticky="w")
    devices = list_devices()
    src_var = tk.StringVar()
    src_box = ttk.Combobox(frm, textvariable=src_var, values=[d[1] for d in devices])
    src_box.grid(row=0, column=1, sticky="ew", padx=5)

    def pick_image():
        path = filedialog.askopenfilename(title="Abbilddatei waehlen")
        if path:
            src_var.set(path)

    ttk.Button(frm, text="Abbilddatei ...", command=pick_image).grid(row=0, column=2)

    # Ziel
    ttk.Label(frm, text="Zielordner:").grid(row=1, column=0, sticky="w", pady=5)
    dst_var = tk.StringVar(value=os.path.join(os.path.expanduser("~"), "SD-Rescue"))
    ttk.Entry(frm, textvariable=dst_var).grid(row=1, column=1, sticky="ew", padx=5)

    def pick_dir():
        path = filedialog.askdirectory(title="Zielordner waehlen (nicht auf der Karte!)")
        if path:
            dst_var.set(path)

    ttk.Button(frm, text="Waehlen ...", command=pick_dir).grid(row=1, column=2)

    # Typen
    types_frame = ttk.LabelFrame(frm, text="Dateitypen", padding=5)
    types_frame.grid(row=2, column=0, columnspan=3, sticky="ew", pady=5)
    type_vars = {}
    for col, (key, label) in enumerate(FILE_TYPES.items()):
        v = tk.BooleanVar(value=True)
        type_vars[key] = v
        ttk.Checkbutton(types_frame, text=label, variable=v).grid(row=col // 2, column=col % 2, sticky="w", padx=5)

    ttk.Label(frm, foreground="#a00", text=(
        "Wichtig: Karte nach dem Formatieren nicht mehr beschreiben/benutzen. "
        "Zielordner nie auf der Karte selbst.\nFuer Laufwerke werden Administrator-/root-Rechte benoetigt."),
    ).grid(row=3, column=0, columnspan=3, sticky="w")

    # Fortschritt
    prog = ttk.Progressbar(frm, maximum=1000)
    prog.grid(row=4, column=0, columnspan=3, sticky="ew", pady=(10, 2))
    status = tk.StringVar(value="Bereit.")
    ttk.Label(frm, textvariable=status).grid(row=5, column=0, columnspan=3, sticky="w")

    log = tk.Text(frm, height=16)
    log.grid(row=6, column=0, columnspan=3, sticky="nsew", pady=5)
    frm.rowconfigure(6, weight=1)

    btns = ttk.Frame(frm)
    btns.grid(row=7, column=0, columnspan=3, sticky="e")
    start_btn = ttk.Button(btns, text="Suche starten")
    stop_btn = ttk.Button(btns, text="Abbrechen", state="disabled")
    start_btn.pack(side="left", padx=5)
    stop_btn.pack(side="left")

    def resolve_source():
        text = src_var.get().strip()
        for path, desc in devices:
            if text == desc:
                return path
        return text

    def worker(src, dst, enabled):
        def progress(st):
            msgs.put(("progress", st.position, st.total, st.found, st.bad_sectors, st.started))

        def found(off, res, path):
            line = f"{res.ext:5} {res.size / 1e6:8.1f} MB  {res.date or ''}  {res.camera or ''}  {res.note or ''}"
            msgs.put(("log", line.rstrip()))

        try:
            st = scan(src, dst, enabled, on_progress=progress, on_found=found,
                      should_stop=lambda: state["stop"])
            summary = ", ".join(f"{k}: {v}" for k, v in sorted(st.by_ext.items())) or "keine"
            msgs.put(("done", f"Fertig. {st.found} Dateien ({summary}). Gespeichert in {dst}"))
        except PermissionError:
            msgs.put(("error", "Keine Berechtigung. Programm als Administrator (Windows) bzw. mit sudo starten."))
        except Exception as e:  # noqa: BLE001
            msgs.put(("error", f"Fehler: {e}"))

    def start():
        src = resolve_source()
        dst = dst_var.get().strip()
        enabled = {k for k, v in type_vars.items() if v.get()}
        if not src or not dst or not enabled:
            messagebox.showwarning("SD-Rescue", "Bitte Quelle, Zielordner und mindestens einen Dateityp waehlen.")
            return
        state.update(stop=False, running=True)
        start_btn.config(state="disabled")
        stop_btn.config(state="normal")
        log.delete("1.0", "end")
        status.set("Suche laeuft ...")
        threading.Thread(target=worker, args=(src, dst, enabled), daemon=True).start()

    def stop():
        state["stop"] = True
        status.set("Breche ab ...")

    start_btn.config(command=start)
    stop_btn.config(command=stop)

    def poll():
        try:
            while True:
                m = msgs.get_nowait()
                if m[0] == "progress":
                    _, pos, total, found, bad, started = m
                    speed = pos / max(time.time() - started, 1e-6)
                    text = f"{pos / 1e9:.2f} GB"
                    if total:
                        prog["value"] = 1000 * pos / total
                        rest = (total - pos) / speed if speed else 0
                        text += f" von {total / 1e9:.2f} GB  ({speed / 1e6:.0f} MB/s, noch ~{int(rest // 60)} min)"
                    text += f"  -  gefunden: {found}"
                    if bad:
                        text += f"  -  defekte Sektoren: {bad}"
                    status.set(text)
                elif m[0] == "log":
                    log.insert("end", m[1] + "\n")
                    log.see("end")
                else:
                    state["running"] = False
                    start_btn.config(state="normal")
                    stop_btn.config(state="disabled")
                    status.set(m[1])
                    if m[0] == "error":
                        messagebox.showerror("SD-Rescue", m[1])
                    else:
                        prog["value"] = 1000
        except queue.Empty:
            pass
        root.after(200, poll)

    poll()
    root.mainloop()
    return 0
