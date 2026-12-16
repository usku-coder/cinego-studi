# -*- coding: utf-8 -*-
"""
CineGo хэрэгслүүд: трейлер огтлох, постер/брошур гаргах, кинонд лого нэмэх.

  python cinego_tools.py trailer --video V --length 60 --aspect 9:16 [--logo L] [--endcard ...]
  python cinego_tools.py poster  --video V --size 4:5 --title "..." [--logo L]
  python cinego_tools.py logo    --video V --logo L
"""

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageStat

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

ACCENT = (228, 87, 46)

# Windows: ffmpeg зэрэг дэд программууд хар цонх нээхгүй байх
if sys.platform == "win32":
    _popen_init = subprocess.Popen.__init__

    def _quiet_init(self, *a, **k):
        k.setdefault("creationflags", 0x08000000)  # CREATE_NO_WINDOW
        _popen_init(self, *a, **k)

    subprocess.Popen.__init__ = _quiet_init
WIN = sys.platform == "win32"
NOWIN = {"creationflags": 0x08000000} if WIN else {}


def log(m):
    print(m, flush=True)


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, **NOWIN)
    if r.returncode != 0:
        raise RuntimeError("ffmpeg алдаа:\n" + r.stderr.decode("utf-8", "ignore")[-1500:])
    return r


def run_progress(cmd, total):
    """ffmpeg-ийг явцтай нь ажиллуулна (0–100)."""
    p = subprocess.Popen(cmd[:1] + ["-progress", "pipe:1", "-nostats"] + cmd[1:],
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, **NOWIN)
    last = -1
    err = []
    import threading
    threading.Thread(target=lambda: err.extend(p.stderr.readlines()), daemon=True).start()
    for line in p.stdout:
        line = line.decode("utf-8", "ignore").strip()
        if line.startswith("out_time_us=") or line.startswith("out_time_ms="):
            try:
                t = int(line.split("=")[1]) / 1e6
            except ValueError:
                continue
            pct = min(99, int(t / max(total, 1) * 100))
            if pct != last:
                last = pct
                log(f"      {pct}/100")
    if p.wait() != 0:
        raise RuntimeError("ffmpeg алдаа:\n" + b"".join(err).decode("utf-8", "ignore")[-1500:])


def probe(video):
    r = run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type,width,height",
             "-of", "default=nw=1", str(video)]).stdout.decode()
    d, w, h, audio = 0.0, 1920, 1080, False
    for line in r.splitlines():
        k, _, v = line.partition("=")
        if k == "duration":
            try: d = float(v)
            except ValueError: pass
        elif k == "width" and v.isdigit():
            w = int(v)
        elif k == "height" and v.isdigit():
            h = int(v)
        elif k == "codec_type" and v == "audio":
            audio = True
    return d, w, h, audio


# ---------------------------------------------------------------- фонт
def find_font(bold=False):
    cands = (["C:/Windows/Fonts/segoeuib.ttf", "C:/Windows/Fonts/arialbd.ttf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"] if bold else
             ["C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/arial.ttf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"])
    for c in cands:
        if os.path.exists(c):
            return c
    return None


def F(size, bold=False):
    p = find_font(bold)
    return ImageFont.truetype(p, size) if p else ImageFont.load_default()


def fit_lines(draw, text, max_w, start, bold=True, max_lines=2, min_size=24):
    """Текстийг max_w өргөнд max_lines мөрөнд багтаах хамгийн том фонт."""
    size = start
    while size >= min_size:
        f = F(size, bold)
        words, lines, cur = text.split(), [], ""
        for w in words:
            t = (cur + " " + w).strip()
            if draw.textlength(t, font=f) <= max_w or not cur:
                cur = t
            else:
                lines.append(cur); cur = w
        if cur:
            lines.append(cur)
        if len(lines) <= max_lines and all(draw.textlength(l, font=f) <= max_w for l in lines):
            return f, lines
        size -= 4
    return F(min_size, bold), [text]


# ---------------------------------------------------------------- кадрууд
def grab_frames(video, n=16, lo=0.10, hi=0.85):
    d, *_ = probe(video)
    tmp = Path(tempfile.mkdtemp(prefix="cinego_"))
    frames = []
    for k in range(n):
        t = d * (lo + (hi - lo) * (k + 0.5) / n)
        f = tmp / f"f{k:02d}.jpg"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", str(video),
                        "-frames:v", "1", "-q:v", "2", str(f)], **NOWIN)
        if f.exists() and f.stat().st_size > 2000:
            frames.append(Image.open(f).convert("RGB"))
    if not frames:
        raise RuntimeError("Видеоноос кадр авч чадсангүй.")
    return frames


def score(img):
    small = img.resize((160, 90))
    st = ImageStat.Stat(small.convert("L"))
    mean, std = st.mean[0], st.stddev[0]
    edges = ImageStat.Stat(small.convert("L").filter(ImageFilter.FIND_EDGES)).mean[0]
    sat = ImageStat.Stat(small.convert("HSV")).mean[1]
    bright_ok = 1.0 - min(1.0, abs(mean - 115) / 115)
    return std * 1.0 + edges * 2.0 + sat * 0.3 + bright_ok * 40


def cover(img, w, h):
    s = max(w / img.width, h / img.height)
    im = img.resize((int(img.width * s + 1), int(img.height * s + 1)), Image.LANCZOS)
    x, y = (im.width - w) // 2, (im.height - h) // 2
    return im.crop((x, y, x + w, y + h))


def rounded(img, r):
    m = Image.new("L", img.size, 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, *img.size), r, fill=255)
    out = img.convert("RGBA"); out.putalpha(m)
    return out


def gradient(w, h, top_alpha, bot_alpha, start=0.0):
    a = np.zeros((h, 1), np.float32)
    y = np.linspace(0, 1, h)[:, None]
    t = np.clip((y - start) / max(1e-6, 1 - start), 0, 1)
    a = top_alpha + (bot_alpha - top_alpha) * (t ** 0.8)
    a = np.repeat((a * 255).astype(np.uint8), w, axis=1)
    g = Image.new("RGBA", (w, h), (10, 10, 14, 0))
    g.putalpha(Image.fromarray(a, "L"))
    return g


def paste_logo(canvas, logo_path, x, y, width, anchor="lt"):
    if not logo_path or not os.path.exists(logo_path):
        return 0
    lg = Image.open(logo_path).convert("RGBA")
    s = width / lg.width
    lg = lg.resize((int(lg.width * s), int(lg.height * s)), Image.LANCZOS)
    if anchor[0] == "r":
        x -= lg.width
    if anchor[1] == "b":
        y -= lg.height
    canvas.alpha_composite(lg, (int(x), int(y)))
    return lg.height


# ---------------------------------------------------------------- постер
def render_poster(frames, W, H, title, subtitle="", price="", contact="", logo=None,
                  brand="CineGo", badge="МОНГОЛ ХЭЛЭЭР"):
    ranked = sorted(frames, key=score, reverse=True)
    hero = ranked[0]
    canvas = cover(hero, W, H).convert("RGBA")
    d = ImageDraw.Draw(canvas)
    u = min(W, H) / 1080  # нэгж

    if W > H * 1.2:                               # ---- хэвтээ (трейлерийн төгсгөл)
        g = np.linspace(0.92, 0.15, W)[None, :].repeat(H, 0)
        ov = Image.new("RGBA", (W, H), (8, 8, 12, 0)); ov.putalpha(Image.fromarray((g * 255).astype(np.uint8)))
        canvas.alpha_composite(ov)
        d = ImageDraw.Draw(canvas)
        x, y = int(90 * u), int(80 * u)
        h = paste_logo(canvas, logo, x, y, 220 * u)
        if not h:
            d.text((x, y), brand, font=F(int(46 * u), True), fill=ACCENT)
        maxw = W * 0.55
        y = int(H * 0.36)
        bf = F(int(30 * u), True)
        bw = d.textlength(badge, font=bf)
        d.rounded_rectangle((x, y, x + bw + 40 * u, y + 56 * u), 10 * u, fill=ACCENT)
        d.text((x + 20 * u, y + 28 * u), badge, font=bf, fill="white", anchor="lm")
        y += 80 * u
        tf, lines = fit_lines(d, title, maxw, int(110 * u))
        for l in lines:
            d.text((x, y), l, font=tf, fill="white"); y += tf.size * 1.12
        if subtitle:
            d.text((x, y + 6 * u), subtitle, font=F(int(34 * u)), fill=(200, 204, 214)); y += 60 * u
        if price:
            d.text((x, y + 30 * u), price, font=F(int(64 * u), True), fill=ACCENT); y += 100 * u
        if contact:
            d.text((x, y + 20 * u), contact, font=F(int(32 * u)), fill="white")
        return canvas.convert("RGB")

    # ---- босоо / дөрвөлжин
    canvas.alpha_composite(gradient(W, H, 0.0, 0.97, start=0.22))
    canvas.alpha_composite(gradient(W, int(H * 0.18), 0.55, 0.0))
    d = ImageDraw.Draw(canvas)
    pad = int(64 * u)
    h = paste_logo(canvas, logo, pad, pad, 200 * u)
    if not h:
        d.text((pad, pad), brand, font=F(int(48 * u), True), fill=ACCENT)

    tall = H / W >= 1.2
    strip_h = int(W * 0.19) if tall else 0
    y_bottom = H - pad
    # доод мөр: үнэ + холбоо
    if contact:
        cf = F(int(34 * u))
        d.text((pad, y_bottom), contact, font=cf, fill=(215, 218, 226), anchor="ls")
        y_bottom -= int(56 * u)
    if price:
        pf = F(int(72 * u), True)
        d.text((pad, y_bottom), price, font=pf, fill=ACCENT, anchor="ls")
        y_bottom -= int(100 * u)
    # кадрын тууз
    if tall and len(ranked) >= 4:
        gap = int(16 * u)
        tw = (W - 2 * pad - 2 * gap) // 3
        ty = y_bottom - strip_h
        for k, im in enumerate(ranked[1:4]):
            th = rounded(cover(im, tw, strip_h), int(14 * u))
            canvas.alpha_composite(th, (pad + k * (tw + gap), ty))
        y_bottom = ty - int(36 * u)
        d = ImageDraw.Draw(canvas)
    # дэд гарчиг
    if subtitle:
        sf = F(int(36 * u))
        d.text((pad, y_bottom), subtitle, font=sf, fill=(200, 204, 214), anchor="ls")
        y_bottom -= int(58 * u)
    # гарчиг
    tf, lines = fit_lines(d, title, W - 2 * pad, int(120 * u), max_lines=3)
    for l in reversed(lines):
        d.text((pad, y_bottom), l, font=tf, fill="white", anchor="ls")
        y_bottom -= int(tf.size * 1.08)
    # тэмдэг
    bf = F(int(30 * u), True)
    bw = d.textlength(badge, font=bf)
    by = y_bottom - int(70 * u)
    d.rounded_rectangle((pad, by, pad + bw + 44 * u, by + 58 * u), 12 * u, fill=ACCENT)
    d.text((pad + 22 * u, by + 29 * u), badge, font=bf, fill="white", anchor="lm")
    return canvas.convert("RGB")


SIZES = {"4:5": (1080, 1350), "9:16": (1080, 1920), "1:1": (1080, 1080), "16:9": (1920, 1080)}


def cmd_poster(a):
    log("• 1/2 Киноноос шилдэг кадруудыг сонгож байна...")
    frames = grab_frames(a.video)
    log("• 2/2 Постер зурж байна...")
    W, H = SIZES[a.size]
    img = render_poster(frames, W, H, a.title or Path(a.video).stem, a.subtitle, a.price,
                        a.contact, a.logo, a.brand)
    out = Path(a.out or Path(a.video).with_name(Path(a.video).stem + f"_poster_{a.size.replace(':','x')}.png"))
    img.save(out)
    log(f"\n✔ Бэлэн: {out}")


# ---------------------------------------------------------------- Gemini Nano Banana постер
AI_MODELS = [m for m in (os.environ.get("KINO_IMAGE_MODEL"), "gemini-nano-banana-3",
                         "gemini-3.1-flash-image", "gemini-2.5-flash-image") if m]


def _here():
    return Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent


def gemini_key():
    k = os.environ.get("GEMINI_API_KEY")
    if k:
        return k.strip()
    p = _here() / "gemini_key.txt"
    if p.exists():
        raw = p.read_bytes()
        for enc in ("utf-8-sig", "utf-16"):
            try:
                k = "".join(raw.decode(enc).replace("\x00", "").split())
                if len(k) > 20 and k.isascii():
                    return k
            except UnicodeDecodeError:
                pass
    raise RuntimeError("Gemini API түлхүүр алга. Дубляж цэсэнд Gemini-г сонгоод түлхүүрээ хадгална уу.")


def nano_banana(prompt, images, aspect):
    import base64, io as _io, json, urllib.error, urllib.request
    key = gemini_key()
    parts = [{"text": prompt}]
    for im in images:
        b = _io.BytesIO()
        im.convert("RGB").save(b, "JPEG", quality=88)
        parts.append({"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(b.getvalue()).decode()}})
    body = json.dumps({"contents": [{"role": "user", "parts": parts}],
                       "generationConfig": {"responseModalities": ["IMAGE", "TEXT"],
                                            "imageConfig": {"aspectRatio": aspect}}}).encode("utf-8")
    last = ""
    for model in AI_MODELS:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json",
                                                               "x-goog-api-key": key})
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                data = json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            msg = e.read().decode("utf-8", "ignore")[:400]
            if e.code == 404:
                last = f"{model}: олдсонгүй"
                continue
            if e.code == 429 or "free" in msg.lower() or "billing" in msg.lower() or "quota" in msg.lower():
                raise RuntimeError("Gemini зураг үүсгэх нь төлбөртэй (үнэгүй хязгаарт ордоггүй). "
                                   "aistudio.google.com → Billing-ийг идэвхжүүлнэ үү.\n" + msg[:200])
            raise RuntimeError(f"Gemini алдаа {e.code}: {msg}")
        for c in data.get("candidates", []):
            for part in c.get("content", {}).get("parts", []):
                inl = part.get("inline_data") or part.get("inlineData")
                if inl and inl.get("data"):
                    log(f"      Загвар: {model}")
                    return Image.open(_io.BytesIO(base64.b64decode(inl["data"]))).convert("RGB")
        last = f"{model}: зураг буцаасангүй ({str(data)[:200]})"
    raise RuntimeError("Gemini зураг үүсгэсэнгүй. " + last)


def cmd_aiposter(a):
    log("• 1/3 Киноноос шилдэг кадруудыг сонгож байна...")
    frames = sorted(grab_frames(a.video, n=14), key=score, reverse=True)[:3]
    for f in frames:
        f.thumbnail((1024, 1024))
    W, H = SIZES[a.size]
    title = a.title or Path(a.video).stem
    style = (a.prompt or "").strip()
    log("• 2/3 Gemini Nano Banana постер зурж байна (~$0.04)...")
    if a.text_mode == "ai":
        prompt = (f"Design a professional cinematic movie poster, aspect ratio {a.size}. Use the attached film stills "
                  f"as reference for the characters, setting, colours and mood (keep the actors recognisable). "
                  f"Write this text exactly, in Mongolian Cyrillic, spelled letter-for-letter: title «{title}»"
                  + (f", tagline «{a.subtitle}»" if a.subtitle else "")
                  + ", a badge «МОНГОЛ ХЭЛЭЭР»"
                  + (f", price «{a.price}»" if a.price else "")
                  + (f", small footer «{a.contact}»" if a.contact else "")
                  + ". Bold, readable typography; high-end streaming-service key art."
                  + (f" Style: {style}." if style else ""))
    else:
        prompt = (f"Create cinematic movie key art, aspect ratio {a.size}, using the attached film stills as reference "
                  f"for the characters, setting, colours and mood (keep the actors recognisable). Dramatic lighting, "
                  f"rich detail, high-end streaming-service poster look. Leave the lower 40% darker and calm for a title. "
                  f"IMPORTANT: no text, no letters, no logos anywhere in the image."
                  + (f" Style: {style}." if style else ""))
    img = nano_banana(prompt, frames, a.size)
    log("• 3/3 Эцсийн постерыг бэлдэж байна...")
    if a.text_mode == "ai":
        img = cover(img, W, H).convert("RGBA")
        u = min(W, H) / 1080
        paste_logo(img, a.logo, 64 * u, 64 * u, 200 * u)
        img = img.convert("RGB")
    else:
        img = render_poster([img], W, H, title, a.subtitle, a.price, a.contact, a.logo, a.brand)
    v = Path(a.video)
    k = 1
    out = Path(a.out) if a.out else v.with_name(f"{v.stem}_poster_ai_{a.size.replace(':', 'x')}.png")
    while not a.out and out.exists():
        k += 1
        out = v.with_name(f"{v.stem}_poster_ai_{a.size.replace(':', 'x')}_{k}.png")
    img.save(out)
    log(f"\n✔ Бэлэн: {out}")


# ---------------------------------------------------------------- трейлер
def loudness(video, d):
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-vn", "-map", "0:a:0",
                        "-ac", "1", "-ar", "8000", "-f", "s16le", "-"], capture_output=True, **NOWIN)
    a = np.frombuffer(r.stdout, np.int16).astype(np.float32)
    n = int(len(a) // 8000)
    if n < 5:
        return np.ones(max(1, int(d)))
    rms = np.sqrt((a[:n * 8000].reshape(n, 8000) ** 2).mean(1) + 1)
    return np.convolve(rms, np.ones(3) / 3, mode="same")


def logo_filter(src, logo_idx, W, H, size, opacity, pos, out, until=None, lx=None, ly=None):
    lw = int(W * size)
    m = int(min(W, H) * 0.035)
    if pos == "xy" and lx is not None and ly is not None:
        x, y = f"{int(W * lx)}", f"{int(H * ly)}"
    else:
        x = {"tl": f"{m}", "bl": f"{m}", "tr": f"W-w-{m}", "br": f"W-w-{m}"}.get(pos, f"W-w-{m}")
        y = {"tl": f"{m}", "tr": f"{m}", "bl": f"H-h-{m}", "br": f"H-h-{m}"}.get(pos, f"{m}")
    return (f"[{logo_idx}:v]scale={lw}:-1,format=rgba,colorchannelmixer=aa={opacity:.2f}[lg];"
            f"[{src}][lg]overlay={x}:{y}:format=auto" + (f":enable='lt(t,{until:.2f})'" if until else "") + f"[{out}]")


def fit_filter(i, W, H):
    return (f"[{i}:v]split=2[b{i}][f{i}];"
            f"[b{i}]scale={W//4}:{H//4}:force_original_aspect_ratio=increase,crop={W//4}:{H//4},"
            f"boxblur=8:2,scale={W}:{H}[bb{i}];"
            f"[f{i}]scale={W}:{H}:force_original_aspect_ratio=decrease[ff{i}];"
            f"[bb{i}][ff{i}]overlay=(W-w)/2:(H-h)/2,setsar=1,fps=30,format=yuv420p")


def cmd_trailer(a):
    d, vw, vh, has_a = probe(a.video)
    if d < 20:
        raise RuntimeError("Видео хэт богино байна.")
    W, H = SIZES[a.aspect]
    L = float(a.length)
    end = 4.0 if a.endcard else 0.0
    body = max(8.0, L - end)
    c = 2.5 if L <= 30 else (3.0 if L <= 60 else 4.0)
    n = max(3, int(round(body / c)))
    c = body / n
    log(f"• 1/3 Киноны хамгийн хүчтэй {n} мөчийг хайж байна...")
    lo, hi = d * 0.05, d * 0.85      # төгсгөлийг нь (spoiler) оруулахгүй
    lv = loudness(a.video, d) if has_a else np.ones(int(d))
    starts = []
    for k in range(n):
        b0, b1 = lo + (hi - lo) * k / n, lo + (hi - lo) * (k + 1) / n - c
        s0, s1 = int(b0), max(int(b0) + 1, int(b1))
        seg = lv[s0:min(s1, len(lv))]
        peak = s0 + int(np.argmax(seg)) if len(seg) else s0
        starts.append(max(b0, min(b1, peak - c * 0.4)))

    tmp = Path(tempfile.mkdtemp(prefix="cinego_"))
    inputs, flt, cat = [], [], ""
    fd = min(0.25, c / 4)
    for i, s in enumerate(starts):
        inputs += ["-ss", f"{s:.2f}", "-t", f"{c:.2f}", "-i", str(a.video)]
        flt.append(fit_filter(i, W, H) +
                   f",fade=in:st=0:d={fd},fade=out:st={c - fd:.2f}:d={fd}[v{i}]")
        if has_a:
            flt.append(f"[{i}:a:0]aformat=sample_rates=44100:channel_layouts=stereo,"
                       f"afade=in:st=0:d={fd},afade=out:st={c - fd:.2f}:d={fd},"
                       f"apad,atrim=0:{c:.2f}[a{i}]")
        else:
            flt.append(f"anullsrc=r=44100:cl=stereo,atrim=0:{c:.2f}[a{i}]")
        cat += f"[v{i}][a{i}]"
    k = len(starts)
    if end:
        log("• 2/3 Төгсгөлийн зургийг бэлдэж байна...")
        frames = grab_frames(a.video, n=10)
        card = render_poster(frames, W, H, a.title or Path(a.video).stem, a.subtitle,
                             a.price, a.contact, a.logo, a.brand)
        cp = tmp / "end.png"; card.save(cp)
        inputs += ["-loop", "1", "-t", f"{end}", "-i", str(cp)]
        flt.append(f"[{k}:v]scale={W}:{H},setsar=1,fps=30,format=yuv420p,fade=in:st=0:d=0.4[v{k}]")
        flt.append(f"anullsrc=r=44100:cl=stereo,atrim=0:{end}[a{k}]")
        cat += f"[v{k}][a{k}]"
        k += 1
    flt.append(f"{cat}concat=n={k}:v=1:a=1[cv][ca]")
    vout = "cv"
    if a.logo and os.path.exists(a.logo):
        inputs += ["-i", a.logo]
        flt.append(logo_filter("cv", k, W, H, a.logo_size, a.opacity, a.pos, "lv",
                               until=body if end else None, lx=a.lx, ly=a.ly))
        vout = "lv"
    out = Path(a.out or Path(a.video).with_name(
        Path(a.video).stem + f"_trailer_{int(L)}s_{a.aspect.replace(':','x')}.mp4"))
    log("• 3/3 Трейлерийг бүтээж байна...")
    run_progress(["ffmpeg", "-y", *inputs, "-filter_complex", ";".join(flt),
                  "-map", f"[{vout}]", "-map", "[ca]", "-c:v", "libx264", "-preset", "veryfast",
                  "-crf", "20", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(out)],
                 body + end)
    log(f"\n✔ Бэлэн: {out}")


# ---------------------------------------------------------------- кинонд лого
def cmd_logo(a):
    if not a.logo or not os.path.exists(a.logo):
        raise RuntimeError("Лого файл сонгоогүй байна.")
    d, W, H, _ = probe(a.video)
    out = Path(a.out or Path(a.video).with_name(Path(a.video).stem + "_logo.mp4"))
    log(f"• 1/1 Бүх кинонд лого нэмж байна ({d/60:.0f} мин). Видео картгүй компьютерт удаан ажиллана...")
    flt = logo_filter("0:v", 1, W, H, a.logo_size, a.opacity, a.pos, "v", lx=a.lx, ly=a.ly)
    run_progress(["ffmpeg", "-y", "-i", str(a.video), "-i", a.logo, "-filter_complex", flt,
                  "-map", "[v]", "-map", "0:a?", "-c:v", "libx264", "-preset", "veryfast",
                  "-crf", "21", "-c:a", "copy", "-movflags", "+faststart", str(out)], d)
    log(f"\n✔ Бэлэн: {out}")


# ---------------------------------------------------------------- YouTube-ээс татах
def _ensure_ytdlp(upgrade=False):
    try:
        if upgrade:
            raise ImportError
        import yt_dlp  # noqa
        return True
    except ImportError:
        if getattr(sys, "frozen", False):
            return not upgrade
        log("      yt-dlp " + ("шинэчилж" if upgrade else "суулгаж") + " байна...")
        r = subprocess.run([sys.executable, "-m", "pip", "install", "-U", "--quiet", "yt-dlp"],
                           capture_output=True, **NOWIN)
        if r.returncode != 0:
            return False
        import importlib
        for m in [k for k in sys.modules if k.startswith("yt_dlp")]:
            del sys.modules[m]
        importlib.invalidate_caches()
        return True


def _ensure_pkg(mod, pkg):
    try:
        __import__(mod)
        return True
    except ImportError:
        if getattr(sys, "frozen", False):
            return False
        log(f"      {pkg} суулгаж байна, нэг удаа...")
        r = subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", pkg], capture_output=True, **NOWIN)
        import importlib
        importlib.invalidate_caches()
        return r.returncode == 0


def parse_tg(url):
    """t.me/<суваг>/<id>  эсвэл  t.me/c/<дотоод id>/<id>  (хаалттай)."""
    import re as _re
    m = _re.search(r"t\.me/(?:s/)?c/(\d+)/(?:\d+/)?(\d+)", url)
    if m:
        return int("-100" + m.group(1)), int(m.group(2)), True
    m = _re.search(r"t\.me/(?:s/)?([A-Za-z0-9_]{4,})/(\d+)", url)
    if m:
        return m.group(1), int(m.group(2)), False
    return None


def download_telegram(url, out_dir):
    tg = parse_tg(url)
    if not tg:
        raise RuntimeError("Telegram холбоос танигдсангүй. Жишээ: https://t.me/сувгийн_нэр/123")
    peer, mid, private = tg
    cfg_p, sess = _here() / "telegram.json", _here() / "telegram"
    if not cfg_p.exists() or not Path(str(sess) + ".session").exists():
        raise RuntimeError("Telegram-аар нэвтрээгүй байна. «Татах» цэсний «Telegram нэвтрэх» товчийг дарна уу.")
    if not _ensure_pkg("telethon", "telethon"):
        raise RuntimeError("Telethon суулгаж чадсангүй.")
    import json, asyncio
    from telethon.sync import TelegramClient
    cfg = json.loads(cfg_p.read_text(encoding="utf-8"))
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    client = TelegramClient(str(sess), int(cfg["api_id"]), cfg["api_hash"], loop=loop)
    client.connect()
    try:
        if not client.is_user_authorized():
            raise RuntimeError("Telegram-ын нэвтрэлт хүчингүй болсон — дахин нэвтэрнэ үү.")
        msg = client.get_messages(peer, ids=mid)
        if not msg or not msg.media:
            raise RuntimeError("Тэр мессежид видео алга (эсвэл та тэр сувагт нэгдээгүй).")
        name = (getattr(msg.file, "name", None) or f"telegram_{str(peer).lstrip('-')}_{mid}{msg.file.ext or '.mp4'}")
        name = "".join(c for c in name if c not in '<>:"/\\|?*').strip() or f"telegram_{mid}.mp4"
        target = Path(out_dir) / name
        size = msg.file.size or 0
        log(f"      {name}  ·  {size / 1e9:.2f} GB" if size > 1e9 else f"      {name}  ·  {size / 1e6:.0f} MB")
        last = [-1]

        def prog(cur, tot):
            pct = int(cur * 100 / (tot or 1))
            if pct != last[0]:
                last[0] = pct
                log(f"      {min(pct, 99)}/100")
        path = client.download_media(msg, file=str(target), progress_callback=prog)
        cap = (msg.message or "").strip()
        return Path(path), cap
    finally:
        client.disconnect()


def cmd_download(a):
    out_dir0 = Path(a.out_dir or (Path.home() / "Downloads" / "CineGo"))
    if "t.me/" in a.url or "telegram.me/" in a.url:
        out_dir0.mkdir(parents=True, exist_ok=True)
        log("• 1/2 Telegram-аас татаж байна...")
        path, cap = None, ""
        tg = parse_tg(a.url)
        if tg and not tg[2] and _ensure_ytdlp():
            try:                                            # нээлттэй суваг — нэвтрэлтгүй оролдоно
                import yt_dlp
                with yt_dlp.YoutubeDL({"outtmpl": str(out_dir0 / "%(title).80s [tg%(id)s].%(ext)s"),
                                       "quiet": True, "no_warnings": True, "windowsfilenames": True}) as y:
                    info = y.extract_info(a.url, download=True)
                    path = Path(y.prepare_filename(info))
            except Exception:
                path = None
        if path is None or not path.exists():
            path, cap = download_telegram(a.url, out_dir0)
        if path.suffix.lower() != ".mp4":
            log("      MP4 болгож байна...")
            mp4 = path.with_suffix(".mp4")
            run(["ffmpeg", "-y", "-i", str(path), "-c", "copy", "-movflags", "+faststart", str(mp4)])
            path.unlink(missing_ok=True)
            path = mp4
        log("• 2/2 Бэлэн." + (f"  Тайлбар: {cap[:80]}" if cap else ""))
        log(f"\n✔ Бэлэн: {path}")
        return
    if not _ensure_ytdlp():
        raise RuntimeError("yt-dlp суулгаж чадсангүй (интернэт?)")
    out_dir = Path(a.out_dir or (Path.home() / "Downloads" / "CineGo"))
    out_dir.mkdir(parents=True, exist_ok=True)
    h = int(a.quality)
    last = [-1]

    def hook(d):
        if d.get("status") == "downloading":
            tot = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            if tot:
                pct = int(d.get("downloaded_bytes", 0) * 100 / tot)
                if pct != last[0]:
                    last[0] = pct
                    log(f"      {min(pct, 99)}/100")
        elif d.get("status") == "finished":
            log("      Татаж дууслаа, нэгтгэж байна...")

    opts = {
        "format": f"bv*[height<={h}][ext=mp4]+ba[ext=m4a]/bv*[height<={h}]+ba/b[height<={h}]/b",
        "merge_output_format": "mp4",
        "outtmpl": str(out_dir / "%(title).90s [%(id)s].%(ext)s"),
        "windowsfilenames": True,
        "noplaylist": True,
        "progress_hooks": [hook],
        "quiet": True, "no_warnings": True, "noprogress": True,
    }
    if a.subs:
        opts.update({"writesubtitles": True, "writeautomaticsub": a.auto_subs,
                     "subtitleslangs": ["en", "en-US", "en-GB", "zh-Hans", "zh-Hant", "zh", "zh-CN", "zh-TW"],
                     "postprocessors": [{"key": "FFmpegSubtitlesConvertor", "format": "srt"}]})

    def run_once():
        import yt_dlp
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(a.url, download=True)
            return info, Path(ydl.prepare_filename(info)).with_suffix(".mp4")

    log("• 1/2 Видеоны мэдээлэл авч, татаж байна...")
    try:
        info, path = run_once()
    except Exception as e:
        msg = str(e)
        if not getattr(sys, "frozen", False) and _ensure_ytdlp(upgrade=True):
            log("      Алдаа гарсан тул yt-dlp-ийг шинэчлээд дахин оролдож байна...")
            try:
                info, path = run_once()
            except Exception as e2:
                raise RuntimeError(f"Татаж чадсангүй: {str(e2)[:300]}")
        else:
            raise RuntimeError(f"Татаж чадсангүй: {msg[:300]}")
    if not path.exists():
        cand = sorted(out_dir.glob(f"*[{info.get('id')}]*.mp4"), key=lambda p_: p_.stat().st_mtime)
        if cand:
            path = cand[-1]
    log("• 2/2 Хадмал шалгаж байна...")
    subs = sorted(path.parent.glob(glob_escape(path.stem) + ".*.srt"))
    if subs:
        pref = ["zh-Hans", "zh", "zh-CN", "zh-Hant", "zh-TW", "en", "en-US", "en-GB"] if a.prefer_zh else \
               ["en", "en-US", "en-GB", "zh-Hans", "zh", "zh-CN", "zh-Hant", "zh-TW"]
        subs.sort(key=lambda p_: next((i for i, l in enumerate(pref) if p_.name.endswith(f".{l}.srt")), 99))
        main_srt = path.with_suffix(".srt")
        main_srt.write_bytes(subs[0].read_bytes())
        log(f"      Хадмал олдлоо: {subs[0].name.split('.')[-2]} — дубляжид автоматаар ашиглагдана.")
    else:
        log("      Хадмал олдсонгүй — дубляжийн үед ярианаас нь сонсож бичнэ.")
    d = info.get("duration") or 0
    log(f"      {info.get('title', '')}  ·  {int(d // 60)}:{int(d % 60):02d}")
    log(f"\n✔ Бэлэн: {path}")


def glob_escape(s):
    return "".join("[" + c + "]" if c in "[]*?" else c for c in s)


# ---------------------------------------------------------------- шатаасан хадмал унших (OCR)
def _ocr_engine():
    try:
        from rapidocr_onnxruntime import RapidOCR
        eng = RapidOCR()
        return lambda img: [t[1] for t in (eng(img)[0] or []) if len(t) > 2 and t[2] > 0.5]
    except ImportError:
        pass
    try:
        from rapidocr import RapidOCR
        eng = RapidOCR()
        return lambda img: [t for t, sc in zip(eng(img).txts or [], eng(img).scores or []) if sc > 0.5]
    except ImportError:
        pass
    if getattr(sys, "frozen", False):
        raise RuntimeError("OCR хэрэгсэл энэ хувилбарт алга.")
    log("      OCR хэрэгсэл (RapidOCR) суулгаж байна, нэг удаа...")
    r = subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "rapidocr_onnxruntime"],
                       capture_output=True, **NOWIN)
    if r.returncode != 0:
        raise RuntimeError("RapidOCR суулгаж чадсангүй (интернэт?)")
    import importlib
    importlib.invalidate_caches()
    from rapidocr_onnxruntime import RapidOCR
    eng = RapidOCR()
    return lambda img: [t[1] for t in (eng(img)[0] or []) if len(t) > 2 and t[2] > 0.5]


def _text_mask(g):
    """Хадмал шиг (тод үсэг + бараан хүрээ) пикселийн маск."""
    bright = g > 205
    dark = g < 70
    near = dark.copy()
    for dy, dx in ((0, 2), (0, -2), (2, 0), (-2, 0)):
        near |= np.roll(np.roll(dark, dy, 0), dx, 1)
    return bright & near


def _merge_ocr(tb, tr):
    """Хоёр уншлагыг нэгтгэнэ: tb — зай зөв, tr — заримдаа илүү үсэг олдог."""
    if not tb:
        return tr
    nb, nr = tb.replace(" ", ""), tr.replace(" ", "")
    if len(nr) > len(nb) and nb:
        if nr.endswith(nb):
            return nr[:len(nr) - len(nb)] + " " + tb
        if nr.startswith(nb):
            return tb + " " + nr[len(nb):]
    return tb


def cmd_ocr(a):
    d, W, H, _ = probe(a.video)
    FPS, CW = 4, 640
    band = a.band                                   # доод хэсгийн хувь
    ch = int(round(H * band / W * CW / 2)) * 2      # тайрсан хэсгийн өндөр (CW өргөнд)
    log(f"• 1/3 Дүрсний доод {int(band * 100)}%-аас хадмал хайж байна ({d / 60:.0f} мин)...")
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-i", str(a.video), "-an", "-vf",
                          f"fps={FPS},crop=iw:ih*{band}:0:ih*{1 - band},scale={CW}:{ch},format=gray",
                          "-f", "rawvideo", "-"], stdout=subprocess.PIPE, **NOWIN)
    fsz = CW * ch
    events, cur, k, last_pct = [], None, 0, -1
    total = max(1, int(d * FPS))
    while True:
        buf = p.stdout.read(fsz)
        if len(buf) < fsz:
            break
        g = np.frombuffer(buf, np.uint8).reshape(ch, CW)
        m = _text_mask(g)
        m[:, :CW // 12] = False                      # ирмэгийн чимээг хасах
        m[:, -CW // 12:] = False
        n = int(m.sum())
        t = k / FPS
        has = n > 80
        if cur is not None:
            inter = int((m & cur["mask"]).sum())
            same = has and inter > 0.45 * max(n, cur["n"])
            if same:
                cur["end"] = t + 1 / FPS
                cur["frames"] += 1
                if n > cur["best_n"]:
                    cur["best"], cur["best_n"] = g.copy(), n
            else:
                events.append(cur)
                cur = None
        if cur is None and has:
            cur = {"start": t, "end": t + 1 / FPS, "mask": m, "n": n, "best": g.copy(), "best_n": n, "frames": 1}
        k += 1
        pct = int(k * 100 / total)
        if pct != last_pct and pct % 2 == 0:
            last_pct = pct
            log(f"      {min(pct, 99)}/100")
    if cur is not None:
        events.append(cur)
    p.wait()
    events = [e for e in events if e["frames"] >= 2]
    if not events:
        raise RuntimeError("Дүрсэн дээр хадмал олдсонгүй. Хадмал дээд хэсэгт байвал эсвэл өнгөт бол таньж чадахгүй.")
    log(f"• 2/3 {len(events)} хадмал олдлоо, бичгийг уншиж байна (OCR)...")
    ocr = _ocr_engine()
    out = []
    for i, e in enumerate(events):
        b = np.where(e["best"] > 205, 0, 255).astype(np.uint8)       # хар үсэг цагаан дэвсгэр — зай зөв гарна
        tb = " ".join(x.strip() for x in ocr(np.stack([b] * 3, -1)) if x.strip())
        tr = " ".join(x.strip() for x in ocr(np.stack([e["best"]] * 3, -1)) if x.strip())
        txt = _merge_ocr(tb, tr)
        if txt and len(txt) > 1:
            out.append({"start": e["start"], "end": e["end"], "text": txt})
        if (i + 1) % 25 == 0:
            log(f"      {i + 1}/{len(events)}")
    log("• 3/3 Давхардлыг цэгцэлж, SRT бичиж байна...")
    from difflib import SequenceMatcher
    merged = []
    for e in out:
        if merged and e["start"] - merged[-1]["end"] < 0.6 and \
                SequenceMatcher(None, e["text"], merged[-1]["text"]).ratio() > 0.8:
            merged[-1]["end"] = e["end"]
            if len(e["text"]) > len(merged[-1]["text"]):
                merged[-1]["text"] = e["text"]
        else:
            merged.append(dict(e))

    def ts(x):
        h, m_ = int(x // 3600), int(x // 60 % 60)
        return f"{h:02d}:{m_:02d}:{int(x % 60):02d},{int(round((x % 1) * 1000)) % 1000:03d}"
    v = Path(a.video)
    srt = Path(a.out) if a.out else v.with_suffix(".srt")
    if srt.exists() and not a.out:
        srt = v.with_name(v.stem + ".ocr.srt")
    srt.write_text("\n".join(f"{n}\n{ts(e['start'])} --> {ts(e['end'])}\n{e['text']}\n"
                             for n, e in enumerate(merged, 1)), encoding="utf-8")
    log(f"      {len(merged)} мөр хадмал.")
    log(f"\n✔ Бэлэн: {srt}")


# ---------------------------------------------------------------- огтлох
def cmd_cut(a):
    d, W, H, has_a = probe(a.video)
    segs = []
    for part in a.segments.split(","):
        x, _, y = part.partition("-")
        try:
            s0, s1 = max(0.0, float(x)), min(d, float(y))
        except ValueError:
            continue
        if s1 - s0 > 0.2:
            segs.append((s0, s1))
    segs.sort()
    merged = []
    for s0, s1 in segs:
        if merged and s0 <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], s1))
        else:
            merged.append((s0, s1))
    if a.mode == "remove":
        keep, t = [], 0.0
        for s0, s1 in merged:
            if s0 - t > 0.2:
                keep.append((t, s0))
            t = s1
        if d - t > 0.2:
            keep.append((t, d))
    else:
        keep = merged
    if not keep:
        raise RuntimeError("Үлдэх хэсэг алга.")
    total = sum(e - b for b, e in keep)
    v = Path(a.video)
    out = Path(a.out) if a.out else v.with_name(v.stem + "_cut.mp4")
    k = 2
    while not a.out and out.exists():
        out = v.with_name(f"{v.stem}_cut{k}.mp4"); k += 1
    log(f"• 1/1 Огтолж байна: {len(keep)} хэсэг, нийт {total/60:.1f} мин"
        + (" (нарийн, дахин кодлоно)" if a.precise else " (хурдан)") + "...")
    if a.precise:
        inputs, flt, cat = [], [], ""
        for i, (b, e) in enumerate(keep):
            inputs += ["-ss", f"{b:.3f}", "-t", f"{e - b:.3f}", "-i", str(v)]
            flt.append(f"[{i}:v:0]setpts=PTS-STARTPTS,format=yuv420p[v{i}]")
            if has_a:
                flt.append(f"[{i}:a:0]aformat=sample_rates=44100:channel_layouts=stereo,asetpts=PTS-STARTPTS[a{i}]")
            cat += f"[v{i}]" + (f"[a{i}]" if has_a else "")
        flt.append(f"{cat}concat=n={len(keep)}:v=1:a={1 if has_a else 0}[cv]" + ("[ca]" if has_a else ""))
        maps = ["-map", "[cv]"] + (["-map", "[ca]"] if has_a else [])
        run_progress(["ffmpeg", "-y", *inputs, "-filter_complex", ";".join(flt), *maps,
                      "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-c:a", "aac", "-b:a", "192k",
                      "-movflags", "+faststart", str(out)], total)
    else:
        tmp = Path(tempfile.mkdtemp(prefix="cinego_cut_"))
        lst = tmp / "list.txt"
        lines = []
        for i, (b, e) in enumerate(keep):
            part = tmp / f"p{i:03d}.mp4"
            run(["ffmpeg", "-y", "-ss", f"{b:.3f}", "-i", str(v), "-t", f"{e - b:.3f}", "-map", "0:v:0",
                 "-map", "0:a?", "-c", "copy", "-avoid_negative_ts", "make_zero", str(part)])
            lines.append(f"file '{part.as_posix()}'")
            log(f"      {i + 1}/{len(keep)}")
        lst.write_text("\n".join(lines), encoding="utf-8")
        run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-map", "0", "-c", "copy",
             "-movflags", "+faststart", str(out)])
    log(f"\n✔ Бэлэн: {out}")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    po = sub.add_parser("ocr")
    po.add_argument("--video", required=True)
    po.add_argument("--out")
    po.add_argument("--band", type=float, default=0.28, help="Доод хэсгийн хувь (0.15–0.5)")
    pd = sub.add_parser("download")
    pd.add_argument("--url", required=True)
    pd.add_argument("--out-dir")
    pd.add_argument("--quality", default="1080")
    pd.add_argument("--subs", action="store_true")
    pd.add_argument("--auto-subs", action="store_true")
    pd.add_argument("--prefer-zh", action="store_true")
    pc = sub.add_parser("cut")
    pc.add_argument("--video", required=True)
    pc.add_argument("--out")
    pc.add_argument("--segments", required=True, help="10.5-60,120-300 (секунд)")
    pc.add_argument("--mode", default="keep", choices=["keep", "remove"])
    pc.add_argument("--precise", action="store_true")
    for name in ("trailer", "poster", "logo", "aiposter"):
        p = sub.add_parser(name)
        p.add_argument("--video", required=True)
        p.add_argument("--out")
        p.add_argument("--logo")
        p.add_argument("--pos", default="tr", choices=["tl", "tr", "bl", "br", "xy"])
        p.add_argument("--lx", type=float, default=None, help="Логоны зүүн дээд булан: өргөний хувь (0–1)")
        p.add_argument("--ly", type=float, default=None, help="Логоны зүүн дээд булан: өндрийн хувь (0–1)")
        p.add_argument("--logo-size", type=float, default=0.12)
        p.add_argument("--opacity", type=float, default=0.9)
        p.add_argument("--title", default="")
        p.add_argument("--subtitle", default="")
        p.add_argument("--price", default="")
        p.add_argument("--contact", default="")
        p.add_argument("--brand", default="CineGo")
        if name == "trailer":
            p.add_argument("--length", default="60")
            p.add_argument("--aspect", default="16:9", choices=list(SIZES))
            p.add_argument("--endcard", action="store_true")
        if name in ("poster", "aiposter"):
            p.add_argument("--size", default="4:5", choices=list(SIZES))
        if name == "aiposter":
            p.add_argument("--prompt", default="", help="Нэмэлт хүсэлт (хэв маяг)")
            p.add_argument("--text-mode", default="overlay", choices=["overlay", "ai"])
    a = ap.parse_args()
    {"trailer": cmd_trailer, "poster": cmd_poster, "logo": cmd_logo, "cut": cmd_cut, "aiposter": cmd_aiposter, "download": cmd_download, "ocr": cmd_ocr}[a.cmd](a)


def cli():
    try:
        main()
    except Exception as e:
        log(f"\n✖ Алдаа: {e}")
        sys.exit(1)


if __name__ == "__main__":
    cli()
