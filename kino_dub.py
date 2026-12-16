# -*- coding: utf-8 -*-
"""
Кино дубляж — бүрэн автомат
Англи / хятад кино -> монгол дуутай MP4

Ажиллах дараалал:
  1. Аудио гаргах (ffmpeg)
  2. Текст: хажууд нь .srt байвал түүнийг, байхгүй бол Whisper-ээр сонсож бичнэ
  3. Орчуулга + аль мөрийг хэн хэлснийг тогтоох (Claude API)
  4. Дүр бүрт хоолой оноох (10 хоолой)
  5. Монгол яриа үүсгэх (Edge TTS, үнэгүй)
  6. Эх яриаг хөгжим/чимээнээс салгах (Demucs) — эсвэл эх дууг намсгах
  7. Холиод MP4 болгох

Алхам бүрийн үр дүн "<киноны нэр>_dub" хавтсанд хадгалагдана.
Тасарвал дахин ажиллуулахад зогссон газраасаа үргэлжилнэ.
"""

import argparse
import hashlib
import asyncio
import json
import os
import re
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
import warnings
warnings.filterwarnings("ignore")

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

FROZEN = getattr(sys, "frozen", False)
SCRIPT_DIR = Path(sys.executable).resolve().parent if FROZEN else Path(__file__).resolve().parent

# Windows: ffmpeg зэрэг дэд программууд хар цонх нээхгүй байх
if sys.platform == "win32":
    _popen_init = subprocess.Popen.__init__

    def _quiet_init(self, *a, **k):
        k.setdefault("creationflags", 0x08000000)  # CREATE_NO_WINDOW
        _popen_init(self, *a, **k)

    subprocess.Popen.__init__ = _quiet_init

# ---------------------------------------------------------------- тохиргоо
CLAUDE_MODEL = os.environ.get("KINO_MODEL", "claude-sonnet-5-5")
GEMINI_MODEL = os.environ.get("KINO_GEMINI_MODEL", "gemini-flash-latest")
WHISPER_MODEL = "medium"        # "small" бол хурдан, "medium" бол илүү зөв
BATCH = 40                      # нэг удаад орчуулах мөрийн тоо
TRANSLATE_PARALLEL = 3          # зэрэг илгээх хүсэлтийн тоо (Claude)
TTS_PARALLEL = 6                # зэрэг үүсгэх дууны тоо
VOICE_SR = 24000                # монгол ярианы замын sample rate
MAX_SPEEDUP = 1.7               # багтахгүй бол хамгийн ихдээ хэд дахин хурдлуулах
VOICE_GAIN = 1.0                # монгол ярианы чанга
BG_GAIN = 0.9                   # хөгжим/чимээний чанга

BATAA = "mn-MN-BataaNeural"     # эрэгтэй
YESUI = "mn-MN-YesuiNeural"     # эмэгтэй

# 10 хоолой: (нэр, үндсэн хоолой, pitch, rate, тайлбар)
VOICES = {
    "M1": (BATAA, "+0Hz",  "+0%",  "Эрэгтэй — гол баатар"),
    "M2": (BATAA, "-12Hz", "-4%",  "Эрэгтэй — бүдүүн, тайван"),
    "M3": (BATAA, "+12Hz", "+5%",  "Эрэгтэй — залуу"),
    "M4": (BATAA, "-22Hz", "-10%", "Эрэгтэй — өндөр настан"),
    "M5": (BATAA, "+6Hz",  "-8%",  "Эрэгтэй — удаан, нам"),
    "F1": (YESUI, "+0Hz",  "+0%",  "Эмэгтэй — гол баатар"),
    "F2": (YESUI, "-12Hz", "-4%",  "Эмэгтэй — бүдүүн, төлөв"),
    "F3": (YESUI, "+12Hz", "+5%",  "Эмэгтэй — залуу"),
    "F4": (YESUI, "-20Hz", "-10%", "Эмэгтэй — өндөр настан"),
    "C1": (YESUI, "+30Hz", "+6%",  "Хүүхэд"),
}
ADULT_M = ["M1", "M3", "M2", "M5"]
ADULT_F = ["F1", "F3", "F2"]


def load_custom_voices():
    """voices.json-оос хэрэглэгчийн нэмсэн хоолойг уншина."""
    p = SCRIPT_DIR / "voices.json"
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}
    out = {}
    for code, v in data.items():
        if v.get("engine") == "eleven" and v.get("voice_id"):
            out[code] = ("eleven:" + v["voice_id"], "+0Hz", "+0%", v.get("name", code) + " (ElevenLabs)")
            continue
        base = YESUI if v.get("base") == "YESUI" else BATAA
        out[code] = (base, f"{int(v.get('pitch', 0)):+d}Hz", f"{int(v.get('rate', 0)):+d}%",
                     v.get("name", code))
    return out


VOICES.update(load_custom_voices())


def log(msg):
    print(msg, flush=True)


def run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, **kw)
    if r.returncode != 0:
        err = r.stderr.decode("utf-8", "ignore")[-2000:] if isinstance(r.stderr, bytes) else str(r.stderr)
        raise RuntimeError(f"Команд амжилтгүй: {' '.join(map(str, cmd[:6]))} ...\n{err}")
    return r


def load_json(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def save_json(p, data):
    tmp = Path(str(p) + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)


# ---------------------------------------------------------------- SRT
def ts_to_sec(t):
    t = t.strip().replace(",", ".")
    h, m, s = t.split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


def sec_to_ts(x):
    x = max(0.0, x)
    h = int(x // 3600); x -= h * 3600
    m = int(x // 60); x -= m * 60
    s = int(x); ms = int(round((x - s) * 1000))
    if ms == 1000:
        s += 1; ms = 0
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def read_text_any(p):
    raw = Path(p).read_bytes()
    for enc in ("utf-8-sig", "utf-16", "gb18030", "big5", "cp1252"):
        try:
            txt = raw.decode(enc)
            if enc == "utf-16" and not raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
                continue
            return txt
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "ignore")


def parse_srt(p):
    txt = read_text_any(p).replace("\r\n", "\n").replace("\r", "\n")
    out = []
    for block in re.split(r"\n\s*\n", txt):
        lines = [l for l in block.strip().split("\n") if l.strip()]
        k = next((j for j, l in enumerate(lines) if "-->" in l), None)
        if k is None:
            continue
        a, b = lines[k].split("-->")
        try:
            start, end = ts_to_sec(a), ts_to_sec(b.strip().split(" ")[0])
        except Exception:
            continue
        text = " ".join(lines[k + 1:])
        text = re.sub(r"\{[^}]*\}", "", text)
        text = re.sub(r"<[^>]+>", "", text).strip()
        if text:
            out.append({"start": round(start, 3), "end": round(end, 3), "text": text})
    out.sort(key=lambda s: s["start"])
    for i, s in enumerate(out):
        s["i"] = i
    return out


def write_srt(p, segs, key):
    lines = []
    for n, s in enumerate(segs, 1):
        t = s.get(key, "")
        if not t:
            continue
        lines += [str(n), f"{sec_to_ts(s['start'])} --> {sec_to_ts(s['end'])}", t, ""]
    Path(p).write_text("\n".join(lines), encoding="utf-8")


# ---------------------------------------------------------------- 0. туршилтын хэсэг
def make_clip(video, srt, work, start, dur):
    clip = work / "clip.mp4"
    if clip.exists() and clip.stat().st_size < 50_000:
        clip.unlink()
    total = media_duration(video)
    if start + 30 > total:
        log(f"• Кино {total/60:.1f} минут урттай тул туршилтыг эхнээс нь хийнэ.")
        start = 0
    dur = min(dur, total - start)
    if not clip.exists():
        log(f"• Туршилтын хэсэг таслаж байна ({start} сек-ээс {dur} сек)...")
        run(["ffmpeg", "-y", "-ss", str(start), "-i", str(video), "-t", str(dur),
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
             "-c:a", "aac", "-b:a", "192k", str(clip)])
    clip_srt = None
    if srt:
        clip_srt = work / "clip.srt"
        segs = [s for s in parse_srt(srt) if s["end"] > start and s["start"] < start + dur]
        for s in segs:
            s["start"] = max(0.0, s["start"] - start)
            s["end"] = min(dur, s["end"] - start)
            s["mn"] = s["text"]
        write_srt(clip_srt, segs, "mn")
    return clip, clip_srt


# ---------------------------------------------------------------- 1. аудио
def has_audio(video):
    r = run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries",
             "stream=index", "-of", "csv=p=0", str(video)])
    return bool(r.stdout.decode().strip())


def extract_audio(video, work):
    wav = work / "audio.wav"
    if wav.exists() and wav.stat().st_size < 100_000:
        wav.unlink()
    if not has_audio(video):
        raise RuntimeError(f"{Path(video).name} файлд дуу алга. YouTube-ээс татсан "
                           "\"videoplayback\" файл ихэвчлэн зөвхөн дүрстэй байдаг — дуутай файл татна уу.")
    if not wav.exists():
        log("• 1/7 Аудио гаргаж байна...")
        run(["ffmpeg", "-y", "-i", str(video), "-vn", "-ac", "2", "-ar", "44100", str(wav)])
    return wav


def media_duration(p):
    r = run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=nw=1:nk=1", str(p)])
    return float(r.stdout.decode().strip())


# ---------------------------------------------------------------- 2. текст
def get_segments(work, wav, srt, lang, whisper_model=None):
    out = work / "segments.json"
    if out.exists():
        return load_json(out)
    if srt:
        log(f"• 2/7 Хадмал файл уншиж байна: {Path(srt).name}")
        segs = parse_srt(srt)
    else:
        log(f"• 2/7 Хадмал файл олдсонгүй — Whisper ({whisper_model or WHISPER_MODEL}) ярианаас текст гаргаж байна.")
        log("      Бүтэн кинонд компьютероос шалтгаалж 1–3 цаг болж магадгүй.")
        from faster_whisper import WhisperModel
        model = WhisperModel(whisper_model or WHISPER_MODEL, device="cpu", compute_type="int8",
                             cpu_threads=os.cpu_count() or 4)
        it, info = model.transcribe(str(wav), language=None if lang == "auto" else lang,
                                    vad_filter=True, beam_size=5)
        log(f"      Хэл: {info.language}, урт: {info.duration/60:.0f} мин")
        segs = []
        for s in it:
            t = s.text.strip()
            if t:
                segs.append({"i": len(segs), "start": round(s.start, 3), "end": round(s.end, 3), "text": t})
                if len(segs) % 50 == 0:
                    log(f"      {sec_to_ts(s.end)[:8]} хүртэл...")
    if not segs:
        raise RuntimeError("Текст олдсонгүй.")
    save_json(out, segs)
    write_srt(work / "original.srt", segs, "text")
    log(f"      {len(segs)} мөр.")
    return segs


# ---------------------------------------------------------------- 3. орчуулга
# ---------------------------------------------------------------- 2½. эх ярианы өнгө аяс
def analyze_prosody(work, wav, segs):
    """Мөр бүрийн эх ярианы чанга, өнгө (F0), хэлбэлзэл, хурдыг хэмжинэ."""
    out = work / "prosody.json"
    if out.exists():
        old = load_json(out)
        if old.get("_v") == 2:
            return old
    log("• Эх жүжигчдийн ярианы өнгө аясыг шинжилж байна...")
    SR = 8000
    raw = run(["ffmpeg", "-v", "error", "-i", str(wav), "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"]).stdout
    x = np.frombuffer(raw, dtype=np.int16)
    from numpy.lib.stride_tricks import sliding_window_view
    FL, HOP = 320, 160
    res = {}
    PAD = 0.3
    lo, hi = SR // 500, SR // 70
    for s in segs:
        t0 = max(0.0, s["start"] - PAD)
        a = x[int(t0 * SR):int((s["end"] + PAD) * SR)].astype(np.float32) / 32768.0
        if len(a) < FL * 3:
            continue
        fr = sliding_window_view(a, FL)[::HOP]
        db = 20 * np.log10(np.sqrt((fr ** 2).mean(1)) + 1e-6)
        loud = float(np.percentile(db, 90))
        v = fr - fr.mean(1, keepdims=True)
        sp = np.fft.rfft(v, 2 * FL, axis=1)
        ac = np.fft.irfft(np.abs(sp) ** 2, axis=1)[:, :FL]
        seg_ac = ac[:, lo:hi]
        peak = seg_ac.argmax(1) + lo
        strength = seg_ac.max(1) / (ac[:, 0] + 1e-9)
        voiced = (strength > 0.45) & (db > loud - 18)
        f0s = (SR / peak[voiced & (db > loud - 10)])
        f0s = f0s[(f0s > 60) & (f0s < 450)].tolist()
        vi = np.where(voiced)[0]
        on = off = None
        if len(vi) >= 3:                      # жинхэнэ яриа эхлэх/дуусах цэг (мөрийн эхлэлээс)
            on = round(t0 + vi[0] * HOP / SR - s["start"], 2)
            off = round(t0 + (vi[-1] * HOP + FL) / SR - s["start"], 2)
        dur = max(0.3, s["end"] - s["start"])
        f0 = float(np.median(f0s)) if len(f0s) >= 4 else None
        g = None
        if f0:
            g = "c" if f0 > 290 else ("f" if f0 > 185 else ("m" if f0 < 155 else None))
        res[str(s["i"])] = {
            "db": round(loud, 1),
            "f0": round(f0, 1) if f0 else None,
            "nf0": len(f0s),
            "g": g,
            "f0sd": round(float(np.std(12 * np.log2(np.array(f0s) / np.median(f0s)))), 2) if len(f0s) >= 4 else 0,
            "cps": round(len(s["text"]) / dur, 2),
            "on": on, "off": off,
        }
    if res:
        med_db = float(np.median([r["db"] for r in res.values()]))
        med_cps = float(np.median([r["cps"] for r in res.values()])) or 1
        for r in res.values():
            r["rel_db"] = round(r["db"] - med_db, 1)
            r["rel_cps"] = round(r["cps"] / med_cps, 2)
    res["_v"] = 2
    save_json(out, res)
    return res


def prosody_hint(p):
    """Орчуулагчид өгөх товч тайлбар."""
    if not p or not isinstance(p, dict):
        return ""
    h = []
    g = p.get("g")
    if g and p.get("nf0", 0) >= 6:
        h.append({"m": "эрэгтэй хоолой", "f": "эмэгтэй хоолой", "c": "хүүхэд/өндөр хоолой"}[g])
    d = p.get("rel_db", 0)
    if d > 8:
        h.append("маш чанга (хашхирсан байж магадгүй)")
    elif d > 4:
        h.append("чанга")
    elif d < -9:
        h.append("маш нам (шивнэсэн байж магадгүй)")
    elif d < -5:
        h.append("нам")
    if p.get("f0sd", 0) > 3:
        h.append("хоолой их хэлбэлзэлтэй (сэтгэл хөдөлсөн)")
    c = p.get("rel_cps", 1)
    if c > 1.4:
        h.append("хурдан")
    elif c < 0.65:
        h.append("удаан")
    return ", ".join(h)


def speaker_pitch(tr, pros):
    """Дүр бүрийн дундаж өнгөтэй харьцуулсан мөрийн өнгө (хагас тон)."""
    by = {}
    for k, t in tr.items():
        f = (pros.get(k) or {}).get("f0") if isinstance(pros.get(k), dict) else None
        if f:
            by.setdefault(t.get("speaker"), []).append(f)
    med = {sp: float(np.median(v)) for sp, v in by.items() if len(v) >= 3}
    out = {}
    for k, t in tr.items():
        f = (pros.get(k) or {}).get("f0") if isinstance(pros.get(k), dict) else None
        m = med.get(t.get("speaker"))
        if f and m:
            out[k] = 12 * np.log2(f / m)
    return out


SYSTEM_PROMPT = """Чи мэргэжлийн кино дубляжийн орчуулагч. Англи эсвэл хятад кино (драм) -ийн хадмалыг монгол дуу оруулахад зориулж орчуулна.

Дүрэм:
- Монгол хүнд ойлгомжтой, амьд ярианы хэлээр орчуул. Үгчлэхгүй, утга, сэтгэл хөдлөлийг нь буулга.
- Хүн, газрын нэрийг монголоор галигла (жишээ: 李明 -> Ли Мин, 北京 -> Бээжин, Michael -> Майкл). Нэг нэрийг үргэлж ижилхэн бич.
- "Киноны мэдээлэл" өгөгдсөн бол түүн дэх дүрийн нэр, хүйс, харилцаа, "чи/та" хэрэглээ, нэр томьёог яг мөрд.
  Хүн бүр өөрийн насан, байр сууриндаа тохирсон ярианы хэв маягтай байна (ахмад хүн, хүүхэд, дарга, найз).
- Англи/хятад хэлний бүтцийг бүү хуул: монгол хүн яг ингэж ярих уу гэдгийг бод. Тохирох газар нь
  "шүү, даа, юм, байх аа, тийм үү" зэрэг ярианы сул үг ашигла. Хэвлэлийн хэл биш, амьд яриа.
- "voice" талбар дахь "эрэгтэй/эмэгтэй хоолой" нь эх дууны өндрөөр хэмжсэн баримт — speaker, gender-ийг сонгохдоо харгалз.
- Хараал, бүдүүлэг үгийг зөөлрүүлэлгүй, түүнтэй адил хүчтэй монгол үгээр орчуул.
- Утгыг БҮРЭН буулга: нэг ч санаа, нэр, тоо, асуулт, хариултыг бүү орхи, бүү товчил.
  Дуу оруулахад тохиромжтой байхын тулд илүү богино, ярианы хэллэг сонго (ойролцоогоор секундэд 14 үсэг),
  гэхдээ урт гарсан ч мэдээлэл хасахаас илүү бүрэн орчуулга чухал.
- Тоо, товчилсон үгийг уншигдах хэлбэрээр бич (жишээ: "3" -> "гурав", "Dr." -> "доктор").
- Зарим мөрт "voice" талбар бий: эх жүжигчин тэр мөрийг яаж хэлснийг (чанга, нам, хурдан, хэлбэлзэлтэй)
  хэмжсэн үр дүн. emotion-ийг сонгохдоо үүнийг текстээс илүү итгэлтэй баримт гэж үз.
- Мөр бүрийг хэн хэлж байгааг агуулга, өмнөх яриа, нэр дуудлагаас таамагла. Нэр тодорхойгүй бол "Эрэгтэй1", "Эмэгтэй2", "Хүүхэд1" гэх мэт тогтвортой шошго өг. Өмнө нь гарсан дүрийн нэрийг яг адилхан ашигла.
- gender: "m" эсвэл "f". age: "child", "young", "adult", "old".
- emotion: тухайн мөрийг ямар сэтгэл хөдлөлтэй хэлж байгаа: "neutral", "angry", "shout", "sad", "cry",
  "whisper", "scared", "happy", "laugh". Ихэнх мөр "neutral" байна — зөвхөн тод илэрхий үед өөрийг сонго.
- Зөвхөн JSON массив буцаа, өөр юм бичихгүй."""


def get_api_key():
    k = os.environ.get("ANTHROPIC_API_KEY")
    if k:
        return k.strip()
    cands = [SCRIPT_DIR / "api_key.txt", SCRIPT_DIR / "api_key.txt.txt", SCRIPT_DIR / "api_key"]
    for p in cands:
        if p.exists():
            k = "".join(read_text_any(p).replace("\x00", "").split())
            if len(k) > 20 and k.isascii():
                return k
            raise RuntimeError(f"{p.name} файлд түлхүүр алга (одоогийн агуулга: {k[:15]}...). "
                               "Notepad-оор нээж, доторх бичгийг устгаад sk-ant-... түлхүүрээ тавиад хадгална уу.")
    raise RuntimeError(f"api_key.txt файл олдсонгүй. Энэ хавтсанд байх ёстой: {SCRIPT_DIR}")


def get_gemini_key():
    k = os.environ.get("GEMINI_API_KEY")
    if k:
        return k.strip()
    p = SCRIPT_DIR / "gemini_key.txt"
    if p.exists():
        k = "".join(read_text_any(p).replace("\x00", "").split())
        if len(k) > 20 and k.isascii():
            return k
    raise RuntimeError("Gemini API түлхүүр олдсонгүй. aistudio.google.com → Get API key-ээс аваад "
                       "программын Дубляж цэсэнд оруулж хадгална уу.")


class LLM:
    """Claude эсвэл Gemini-д ижил аргаар хандана."""

    def __init__(self, engine, model=None):
        self.engine = engine
        if engine == "gemini":
            self.key = get_gemini_key()
            self.model = model or GEMINI_MODEL
        else:
            import anthropic
            self.client = anthropic.Anthropic(api_key=get_api_key())
            self.model = model or CLAUDE_MODEL

    def ask(self, system, user):
        if self.engine != "gemini":
            resp = self.client.messages.create(model=self.model, max_tokens=16000, system=system,
                                               messages=[{"role": "user", "content": user}])
            return "".join(c.text for c in resp.content if getattr(c, "type", "") == "text")
        import urllib.request, urllib.error, time
        url = (f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent")
        body = json.dumps({
            "system_instruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {"temperature": 0.7, "responseMimeType": "application/json"},
        }).encode("utf-8")
        for attempt in range(6):
            req = urllib.request.Request(url, data=body, headers={
                "Content-Type": "application/json", "x-goog-api-key": self.key})
            try:
                with urllib.request.urlopen(req, timeout=300) as r:
                    data = json.loads(r.read().decode("utf-8"))
                parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
                return "".join(p.get("text", "") for p in parts if not p.get("thought"))
            except urllib.error.HTTPError as e:
                msg = e.read().decode("utf-8", "ignore")[:400]
                if e.code == 429 and attempt < 5:
                    if "PerDay" in msg or "per day" in msg.lower():
                        raise RuntimeError("Gemini-ийн өдрийн үнэгүй хязгаар дууслаа. Маргааш дахин "
                                           "ажиллуулбал зогссон газраасаа үргэлжилнэ.")
                    log("      Gemini хязгаарт хүрлээ — 60 сек хүлээж байна...")
                    time.sleep(60)
                    continue
                if e.code == 404:
                    raise RuntimeError(f"Gemini загвар олдсонгүй: {self.model}. Загварын нэрийг шалгана уу.")
                raise RuntimeError(f"Gemini алдаа {e.code}: {msg}")
        raise RuntimeError("Gemini хариу өгсөнгүй.")


def parse_json_array(txt):
    a, b = txt.find("["), txt.rfind("]")
    if a < 0 or b < 0:
        raise ValueError("JSON олдсонгүй")
    return json.loads(txt[a:b + 1])


BRIEF_PROMPT = """Чи кино дубляжийн ахлах редактор. Доорх нь бүтэн киноны хадмал (мөр бүрт [дугаар] эх текст,
заримд нь эх дууны хүйсийн хэмжилт). Бүх мөрийг уншаад, орчуулагчдад өгөх товч гарын авлага гарга.
Зөвхөн JSON объект буцаа:
{"summary": "үйл явдал 3-5 өгүүлбэрээр (монголоор)",
 "tone": "киноны төрөл, уур амьсгал",
 "characters": [{"name": "монголоор галигласан нэр", "orig": ["эх хэлээрх нэр/дуудлагууд"],
                 "gender": "m|f", "age": "child|young|adult|old", "role": "хэн бэ, хэнтэй ямар холбоотой"}],
 "address": ["хэн хэнд чи/та гэж ханддаг, ах/эгч/багш гэх мэт дуудлага"],
 "glossary": {"эх үг": "монгол орчуулга"}}"""


def film_brief(work, segs, llm, pros, engine):
    out = work / ("brief.json" if engine == "claude" else f"brief_{engine}.json")
    if out.exists():
        return load_json(out)
    log("      Эхлээд киног бүтнээр нь уншуулж, дүр, харилцааг тогтоож байна...")
    lines = []
    for s in segs:
        h = prosody_hint(pros.get(str(s["i"])) if isinstance(pros.get(str(s["i"])), dict) else None)
        g = next((x for x in ("эрэгтэй", "эмэгтэй", "хүүхэд") if x in h), "")
        lines.append(f"[{s['i']}] {s['text']}" + (f"  ({g})" if g else ""))
    txt = "\n".join(lines)
    if len(txt) > 120000:                       # маш урт бол жигд түүвэрлэнэ
        step = len(txt) / 120000
        keep = lines[::max(1, int(step + 0.999))]
        txt = "\n".join(keep)
    try:
        raw = llm.ask(BRIEF_PROMPT, txt)
        a, b = raw.find("{"), raw.rfind("}")
        brief = json.loads(raw[a:b + 1])
    except Exception as e:
        log(f"      (Киноны ерөнхий шинжилгээ амжилтгүй: {e} — үргэлжлүүлж байна)")
        brief = {}
    save_json(out, brief)
    if brief.get("characters"):
        log("      Дүрүүд: " + ", ".join(f"{c.get('name')} ({c.get('gender')})" for c in brief["characters"][:12]))
    return brief


def translate(work, segs, engine="claude", model=None, pros=None):
    pros = pros or {}
    out = work / ("translated.json" if engine == "claude" else f"translated_{engine}.json")
    done = load_json(out) if out.exists() else {}
    todo = [s for s in segs if str(s["i"]) not in done]
    if not todo:
        return done
    llm = LLM(engine, model)
    batch_n = BATCH if engine == "claude" else 120   # Gemini: цөөн хүсэлт = үнэгүй хязгаарт багтана
    log(f"• 3/7 Орчуулж байна ({len(todo)} мөр, {llm.model})...")
    brief = film_brief(work, segs, llm, pros, engine)
    brief_txt = json.dumps(brief, ensure_ascii=False)[:12000] if brief else ""
    order = {s["i"]: n for n, s in enumerate(segs)}

    idx = {s["i"]: s for s in segs}
    batches = [todo[b0:b0 + batch_n] for b0 in range(0, len(todo), batch_n)]

    def one(batch, snapshot):
        first = batch[0]["i"]
        # өмнөх мөрүүд: орчуулагдсан бол орчуулгатай нь, үгүй бол эх текстээр нь
        context = []
        for j in range(max(0, first - 20), first):
            p_ = idx.get(j)
            if not p_:
                continue
            d_ = snapshot.get(str(j))
            context.append({"text": p_["text"], **({"speaker": d_["speaker"], "mn": d_["mn"]} if d_ else {})})
        chars = {}
        for v in snapshot.values():
            chars.setdefault(v["speaker"], f'{v.get("gender","?")}/{v.get("age","?")}')
        items = []
        for s in batch:
            it = {"i": s["i"], "sec": round(s["end"] - s["start"], 1), "text": s["text"]}
            hint = prosody_hint(pros.get(str(s["i"])))
            if hint:
                it["voice"] = hint
            items.append(it)
        last = order.get(batch[-1]["i"], 0)
        ahead = [segs[j]["text"] for j in range(last + 1, min(len(segs), last + 7))]
        user = (
            (("Киноны мэдээлэл (заавал мөрд):\n" + brief_txt + "\n\n") if brief_txt else "")
            + "Одоог хүртэл гарсан дүрүүд (нэр: хүйс/нас):\n"
            + json.dumps(chars, ensure_ascii=False)
            + "\n\nӨмнөх мөрүүд (зөвхөн уялдаа холбоонд):\n"
            + json.dumps(context, ensure_ascii=False)
            + "\n\nДараагийн мөрүүд (зөвхөн уялдаанд, орчуулахгүй):\n"
            + json.dumps(ahead, ensure_ascii=False)
            + "\n\nЭдгээр мөрийг орчуул. Хариу нь яг ийм бүтэцтэй JSON массив байна:\n"
            + '[{"i": 0, "speaker": "Ли Мин", "gender": "m", "age": "adult", "emotion": "neutral", "mn": "..."}]\n\n'
            + json.dumps(items, ensure_ascii=False)
        )
        for attempt in range(4):
            try:
                arr = parse_json_array(llm.ask(SYSTEM_PROMPT, user))
                got = {int(x["i"]): x for x in arr if "i" in x}
                missing = [s["i"] for s in batch if s["i"] not in got]
                if len(missing) > len(batch) // 4:
                    raise ValueError(f"{len(missing)} мөр дутуу")
                res = {}
                for s in batch:
                    x = got.get(s["i"], {})
                    res[str(s["i"])] = {
                        "speaker": str(x.get("speaker") or "Тодорхойгүй"),
                        "gender": "f" if str(x.get("gender", "m")).lower().startswith("f") else "m",
                        "age": x.get("age") if x.get("age") in ("child", "young", "adult", "old") else "adult",
                        "emotion": x.get("emotion") if x.get("emotion") in EMOTIONS else "neutral",
                        "mn": str(x.get("mn") or "").strip(),
                    }
                return res
            except Exception as e:
                if attempt == 3 or "хязгаар дууслаа" in str(e) or "олдсонгүй" in str(e):
                    raise
                log(f"      Алдаа ({e}), дахин оролдож байна...")

    # Эхний хэсгийг дангаар нь (дүрүүдийг тогтоохын тулд), дараа нь 3-аар зэрэг (Gemini: 1-ээр)
    par = TRANSLATE_PARALLEL if engine == "claude" else 1
    from concurrent.futures import ThreadPoolExecutor
    n_done, k = 0, 0
    while k < len(batches):
        wave = batches[k:k + (1 if k == 0 else par)]
        snap = dict(done)
        with ThreadPoolExecutor(len(wave)) as ex:
            for res in ex.map(lambda b_: one(b_, snap), wave):
                done.update(res)
        save_json(out, done)
        k += len(wave)
        n_done += sum(len(b_) for b_ in wave)
        log(f"      {n_done}/{len(todo)}")
    return done


# ---------------------------------------------------------------- 4. хоолой оноох
def voice_gender(vcode):
    v = VOICES.get(vcode)
    if not v:
        return None
    if vcode.startswith("C"):
        return "c"
    if v[0] == BATAA:
        return "m"
    if v[0] == YESUI:
        return "f"
    return None          # ElevenLabs гэх мэт — мэдэхгүй


def line_voice(vcode, p):
    """Мөрийн эх дуу дүрийн хоолойны хүйстэй илт зөрвөл (буруу дүрд оноогдсон мөр) тохирох хоолой сонгоно."""
    if not isinstance(p, dict) or p.get("nf0", 0) < 8 or not p.get("f0"):
        return vcode
    vg = voice_gender(vcode)
    f0 = p["f0"]
    if vg == "f" and f0 < 140:
        return "M1"
    if vg == "m" and f0 > 205:
        return "F1"
    return vcode


def assign_voices(work, segs, tr, pros=None):
    pros = pros or {}
    p = work / "characters.json"
    stats = {}
    votes = {}
    for s in segs:
        t = tr.get(str(s["i"]))
        if not t:
            continue
        c = stats.setdefault(t["speaker"], {"gender": t["gender"], "age": t["age"], "lines": 0})
        c["lines"] += 1
        g = (pros.get(str(s["i"])) or {}).get("g") if isinstance(pros.get(str(s["i"])), dict) else None
        if g:
            votes.setdefault(t["speaker"], []).append(g)
    # Эх дууны өндрөөр хүйсийг засна (текстээс таамагласнаас илүү найдвартай)
    fixed = 0
    for name, vs in votes.items():
        if len(vs) < 3:
            continue
        for g in ("m", "f", "c"):
            if vs.count(g) / len(vs) >= 0.7:
                c = stats[name]
                if g == "c":
                    if c["age"] != "child":
                        c["age"] = "child"; fixed += 1
                elif c["gender"] != g:
                    c["gender"] = g; fixed += 1
                c["gender_src"] = "audio"
    if fixed:
        log(f"      Эх дууны өндрөөр {fixed} дүрийн хүйс/насыг засав.")
    old = load_json(p) if p.exists() else {}
    chars = {}
    used = {}
    # хэрэглэгч гараар өгсөн хоолойг хадгална
    for name, c in stats.items():
        v = old.get(name, {}).get("voice")
        if v in VOICES:
            vg = voice_gender(v)
            if c.get("gender_src") == "audio" and vg in ("m", "f") and vg != c["gender"] \
                    and not old.get(name, {}).get("manual"):
                continue                          # хүйс нь буруу байсан автомат хоолой — дахин ононо
            chars[name] = dict(c, voice=v, **({"manual": True} if old.get(name, {}).get("manual") else {}))
            used[v] = used.get(v, 0) + 1
    for name, c in sorted(stats.items(), key=lambda kv: -kv[1]["lines"]):
        if name in chars:
            continue
        if c["age"] == "child":
            v = "C1"
        elif c["age"] == "old":
            v = "M4" if c["gender"] == "m" else "F4"
        else:
            pool = ADULT_M if c["gender"] == "m" else ADULT_F
            free = [x for x in pool if x not in used]
            v = free[0] if free else min(pool, key=lambda x: used.get(x, 0))
        used[v] = used.get(v, 0) + 1
        chars[name] = dict(c, voice=v)
    chars = dict(sorted(chars.items(), key=lambda kv: -kv[1]["lines"]))
    save_json(p, chars)
    return chars


# ---------------------------------------------------------------- 5. TTS
EMOTIONS = ["neutral", "angry", "shout", "sad", "cry", "whisper", "scared", "happy", "laugh"]
EMO_MN = {"neutral": "Энгийн", "angry": "Уурласан", "shout": "Хашхирсан", "sad": "Гунигтай",
          "cry": "Уйлсан", "whisper": "Шивнэсэн", "scared": "Айсан", "happy": "Баяртай", "laugh": "Инээсэн"}
# ElevenLabs v3/v4-ийн аудио шошго
EMO_TAG = {"angry": "[angry]", "shout": "[shouting]", "sad": "[sad]", "cry": "[crying]",
           "whisper": "[whispers]", "scared": "[nervous]", "happy": "[happy]", "laugh": "[laughs]"}
# Edge TTS-д: (өнгө Hz, хурд %, чанга %)
EMO_EDGE = {"angry": (6, 8, 10), "shout": (10, 10, 20), "sad": (-6, -10, -10), "cry": (-4, -12, -10),
            "whisper": (-4, -6, -35), "scared": (8, 10, 0), "happy": (5, 6, 5), "laugh": (5, 6, 5)}
ELEVEN_MODEL = os.environ.get("KINO_ELEVEN_MODEL", "eleven_v4")


def _num(s):
    return int(re.sub(r"[^-+0-9]", "", s) or 0)


def edge_params(pitch, rate, emo):
    dp, dr, dv = EMO_EDGE.get(emo, (0, 0, 0))
    return f"{_num(pitch) + dp:+d}Hz", f"{_num(rate) + dr:+d}%", f"{dv:+d}%"


def get_eleven_key():
    k = os.environ.get("ELEVENLABS_API_KEY")
    if k:
        return k.strip()
    p = SCRIPT_DIR / "elevenlabs_key.txt"
    if p.exists():
        k = "".join(read_text_any(p).replace("\x00", "").split())
        if len(k) > 15 and k.isascii():
            return k
    raise RuntimeError("ElevenLabs API түлхүүр олдсонгүй. Хоолой цэсэнд оруулж хадгална уу.")


def eleven_tts(text, voice_id, path, emo="neutral", key=None, stability=None):
    import urllib.request, urllib.error, time
    key = key or get_eleven_key()
    tag = EMO_TAG.get(emo)
    payload = {"text": (tag + " " + text) if tag else text, "model_id": ELEVEN_MODEL, "language_code": "mn"}
    if stability is not None:
        payload["voice_settings"] = {"stability": stability}
    body = json.dumps(payload).encode("utf-8")
    url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}?output_format=mp3_44100_128"
    for attempt in range(5):
        req = urllib.request.Request(url, data=body, headers={
            "xi-api-key": key, "Content-Type": "application/json", "Accept": "audio/mpeg"})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                data = r.read()
            if len(data) < 500:
                raise RuntimeError("хоосон дуу")
            tmp = str(path) + ".part"
            Path(tmp).write_bytes(data)
            os.replace(tmp, path)
            return
        except urllib.error.HTTPError as e:
            msg = e.read().decode("utf-8", "ignore")[:300]
            if e.code in (401, 403):
                raise RuntimeError(f"ElevenLabs түлхүүр буруу эсвэл эрхгүй: {msg}")
            if "quota" in msg.lower() or "credits" in msg.lower():
                raise RuntimeError("ElevenLabs-ийн кредит дууссан. Данс цэнэглээд дахин ажиллуулна уу.")
            if e.code in (400, 422) and "voice_settings" in payload:
                payload.pop("voice_settings")          # тохиргоог хүлээж авахгүй бол түүнгүйгээр
                body = json.dumps(payload).encode("utf-8")
                continue
            if e.code == 429 or e.code >= 500:
                time.sleep(3 + attempt * 4)
                continue
            raise RuntimeError(f"ElevenLabs алдаа {e.code}: {msg}")
        except (urllib.error.URLError, TimeoutError):
            time.sleep(3 + attempt * 4)
    raise RuntimeError("ElevenLabs хариу өгсөнгүй (интернэт?)")


async def _tts_all(jobs):
    import edge_tts
    sem = asyncio.Semaphore(TTS_PARALLEL)
    done = [0]

    async def one(text, voice, pitch, rate, volume, path):
        async with sem:
            for attempt in range(5):
                try:
                    tmp = str(path) + ".part"
                    await edge_tts.Communicate(text, voice, rate=rate, pitch=pitch, volume=volume).save(tmp)
                    if os.path.getsize(tmp) < 200:
                        raise RuntimeError("хоосон дуу")
                    os.replace(tmp, path)
                    break
                except Exception as e:
                    if attempt == 4:
                        log(f"      Алгассан: {Path(path).name} ({e})")
                    await asyncio.sleep(2 + attempt * 3)
            done[0] += 1
            if done[0] % 100 == 0:
                log(f"      {done[0]}/{len(jobs)}")

    await asyncio.gather(*(one(*j) for j in jobs))


def tts_path(work, i, text, vcode, emo="neutral"):
    key = vcode + "|" + text + ("" if emo in (None, "", "neutral") else "|" + emo)
    h = hashlib.md5(key.encode("utf-8")).hexdigest()[:6]
    return work / "tts" / f"{i:05d}_{vcode}_{h}.mp3"


def make_tts(work, segs, tr, chars, pros=None):
    pros = pros or {}
    rel_st = speaker_pitch(tr, pros) if pros else {}
    d = work / "tts"
    d.mkdir(exist_ok=True)
    jobs, el_jobs = [], []
    for s in segs:
        t = tr.get(str(s["i"]))
        if not t or not t["mn"]:
            continue
        p = pros.get(str(s["i"])) or {}
        vcode = line_voice(chars[t["speaker"]]["voice"], p)
        voice, pitch, rate, _ = VOICES.get(vcode, VOICES["M1"])
        emo = t.get("emotion", "neutral")
        if voice.startswith("eleven:"):
            path = tts_path(work, s["i"], t["mn"], vcode, emo)
            if not path.exists():
                lively = emo != "neutral" or p.get("rel_db", 0) > 6 or p.get("f0sd", 0) > 3
                el_jobs.append((t["mn"], voice.split(":", 1)[1], path, emo, 0.0 if lively else 0.5))
            continue
        # Edge: эх жүжигчний өнгийг дуурайх (дүрийн дунджаас өндөр/нам)
        st = rel_st.get(str(s["i"]), 0)
        dp = int(max(-12, min(12, round(st * 3)))) if abs(st) > 1.5 else 0
        key = emo + (f"|p{dp:+d}" if dp else "")
        path = tts_path(work, s["i"], t["mn"], vcode, key)
        if path.exists():
            continue
        ep, er, ev = edge_params(pitch, rate, emo)
        jobs.append((t["mn"], voice, f"{_num(ep) + dp:+d}Hz", er, ev, path))
    if jobs:
        log(f"• 5/7 Монгол яриа үүсгэж байна ({len(jobs)} мөр, Edge TTS)...")
        asyncio.run(_tts_all(jobs))
    if el_jobs:
        chars_n = sum(len(j[0]) for j in el_jobs)
        log(f"• 5/7 ElevenLabs-ээр үүсгэж байна ({len(el_jobs)} мөр, ~{chars_n} тэмдэгт кредит)...")
        key = get_eleven_key()
        from concurrent.futures import ThreadPoolExecutor
        fatal = []

        def one(j):
            if fatal:
                return
            try:
                eleven_tts(j[0], j[1], j[2], j[3], key, stability=j[4])
            except RuntimeError as e:
                if "түлхүүр" in str(e) or "кредит" in str(e):
                    fatal.append(e)
                else:
                    log(f"      Алгассан: {Path(j[2]).name} ({e})")
        with ThreadPoolExecutor(3) as ex:
            for n, _ in enumerate(ex.map(one, el_jobs), 1):
                if n % 50 == 0:
                    log(f"      {n}/{len(el_jobs)}")
        if fatal:
            raise fatal[0]
    alljobs = [j[-1] for j in jobs] + [j[2] for j in el_jobs]
    if alljobs:
        miss = sum(1 for p in alljobs if not Path(p).exists())
        if miss == len(alljobs):
            raise RuntimeError("Монгол яриа нэг ч мөрөнд үүссэнгүй. Интернэт холболтоо шалгаад дахин ажиллуулна уу.")
        if miss:
            log(f"      Анхаар: {miss} мөрийн дуу үүссэнгүй — дахин ажиллуулбал нөхөж үүсгэнэ.")
    total = sum(1 for s in segs if tr.get(str(s["i"]), {}).get("mn"))
    log(f"      Монгол дуутай мөр: {total - sum(1 for p in alljobs if not Path(p).exists())}/{total}")
    return d


# ---------------------------------------------------------------- 6. ярианы зам
TRIM = ("silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.02,"
        "areverse,silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.05,areverse")


def decode(path, tempo=1.0):
    cmd = ["ffmpeg", "-v", "error", "-i", str(path)]
    flt = TRIM                                     # TTS-ийн эхэн/төгсгөлийн чимээгүйг тайрна
    if tempo > 1.001:
        flt += f",atempo={tempo:.3f}"
    cmd += ["-filter:a", flt]
    cmd += ["-f", "s16le", "-ac", "1", "-ar", str(VOICE_SR), "-"]
    return np.frombuffer(run(cmd).stdout, dtype=np.int16)


def tts_file_for(work, s, t, chars, pros, rel_st):
    vcode = line_voice(chars[t["speaker"]]["voice"], pros.get(str(s["i"])) or {})
    emo = t.get("emotion", "neutral")
    if VOICES.get(vcode, VOICES["M1"])[0].startswith("eleven:"):
        return tts_path(work, s["i"], t["mn"], vcode, emo)
    st = rel_st.get(str(s["i"]), 0)
    dp = int(max(-12, min(12, round(st * 3)))) if abs(st) > 1.5 else 0
    return tts_path(work, s["i"], t["mn"], vcode, emo + (f"|p{dp:+d}" if dp else ""))


def build_voice_track(work, segs, tr, chars, total_sec, pros=None):
    pros = pros or {}
    rel_st = speaker_pitch(tr, pros) if pros else {}
    out = work / "voice_mn.wav"
    log("• 6/7 Монгол ярианы замыг цаг хугацаанд нь байрлуулж байна...")
    n = int((total_sec + 2) * VOICE_SR)
    track = np.zeros(n, dtype=np.int16)
    starts = [s["start"] for s in segs]
    sped = 0
    bad = []
    jobs = []
    for k, s in enumerate(segs):
        t = tr.get(str(s["i"]))
        if not t or not t["mn"]:
            continue
        f = tts_file_for(work, s, t, chars, pros, rel_st)
        if not f.exists():
            continue
        nxt = starts[k + 1] if k + 1 < len(segs) else total_sec
        pr = pros.get(str(s["i"])) if isinstance(pros.get(str(s["i"])), dict) else {}
        on, off = pr.get("on"), pr.get("off")
        st = s["start"] + (max(-0.3, min(1.2, on)) if on is not None else 0.0)    # жүжигчин ам нээх мөч
        if off is not None and on is not None and off > on + 0.3:
            end = s["start"] + off + 0.2                                       # ам хаах мөч (+бага зэрэг)
        else:
            end = s["end"]
        end = min(max(end, st + 0.4), max(nxt, s["end"]) - 0.05)
        jobs.append((dict(s, start=st), f, max(0.3, end - st)))

    def load(job):
        s, f, slot = job
        try:
            a = decode(f)
            if len(a) / VOICE_SR > slot:
                return job, decode(f, min(len(a) / VOICE_SR / slot, MAX_SPEEDUP)), True
            return job, a, False
        except Exception:
            return job, None, False

    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max(2, min(8, (os.cpu_count() or 4)))) as ex:
        results = list(ex.map(load, jobs))
    cursor = 0.0
    long_n = 0
    for (s, f, slot), a, was_sped in results:
        sped += was_sped
        if a is None or len(a) == 0:
            bad.append(f)
            continue
        rd = (pros.get(str(s["i"])) or {}).get("rel_db")
        if rd is not None:            # эх жүжигчний чангыг дуурайх
            g = 10 ** (max(-9.0, min(5.0, rd * 0.6)) / 20)
            a = np.clip(a.astype(np.float32) * g, -32768, 32767).astype(np.int16)
        # Үгийг ТАСЛАХГҮЙ: өмнөх мөр урт байвал энэ мөрийг бага зэрэг (≤0.6с) хойшлуулна
        at = s["start"]
        if cursor > at and cursor - at <= 0.6:
            at = cursor
        if len(a) / VOICE_SR > slot + 0.3:
            long_n += 1
        p0 = int(at * VOICE_SR)
        p1 = min(n, p0 + len(a))
        seg = track[p0:p1].astype(np.int32) + a[:p1 - p0]
        track[p0:p1] = np.clip(seg, -32768, 32767).astype(np.int16)
        cursor = at + len(a) / VOICE_SR + 0.05
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(VOICE_SR)
        w.writeframes(track.tobytes())
    log(f"      {sped} мөрийг багтаахын тулд хурдлуулсан."
        + (f" {long_n} мөр цагаасаа урт (засварлагч дээр улаанаар харагдана)." if long_n else ""))
    return out, bad


# ---------------------------------------------------------------- 7. салгах, холих, нэгтгэх
def separate(work, wav):
    nov = work / "demucs" / "htdemucs" / "audio" / "no_vocals.wav"
    if not nov.exists():
        log("• Эх яриаг хөгжим/чимээнээс салгаж байна (Demucs)...")
        log("      Видео картгүй компьютерт бүтэн кинонд 1–2 цаг болж магадгүй. Түр хүлээнэ үү.")
        args = ["--two-stems=vocals", "-n", "htdemucs", "-o", str(work / "demucs"), str(wav)]
        if FROZEN:
            try:
                import demucs.separate as _ds
            except Exception:
                raise RuntimeError("Энэ portable хувилбарт «Арилгах» горим ороогүй. «Намсгах» горимыг сонгоно уу.")
            _ds.main(args)
            rc = 0
        else:
            rc = subprocess.run([sys.executable, "-m", "demucs", *args]).returncode
        if rc != 0 or not nov.exists():
            raise RuntimeError("Demucs амжилтгүй. --mode duck гэж ажиллуулж болно.")
    return nov


def mix_and_mux(video, work, bg_wav, orig_wav, voice_wav, mode, out_path, keep_original=False,
                bg_gain=None, voice_gain=None):
    bg_gain = BG_GAIN if bg_gain is None else bg_gain
    voice_gain = VOICE_GAIN if voice_gain is None else voice_gain
    mixed = work / f"mixed_{mode}.m4a"
    log("• 7/7 Холиж, видеотой нэгтгэж байна...")
    if mode == "separate":
        flt = (f"[0:a]aformat=sample_rates=44100:channel_layouts=stereo,volume={bg_gain:.2f}[bg];"
               f"[1:a]aresample=44100,aformat=channel_layouts=stereo,volume={voice_gain:.2f}[v];"
               "[bg][v]amix=inputs=2:normalize=0:duration=first,alimiter=limit=0.95[out]")
        inputs = ["-i", str(bg_wav), "-i", str(voice_wav)]
    else:  # duck: эх дууг монгол яриа гарах үед намсгана
        flt = (f"[0:a]aformat=sample_rates=44100:channel_layouts=stereo,volume={bg_gain:.2f}[bg];"
               f"[1:a]aresample=44100,aformat=channel_layouts=stereo,volume={voice_gain:.2f},asplit=2[v][sc];"
               "[bg][sc]sidechaincompress=threshold=0.015:ratio=12:attack=15:release=350[duck];"
               "[duck][v]amix=inputs=2:normalize=0:duration=first,alimiter=limit=0.95[out]")
        inputs = ["-i", str(orig_wav), "-i", str(voice_wav)]
    run(["ffmpeg", "-y", *inputs, "-filter_complex", flt, "-map", "[out]",
         "-c:a", "aac", "-b:a", "192k", str(mixed)])
    cmd = ["ffmpeg", "-y", "-i", str(video), "-i", str(mixed), "-map", "0:v:0", "-map", "1:a:0"]
    if keep_original:
        cmd += ["-map", "0:a:0?"]
    cmd += ["-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
            "-metadata:s:a:0", "language=mon", "-metadata:s:a:0", "title=Монгол",
            "-disposition:a:0", "default"]
    if keep_original:
        cmd += ["-metadata:s:a:1", "title=Эх хэл", "-disposition:a:1", "0"]
    run(cmd + ["-movflags", "+faststart", str(out_path)])
    return out_path


# ---------------------------------------------------------------- үндсэн
def main():
    ap = argparse.ArgumentParser(description="Кино дубляж — англи/хятад -> монгол")
    ap.add_argument("video")
    ap.add_argument("--srt", help="Хадмал файл (заахгүй бол видеоны хажуугаас ижил нэртэйг хайна)")
    ap.add_argument("--lang", default="auto", help="Whisper-д: zh, en, auto")
    ap.add_argument("--mode", default="separate", choices=["separate", "duck"],
                    help="separate = эх яриаг бүрэн арилгана; duck = эх дууг намсгана (хурдан)")
    ap.add_argument("--start", type=float, default=None, help="Туршилт: хэдэн секундээс")
    ap.add_argument("--duration", type=float, default=None, help="Туршилт: хэдэн секунд")
    ap.add_argument("--whisper", default=None, choices=["small", "medium", "large-v3"],
                    help="Ярианаас текст гаргах загвар: small хурдан, medium нарийн")
    ap.add_argument("--engine", default="claude", choices=["claude", "gemini"],
                    help="Орчуулагч: claude эсвэл gemini")
    ap.add_argument("--model", default=None, help="Загварын нэр (заавал биш)")
    ap.add_argument("--bg-volume", type=int, default=None, help="Ард дууны чанга, %% (0–150)")
    ap.add_argument("--voice-volume", type=int, default=None, help="Монгол ярианы чанга, %% (50–200)")
    ap.add_argument("--no-prosody", action="store_true", help="Эх ярианы өнгө аясыг дуурайхгүй")
    ap.add_argument("--keep-original", action="store_true",
                    help="Эх хэлний дууг 2-р зам болгон хадгалах")
    ap.add_argument("--review", action="store_true",
                    help="Орчуулсны дараа зогсоно — шалгаад дахин ажиллуулна")
    a = ap.parse_args()

    video = Path(a.video).resolve()
    if not video.exists():
        sys.exit(f"Файл олдсонгүй: {video}")
    srt = Path(a.srt).resolve() if a.srt else None
    if srt and (srt.name in ("mongol.srt", "clip.srt") or srt.parent.name.endswith(("_dub", "_dub_test"))):
        log(f"Анхаар: {srt.name} бол программын өөрийн гаргасан файл тул хадмал болгож ашиглахгүй.")
        srt = None
    if not srt:
        for cand in (video.with_suffix(".srt"), video.with_suffix(".en.srt"), video.with_suffix(".zh.srt")):
            if cand.exists():
                srt = cand
                break

    test = a.start is not None or a.duration is not None
    work = video.parent / (video.stem + ("_dub_test" if test else "_dub"))
    work.mkdir(exist_ok=True)
    log(f"Кино: {video.name}\nАжлын хавтас: {work}")

    if not has_audio(video):
        raise RuntimeError(f"{video.name} файлд дуу алга. YouTube-ээс татсан \"videoplayback\" "
                           "файл ихэвчлэн зөвхөн дүрстэй байдаг — дуутай бүтэн файл татна уу.")
    if test:
        video, srt = make_clip(video, srt, work, a.start or 0, a.duration or 600)

    wav = extract_audio(video, work)
    total = media_duration(wav)
    segs = get_segments(work, wav, srt, a.lang, a.whisper)
    pros = {} if a.no_prosody else analyze_prosody(work, wav, segs)
    tr = translate(work, segs, a.engine, a.model, pros)

    log("• 4/7 Дүрүүдэд хоолой оноож байна...")
    chars = assign_voices(work, segs, tr, pros)
    for name, c in list(chars.items())[:15]:
        log(f"      {name:<16} {c['lines']:>4} мөр  ->  {c['voice']}  ({VOICES[c['voice']][3]})")
    if len(chars) > 15:
        log(f"      ... нийт {len(chars)} дүр")

    for s in segs:
        s["mn"] = tr.get(str(s["i"]), {}).get("mn", "")
    tag = "" if a.engine == "claude" else f"_{a.engine}"
    write_srt(work / f"mongol{tag}.srt", segs, "mn")

    if a.review and not (work / "review_done").exists():
        (work / "review_done").write_text("1")
        log("\nОрчуулга бэлэн. Шалгаад (translated.json, characters.json), дахин ажиллуулна уу.")
        return

    for attempt in range(3):
        make_tts(work, segs, tr, chars, pros)
        voice, bad = build_voice_track(work, segs, tr, chars, total, pros)
        if not bad:
            break
        log(f"      {len(bad)} мөрийн дуу эвдэрсэн байна — дахин үүсгэж байна...")
        for f in bad:
            try:
                f.unlink()
            except OSError:
                pass
    else:
        log(f"      Анхаар: {len(bad)} мөр дуугүй үлдлээ.")
    bg = separate(work, wav) if a.mode == "separate" else None
    suffix = f"_MN{tag}_test.mp4" if test else f"_MN{tag}.mp4"
    out = Path(a.video).resolve().parent / (Path(a.video).stem + suffix)
    mix_and_mux(video, work, bg, wav, voice, a.mode, out, a.keep_original,
                None if a.bg_volume is None else a.bg_volume / 100,
                None if a.voice_volume is None else a.voice_volume / 100)
    log(f"\n✔ Бэлэн: {out}\n  Монгол хадмал: {work / f'mongol{tag}.srt'}")


def cli():
    try:
        main()
    except KeyboardInterrupt:
        log("\nЗогсоолоо. Дахин ажиллуулахад үргэлжилнэ.")
    except Exception as e:
        log(f"\n✖ Алдаа: {e}")
        sys.exit(1)


if __name__ == "__main__":
    cli()
