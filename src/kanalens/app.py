"""Tkinter front-end. Stdlib GUI keeps the install tiny (no Qt / Electron)."""
from __future__ import annotations

import queue
import threading
import tkinter as tk
from tkinter import ttk

from PIL import Image

from . import __version__, hotkeys
from .capture import CaptureError, grab_screen
from .config import Settings
from .ipc import CommandServer
from .pipeline import Pair, Pipeline
from .selector import select_region


class App:
    def __init__(self, settings: Settings, pipeline: Pipeline | None = None,
                 server: CommandServer | None = None, use_hotkey: bool = True,
                 initial_command: str | None = None):
        self.settings = settings
        self.pipeline = pipeline or Pipeline(settings)
        self.events: queue.Queue = queue.Queue()
        self.ready = False
        self.busy = False
        self.pending = initial_command
        self.popup: tk.Toplevel | None = None
        self.last_translation = ""

        self.root = tk.Tk()
        self.root.title(f"Kana Lens {__version__}")
        self.root.geometry("560x520")
        self.root.minsize(420, 360)
        self.root.attributes("-topmost", settings.always_on_top)
        self.root.protocol("WM_DELETE_WINDOW", self.quit)
        self._build_ui()

        self.server = server
        if server is not None:
            server.handler = lambda cmd: self.events.put(("cmd", cmd))
            server.start()
        self.listener = None
        if use_hotkey:
            self.listener, err = hotkeys.start(
                settings.hotkey, lambda: self.events.put(("cmd", "capture")))
            if err:
                self._set_status(err)
        self.root.after(100, self._poll)
        threading.Thread(target=self._prepare, daemon=True).start()

    # ---------- UI ----------
    def _build_ui(self) -> None:
        pad = {"padx": 8, "pady": 4}
        top = ttk.Frame(self.root)
        top.pack(fill="x", **pad)
        self.btn_capture = ttk.Button(
            top, text=f"Capture region  ({self._pretty_hotkey()})",
            command=lambda: self.events.put(("cmd", "capture")), state="disabled")
        self.btn_capture.pack(side="left")
        ttk.Button(top, text="Translate clipboard",
                   command=lambda: self.events.put(("cmd", "clipboard"))
                   ).pack(side="left", padx=6)

        opts = ttk.Frame(self.root)
        opts.pack(fill="x", **pad)
        self.var_dialogue = tk.BooleanVar(value=self.settings.dialogue_mode)
        self.var_popup = tk.BooleanVar(value=self.settings.show_popup)
        ttk.Checkbutton(opts, text="Dialogue mode (join lines into one sentence)",
                        variable=self.var_dialogue, command=self._save_opts).pack(anchor="w")
        ttk.Checkbutton(opts, text="Show result bubble over the game",
                        variable=self.var_popup, command=self._save_opts).pack(anchor="w")

        ttk.Label(self.root, text="Or paste Japanese text:").pack(anchor="w", padx=8)
        box = ttk.Frame(self.root)
        box.pack(fill="x", padx=8)
        self.input = tk.Text(box, height=3, wrap="word")
        self.input.pack(side="left", fill="x", expand=True)
        ttk.Button(box, text="Translate", command=self._translate_input).pack(
            side="left", padx=6, anchor="n")

        out = ttk.Frame(self.root)
        out.pack(fill="both", expand=True, **pad)
        self.output = tk.Text(out, wrap="word", state="disabled", padx=8, pady=6)
        scroll = ttk.Scrollbar(out, command=self.output.yview)
        self.output.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.output.pack(side="left", fill="both", expand=True)
        self.output.tag_configure("jp", foreground="#777777", font=("TkDefaultFont", 9))
        self.output.tag_configure("en", font=("TkDefaultFont", 12, "bold"), spacing3=8)

        bottom = ttk.Frame(self.root)
        bottom.pack(fill="x", **pad)
        self.status = ttk.Label(bottom, text="Starting...", anchor="w")
        self.status.pack(side="left", fill="x", expand=True)
        ttk.Button(bottom, text="Copy translation", command=self._copy).pack(side="right")

    def _pretty_hotkey(self) -> str:
        parts = [p.strip("<>").capitalize() for p in self.settings.hotkey.split("+")]
        return "+".join(p.upper() if len(p) == 1 else p for p in parts)

    def _save_opts(self) -> None:
        self.settings.dialogue_mode = self.var_dialogue.get()
        self.settings.show_popup = self.var_popup.get()
        try:
            self.settings.save()
        except OSError:
            pass

    def _set_status(self, text: str) -> None:
        self.status.configure(text=text)

    def _show_pairs(self, pairs: list[Pair]) -> None:
        self.output.configure(state="normal")
        self.output.delete("1.0", "end")
        if not pairs:
            self.output.insert("end", "No Japanese text found in that area.\n", "jp")
        for p in pairs:
            self.output.insert("end", p.original + "\n", "jp")
            self.output.insert("end", p.translation + "\n", "en")
        self.output.configure(state="disabled")
        self.last_translation = "\n".join(p.translation for p in pairs)

    def _copy(self) -> None:
        self.root.clipboard_clear()
        self.root.clipboard_append(self.last_translation)
        self._set_status("Copied translation to clipboard.")

    # ---------- event loop ----------
    def _poll(self) -> None:
        try:
            while True:
                kind, *payload = self.events.get_nowait()
                getattr(self, f"_on_{kind}")(*payload)
        except queue.Empty:
            pass
        self.root.after(100, self._poll)

    def _prepare(self) -> None:
        try:
            self.pipeline.prepare(lambda frac, msg: self.events.put(("status", msg)))
            self.events.put(("ready",))
        except Exception as exc:
            self.events.put(("error", f"Setup failed: {exc}"))

    def _on_status(self, msg: str) -> None:
        self._set_status(msg)

    def _on_error(self, msg: str) -> None:
        self.busy = False
        self._set_status(msg)

    def _on_ready(self) -> None:
        self.ready = True
        self.btn_capture.configure(state="normal")
        self._set_status("Ready.")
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
            self._set_status("Still loading models - will run as soon as they are ready.")
        elif cmd == "capture":
            self.start_capture()
        elif cmd == "clipboard":
            self._translate_clipboard()

    # ---------- actions ----------
    def start_capture(self) -> None:
        if self.busy:
            return
        self.busy = True
        self._close_popup()
        self._prior_state = self.root.state()
        self.root.withdraw()
        self.root.update_idletasks()
        self.root.after(200, self._capture_now)  # let the window actually vanish

    def _capture_now(self) -> None:
        try:
            shot = grab_screen()
        except CaptureError as exc:
            self._restore()
            self._on_error(str(exc))
            return
        box = select_region(self.root, shot)
        self._restore()
        if box is None:
            self.busy = False
            self._set_status("Capture cancelled.")
            return
        self._set_status("Reading text...")
        threading.Thread(target=self._work_image,
                         args=(shot.crop(box), box, shot.size, self.var_dialogue.get()),
                         daemon=True).start()

    def _restore(self) -> None:
        if getattr(self, "_prior_state", "normal") == "iconic":
            self.root.iconify()
        else:
            self.root.deiconify()

    def _work_image(self, crop: Image.Image, box, shot_size, dialogue: bool) -> None:
        # Tk variables must only be touched on the main thread, so the flag is
        # read by the caller and passed in.
        try:
            pairs = self.pipeline.translate_image(crop, dialogue)
            self.events.put(("result", pairs, box, shot_size))
        except Exception as exc:
            self.events.put(("error", f"Translation failed: {exc}"))

    def _on_result(self, pairs: list[Pair], box=None, shot_size=None) -> None:
        self.busy = False
        self._show_pairs(pairs)
        self._set_status(f"Translated {len(pairs)} line(s)." if pairs else "No text found.")
        if pairs and box and shot_size and self.var_popup.get():
            self._open_popup(pairs, box, shot_size)

    def _translate_clipboard(self) -> None:
        try:
            text = self.root.clipboard_get()
        except tk.TclError:
            self._set_status("Clipboard is empty.")
            return
        self.input.delete("1.0", "end")
        self.input.insert("1.0", text)
        self._translate_input()

    def _translate_input(self) -> None:
        if not self.ready:
            self._set_status("Still loading models...")
            return
        text = self.input.get("1.0", "end").strip()
        if not text:
            return
        dialogue = self.var_dialogue.get()
        self._set_status("Translating...")

        def work() -> None:
            try:
                self.events.put(("result", self.pipeline.translate_text(text, dialogue)))
            except Exception as exc:
                self.events.put(("error", f"Translation failed: {exc}"))

        threading.Thread(target=work, daemon=True).start()

    # ---------- popup bubble ----------
    def _open_popup(self, pairs: list[Pair], box, shot_size) -> None:
        self._close_popup()
        sx = self.root.winfo_screenwidth() / shot_size[0]
        sy = self.root.winfo_screenheight() / shot_size[1]
        x0, y0, x1, y1 = (box[0] * sx, box[1] * sy, box[2] * sx, box[3] * sy)
        pop = tk.Toplevel(self.root)
        pop.overrideredirect(True)
        pop.attributes("-topmost", True)
        text = "\n".join(p.translation for p in pairs)
        tk.Label(pop, text=text, justify="left", bg="#14161c", fg="#ffffff",
                 font=("TkDefaultFont", 12), padx=10, pady=8,
                 wraplength=int(max(320, x1 - x0))).pack()
        pop.update_idletasks()
        w, h = pop.winfo_reqwidth(), pop.winfo_reqheight()
        x = int(min(max(0, x0), self.root.winfo_screenwidth() - w))
        y = int(y1 + 8)
        if y + h > self.root.winfo_screenheight():
            y = int(max(0, y0 - h - 8))
        pop.geometry(f"+{x}+{y}")
        pop.bind("<Button-1>", lambda _e: self._close_popup())
        self.popup = pop
        pop.after(self.settings.popup_seconds * 1000, self._close_popup)

    def _close_popup(self) -> None:
        if self.popup is not None:
            try:
                self.popup.destroy()
            except tk.TclError:
                pass
            self.popup = None

    # ---------- lifecycle ----------
    def run(self) -> None:
        self.root.mainloop()

    def quit(self) -> None:
        if self.listener is not None:
            self.listener.stop()
        if self.server is not None:
            self.server.close()
        self.root.destroy()
