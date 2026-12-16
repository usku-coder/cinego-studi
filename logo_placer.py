# -*- coding: utf-8 -*-
"""CineGo Студи — логог видеоны кадр дээр харж байрлуулах цонх.
Логог хулганаар чирнэ, дугуйгаар (эсвэл гулсуураар) томруулж жижигрүүлнэ."""

import sys
import threading
import tkinter as tk
from pathlib import Path

import customtkinter as ctk
from inapp import InAppWindow
from PIL import Image, ImageTk

from player import duration, fmt, frame_at

ACCENT, ACCENT_HOVER, CARD, CARD2, DIM, GOOD = "#E4572E", "#C7431D", "#1E2129", "#262A34", "#8B93A5", "#3DBE7A"
MARGIN = 0.035


def font(size=13, weight="normal"):
    return ctk.CTkFont(family="Segoe UI", size=size, weight=weight)


class LogoPlacer(InAppWindow):
    def __init__(self, master, video, logo, size=0.12, opacity=0.85, x=None, y=None, on_save=None):
        super().__init__(master, fg_color="#0E0F13")
        self.title("CineGo Студи — Лого байрлуулах")
        self.geometry("1180x760")
        self.minsize(900, 620)
        self.video, self.on_save = Path(video), on_save
        self.logo_src = Image.open(logo).convert("RGBA")
        self.size, self.opacity = float(size), float(opacity)
        self.fx = MARGIN if x is None else float(x)          # логоны зүүн дээд булан (кадрын хувиар)
        self.fy = MARGIN if y is None else float(y)
        if x is None:                                       # анхдагч: баруун дээд
            self.fx = 1 - MARGIN - self.size
        self.dur = duration(self.video) or 1.0
        self.frame = None
        self._drag = None

        # ---- баруун самбар
        pn = ctk.CTkFrame(self, fg_color=CARD, corner_radius=12, width=280)
        pn.pack(side="right", fill="y", padx=(0, 14), pady=14)
        pn.pack_propagate(False)
        ctk.CTkLabel(pn, text="◎ Лого байрлуулах", font=font(16, "bold"), text_color=ACCENT).pack(
            anchor="w", padx=16, pady=(14, 2))
        ctk.CTkLabel(pn, text="Логог хулганаар чирж байрлуулна.\nХулганы дугуйгаар томруулна.",
                     font=font(11), text_color=DIM, justify="left").pack(anchor="w", padx=16)

        self.size_lbl = self._label(pn, "")
        self.size_sl = ctk.CTkSlider(pn, from_=0.04, to=0.45, progress_color=ACCENT, button_color=ACCENT,
                                     command=self.set_size)
        self.size_sl.set(self.size)
        self.size_sl.pack(fill="x", padx=16)
        self.op_lbl = self._label(pn, "")
        self.op_sl = ctk.CTkSlider(pn, from_=0.2, to=1.0, progress_color=ACCENT, button_color=ACCENT,
                                   command=self.set_opacity)
        self.op_sl.set(self.opacity)
        self.op_sl.pack(fill="x", padx=16)

        self._label(pn, "Булан руу шилжүүлэх")
        g = ctk.CTkFrame(pn, fg_color="transparent"); g.pack(fill="x", padx=16)
        g.grid_columnconfigure((0, 1), weight=1)
        b = dict(height=32, fg_color=CARD2, hover_color="#323745", font=font(12))
        for r, c, t, k in ((0, 0, "↖ Зүүн дээд", "tl"), (0, 1, "↗ Баруун дээд", "tr"),
                           (1, 0, "↙ Зүүн доод", "bl"), (1, 1, "↘ Баруун доод", "br")):
            ctk.CTkButton(g, text=t, command=lambda k=k: self.corner(k), **b).grid(
                row=r, column=c, sticky="ew", padx=2, pady=2)
        ctk.CTkButton(pn, text="⊕ Төвд", command=lambda: self.corner("c"), **b).pack(fill="x", padx=18, pady=(2, 0))

        self.t_lbl = self._label(pn, "")
        self.t_sl = ctk.CTkSlider(pn, from_=0, to=1, progress_color="#5B8DEF", button_color="#5B8DEF",
                                  command=lambda v: self.t_lbl.configure(text=f"Кадр: {fmt(v * self.dur)}"))
        self.t_sl.set(0.15)
        self.t_sl.pack(fill="x", padx=16)
        self.t_sl.bind("<ButtonRelease-1>", lambda e: self.load_frame())
        self.t_lbl.configure(text=f"Кадр: {fmt(0.15 * self.dur)}")

        self.pos_lbl = ctk.CTkLabel(pn, text="", font=font(11), text_color=DIM, anchor="w")
        self.pos_lbl.pack(fill="x", padx=16, pady=(14, 0))
        ctk.CTkButton(pn, text="✓  Хадгалах", height=42, fg_color=GOOD, hover_color="#2E9A61",
                      font=font(14, "bold"), command=self.save).pack(side="bottom", fill="x", padx=16, pady=(6, 16))
        ctk.CTkButton(pn, text="Болих", height=34, fg_color=CARD2, hover_color="#323745", font=font(12),
                      command=self.destroy).pack(side="bottom", fill="x", padx=16)

        # ---- кадр
        self.cv = tk.Canvas(self, bg="black", highlightthickness=0, cursor="fleur")
        self.cv.pack(side="left", fill="both", expand=True, padx=14, pady=14)
        self.cv.bind("<Configure>", lambda e: self.redraw())
        self.cv.bind("<ButtonPress-1>", self.press)
        self.cv.bind("<B1-Motion>", self.motion)
        self.cv.bind("<ButtonRelease-1>", lambda e: setattr(self, "_drag", None))
        self.cv.bind("<MouseWheel>", lambda e: self.wheel(1 if e.delta > 0 else -1))
        self.cv.bind("<Button-4>", lambda e: self.wheel(1))
        self.cv.bind("<Button-5>", lambda e: self.wheel(-1))
        self.update_labels()
        self.after(100, self.load_frame)
        self.lift(); self.focus_force()

    def _label(self, parent, text):
        l = ctk.CTkLabel(parent, text=text, font=font(12), text_color=DIM, anchor="w")
        l.pack(fill="x", padx=16, pady=(14, 2))
        return l

    # ---------- кадр ачаалах
    def load_frame(self):
        t = self.t_sl.get() * self.dur

        def work():
            img = frame_at(self.video, max(0.5, min(self.dur - 0.5, t)), 1280)
            self.after(0, lambda: self._set_frame(img))
        threading.Thread(target=work, daemon=True).start()

    def _set_frame(self, img):
        if img:
            self.frame = img.convert("RGB")
            self.redraw()

    # ---------- зурах
    def geom(self):
        cw, ch = max(50, self.cv.winfo_width()), max(50, self.cv.winfo_height())
        if not self.frame:
            return 0, 0, cw, int(cw * 9 / 16)
        s = min(cw / self.frame.width, ch / self.frame.height)
        w, h = int(self.frame.width * s), int(self.frame.height * s)
        return (cw - w) // 2, (ch - h) // 2, w, h

    def redraw(self):
        self.cv.delete("all")
        ox, oy, w, h = self.geom()
        if self.frame:
            self._bg = ImageTk.PhotoImage(self.frame.resize((w, h)))
            self.cv.create_image(ox, oy, image=self._bg, anchor="nw")
        lw = max(8, int(w * self.size))
        lh = max(4, int(self.logo_src.height * lw / self.logo_src.width))
        lg = self.logo_src.resize((lw, lh), Image.LANCZOS)
        if self.opacity < 0.999:
            a = lg.getchannel("A").point(lambda v: int(v * self.opacity))
            lg.putalpha(a)
        self._lg = ImageTk.PhotoImage(lg)
        self._lh_frac = lh / h if h else 0.1
        self.clamp()
        x, y = ox + self.fx * w, oy + self.fy * h
        self.cv.create_image(x, y, image=self._lg, anchor="nw", tags="logo")
        self.cv.create_rectangle(x - 1, y - 1, x + lw + 1, y + lh + 1, outline=ACCENT, dash=(4, 3), tags="box")
        self.update_labels()

    def clamp(self):
        self.fx = max(0.0, min(1 - self.size, self.fx))
        self.fy = max(0.0, min(1 - getattr(self, "_lh_frac", 0.1), self.fy))

    def update_labels(self):
        self.size_lbl.configure(text=f"Хэмжээ: кадрын өргөний {self.size * 100:.0f}%")
        self.op_lbl.configure(text=f"Тунгалаг байдал: {self.opacity * 100:.0f}%")
        self.pos_lbl.configure(text=f"Байрлал: зүүнээс {self.fx * 100:.1f}%, дээрээс {self.fy * 100:.1f}%")

    # ---------- хулгана
    def press(self, e):
        ox, oy, w, h = self.geom()
        x, y = ox + self.fx * w, oy + self.fy * h
        lw, lh = self.size * w, self._lh_frac * h
        if x <= e.x <= x + lw and y <= e.y <= y + lh:
            self._drag = (e.x - x, e.y - y)
        else:                                   # өөр газар дарвал тэнд шилжүүлнэ
            self._drag = (lw / 2, lh / 2)
            self.motion(e)

    def motion(self, e):
        if not self._drag:
            return
        ox, oy, w, h = self.geom()
        self.fx = (e.x - self._drag[0] - ox) / w
        self.fy = (e.y - self._drag[1] - oy) / h
        self.clamp()
        x, y = ox + self.fx * w, oy + self.fy * h
        self.cv.coords("logo", x, y)
        self.cv.coords("box", x - 1, y - 1, x + self.size * w + 1, y + self._lh_frac * h + 1)
        self.update_labels()

    def wheel(self, d):
        self.set_size(self.size + 0.01 * d)
        self.size_sl.set(self.size)

    def set_size(self, v):
        old, lh = self.size, getattr(self, "_lh_frac", 0.1)
        cx, cy = self.fx + old / 2, self.fy + lh / 2          # төвийг нь хадгална
        self.size = max(0.04, min(0.45, float(v)))
        nlh = lh * self.size / old if old else lh
        self.fx, self.fy = cx - self.size / 2, cy - nlh / 2
        self.redraw()

    def set_opacity(self, v):
        self.opacity = float(v)
        self.redraw()

    def corner(self, k):
        lh = getattr(self, "_lh_frac", 0.1)
        m_y = MARGIN * 16 / 9
        self.fx = {"tl": MARGIN, "bl": MARGIN, "tr": 1 - MARGIN - self.size, "br": 1 - MARGIN - self.size,
                   "c": (1 - self.size) / 2}[k]
        self.fy = {"tl": m_y, "tr": m_y, "bl": 1 - m_y - lh, "br": 1 - m_y - lh, "c": (1 - lh) / 2}[k]
        self.redraw()

    def save(self):
        if self.on_save:
            self.on_save(round(self.fx, 4), round(self.fy, 4), round(self.size, 3), round(self.opacity, 2))
        self.destroy()
