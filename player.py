# -*- coding: utf-8 -*-
"""CineGo Студи — дотоод тоглуулагч.
VLC суусан бол дуутай бүрэн тоглуулна; үгүй бол кадраар гүйлгэж үзнэ."""

import io
import subprocess
import sys
import tkinter as tk
from pathlib import Path

import customtkinter as ctk
from inapp import InAppWindow
from PIL import Image

WIN = sys.platform == "win32"
NOWIN = {"creationflags": 0x08000000} if WIN else {}
ACCENT, ACCENT_HOVER, CARD, CARD2, DIM = "#E4572E", "#C7431D", "#1E2129", "#262A34", "#8B93A5"

try:
    import vlc  # python-vlc
    _inst = vlc.Instance("--quiet")
    HAS_VLC = _inst is not None
except Exception:
    vlc, _inst, HAS_VLC = None, None, False


def fmt(sec):
    sec = max(0, int(sec))
    h, m, s = sec // 3600, sec // 60 % 60, sec % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def duration(path):
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                            "-of", "default=nw=1:nk=1", str(path)], capture_output=True, **NOWIN)
        return float(r.stdout.decode().strip())
    except Exception:
        return 0.0


def frame_at(path, t, width=960):
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", str(path), "-frames:v", "1",
                        "-vf", f"scale={width}:-2", "-f", "image2pipe", "-vcodec", "png", "-"],
                       capture_output=True, **NOWIN)
    return Image.open(io.BytesIO(r.stdout)) if r.stdout else None


def find_dub_data(video):
    """Дубляж хийсэн видеоны ажлын хавтас, орчуулга, хадмалыг олно."""
    import json
    import re as _re
    v = Path(video)
    m = _re.match(r"^(.*)_MN(_gemini)?(_test)?$", v.stem)
    if not m:
        return None
    base, eng, test = m.group(1), (m.group(2) or "")[1:], bool(m.group(3))
    work = v.parent / (base + ("_dub_test" if test else "_dub"))
    if not work.exists():
        return None
    tr_p = work / (f"translated_{eng}.json" if eng else "translated.json")
    try:
        segs = json.loads((work / "segments.json").read_text(encoding="utf-8"))
        tr = json.loads(tr_p.read_text(encoding="utf-8"))
    except Exception:
        return None
    mn_srt = work / (f"mongol_{eng}.srt" if eng else "mongol.srt")
    orig = next((p_ for p_ in (work / "clip.srt", work / "original.srt", v.parent / (base + ".srt"))
                 if p_.exists()), None) if test else \
        next((p_ for p_ in (v.parent / (base + ".srt"), work / "original.srt") if p_.exists()), None)
    rows = [(s_["start"], s_["end"], s_.get("text", ""), tr.get(str(s_["i"]), {}).get("mn", ""),
             tr.get(str(s_["i"]), {}).get("speaker", "")) for s_ in segs]
    return {"work": work, "rows": rows, "mn_srt": mn_srt if mn_srt.exists() else None, "orig_srt": orig}


def font(size=13, weight="normal"):
    return ctk.CTkFont(family="Segoe UI", size=size, weight=weight)


class Player(InAppWindow):
    def __init__(self, master, files, select=None, cut_mode=False, on_cut=None):
        super().__init__(master, fg_color="#0E0F13")
        self.title("CineGo Студи — " + ("Огтлох" if cut_mode else "Үзэх"))
        self.cut_mode, self.on_cut = cut_mode, on_cut
        self.cuts, self.mark_in = [], None
        self.geometry("1280x720" if cut_mode else "1000x680")
        self.minsize(640, 420)
        self.files = files                      # [(нэр, зам)]
        self.mp = None
        self.dur = 0.0
        self.dragging = False
        self.cur = None
        self._img = None

        top = ctk.CTkFrame(self, fg_color="transparent")
        top.pack(fill="x", padx=14, pady=(12, 8))
        names = [n for n, _ in files] or ["(файл алга)"]
        self.pick = ctk.CTkOptionMenu(top, values=names, command=self.load_by_name, width=420,
                                      font=font(13), fg_color=CARD2, button_color=ACCENT,
                                      button_hover_color=ACCENT_HOVER, dropdown_font=font(13))
        self.pick.pack(side="left")
        self.mode_lbl = ctk.CTkLabel(top, text="", font=font(11), text_color=DIM)
        self.mode_lbl.pack(side="left", padx=12)
        ctk.CTkButton(top, text="Гадна нээх", width=100, fg_color=CARD2, hover_color="#323745",
                      font=font(12), command=self.open_external).pack(side="right")
        self.panel_btn = ctk.CTkButton(top, text="📝 Орчуулга", width=110, fg_color=CARD2,
                                       hover_color="#323745", font=font(12), command=self.toggle_panel)
        self.panel_btn.pack(side="right", padx=6)
        self.sub_seg = ctk.CTkSegmentedButton(top, values=["Монгол хадмал", "Эх хадмал", "Хадмалгүй"],
                                              font=font(12), selected_color=ACCENT,
                                              selected_hover_color=ACCENT_HOVER, unselected_color=CARD2,
                                              fg_color=CARD2, command=lambda v: self.apply_sub())
        self.sub_seg.set("Монгол хадмал")
        self.dub = None
        self.sub_ids = {}

        # доод удирдлага (эхэлж байрлуулна — үргэлж харагдана)
        bar = ctk.CTkFrame(self, fg_color=CARD, corner_radius=12)
        bar.pack(side="bottom", fill="x", padx=14, pady=(8, 12))
        self.slider = ctk.CTkSlider(bar, from_=0, to=1000, progress_color=ACCENT, button_color=ACCENT,
                                    button_hover_color=ACCENT_HOVER, command=self.on_drag)
        self.slider.set(0)
        self.slider.pack(fill="x", padx=14, pady=(12, 4))
        self.slider.bind("<ButtonRelease-1>", self.on_release)
        row = ctk.CTkFrame(bar, fg_color="transparent")
        row.pack(fill="x", padx=10, pady=(0, 10))
        b = dict(height=34, fg_color=CARD2, hover_color="#323745", font=font(13))
        ctk.CTkButton(row, text="⏪ 10с", width=70, command=lambda: self.jump(-10), **b).pack(side="left")
        self.play_btn = ctk.CTkButton(row, text="▶", width=60, height=34, fg_color=ACCENT,
                                      hover_color=ACCENT_HOVER, font=font(15, "bold"), command=self.toggle)
        self.play_btn.pack(side="left", padx=6)
        ctk.CTkButton(row, text="10с ⏩", width=70, command=lambda: self.jump(10), **b).pack(side="left")
        self.time_lbl = ctk.CTkLabel(row, text="0:00 / 0:00", font=font(13))
        self.time_lbl.pack(side="left", padx=14)
        self.vol = ctk.CTkSlider(row, from_=0, to=100, width=120, progress_color=ACCENT,
                                 button_color=ACCENT, command=self.set_vol)
        self.vol.set(80)
        self.vol.pack(side="right", padx=6)
        ctk.CTkLabel(row, text="Дуу", font=font(12), text_color=DIM).pack(side="right")

        if cut_mode:
            self._build_cut_panel()
        self._build_tr_panel()
        # дэлгэц
        self.screen = tk.Frame(self, bg="black", highlightthickness=0)
        self.screen.pack(fill="both", expand=True, padx=14)
        self.still = tk.Label(self.screen, bg="black", bd=0)
        self.screen.bind("<Configure>", lambda e: self.after_idle(self.redraw_still))
        self.bind("<space>", lambda e: self.toggle())
        self.bind("<Left>", lambda e: self.jump(-5))
        self.bind("<Right>", lambda e: self.jump(5))
        self.protocol("WM_DELETE_WINDOW", self.close)

        self.after(150, lambda: self.load_by_name(select or names[0]))
        self.after(400, self.tick)
        self.lift(); self.focus_force()

    # ---------- орчуулгын самбар
    def _build_tr_panel(self):
        from tkinter import ttk
        self.tr_panel = ctk.CTkFrame(self, fg_color=CARD, corner_radius=12, width=420)
        self.tr_panel.pack_propagate(False)
        hdr = ctk.CTkFrame(self.tr_panel, fg_color="transparent"); hdr.pack(fill="x", padx=12, pady=(10, 4))
        ctk.CTkLabel(hdr, text="📝 Орчуулга", font=font(15, "bold"), text_color=ACCENT).pack(side="left")
        ctk.CTkButton(hdr, text="✎ Засах", width=80, height=28, fg_color="#3DBE7A", hover_color="#2E9A61",
                      font=font(12, "bold"), command=self.open_editor).pack(side="right")
        self.follow = tk.BooleanVar(value=True)
        ctk.CTkSwitch(self.tr_panel, text="Видеог дагах", variable=self.follow, font=font(11),
                      progress_color=ACCENT).pack(anchor="w", padx=12)
        st = ttk.Style(self)
        st.theme_use("clam")
        st.configure("Pl.Treeview", background=CARD2, fieldbackground=CARD2, foreground="#DDE1EA",
                     rowheight=44, borderwidth=0, font=("Segoe UI", 10))
        st.configure("Pl.Treeview.Heading", background=CARD, foreground=DIM, borderwidth=0,
                     font=("Segoe UI", 10, "bold"))
        st.map("Pl.Treeview", background=[("selected", "#3A2A24")])
        wrap = tk.Frame(self.tr_panel, bg=CARD); wrap.pack(fill="both", expand=True, padx=10, pady=(6, 10))
        self.tv = ttk.Treeview(wrap, columns=("t", "txt"), show="headings", style="Pl.Treeview",
                               selectmode="browse")
        self.tv.heading("t", text="Цаг", anchor="w"); self.tv.column("t", width=54, stretch=False)
        self.tv.heading("txt", text="Эх  /  Монгол", anchor="w"); self.tv.column("txt", width=320, stretch=True)
        self.tv.tag_configure("now", background=ACCENT, foreground="white")
        sb = ctk.CTkScrollbar(wrap, command=self.tv.yview)
        self.tv.configure(yscrollcommand=sb.set)
        self.tv.pack(side="left", fill="both", expand=True); sb.pack(side="right", fill="y")
        self.tv.bind("<ButtonRelease-1>", self._row_click)
        self._now_row = None
        self.panel_on = False

    def toggle_panel(self, show=None):
        show = (not self.panel_on) if show is None else show
        if show and self.dub:
            self.tr_panel.pack(side="right", fill="y", padx=(0, 14), pady=(0, 0), before=self.screen)
            self.panel_btn.configure(fg_color=ACCENT)
        else:
            self.tr_panel.pack_forget()
            self.panel_btn.configure(fg_color=CARD2)
            show = False
        self.panel_on = show

    def _fill_rows(self):
        self.tv.delete(*self.tv.get_children())
        if not self.dub:
            return
        for k, (a, b, orig, mn, who) in enumerate(self.dub["rows"]):
            o = (orig[:60] + "…") if len(orig) > 60 else orig
            m = (mn[:60] + "…") if len(mn) > 60 else mn
            self.tv.insert("", "end", iid=str(k), values=(fmt(a), f"{o}\n→ {m}" if o else f"→ {m}"))

    def _row_click(self, _e=None):
        sel = self.tv.selection()
        if sel and self.dub:
            t = self.dub["rows"][int(sel[0])][0]
            if self.mp:
                self.mp.set_time(int(max(0, t - 0.3) * 1000))
                if not self.mp.is_playing():
                    self.mp.play()
            else:
                self.seek_still(t)

    def _highlight(self, t):
        if not self.dub or not self.panel_on:
            return
        k = next((i for i, r in enumerate(self.dub["rows"]) if r[0] <= t < r[1] + 0.2), None)
        if k == self._now_row:
            return
        if self._now_row is not None and self.tv.exists(str(self._now_row)):
            self.tv.item(str(self._now_row), tags=())
        self._now_row = k
        if k is not None:
            self.tv.item(str(k), tags=("now",))
            if self.follow.get():
                self.tv.see(str(k))

    def apply_sub(self):
        if not self.mp:
            return
        want = {"Монгол хадмал": "mn", "Эх хадмал": "orig"}.get(self.sub_seg.get())
        try:
            if not want or want not in self.sub_ids:
                self.mp.video_set_spu(-1)
            else:
                self.mp.video_set_spu(self.sub_ids[want])
        except Exception:
            pass

    def _load_subs(self):
        """VLC-д хадмалыг нэмээд, track-уудыг тогтооно."""
        if not (self.mp and self.dub):
            return
        try:
            before = {d[0] for d in (self.mp.video_get_spu_description() or [])}
            added = []
            for key in ("mn", "orig"):
                f = self.dub.get("mn_srt" if key == "mn" else "orig_srt")
                if f:
                    self.mp.add_slave(vlc.MediaSlaveType.subtitle, Path(f).as_uri(), False)
                    added.append(key)
            self.after(900, lambda: self._map_subs(before, added))
        except Exception:
            pass

    def _map_subs(self, before, added):
        try:
            new = [d[0] for d in (self.mp.video_get_spu_description() or []) if d[0] not in before and d[0] != -1]
            self.sub_ids = dict(zip(added, new))
            self.apply_sub()
        except Exception:
            pass

    def open_editor(self):
        m = self.master
        self.close()
        if hasattr(m, "open_editor"):
            m.after(200, m.open_editor)

    # ---------- огтлох самбар
    def _build_cut_panel(self):
        pn = ctk.CTkFrame(self, fg_color=CARD, corner_radius=12, width=290)
        pn.pack(side="right", fill="y", padx=(0, 14), pady=(0, 0))
        pn.pack_propagate(False)
        ctk.CTkLabel(pn, text="✂ Огтлох", font=font(16, "bold"), text_color=ACCENT).pack(anchor="w", padx=14, pady=(12, 2))
        ctk.CTkLabel(pn, text="Видеог тоглуулж байгаад хэсгийн эхлэл,\nтөгсгөл дээр товч дарна.",
                     font=font(11), text_color=DIM, justify="left").pack(anchor="w", padx=14)
        row = ctk.CTkFrame(pn, fg_color="transparent"); row.pack(fill="x", padx=14, pady=(10, 4))
        b = dict(height=34, font=font(12, "bold"))
        ctk.CTkButton(row, text="[  Эхлэл  (I)", fg_color="#2F6FDB", hover_color="#2558B0",
                      command=self.set_in, **b).pack(side="left", fill="x", expand=True)
        ctk.CTkButton(row, text="Төгсгөл  ]  (O)", fg_color="#2F6FDB", hover_color="#2558B0",
                      command=self.set_out, **b).pack(side="left", fill="x", expand=True, padx=(6, 0))
        self.in_lbl = ctk.CTkLabel(pn, text="Эхлэл: —", font=font(12), text_color=DIM, anchor="w")
        self.in_lbl.pack(fill="x", padx=14)
        ctk.CTkLabel(pn, text="Тэмдэглэсэн хэсгүүд", font=font(12), text_color=DIM, anchor="w").pack(
            fill="x", padx=14, pady=(8, 2))
        self.cut_list = ctk.CTkScrollableFrame(pn, fg_color=CARD2, corner_radius=8)
        self.cut_list.pack(fill="both", expand=True, padx=14)
        self.cut_mode_seg = ctk.CTkSegmentedButton(pn, values=["Үлдээх", "Хасах"], font=font(12),
                                                   selected_color=ACCENT, selected_hover_color=ACCENT_HOVER,
                                                   unselected_color=CARD2, fg_color=CARD2)
        self.cut_mode_seg.set("Үлдээх")
        ctk.CTkLabel(pn, text="Тэмдэглэсэн хэсгүүдийг:", font=font(12), text_color=DIM, anchor="w").pack(
            fill="x", padx=14, pady=(8, 2))
        self.cut_mode_seg.pack(fill="x", padx=14)
        self.precise = tk.BooleanVar(value=True)
        ctk.CTkSwitch(pn, text="Нарийн (секундээр яг, удаан)", variable=self.precise, font=font(11),
                      progress_color=ACCENT).pack(anchor="w", padx=14, pady=(8, 0))
        self.cut_total = ctk.CTkLabel(pn, text="", font=font(12), anchor="w")
        self.cut_total.pack(fill="x", padx=14, pady=(6, 0))
        ctk.CTkButton(pn, text="✂  Огтолж хадгалах", height=40, fg_color=ACCENT, hover_color=ACCENT_HOVER,
                      font=font(14, "bold"), command=self.do_cut).pack(fill="x", padx=14, pady=12)
        self.bind("<i>", lambda e: self.set_in())
        self.bind("<o>", lambda e: self.set_out())
        self.refresh_cuts()

    def cur_time(self):
        if self.mp:
            return max(0, self.mp.get_time()) / 1000
        return getattr(self, "_still_t", 0.0)

    def set_in(self):
        self.mark_in = self.cur_time()
        self.in_lbl.configure(text=f"Эхлэл: {fmt(self.mark_in)}  →  одоо «Төгсгөл» дарна уу", text_color="#F2C14E")

    def set_out(self):
        t = self.cur_time()
        if self.mark_in is None:
            self.in_lbl.configure(text="Эхлээд «Эхлэл» дарна уу", text_color="#E5484D")
            return
        a, b = sorted((self.mark_in, t))
        if b - a < 0.3:
            return
        self.cuts.append((a, b))
        self.cuts.sort()
        self.mark_in = None
        self.in_lbl.configure(text="Эхлэл: —", text_color=DIM)
        self.refresh_cuts()

    def refresh_cuts(self):
        for w in self.cut_list.winfo_children():
            w.destroy()
        for k, (a, b) in enumerate(self.cuts):
            r = ctk.CTkFrame(self.cut_list, fg_color="transparent"); r.pack(fill="x", pady=1)
            ctk.CTkButton(r, text=f"{fmt(a)} → {fmt(b)}   ({b - a:.0f}с)", anchor="w", height=26, font=font(12),
                          fg_color=CARD, hover_color="#323745",
                          command=lambda t=a: self.goto(t)).pack(side="left", fill="x", expand=True)
            ctk.CTkButton(r, text="✕", width=28, height=26, fg_color=CARD, hover_color="#3A2226",
                          command=lambda i=k: (self.cuts.pop(i), self.refresh_cuts())).pack(side="left", padx=(4, 0))
        tot = sum(b - a for a, b in self.cuts)
        self.cut_total.configure(text=f"{len(self.cuts)} хэсэг · {fmt(tot)}" if self.cuts else "Хэсэг тэмдэглээгүй байна")

    def goto(self, t):
        if self.mp:
            self.mp.set_time(int(t * 1000))
        else:
            self.seek_still(t)

    def do_cut(self):
        if not self.cuts or not self.cur:
            self.cut_total.configure(text="Эхлээд хэсэг тэмдэглэнэ үү", text_color="#E5484D")
            return
        segs = ",".join(f"{a:.2f}-{b:.2f}" for a, b in self.cuts)
        mode = "keep" if self.cut_mode_seg.get() == "Үлдээх" else "remove"
        src, precise = self.cur, self.precise.get()
        self.close()
        if self.on_cut:
            self.on_cut(str(src), segs, mode, precise)

    # ---------- ачаалах
    def load_by_name(self, name):
        path = dict(self.files).get(name)
        if not path:
            return
        self.pick.set(name)
        self.stop_media()
        self.cur = Path(path)
        self.slider.set(0)
        if self.cur.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
            self.dur = 0
            self.mode_lbl.configure(text="Зураг")
            self.show_image(Image.open(self.cur))
            return
        self.dur = duration(self.cur)
        self.time_lbl.configure(text=f"0:00 / {fmt(self.dur)}")
        self.dub = None if self.cut_mode else find_dub_data(self.cur)
        self.sub_ids = {}
        self._now_row = None
        self._fill_rows()
        if self.dub:
            self.sub_seg.pack(side="right", padx=6)
            self.panel_btn.pack(side="right", padx=6)
            self.toggle_panel(True)
        else:
            self.sub_seg.pack_forget()
            self.panel_btn.pack_forget()
            self.toggle_panel(False)
        if HAS_VLC:
            self.mode_lbl.configure(text="")
            self.still.place_forget()
            self.mp = _inst.media_player_new()
            self.mp.set_media(_inst.media_new(str(self.cur)))
            self.update_idletasks()
            wid = self.screen.winfo_id()
            if WIN:
                self.mp.set_hwnd(wid)
            elif sys.platform == "darwin":
                self.mp.set_nsobject(wid)
            else:
                self.mp.set_xwindow(wid)
            self.mp.audio_set_volume(int(self.vol.get()))
            self.mp.play()
            self.play_btn.configure(text="❚❚")
            self.after(700, self._load_subs)
        else:
            self.mode_lbl.configure(text="Дуугүй урьдчилсан харагдац (дуутай үзэхийн тулд VLC суулгана)")
            self.seek_still(min(5.0, self.dur * 0.1))

    # ---------- зураг горим
    def show_image(self, img):
        self._src_img = img
        self.redraw_still()

    def redraw_still(self):
        img = getattr(self, "_src_img", None)
        if img is None or self.mp:
            return
        w, h = max(50, self.screen.winfo_width()), max(50, self.screen.winfo_height())
        s = min(w / img.width, h / img.height)
        im = img.resize((max(1, int(img.width * s)), max(1, int(img.height * s))), Image.LANCZOS)
        from PIL import ImageTk
        self._tkimg = ImageTk.PhotoImage(im)
        self.still.configure(image=self._tkimg)
        self.still.place(relx=0.5, rely=0.5, anchor="center")

    def seek_still(self, t):
        if not self.cur or self.dur <= 0:
            return
        t = max(0, min(self.dur - 0.1, t))
        self._still_t = t
        img = frame_at(self.cur, t)
        if img:
            self.show_image(img)
        self.slider.set(t / self.dur * 1000)
        self.time_lbl.configure(text=f"{fmt(t)} / {fmt(self.dur)}")

    # ---------- удирдлага
    def toggle(self):
        if self.mp:
            if self.mp.get_state() == vlc.State.Ended:
                self.mp.stop(); self.mp.play()
            else:
                self.mp.pause()
        elif self.dur > 0:   # VLC-гүй: 10 сек алхах
            self.seek_still(getattr(self, "_still_t", 0) + 10)

    def jump(self, d):
        if self.mp:
            self.mp.set_time(max(0, int(self.mp.get_time() + d * 1000)))
        elif self.dur > 0:
            self.seek_still(getattr(self, "_still_t", 0) + d)

    def on_drag(self, v):
        self.dragging = True
        if self.dur:
            self.time_lbl.configure(text=f"{fmt(v / 1000 * self.dur)} / {fmt(self.dur)}")

    def on_release(self, _e=None):
        self.dragging = False
        t = self.slider.get() / 1000 * self.dur
        if self.mp:
            self.mp.set_time(int(t * 1000))
        else:
            self.seek_still(t)

    def set_vol(self, v):
        if self.mp:
            self.mp.audio_set_volume(int(v))

    def tick(self):
        if self.mp and not self.dragging:
            ms, ln = self.mp.get_time(), self.mp.get_length()
            if ln > 0:
                self.dur = ln / 1000
                self.slider.set(max(0, ms) / ln * 1000)
                self.time_lbl.configure(text=f"{fmt(ms / 1000)} / {fmt(self.dur)}")
            self.play_btn.configure(text="❚❚" if self.mp.is_playing() else "▶")
            self._highlight(max(0, ms) / 1000)
        elif self.dub:
            self._highlight(getattr(self, "_still_t", 0))
        try:
            self.after(250, self.tick)
        except tk.TclError:
            pass

    def open_external(self):
        if not self.cur:
            return
        if WIN:
            import os
            os.startfile(str(self.cur))
        else:
            subprocess.Popen(["xdg-open", str(self.cur)])

    def stop_media(self):
        if self.mp:
            try:
                self.mp.stop(); self.mp.release()
            except Exception:
                pass
            self.mp = None
        self._src_img = None
        self.still.place_forget()

    def close(self):
        self.stop_media()
        self.destroy()
