"""Lightweight always-on-top click-through HUD banner over Star Citizen (Borderless Windowed).
Zero PySide6 dependency — uses native Win32 WS_EX_TRANSPARENT layered Tkinter pill!
"""

from __future__ import annotations

import ctypes
import queue
import threading
from typing import Optional

_GWL_EXSTYLE = -20
_WS_EX_LAYERED = 0x00080000
_WS_EX_TRANSPARENT = 0x00000020


class StarInventoryOverlayHUD:
    """Compact transparent topmost HUD banner displaying scan progress & W/A/S/D centering hints."""

    def __init__(self) -> None:
        self._q: "queue.Queue[tuple[str, object]]" = queue.Queue()
        self._thread: Optional[threading.Thread] = None
        self._visible = False
        self._running = False

    @property
    def is_visible(self) -> bool:
        return self._visible

    def _ensure_thread(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._running = True
        self._thread = threading.Thread(target=self._tk_loop, daemon=True)
        self._thread.start()

    def show(self, title: str = "STAR INVENTORY // MODO RATO", detail: str = "Pronto • CTRL+F12 ativar Modo Rato", tone: str = "info") -> None:
        self._ensure_thread()
        self._visible = True
        self._q.put(("show", (title, detail, tone)))

    def update_banner(self, title: str, detail: str, tone: str = "info") -> None:
        if not self._visible:
            return
        self._q.put(("update", (title, detail, tone)))

    def hide(self) -> None:
        self._visible = False
        if self._running:
            self._q.put(("hide", None))

    def close(self) -> None:
        self._visible = False
        self._running = False
        self._q.put(("quit", None))

    def _tk_loop(self) -> None:
        try:
            import tkinter as tk
        except Exception:
            self._running = False
            return

        root = tk.Tk()
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.attributes("-alpha", 0.88)
        root.configure(bg="#09131e")

        sw = root.winfo_screenwidth()
        w, h = 560, 62
        x = max(16, (sw - w) // 2)
        root.geometry(f"{w}x{h}+{x}+22")

        border = tk.Frame(root, bg="#38e4ff", padx=1, pady=1)
        border.pack(fill="both", expand=True)
        inner = tk.Frame(border, bg="#09131e", padx=14, pady=6)
        inner.pack(fill="both", expand=True)

        lbl_title = tk.Label(inner, text="STAR INVENTORY HUD", fg="#48dcff", bg="#09131e", font=("Consolas", 10, "bold"), anchor="w")
        lbl_title.pack(fill="x")
        lbl_detail = tk.Label(inner, text="Pronto • CTRL+F12 para iniciar varrimento", fg="#e6f6ff", bg="#09131e", font=("Segoe UI", 9, "bold"), anchor="w")
        lbl_detail.pack(fill="x")

        root.update_idletasks()
        try:
            hwnd = ctypes.windll.user32.GetParent(root.winfo_id()) or root.winfo_id()
            ex = ctypes.windll.user32.GetWindowLongW(hwnd, _GWL_EXSTYLE)
            ctypes.windll.user32.SetWindowLongW(hwnd, _GWL_EXSTYLE, ex | _WS_EX_LAYERED | _WS_EX_TRANSPARENT)
        except Exception:
            pass

        root.withdraw()

        tones = {
            "info": ("#38e4ff", "#09131e", "#48dcff"),
            "warn": ("#f0a426", "#1f1408", "#ffd57a"),
            "ok":   ("#38e29d", "#071d14", "#6ee7b7"),
            "scan": ("#48dcff", "#071826", "#7dd3fc"),
        }

        def _poll():
            try:
                while True:
                    cmd, payload = self._q.get_nowait()
                    if cmd == "quit":
                        root.destroy()
                        return
                    elif cmd == "hide":
                        root.withdraw()
                    elif cmd in ("show", "update"):
                        t_txt, d_txt, tone = payload
                        b_col, bg_col, fg_col = tones.get(tone, tones["info"])
                        border.configure(bg=b_col)
                        inner.configure(bg=bg_col)
                        lbl_title.configure(text=str(t_txt), bg=bg_col, fg=fg_col)
                        lbl_detail.configure(text=str(d_txt)[:92], bg=bg_col, fg="#eef8ff")
                        if cmd == "show":
                            root.deiconify()
                            root.lift()
            except queue.Empty:
                pass
            if self._running:
                root.after(60, _poll)

        root.after(60, _poll)
        try:
            root.mainloop()
        except Exception:
            pass
        self._running = False
