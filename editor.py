# -*- coding: utf-8 -*-
"""CineGo Студи — орчуулга засварлагч.
Видео үзэнгээ мөр бүрийн монгол орчуулга, дүр, хоолойг засна.
Хадгалаад «Дууг шинэчлэх» дарвал зөвхөн өөрчлөгдсөн мөрүүдийн дуу дахин үүснэ."""

import json
import re
import os
import subprocess
import sys
import tempfile
import threading
import tkinter as tk
from pathlib import Path
from tkinter import ttk
import inapp as messagebox
from inapp import InAppWindow

import customtkinter as ctk

from player import HAS_VLC, _inst, duration, fmt, frame_at, WIN, NOWIN

ACCENT, ACCENT_HOVER, CARD, CARD2, DIM, GOOD = "#E4572E", "#C7431D", "#1E2129", "#262A34", "#8B93A5", "#3DBE7A"

VOICE_NAMES = {
    "M1": "Эрэгтэй — гол баатар", "M2": "Эрэгтэй — бүдүүн", "M3": "Эрэгтэй — залуу",
    "M4": "Эрэгтэй — настан", "M5": "Эрэгтэй — удаан, нам", "F1": "Эмэгтэй — гол баатар",
    "F2": "Эмэгтэй — бүдүүн", "F3": "Эмэгтэй — залуу", "F4": "Эмэгтэй — настан", "C1": "Хүүхэд",
}


EMO_MN = {"neutral": "Энгийн", "angry": "Уурласан", "shout": "Хашхирсан", "sad": "Гунигтай", "cry": "Уйлсан",
          "whisper": "Шивнэсэн", "scared": "Айсан", "happy": "Баяртай", "laugh": "Инээсэн"}
MN_EMO = {v: k for k, v in EMO_MN.items()}
try:   # хэрэглэгчийн нэмсэн хоолойг оруулна
    from kino_dub import VOICES as _V
    for _k, _v in _V.items():
        VOICE_NAMES.setdefault(_k, _v[3])
except Exception:
    pass


ICONS = {"angry": "😠 ", "shout": "📢 ", "sad": "😢 ", "cry": "😭 ", "whisper": "🤫 ", "scared": "😨 ",
         "happy": "😊 ", "laugh": "😄 "}


def tfmt(x):
    x = max(0.0, float(x))
    m, sec = divmod(x, 60)
    h, m = divmod(int(m), 60)
    return (f"{h}:{m:02d}:{sec:04.1f}" if h else f"{m}:{sec:04.1f}")


def tparse(v):
    try:
        parts = [float(p.replace(",", ".")) for p in v.strip().split(":")]
    except ValueError:
        return None
    t = 0.0
    for p in parts:
        t = t * 60 + p
    return t


def emo_icon(t):
    return ICONS.get(t.get("emotion", "neutral"), "")


def font(size=13, weight="normal"):
    return ctk.CTkFont(family="Segoe UI", size=size, weight=weight)


def load(p, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return default


def save(p, data):
    tmp = Path(str(p) + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)


class Editor(InAppWindow):
    def __init__(self, master, work, video, engine="claude", python_exe=None, on_regen=None):
        super().__init__(master, fg_color="#0E0F13")
        self.title("CineGo Студи — Орчуулга засах")
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry(f"{min(1400, sw - 60)}x{min(820, sh - 100)}+20+10")
        self.minsize(1000, 600)
        self.work, self.video = Path(work), Path(video)
        self.engine, self.on_regen = engine, on_regen
        self.edge_cmd = python_exe if isinstance(python_exe, list) else [python_exe or sys.executable, "-m", "edge_tts"]
        self.tr_path = self.work / ("translated.json" if engine == "claude" else f"translated_{engine}.json")
        self.segs = load(self.work / "segments.json", [])
        self.tr = load(self.tr_path, {})
        self.chars = load(self.work / "characters.json", {})
        self.pros = load(self.work / "prosody.json", {})
        self.changed = set()
        self.segs_dirty = False
        self.sel = None
        self.mp = None
        self.dur = duration(self.video)
        self.follow = tk.BooleanVar(value=True)
        self.prev_mp = None

        if not self.segs or not self.tr:
            messagebox.showinfo("Орчуулга засах", "Орчуулга хараахан хийгдээгүй байна.\n"
                                "Эхлээд «Дубляж хийх» дарна уу.", parent=self)
            self.after(10, self.destroy)
            return

        self._build()
        self.fill_table()
        self.after(200, self.load_video)
        self.after(400, self.tick)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<Control-s>", lambda e: self.save_all())
        self.bind("<Control-Return>", lambda e: self.commit_and_next())
        self.lift(); self.focus_force()

    # ================================================================ UI
    def _build(self):
        top = ctk.CTkFrame(self, fg_color="transparent")
        top.pack(fill="x", padx=14, pady=(12, 6))
        ctk.CTkLabel(top, text="✎ Орчуулга засах", font=font(18, "bold"), text_color=ACCENT).pack(side="left")
        ctk.CTkLabel(top, text=f"  {self.video.name}  ·  {len(self.segs)} мөр  ·  {self.engine.title()}",
                     font=font(12), text_color=DIM).pack(side="left")
        self.regen_btn = ctk.CTkButton(top, text="🔊  Хадгалаад дууг шинэчлэх", height=36, width=230,
                                       fg_color=ACCENT, hover_color=ACCENT_HOVER, font=font(13, "bold"),
                                       command=self.regen)
        self.regen_btn.pack(side="right")
        ctk.CTkButton(top, text="Хадгалах", height=36, width=100, fg_color=CARD2, hover_color="#323745",
                      font=font(13), command=self.save_all).pack(side="right", padx=8)
        self.status = ctk.CTkLabel(top, text="", font=font(12), text_color=DIM)
        self.status.pack(side="right", padx=10)

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=14, pady=(0, 12))
        body.grid_columnconfigure(0, weight=11)
        body.grid_columnconfigure(1, weight=10)
        body.grid_rowconfigure(0, weight=1)

        # ---------- зүүн: видео
        left = ctk.CTkFrame(body, fg_color=CARD, corner_radius=12)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        ctrl = ctk.CTkFrame(left, fg_color="transparent")
        ctrl.pack(side="bottom", fill="x", padx=10, pady=(4, 10))
        self.slider = ctk.CTkSlider(ctrl, from_=0, to=1000, progress_color=ACCENT, button_color=ACCENT,
                                    command=lambda v: setattr(self, "dragging", True))
        self.slider.set(0)
        self.slider.pack(fill="x", pady=(0, 6))
        self.slider.bind("<ButtonRelease-1>", self.on_release)
        self.dragging = False
        row = ctk.CTkFrame(ctrl, fg_color="transparent")
        row.pack(fill="x")
        b = dict(height=32, fg_color=CARD2, hover_color="#323745", font=font(12))
        ctk.CTkButton(row, text="⏪ 5с", width=60, command=lambda: self.jump(-5), **b).pack(side="left")
        self.play_btn = ctk.CTkButton(row, text="▶", width=56, height=32, fg_color=ACCENT,
                                      hover_color=ACCENT_HOVER, font=font(14, "bold"), command=self.toggle)
        self.play_btn.pack(side="left", padx=6)
        ctk.CTkButton(row, text="5с ⏩", width=60, command=lambda: self.jump(5), **b).pack(side="left")
        ctk.CTkButton(row, text="↻ Мөрийг давтах", width=120, command=self.replay_line, **b).pack(side="left", padx=6)
        self.time_lbl = ctk.CTkLabel(row, text="0:00", font=font(12))
        self.time_lbl.pack(side="left", padx=8)
        ctk.CTkSwitch(row, text="Мөрийг дагах", variable=self.follow, font=font(12),
                      progress_color=ACCENT).pack(side="right")
        self.screen = tk.Frame(left, bg="black", highlightthickness=0)
        self.screen.pack(fill="both", expand=True, padx=10, pady=(10, 4))
        self.still = tk.Label(self.screen, bg="black", bd=0)
        self.sub = tk.Label(self.screen, bg="#000000", fg="white", font=("Segoe UI", 15, "bold"),
                            wraplength=640, justify="center")

        # ---------- баруун: жагсаалт + засвар
        right = ctk.CTkFrame(body, fg_color=CARD, corner_radius=12)
        right.grid(row=0, column=1, sticky="nsew")
        st = ttk.Style(self)
        st.theme_use("clam")
        st.configure("Ed.Treeview", background=CARD2, fieldbackground=CARD2, foreground="#DDE1EA",
                     rowheight=28, borderwidth=0, font=("Segoe UI", 10))
        st.configure("Ed.Treeview.Heading", background=CARD, foreground=DIM, borderwidth=0,
                     font=("Segoe UI", 10, "bold"))
        st.map("Ed.Treeview", background=[("selected", ACCENT)], foreground=[("selected", "white")])
        tv_wrap = tk.Frame(right, bg=CARD)
        tv_wrap.pack(fill="both", expand=True, padx=10, pady=(10, 6))
        self.tv = ttk.Treeview(tv_wrap, columns=("t", "who", "mn"), show="headings", style="Ed.Treeview",
                               selectmode="browse")
        for c, txt, w, st_ in (("t", "Цаг", 62, False), ("who", "Дүр", 110, False), ("mn", "Монгол", 400, True)):
            self.tv.heading(c, text=txt, anchor="w")
            self.tv.column(c, width=w, stretch=st_, anchor="w")
        self.tv.tag_configure("now", background="#3A2A24")
        self.tv.tag_configure("edited", foreground="#F2C14E")
        self.tv.tag_configure("broken", foreground="#FF6B6B")
        sb = ctk.CTkScrollbar(tv_wrap, command=self.tv.yview)
        self.tv.configure(yscrollcommand=sb.set)
        self.tv.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tv.bind("<<TreeviewSelect>>", self.on_select)
        self.tv.bind("<Double-1>", lambda e: self.play_from_line())

        ed = ctk.CTkFrame(right, fg_color="transparent")
        ed.pack(fill="x", padx=10, pady=(0, 10))
        self.orig_lbl = ctk.CTkLabel(ed, text="", font=font(12), text_color=DIM, anchor="w",
                                     justify="left", wraplength=520)
        self.orig_lbl.pack(fill="x", pady=(2, 4))
        self.mn_box = ctk.CTkTextbox(ed, height=70, font=font(14), fg_color=CARD2, wrap="word",
                                     border_width=1, border_color="#3A3F4B")
        self.mn_box.pack(fill="x")
        self.mn_box.bind("<KeyRelease>", lambda e: self.update_len())
        meta = ctk.CTkFrame(ed, fg_color="transparent")
        meta.pack(fill="x", pady=(6, 0))
        ctk.CTkLabel(meta, text="Дүр", font=font(12), text_color=DIM).pack(side="left")
        self.who = ctk.CTkComboBox(meta, values=sorted(self.chars), width=130, font=font(12),
                                   fg_color=CARD2, border_width=0, button_color=ACCENT,
                                   command=lambda v: self.show_voice())
        self.who.pack(side="left", padx=(6, 12))
        ctk.CTkLabel(meta, text="Хоолой", font=font(12), text_color=DIM).pack(side="left")
        self.voice = ctk.CTkOptionMenu(meta, values=[f"{k} · {v}" for k, v in VOICE_NAMES.items()],
                                       width=190, font=font(12), fg_color=CARD2, button_color=ACCENT,
                                       command=self.set_voice)
        self.voice.pack(side="left", padx=6)
        ctk.CTkLabel(meta, text="Сэтгэл", font=font(12), text_color=DIM).pack(side="left", padx=(8, 0))
        self.emo = ctk.CTkOptionMenu(meta, values=list(EMO_MN.values()), width=110, font=font(12),
                                     fg_color=CARD2, button_color=ACCENT)
        self.emo.pack(side="left", padx=6)
        tm = ctk.CTkFrame(ed, fg_color="transparent")
        tm.pack(fill="x", pady=(6, 0))
        self.t_start, self.t_end = tk.StringVar(), tk.StringVar()
        ctk.CTkLabel(tm, text="Цаг", font=font(12), text_color=DIM).pack(side="left")
        for var, tip in ((self.t_start, "эхлэл"), (self.t_end, "төгсгөл")):
            ctk.CTkEntry(tm, textvariable=var, width=78, height=28, font=font(12), fg_color=CARD2,
                         border_width=0).pack(side="left", padx=(6, 2))
            ctk.CTkButton(tm, text="⟵ одоо", width=58, height=28, font=font(11), fg_color=CARD2,
                          hover_color="#323745",
                          command=lambda v=var: v.set(tfmt(self.now()))).pack(side="left", padx=(0, 4))
            if tip == "эхлэл":
                ctk.CTkLabel(tm, text="–", font=font(12), text_color=DIM).pack(side="left")
        ctk.CTkButton(tm, text="🗑", width=34, height=28, fg_color=CARD2, hover_color="#3A2226",
                      font=font(12), command=self.delete_line).pack(side="right")
        ctk.CTkButton(tm, text="＋ Мөр нэмэх (одоогийн цагт)", height=28, fg_color="#2F6FDB",
                      hover_color="#2558B0", font=font(11, "bold"),
                      command=self.add_line).pack(side="right", padx=6)
        self.len_lbl = ctk.CTkLabel(ed, text="", font=font(11), text_color=DIM, anchor="e")
        self.len_lbl.pack(fill="x")
        btns = ctk.CTkFrame(ed, fg_color="transparent")
        btns.pack(fill="x", pady=(8, 0))
        b2 = dict(height=34, fg_color=CARD2, hover_color="#323745", font=font(12))
        ctk.CTkButton(btns, text="◀ Өмнөх", width=80, command=lambda: self.move(-1), **b2).pack(side="left")
        ctk.CTkButton(btns, text="🔈 Сонсох", width=90, command=self.preview, **b2).pack(side="left", padx=6)
        ctk.CTkButton(btns, text="Буцаах", width=70, command=self.revert, **b2).pack(side="left")
        ctk.CTkButton(btns, text="Батлах, дараах ▶   (Ctrl+Enter)", height=34, fg_color=GOOD,
                      hover_color="#2E9A61", font=font(12, "bold"),
                      command=self.commit_and_next).pack(side="right")

    # ================================================================ өгөгдөл
    def fill_table(self):
        self.tv.delete(*self.tv.get_children())
        for s in self.segs:
            t = self.tr.get(str(s["i"]), {})
            tags = ("edited",) if str(s["i"]) in self.changed else ()
            if BROKEN.search(t.get("mn", "")):
                tags = tags + ("broken",)
            self.tv.insert("", "end", iid=str(s["i"]), values=(fmt(s["start"]), t.get("speaker", ""),
                                                                 emo_icon(t) + t.get("mn", "")), tags=tags)
        first = self.tv.get_children()
        if first and self.sel is None and not getattr(self, "_filled", False):
            self.tv.selection_set(first[0])
        self._filled = True

    def seg(self, iid):
        return next((s for s in self.segs if str(s["i"]) == str(iid)), None)

    def on_select(self, _e=None):
        sel = self.tv.selection()
        if not sel:
            return
        if self.sel and self.sel != sel[0]:
            self.commit(quiet=True)
        self.sel = sel[0]
        s, t = self.seg(self.sel), self.tr.get(self.sel, {})
        hint = ""
        try:
            from kino_dub import prosody_hint
            hint = prosody_hint(self.pros.get(self.sel))
        except Exception:
            pass
        self.orig_lbl.configure(text=f"{fmt(s['start'])}–{fmt(s['end'])}   ·   {s['text'] or '(гараар нэмсэн мөр)'}"
                                     + (f"\n🎭 Эх жүжигчин: {hint}" if hint else ""))
        self.mn_box.delete("1.0", "end")
        self.mn_box.insert("1.0", t.get("mn", ""))
        self.who.set(t.get("speaker", ""))
        self.emo.set(EMO_MN.get(t.get("emotion", "neutral"), "Энгийн"))
        self.t_start.set(tfmt(s["start"]))
        self.t_end.set(tfmt(s["end"]))
        self.show_voice()
        self.update_len()
        if not self.is_playing():
            self.seek(s["start"], play=False)

    def show_voice(self):
        v = self.chars.get(self.who.get(), {}).get("voice")
        if v in VOICE_NAMES:
            self.voice.set(f"{v} · {VOICE_NAMES[v]}")
        else:
            self.voice.set("(шинэ дүр — автоматаар)")

    def set_voice(self, label):
        name = self.who.get().strip()
        if not name:
            return
        code = label.split(" · ")[0]
        c = self.chars.setdefault(name, {"gender": "f" if code.startswith("F") else "m",
                                         "age": "adult", "lines": 0})
        c["voice"] = code
        c["manual"] = True
        self.status.configure(text=f"«{name}» → {code}  (хадгалахад бүх мөрөнд нь)", text_color="#F2C14E")
        self.mark_dirty_speaker(name)

    def mark_dirty_speaker(self, name):
        for k, t in self.tr.items():
            if t.get("speaker") == name:
                self.changed.add(k)
                if self.tv.exists(k):
                    self.tv.item(k, tags=("edited",))
        self.update_status()

    def update_len(self):
        if not self.sel:
            return
        s = self.seg(self.sel)
        txt = self.mn_box.get("1.0", "end").strip()
        need = len(txt) / 14.0
        have = s["end"] - s["start"]
        col = BADCOL if need > have * 1.5 else ("#F2C14E" if need > have else DIM)
        if BROKEN.search(txt):
            self.len_lbl.configure(text="⚠ Үгийн дунд «?» байна — Ү/Ө-г дахин бичнэ үү", text_color=BADCOL)
            return
        self.len_lbl.configure(text=f"{len(txt)} үсэг · ~{need:.1f}с / {have:.1f}с", text_color=col)

    def commit(self, quiet=False):
        if not self.sel:
            return
        sg = self.seg(self.sel)
        a, b = tparse(self.t_start.get()), tparse(self.t_end.get())
        if sg and a is not None and b is not None and b > a + 0.2 and \
                (abs(a - sg["start"]) > 0.01 or abs(b - sg["end"]) > 0.01):
            sg["start"], sg["end"] = round(a, 3), round(b, 3)
            self.segs_dirty = True
            self.changed.add(self.sel)
            self.tv.item(self.sel, values=(fmt(a),) + tuple(self.tv.item(self.sel, "values")[1:]), tags=("edited",))
            self.update_status()
        t = self.tr.setdefault(self.sel, {"gender": "m", "age": "adult"})
        mn = " ".join(self.mn_box.get("1.0", "end").split())
        who = self.who.get().strip() or t.get("speaker", "")
        emo = MN_EMO.get(self.emo.get(), "neutral")
        if mn != t.get("mn") or who != t.get("speaker") or emo != t.get("emotion", "neutral"):
            t["mn"], t["speaker"], t["emotion"] = mn, who, emo
            if who in self.chars:
                t["gender"] = self.chars[who].get("gender", t.get("gender", "m"))
            elif who:
                self.who.configure(values=sorted(set(self.chars) | {who}))
            self.changed.add(self.sel)
            self.tv.item(self.sel, values=(self.tv.item(self.sel, "values")[0], who, emo_icon(t) + mn),
                         tags=("edited",))
            self.update_status()

    def commit_and_next(self):
        self.commit()
        self.move(1)

    def move(self, d):
        items = self.tv.get_children()
        if not items or not self.sel:
            return
        i = max(0, min(len(items) - 1, items.index(self.sel) + d))
        self.tv.selection_set(items[i]); self.tv.see(items[i])
        self.play_from_line()

    def revert(self):
        self.on_select()

    def add_line(self):
        self.commit(quiet=True)
        t0 = round(self.now(), 2)
        later = [x["start"] for x in self.segs if x["start"] > t0 + 0.1]
        t1 = round(min(t0 + 2.5, (min(later) - 0.05) if later else t0 + 2.5), 2)
        if t1 - t0 < 0.4:
            t1 = round(t0 + 1.5, 2)
        new_i = max([x["i"] for x in self.segs] + [-1]) + 1
        who = self.who.get().strip() or next(iter(self.chars), "Тодорхойгүй")
        self.segs.append({"i": new_i, "start": t0, "end": t1, "text": ""})
        self.segs.sort(key=lambda x: x["start"])
        self.tr[str(new_i)] = {"speaker": who, "gender": self.chars.get(who, {}).get("gender", "m"),
                               "age": "adult", "emotion": "neutral", "mn": ""}
        self.segs_dirty = True
        self.changed.add(str(new_i))
        self.sel = None
        self.fill_table()
        self.tv.selection_set(str(new_i)); self.tv.see(str(new_i))
        self.update()
        self.mn_box.focus_set()
        self.status.configure(text=f"＋ {fmt(t0)}-д шинэ мөр нэмлээ — монгол текстээ бичнэ үү", text_color="#8FD3FF")

    def delete_line(self):
        if not self.sel:
            return
        s = self.seg(self.sel)
        txt = self.tr.get(self.sel, {}).get("mn", "")
        if not messagebox.askyesno("Мөр устгах", f"{fmt(s['start'])}  «{txt[:40]}»\nэнэ мөрийг устгах уу?", parent=self):
            return
        items = list(self.tv.get_children())
        pos = items.index(self.sel)
        self.segs = [x for x in self.segs if str(x["i"]) != self.sel]
        self.tr.pop(self.sel, None)
        self.changed.discard(self.sel)
        self.segs_dirty = True
        self.sel = None
        self.fill_table()
        rest = self.tv.get_children()
        if rest:
            k = rest[min(pos, len(rest) - 1)]
            self.tv.selection_set(k); self.tv.see(k)
            self.update()
        self.status.configure(text="🗑 Мөр устгагдлаа (хадгалаагүй)", text_color="#F2C14E")

    def update_status(self):
        n = len(self.changed)
        self.status.configure(text=f"{n} мөр өөрчлөгдсөн (хадгалаагүй)" if n else "",
                              text_color="#F2C14E")

    def save_all(self):
        self.commit(quiet=True)
        save(self.tr_path, self.tr)
        save(self.work / "characters.json", self.chars)
        if self.segs_dirty:
            self.segs.sort(key=lambda x: x["start"])
            save(self.work / "segments.json", self.segs)
            self.segs_dirty = False
        n = len(self.changed)
        self.changed.clear()
        for k in self.tv.get_children():
            self.tv.item(k, tags=())
        self.status.configure(text=f"✓ Хадгаллаа ({n} мөр)", text_color=GOOD)
        return n

    def regen(self):
        self.save_all()
        self.close(ask=False)
        if self.on_regen:
            self.on_regen()

    # ================================================================ видео
    def load_video(self):
        if HAS_VLC:
            self.mp = _inst.media_player_new()
            self.mp.set_media(_inst.media_new(str(self.video)))
            self.update_idletasks()
            wid = self.screen.winfo_id()
            if WIN:
                self.mp.set_hwnd(wid)
            elif sys.platform == "darwin":
                self.mp.set_nsobject(wid)
            else:
                self.mp.set_xwindow(wid)
            self.mp.play()
            self.after(400, lambda: self.mp and self.mp.set_pause(1))
        else:
            self.still.place(relx=0.5, rely=0.5, anchor="center")
            self.sub.place(relx=0.5, rely=0.94, anchor="s")
            self._t = 0.0
            if self.segs:
                self.seek(self.segs[0]["start"], play=False)

    def is_playing(self):
        return bool(self.mp and self.mp.is_playing())

    def now(self):
        if self.mp:
            return max(0, self.mp.get_time()) / 1000
        return getattr(self, "_t", 0.0)

    def seek(self, t, play=True):
        t = max(0.0, t)
        if self.mp:
            self.mp.set_time(int(t * 1000))
            if play and not self.mp.is_playing():
                self.mp.play()
        else:
            self._t = t
            img = frame_at(self.video, t, 800)
            if img:
                w, h = max(100, self.screen.winfo_width()), max(100, self.screen.winfo_height())
                s = min(w / img.width, h / img.height)
                img = img.resize((int(img.width * s), int(img.height * s)))
                from PIL import ImageTk
                self._tk = ImageTk.PhotoImage(img)
                self.still.configure(image=self._tk)
            cur = next((x for x in self.segs if x["start"] <= t + 0.35 < x["end"] + 0.35), None)
            self.sub.configure(text=self.tr.get(str(cur["i"]), {}).get("mn", "") if cur else "")
        if self.dur:
            self.slider.set(t / self.dur * 1000)
        self.time_lbl.configure(text=fmt(t))

    def play_from_line(self):
        if self.sel:
            self.seek(self.seg(self.sel)["start"] - 0.3, play=True)

    def replay_line(self):
        self.play_from_line()

    def toggle(self):
        if self.mp:
            self.mp.pause()
        else:
            self.seek(self.now() + 3, play=False)

    def jump(self, d):
        self.seek(self.now() + d, play=self.is_playing())

    def on_release(self, _e=None):
        self.dragging = False
        self.seek(self.slider.get() / 1000 * self.dur, play=self.is_playing())

    def tick(self):
        try:
            if self.mp:
                t = self.now()
                ln = self.mp.get_length()
                if ln > 0 and not self.dragging:
                    self.dur = ln / 1000
                    self.slider.set(t / self.dur * 1000)
                self.time_lbl.configure(text=f"{fmt(t)} / {fmt(self.dur)}")
                self.play_btn.configure(text="❚❚" if self.mp.is_playing() else "▶")
                if self.mp.is_playing():
                    cur = next((x for x in self.segs if x["start"] <= t < x["end"] + 0.2), None)
                    for k in self.tv.tag_has("now"):
                        tags = [g for g in self.tv.item(k, "tags") if g != "now"]
                        self.tv.item(k, tags=tags)
                    if cur:
                        k = str(cur["i"])
                        self.tv.item(k, tags=list(self.tv.item(k, "tags")) + ["now"])
                        if self.follow.get():
                            self.tv.see(k)
            self.after(200, self.tick)
        except tk.TclError:
            pass

    # ================================================================ мөрийг сонсох
    def preview(self):
        if not self.sel:
            return
        text = " ".join(self.mn_box.get("1.0", "end").split())
        code = self.voice.get().split(" · ")[0]
        emo = MN_EMO.get(self.emo.get(), "neutral")
        try:
            import kino_dub as kd
            voice, pitch, rate, _ = kd.VOICES.get(code, kd.VOICES["M1"])
        except Exception:
            kd, voice, pitch, rate = None, "mn-MN-BataaNeural", "+0Hz", "+0%"
        out = Path(tempfile.gettempdir()) / f"cinego_preview_{self.sel}_{code}_{emo}.mp3"
        el = voice.startswith("eleven:")
        self.status.configure(text="ElevenLabs-ээр үүсгэж байна (кредит)..." if el else "Дуу үүсгэж байна...",
                              text_color=DIM)

        def work():
            ok = True
            try:
                if el:
                    kd.eleven_tts(text, voice.split(":", 1)[1], out, emo)
                else:
                    p, r_, v = kd.edge_params(pitch, rate, emo) if kd else (pitch, rate, "+0%")
                    r = subprocess.run(self.edge_cmd + ["--voice", voice, f"--pitch={p}",
                                        f"--rate={r_}", f"--volume={v}", "--text", text, "--write-media", str(out)],
                                       capture_output=True, **NOWIN)
                    ok = r.returncode == 0
            except Exception as e:
                ok = False
                self.after(0, lambda: self.status.configure(text=str(e)[:80], text_color=BADCOL))
                return
            self.after(0, lambda: self._play_preview(out, ok))
        threading.Thread(target=work, daemon=True).start()

    def _play_preview(self, path, ok):
        if not ok or not path.exists():
            self.status.configure(text="Дуу үүсгэж чадсангүй (интернэт?)", text_color=BADCOL)
            return
        self.status.configure(text="🔈 Тоглуулж байна", text_color=DIM)
        if self.mp and self.mp.is_playing():
            self.mp.set_pause(1)
        if HAS_VLC:
            if self.prev_mp:
                self.prev_mp.stop()
            self.prev_mp = _inst.media_player_new()
            self.prev_mp.set_media(_inst.media_new(str(path)))
            self.prev_mp.play()
        elif WIN:
            os.startfile(str(path))

    # ================================================================ хаах
    def close(self, ask=True):
        if ask and (self.changed or self.segs_dirty):
            r = messagebox.askyesnocancel("Орчуулга засах", "Өөрчлөлтөө хадгалах уу?", parent=self)
            if r is None:
                return
            if r:
                self.save_all()
        for p in (self.mp, self.prev_mp):
            if p:
                try:
                    p.stop(); p.release()
                except Exception:
                    pass
        self.mp = self.prev_mp = None
        self.destroy()


BADCOL = "#E5484D"
BROKEN = re.compile(r"\w\?\w", re.U)
