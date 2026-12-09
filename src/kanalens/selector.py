"""Drag-to-select overlay.

Freeze-frame approach: we already hold a screenshot, so show it full-screen
(dimmed) and let the user drag a rectangle on it. This avoids transparent
windows, which are unreliable across Windows / X11 / Wayland compositors.
"""
from __future__ import annotations

import tkinter as tk

from PIL import Image, ImageEnhance, ImageTk

MIN_SIZE = 8  # px; ignore accidental clicks


def select_region(root: tk.Misc, shot) -> tuple[int, int, int, int] | None:
    """Return (x0, y0, x1, y1) in ``shot.image`` pixels, or None if cancelled.

    When the screenshot maps 1:1 onto the desktop (``shot.exact``) the overlay is
    placed exactly over it, across all monitors, with no scaling. Otherwise (the
    Wayland tool path) the image is fitted to the screen.
    """
    image = shot.image
    top = tk.Toplevel(root)
    top.overrideredirect(True)
    if shot.exact:
        sw, sh = image.size
        scale = 1.0
        top.geometry(f"{sw}x{sh}{shot.left:+d}{shot.top:+d}")
        shown = image
    else:
        sw, sh = top.winfo_screenwidth(), top.winfo_screenheight()
        top.geometry(f"{sw}x{sh}+0+0")
        scale = min(sw / image.width, sh / image.height)
        shown = image.resize((max(1, int(image.width * scale)),
                              max(1, int(image.height * scale))), Image.BILINEAR)
    top.attributes("-topmost", True)
    top.configure(bg="black", cursor="crosshair")
    dim = ImageTk.PhotoImage(ImageEnhance.Brightness(shown).enhance(0.45), master=top)

    canvas = tk.Canvas(top, width=sw, height=sh, highlightthickness=0, bg="black")
    canvas.pack()
    canvas.create_image(0, 0, image=dim, anchor="nw")
    # keep the hint on the screen the pointer is on (or the first one)
    hint_x = min(max(root.winfo_pointerx() - shot.left, 200), sw - 200) if shot.exact else sw // 2
    canvas.create_text(hint_x, 28, fill="white", font=("TkDefaultFont", 14),
                       text="Drag over the text to translate  -  Esc to cancel")

    state: dict = {"start": None, "rect": None, "window": None, "result": None}

    def on_press(e: tk.Event) -> None:
        state["start"] = (e.x, e.y)

    def on_drag(e: tk.Event) -> None:
        if not state["start"]:
            return
        x0, y0 = state["start"]
        box = (min(x0, e.x), min(y0, e.y), max(x0, e.x), max(y0, e.y))
        if state["rect"]:
            canvas.delete(state["rect"])
            canvas.delete(state["window"])
        # reveal the un-dimmed pixels inside the selection
        crop = ImageTk.PhotoImage(shown.crop(box), master=top) if box[2] > box[0] and box[3] > box[1] else None
        state["crop"] = crop  # keep a reference alive
        if crop:
            state["window"] = canvas.create_image(box[0], box[1], image=crop, anchor="nw")
        state["rect"] = canvas.create_rectangle(*box, outline="#ff4d4d", width=2)

    def on_release(e: tk.Event) -> None:
        if not state["start"]:
            return
        x0, y0 = state["start"]
        x1, y1 = e.x, e.y
        left, right = sorted((x0, x1))
        upper, lower = sorted((y0, y1))
        if right - left >= MIN_SIZE and lower - upper >= MIN_SIZE:
            state["result"] = (int(left / scale), int(upper / scale),
                               int(right / scale), int(lower / scale))
        top.destroy()

    canvas.bind("<ButtonPress-1>", on_press)
    canvas.bind("<B1-Motion>", on_drag)
    canvas.bind("<ButtonRelease-1>", on_release)
    top.bind("<Escape>", lambda _e: top.destroy())
    top.bind("<ButtonPress-3>", lambda _e: top.destroy())

    top.update_idletasks()
    top.focus_force()
    top.grab_set()
    root.wait_window(top)

    box = state["result"]
    if box is None:
        return None
    return (max(0, box[0]), max(0, box[1]),
            min(image.width, box[2]), min(image.height, box[3]))
