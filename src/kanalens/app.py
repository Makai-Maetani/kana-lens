"""Tkinter front-end. Stdlib GUI keeps the install tiny (no Qt / Electron)."""
from __future__ import annotations

import os
import queue
import re
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import messagebox, ttk

from PIL import Image

from . import __version__, hotkeys, ostools, updater
from .capture import CaptureError, grab_screen, virtual_screen
from .config import Settings, data_dir
from .ipc import CommandServer
from .library import Entry, Library
from .pipeline import Pair, Pipeline
from . import selector
from .selector import select_region

HOTKEY_PRESETS = ["Ctrl+Alt+J", "Ctrl+Alt+K", "Ctrl+Shift+J", "F8", "F9", "F10"]
GEOMETRY_RE = re.compile(r"^(\d+)x(\d+)([+-]\d+)([+-]\d+)$")


def _data_dir_for_log():
    return data_dir()


def _prepare_worker(pipeline, events) -> None:
    """Runs in a background thread. Deliberately takes no reference to the App:
    Tk objects must be freed on the main thread, and a worker that holds the last
    reference to the window would free them on the wrong thread (Tcl aborts)."""
    try:
        pipeline.prepare(lambda frac, msg: events.put(("status", msg)))
        events.put(("ready",))
    except Exception as exc:
        import traceback

        note = ""
        log = _data_dir_for_log() / "error.log"
        try:
            log.parent.mkdir(parents=True, exist_ok=True)
            log.write_text(traceback.format_exc(), encoding="utf-8")
            note = f"  (full details: {log})"
        except OSError:
            pass
        hint = ""
        if sys.platform == "win32" and "DLL" in str(exc):
            try:
                from .diagnose import run as diagnose

                report = diagnose()
                with open(log, "a", encoding="utf-8") as f:
                    f.write("\n\n" + report)
            except Exception:
                pass
            hint = "  Open Settings > Run diagnostics and send the report."
        events.put(("error", f"Setup failed: {exc}{note}{hint}"))


def _image_worker(pipeline, events, crop, box, meta, dialogue: bool) -> None:
    try:
        pairs = pipeline.translate_image(crop, dialogue)
        events.put(("result", pairs, box, meta))
    except Exception as exc:
        events.put(("error", f"Translation failed: {exc}"))


def _text_worker(pipeline, events, text: str, dialogue: bool) -> None:
    try:
        events.put(("result", pipeline.translate_text(text, dialogue)))
    except Exception as exc:
        events.put(("error", f"Translation failed: {exc}"))


def _update_check_worker(events, repo: str) -> None:
    try:
        events.put(("update_checked", updater.check_latest(repo), None))
    except updater.UpdateError as exc:
        events.put(("update_checked", None, str(exc)))


def _update_install_worker(events, info) -> None:
    try:
        updater.install(info, lambda m: events.put(("update_progress", m)))
        events.put(("update_done", None))
    except updater.UpdateError as exc:
        events.put(("update_done", str(exc)))


def _one_line(text: str, limit: int = 90) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


class EntryList(ttk.Frame):
    """A list of saved translations with a detail pane and action buttons."""

    def __init__(self, parent, app: "App", kind: str):
        super().__init__(parent, padding=8)
        self.app, self.kind = app, kind
        cols = ("jp", "en")
        self.tree = ttk.Treeview(self, columns=cols, show="headings", selectmode="browse", height=8)
        self.tree.heading("jp", text="Japanese")
        self.tree.heading("en", text="English" if kind == "history" else "English (editable)")
        self.tree.column("jp", width=210, stretch=True)
        self.tree.column("en", width=260, stretch=True)
        scroll = ttk.Scrollbar(self, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")

        self.empty = ttk.Label(
            self, justify="center", foreground="#777777",
            text=("Nothing here yet.\nCapture something and it will show up here."
                  if kind == "history" else
                  "No pinned translations yet.\nPin one from the Translate or History tab\n"
                  "and you can keep it, and fix its wording, here."))

        self.detail = tk.Text(self, height=4, wrap="word", state="disabled", padx=8, pady=6,
                              relief="flat", background="#f3f3f3")
        self.detail.tag_configure("jp", foreground="#666666")
        self.detail.tag_configure("en", font=("TkDefaultFont", 11, "bold"))
        self.detail.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(6, 0))

        bar = ttk.Frame(self)
        bar.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        if kind == "history":
            ttk.Button(bar, text="Pin", command=self.pin).pack(side="left")
        ttk.Button(bar, text="Edit translation", command=self.edit).pack(side="left", padx=4)
        ttk.Button(bar, text="Copy", command=self.copy).pack(side="left")
        if kind == "history":
            ttk.Button(bar, text="Delete", command=self.delete).pack(side="left", padx=4)
            ttk.Button(bar, text="Clear all", command=self.clear).pack(side="right")
        else:
            ttk.Button(bar, text="Unpin", command=self.delete).pack(side="left", padx=4)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._show_detail())
        self.tree.bind("<Double-1>", lambda _e: self.edit())
        self.tree.bind("<Return>", lambda _e: self.edit())
        self.tree.bind("<Delete>", lambda _e: self.delete())
        self.refresh()

    def entries(self) -> list[Entry]:
        lib = self.app.library
        return lib.history if self.kind == "history" else lib.pinned

    def refresh(self) -> None:
        keep = self.selected_id()
        self.tree.delete(*self.tree.get_children())
        items = self.entries()
        for e in items:
            en = _one_line(e.en) + ("  (edited)" if e.edited else "")
            self.tree.insert("", "end", iid=e.id, values=(_one_line(e.jp), en))
        if keep and self.tree.exists(keep):
            self.tree.selection_set(keep)
        if items:
            self.empty.place_forget()
        else:
            self.empty.place(relx=0.5, rely=0.3, anchor="center")
        self._show_detail()

    def selected_id(self) -> str | None:
        sel = self.tree.selection()
        return sel[0] if sel else None

    def selected(self) -> Entry | None:
        sid = self.selected_id()
        return self.app.library.find(sid) if sid else None

    def _show_detail(self) -> None:
        e = self.selected()
        self.detail.configure(state="normal")
        self.detail.delete("1.0", "end")
        if e:
            self.detail.insert("end", e.jp + "\n", "jp")
            self.detail.insert("end", e.en, "en")
        else:
            self.detail.insert("end", "Select a line to see it in full.", "jp")
        self.detail.configure(state="disabled")

    # ---- actions ----
    def _need_selection(self) -> Entry | None:
        e = self.selected()
        if e is None:
            self.app.set_status("Select a line first.")
        return e

    def pin(self) -> None:
        e = self._need_selection()
        if e is None:
            return
        if self.app.library.pin(e) is None:
            self.app.set_status("That translation is already pinned.")
        else:
            self.app.set_status("Pinned.")
            self.app.pinned_tab.refresh()

    def edit(self) -> None:
        e = self._need_selection()
        if e is not None:
            self.app.edit_entry(e)

    def copy(self) -> None:
        e = self._need_selection()
        if e is not None:
            self.app.copy_text(e.en)

    def delete(self) -> None:
        e = self._need_selection()
        if e is None:
            return
        if self.kind == "history":
            self.app.library.delete_history(e.id)
        else:
            self.app.library.unpin(e.id)
        self.refresh()

    def clear(self) -> None:
        if self.app.library.history and messagebox.askyesno(
                "Clear history", "Delete all history? Pinned items are kept.", parent=self):
            self.app.library.clear_history()
            self.refresh()


class SettingsDialog(tk.Toplevel):
    def __init__(self, app: "App"):
        super().__init__(app.root)
        self.app = app
        self.title("Kana Lens settings")
        self.resizable(False, False)
        self.transient(app.root)
        s = app.settings
        pad = {"padx": 10, "pady": 4}

        general = ttk.LabelFrame(self, text="General")
        general.pack(fill="x", **pad)
        ttk.Label(general, text="Capture hotkey").grid(row=0, column=0, sticky="w", padx=8, pady=4)
        self.hotkey = tk.StringVar(value=hotkeys.to_display(s.hotkey))
        ttk.Combobox(general, textvariable=self.hotkey, values=HOTKEY_PRESETS, width=16
                     ).grid(row=0, column=1, sticky="w", padx=8)
        ttk.Label(general, text="Result bubble stays (seconds)").grid(
            row=1, column=0, sticky="w", padx=8, pady=4)
        self.seconds = tk.IntVar(value=s.popup_seconds)
        ttk.Spinbox(general, from_=2, to=120, textvariable=self.seconds, width=6
                    ).grid(row=1, column=1, sticky="w", padx=8)
        ttk.Label(general, text="Capture overlay closes itself after (s)").grid(
            row=2, column=0, sticky="w", padx=8, pady=4)
        self.timeout = tk.IntVar(value=s.capture_timeout)
        ttk.Spinbox(general, from_=10, to=300, textvariable=self.timeout, width=6
                    ).grid(row=2, column=1, sticky="w", padx=8)
        self.on_top = tk.BooleanVar(value=s.keep_on_top)
        ttk.Checkbutton(general, text="Keep this window above other windows",
                        variable=self.on_top).grid(row=3, column=0, columnspan=2, sticky="w", padx=8)
        self.minimize = tk.BooleanVar(value=s.minimize_after_capture)
        ttk.Checkbutton(general, text="After a capture, keep this window minimized "
                        "(show only the bubble)", variable=self.minimize
                        ).grid(row=4, column=0, columnspan=2, sticky="w", padx=8, pady=(0, 6))

        hist = ttk.LabelFrame(self, text="History")
        hist.pack(fill="x", **pad)
        self.save_hist = tk.BooleanVar(value=s.save_history)
        ttk.Checkbutton(hist, text="Remember what I translate (stored only on this computer)",
                        variable=self.save_hist).grid(row=0, column=0, columnspan=2,
                                                      sticky="w", padx=8, pady=4)
        ttk.Label(hist, text="Keep the last").grid(row=1, column=0, sticky="w", padx=8)
        self.limit = tk.IntVar(value=s.history_limit)
        ttk.Spinbox(hist, from_=10, to=2000, increment=10, textvariable=self.limit, width=7
                    ).grid(row=1, column=1, sticky="w", padx=8, pady=(0, 6))

        upd = ttk.LabelFrame(self, text="Updates")
        upd.pack(fill="x", **pad)
        self.net = ttk.Label(upd, font=("TkDefaultFont", 10, "bold"))
        self.net.grid(row=0, column=0, columnspan=2, sticky="w", padx=8, pady=(4, 0))
        self.set_online(False)
        ttk.Label(upd, text=f"Installed version: {__version__}. Kana Lens only goes online\n"
                  "while you are checking for or installing an update.",
                  foreground="#666666").grid(row=1, column=0, columnspan=2, sticky="w", padx=8)
        ttk.Label(upd, text=f"Source: github.com/{updater.default_repo()}",
                  foreground="#666666").grid(row=2, column=0, columnspan=2, sticky="w",
                                             padx=8, pady=(4, 0))
        self.btn_check = ttk.Button(upd, text="Connect and check for updates",
                                    command=self.check)
        self.btn_check.grid(row=3, column=0, columnspan=2, sticky="w", padx=8, pady=4)
        self.update_msg = ttk.Label(upd, text="", wraplength=360, justify="left")
        self.update_msg.grid(row=4, column=0, columnspan=2, sticky="w", padx=8)
        self.btn_install = ttk.Button(upd, text="Download and install", command=self.install)
        self._release: updater.ReleaseInfo | None = None

        row = ttk.Frame(self)
        row.pack(fill="x", padx=10, pady=(4, 10))
        ttk.Button(row, text="Open data folder", command=self._open_folder).pack(side="left")
        ttk.Button(row, text="Run diagnostics", command=self._diagnose).pack(side="left", padx=6)
        ttk.Button(row, text="Save", command=self.save).pack(side="right")
        ttk.Button(row, text="Cancel", command=self.destroy).pack(side="right", padx=6)
        self.bind("<Escape>", lambda _e: self.destroy())

    def set_online(self, online: bool) -> None:
        if online:
            self.net.configure(text="●  Online - talking to GitHub", foreground="#c77700")
        else:
            self.net.configure(text="●  Offline - not connected to the internet",
                               foreground="#1a8a3a")

    # ---- actions ----
    def _open_folder(self) -> None:
        folder = data_dir()
        ok, detail = ostools.open_folder(folder)
        if ok:
            self.app.set_status(f"Opened {folder}")
            return
        self.clipboard_clear()
        self.clipboard_append(str(folder))
        messagebox.showinfo(
            "Data folder",
            f"Couldn't open it automatically ({detail}).\n\nThe folder is:\n{folder}\n\n"
            "The path was copied to your clipboard.", parent=self)

    def _diagnose(self) -> None:
        from .diagnose import run

        report = run()
        win = tk.Toplevel(self)
        win.title("Diagnostics")
        text = tk.Text(win, width=100, height=24, wrap="word")
        text.insert("1.0", report)
        text.pack(fill="both", expand=True, padx=8, pady=8)
        row = ttk.Frame(win)
        row.pack(fill="x", padx=8, pady=(0, 8))
        ttk.Button(row, text="Copy report", command=lambda: (
            win.clipboard_clear(), win.clipboard_append(report))).pack(side="left")
        ttk.Button(row, text="Close", command=win.destroy).pack(side="right")

    def save(self) -> None:
        hk = hotkeys.parse_display(self.hotkey.get())
        if hk is None:
            messagebox.showerror(
                "Hotkey", "Use modifiers plus a key, for example Ctrl+Alt+J, or a key like F8.",
                parent=self)
            return
        try:
            seconds, limit = int(self.seconds.get()), int(self.limit.get())
            timeout = int(self.timeout.get())
        except (tk.TclError, ValueError):
            messagebox.showerror("Settings", "Seconds and history size must be numbers.", parent=self)
            return
        a = self.app
        s = a.settings
        hotkey_changed = hk != s.hotkey
        s.hotkey, s.popup_seconds = hk, max(2, seconds)
        s.keep_on_top, s.minimize_after_capture = self.on_top.get(), self.minimize.get()
        s.save_history, s.history_limit = self.save_hist.get(), max(10, limit)
        s.capture_timeout = min(300, max(10, timeout))
        a.apply_settings(hotkey_changed)
        self.destroy()

    def check(self) -> None:
        self.btn_check.configure(state="disabled")
        self.btn_install.grid_forget()
        self.set_online(True)
        self.update_msg.configure(text="Connecting to GitHub...")

        threading.Thread(target=_update_check_worker,
                         args=(self.app.events, updater.default_repo()), daemon=True).start()

    def on_checked(self, info: updater.ReleaseInfo | None, error: str | None) -> None:
        self.set_online(False)  # the lookup is finished; nothing else is connected
        self.btn_check.configure(state="normal")
        if error or info is None:
            self.update_msg.configure(text=error or "Could not check for updates.")
            return
        self._release = info
        if not updater.is_newer(info.version):
            self.update_msg.configure(text=f"You're up to date (latest is {info.version}).")
            return
        packaged = updater.app_dir() is not None
        if packaged and info.asset_url:
            self.update_msg.configure(text=f"Version {info.version} is available.")
            self.btn_install.configure(text="Download and install", command=self.install)
        else:
            why = ("This release needs the full download." if packaged
                   else "Running from source - update with git.")
            self.update_msg.configure(text=f"Version {info.version} is available. {why}")
            self.btn_install.configure(text="Open release page", command=self.open_page)
        self.btn_install.grid(row=5, column=0, columnspan=2, sticky="w", padx=8, pady=4)

    def open_page(self) -> None:
        if self._release and self._release.page.startswith("https://github.com/"):
            ok, detail = ostools.open_target(self._release.page)
            if not ok:
                self.update_msg.configure(text=f"Open this in your browser: {self._release.page}")

    def install(self) -> None:
        if self._release is None:
            return
        self.btn_install.configure(state="disabled")
        self.btn_check.configure(state="disabled")
        self.set_online(True)
        info = self._release

        threading.Thread(target=_update_install_worker,
                         args=(self.app.events, info), daemon=True).start()

    def on_progress(self, msg: str) -> None:
        self.update_msg.configure(text=msg)

    def on_done(self, error: str | None) -> None:
        self.set_online(False)
        self.btn_check.configure(state="normal")
        if error:
            self.btn_install.configure(state="normal")
            self.update_msg.configure(text=error)
            return
        self.update_msg.configure(text="Updated. Restart Kana Lens to use the new version.")
        self.btn_install.configure(text="Restart now", state="normal", command=self.app.restart)


class App:
    def __init__(self, settings: Settings, pipeline: Pipeline | None = None,
                 server: CommandServer | None = None, use_hotkey: bool = True,
                 initial_command: str | None = None, library: Library | None = None):
        self.settings = settings
        self.pipeline = pipeline or Pipeline(settings)
        self.library = library or Library(limit=settings.history_limit)
        self.events: queue.Queue = queue.Queue()
        self.ready = False
        self.busy = False
        self.pending = initial_command
        self.popup: tk.Toplevel | None = None
        self.settings_dialog: SettingsDialog | None = None
        self.last_pairs: list[Pair] = []
        self.last_translation = ""
        self._saved_geometry = ""
        self._prior_state = "normal"
        self.use_hotkey = use_hotkey

        self.root = tk.Tk()
        self.root.title(f"Kana Lens {__version__}")
        self.root.geometry("600x560")
        self.root.minsize(540, 440)
        self.root.attributes("-topmost", settings.keep_on_top)
        self.root.protocol("WM_DELETE_WINDOW", self.quit)
        self.root.report_callback_exception = self._on_callback_error
        self._apply_saved_geometry()
        try:
            ttk.Style().theme_use("clam")
        except tk.TclError:
            pass
        self._build_ui()

        self.server = server
        if server is not None:
            server.handler = lambda cmd: self.events.put(("cmd", cmd))
            server.start()
        self.listener = None
        if use_hotkey:
            self._start_hotkey()
        self.root.after(100, self._poll)
        threading.Thread(target=_prepare_worker, args=(self.pipeline, self.events),
                         daemon=True).start()

    # ---------- window position ----------
    def _apply_saved_geometry(self) -> None:
        m = GEOMETRY_RE.match(self.settings.window_geometry)
        if not m:
            return
        w, h, x, y = int(m[1]), int(m[2]), int(m[3]), int(m[4])
        v = virtual_screen()
        if v and not (v[0] - 50 <= x <= v[0] + v[2] - 100 and v[1] - 50 <= y <= v[1] + v[3] - 100):
            return  # saved spot is off-screen now (monitor unplugged)
        self.root.geometry(f"{w}x{h}{x:+d}{y:+d}")

    # ---------- UI ----------
    def _build_ui(self) -> None:
        head = ttk.Frame(self.root)
        head.pack(fill="x", padx=10, pady=(10, 4))
        ttk.Button(head, text="Settings", command=self.open_settings).pack(side="right")
        self.btn_capture = ttk.Button(
            head, text=f"Capture region  ({hotkeys.to_display(self.settings.hotkey)})",
            command=lambda: self.events.put(("cmd", "capture")), state="disabled")
        self.btn_capture.pack(side="left")
        ttk.Button(head, text="Translate clipboard",
                   command=lambda: self.events.put(("cmd", "clipboard"))
                   ).pack(side="left", padx=6)

        self.tabs = ttk.Notebook(self.root)
        self.tabs.pack(fill="both", expand=True, padx=10, pady=4)
        self._build_translate_tab()
        self.history_tab = EntryList(self.tabs, self, "history")
        self.pinned_tab = EntryList(self.tabs, self, "pinned")
        self.tabs.add(self.history_tab, text="  History  ")
        self.tabs.add(self.pinned_tab, text="  Pinned  ")

        bottom = ttk.Frame(self.root)
        bottom.pack(fill="x", padx=10, pady=(0, 8))
        self.status = ttk.Label(bottom, text="Starting...", anchor="w")
        self.status.pack(side="left", fill="x", expand=True)

    def _build_translate_tab(self) -> None:
        tab = ttk.Frame(self.tabs, padding=8)
        self.tabs.add(tab, text="  Translate  ")
        self.var_dialogue = tk.BooleanVar(value=self.settings.dialogue_mode)
        self.var_popup = tk.BooleanVar(value=self.settings.show_popup)
        ttk.Checkbutton(tab, text="Dialogue mode (join wrapped lines into one sentence)",
                        variable=self.var_dialogue, command=self._save_opts).pack(anchor="w")
        ttk.Checkbutton(tab, text="Show a result bubble next to the selection",
                        variable=self.var_popup, command=self._save_opts).pack(anchor="w")

        ttk.Label(tab, text="Or paste Japanese text:").pack(anchor="w", pady=(8, 0))
        box = ttk.Frame(tab)
        box.pack(fill="x")
        # The button goes in first (on the right) so a narrow window shrinks the
        # text box, never the button.
        ttk.Button(box, text="Translate", command=self._translate_input).pack(
            side="right", padx=(6, 0), anchor="n")
        self.input = tk.Text(box, height=3, width=10, wrap="word")
        self.input.pack(side="left", fill="x", expand=True)

        # Packed before the (expanding) result box so it can never be pushed off-screen.
        row = ttk.Frame(tab)
        row.pack(fill="x", side="bottom")
        ttk.Button(row, text="Copy translation", command=lambda: self.copy_text(
            self.last_translation)).pack(side="left")
        ttk.Button(row, text="Pin these", command=self.pin_last).pack(side="left", padx=6)

        out = ttk.Frame(tab)
        out.pack(fill="both", expand=True, pady=6)
        self.output = tk.Text(out, wrap="word", state="disabled", padx=8, pady=6, height=6,
                              relief="flat", background="#f3f3f3")
        scroll = ttk.Scrollbar(out, command=self.output.yview)
        self.output.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.output.pack(side="left", fill="both", expand=True)
        self.output.tag_configure("jp", foreground="#777777", font=("TkDefaultFont", 9))
        self.output.tag_configure("en", font=("TkDefaultFont", 12, "bold"), spacing3=8)


    def set_status(self, text: str) -> None:
        self.status.configure(text=text)

    def _save_opts(self) -> None:
        self.settings.dialogue_mode = self.var_dialogue.get()
        self.settings.show_popup = self.var_popup.get()
        self._save_settings()

    def _save_settings(self) -> None:
        try:
            self.settings.save()
        except OSError:
            pass

    def copy_text(self, text: str) -> None:
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.set_status("Copied to clipboard.")

    def _show_pairs(self, pairs: list[Pair]) -> None:
        self.output.configure(state="normal")
        self.output.delete("1.0", "end")
        if not pairs:
            self.output.insert("end", "No Japanese text found in that area.\n", "jp")
        for p in pairs:
            self.output.insert("end", p.original + "\n", "jp")
            self.output.insert("end", p.translation + "\n", "en")
        self.output.configure(state="disabled")
        self.last_pairs = pairs
        self.last_translation = "\n".join(p.translation for p in pairs)

    def pin_last(self) -> None:
        if not self.last_pairs:
            self.set_status("Nothing to pin yet.")
            return
        added = 0
        for p in self.last_pairs:
            if self.library.pin(Entry("", p.original, p.translation, 0)) is not None:
                added += 1
        self.pinned_tab.refresh()
        self.set_status(f"Pinned {added} line(s)." if added else "Already pinned.")

    # ---------- editing a translation ----------
    def edit_entry(self, entry: Entry) -> None:
        dlg = tk.Toplevel(self.root)
        dlg.title("Edit translation")
        dlg.transient(self.root)
        dlg.resizable(False, False)
        ttk.Label(dlg, text="Japanese", foreground="#666666").pack(anchor="w", padx=12, pady=(10, 0))
        ttk.Label(dlg, text=entry.jp, wraplength=420, justify="left").pack(anchor="w", padx=12)
        ttk.Label(dlg, text="English (change it to what it should say)").pack(
            anchor="w", padx=12, pady=(10, 0))
        text = tk.Text(dlg, width=52, height=4, wrap="word")
        text.pack(padx=12, pady=4)
        text.insert("1.0", entry.en)
        text.focus_set()
        remember = tk.BooleanVar(value=True)
        ttk.Checkbutton(dlg, text="Use this wording the next time this exact text is translated",
                        variable=remember).pack(anchor="w", padx=12)

        def save() -> None:
            new = text.get("1.0", "end").strip()
            if not new:
                return
            self.library.edit(entry.id, new)
            if remember.get():
                self.pipeline.translator.glossary.add_correction(entry.jp, new)
            self.history_tab.refresh()
            self.pinned_tab.refresh()
            self.set_status("Translation updated.")
            dlg.destroy()

        row = ttk.Frame(dlg)
        row.pack(fill="x", padx=12, pady=10)
        ttk.Button(row, text="Save", command=save).pack(side="right")
        ttk.Button(row, text="Cancel", command=dlg.destroy).pack(side="right", padx=6)
        dlg.bind("<Escape>", lambda _e: dlg.destroy())
        dlg.bind("<Control-Return>", lambda _e: save())
        self._last_edit_dialog = dlg
        self._last_edit_save = save
        self._last_edit_text = text

    # ---------- settings ----------
    def open_settings(self) -> None:
        if self.settings_dialog is not None:
            try:
                self.settings_dialog.lift()
                return
            except tk.TclError:
                self.settings_dialog = None
        dlg = SettingsDialog(self)
        self.settings_dialog = dlg
        dlg.bind("<Destroy>", lambda e: setattr(self, "settings_dialog", None)
                 if e.widget is dlg else None)

    def apply_settings(self, hotkey_changed: bool) -> None:
        self._save_settings()
        self.root.attributes("-topmost", self.settings.keep_on_top)
        self.library.trim(self.settings.history_limit)
        self.history_tab.refresh()
        if hotkey_changed and self.use_hotkey:
            if self.listener is not None:
                self.listener.stop()
            self._start_hotkey()
        self.btn_capture.configure(
            text=f"Capture region  ({hotkeys.to_display(self.settings.hotkey)})")
        self.set_status("Settings saved.")

    def _start_hotkey(self) -> None:
        self.listener, err = hotkeys.start(
            self.settings.hotkey, lambda: self.events.put(("cmd", "capture")))
        if err:
            self.set_status(err)

    # ---------- event loop ----------
    def _poll(self) -> None:
        try:
            while True:
                kind, *payload = self.events.get_nowait()
                getattr(self, f"_on_{kind}")(*payload)
        except queue.Empty:
            pass
        self.root.after(100, self._poll)

    def _on_status(self, msg: str) -> None:
        self.set_status(msg)

    def _on_error(self, msg: str) -> None:
        self.busy = False
        self.set_status(msg)

    def _on_ready(self) -> None:
        self.ready = True
        self.btn_capture.configure(state="normal")
        self.set_status("Ready.")
        if self.pending:
            cmd, self.pending = self.pending, None
            self._on_cmd(cmd)

    def _on_cmd(self, cmd: str) -> None:
        if cmd == "quit":
            self.quit()
        elif cmd == "show":
            self.root.deiconify()
            self.root.lift()
        elif not self.ready:
            self.pending = cmd
            self.set_status("Still loading models - will run as soon as they are ready.")
        elif cmd == "capture":
            if selector.cancel_active():   # pressing the hotkey again closes the overlay
                self.set_status("Capture cancelled.")
                return
            self.start_capture()
        elif cmd == "clipboard":
            self._translate_clipboard()

    # update events are forwarded to the settings dialog if it is open
    def _dialog(self) -> SettingsDialog | None:
        d = self.settings_dialog
        try:
            return d if d is not None and d.winfo_exists() else None
        except tk.TclError:
            return None

    def _on_update_checked(self, info, error) -> None:
        if (d := self._dialog()):
            d.on_checked(info, error)

    def _on_update_progress(self, msg: str) -> None:
        if (d := self._dialog()):
            d.on_progress(msg)

    def _on_update_done(self, error) -> None:
        if (d := self._dialog()):
            d.on_done(error)

    # ---------- capture ----------
    def start_capture(self) -> None:
        if self.busy:
            return
        self.busy = True
        self._close_popup()
        # Remember exactly where the window is so it can come back to the same spot.
        self._prior_state = self.root.state()
        if self._prior_state == "normal":
            self._saved_geometry = self.root.geometry()
        self.root.withdraw()
        self.root.update_idletasks()
        self.root.after(200, self._capture_now)  # let the window actually vanish

    def _capture_now(self) -> None:
        try:
            shot = grab_screen()
            box = select_region(self.root, shot, self.settings.capture_timeout)
        except Exception as exc:   # CaptureError or anything unexpected
            self._restore()
            self.busy = False
            self._log_error()
            self.set_status(f"Capture failed: {exc}")
            return
        self._restore()
        if box is None:
            self.busy = False
            self.set_status("Capture cancelled.")
            return
        self.set_status("Reading text...")
        meta = (shot.left, shot.top, shot.exact, shot.image.size)
        threading.Thread(target=_image_worker,
                         args=(self.pipeline, self.events, shot.image.crop(box), box, meta,
                               self.var_dialogue.get()), daemon=True).start()

    def _on_callback_error(self, exc_type, exc, tb) -> None:
        import traceback

        text = "".join(traceback.format_exception(exc_type, exc, tb))
        where = ""
        try:
            log = data_dir() / "error.log"
            log.parent.mkdir(parents=True, exist_ok=True)
            log.write_text(text, encoding="utf-8")
            where = f"  (details: {log})"
        except OSError:
            pass
        try:
            self.set_status(f"Something went wrong: {exc}{where}")
        except tk.TclError:
            pass

    def _log_error(self) -> None:
        """Save the current traceback where Settings > Open data folder finds it."""
        import traceback

        try:
            log = data_dir() / "error.log"
            log.parent.mkdir(parents=True, exist_ok=True)
            log.write_text(traceback.format_exc(), encoding="utf-8")
        except OSError:
            pass

    def _restore(self) -> None:
        if self._prior_state == "iconic" or self.settings.minimize_after_capture:
            self.root.iconify()
            return
        self.root.deiconify()
        if self._saved_geometry:
            self.root.geometry(self._saved_geometry)
            # some window managers re-place the window after it maps; set it once more
            self.root.after(60, lambda g=self._saved_geometry: self.root.geometry(g))

    def _on_result(self, pairs: list[Pair], box=None, meta=None) -> None:
        self.busy = False
        self._show_pairs(pairs)
        self.set_status(f"Translated {len(pairs)} line(s)." if pairs else "No text found.")
        if pairs and self.settings.save_history:
            self.library.add_history((p.original, p.translation) for p in pairs)
            self.history_tab.refresh()
        if pairs and box and meta and self.var_popup.get():
            self._open_popup(pairs, box, meta)

    def _translate_clipboard(self) -> None:
        try:
            text = self.root.clipboard_get()
        except tk.TclError:
            self.set_status("Clipboard is empty.")
            return
        self.tabs.select(0)
        self.input.delete("1.0", "end")
        self.input.insert("1.0", text)
        self._translate_input()

    def _translate_input(self) -> None:
        if not self.ready:
            self.set_status("Still loading models...")
            return
        text = self.input.get("1.0", "end").strip()
        if not text:
            return
        self.set_status("Translating...")
        threading.Thread(target=_text_worker,
                         args=(self.pipeline, self.events, text, self.var_dialogue.get()),
                         daemon=True).start()

    # ---------- popup bubble ----------
    def _open_popup(self, pairs: list[Pair], box, meta) -> None:
        self._close_popup()
        left, top, exact, size = meta
        if exact:
            sx = sy = 1.0
            area = (left, top, left + size[0], top + size[1])
        else:
            sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
            sx, sy = sw / size[0], sh / size[1]
            left = top = 0
            area = (0, 0, sw, sh)
        x0, y0, x1, y1 = (left + box[0] * sx, top + box[1] * sy,
                          left + box[2] * sx, top + box[3] * sy)
        pop = tk.Toplevel(self.root)
        pop.overrideredirect(True)
        pop.attributes("-topmost", True)
        text = "\n".join(p.translation for p in pairs)
        tk.Label(pop, text=text, justify="left", bg="#14161c", fg="#ffffff",
                 font=("TkDefaultFont", 12), padx=10, pady=8,
                 wraplength=int(max(320, x1 - x0))).pack()
        pop.update_idletasks()
        w, h = pop.winfo_reqwidth(), pop.winfo_reqheight()
        x = int(min(max(area[0], x0), area[2] - w))
        y = int(y1 + 8)
        if y + h > area[3]:
            y = int(max(area[1], y0 - h - 8))
        pop.geometry(f"+{x}+{y}")
        pop.bind("<Button-1>", lambda _e: self._close_popup())
        self.popup = pop
        self._popup_after = pop.after(self.settings.popup_seconds * 1000, self._close_popup)

    def _close_popup(self) -> None:
        if self.popup is not None:
            try:
                self.popup.after_cancel(getattr(self, "_popup_after", ""))
                self.popup.destroy()
            except tk.TclError:
                pass
            self.popup = None

    # ---------- lifecycle ----------
    def run(self) -> None:
        self.root.mainloop()

    def restart(self) -> None:
        """Start a fresh copy (used after an update) and close this one."""
        exe = sys.executable
        args = [exe] if getattr(sys, "frozen", False) else [exe, "-m", "kanalens"]
        self._shutdown()          # frees the control port before the new copy starts
        subprocess.Popen(args)
        self.root.destroy()

    def _shutdown(self) -> None:
        try:
            self.settings.window_geometry = self.root.geometry()
            self.settings.save()
        except (OSError, tk.TclError):
            pass
        if self.listener is not None:
            self.listener.stop()
        if self.server is not None:
            self.server.close()

    def quit(self) -> None:
        self._shutdown()
        self.root.destroy()
