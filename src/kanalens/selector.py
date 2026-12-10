"""Drag-to-select overlay.

Freeze-frame approach: we already hold a screenshot, so show it full-screen
(dimmed) and let the user drag a rectangle on it. This avoids transparent
windows, which are unreliable across Windows / X11 / Wayland compositors.

Safety rules (an invisible, unclosable full-screen window is the worst bug this
app can have), so the overlay:
  * is destroyed in a ``finally`` no matter what fails while building it,
  * closes itself after ``timeout`` seconds (with a visible countdown),
  * can be cancelled with Esc, right-click, a Cancel button, a plain click,
    or by pressing the capture hotkey again (see ``cancel_active``).
"""
from __future__ import annotations

import tkinter as tk

from PIL import Image, ImageEnhance, ImageTk

MIN_SIZE = 8            # px; a click or tiny drag just cancels
DEFAULT_TIMEOUT = 60    # seconds before the overlay closes by itself

_active: list = []      # cancel callbacks of overlays that are currently open


def cancel_active() -> bool:
    """Close the open overlay, if any. Returns True if one was open."""
    if not _active:
        return False
    _active[-1]()
    return True


def is_active() -> bool:
    return bool(_active)


def select_region(root: tk.Misc, shot, timeout: int = DEFAULT_TIMEOUT
                  ) -> tuple[int, int, int, int] | None:
    """Return (x0, y0, x1, y1) in ``shot.image`` pixels, or None if cancelled.

    When the screenshot maps 1:1 onto the desktop (``shot.exact``) the overlay is
    placed exactly over it, across all monitors, with no scaling. Otherwise (the
    Wayland tool path) the image is fitted to the screen.
    """
    image = shot.image
    top = tk.Toplevel(root)
    top.withdraw()  # stay invisible until it is completely built
    state: dict = {"start": None, "rect": None, "window": None, "result": None,
                   "left": max(1, int(timeout))}

    def close() -> None:
        try:
            if state.get("after"):
                top.after_cancel(state["after"])   # no stray timer after the window is gone
            top.destroy()
        except tk.TclError:
            pass

    try:
        top.overrideredirect(True)
        if shot.exact:
            sw, sh = image.size
            scale = 1.0
            geometry = f"{sw}x{sh}{shot.left:+d}{shot.top:+d}"
            shown = image
        else:
            sw, sh = top.winfo_screenwidth(), top.winfo_screenheight()
            geometry = f"{sw}x{sh}+0+0"
            scale = min(sw / image.width, sh / image.height)
            shown = image.resize((max(1, int(image.width * scale)),
                                  max(1, int(image.height * scale))), Image.BILINEAR)
        top.geometry(geometry)
        top.attributes("-topmost", True)
        top.configure(bg="#202020", cursor="crosshair")

        dim = ImageTk.PhotoImage(ImageEnhance.Brightness(shown).enhance(0.45), master=top)
        canvas = tk.Canvas(top, width=sw, height=sh, highlightthickness=0, bg="#202020")
        canvas.pack()
        canvas.create_image(0, 0, image=dim, anchor="nw")

        hint_x = (min(max(root.winfo_pointerx() - shot.left, 260), sw - 260)
                  if shot.exact else sw // 2)
        hint = canvas.create_text(
            hint_x, 30, fill="white", font=("TkDefaultFont", 14),
            text="Drag over the text to translate    |    Esc, right-click or click to cancel")
        timer = canvas.create_text(hint_x, 58, fill="#cccccc", font=("TkDefaultFont", 11), text="")
        btn_box = canvas.create_rectangle(hint_x - 60, 76, hint_x + 60, 106, fill="#8b1a1a",
                                          outline="white", tags=("cancel",))
        canvas.create_text(hint_x, 91, text="Cancel", fill="white",
                           font=("TkDefaultFont", 12, "bold"), tags=("cancel",))

        def on_press(e: tk.Event) -> None:
            if "cancel" in canvas.gettags("current"):
                close()
                return
            state["start"] = (e.x, e.y)

        def on_drag(e: tk.Event) -> None:
            if not state["start"]:
                return
            x0, y0 = state["start"]
            box = (min(x0, e.x), min(y0, e.y), max(x0, e.x), max(y0, e.y))
            if state["rect"]:
                canvas.delete(state["rect"])
                canvas.delete(state["window"])
            crop = (ImageTk.PhotoImage(shown.crop(box), master=top)
                    if box[2] > box[0] and box[3] > box[1] else None)
            state["crop"] = crop  # keep a reference alive
            if crop:  # reveal the un-dimmed pixels inside the selection
                state["window"] = canvas.create_image(box[0], box[1], image=crop, anchor="nw")
            state["rect"] = canvas.create_rectangle(*box, outline="#ff4d4d", width=2)

        def on_release(e: tk.Event) -> None:
            if not state["start"]:
                return
            x0, y0 = state["start"]
            left, right = sorted((x0, e.x))
            upper, lower = sorted((y0, e.y))
            if right - left >= MIN_SIZE and lower - upper >= MIN_SIZE:
                state["result"] = (int(left / scale), int(upper / scale),
                                   int(right / scale), int(lower / scale))
            close()

        def tick() -> None:
            state["left"] -= 1
            if state["left"] <= 0:
                close()          # failsafe: never leave the screen covered
                return
            canvas.itemconfigure(timer, text=f"Closes by itself in {state['left']} s")
            state["after"] = top.after(1000, tick)

        canvas.bind("<ButtonPress-1>", on_press)
        canvas.bind("<B1-Motion>", on_drag)
        canvas.bind("<ButtonRelease-1>", on_release)
        for widget in (top, canvas):
            widget.bind("<Escape>", lambda _e: close())
            widget.bind("<ButtonPress-3>", lambda _e: close())
        canvas.itemconfigure(timer, text=f"Closes by itself in {state['left']} s")
        state["after"] = top.after(1000, tick)

        top.deiconify()
        top.update()
        try:
            top.focus_force()
            top.grab_set()   # may be refused by some window managers; optional
        except tk.TclError:
            pass

        _active.append(close)
        root.wait_window(top)
    finally:
        if close in _active:
            _active.remove(close)
        close()              # guarantees the overlay is gone, whatever happened above

    box = state["result"]
    if box is None:
        return None
    return (max(0, box[0]), max(0, box[1]),
            min(image.width, box[2]), min(image.height, box[3]))
