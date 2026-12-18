# -*- coding: utf-8 -*-
"""Кино Дубляж — цонхтой программ. kino_dub.py-г ард нь ажиллуулна."""

import os
import queue
import re
import subprocess
import sys
import threading
from pathlib import Path
import tkinter as tk
from tkinter import filedialog
import inapp as messagebox

try:
    import customtkinter as ctk
except ImportError:
    subprocess.call([sys.executable, "-m", "pip", "install", "customtkinter==6.0.0"])
    import customtkinter as ctk

FROZEN = getattr(sys, "frozen", False)
HERE = Path(sys.executable).resolve().parent if FROZEN else Path(__file__).resolve().parent
ENGINE = HERE / "kino_dub.py"
KEY_FILE = HERE / "api_key.txt"
TOOLS = HERE / "cinego_tools.py"
SETTINGS = HERE / "settings.json"
WIN = sys.platform == "win32"


def _add_ffmpeg_to_path():
    """winget-ээр суусан ffmpeg-ийг restart хийлгүйгээр олно."""
    if not WIN:
        return
    import glob
    la = os.environ.get("LOCALAPPDATA", "")
    cands = [os.path.join(la, "Microsoft", "WinGet", "Links")]
    cands += glob.glob(os.path.join(la, "Microsoft", "WinGet", "Packages", "Gyan.FFmpeg*", "*", "bin"))
    cands += [r"C:\ffmpeg\bin", os.path.join(os.environ.get("ProgramFiles", ""), "ffmpeg", "bin")]
    have = os.environ.get("PATH", "")
    add = [c for c in cands if os.path.isfile(os.path.join(c, "ffmpeg.exe")) and c not in have]
    if add:
        os.environ["PATH"] = os.pathsep.join(add + [have])


_add_ffmpeg_to_path()


def engine_cmd(kind):
    """Дэд ажлын команд: portable exe бол өөрийгөө, үгүй бол python + скрипт."""
    if FROZEN:
        return [sys.executable, "--" + kind]
    py = console_python()
    return {"dub": [py, "-u", str(HERE / "kino_dub.py")], "tools": [py, "-u", str(HERE / "cinego_tools.py")],
            "edge": [py, "-m", "edge_tts"]}[kind]


def console_python():
    """pythonw.exe-ийн оронд python.exe ашиглана — тэгвэл ffmpeg хар цонх нээхгүй."""
    exe = Path(sys.executable)
    if WIN and exe.name.lower() == "pythonw.exe" and exe.with_name("python.exe").exists():
        return str(exe.with_name("python.exe"))
    return sys.executable

ACCENT = "#E4572E"
ACCENT_HOVER = "#C7431D"
BG = "#14161B"
CARD = "#1E2129"
CARD2 = "#262A34"
TEXT_DIM = "#8B93A5"
GOOD = "#3DBE7A"
BAD = "#E5484D"

STEPS = {
    "1/7": "Аудио гаргаж байна",
    "2/7": "Ярианаас текст гаргаж байна",
    "3/7": "Орчуулж байна",
    "4/7": "Дүрүүдэд хоолой оноож байна",
    "5/7": "Монгол яриа үүсгэж байна",
    "6/7": "Ярианы замыг байрлуулж байна",
    "7/7": "Холиж, видео болгож байна",
}

ctk.set_appearance_mode("dark")
VERSION = "3.7"
SIDE = "#101217"


class Pages(ctk.CTkScrollableFrame):
    """CTkTabview-ийн оронд: зүүн цэсээр солигддог хуудсууд (багтахгүй бол гүйлгэнэ)."""

    def __init__(self, master, names, on_change):
        super().__init__(master, fg_color=CARD, corner_radius=16, scrollbar_button_color=CARD2)
        self._frames = {n: ctk.CTkFrame(self, fg_color="transparent") for n in names}
        self._cur = None
        self._on_change = on_change
        self._state = "normal"

    def tab(self, name):
        return self._frames[name]

    def get(self):
        return self._cur

    def set(self, name):
        if self._state == "disabled" or name not in self._frames:
            return
        if self._cur:
            self._frames[self._cur].pack_forget()
        self._cur = name
        self._frames[name].pack(fill="both", expand=True, padx=6, pady=12)
        try:
            self._parent_canvas.yview_moveto(0)
        except Exception:
            pass
        self._on_change()

    def configure(self, state=None, **kw):
        if state:
            self._state = state
        if kw:
            super().configure(**kw)


def font(size=13, weight="normal"):
    return ctk.CTkFont(family="Segoe UI", size=size, weight=weight)


GEM_KEY_FILE = HERE / "gemini_key.txt"


def key_file(engine="claude"):
    return GEM_KEY_FILE if engine == "gemini" else KEY_FILE


def read_key(engine="claude"):
    try:
        raw = key_file(engine).read_bytes()
        for enc in ("utf-8-sig", "utf-16"):
            try:
                k = "".join(raw.decode(enc).replace("\x00", "").split())
                if k.isascii() and len(k) > 20:
                    return k
            except UnicodeDecodeError:
                pass
    except FileNotFoundError:
        pass
    return ""


def load_settings():
    import json
    try:
        return json.loads(SETTINGS.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_settings(d):
    import json
    try:
        SETTINGS.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass


def open_path(p):
    p = str(p)
    if WIN:
        os.startfile(p)
    elif sys.platform == "darwin":
        subprocess.Popen(["open", p])
    else:
        subprocess.Popen(["xdg-open", p])


class Card(ctk.CTkFrame):
    def __init__(self, master, title, **kw):
        super().__init__(master, fg_color=CARD, corner_radius=14, **kw)
        ctk.CTkLabel(self, text=title, font=font(14, "bold"), anchor="w").pack(
            fill="x", padx=18, pady=(14, 8))


class App(ctk.CTk):
    PAGES = [
        ("Татах", "📥", "YouTube / Telegram-аас татах", "Холбоосоор нь видеог (боломжтой бол хадмалтай нь) татаж, дубляжид бэлдэнэ"),
        ("Дубляж", "🎙", "Монгол дуу оруулах", "Орчуулж, дүр бүрт хоолой оноогоод монгол дуутай видео гаргана"),
        ("Хоолой", "🗣", "Хоолойнууд", "Хоолой сонсох, шинэ хоолой үүсгэх, ElevenLabs хоолой татах"),
        ("Трейлер", "🎬", "Трейлер", "Киноны хамгийн хүчтэй мөчүүдээр сурталчилгааны трейлер хийнэ"),
        ("Постер", "🖼", "Постер", "Facebook пост, Story-д зориулсан постер зурна"),
        ("Лого", "◎", "Лого", "Трейлер, постер, кинонд нэмэх логоны тохиргоо"),
        ("Огтлох", "✂", "Огтлох", "Видеоны хэсгүүдийг огтолж авах эсвэл хасах"),
    ]

    def __init__(self):
        super().__init__(fg_color=BG)
        self.title("CineGo Студи")
        try:
            ico = HERE / "cinego.ico"
            if WIN and ico.exists():
                self.iconbitmap(str(ico))
        except Exception:
            pass
        sc = self._get_window_scaling() if hasattr(self, "_get_window_scaling") else 1.0
        sh = int(self.winfo_screenheight() / max(sc, 1.0)) - 90
        sw = int(self.winfo_screenwidth() / max(sc, 1.0)) - 40
        self.geometry(f"{min(1120, sw)}x{max(620, min(860, sh))}+30+10")
        if WIN and sh < 860:                     # жижиг дэлгэц / томруулсан тохиргоо: бүтэн дэлгэцээр
            self.after(50, lambda: self.state("zoomed"))
        self.minsize(1000, 620)
        self.proc = None
        self.q = queue.Queue()
        self.output = None
        self.workdir = None
        self.cfg = load_settings()
        self.video_var = ctk.StringVar()
        self.srt_var = ctk.StringVar()

        # ================= зүүн цэс
        side = ctk.CTkFrame(self, fg_color=SIDE, corner_radius=0, width=200)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        brand = ctk.CTkFrame(side, fg_color="transparent")
        brand.pack(fill="x", padx=18, pady=(22, 26))
        ctk.CTkLabel(brand, text="●", font=font(30, "bold"), text_color=ACCENT).pack(side="left")
        bt = ctk.CTkFrame(brand, fg_color="transparent"); bt.pack(side="left", padx=8)
        ctk.CTkLabel(bt, text="CINEGO", font=font(20, "bold"), anchor="w").pack(anchor="w")
        ctk.CTkLabel(bt, text="С Т У Д И", font=font(10, "bold"), text_color=TEXT_DIM, anchor="w").pack(anchor="w")
        self.nav = {}
        for name, icon, _, _ in self.PAGES:
            b = ctk.CTkButton(side, text=f"  {icon}   {name}", anchor="w", height=42, corner_radius=10,
                              font=font(14), fg_color="transparent", hover_color="#22252E",
                              text_color="#C9CED8", command=lambda n=name: self.tabs.set(n))
            b.pack(fill="x", padx=12, pady=2)
            self.nav[name] = b
        self.ver_lbl = ctk.CTkLabel(side, text=f"v{VERSION}", font=font(11), text_color="#4D5466")
        self.ver_lbl.pack(side="bottom", pady=12)
        self.upd_btn = ctk.CTkButton(side, text="⟳  Шинэчлэлт шалгах", anchor="w", height=36, corner_radius=10,
                                     font=font(12), fg_color="transparent", hover_color="#22252E",
                                     text_color=TEXT_DIM, command=lambda: self.check_update(silent=False))
        self.upd_btn.pack(side="bottom", fill="x", padx=12)
        ctk.CTkButton(side, text="📁  Хавтас нээх", anchor="w", height=36, corner_radius=10, font=font(12),
                      fg_color="transparent", hover_color="#22252E", text_color=TEXT_DIM,
                      command=self.open_folder).pack(side="bottom", fill="x", padx=12)
        self.phone_btn = ctk.CTkButton(side, text="📱  Утаснаас удирдах", anchor="w", height=36, corner_radius=10,
                                       font=font(12), fg_color="transparent", hover_color="#22252E",
                                       text_color=TEXT_DIM, command=self.open_phone)
        self.phone_btn.pack(side="bottom", fill="x", padx=12)

        # ================= үндсэн хэсэг
        main = ctk.CTkFrame(self, fg_color="transparent")
        main.pack(side="left", fill="both", expand=True, padx=(22, 22))

        # ---- доод: явц + товчнууд
        foot = ctk.CTkFrame(main, fg_color="transparent")
        foot.pack(side="bottom", fill="x", pady=(4, 16))
        prog = ctk.CTkFrame(main, fg_color="transparent")
        prog.pack(side="bottom", fill="x", pady=(6, 4))
        top = ctk.CTkFrame(prog, fg_color="transparent")
        top.pack(fill="x")
        self.step_lbl = ctk.CTkLabel(top, text="Бэлэн", font=font(13, "bold"), anchor="w")
        self.step_lbl.pack(side="left")
        self.pct_lbl = ctk.CTkLabel(top, text="", font=font(12), text_color=TEXT_DIM)
        self.pct_lbl.pack(side="right")
        self.bar = ctk.CTkProgressBar(prog, height=8, progress_color=ACCENT, fg_color=CARD2)
        self.bar.set(0)
        self.bar.pack(fill="x", pady=(4, 0))
        self.start_btn = ctk.CTkButton(foot, text="▶   Эхлүүлэх", height=46, width=240, corner_radius=12,
                                       font=font(15, "bold"), fg_color=ACCENT,
                                       hover_color=ACCENT_HOVER, command=self.start)
        self.start_btn.pack(side="left")
        self.stop_btn = ctk.CTkButton(foot, text="■  Зогсоох", height=46, width=120, corner_radius=12,
                                      font=font(13), fg_color=CARD2, hover_color="#3A2226",
                                      state="disabled", command=self.stop)
        self.stop_btn.pack(side="left", padx=10)
        self.play_btn = ctk.CTkButton(foot, text="✓  Үр дүнг үзэх", height=46, width=150, corner_radius=12,
                                      font=font(13, "bold"), fg_color=GOOD, hover_color="#2E9A61",
                                      state="disabled", command=lambda: self.watch(self.output))
        self.play_btn.pack(side="right")
        self.folder_btn = self.play_btn  # хуучин код нийцүүлэх

        # ---- хуудасны гарчиг
        hdr = ctk.CTkFrame(main, fg_color="transparent")
        hdr.pack(fill="x", pady=(14, 8))
        self.page_title = ctk.CTkLabel(hdr, text="", font=font(24, "bold"), anchor="w")
        self.page_title.pack(anchor="w")
        self.page_sub = ctk.CTkLabel(hdr, text="", font=font(13), text_color=TEXT_DIM, anchor="w")
        self.page_sub.pack(anchor="w")

        # ---- киноны карт
        mc = ctk.CTkFrame(main, fg_color=CARD, corner_radius=16)
        mc.pack(fill="x", pady=(0, 10))
        self.thumb = ctk.CTkLabel(mc, text="🎞", font=font(34), width=176, height=99, fg_color=CARD2,
                                  corner_radius=10, text_color="#4D5466")
        self.thumb.pack(side="left", padx=14, pady=14)
        info = ctk.CTkFrame(mc, fg_color="transparent")
        info.pack(side="left", fill="both", expand=True, pady=14)
        self.mv_name = ctk.CTkLabel(info, text="Кино сонгоогүй байна", font=font(16, "bold"), anchor="w")
        self.mv_name.pack(fill="x")
        self.mv_info = ctk.CTkLabel(info, text="«Кино сонгох» товчоор видео файлаа сонгоно уу",
                                    font=font(12), text_color=TEXT_DIM, anchor="w")
        self.mv_info.pack(fill="x", pady=(2, 8))
        self.chips = ctk.CTkFrame(info, fg_color="transparent", height=24)
        self.chips.pack(fill="x")
        mb = ctk.CTkFrame(mc, fg_color="transparent")
        mb.pack(side="right", padx=14)
        ctk.CTkButton(mb, text="📂  Кино сонгох", height=38, width=150, corner_radius=10, fg_color=ACCENT,
                      hover_color=ACCENT_HOVER, font=font(13, "bold"), command=self.pick_video).pack(pady=(0, 6))
        self.watch_btn = ctk.CTkButton(mb, text="▶  Үзэх", height=34, width=150, corner_radius=10,
                                       fg_color=CARD2, hover_color="#323745", font=font(13),
                                       command=self.watch)
        self.watch_btn.pack()
        self.video_var.trace_add("write", lambda *_: self.after(50, self.refresh_movie))

        # ---- хуудсууд
        # ---- бичвэр (лог) — доор, тогтмол өндөртэй
        c4 = ctk.CTkFrame(main, fg_color=CARD, corner_radius=16, height=72)
        c4.pack(side="bottom", fill="x", pady=(0, 4))
        c4.pack_propagate(False)
        self.log = ctk.CTkTextbox(c4, font=ctk.CTkFont(family="Consolas", size=12),
                                  fg_color="#111318", text_color="#C9CED8", wrap="word", corner_radius=10)
        self.log.pack(fill="both", expand=True, padx=8, pady=8)
        self.log.configure(state="disabled")

        self.tabs = Pages(main, [p[0] for p in self.PAGES], self.on_tab)
        self.tabs.pack(fill="both", expand=True, pady=(0, 10))
        self._build_download(self.tabs.tab("Татах"))
        self._build_dub(self.tabs.tab("Дубляж"))
        self._build_voices(self.tabs.tab("Хоолой"))
        self._build_trailer(self.tabs.tab("Трейлер"))
        self._build_poster(self.tabs.tab("Постер"))
        self._build_logo(self.tabs.tab("Лого"))
        self._build_cut(self.tabs.tab("Огтлох"))


        try:
            import mnkeys
            mnkeys.install(self)          # Windows: Ү, Ө үсгийг зөв бичүүлэх
        except Exception:
            pass
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.after(100, self.pump)
        self.remote = None
        if self.cfg.get("remote_on"):
            self.after(1500, lambda: self.remote_start(show=False))
        self.tabs.set(self.cfg.get("page", "Дубляж"))
        last = self.cfg.get("last_video", "")
        if last and Path(last).exists():
            self.video_var.set(last)
        self.write("Кино файлаа сонгоод, зүүн талын цэснээс ажлаа сонгоно уу.\n")
        self.after(700, self.check_deps)
        self.after(2500, lambda: self.check_update(silent=True))

    # ---------- шинэчлэлт (GitHub)
    PROTECTED = {"api_key.txt", "gemini_key.txt", "elevenlabs_key.txt", "voices.json", "settings.json",
                 "telegram.json", "telegram.session", "update_source.txt"}

    def _update_repo(self):
        f = HERE / "update_source.txt"
        try:
            r = f.read_text(encoding="utf-8").strip()
            return r if "/" in r and not r.startswith("#") else ""
        except Exception:
            return ""

    def check_update(self, silent=True):
        repo = self._update_repo()
        if not repo:
            if silent:
                return
            v = (messagebox.askstring("Шинэчлэлтийн эх сурвалж",
                                      "GitHub repo-ийн нэрийг бичнэ үү\n(жишээ: myname/cinego-studi):",
                                      parent=self) or "").strip().replace("https://github.com/", "").strip("/")
            if "/" not in v:
                return
            (HERE / "update_source.txt").write_text(v, encoding="utf-8")
            repo = v
        if not silent:
            self.upd_btn.configure(text="⟳  Шалгаж байна...")

        def work():
            import json, urllib.request
            info, err = None, None
            try:
                ref = "main"
                try:   # хамгийн сүүлийн commit (CDN-ий 5 минутын кэшийг тойрох)
                    req = urllib.request.Request(f"https://api.github.com/repos/{repo}/commits/main",
                                                 headers={"Accept": "application/vnd.github.sha",
                                                          "User-Agent": "CineGo-Studi"})
                    with urllib.request.urlopen(req, timeout=15) as r:
                        sha = r.read().decode().strip()
                    if len(sha) == 40:
                        ref = sha
                except Exception:
                    pass
                with urllib.request.urlopen(f"https://raw.githubusercontent.com/{repo}/{ref}/version.json",
                                            timeout=15) as r:
                    info = json.loads(r.read().decode("utf-8"))
                info["_ref"] = ref
            except Exception as e:
                err = str(e)
            self.after(0, lambda: self._update_checked(repo, info, err, silent))
        threading.Thread(target=work, daemon=True).start()

    @staticmethod
    def _vt(v):
        return tuple(int(x) for x in str(v).split(".") if x.isdigit())

    def _update_checked(self, repo, info, err, silent):
        self.upd_btn.configure(text="⟳  Шинэчлэлт шалгах")
        if err or not info:
            if not silent:
                messagebox.showwarning("Шинэчлэлт", f"Шалгаж чадсангүй (интернэт?)\n{err}")
            return
        new = info.get("version", "0")
        if self._vt(new) <= self._vt(VERSION):
            if not silent:
                messagebox.showinfo("Шинэчлэлт", f"Та хамгийн сүүлийн хувилбар (v{VERSION})-ыг ашиглаж байна.")
            return
        self.ver_lbl.configure(text=f"v{VERSION} → v{new} гарсан", text_color=ACCENT)
        self.upd_btn.configure(text="⬇  Шинэчлэх (v" + new + ")", text_color=ACCENT,
                               command=lambda: self.check_update(silent=False))
        notes = info.get("notes", "")
        if FROZEN:
            if not silent:
                messagebox.showinfo("Шинэчлэлт", f"v{new} гарсан:\n\n{notes}\n\n"
                                    "Portable хувилбарыг шинэчлэхийн тулд Python-тэй компьютер дээрээ\n"
                                    "шинэчлээд portable_uusgeh.bat-ийг дахин ажиллуулна уу.")
            return
        if self.proc:
            if not silent:
                messagebox.showinfo("Шинэчлэлт", "Ажил дуусахыг хүлээгээд дахин дарна уу.")
            return
        if messagebox.askyesno("Шинэ хувилбар", f"CineGo Студи v{new} гарлаа (одоо v{VERSION}).\n\n"
                               f"{notes}\n\nОдоо шинэчлэх үү? (хэдхэн секунд)"):
            self._do_update(repo, info)

    def _do_update(self, repo, info):
        files = [f for f in info.get("files", []) if f not in self.PROTECTED and "/" not in f and "\\" not in f]
        self.write(f"Шинэчилж байна: {len(files)} файл...\n")

        def work():
            import shutil, tempfile, time, urllib.request
            tmp = Path(tempfile.mkdtemp(prefix="cinego_upd_"))
            try:
                for f in files:
                    url = f"https://raw.githubusercontent.com/{repo}/{info.get('_ref', 'main')}/{urllib.request.quote(f)}"
                    with urllib.request.urlopen(url, timeout=60) as r:
                        data = r.read()
                    if f.endswith(".py"):
                        compile(data.decode("utf-8"), f, "exec")      # эвдэрхий файл суулгахгүй
                    (tmp / f).write_bytes(data)
                bak = HERE / "_huuchin" / f"v{VERSION}"
                bak.mkdir(parents=True, exist_ok=True)
                for f in files:
                    dst = HERE / f
                    if dst.exists():
                        shutil.copy2(dst, bak / f)
                    shutil.copy2(tmp / f, dst)
                err = None
            except Exception as e:
                err = str(e)
            self.after(0, lambda: self._update_done(info.get("version"), err))
        threading.Thread(target=work, daemon=True).start()

    def _update_done(self, new, err):
        if err:
            messagebox.showerror("Шинэчлэлт", f"Шинэчилж чадсангүй — хуучин хувилбар хэвээр.\n{err}")
            return
        messagebox.showinfo("Шинэчлэлт", f"✓ v{new} суулаа. Программ дахин нээгдэнэ.")
        try:
            subprocess.Popen([sys.executable, str(HERE / "kino_dub_gui.py")], cwd=str(HERE))
        except Exception:
            pass
        self.destroy()

    def check_deps(self):
        """Дутуу сан, ffmpeg байвал анхааруулж, install.bat-ийг санал болгоно."""
        if FROZEN:
            return
        import importlib.util
        import shutil
        need = {"PIL": "Pillow", "numpy": "numpy", "edge_tts": "edge-tts", "anthropic": "anthropic",
                "vlc": "python-vlc"}
        miss = [v for k, v in need.items() if importlib.util.find_spec(k) is None]
        if not shutil.which("ffmpeg"):
            miss.append("ffmpeg")
        if not miss:
            return
        self.write("⚠ Дутуу: " + ", ".join(miss) + " — install.bat-ийг ажиллуулна уу.\n")
        inst = HERE / "install.bat"
        if inst.exists() and messagebox.askyesno(
                "Суулгалт дутуу",
                "Энэ компьютерт программд хэрэгтэй зүйлс дутуу байна:\n\n  " + "\n  ".join(miss) +
                ("\n\nffmpeg-ийг суулгахын тулд cmd-д дараахыг бичнэ үү:\n"
                 "winget install -e --id Gyan.FFmpeg --source winget\n\n" if miss == ["ffmpeg"] else "\n\n") +
                "Одоо install.bat-ийг ажиллуулах уу? (10–20 мин)\n"
                "Дууссаны дараа компьютерээ restart хийгээд программаа дахин нээнэ үү."):
            open_path(inst)

    # ---------- киноны карт
    def refresh_movie(self):
        v = self.video_var.get().strip()
        for w in self.chips.winfo_children():
            w.destroy()
        if not v or not Path(v).exists():
            self.mv_name.configure(text="Кино сонгоогүй байна")
            self.mv_info.configure(text="«Кино сонгох» товчоор видео файлаа сонгоно уу")
            self.thumb.configure(image=None, text="🎞")
            return
        self._remember("last_video", v)
        p = Path(v)
        self.mv_name.configure(text=p.name)
        self.mv_info.configure(text="Мэдээлэл уншиж байна...")
        files = self.media_files()
        chips = []
        if any("Монгол дубляж" in n for n, _ in files):
            chips.append(("✓ Дубляж", GOOD))
        nt = sum(1 for n, _ in files if n.startswith("Трейлер"))
        if nt:
            chips.append((f"✓ Трейлер {nt}", "#5B8DEF"))
        npst = sum(1 for n, _ in files if n.startswith("Постер"))
        if npst:
            chips.append((f"✓ Постер {npst}", "#B06BE0"))
        if any(n.startswith("Огтолсон") for n, _ in files):
            chips.append(("✓ Огтолсон", "#E8B04A"))
        if not chips:
            chips.append(("Шинэ", "#4D5466"))
        for t, c in chips:
            ctk.CTkLabel(self.chips, text=f"  {t}  ", font=font(11, "bold"), fg_color=c, corner_radius=8,
                         text_color="white", height=22).pack(side="left", padx=(0, 6))

        def work():
            info, img = "", None
            try:
                r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                    "stream=width,height:format=duration", "-of", "default=nw=1", str(p)],
                                   capture_output=True, **({"creationflags": 0x08000000} if WIN else {}))
                kv = dict(l.split("=", 1) for l in r.stdout.decode().splitlines() if "=" in l)
                d = float(kv.get("duration", 0) or 0)
                info = (f"{int(d // 3600)}:{int(d // 60 % 60):02d}:{int(d % 60):02d}" if d >= 3600
                        else f"{int(d // 60)}:{int(d % 60):02d}") + " мин"
                if kv.get("width"):
                    info += f"  ·  {kv['width']}×{kv['height']}"
                info += f"  ·  {p.stat().st_size / 1e9:.2f} GB" if p.stat().st_size > 1e9 else \
                        f"  ·  {p.stat().st_size / 1e6:.0f} MB"
                from player import frame_at
                img = frame_at(p, max(1.0, d * 0.12), 352)
            except Exception:
                pass
            self.after(0, lambda: self._movie_loaded(v, info, img))
        threading.Thread(target=work, daemon=True).start()

    def _movie_loaded(self, v, info, img):
        if v != self.video_var.get().strip():
            return
        self.mv_info.configure(text=info or "")
        if img:
            from PIL import Image
            im = img.copy()
            im.thumbnail((176, 99))
            canvas = Image.new("RGB", (176, 99), (38, 42, 52))
            canvas.paste(im, ((176 - im.width) // 2, (99 - im.height) // 2))
            self._thumb = ctk.CTkImage(light_image=canvas, dark_image=canvas, size=(176, 99))
            self.thumb.configure(image=self._thumb, text="")

    # ---------- туслах UI
    def _file_row(self, card, label, var, cmd, hint, pady=4):
        r = ctk.CTkFrame(card, fg_color="transparent")
        r.pack(fill="x", padx=18, pady=pady)
        ctk.CTkLabel(r, text=label, width=70, anchor="w", font=font(13)).pack(side="left")
        ctk.CTkEntry(r, textvariable=var, height=36, font=font(12), fg_color=CARD2,
                     border_width=0, placeholder_text=hint).pack(side="left", fill="x", expand=True)
        ctk.CTkButton(r, text="Сонгох", width=90, height=36, font=font(12), fg_color=CARD2,
                      hover_color="#323745", command=cmd).pack(side="left", padx=(8, 0))

    def _seg(self, card, label, values, default=None):
        ctk.CTkLabel(card, text=label, font=font(12), text_color=TEXT_DIM, anchor="w").pack(
            fill="x", padx=18)
        s = ctk.CTkSegmentedButton(card, values=values, font=font(12), height=32,
                                   selected_color=ACCENT, selected_hover_color=ACCENT_HOVER,
                                   unselected_color=CARD2, fg_color=CARD2)
        s.set(default if default in values else values[0])
        s.pack(fill="x", padx=18, pady=(2, 6))
        return s

    def _entry(self, card, label, key, default="", hint=""):
        ctk.CTkLabel(card, text=label, font=font(12), text_color=TEXT_DIM, anchor="w").pack(
            fill="x", padx=18)
        v = ctk.StringVar(value=self.cfg.get(key, default))
        ctk.CTkEntry(card, textvariable=v, height=34, font=font(12), fg_color=CARD2,
                     border_width=0, placeholder_text=hint).pack(fill="x", padx=18, pady=(2, 10))
        v.trace_add("write", lambda *_: self._remember(key, v.get()))
        return v

    def _remember(self, key, val):
        self.cfg[key] = val
        save_settings(self.cfg)

    def _cols(self, tab):
        f = ctk.CTkFrame(tab, fg_color="transparent")
        f.pack(fill="both", expand=True)
        f.grid_columnconfigure((0, 1), weight=1, uniform="c")
        l = ctk.CTkFrame(f, fg_color="transparent"); l.grid(row=0, column=0, sticky="nsew")
        r = ctk.CTkFrame(f, fg_color="transparent"); r.grid(row=0, column=1, sticky="nsew")
        return l, r

    # ---------- цэс бүрийн агуулга
    def _build_download(self, tab):
        row = ctk.CTkFrame(tab, fg_color="transparent"); row.pack(fill="x", padx=18, pady=(8, 10))
        self.dl_url = ctk.StringVar()
        ctk.CTkEntry(row, textvariable=self.dl_url, height=42, font=font(13), fg_color=CARD2, border_width=0,
                     placeholder_text="YouTube эсвэл Telegram холбоос: https://youtu.be/...  ·  https://t.me/суваг/123").pack(side="left", fill="x", expand=True)

        def paste():
            try:
                self.dl_url.set(self.clipboard_get().strip())
            except Exception:
                pass
        ctk.CTkButton(row, text="📋 Буулгах", width=110, height=42, fg_color=CARD2, hover_color="#323745",
                      font=font(12), command=paste).pack(side="left", padx=(8, 0))
        l, r = self._cols(tab)
        self.dl_q = self._seg(l, "Чанар", ["1080p", "720p", "480p"], self.cfg.get("dl_q", "1080p"))
        self.dl_q.configure(command=lambda v: self._remember("dl_q", v))
        self.dl_pref = self._seg(l, "Хадмал хоёулаа байвал аль хэлийг авах", ["Англи", "Хятад"],
                                 self.cfg.get("dl_pref", "Англи"))
        self.dl_pref.configure(command=lambda v: self._remember("dl_pref", v))
        self.dl_subs = ctk.BooleanVar(value=True)
        ctk.CTkSwitch(r, text="Хадмалыг хамт татах (Whisper-ийн цаг хэмнэнэ)", variable=self.dl_subs,
                      font=font(12), progress_color=ACCENT).pack(anchor="w", padx=18, pady=(18, 6))
        self.dl_auto = ctk.BooleanVar(value=False)
        ctk.CTkSwitch(r, text="Хадмал байхгүй бол YouTube-ийн автомат хадмал", variable=self.dl_auto,
                      font=font(12), progress_color=ACCENT).pack(anchor="w", padx=18, pady=(0, 10))
        fr = ctk.CTkFrame(r, fg_color="transparent"); fr.pack(fill="x", padx=18)
        self.dl_dir = ctk.StringVar(value=self.cfg.get("dl_dir", str(Path.home() / "Downloads" / "CineGo")))
        ctk.CTkEntry(fr, textvariable=self.dl_dir, height=30, font=font(11), fg_color=CARD2,
                     border_width=0).pack(side="left", fill="x", expand=True)

        def pick_dir():
            d = filedialog.askdirectory(title="Хаана хадгалах вэ")
            if d:
                self.dl_dir.set(d); self._remember("dl_dir", d)
        ctk.CTkButton(fr, text="Хавтас", width=70, height=30, fg_color=CARD2, hover_color="#323745",
                      font=font(11), command=pick_dir).pack(side="left", padx=(6, 0))
        tgr = ctk.CTkFrame(tab, fg_color="transparent"); tgr.pack(fill="x", padx=18, pady=(10, 0))
        ctk.CTkLabel(tgr, text="✈ Telegram", font=font(13, "bold"), text_color="#2AABEE").pack(side="left")
        self.tg_status = ctk.CTkLabel(tgr, text="", font=font(11), text_color=TEXT_DIM)
        self.tg_status.pack(side="left", padx=10)
        ctk.CTkButton(tgr, text="Telegram нэвтрэх", width=140, height=30, fg_color="#2AABEE", hover_color="#1E8FC8",
                      font=font(12, "bold"), command=self.tg_login).pack(side="right")
        self._tg_status()
        ctk.CTkLabel(tab, text="⚠ Зөвхөн эрх бүхий видео татна уу (өөрийн, Creative Commons эсвэл эзэмшигчээс "
                               "зөвшөөрөл авсан). Бусдын киног зөвшөөрөлгүй татаж зарах нь зохиогчийн эрх зөрчинө.",
                     font=font(11), text_color="#E8B04A", anchor="w", justify="left", wraplength=780).pack(
            fill="x", padx=18, pady=(10, 4))

    def run_ocr(self):
        v = self.video_var.get().strip()
        if not v or not Path(v).exists():
            messagebox.showinfo("Хадмал унших", "Эхлээд кино файлаа сонгоно уу.")
            return
        if self.proc:
            return
        self.tabs.set("Дубляж")
        self.write("Видеон дээрх хадмалыг уншиж байна (2 цагийн кинонд ~15–25 мин)...\n")
        self._launch(engine_cmd("tools") + ["ocr", "--video", v])

    # ---------- Telegram
    def _tg_status(self):
        ok = (HERE / "telegram.json").exists() and (HERE / "telegram.session").exists()
        self.tg_status.configure(
            text="✓ Нэвтэрсэн — хаалттай сувгийн видео ч татагдана" if ok else
            "Нээлттэй сувгийн холбоос нэвтрэлтгүй ажиллана. Хаалттай сувагт нэвтэрнэ үү.",
            text_color=GOOD if ok else TEXT_DIM)

    def _ask(self, title, text, show=None):
        return (messagebox.askstring(title, text, parent=self, show=show) or "").strip()

    def tg_login(self):
        import json
        if not messagebox.askyesno("Telegram нэвтрэх",
                                   "1. my.telegram.org руу утасны дугаараараа нэвтэрнэ\n"
                                   "2. «API development tools» → App title: CineGo, Platform: Desktop → Create\n"
                                   "3. Гарч ирсэн api_id, api_hash-ийг дараагийн цонхонд оруулна\n\n"
                                   "Таны Telegram бүртгэл энэ компьютерт л хадгалагдана. Үргэлжлүүлэх үү?"):
            return
        api_id = self._ask("Telegram", "api_id (зөвхөн тоо):")
        api_hash = self._ask("Telegram", "api_hash:")
        if not api_id.isdigit() or len(api_hash) < 20:
            messagebox.showwarning("Telegram", "api_id эсвэл api_hash буруу байна.")
            return
        try:
            from telethon.sync import TelegramClient
            from telethon.errors import SessionPasswordNeededError
        except ImportError:
            if FROZEN:
                messagebox.showerror("Telegram", "Энэ хувилбарт Telegram модуль алга.")
                return
            self.write("Telethon суулгаж байна...\n"); self.update()
            subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "telethon"],
                           capture_output=True, **({"creationflags": 0x08000000} if WIN else {}))
            import importlib; importlib.invalidate_caches()
            from telethon.sync import TelegramClient
            from telethon.errors import SessionPasswordNeededError
        import asyncio
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        client = TelegramClient(str(HERE / "telegram"), int(api_id), api_hash, loop=loop)
        try:
            client.connect()
            if not client.is_user_authorized():
                phone = self._ask("Telegram", "Утасны дугаар (+976XXXXXXXX):")
                if not phone:
                    return
                client.send_code_request(phone)
                code = self._ask("Telegram", "Telegram-д ирсэн кодыг оруулна уу:")
                try:
                    client.sign_in(phone, code)
                except SessionPasswordNeededError:
                    pw = self._ask("Telegram", "Хоёр шатлалт нууц үг (2FA):", show="•")
                    client.sign_in(password=pw)
            me = client.get_me()
            (HERE / "telegram.json").write_text(json.dumps({"api_id": int(api_id), "api_hash": api_hash}),
                                                encoding="utf-8")
            self.write(f"✓ Telegram-аар нэвтэрлээ: {getattr(me, 'first_name', '')}\n")
        except Exception as e:
            messagebox.showerror("Telegram", f"Нэвтэрч чадсангүй:\n{e}")
        finally:
            try:
                client.disconnect()
            except Exception:
                pass
            self._tg_status()

    def _build_dub(self, tab):
        self._file_row(tab, "Хадмал", self.srt_var, self.pick_srt,
                       "Заавал биш — байхгүй бол ярианаас нь сонсож бичнэ", pady=(4, 4))
        orow = ctk.CTkFrame(tab, fg_color="transparent"); orow.pack(fill="x", padx=18, pady=(0, 10))
        ctk.CTkButton(orow, text="🔍  Видеон дээрх хадмалыг унших", height=30, fg_color="#2F6FDB",
                      hover_color="#2558B0", font=font(12, "bold"), command=self.run_ocr).pack(side="left", padx=(70, 0))
        ctk.CTkLabel(orow, text="Дүрсэнд шатаасан англи/хятад хадмалыг уншиж SRT болгоно (үнэгүй)",
                     font=font(11), text_color=TEXT_DIM).pack(side="left", padx=10)
        l, r = self._cols(tab)
        self.len_seg = self._seg(l, "Хэмжээ", ["Туршилт (10 мин)", "Бүтэн кино"])
        self.mode_seg = self._seg(l, "Эх дуу", ["Намсгах (хурдан)", "Арилгах (удаан)"])
        self.lang_seg = self._seg(l, "Киноны хэл", ["Автомат", "Англи", "Хятад"])
        vol = ctk.CTkFrame(l, fg_color="transparent"); vol.pack(fill="x", padx=18, pady=(0, 4))
        vol.grid_columnconfigure((0, 1), weight=1)
        self.bg_lbl = ctk.CTkLabel(vol, text="", font=font(12), text_color=TEXT_DIM, anchor="w")
        self.bg_lbl.grid(row=0, column=0, sticky="w")
        self.vo_lbl = ctk.CTkLabel(vol, text="", font=font(12), text_color=TEXT_DIM, anchor="w")
        self.vo_lbl.grid(row=0, column=1, sticky="w", padx=(10, 0))
        self.bg_vol = ctk.CTkSlider(vol, from_=0, to=150, number_of_steps=30, progress_color=ACCENT,
                                    button_color=ACCENT, command=self._vol_changed)
        self.bg_vol.set(self.cfg.get("bg_volume", 90)); self.bg_vol.grid(row=1, column=0, sticky="ew")
        self.vo_vol = ctk.CTkSlider(vol, from_=50, to=200, number_of_steps=30, progress_color=ACCENT,
                                    button_color=ACCENT, command=self._vol_changed)
        self.vo_vol.set(self.cfg.get("voice_volume", 100)); self.vo_vol.grid(row=1, column=1, sticky="ew", padx=(10, 0))
        self._vol_changed()
        self.pros_var = ctk.BooleanVar(value=self.cfg.get("prosody", True))
        ctk.CTkSwitch(l, text="Эх жүжигчний чанга, өнгө, сэтгэл хөдлөлийг дуурайх", variable=self.pros_var,
                      font=font(12), progress_color=ACCENT,
                      command=lambda: self._remember("prosody", self.pros_var.get())).pack(anchor="w", padx=18, pady=(8, 0))
        self.review_var = ctk.BooleanVar(value=False)
        self.engine_seg = self._seg(r, "Орчуулагч", ["Claude", "Gemini (үнэгүй)"],
                                    self.cfg.get("engine", "Claude"))
        self.engine_seg.configure(command=self.on_engine)
        self.whisper_seg = self._seg(r, "Хадмалгүй үед ярианаас бичих", ["Хурдан (small)", "Нарийн (medium)"],
                                     self.cfg.get("whisper", "Хурдан (small)"))
        self.whisper_seg.configure(command=lambda v: self._remember("whisper", v))
        self.key_var = ctk.StringVar(value=read_key(self.engine()))
        self.key_entry = ctk.CTkEntry(r, textvariable=self.key_var, show="•", height=34,
                                      placeholder_text="API түлхүүр", font=font(12),
                                      fg_color=CARD2, border_width=0)
        self.key_entry.pack(fill="x", padx=18, pady=(2, 6))
        row = ctk.CTkFrame(r, fg_color="transparent")
        row.pack(fill="x", padx=18, pady=4)
        ctk.CTkButton(row, text="Харуулах", width=90, height=30, fg_color=CARD2,
                      hover_color="#323745", font=font(12), command=self.toggle_key).pack(side="left")
        ctk.CTkButton(row, text="Хадгалах", width=90, height=30, fg_color=ACCENT,
                      hover_color=ACCENT_HOVER, font=font(12), command=self.save_key).pack(side="left", padx=8)
        self.key_status = ctk.CTkLabel(r, text="", font=font(12), anchor="w")
        self.key_status.pack(fill="x", padx=18, pady=(4, 0))
        self._key_status()
        ctk.CTkButton(r, text="✎  Орчуулга засах (видео үзэнгээ)", height=34, fg_color=GOOD,
                      hover_color="#2E9A61", font=font(12, "bold"),
                      command=self.open_editor).pack(anchor="w", padx=18, pady=(12, 0))

    # ---------- хоолой
    BUILTIN = {
        "M1": ("BATAA", 0, 0, "Эрэгтэй — гол баатар"), "M2": ("BATAA", -12, -4, "Эрэгтэй — бүдүүн, тайван"),
        "M3": ("BATAA", 12, 5, "Эрэгтэй — залуу"), "M4": ("BATAA", -22, -10, "Эрэгтэй — өндөр настан"),
        "M5": ("BATAA", 6, -8, "Эрэгтэй — удаан, нам"), "F1": ("YESUI", 0, 0, "Эмэгтэй — гол баатар"),
        "F2": ("YESUI", -12, -4, "Эмэгтэй — бүдүүн, төлөв"), "F3": ("YESUI", 12, 5, "Эмэгтэй — залуу"),
        "F4": ("YESUI", -20, -10, "Эмэгтэй — өндөр настан"), "C1": ("YESUI", 30, 6, "Хүүхэд"),
    }

    def _vol_changed(self, *_):
        b, v = int(self.bg_vol.get()), int(self.vo_vol.get())
        self.bg_lbl.configure(text=f"Ард дуу: {b}%" + ("  (дуугүй)" if b == 0 else ""))
        self.vo_lbl.configure(text=f"Монгол яриа: {v}%")
        self.cfg["bg_volume"], self.cfg["voice_volume"] = b, v
        save_settings(self.cfg)

    def _custom_voices(self):
        try:
            import json
            return json.loads((HERE / "voices.json").read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _save_custom(self, d):
        import json
        (HERE / "voices.json").write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")

    def _build_voices(self, tab):
        l, r = self._cols(tab)
        ctk.CTkLabel(l, text="Хоолойнууд  (▶ сонсох · ✎ хуулж засах)", font=font(12), text_color=TEXT_DIM,
                     anchor="w").pack(fill="x", padx=18)
        self.voice_list = ctk.CTkScrollableFrame(l, fg_color=CARD2, height=130, corner_radius=10)
        self.voice_list.pack(fill="both", expand=True, padx=18, pady=(4, 6))
        el = ctk.CTkFrame(l, fg_color="transparent"); el.pack(fill="x", padx=18)
        self.el_key = ctk.StringVar(value=self._read_el_key())
        ctk.CTkEntry(el, textvariable=self.el_key, show="•", height=30, width=150, font=font(11),
                     fg_color=CARD2, border_width=0, placeholder_text="ElevenLabs API түлхүүр").pack(side="left")
        ctk.CTkButton(el, text="⟳ ElevenLabs хоолой татах", height=30, fg_color="#5B4BDB",
                      hover_color="#4A3CC0", font=font(11, "bold"), command=self.import_eleven).pack(
            side="left", padx=6, fill="x", expand=True)
        # маягт
        row = ctk.CTkFrame(r, fg_color="transparent"); row.pack(fill="x", padx=18)
        self.v_name = ctk.StringVar(value="")
        ctk.CTkEntry(row, textvariable=self.v_name, height=32, font=font(12), fg_color=CARD2, border_width=0,
                     placeholder_text="Шинэ хоолойны нэр (жишээ: Муу санаатан)").pack(fill="x")
        self.v_base = self._seg(r, "Суурь хоолой", ["Батаа (эрэгтэй)", "Есүй (эмэгтэй)"])
        sl = ctk.CTkFrame(r, fg_color="transparent"); sl.pack(fill="x", padx=18)
        sl.grid_columnconfigure((0, 1), weight=1)
        self.v_pitch_lbl = ctk.CTkLabel(sl, text="Өнгө: 0", font=font(12), text_color=TEXT_DIM, anchor="w")
        self.v_pitch_lbl.grid(row=0, column=0, sticky="w")
        self.v_rate_lbl = ctk.CTkLabel(sl, text="Хурд: 0%", font=font(12), text_color=TEXT_DIM, anchor="w")
        self.v_rate_lbl.grid(row=0, column=1, sticky="w", padx=(10, 0))
        self.v_pitch = ctk.CTkSlider(sl, from_=-40, to=40, number_of_steps=80, progress_color=ACCENT,
                                     button_color=ACCENT, command=lambda v: self.v_pitch_lbl.configure(
                                         text=f"Өнгө: {int(v):+d}  ({'бүдүүн' if v < -3 else 'нарийн' if v > 3 else 'хэвийн'})"))
        self.v_pitch.set(0); self.v_pitch.grid(row=1, column=0, sticky="ew")
        self.v_rate = ctk.CTkSlider(sl, from_=-30, to=30, number_of_steps=60, progress_color=ACCENT,
                                    button_color=ACCENT, command=lambda v: self.v_rate_lbl.configure(
                                        text=f"Хурд: {int(v):+d}%  ({'удаан' if v < -3 else 'хурдан' if v > 3 else 'хэвийн'})"))
        self.v_rate.set(0); self.v_rate.grid(row=1, column=1, sticky="ew", padx=(10, 0))
        self.v_text = ctk.StringVar(value=self.cfg.get("sample", "Чи намайг яагаад орхисон юм бэ? Би чамайг хүлээсэн шүү дээ."))
        ctk.CTkEntry(r, textvariable=self.v_text, height=30, font=font(12), fg_color=CARD2,
                     border_width=0).pack(fill="x", padx=18, pady=(10, 6))
        b = ctk.CTkFrame(r, fg_color="transparent"); b.pack(fill="x", padx=18)
        ctk.CTkButton(b, text="🔈 Сонсох", width=100, height=32, fg_color=CARD2, hover_color="#323745",
                      font=font(12), command=self.preview_voice).pack(side="left")
        ctk.CTkButton(b, text="+ Хоолой хадгалах", height=32, fg_color=ACCENT, hover_color=ACCENT_HOVER,
                      font=font(12, "bold"), command=self.add_voice).pack(side="left", padx=8)
        self.v_status = ctk.CTkLabel(r, text="", font=font(11), text_color=TEXT_DIM, anchor="w")
        self.v_status.pack(fill="x", padx=18, pady=(4, 0))
        self.refresh_voices()

    def _read_el_key(self):
        try:
            return (HERE / "elevenlabs_key.txt").read_text(encoding="utf-8").strip()
        except Exception:
            return ""

    def import_eleven(self):
        key = "".join(self.el_key.get().split())
        if not key:
            messagebox.showwarning("ElevenLabs", "ElevenLabs API түлхүүрээ оруулна уу.\n"
                                   "elevenlabs.io → Profile → API Keys")
            return
        (HERE / "elevenlabs_key.txt").write_text(key, encoding="utf-8")
        self.v_status.configure(text="ElevenLabs-ээс хоолой татаж байна...", text_color=TEXT_DIM)

        def work():
            import json, urllib.request, urllib.error
            try:
                req = urllib.request.Request("https://api.elevenlabs.io/v1/voices", headers={"xi-api-key": key})
                with urllib.request.urlopen(req, timeout=30) as r:
                    voices = json.loads(r.read().decode("utf-8")).get("voices", [])
                err = None
            except urllib.error.HTTPError as e:
                voices, err = [], f"Алдаа {e.code}: түлхүүрээ шалгана уу"
            except Exception as e:
                voices, err = [], f"Холбогдож чадсангүй: {e}"
            self.after(0, lambda: self._eleven_done(voices, err))
        threading.Thread(target=work, daemon=True).start()

    def _eleven_done(self, voices, err):
        if err:
            self.v_status.configure(text=err, text_color=BAD)
            return
        d = self._custom_voices()
        have = {v.get("voice_id") for v in d.values() if v.get("engine") == "eleven"}
        mn = [v for v in voices if (v.get("labels") or {}).get("language") == "mn"
              or "mongol" in (v.get("description") or "").lower()]
        pick = mn or voices
        added = 0
        n = 1
        for v in pick:
            if v["voice_id"] in have:
                continue
            while f"E{n}" in d:
                n += 1
            lab = v.get("labels") or {}
            d[f"E{n}"] = {"engine": "eleven", "voice_id": v["voice_id"], "name": v.get("name", "ElevenLabs"),
                          "gender": lab.get("gender", ""), "preview": v.get("preview_url", "")}
            added += 1
        self._save_custom(d)
        self.refresh_voices()
        msg = f"✓ {added} шинэ хоолой нэмэгдлээ" + ("" if mn else " (монгол шошготой хоолой олдсонгүй — бүгдийг нэмлээ)")
        self.v_status.configure(text=msg + ". Засварлагч дээр дүрд оноож болно.", text_color=GOOD)

    def all_voices(self):
        d = {k: v for k, v in self.BUILTIN.items()}
        for k, v in self._custom_voices().items():
            if v.get("engine") == "eleven":
                d[k] = ("ELEVEN", 0, 0, v.get("name", k))
                continue
            d[k] = (v.get("base", "BATAA"), int(v.get("pitch", 0)), int(v.get("rate", 0)), v.get("name", k))
        return d

    def refresh_voices(self):
        for w in self.voice_list.winfo_children():
            w.destroy()
        custom = self._custom_voices()
        for code, (base, pitch, rate, name) in self.all_voices().items():
            row = ctk.CTkFrame(self.voice_list, fg_color="transparent")
            row.pack(fill="x", pady=1)
            ctk.CTkLabel(row, text=code, width=34, font=font(12, "bold"),
                         text_color=ACCENT if code in custom else "#DDE1EA").pack(side="left")
            ctk.CTkLabel(row, text=f"{name}", font=font(12), anchor="w").pack(side="left", fill="x", expand=True)
            if base == "ELEVEN":
                ctk.CTkLabel(row, text="ElevenLabs", font=font(11), text_color="#8F84FF").pack(side="left", padx=4)
                ctk.CTkButton(row, text="▶", width=28, height=24, fg_color=CARD, hover_color="#323745",
                              command=lambda c=code: self.preview_eleven(c)).pack(side="left", padx=1)
            else:
                ctk.CTkLabel(row, text=f"{'Б' if base == 'BATAA' else 'Е'} {pitch:+d} {rate:+d}%", font=font(11),
                             text_color=TEXT_DIM).pack(side="left", padx=4)
                ctk.CTkButton(row, text="▶", width=28, height=24, fg_color=CARD, hover_color="#323745",
                              command=lambda b=base, p=pitch, r_=rate: self.preview_voice(b, p, r_)).pack(side="left", padx=1)
                ctk.CTkButton(row, text="✎", width=28, height=24, fg_color=CARD, hover_color="#323745",
                              command=lambda c=code: self.edit_voice(c)).pack(side="left", padx=1)
            if code in custom:
                ctk.CTkButton(row, text="✕", width=28, height=24, fg_color=CARD, hover_color="#3A2226",
                              command=lambda c=code: self.del_voice(c)).pack(side="left", padx=1)

    def edit_voice(self, code):
        base, pitch, rate, name = self.all_voices()[code]
        custom = code in self._custom_voices()
        self.v_name.set(name if custom else name + " (хуулбар)")
        self._edit_code = code if custom else None
        self.v_base.set("Есүй (эмэгтэй)" if base == "YESUI" else "Батаа (эрэгтэй)")
        self.v_pitch.set(pitch); self.v_pitch._command(pitch)
        self.v_rate.set(rate); self.v_rate._command(rate)

    def _form(self):
        return ("YESUI" if self.v_base.get().startswith("Есүй") else "BATAA",
                int(self.v_pitch.get()), int(self.v_rate.get()))

    def add_voice(self):
        name = self.v_name.get().strip()
        if not name:
            messagebox.showwarning("Хоолой", "Хоолойдоо нэр өгнө үү.")
            return
        base, pitch, rate = self._form()
        d = self._custom_voices()
        code = getattr(self, "_edit_code", None)
        if not code or code not in d:
            n = 1
            while f"U{n}" in d:
                n += 1
            code = f"U{n}"
        d[code] = {"base": base, "pitch": pitch, "rate": rate, "name": name}
        self._save_custom(d)
        self._edit_code = None
        self.v_name.set("")
        self.refresh_voices()
        self.v_status.configure(text=f"✓ {code} хадгалагдлаа — засварлагч дээр дүрд оноож болно", text_color=GOOD)

    def del_voice(self, code):
        if not messagebox.askyesno("Хоолой", f"{code} хоолойг устгах уу?"):
            return
        d = self._custom_voices(); d.pop(code, None); self._save_custom(d)
        self.refresh_voices()

    def preview_voice(self, base=None, pitch=None, rate=None):
        if base is None:
            base, pitch, rate = self._form()
        text = self.v_text.get().strip() or "Сайн байна уу?"
        self._remember("sample", text)
        voice = "mn-MN-YesuiNeural" if base == "YESUI" else "mn-MN-BataaNeural"
        import tempfile
        out = Path(tempfile.gettempdir()) / f"cinego_voice_{base}_{pitch}_{rate}.mp3"
        self.v_status.configure(text="Дуу үүсгэж байна...", text_color=TEXT_DIM)

        def work():
            r = subprocess.run(engine_cmd("edge") + ["--voice", voice, f"--pitch={pitch:+d}Hz",
                                f"--rate={rate:+d}%", "--text", text, "--write-media", str(out)],
                               capture_output=True, **({"creationflags": 0x08000000} if WIN else {}))
            self.after(0, lambda: self._play_sample(out, r.returncode == 0))
        threading.Thread(target=work, daemon=True).start()

    def preview_eleven(self, code):
        v = self._custom_voices().get(code, {})
        url = v.get("preview")
        if not url:
            self.v_status.configure(text="Энэ хоолойд жишээ дуу алга.", text_color=TEXT_DIM)
            return
        import tempfile
        out = Path(tempfile.gettempdir()) / f"cinego_el_{code}.mp3"
        self.v_status.configure(text="Жишээ дууг татаж байна (кредит зарцуулахгүй)...", text_color=TEXT_DIM)

        def work():
            import urllib.request
            ok = True
            try:
                if not out.exists():
                    with urllib.request.urlopen(url, timeout=30) as r:
                        out.write_bytes(r.read())
            except Exception:
                ok = False
            self.after(0, lambda: self._play_sample(out, ok))
        threading.Thread(target=work, daemon=True).start()

    def _play_sample(self, path, ok):
        if not ok or not path.exists():
            self.v_status.configure(text="Дуу үүсгэж чадсангүй (интернэт?)", text_color=BAD)
            return
        self.v_status.configure(text="🔈", text_color=TEXT_DIM)
        try:
            from player import HAS_VLC, _inst
            if HAS_VLC:
                if getattr(self, "_sample_mp", None):
                    self._sample_mp.stop()
                self._sample_mp = _inst.media_player_new()
                self._sample_mp.set_media(_inst.media_new(str(path)))
                self._sample_mp.play()
                return
        except Exception:
            pass
        open_path(path)

    def _build_cut(self, tab):
        ctk.CTkLabel(tab, text="Видеоны хүссэн хэсгүүдийг огтолж авах, эсвэл хасах", font=font(14, "bold"),
                     anchor="w").pack(fill="x", padx=18, pady=(10, 6))
        ctk.CTkLabel(tab, text=("1.  «✂ Огтлох цонх нээх» дарна (эх кино, дубляж, трейлер аль нь ч болно).\n"
                                "2.  Видеог тоглуулж байгаад хэсгийн эхэнд «[ Эхлэл» (I товч), төгсгөлд\n"
                                "     «Төгсгөл ]» (O товч) дарна. Хэдэн ч хэсэг тэмдэглэж болно.\n"
                                "3.  «Үлдээх» — зөвхөн тэмдэглэсэн хэсгүүд үлдэнэ (жишээ нь клип, сурталчилгаа).\n"
                                "     «Хасах» — тэмдэглэсэн хэсгүүдийг хасна (эхлэл/төгсгөлийн титр, сурталчилгаа).\n"
                                "4.  «Огтолж хадгалах» — киноны хажууд  ..._cut.mp4  болж гарна."),
                     font=font(12), text_color=TEXT_DIM, justify="left", anchor="w").pack(fill="x", padx=18)
        ctk.CTkButton(tab, text="✂  Огтлох цонх нээх", height=38, width=220, fg_color=ACCENT,
                      hover_color=ACCENT_HOVER, font=font(13, "bold"),
                      command=self.open_cutter).pack(anchor="w", padx=18, pady=12)

    def open_cutter(self):
        files = [(n, p) for n, p in self.media_files() if not p.lower().endswith(".png")]
        if not files:
            messagebox.showinfo("Огтлох", "Эхлээд кино файлаа сонгоно уу.")
            return
        try:
            from player import Player
        except Exception as e:
            messagebox.showerror("Огтлох", f"Тоглуулагч ачаалж чадсангүй: {e}")
            return
        for w in ("_player", "_cutter"):
            o = getattr(self, w, None)
            if o:
                try: o.close()
                except Exception: pass

        def on_cut(src, segs, mode, precise):
            cmd = engine_cmd("tools") + ["cut", "--video", src, "--segments", segs, "--mode", mode]
            if precise:
                cmd.append("--precise")
            self.write(f"Огтолж байна: {Path(src).name}\n")
            self._launch(cmd)
        sel = next((n for n, p in files if "_MN" in p and "_trailer" not in p), files[0][0])
        self._cutter = Player(self, files, sel, cut_mode=True, on_cut=on_cut)

    def _build_trailer(self, tab):
        l, r = self._cols(tab)
        self.tr_len = self._seg(l, "Урт", ["30 сек", "60 сек", "90 сек", "2 мин"], "60 сек")
        self.tr_aspect = self._seg(l, "Хэлбэр", ["Хэвтээ 16:9", "Босоо 9:16 (Reels)", "Дөрвөлжин 1:1"])
        self.tr_audio = self._seg(l, "Дуу", ["Монгол дубляж", "Эх дуу"])
        self.tr_logo = ctk.BooleanVar(value=True)
        ctk.CTkSwitch(r, text="Лого нэмэх (Лого цэсний тохиргоогоор)", variable=self.tr_logo,
                      font=font(12), progress_color=ACCENT).pack(anchor="w", padx=18, pady=(18, 10))
        self.tr_end = ctk.BooleanVar(value=True)
        ctk.CTkSwitch(r, text="Төгсгөлд нэр, үнэ бүхий зураг (4 сек)", variable=self.tr_end,
                      font=font(12), progress_color=ACCENT).pack(anchor="w", padx=18, pady=(0, 10))
        ctk.CTkLabel(r, text="Киноны хамгийн хүчтэй (чанга) мөчүүдийг\nавтоматаар сонгож огтолно. Төгсгөлийн\n"
                             "15%-ийг spoiler болохоос сэргийлж авахгүй.\nНэр, үнийг «Постер» цэснээс авна.",
                     font=font(11), text_color=TEXT_DIM, justify="left", anchor="w").pack(fill="x", padx=18)

    def _build_poster(self, tab):
        l, r = self._cols(tab)
        self.p_title = self._entry(l, "Киноны нэр (монголоор)", "title", "", "Жишээ: Хайрын урт зам")
        self.p_sub = self._entry(l, "Төрөл, он", "subtitle", "", "Драм · 2025 · Хятад")
        self.p_price = self._entry(r, "Үнэ", "price", "5,000₮")
        self.p_contact = self._entry(r, "Холбоо барих", "contact", "Messenger-ээр захиалаарай · CineGo")
        self.p_size = self._seg(r, "Хэмжээ", ["FB пост 4:5", "Story 9:16", "1:1", "16:9"])
        self.p_method = self._seg(l, "Арга", ["Киноны кадраар (үнэгүй)", "✨ Gemini Nano Banana"],
                                  self.cfg.get("p_method", "Киноны кадраар (үнэгүй)"))
        self.p_method.configure(command=lambda v: (self._remember("p_method", v), self._ai_toggle()))
        self.ai_box = ctk.CTkFrame(tab, fg_color="transparent")
        self.p_prompt = self._entry(self.ai_box, "Gemini-д хүсэлт — хэв маяг, өнгө, уур амьсгал (заавал биш)", "p_prompt",
                                    "", "Жишээ: бороотой шөнө, романтик, улаан өнгө давамгайлсан")
        self.p_textmode = self._seg(self.ai_box, "Бичвэр", ["Программ бичнэ (монгол үсэг алдаагүй)", "Gemini өөрөө бичнэ"],
                                    self.cfg.get("p_textmode", "Программ бичнэ (монгол үсэг алдаагүй)"))
        self.p_textmode.configure(command=lambda v: self._remember("p_textmode", v))
        ctk.CTkLabel(self.ai_box, text="Gemini-ийн зураг үүсгэх нь төлбөртэй: ~$0.04 (≈130₮) / постер. "
                                       "Google AI Studio дээр Billing идэвхтэй байх ёстой. Түлхүүр: Дубляж цэсний Gemini.",
                     font=font(11), text_color=TEXT_DIM, anchor="w", wraplength=760, justify="left").pack(fill="x", padx=18)
        self._ai_toggle()

    def _ai_toggle(self):
        if self.p_method.get().startswith("✨"):
            self.ai_box.pack(fill="x", pady=(4, 0))
        else:
            self.ai_box.pack_forget()

    def _build_logo(self, tab):
        self.logo_var = ctk.StringVar(value=self.cfg.get("logo", ""))
        self.logo_var.trace_add("write", lambda *_: self._remember("logo", self.logo_var.get()))
        self._file_row(tab, "Лого", self.logo_var, self.pick_logo,
                       "PNG (тунгалаг дэвсгэртэй байвал сайн)", pady=(4, 10))
        l, r = self._cols(tab)
        pos_names = ["Баруун дээд", "Зүүн дээд", "Баруун доод", "Зүүн доод", "Гараар"]
        self.lg_pos = self._seg(l, "Байрлал", pos_names, self.cfg.get("pos", "Баруун дээд"))
        self.lg_pos.configure(command=lambda v: self._remember("pos", v))
        self.brand = self._entry(l, "Лого байхгүй үед бичих нэр", "brand", "CineGo")
        ctk.CTkLabel(r, text="Хэмжээ", font=font(12), text_color=TEXT_DIM, anchor="w").pack(fill="x", padx=18)
        self.lg_size = ctk.CTkSlider(r, from_=0.04, to=0.45, progress_color=ACCENT, button_color=ACCENT,
                                     command=lambda v: self._remember("logo_size", v))
        self.lg_size.set(self.cfg.get("logo_size", 0.12))
        self.lg_size.pack(fill="x", padx=18, pady=(4, 12))
        ctk.CTkLabel(r, text="Тунгалаг байдал", font=font(12), text_color=TEXT_DIM, anchor="w").pack(fill="x", padx=18)
        self.lg_op = ctk.CTkSlider(r, from_=0.3, to=1.0, progress_color=ACCENT, button_color=ACCENT,
                                   command=lambda v: self._remember("opacity", v))
        self.lg_op.set(self.cfg.get("opacity", 0.85))
        self.lg_op.pack(fill="x", padx=18, pady=(4, 12))
        ctk.CTkButton(r, text="🎯  Видео дээр харж байрлуулах", height=36, fg_color=ACCENT,
                      hover_color=ACCENT_HOVER, font=font(13, "bold"),
                      command=self.place_logo).pack(fill="x", padx=18, pady=(0, 10))
        ctk.CTkLabel(r, text="«Эхлүүлэх» дарвал бүтэн кинонд лого нэмнэ\n(дубляжтай хувилбар байвал түүнд). Удаан.",
                     font=font(11), text_color=TEXT_DIM, justify="left", anchor="w").pack(fill="x", padx=18)

    def write(self, text):
        if self.remote:
            self.remote.add_log(text)
        self.log.configure(state="normal")
        self.log.insert("end", text)
        self.log.see("end")
        self.log.configure(state="disabled")

    # ---------- үйлдлүүд
    def pick_video(self):
        p = filedialog.askopenfilename(title="Кино сонгох", filetypes=[
            ("Видео", "*.mp4 *.mkv *.avi *.mov *.webm *.m4v *.ts"), ("Бүх файл", "*.*")])
        if p:
            self._set_video(p)

    def _set_video(self, p):
        if True:
            self.video_var.set(p)
            v = Path(p)
            for cand in (v.with_suffix(".srt"), v.with_suffix(".en.srt"), v.with_suffix(".zh.srt")):
                if cand.exists():
                    self.srt_var.set(str(cand))
                    break
            else:
                self.srt_var.set("")

    def pick_srt(self):
        p = filedialog.askopenfilename(title="Хадмал сонгох", filetypes=[
            ("Хадмал", "*.srt"), ("Бүх файл", "*.*")])
        if p:
            if Path(p).name == "mongol.srt" or Path(p).parent.name.endswith(("_dub", "_dub_test")):
                messagebox.showwarning("Хадмал", "Энэ бол программын гаргасан монгол хадмал.\n"
                                       "Киноны эх хэл дээрх (англи/хятад) хадмалыг сонгоно уу.")
                return
            self.srt_var.set(p)

    def engine(self):
        return "gemini" if self.engine_seg.get().startswith("Gemini") else "claude"

    def on_engine(self, v):
        self._remember("engine", v)
        self.key_var.set(read_key(self.engine()))
        self._key_status()

    def toggle_key(self):
        self.key_entry.configure(show="" if self.key_entry.cget("show") else "•")

    def save_key(self):
        k = "".join(self.key_var.get().split())
        key_file(self.engine()).write_text(k, encoding="utf-8")
        self._key_status()

    def _key_status(self):
        eng = self.engine()
        k = read_key(eng)
        where = ("aistudio.google.com → Get API key" if eng == "gemini"
                 else "platform.claude.com → API keys")
        if k:
            self.key_status.configure(text="✓ Түлхүүр хадгалагдсан", text_color=GOOD)
        else:
            self.key_status.configure(text=f"✕ Түлхүүр алга — {where}", text_color=BAD)

    def _workdir(self):
        v = self.video_var.get().strip()
        if not v:
            return None
        v = Path(v)
        test = self.len_seg.get().startswith("Туршилт")
        return v.parent / (v.stem + ("_dub_test" if test else "_dub"))

    def media_files(self):
        v = self.video_var.get().strip()
        if not v or not Path(v).exists():
            return []
        v = Path(v)
        out = [("Эх кино — " + v.name, str(v))]
        for f in sorted(v.parent.glob(v.stem + "*")):
            if f == v or not f.is_file() or f.suffix.lower() not in (".mp4", ".mkv", ".png"):
                continue
            n = f.name
            label = ("Огтолсон — " if "_cut" in n else
                     "Монгол дубляж — " if "_MN" in n and "_trailer" not in n else
                     "Трейлер — " if "_trailer" in n else
                     "Постер — " if "_poster" in n else
                     "Логотой — " if "_logo" in n else "") + n
            out.append((label, str(f)))
        return out

    def watch(self, select_path=None):
        if select_path and str(select_path).lower().endswith(".srt"):
            open_path(select_path)
            return
        files = self.media_files()
        if not files:
            messagebox.showinfo("Үзэх", "Эхлээд кино файлаа сонгоно уу.")
            return
        sel = None
        if select_path:
            sel = next((n for n, p in files if Path(p) == Path(select_path)), None)
        elif len(files) > 1:
            sel = next((n for n, p in files if "_MN" in p and "_trailer" not in p), None)
        try:
            from player import Player
        except Exception as e:
            messagebox.showerror("Үзэх", f"Тоглуулагч ачаалж чадсангүй: {e}")
            return
        if getattr(self, "_player", None) and self._player.winfo_exists():
            self._player.close()
        self._player = Player(self, files, sel)

    def open_editor(self):
        v = self.video_var.get().strip()
        if not v or not Path(v).exists():
            messagebox.showinfo("Орчуулга засах", "Эхлээд кино файлаа сонгоно уу.")
            return
        if self.proc:
            messagebox.showinfo("Орчуулга засах", "Ажил дуусахыг хүлээнэ үү.")
            return
        v = Path(v)
        test = self.len_seg.get().startswith("Туршилт")
        work = self._workdir()
        eng = self.engine()
        tag = "" if eng == "claude" else f"_{eng}"
        cands = [v.with_name(f"{v.stem}_MN{tag}{'_test' if test else ''}.mp4")]
        if test:
            cands.append(work / "clip.mp4")
        cands.append(v)
        video = next((c for c in cands if c.exists()), v)
        if getattr(self, "_player", None):
            try: self._player.close()
            except Exception: pass
        try:
            from editor import Editor
        except Exception as e:
            messagebox.showerror("Орчуулга засах", f"Засварлагч ачаалж чадсангүй: {e}")
            return

        def regen():
            self.tabs.set("Дубляж"); self.on_tab()
            self.write("Засварласан мөрүүдийн дууг шинэчилж байна...\n")
            self.start()
        self._editor = Editor(self, work, video, eng, engine_cmd("edge"), on_regen=regen)

    def open_folder(self):
        w = self._workdir()
        if w and w.exists():
            open_path(w)
        elif self.video_var.get():
            open_path(Path(self.video_var.get()).parent)

    def open_chars(self):
        w = self._workdir()
        f = w / "characters.json" if w else None
        if f and f.exists():
            open_path(f)
            messagebox.showinfo("Дүр, хоолой",
                "\"voice\"-ийг солиод хадгалж, «Эхлүүлэх» дахин дарна уу.\n\n"
                "M1 гол баатар, M2 бүдүүн, M3 залуу, M4 настан, M5 удаан/нам\n"
                "F1 гол баатар, F2 бүдүүн, F3 залуу, F4 настан, C1 хүүхэд")
        else:
            messagebox.showinfo("Дүр, хоолой", "Орчуулга хийгдсэний дараа энэ файл үүснэ.")

    def on_tab(self, *_):
        t = self.tabs.get()
        if not t:
            return
        for n, b in self.nav.items():
            b.configure(fg_color=ACCENT if n == t else "transparent",
                        text_color="white" if n == t else "#C9CED8",
                        hover_color=ACCENT_HOVER if n == t else "#22252E")
        meta = next(p for p in self.PAGES if p[0] == t)
        self.page_title.configure(text=meta[2])
        self.page_sub.configure(text=meta[3])
        self._remember("page", t)
        self.start_btn.configure(text={"Татах": "📥   Татах", "Дубляж": "▶   Дубляж хийх", "Хоолой": "🔈   Сонсох",
                                       "Трейлер": "▶   Трейлер хийх",
                                       "Постер": "▶   Постер хийх", "Лого": "▶   Кинонд лого нэмэх",
                                       "Огтлох": "✂   Огтлох цонх нээх"}[t])

    def place_logo(self):
        logo = self.logo_var.get().strip()
        v = self.video_var.get().strip()
        if not logo or not Path(logo).exists():
            messagebox.showinfo("Лого", "Эхлээд лого зургаа сонгоно уу.")
            return
        if not v or not Path(v).exists():
            messagebox.showinfo("Лого", "Эхлээд кино файлаа сонгоно уу.")
            return
        try:
            from logo_placer import LogoPlacer
        except Exception as e:
            messagebox.showerror("Лого", f"Ачаалж чадсангүй: {e}")
            return

        def saved(x, y, size, op):
            for k, val in (("logo_x", x), ("logo_y", y), ("logo_size", size), ("opacity", op), ("pos", "Гараар")):
                self.cfg[k] = val
            save_settings(self.cfg)
            self.lg_size.set(size); self.lg_op.set(op); self.lg_pos.set("Гараар")
            self.write(f"✓ Логоны байрлал хадгалагдлаа (хэмжээ {size * 100:.0f}%). Трейлер, кинонд энэ байрлалаар орно.\n")
        custom = self.cfg.get("pos") == "Гараар"
        self._placer = LogoPlacer(self, v, logo, self.lg_size.get(), self.lg_op.get(),
                                  self.cfg.get("logo_x") if custom else None,
                                  self.cfg.get("logo_y") if custom else None, on_save=saved)

    def pick_logo(self):
        p = filedialog.askopenfilename(title="Лого сонгох", filetypes=[
            ("Зураг", "*.png *.jpg *.jpeg *.webp"), ("Бүх файл", "*.*")])
        if p:
            self.logo_var.set(p)

    def _dubbed(self, video):
        v = Path(video)
        for c in (v.with_name(v.stem + "_MN.mp4"), v.with_name(v.stem + "_MN_gemini.mp4"),
                  v.with_name(v.stem + "_MN_test.mp4"), v.with_name(v.stem + "_MN_gemini_test.mp4")):
            if c.exists():
                return str(c)
        return None

    def _common(self):
        pos = {"Баруун дээд": "tr", "Зүүн дээд": "tl", "Баруун доод": "br", "Зүүн доод": "bl",
               "Гараар": "xy"}[self.lg_pos.get()]
        xy = (["--lx", str(self.cfg.get("logo_x", 0.85)), "--ly", str(self.cfg.get("logo_y", 0.05))]
              if pos == "xy" else [])
        a = xy + ["--pos", pos, "--logo-size", f"{self.lg_size.get():.3f}", "--opacity", f"{self.lg_op.get():.2f}",
             "--title", self.p_title.get().strip(), "--subtitle", self.p_sub.get().strip(),
             "--price", self.p_price.get().strip(), "--contact", self.p_contact.get().strip(),
             "--brand", self.brand.get().strip() or "CineGo"]
        return a

    def start(self):
        if self.tabs.get() == "Хоолой":
            self.preview_voice()
            return
        if self.tabs.get() == "Огтлох":
            self.open_cutter()
            return
        if self.tabs.get() == "Татах":
            url = self.dl_url.get().strip()
            if not url.startswith(("http://", "https://")):
                messagebox.showwarning("Татах", "YouTube эсвэл Telegram холбоосыг (https://...) буулгана уу.")
                return
            cmd = engine_cmd("tools") + ["download", "--url", url, "--out-dir", self.dl_dir.get().strip(),
                                         "--quality", self.dl_q.get().rstrip("p")]
            if self.dl_subs.get():
                cmd.append("--subs")
            if self.dl_auto.get():
                cmd.append("--auto-subs")
            if self.dl_pref.get().startswith("Хятад"):
                cmd.append("--prefer-zh")
            self._launch(cmd)
            return
        video = self.video_var.get().strip()
        if not video or not Path(video).exists():
            messagebox.showwarning("Кино", "Кино файлаа сонгоно уу.")
            return
        for w in ("_player", "_editor"):
            obj = getattr(self, w, None)
            if obj:
                try:
                    if obj.winfo_exists():
                        obj.close() if w == "_player" else obj.close(ask=False)
                except Exception:
                    pass
        tab = self.tabs.get()
        logo = self.logo_var.get().strip()
        if tab != "Дубляж":
            if tab == "Трейлер":
                src = video
                if self.tr_audio.get() == "Монгол дубляж":
                    src = self._dubbed(video) or video
                    if src == video:
                        self.write("Дубляжтай хувилбар олдсонгүй — эх дуугаар нь хийнэ.\n")
                cmd = engine_cmd("tools") + ["trailer", "--video", src,
                       "--length", str({"30 сек": 30, "60 сек": 60, "90 сек": 90, "2 мин": 120}[self.tr_len.get()]),
                       "--aspect", {"Хэвтээ 16:9": "16:9", "Босоо 9:16 (Reels)": "9:16",
                                    "Дөрвөлжин 1:1": "1:1"}[self.tr_aspect.get()]] + self._common()
                if self.tr_end.get():
                    cmd.append("--endcard")
                if self.tr_logo.get() and logo:
                    cmd += ["--logo", logo]
            elif tab == "Постер":
                if not self.p_title.get().strip():
                    messagebox.showwarning("Постер", "Киноны нэрийг бичнэ үү.")
                    return
                kind = "aiposter" if self.p_method.get().startswith("✨") else "poster"
                if kind == "aiposter" and not read_key("gemini"):
                    messagebox.showwarning("Постер", "Gemini API түлхүүр алга.\nДубляж цэс → Орчуулагч: Gemini → "
                                           "түлхүүрээ оруулаад «Хадгалах».")
                    return
                cmd = engine_cmd("tools") + [kind, "--video", video,
                       "--size", {"FB пост 4:5": "4:5", "Story 9:16": "9:16", "1:1": "1:1",
                                  "16:9": "16:9"}[self.p_size.get()]] + self._common()
                if logo:
                    cmd += ["--logo", logo]
                if kind == "aiposter":
                    cmd += ["--prompt", self.p_prompt.get().strip(),
                            "--text-mode", "ai" if self.p_textmode.get().startswith("Gemini") else "overlay"]
            else:
                if not logo or not Path(logo).exists():
                    messagebox.showwarning("Лого", "Лого зургаа сонгоно уу.")
                    return
                src = self._dubbed(video) or video
                if not messagebox.askyesno("Лого", f"{Path(src).name} кинонд лого нэмэх үү?\n"
                                           "Бүтэн кинонд 30 мин – 2 цаг болж магадгүй."):
                    return
                cmd = engine_cmd("tools") + ["logo", "--video", src, "--logo", logo] + self._common()
            self._launch(cmd)
            return
        eng = self.engine()
        if self.key_var.get().strip() and self.key_var.get().strip() != read_key(eng):
            self.save_key()
        if not read_key(eng):
            messagebox.showwarning("API түлхүүр", f"{self.engine_seg.get()} API түлхүүрээ оруулаад «Хадгалах» дарна уу.")
            return
        cmd = engine_cmd("dub") + [video]
        if self.srt_var.get().strip():
            cmd += ["--srt", self.srt_var.get().strip()]
        if self.len_seg.get().startswith("Туршилт"):
            cmd += ["--start", "600", "--duration", "600"]
        cmd += ["--mode", "duck" if self.mode_seg.get().startswith("Намсгах") else "separate"]
        cmd += ["--lang", {"Англи": "en", "Хятад": "zh"}.get(self.lang_seg.get(), "auto")]
        cmd += ["--whisper", "small" if self.whisper_seg.get().startswith("Хурдан") else "medium"]
        if not self.pros_var.get():
            cmd.append("--no-prosody")
        cmd += ["--engine", eng, "--bg-volume", str(int(self.bg_vol.get())),
                "--voice-volume", str(int(self.vo_vol.get()))]
        if self.review_var.get():
            cmd += ["--review"]
        self._launch(cmd)

    def _launch(self, cmd):
        self.output = None
        self.play_btn.configure(state="disabled")
        self.start_btn.configure(state="disabled", text="Ажиллаж байна...")
        self.tabs.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        self.bar.set(0.02)
        self.step_lbl.configure(text="Эхэлж байна...", text_color="#FFFFFF")
        self.pct_lbl.configure(text="")
        self.log.configure(state="normal"); self.log.delete("1.0", "end"); self.log.configure(state="disabled")

        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
        kw = {}
        if WIN:
            kw["creationflags"] = 0x08000000  # CREATE_NO_WINDOW
        self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     cwd=str(HERE), env=env, **kw)
        threading.Thread(target=self.reader, args=(self.proc,), daemon=True).start()

    def reader(self, proc):
        buf = b""
        while True:
            ch = proc.stdout.read(1)
            if not ch:
                break
            buf += ch
            if ch in (b"\n", b"\r"):
                self.q.put(("line", buf.decode("utf-8", "ignore")))
                buf = b""
        if buf:
            self.q.put(("line", buf.decode("utf-8", "ignore")))
        self.q.put(("exit", proc.wait()))

    def pump(self):
        try:
            while True:
                kind, val = self.q.get_nowait()
                if kind == "line":
                    self.handle_line(val)
                elif kind == "call":
                    fn, a, box, ev = val
                    try:
                        box["r"] = fn(*a)
                    except Exception as e:
                        box["e"] = str(e)
                    ev.set()
                else:
                    self.finished(val)
        except queue.Empty:
            pass
        self.after(100, self.pump)

    def handle_line(self, line):
        clean = line.rstrip("\r\n")
        if "\r" in line and "%" in line and "|" in line:   # татаж буй явцын мөр
            self.pct_lbl.configure(text=clean.strip()[:60])
            return
        if clean.strip():
            self.write(clean + "\n")
        m = re.match(r"\s*•\s*(\d+)/(\d+)\s+(.*)", clean)
        if m:
            n, k = int(m.group(1)), int(m.group(2))
            self.bar.set((n - 1) / k + 0.02)
            self.step_lbl.configure(text=f"{n}/{k}  {m.group(3).rstrip('.')}")
            self.pct_lbl.configure(text="")
        m = re.match(r"\s+(\d+)/(\d+)\s*$", clean)
        if m:
            if m.group(2) == "100":
                self.pct_lbl.configure(text=f"{m.group(1)}%")
                return
            self.pct_lbl.configure(text=f"{m.group(1)} / {m.group(2)}")
        if "Demucs" in clean:
            self.step_lbl.configure(text="Эх яриаг хөгжмөөс салгаж байна (удаан)")
        m = re.search(r"Бэлэн:\s*(.+\.(?:mp4|png|srt))", clean)
        if m:
            self.output = m.group(1).strip()

    def finished(self, code):
        self.proc = None
        self.after(300, self.refresh_movie)
        self.start_btn.configure(state="normal")
        self.tabs.configure(state="normal")
        self.on_tab()
        self.stop_btn.configure(state="disabled")
        if code == 0 and self.output and self.tabs.get() == "Татах" and self.output.lower().endswith(".mp4"):
            out = Path(self.output)
            self.video_var.set(str(out))
            if out.with_suffix(".srt").exists():
                self.srt_var.set(str(out.with_suffix(".srt")))
            self.write("\n→ Кино сонгогдлоо. «Дубляж» цэс рүү ороод «Дубляж хийх» дарна уу.\n")
        if code == 0 and self.output and self.output.lower().endswith(".srt"):
            self.srt_var.set(self.output)
            self.write("\n→ Хадмал бэлэн боллоо. «Дубляж хийх» дарахад үүнийг ашиглана.\n"
                       "   Шалгах бол файлыг Notepad-оор нээж болно.\n")
        if code == 0 and self.output:
            self.bar.set(1)
            self.step_lbl.configure(text="✓ Дууслаа!", text_color=GOOD)
            if "_MN" in Path(self.output).name:
                self.write("\nОрчуулгыг засах бол «✎ Орчуулга засах» товчийг дарна уу.\n")
            self.pct_lbl.configure(text=Path(self.output).name)
            self.play_btn.configure(state="normal")
        elif code == 0:
            self.bar.set(3 / 7)
            self.step_lbl.configure(text="Орчуулга бэлэн — шалгаад дахин «Эхлүүлэх» дарна уу",
                                    text_color="#E8B04A")
        else:
            self.step_lbl.configure(text="✕ Алдаа гарлаа — доорх бичвэрийг харна уу", text_color=BAD)

    def stop(self):
        if self.proc:
            if WIN:
                subprocess.call(["taskkill", "/F", "/T", "/PID", str(self.proc.pid)],
                                creationflags=0x08000000)
            else:
                self.proc.terminate()
            self.write("\nЗогсоолоо. Дахин «Эхлүүлэх» дарвал зогссон газраасаа үргэлжилнэ.\n")

    # ---------- 📱 утаснаас удирдах
    def remote_start(self, show=True):
        import secrets
        from remote import Remote
        tok = self.cfg.get("remote_token") or secrets.token_urlsafe(12)
        if self.remote is None:
            try:
                self.remote = Remote(self, tok)
                self.remote.start()
            except Exception as e:
                self.remote = None
                if show:
                    messagebox.showerror("Утаснаас удирдах", f"Асааж чадсангүй:\n{e}")
                return
            self.cfg["remote_token"] = tok
            self._remember("remote_on", True)
            self.phone_btn.configure(text="📱  Утас: асаалттай", text_color=GOOD)
            self.write(f"📱 Утаснаас удирдах асаалттай: {self.remote.url()}\n")
            from remote import keep_awake
            keep_awake(True)
            self.tunnel = None
            self.tunnel_url = None
            if self.cfg.get("tunnel_on"):
                self.tunnel_start()
            self._remote_sync()
        if show:
            self.open_phone()

    FW_RULE = "CineGoStudi"

    def _fw_ok(self):
        try:
            r = subprocess.run(["netsh", "advfirewall", "firewall", "show", "rule", f"name={self.FW_RULE}"],
                               capture_output=True, creationflags=0x08000000)
            return r.returncode == 0
        except Exception:
            return True

    def _fw_ensure(self):
        """Windows Firewall-д 8765–8775 портыг нээх (нэг удаа, админ зөвшөөрөл асууна)."""
        if not WIN or self._fw_ok():
            return
        if not messagebox.askyesno(
                "Windows хамгаалалт",
                "Утас компьютерт холбогдохын тулд Windows Firewall-д зөвшөөрөл нэмэх шаардлагатай.\n\n"
                "«Тийм» дармагц Windows «Do you want to allow this app to make changes?» гэж асууна — "
                "«Yes / Тийм» дарна уу.\n\nНэмэх үү?"):
            return
        args = (f"advfirewall firewall add rule name={self.FW_RULE} dir=in action=allow "
                f"protocol=TCP localport=8765-8775 profile=any")
        try:
            subprocess.run(["powershell", "-NoProfile", "-Command",
                            f"Start-Process -FilePath netsh -ArgumentList '{args}' -Verb RunAs -WindowStyle Hidden -Wait"],
                           capture_output=True, creationflags=0x08000000, timeout=120)
        except Exception:
            pass
        if self._fw_ok():
            self.write("✓ Windows Firewall: утасны холболтыг зөвшөөрлөө\n")
        else:
            messagebox.showwarning("Windows хамгаалалт",
                                   "Зөвшөөрөл нэмэгдсэнгүй. Утсаар нээгдэхгүй бол Windows Firewall-ийн "
                                   "«Allow an app» хэсгээс Python-ийг Private, Public хоёуланд нь зөвшөөрнө үү.")

    def tunnel_start(self):
        from remote import Tunnel
        if getattr(self, "tunnel", None) is None:
            self.tunnel = Tunnel(self.remote.port, HERE, lambda t: self.q.put(("line", t.rstrip())),
                                 lambda u: self.q.put(("call", (self._tunnel_url, (u,), {}, threading.Event()))))
        self.tunnel.start()
        self._remember("tunnel_on", True)

    def _tunnel_url(self, u):
        new = u != self.tunnel_url
        self.tunnel_url = u
        if u and new:
            self.write(f"🌍 Гадуур нээх хаяг: {u}/?t={self.remote.token}\n")
        if getattr(self, "_phone_refresh", None):
            self._phone_refresh()

    def tunnel_stop(self):
        if getattr(self, "tunnel", None):
            self.tunnel.stop()
        self.tunnel_url = None
        self._remember("tunnel_on", False)

    def remote_off(self):
        if getattr(self, "tunnel", None):
            self.tunnel.stop()
            self.tunnel = None
        from remote import keep_awake
        keep_awake(False)
        if self.remote:
            self.remote.stop()
            self.remote = None
        self._remember("remote_on", False)
        self.phone_btn.configure(text="📱  Утаснаас удирдах", text_color=TEXT_DIM)

    def open_phone(self):
        if self.remote is None:
            if not messagebox.askyesno(
                    "Утаснаас удирдах",
                    "Утаснаасаа кино татах, дубляж хийх, явц харах, үр дүн үзэх, орчуулга засах боломжтой болно.\n\n"
                    "• Утас, компьютер хоёр НЭГ Wi-Fi-д холбогдсон байх ёстой\n"
                    "• Ажил компьютер дээр хийгдэнэ — компьютер асаалттай, программ нээлттэй байна\n"
                    "• Windows «Allow access / Зөвшөөрөх» гэж асуувал «Private networks»-ийг сонгоод зөвшөөрнө\n\n"
                    "Асаах уу?"):
                return
            self.remote_start(show=False)
            if self.remote is None:
                return
        self._fw_ensure()
        from inapp import InAppWindow
        from remote import qr_image, all_ips
        if qr_image("x") is None and not FROZEN:
            subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "qrcode"],
                           capture_output=True, **({"creationflags": 0x08000000} if WIN else {}))
            import importlib; importlib.invalidate_caches()
        ips = all_ips()
        w = InAppWindow(self)
        w.title("Утаснаас удирдах")
        mode = ctk.CTkSegmentedButton(w, values=["🏠  Гэрийн Wi-Fi", "🌍  Гадуур (интернетээр)"], font=font(13, "bold"),
                                      height=38, selected_color=ACCENT, selected_hover_color=ACCENT_HOVER,
                                      unselected_color=CARD2, fg_color=CARD2)
        mode.pack(pady=(18, 0))
        mode.set("🌍  Гадуур (интернетээр)" if self.cfg.get("phone_mode") == "out" else "🏠  Гэрийн Wi-Fi")
        holder = ctk.CTkFrame(w, fg_color="transparent")
        holder.pack(expand=True, fill="both")
        state = {"img": None}

        def qr(parent, url):
            img = qr_image(url)
            if img is not None:
                state["img"] = ctk.CTkImage(img, size=(270, 270))
                ctk.CTkLabel(parent, image=state["img"], text="").pack(pady=(14, 10))
            ctk.CTkLabel(parent, text="Утасныхаа камераар QR кодыг уншуулна уу", font=font(18, "bold")).pack()
            ctk.CTkLabel(parent, text="эсвэл утасныхаа хөтөч дээр энэ хаягийг бичнэ:", font=font(12),
                         text_color=TEXT_DIM).pack(pady=(6, 2))
            e = ctk.CTkEntry(parent, width=560, height=36, font=font(13), justify="center")
            e.insert(0, url); e.configure(state="readonly"); e.pack()
            ctk.CTkLabel(parent, text="Нээгдсэний дараа: Android — ⋮ цэс → «Нүүр дэлгэцэд нэмэх»;  "
                                      "iPhone — Хуваалцах → «Add to Home Screen».",
                         font=font(12), text_color=TEXT_DIM).pack(pady=(10, 4))

        def render(*_):
            for c in holder.winfo_children():
                c.destroy()
            body = ctk.CTkFrame(holder, fg_color="transparent")
            body.pack(expand=True)
            out = mode.get().startswith("🌍")
            self._remember("phone_mode", "out" if out else "home")
            if not out:
                qr(body, self.remote.url(ips[0]))
                if len(ips) > 1:
                    ctk.CTkLabel(body, text="Нээгдэхгүй бол эдгээр хаягийг туршина уу:  " +
                                 "   ".join(f"http://{ip}:{self.remote.port}" for ip in ips[1:]) +
                                 "  (араас нь «/?t=...» хэсгийг нэмнэ)",
                                 font=font(12), text_color=TEXT_DIM).pack(pady=(0, 6))
                diag = ctk.CTkLabel(body, text="⏳ Шалгаж байна...", font=font(12), text_color=TEXT_DIM,
                                    justify="center")
                diag.pack(pady=(4, 8))

                def selftest():
                    import urllib.request
                    try:
                        urllib.request.urlopen(f"http://{ips[0]}:{self.remote.port}/manifest.json", timeout=4).read()
                        ok = True
                    except Exception:
                        ok = False
                    fw = self._fw_ok() if WIN else True
                    msg = ("✅ Сервер ажиллаж байна" if ok else "❌ Сервер хариу өгсөнгүй — программаа дахин нээнэ үү") + \
                          ("   ·   ✅ Windows Firewall зөвшөөрсөн" if fw else "   ·   ⚠ Windows Firewall хаалттай байж магадгүй")
                    msg += ("\nУтас, компьютер НЭГ Wi-Fi-д байх ёстой (Guest Wi-Fi биш), утасны VPN унтраалттай байна.\n"
                            "Chrome «Аюулгүй биш» гэвэл «Дэлгэрэнгүй → Continue to site» дарна.")
                    self.after(0, lambda: diag.winfo_exists() and diag.configure(
                        text=msg, text_color=GOOD if ok and fw else "#E8B04A"))
                threading.Thread(target=selftest, daemon=True).start()
            else:
                t = getattr(self, "tunnel", None)
                if self.tunnel_url:
                    qr(body, f"{self.tunnel_url}/?t={self.remote.token}")
                    ck = t.check if t else ""
                    ctk.CTkLabel(body, text=ck, font=font(13, "bold"),
                                 text_color=GOOD if ck.startswith("✅") else "#E8B04A", justify="center",
                                 wraplength=700).pack(pady=(4, 0))
                    ctk.CTkLabel(body, text="Утсан дээр «This site can't be reached» гарвал 30 секунд хүлээгээд дахин ачаална "
                                            "(шинэ хаяг интернетэд тархахад хугацаа ордог).",
                                 font=font(12), text_color=TEXT_DIM).pack(pady=(2, 0))
                    ctk.CTkLabel(body, text="✅ Интернетээр нээлттэй — гадуур мобайл датагаар ч ажиллана.\n"
                                            "⚠ Энэ хаяг программ (эсвэл компьютер) дахин асах бүрт ӨӨРЧЛӨГДӨНӨ — "
                                            "гарахаасаа өмнө шинэ QR-ыг уншуулаарай.\n"
                                            "Компьютер асаалттай, программ нээлттэй байх ёстой (программ компьютерийг унтуулахгүй).",
                                 font=font(12), text_color=GOOD, justify="center").pack(pady=(6, 8))
                    r2 = ctk.CTkFrame(body, fg_color="transparent"); r2.pack()
                    ctk.CTkButton(r2, text="🔁 Дахин үүсгэх", width=170, height=34, fg_color=CARD2,
                                  hover_color="#323745", font=font(12),
                                  command=lambda: (t.restart(), setattr(self, "tunnel_url", None), render())
                                  ).pack(side="left", padx=6)
                    ctk.CTkButton(r2, text="⏹ Гадуурх холболтыг унтраах", width=240, height=34, fg_color=CARD2,
                                  hover_color="#323745", font=font(12),
                                  command=lambda: (self.tunnel_stop(), render())).pack(side="left", padx=6)
                elif t and t.want:
                    ctk.CTkLabel(body, text="🌍", font=font(60)).pack(pady=(40, 6))
                    st = ctk.CTkLabel(body, text=t.status or "⏳ Эхэлж байна...", font=font(15, "bold"))
                    st.pack()
                    ctk.CTkLabel(body, text="Хэдэн секунд (анх удаа 1–2 минут) болно...", font=font(12),
                                 text_color=TEXT_DIM).pack(pady=6)

                    def tick():
                        if st.winfo_exists() and not self.tunnel_url and t.want:
                            st.configure(text=(t.status or "⏳ Эхэлж байна...") +
                                         (f"\n{t.lasterr}" if getattr(t, "lasterr", "") else ""))
                            self.after(700, tick)
                        elif st.winfo_exists() and not t.want:
                            render()
                    tick()
                else:
                    if t and t.status.startswith("❌"):
                        ctk.CTkLabel(body, text=t.status, font=font(12), text_color=BAD,
                                     wraplength=600).pack(pady=(30, 0))
                    ctk.CTkLabel(body, text="🌍", font=font(60)).pack(pady=(30, 6))
                    ctk.CTkLabel(body, text="Гадуур явж байхдаа гэрийн компьютерээ удирдах", font=font(18, "bold")).pack()
                    ctk.CTkLabel(body, text="Cloudflare-ийн үнэгүй, нууцлагдсан (https) холбоосоор утаснаас интернетээр "
                                            "холбогдоно.\nУтсан дээр юу ч суулгахгүй. Хаяг нь нууц түлхүүртэй тул "
                                            "өөр хүн нэвтэрч чадахгүй.\n\n"
                                            "• Гарахаасаа өмнө: компьютер асаалттай, программ нээлттэй үлдээнэ\n"
                                            "• Зөөврийн компьютер бол цэнэглэгчид залгаж, тагийг нь бүү хаа\n"
                                            "• Утсаар кино үзвэл мобайл дата их зарцуулна",
                                 font=font(13), text_color=TEXT_DIM, justify="left").pack(pady=12)
                    ctk.CTkButton(body, text="🌍  Гадуур холболтыг асаах", width=280, height=44, fg_color=ACCENT,
                                  hover_color=ACCENT_HOVER, font=font(14, "bold"),
                                  command=lambda: (self.tunnel_start(), render())).pack(pady=8)
            row = ctk.CTkFrame(body, fg_color="transparent"); row.pack(pady=10)

            def new_link():
                import secrets
                self.remote.token = secrets.token_urlsafe(12)
                self._remember("remote_token", self.remote.token)
                render()

            def turn_off():
                self._phone_refresh = None
                self.remote_off(); w.destroy()
            ctk.CTkButton(row, text="🔄 Шинэ түлхүүр", width=150, height=34, fg_color=CARD2, hover_color="#323745",
                          font=font(12), command=new_link).pack(side="left", padx=6)
            ctk.CTkButton(row, text="⏻ Бүгдийг унтраах", width=160, height=34, fg_color="#3a2024",
                          hover_color="#4a262b", text_color="#ff8a8d", font=font(12),
                          command=turn_off).pack(side="left", padx=6)
        mode.configure(command=render)
        self._phone_refresh = lambda: w.winfo_exists() and render()
        render()

    def _remote_sync(self):
        if not self.remote:
            return
        try:
            v = self.video_var.get().strip()
            chips = []
            if v and Path(v).exists() and self._dubbed(v):
                chips.append("✓ Дубляжтай")
            tc = self.step_lbl.cget("text_color")
            tc = tc[-1] if isinstance(tc, (list, tuple)) else tc
            st = {"running": bool(self.proc), "step": self.step_lbl.cget("text"),
                  "step_color": {GOOD: "var(--good)", BAD: "var(--bad)"}.get(tc, ""),
                  "pct": self.pct_lbl.cget("text"), "bar": float(self.bar.get()),
                  "video_name": Path(v).name if v else "", "chips": chips}
            self.remote.set_state(st, self.media_files())
        except Exception as e:
            print("remote sync:", e)
        self.after(1500, self._remote_sync)

    def _busy(self):
        return {"ok": False, "error": "Өөр ажил явагдаж байна — дуусахыг хүлээнэ үү"} if self.proc else None

    REMOTE_FORMS = [
        ("Дубляж", "🎙 Монгол дубляж", "▶ Дубляж хийх", [
            ("len_seg", "Хэмжээ"), ("lang_seg", "Киноны хэл"), ("engine_seg", "Орчуулагч"),
            ("whisper_seg", "Хадмалгүй үед ярианаас бичих"), ("mode_seg", "Эх дуу"),
            ("bg_vol", "Арын дууны чанга (%)"), ("vo_vol", "Монгол хоолойн чанга (%)"),
            ("pros_var", "Эх жүжигчний өнгө, сэтгэл хөдлөлийг дуурайх")]),
        ("Татах", "📥 Холбоосоор татах", "⬇ Татах", [
            ("dl_url", "YouTube / Telegram холбоос"), ("dl_q", "Чанар"), ("dl_pref", "Хадмал хоёулаа байвал"),
            ("dl_subs", "Хадмалыг хамт татах"), ("dl_auto", "Хадмал байхгүй бол автомат хадмал")]),
        ("Трейлер", "✂ Трейлер", "▶ Трейлер гаргах", [
            ("tr_len", "Урт"), ("tr_aspect", "Хэлбэр"), ("tr_audio", "Дуу"),
            ("tr_logo", "Лого нэмэх"), ("tr_end", "Төгсгөлд нэр, үнэ бүхий зураг")]),
        ("Постер", "🖼 Постер", "▶ Постер гаргах", [
            ("p_title", "Киноны нэр (монголоор)"), ("p_sub", "Төрөл, он"), ("p_price", "Үнэ"),
            ("p_contact", "Холбоо барих"), ("p_size", "Хэмжээ"), ("p_method", "Арга"),
            ("p_prompt", "Gemini-д хүсэлт (заавал биш)"), ("p_textmode", "Бичвэр")]),
        ("Лого", "◎ Кинонд лого нэмэх", "▶ Кинонд лого нэмэх", [
            ("lg_pos", "Байрлал"), ("lg_size", "Хэмжээ"), ("lg_op", "Тунгалаг байдал"),
            ("brand", "Лого байхгүй үед бичих нэр")]),
    ]
    _BOOL_CFG = {"pros_var": "prosody"}

    def _field(self, k, label):
        w = getattr(self, k)
        if isinstance(w, ctk.CTkSegmentedButton):
            return {"k": k, "label": label, "type": "seg", "values": list(w.cget("values")), "value": w.get()}
        if isinstance(w, ctk.CTkSlider):
            lo, hi = float(w.cget("from_")), float(w.cget("to"))
            return {"k": k, "label": label, "type": "slider", "min": lo, "max": hi,
                    "step": (hi - lo) / (w.cget("number_of_steps") or 100), "value": float(w.get())}
        if isinstance(w, (ctk.BooleanVar, tk.BooleanVar)):
            return {"k": k, "label": label, "type": "bool", "value": bool(w.get())}
        return {"k": k, "label": label, "type": "text", "value": w.get()}

    def remote_forms(self):
        out = []
        for page, title, btn, fields in self.REMOTE_FORMS:
            out.append({"page": page, "title": title, "button": btn,
                        "fields": [self._field(k, lb) for k, lb in fields]})
        logo = self.logo_var.get().strip()
        return {"ok": True, "pages": out, "logo": Path(logo).name if logo else "",
                "video": Path(self.video_var.get()).name if self.video_var.get().strip() else "",
                "dubbed": bool(self.video_var.get().strip() and Path(self.video_var.get()).exists()
                               and self._dubbed(self.video_var.get().strip()))}

    def remote_set(self, d):
        k, v = d.get("k"), d.get("v")
        allowed = {f for _, _, _, fs in self.REMOTE_FORMS for f, _ in fs}
        if k not in allowed:
            return {"ok": False, "error": "Тохиргоо олдсонгүй"}
        w = getattr(self, k)
        try:
            if isinstance(w, ctk.CTkSegmentedButton):
                if v not in w.cget("values"):
                    return {"ok": False, "error": "Буруу утга"}
                w.set(v)
                if getattr(w, "_command", None):
                    w._command(v)
            elif isinstance(w, ctk.CTkSlider):
                w.set(float(v))
                if getattr(w, "_command", None):
                    w._command(float(v))
            elif isinstance(w, (ctk.BooleanVar, tk.BooleanVar)):
                w.set(bool(v))
                if k in self._BOOL_CFG:
                    self._remember(self._BOOL_CFG[k], bool(v))
            else:
                w.set(str(v)[:2000])
        except Exception as e:
            return {"ok": False, "error": str(e)}
        return {"ok": True, "msg": "✓"}

    def _auto_dialogs(self, fn):
        """Утаснаас эхлүүлэхэд компьютер дээр асуулт гаргахгүй: «Тийм» гэж үзэж, анхааруулгыг утас руу буцаана."""
        g = globals()
        real = g["messagebox"]
        msgs = []

        class Auto:
            def __getattr__(_, n):
                if n.startswith("ask"):
                    return lambda *a, **kw: True
                return lambda title=None, message=None, *a, **kw: msgs.append(message or title)
        g["messagebox"] = Auto()
        try:
            fn()
        finally:
            g["messagebox"] = real
        return msgs

    def remote_run(self, d):
        page = d.get("page")
        if page not in {p for p, *_ in self.REMOTE_FORMS}:
            return {"ok": False, "error": "Хэсэг олдсонгүй"}
        b = self._busy()
        if b:
            return b
        if page != "Татах":
            nv = self._need_video()
            if nv:
                return nv
        self.tabs.set(page); self.on_tab()
        msgs = self._auto_dialogs(self.start)
        if not self.proc:
            return {"ok": False, "error": (msgs[0] if msgs else "Эхэлсэнгүй").replace("\n", " ")}
        return {"ok": True, "msg": "▶ Эхэллээ — Нүүр хэсэгт явц харагдана"}

    def remote_cut(self, d):
        b = self._busy() or self._need_video()
        if b:
            return b

        def sec(t):
            t = t.strip().replace(",", ".")
            parts = [float(x) for x in t.split(":")]
            v = 0.0
            for x in parts:
                v = v * 60 + x
            return v
        try:
            segs = []
            for part in str(d.get("segments", "")).replace(";", "\n").replace(",", "\n").splitlines():
                if part.strip():
                    a, b2 = part.split("-")
                    s0, s1 = sec(a), sec(b2)
                    if s1 <= s0:
                        raise ValueError(part)
                    segs.append(f"{s0:g}-{s1:g}")
            if not segs:
                raise ValueError("хоосон")
        except Exception:
            return {"ok": False, "error": "Хугацааг «1:20-3:45» хэлбэрээр, мөр бүрт нэг хэсэг бичнэ үү"}
        v = self.video_var.get().strip()
        src = (self._dubbed(v) or v) if d.get("source") == "dub" else v
        cmd = engine_cmd("tools") + ["cut", "--video", src, "--segments", ",".join(segs),
                                     "--mode", "remove" if d.get("mode") == "remove" else "keep"]
        self.write(f"📱 Утаснаас огтлох: {Path(src).name}  {', '.join(segs)}\n")
        self._launch(cmd)
        return {"ok": True, "msg": "✂ Огтолж эхэллээ"}

    def remote_set_voice(self, d):
        import json
        if self._need_video():
            return self._need_video()
        w, _, _ = self._remote_tr()
        from editor import VOICE_NAMES
        name, code = str(d.get("name", "")), str(d.get("code", ""))
        if code not in VOICE_NAMES:
            return {"ok": False, "error": "Хоолой олдсонгүй"}
        p = w / "characters.json"
        try:
            ch = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
        except Exception:
            ch = {}
        c = ch.setdefault(name, {"gender": "f" if code.startswith("F") else "m", "age": "adult", "lines": 0})
        c["voice"] = code
        c["manual"] = True
        tmp = Path(str(p) + ".tmp")
        tmp.write_text(json.dumps(ch, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, p)
        return {"ok": True, "msg": f"✓ {name} → {VOICE_NAMES[code]}"}

    def remote_movies(self):
        from remote import VIDEO_EXT
        import time as _t
        dirs = {Path(self.dl_dir.get().strip())} if self.dl_dir.get().strip() else set()
        v = self.video_var.get().strip()
        if v:
            dirs.add(Path(v).parent)
        items = []
        for d in dirs:
            if not d.is_dir():
                continue
            for f in d.iterdir():
                n = f.name
                if f.suffix.lower() in VIDEO_EXT and f.is_file() and not any(
                        k in n for k in ("_MN", "_trailer", "_logo", ".part")):
                    st = f.stat()
                    items.append({"path": str(f), "name": n, "m": st.st_mtime, "dub": bool(self._dubbed(f)),
                                  "info": f"{st.st_size / 1e9:.1f} GB" if st.st_size > 1e9 else f"{st.st_size / 1e6:.0f} MB",
                                  "sel": str(f) == v})
        items.sort(key=lambda x: -x["m"])
        for x in items:
            x["info"] += " · " + _t.strftime("%m/%d", _t.localtime(x.pop("m"))) + (" · 🎙 дубляжтай" if x["dub"] else "")
        self._remote_movies = {x["path"] for x in items[:60]}
        return {"ok": True, "items": items[:60]}

    def remote_select(self, d):
        p = d.get("path", "")
        if p not in getattr(self, "_remote_movies", set()) or not Path(p).exists():
            return {"ok": False, "error": "Файл олдсонгүй"}
        self._set_video(p)
        return {"ok": True, "msg": "✓ " + Path(p).name}

    def remote_download(self, d):
        b = self._busy()
        if b:
            return b
        url = str(d.get("url", "")).strip()
        if not url.startswith(("http://", "https://")):
            return {"ok": False, "error": "Холбоос буруу"}
        self.dl_url.set(url)
        if d.get("quality") in ("1080p", "720p", "480p"):
            self.dl_q.set(d["quality"])
        self.tabs.set("Татах"); self.on_tab()
        self.start()
        return {"ok": True, "msg": "⬇ Татаж эхэллээ"}

    def _need_video(self):
        v = self.video_var.get().strip()
        if not v or not Path(v).exists():
            return {"ok": False, "error": "Эхлээд «Кино» цэснээс кино сонгоно уу"}

    def remote_dub(self, d):
        b = self._busy() or self._need_video()
        if b:
            return b
        if not read_key(self.engine()):
            return {"ok": False, "error": "Компьютер дээр API түлхүүр оруулаагүй байна"}
        self.len_seg.set("Бүтэн кино" if d.get("full") else "Туршилт (10 мин)")
        if d.get("lang") in ("Автомат", "Англи", "Хятад"):
            self.lang_seg.set(d["lang"])
        self.tabs.set("Дубляж"); self.on_tab()
        self.start()
        return {"ok": True, "msg": "▶ Дубляж эхэллээ"}

    def remote_trailer(self, d):
        b = self._busy() or self._need_video()
        if b:
            return b
        if d.get("length") in ("30 сек", "60 сек", "90 сек", "2 мин"):
            self.tr_len.set(d["length"])
        a = {"Хэвтээ 16:9": "Хэвтээ 16:9", "Босоо 9:16": "Босоо 9:16 (Reels)", "1:1": "Дөрвөлжин 1:1"}.get(d.get("aspect"))
        if a:
            self.tr_aspect.set(a)
        self.tabs.set("Трейлер"); self.on_tab()
        self.start()
        return {"ok": True, "msg": "✂ Трейлер хийж эхэллээ"}

    def remote_poster(self, d):
        b = self._busy() or self._need_video()
        if b:
            return b
        t = str(d.get("title", "")).strip()
        if not t:
            return {"ok": False, "error": "Киноны нэрийг бичнэ үү"}
        self.p_title.set(t)
        self.p_method.set("Киноны кадраар (үнэгүй)")
        self.tabs.set("Постер"); self.on_tab()
        self.start()
        return {"ok": True, "msg": "🖼 Постер хийж эхэллээ"}

    def remote_stop(self, d=None):
        if not self.proc:
            return {"ok": False, "error": "Явагдаж буй ажил алга"}
        self.stop()
        return {"ok": True, "msg": "■ Зогсоолоо"}

    def _remote_tr(self):
        import json
        w = self._workdir()
        eng = self.engine()
        if not w:
            return None, None, None
        return w, w / ("translated.json" if eng == "claude" else f"translated_{eng}.json"), eng

    def remote_lines(self):
        import json
        if self._need_video():
            return self._need_video()
        w, trp, eng = self._remote_tr()
        try:
            segs = json.loads((w / "segments.json").read_text(encoding="utf-8"))
            tr = json.loads(trp.read_text(encoding="utf-8"))
        except Exception:
            return {"ok": False, "error": "Энэ кинонд орчуулга хараахан хийгдээгүй байна "
                                          "(эсвэл Хэмжээ: туршилт/бүтэн зөрж байна)"}
        v = Path(self.video_var.get().strip())
        test = self.len_seg.get().startswith("Туршилт")
        tag = "" if eng == "claude" else f"_{eng}"
        files = self.media_files()
        self.remote.set_state(self.remote.state, files)
        want = str(v.with_name(f"{v.stem}_MN{tag}{'_test' if test else ''}.mp4"))
        vid = next((i for i, (_, p) in enumerate(files) if p == want), None)
        if vid is None and not test:
            vid = next((i for i, (_, p) in enumerate(files) if p == str(v)), None)
        key = f"{want}:{Path(want).stat().st_mtime if Path(want).exists() else 0}"

        def ts(t):
            return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{int(t % 60):02d}" if t >= 3600 else \
                f"{int(t // 60)}:{int(t % 60):02d}"
        lines = []
        for sg in segs:
            k = str(sg.get("i"))
            t = tr.get(k, {})
            lines.append({"i": k, "start": sg["start"], "end": sg["end"], "ts": ts(sg["start"]),
                          "orig": sg.get("text", ""), "mn": t.get("mn", ""), "speaker": t.get("speaker", ""),
                          "emo": t.get("emotion", "neutral")})
        from editor import VOICE_NAMES, EMO_MN
        try:
            ch = json.loads((w / "characters.json").read_text(encoding="utf-8"))
        except Exception:
            ch = {}
        cnt = {}
        for l in lines:
            cnt[l["speaker"]] = cnt.get(l["speaker"], 0) + 1
        chars = [{"name": n, "voice": (ch.get(n) or {}).get("voice", ""), "lines": c}
                 for n, c in sorted(cnt.items(), key=lambda x: -x[1]) if n]
        return {"ok": True, "lines": lines, "video": vid, "video_key": key, "chars": chars,
                "voices": [[k2, v2] for k2, v2 in VOICE_NAMES.items()], "emos": [[k2, v2] for k2, v2 in EMO_MN.items()]}

    def remote_save_line(self, d):
        import json
        if self._need_video():
            return self._need_video()
        w, trp, _ = self._remote_tr()
        try:
            tr = json.loads(trp.read_text(encoding="utf-8"))
        except Exception:
            return {"ok": False, "error": "Орчуулгын файл олдсонгүй"}
        k = str(d.get("i"))
        t = tr.setdefault(k, {"gender": "m", "age": "adult"})
        if "mn" in d:
            t["mn"] = " ".join(str(d.get("mn", "")).split())
        if d.get("emo"):
            from editor import EMO_MN
            if d["emo"] in EMO_MN:
                t["emotion"] = d["emo"]
        if "speaker" in d:
            t["speaker"] = str(d["speaker"]).strip()[:60]
        tmp = Path(str(trp) + ".tmp")
        tmp.write_text(json.dumps(tr, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, trp)
        return {"ok": True, "msg": "✓ Хадгаллаа"}

    def remote_regen(self, d=None):
        b = self._busy() or self._need_video()
        if b:
            return b
        self.tabs.set("Дубляж"); self.on_tab()
        self.write("📱 Утаснаас: засварласан мөрүүдийн дууг шинэчилж байна...\n")
        self.start()
        return {"ok": True, "msg": "🔊 Дууг шинэчилж эхэллээ"}

    def on_close(self):
        if getattr(self, "_player", None):
            try: self._player.close()
            except Exception: pass
        if self.proc and not messagebox.askyesno("Гарах", "Ажил явагдаж байна. Зогсоогоод гарах уу?"):
            return
        self.stop()
        if getattr(self, "tunnel", None):
            self.tunnel.stop()
        if self.remote:
            self.remote.stop()
        self.destroy()


if __name__ == "__main__":
    App().mainloop()
